from __future__ import annotations

import json
import re
import tempfile
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import parse_qs, unquote, urljoin, urlparse
from zoneinfo import ZoneInfo

import requests

CONFIG_PATH = Path(__file__).parent / "config.json"


@dataclass
class ValidationResult:
    ok: bool
    reason: str


def load_config() -> Dict[str, Any]:
    with CONFIG_PATH.open("r", encoding="utf-8") as f:
        config = json.load(f)

    from integrations.brokers.runtime_paths import broker_runtime_paths

    paths = broker_runtime_paths("anz")
    state = Path(paths["state_dir"])
    logs = Path(paths["log_dir"])
    config.update(
        output_dir=paths["download_dir"],
        storage_state_path_abs=str(state / "browser-state.json"),
        manifest_path_abs=paths["history_file"],
        logs_dir=str(logs),
        debug_dir=str(logs / "debug"),
        run_log_dir=str(logs / "run"),
        summary_dir=str(logs / "summary"),
    )
    return config


def ensure_dirs(config: Dict[str, Any]) -> None:
    Path(config["output_dir"]).mkdir(parents=True, exist_ok=True)
    Path(config["storage_state_path_abs"]).parent.mkdir(parents=True, exist_ok=True)
    Path(config["manifest_path_abs"]).parent.mkdir(parents=True, exist_ok=True)
    Path(config["logs_dir"]).mkdir(parents=True, exist_ok=True)
    Path(config["debug_dir"]).mkdir(parents=True, exist_ok=True)
    Path(config["run_log_dir"]).mkdir(parents=True, exist_ok=True)
    Path(config["summary_dir"]).mkdir(parents=True, exist_ok=True)


def get_today_in_taipei(override_date: Optional[str] = None) -> date:
    if override_date:
        return datetime.strptime(override_date, "%Y-%m-%d").date()
    return datetime.now(ZoneInfo("Asia/Taipei")).date()


def expected_date_variants(target_date: date) -> List[str]:
    month_full = target_date.strftime("%B")
    month_short = target_date.strftime("%b")
    yyyy = target_date.strftime("%Y")
    dd = target_date.strftime("%d")
    d = str(target_date.day)
    return [
        f"{dd} {month_full} {yyyy}",
        f"{d} {month_full} {yyyy}",
        f"{dd} {month_short} {yyyy}",
        f"{d} {month_short} {yyyy}",
        target_date.strftime("%d/%m/%Y"),
        target_date.strftime("%Y-%m-%d"),
    ]


def normalize_space(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def sanitize_filename(name: str) -> str:
    name = normalize_space(name)
    name = re.sub(r'[\\/:*?"<>|]+', "_", name)
    return name[:180].strip("._ ")


def save_debug_screenshot(page, config: Dict[str, Any], name: str) -> str:
    path = Path(config["debug_dir"]) / name
    page.screenshot(path=str(path), full_page=True)
    return str(path)


def validate_logged_in_results_page(page, config: Dict[str, Any]) -> ValidationResult:
    url = page.url.lower()
    body_text = normalize_space(page.locator("body").inner_text(timeout=5000))

    if "log in to anz research" in body_text or "/login" in url:
        return ValidationResult(False, "目前仍在登入頁，登入狀態尚未建立或已失效。")

    has_search_box = (
        page.locator(
            "input[type='search'], input[placeholder*='Search'], input[value*='morning focus']"
        ).count()
        > 0
    )
    has_any_target_title = any(
        title.lower() in body_text.lower() for title in config["target_titles"]
    )
    is_expected_path = "/all_research" in url

    if is_expected_path and (has_search_box or has_any_target_title):
        return ValidationResult(True, "已進入 research 搜尋結果頁，畫面符合預期。")

    return ValidationResult(
        False, "登入後頁面不符合預期：未偵測到 all_research 結果頁或目標報告標題。"
    )


def load_manifest(config: Dict[str, Any]) -> Dict[str, Any]:
    path = Path(config["manifest_path_abs"])
    if not path.exists():
        return {"downloaded": {}}
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def save_manifest(config: Dict[str, Any], manifest: Dict[str, Any]) -> None:
    path = Path(config["manifest_path_abs"])
    with path.open("w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)


def make_report_key(title: str, report_date: str) -> str:
    return f"{normalize_space(report_date)}__{normalize_space(title)}"


def surrounding_text(locator) -> str:
    handle = locator.element_handle()
    if handle is None:
        return ""
    text = handle.evaluate("""
        el => {
          let node = el;
          let level = 0;
          while (node && level < 8) {
            const text = (node.innerText || '').trim();
            if (text.length > 40) return text;
            node = node.parentElement;
            level += 1;
          }
          return (el.innerText || '').trim();
        }
        """)
    return normalize_space(text)


def find_matching_results(
    page, config: Dict[str, Any], date_variants: List[str]
) -> List[Dict[str, Any]]:
    matches: List[Dict[str, Any]] = []

    for title in config["target_titles"]:
        anchors = page.locator("a").filter(has_text=title)
        count = anchors.count()
        for i in range(count):
            link = anchors.nth(i)
            link_text = normalize_space(link.inner_text())
            if title.lower() not in link_text.lower():
                continue

            context_text = surrounding_text(link)
            matched_date = next(
                (d for d in date_variants if d.lower() in context_text.lower()), None
            )
            href = link.get_attribute("href")
            matches.append(
                {
                    "title": title,
                    "link": link,
                    "href": href,
                    "context_text": context_text,
                    "matched_date": matched_date,
                }
            )

    preferred = [m for m in matches if m["matched_date"]]
    return preferred if preferred else matches


def build_requests_session_from_context(context) -> requests.Session:
    session = requests.Session()
    session.headers.update(
        {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/137.0.0.0 Safari/537.36",
            "Accept": "application/pdf,application/octet-stream;q=0.9,*/*;q=0.8",
        }
    )
    for cookie in context.cookies():
        session.cookies.set(
            cookie["name"],
            cookie["value"],
            domain=cookie.get("domain"),
            path=cookie.get("path", "/"),
        )
    return session


def extract_pdf_url_from_viewer_url(url: str) -> Optional[str]:
    parsed = urlparse(url)
    query = parse_qs(parsed.query)
    src_values = query.get("src")
    if not src_values:
        return None
    return unquote(src_values[0])


def looks_like_pdf_url(url: str) -> bool:
    lowered = (url or "").lower()
    return (
        lowered.endswith(".pdf") or ".pdf?" in lowered or "application/pdf" in lowered
    )


def extract_pdf_candidates(page) -> List[str]:
    candidates = page.evaluate("""
        () => {
          const values = new Set();
          const push = (v) => {
            if (!v) return;
            const s = String(v).trim();
            if (!s) return;
            values.add(s);
          };

          push(location.href);

          document.querySelectorAll('a[href], iframe[src], embed[src], object[data]').forEach(el => {
            push(el.getAttribute('href'));
            push(el.getAttribute('src'));
            push(el.getAttribute('data'));
          });

          document.querySelectorAll('a[href]').forEach(a => {
            const href = a.getAttribute('href') || '';
            const txt = (a.innerText || '').toLowerCase();
            if (href.toLowerCase().includes('.pdf') || txt.includes('pdf') || txt.includes('download')) {
              push(href);
            }
          });

          return Array.from(values);
        }
        """)

    results: List[str] = []
    seen = set()
    for candidate in candidates:
        if not candidate:
            continue
        for value in [candidate, extract_pdf_url_from_viewer_url(candidate)]:
            if value and value not in seen:
                seen.add(value)
                results.append(value)
    return results


def absolutize_urls(base_url: str, urls: List[str]) -> List[str]:
    result: List[str] = []
    seen = set()
    for url in urls:
        abs_url = urljoin(base_url, url)
        if abs_url not in seen:
            seen.add(abs_url)
            result.append(abs_url)
    return result


def is_pdf_bytes(data: bytes) -> bool:
    return data.lstrip().startswith(b"%PDF-")


def is_usable_pdf(path: Path) -> bool:
    """Reject interrupted downloads before they enter the ANZ manifest."""
    try:
        from pypdf import PdfReader

        with path.open("rb") as f:
            if not is_pdf_bytes(f.read(16)):
                return False
            f.seek(max(0, path.stat().st_size - 4096))
            if b"%%EOF" not in f.read():
                return False
        reader = PdfReader(str(path))
        return len(reader.pages) > 0 and bool(
            (reader.pages[0].extract_text() or "").strip()
        )
    except Exception:
        return False


def download_file(
    session: requests.Session,
    url: str,
    destination: Path,
    referer: Optional[str] = None,
) -> Dict[str, Any]:
    headers = {}
    if referer:
        headers["Referer"] = referer

    last_error = None
    for attempt in range(2):
        temporary = None
        try:
            with session.get(url, headers=headers, stream=True, timeout=60) as resp:
                resp.raise_for_status()
                first_chunk = b""
                total = 0
                with tempfile.NamedTemporaryFile(
                    dir=destination.parent, suffix=".part", delete=False
                ) as f:
                    temporary = Path(f.name)
                    for chunk in resp.iter_content(chunk_size=8192):
                        if not chunk:
                            continue
                        if not first_chunk:
                            first_chunk = chunk
                        total += len(chunk)
                        f.write(chunk)
                looks_pdf = is_pdf_bytes(first_chunk)
                complete = looks_pdf and is_usable_pdf(temporary)
                result = {
                    "content_type": resp.headers.get("content-type", ""),
                    "content_length": resp.headers.get("content-length", ""),
                    "status_code": resp.status_code,
                    "first_bytes": first_chunk[:200],
                    "size": total,
                    "is_pdf": complete,
                    "url": resp.url,
                }
                if complete:
                    temporary.replace(destination)
                    temporary = None
                    return result
                if not looks_pdf or attempt:
                    return result
        except (requests.RequestException, OSError) as exc:
            last_error = exc
            if attempt:
                raise
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
    if last_error:
        raise last_error
    raise RuntimeError("PDF 下載未完成")


def try_download_from_pdf_controls(page, output_path: Path) -> bool:
    selectors = [
        "a:has-text('PDF')",
        "button:has-text('PDF')",
        "a:has-text('Download')",
        "button:has-text('Download')",
        "a[download]",
        "a[title*='download' i]",
        "button[title*='download' i]",
        "a[aria-label*='download' i]",
        "button[aria-label*='download' i]",
        "a[href*='cloudfront.net/view']",
        "a[href*='.pdf']",
    ]

    for selector in selectors:
        loc = page.locator(selector)
        count = min(loc.count(), 5)
        if count == 0:
            continue
        for i in range(count):
            target = loc.nth(i)
            try:
                with page.expect_download(timeout=5000) as download_info:
                    target.click(force=True)
                download = download_info.value
                download.save_as(str(output_path))
                if is_usable_pdf(output_path):
                    return True
                output_path.unlink(missing_ok=True)
            except Exception:
                try:
                    with page.expect_popup(timeout=5000) as popup_info:
                        target.click(force=True)
                    popup = popup_info.value
                    popup.wait_for_load_state("domcontentloaded", timeout=5000)
                    return False
                except Exception:
                    continue
    return False
