from __future__ import annotations

import argparse
import json
import re
import traceback
from datetime import datetime
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright

from backend.runtime import browser_launch_options
from integrations.brokers.anz.download_helpers import (
    absolutize_urls,
    build_requests_session_from_context,
    download_file,
    ensure_dirs,
    expected_date_variants,
    extract_pdf_candidates,
    extract_pdf_url_from_viewer_url,
    find_matching_results,
    get_today_in_taipei,
    is_usable_pdf,
    load_config,
    load_manifest,
    looks_like_pdf_url,
    make_report_key,
    normalize_space,
    sanitize_filename,
    save_debug_screenshot,
    save_manifest,
    try_download_from_pdf_controls,
    validate_logged_in_results_page,
)


def build_summary_payload(
    target_date_str: str,
    results: list[dict],
    expected_normal_reports: int,
    expected_min_reports: int,
) -> dict:
    downloaded = [r for r in results if r.get("status") == "downloaded"]
    skipped = [r for r in results if r.get("status") == "skipped"]
    failed = [r for r in results if r.get("status") == "failed"]
    processed = len(results)
    available = processed - len(failed)

    warnings = []
    if available < expected_min_reports:
        warnings.append(
            f"可用報告數低於最低預期：available={available}, expected_min={expected_min_reports}"
        )
    elif available < expected_normal_reports:
        warnings.append(
            f"可用報告數低於正常預期：available={available}, expected_normal={expected_normal_reports}"
        )

    return {
        "target_date": target_date_str,
        "processed": processed,
        "downloaded": len(downloaded),
        "skipped": len(skipped),
        "failed": len(failed),
        "expected_normal_reports": expected_normal_reports,
        "expected_min_reports": expected_min_reports,
        "warnings": warnings,
        "results": results,
    }


def ensure_writable_output_path(output_path: Path) -> tuple[Path, bool]:
    if not output_path.exists():
        return output_path, False

    try:
        output_path.unlink()
        return output_path, False
    except Exception:
        pass

    for i in range(1, 100):
        alt = output_path.with_name(f"{output_path.stem}__new{i}{output_path.suffix}")
        if not alt.exists():
            return alt, True

    raise PermissionError(f"無法取得可寫入檔名：{output_path}")


def write_summary_file(config, payload: dict) -> str:
    summary_dir = Path(config["summary_dir"])
    summary_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    content = json.dumps(payload, ensure_ascii=False, indent=2)
    path = summary_dir / f"summary_{stamp}.json"
    path.write_text(content, encoding="utf-8-sig")
    latest = summary_dir / "latest_summary.json"
    latest.write_text(content, encoding="utf-8-sig")
    return str(path)


def record_download(
    manifest,
    report_key: str,
    output_path: Path,
    source: str | None,
    note: str | None = None,
) -> dict:
    if not is_usable_pdf(output_path):
        output_path.unlink(missing_ok=True)
        raise ValueError("下載的 PDF 不完整或無法讀取")
    manifest.setdefault("downloaded", {})[report_key] = {
        "path": str(output_path),
        "source": source,
        "note": note,
    }
    payload = {"status": "downloaded", "path": str(output_path), "source": source}
    if note:
        payload["note"] = note
    return payload


def dump_page_diagnostics(surface, config, prefix: str) -> str:
    html_path = Path(config["debug_dir"]) / f"{prefix}.html"
    try:
        html = surface.content()
        html_path.write_text(html, encoding="utf-8")
    except Exception:
        pass
    return str(html_path)


def extract_urls_from_html_text(html: str) -> list[str]:
    urls = []
    patterns = [
        r"src=https%3A%2F%2F[^\"\'\s>]+",
        r"https://d321bl9io865gk\.cloudfront\.net/view\?[^\"\'\s>]+",
        r"https://anz-singletrack\.s3\.ap-southeast-2\.amazonaws\.com/[^\"\'\s>]+",
        r"https://research\.anz\.com/file/[^\"\'\s>]+",
        r"https://publications\.anz\.com/SingletrackCMS__DownloadDocument\?[^\"\'\s>]+",
    ]
    seen = set()
    for pattern in patterns:
        for raw in re.findall(pattern, html):
            candidate = raw
            if candidate.startswith("src="):
                candidate = candidate[4:]
                candidate = unquote(candidate)
            if "cloudfront.net/view?" in candidate:
                parsed = urlparse(candidate)
                q = parse_qs(parsed.query)
                if q.get("src"):
                    candidate = unquote(q["src"][0])
            if candidate not in seen:
                seen.add(candidate)
                urls.append(candidate)
    return urls


def extract_viewer_src_from_html(surface) -> list[str]:
    try:
        html = surface.content()
    except Exception:
        return []
    return extract_urls_from_html_text(html)


def extract_active_modal_html(page) -> str:
    try:
        return page.evaluate("""
            () => {
              const textNode = Array.from(document.querySelectorAll('*')).find(el => (el.innerText || '').trim() === 'Article preview');
              if (!textNode) return '';
              let node = textNode;
              for (let i = 0; i < 6 && node; i++) {
                const html = node.outerHTML || '';
                if (html.length > 2000) return html;
                node = node.parentElement;
              }
              return textNode.outerHTML || '';
            }
            """) or ""
    except Exception:
        return ""


def title_keywords(title: str) -> tuple[list[str], list[str]]:
    lowered = title.lower()
    if "nz" in lowered:
        return [
            "nz_morning_focus",
            "nz morning focus",
            "new zealand morning focus",
            "new_zealand_morning_focus",
        ], ["australian_morning_focus", "australian morning focus"]
    return ["australian_morning_focus", "australian morning focus"], [
        "nz_morning_focus",
        "nz morning focus",
        "new zealand morning focus",
        "new_zealand_morning_focus",
    ]


def close_preview_modal(page) -> None:
    selectors = [
        "button[aria-label='Close']",
        "button:has-text('×')",
        "button:has-text('✕')",
        "text=Article preview >> xpath=ancestor::*[self::div or self::section][1] button",
        ".modal button",
        "div[role='dialog'] button",
    ]
    for selector in selectors:
        try:
            loc = page.locator(selector)
            if loc.count() > 0:
                loc.first.click(force=True, timeout=1000)
                page.wait_for_timeout(500)
                if page.locator("text=Article preview").count() == 0:
                    return
        except Exception:
            continue

    try:
        page.keyboard.press("Escape")
        page.wait_for_timeout(500)
    except Exception:
        pass


def rank_candidates_for_title(title: str, candidates: list[str]) -> list[str]:
    positives, negatives = title_keywords(title)

    def score(url: str) -> tuple[int, int]:
        decoded = unquote((url or "").lower())
        s = 0
        for key in positives:
            if key in decoded:
                s += 10
        for key in negatives:
            if key in decoded:
                s -= 10
        return (s, len(decoded) * -1)

    unique = []
    seen = set()
    for c in candidates:
        if c not in seen:
            seen.add(c)
            unique.append(c)

    ranked = sorted(unique, key=score, reverse=True)
    positive_ranked = [c for c in ranked if score(c)[0] > 0]
    return positive_ranked if positive_ranked else ranked


def try_download_via_requests(
    context, url: str | None, output_path: Path, referer: str | None
) -> tuple[bool, dict | None]:
    if not url:
        return False, None
    pdf_url = extract_pdf_url_from_viewer_url(url) or url
    if not looks_like_pdf_url(pdf_url):
        return False, None
    session = build_requests_session_from_context(context)
    info = download_file(session, pdf_url, output_path, referer=referer)
    return bool(info.get("is_pdf")), info


def open_preview_and_collect_pdf(
    context, page, match, config, date_variants: list[str] | None = None
) -> tuple[object, str | None]:
    href = match.get("href")
    title = match["title"]
    print(f"[點擊前 href] {title} | {href}")

    if date_variants:
        fresh = get_fresh_match_for_title(page, config, date_variants, title)
        if fresh is not None:
            match = fresh
            href = match.get("href")
            print(f"[重新抓取 fresh match] {title} | href={href}")

    before_pages = set(context.pages)

    def title_locator():
        return page.locator("a").filter(has_text=title).first

    try:
        with page.expect_popup(timeout=2500) as popup_info:
            match["link"].scroll_into_view_if_needed(timeout=3000)
            match["link"].click(force=True, timeout=3000)
        opened_page = popup_info.value
        opened_page.wait_for_load_state("domcontentloaded", timeout=5000)
        opened_page.wait_for_timeout(1500)
        return opened_page, None
    except Exception:
        pass

    click_errors = []
    click_targets = [match["link"], title_locator()]
    clicked = False
    for target in click_targets:
        try:
            target.scroll_into_view_if_needed(timeout=3000)
        except Exception:
            pass
        try:
            target.click(force=True, timeout=3000)
            page.wait_for_timeout(1500)
            clicked = True
            break
        except Exception as e:
            click_errors.append(str(e))
            continue

    if not clicked:
        try:
            title_text = title
            page.evaluate(
                """
                ({ titleText }) => {
                  const anchors = Array.from(document.querySelectorAll('a'));
                  const target = anchors.find(a => (a.innerText || '').trim() === titleText);
                  if (target) target.click();
                }
                """,
                {"titleText": title_text},
            )
            page.wait_for_timeout(1500)
            clicked = True
            print(f"[使用 JS click 備援] {title}")
        except Exception as e:
            click_errors.append(f"js_click: {str(e)}")

    if not clicked:
        body_text = page.locator("body").inner_text(timeout=5000)
        if "Article preview" in body_text:
            return page, "modal"
        raise PlaywrightTimeoutError("無法點擊報告標題：" + " | ".join(click_errors))

    for p in context.pages:
        if p not in before_pages:
            p.wait_for_timeout(1500)
            return p, None

    preview = page.locator("text=Article preview").first
    if preview.count() > 0:
        preview.wait_for(timeout=5000)
        return page, "modal"

    if href and href.startswith("http"):
        target_url = absolutize_urls(page.url, [href])[0]
        detail_page = context.new_page()
        detail_page.goto(
            target_url, wait_until="domcontentloaded", timeout=config["timeout_ms"]
        )
        detail_page.wait_for_timeout(2000)
        return detail_page, None

    raise PlaywrightTimeoutError("無法開啟 Article preview 或新分頁")


def get_fresh_match_for_title(page, config, date_variants: list[str], title: str):
    matches = find_matching_results(page, config, date_variants)
    exact = [m for m in matches if m.get("title") == title]
    return exact[0] if exact else None


def process_one_match(
    context,
    page,
    config,
    match,
    target_date_str,
    manifest,
    skip_existing: bool,
    date_variants: list[str],
) -> dict:
    title = match["title"]
    close_preview_modal(page)
    print(f"[處理中] {title}")
    report_key = make_report_key(title, target_date_str)
    output_dir = Path(config["output_dir"])

    if skip_existing and report_key in manifest.get("downloaded", {}):
        existing = manifest.get("downloaded", {}).get(report_key, {})
        existing_path = existing.get("path")
        if existing_path and is_usable_pdf(Path(existing_path)):
            return {
                "title": title,
                "status": "skipped",
                "reason": "manifest 已存在且 PDF 完整，略過重複下載",
            }
        manifest.get("downloaded", {}).pop(report_key, None)
        print(f"[發現過期 manifest，改為重新下載] {title}")

    date_compact = target_date_str.replace("-", "") if target_date_str else ""
    title_formatted = normalize_space(title).replace(" ", "_")
    safe_name = sanitize_filename(f"{title_formatted}_ANZ_{date_compact}.pdf")
    output_path = output_dir / safe_name
    if skip_existing and is_usable_pdf(output_path):
        manifest.setdefault("downloaded", {})[report_key] = {
            "path": str(output_path),
            "source": match.get("href"),
        }
        return {
            "title": title,
            "status": "skipped",
            "reason": "PDF 已存在且完整，略過重複下載",
        }

    output_path, used_alt_name = ensure_writable_output_path(output_path)
    if used_alt_name:
        print(f"[原始檔案被占用，改寫入新檔名] {title} | {output_path.name}")

    href = match.get("href")
    direct_ok, direct_meta = try_download_via_requests(
        context, href, output_path, page.url
    )
    if direct_ok:
        print(f"[直接下載成功] {title}")
        info = record_download(
            manifest,
            report_key,
            output_path,
            href,
            "alt_name" if used_alt_name else None,
        )
        return {"title": title, **info}
    elif direct_meta:
        print(
            f"[直接下載非 PDF] {title} | content-type={direct_meta.get('content_type')} | size={direct_meta.get('size')} | url={direct_meta.get('url')}"
        )
        try:
            output_path.unlink(missing_ok=True)
        except Exception:
            pass

    detail_surface = None
    surface_type = None
    try:
        detail_surface, surface_type = open_preview_and_collect_pdf(
            context, page, match, config, date_variants=date_variants
        )
        print(
            f"[已開啟內容] {title} | surface_type={surface_type} | url={getattr(detail_surface, 'url', '')}"
        )
        detail_surface.wait_for_timeout(2500)

        if surface_type == "modal":
            modal_root = page.locator("text=Article preview").first.locator(
                "xpath=ancestor::*[self::div or self::section][1]"
            )

            try:
                download_icon = (
                    modal_root.locator("a, button")
                    .filter(has=page.locator("svg"))
                    .first
                )
                if download_icon.count() > 0:
                    with page.expect_popup(timeout=5000) as popup_info:
                        download_icon.click(force=True)
                    popup = popup_info.value
                    popup.wait_for_load_state("domcontentloaded", timeout=8000)
                    print(f"[modal 下載圖示開新頁] {title} | url={popup.url}")
                    viewer_ok, viewer_meta = try_download_via_requests(
                        context, popup.url, output_path, popup.url
                    )
                    if viewer_ok:
                        info = record_download(
                            manifest,
                            report_key,
                            output_path,
                            popup.url,
                            "alt_name" if used_alt_name else None,
                        )
                        popup.close()
                        close_preview_modal(page)
                        return {"title": title, **info}
                    elif viewer_meta:
                        print(
                            f"[modal popup 非 PDF] {title} | content-type={viewer_meta.get('content_type')} | size={viewer_meta.get('size')} | url={viewer_meta.get('url')}"
                        )
                        try:
                            output_path.unlink(missing_ok=True)
                        except Exception:
                            pass
                    popup.close()
            except Exception as e:
                print(f"[modal 下載圖示未成功] {title} | {str(e)}")

            try:
                hrefs = modal_root.locator("a[href]")
                href_count = hrefs.count()
                modal_direct_candidates = []
                for i in range(href_count):
                    href_val = hrefs.nth(i).get_attribute("href")
                    if href_val:
                        modal_direct_candidates.append(href_val)
                modal_direct_candidates = rank_candidates_for_title(
                    title, absolutize_urls(page.url, modal_direct_candidates)
                )
                for candidate in modal_direct_candidates:
                    candidate_pdf = (
                        extract_pdf_url_from_viewer_url(candidate) or candidate
                    )
                    if not (
                        looks_like_pdf_url(candidate_pdf)
                        or "download" in candidate_pdf.lower()
                        or "/file/" in candidate_pdf.lower()
                    ):
                        continue
                    print(f"[modal 直接候選] {title} | {candidate_pdf[:180]}")
                    dl_info = download_file(
                        build_requests_session_from_context(context),
                        candidate_pdf,
                        output_path,
                        referer=page.url,
                    )
                    if dl_info.get("is_pdf"):
                        print(f"[modal 直接候選下載成功] {title}")
                        info = record_download(
                            manifest,
                            report_key,
                            output_path,
                            candidate_pdf,
                            "alt_name" if used_alt_name else None,
                        )
                        close_preview_modal(page)
                        return {"title": title, **info}
                    try:
                        output_path.unlink(missing_ok=True)
                    except Exception:
                        pass
            except Exception as e:
                print(f"[modal 直接候選未成功] {title} | {str(e)}")

        if detail_surface.url and surface_type != "modal":
            viewer_ok, viewer_meta = try_download_via_requests(
                context, detail_surface.url, output_path, detail_surface.url
            )
            if viewer_ok:
                print(f"[viewer 直抓成功] {title}")
                info = record_download(
                    manifest,
                    report_key,
                    output_path,
                    detail_surface.url,
                    "alt_name" if used_alt_name else None,
                )
                return {"title": title, **info}
            elif viewer_meta:
                print(
                    f"[viewer 非 PDF] {title} | content-type={viewer_meta.get('content_type')} | size={viewer_meta.get('size')} | url={viewer_meta.get('url')}"
                )
                try:
                    output_path.unlink(missing_ok=True)
                except Exception:
                    pass

        if try_download_from_pdf_controls(detail_surface, output_path):
            print(f"[按鈕下載成功] {title}")
            info = record_download(
                manifest, report_key, output_path, detail_surface.url
            )
            return {"title": title, **info}

        pdf_candidates = absolutize_urls(
            detail_surface.url or page.url, extract_pdf_candidates(detail_surface)
        )
        html_candidates = extract_viewer_src_from_html(detail_surface)
        for candidate in html_candidates:
            if candidate not in pdf_candidates:
                pdf_candidates.append(candidate)

        if surface_type == "modal":
            modal_html = extract_active_modal_html(page)
            modal_candidates = extract_urls_from_html_text(modal_html)
            for candidate in modal_candidates:
                if candidate not in pdf_candidates:
                    pdf_candidates.append(candidate)

        pdf_candidates = rank_candidates_for_title(title, pdf_candidates)
        print(f"[候選連結數] {title} | {len(pdf_candidates)}")
        session = build_requests_session_from_context(context)
        for candidate in pdf_candidates:
            candidate_pdf = extract_pdf_url_from_viewer_url(candidate) or candidate
            try:
                if (
                    looks_like_pdf_url(candidate_pdf)
                    or "download" in candidate_pdf.lower()
                ):
                    print(f"[嘗試下載] {title} | {candidate_pdf[:180]}")
                    dl_info = download_file(
                        session,
                        candidate_pdf,
                        output_path,
                        referer=detail_surface.url or page.url,
                    )
                    if dl_info.get("is_pdf"):
                        print(f"[候選連結下載成功] {title}")
                        info = record_download(
                            manifest,
                            report_key,
                            output_path,
                            candidate_pdf,
                            "alt_name" if used_alt_name else None,
                        )
                        return {"title": title, **info}
                    print(
                        f"[候選連結非 PDF] {title} | content-type={dl_info.get('content_type')} | size={dl_info.get('size')} | url={dl_info.get('url')}"
                    )
                    try:
                        output_path.unlink(missing_ok=True)
                    except Exception:
                        pass
            except Exception as e:
                print(f"[候選連結失敗] {title} | {str(e)}")
                continue

        screenshot_target = detail_surface if surface_type != "modal" else page
        screenshot = save_debug_screenshot(
            screenshot_target, config, f"detail_{sanitize_filename(title)}.png"
        )
        html_dump = dump_page_diagnostics(
            detail_surface, config, f"detail_{sanitize_filename(title)}"
        )
        return {
            "title": title,
            "status": "failed",
            "reason": f"找不到可下載 PDF，請提供截圖：{screenshot}，HTML：{html_dump}",
        }
    finally:
        try:
            if detail_surface and detail_surface is not page:
                detail_surface.close()
        except Exception:
            pass


def main() -> int:
    parser = argparse.ArgumentParser(description="Manual ANZ report downloader")
    parser.add_argument(
        "--show-browser", action="store_true", help="Show browser window"
    )
    parser.add_argument(
        "--date", help="Override target date in YYYY-MM-DD; default is today in Taipei"
    )
    parser.add_argument(
        "--no-skip-existing", action="store_true", help="Do not skip duplicates"
    )
    args = parser.parse_args()

    config = load_config()
    ensure_dirs(config)
    target_date = get_today_in_taipei(args.date)
    target_date_str = target_date.isoformat()
    date_variants = expected_date_variants(target_date)
    manifest = load_manifest(config)

    with sync_playwright() as p:
        browser = p.chromium.launch(
            **browser_launch_options(), headless=not args.show_browser
        )
        context = browser.new_context(
            storage_state=config["storage_state_path_abs"],
            accept_downloads=True,
        )
        page = context.new_page()

        try:
            page.goto(
                config["search_url"],
                wait_until="domcontentloaded",
                timeout=config["timeout_ms"],
            )
            page.wait_for_timeout(2500)

            validation = validate_logged_in_results_page(page, config)
            if not validation.ok:
                screenshot = save_debug_screenshot(
                    page, config, "manual_validation_failed.png"
                )
                print("[失敗] 登入狀態驗證失敗")
                print(validation.reason)
                print(f"請先重新初始化登入狀態，或提供截圖：{screenshot}")
                return 2

            matches = find_matching_results(page, config, date_variants)
            if not matches:
                screenshot = save_debug_screenshot(page, config, "no_matches_found.png")
                print("[失敗] 找不到符合條件的報告")
                print(f"目標日期：{target_date_str}")
                print(f"日期比對格式：{date_variants}")
                print(f"請提供截圖：{screenshot}")
                return 3

            print(f"找到 {len(matches)} 個候選結果，目標日期 {target_date_str}")
            results = []
            for match in matches:
                isolated_page = context.new_page()
                try:
                    isolated_page.goto(
                        config["search_url"],
                        wait_until="domcontentloaded",
                        timeout=config["timeout_ms"],
                    )
                    isolated_page.wait_for_timeout(2000)

                    isolated_validation = validate_logged_in_results_page(
                        isolated_page, config
                    )
                    if not isolated_validation.ok:
                        screenshot = save_debug_screenshot(
                            isolated_page,
                            config,
                            f"isolated_validation_{sanitize_filename(match['title'])}.png",
                        )
                        result = {
                            "title": match["title"],
                            "status": "failed",
                            "reason": f"隔離頁面驗證失敗：{isolated_validation.reason}，截圖：{screenshot}",
                        }
                    else:
                        fresh_match = get_fresh_match_for_title(
                            isolated_page, config, date_variants, match["title"]
                        )
                        if fresh_match is None:
                            screenshot = save_debug_screenshot(
                                isolated_page,
                                config,
                                f"fresh_match_missing_{sanitize_filename(match['title'])}.png",
                            )
                            result = {
                                "title": match["title"],
                                "status": "failed",
                                "reason": f"隔離頁面找不到目標報告，截圖：{screenshot}",
                            }
                        else:
                            print(f"[一篇一頁模式] {match['title']}")
                            result = process_one_match(
                                context=context,
                                page=isolated_page,
                                config=config,
                                match=fresh_match,
                                target_date_str=target_date_str,
                                manifest=manifest,
                                skip_existing=not args.no_skip_existing,
                                date_variants=date_variants,
                            )
                finally:
                    try:
                        isolated_page.close()
                    except Exception:
                        pass

                results.append(result)
                print(result)

            save_manifest(config, manifest)
            downloaded = [r for r in results if r["status"] == "downloaded"]
            skipped = [r for r in results if r["status"] == "skipped"]
            failed = [r for r in results if r["status"] == "failed"]

            summary_payload = build_summary_payload(
                target_date_str=target_date_str,
                results=results,
                expected_normal_reports=config.get("expected_normal_reports", 2),
                expected_min_reports=config.get("expected_min_reports", 1),
            )
            summary_path = write_summary_file(config, summary_payload)

            print("=" * 80)
            print(
                f"下載完成：{len(downloaded)}，略過：{len(skipped)}，失敗：{len(failed)}"
            )
            if summary_payload["warnings"]:
                print("[WARNING] " + " | ".join(summary_payload["warnings"]))
            print(f"summary: {summary_path}")
            if failed:
                return 4
            return 0
        except PlaywrightTimeoutError:
            screenshot = save_debug_screenshot(page, config, "timeout_error.png")
            print(f"[失敗] 頁面逾時，請提供截圖：{screenshot}")
            return 5
        except FileNotFoundError:
            print("[失敗] 找不到登入狀態檔，請先執行 init_login.py")
            return 6
        except Exception as exc:
            screenshot = save_debug_screenshot(page, config, "unexpected_error.png")
            print("[失敗] 發生未預期錯誤")
            print(str(exc))
            print(traceback.format_exc())
            print(f"請提供截圖：{screenshot}")
            return 9
        finally:
            browser.close()


if __name__ == "__main__":
    raise SystemExit(main())
