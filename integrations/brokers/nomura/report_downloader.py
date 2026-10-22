import argparse
import json
import logging
import re
import sys
import time
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright

from backend.runtime import browser_launch_options

CONFIG_PATH = Path(__file__).parent / "config.json"

DEFAULT_SELECTORS = {
    "search_input": "input[placeholder*='Search' i]",
    "search_results_ready_candidates": [
        "text=LATEST RESEARCH",
        "text=US Daily Commentary",
        "a:has-text('US Daily Commentary - Review & Preview')",
    ],
    "result_title_links": [
        "a:has-text('US Daily Commentary - Review & Preview')",
        "a:has-text('US Daily Commentary')",
    ],
    "detail_title_candidates": [
        "h1:has-text('US Daily Commentary')",
        "h2:has-text('US Daily Commentary')",
        "text=US Daily Commentary",
    ],
    "pdf_button_candidates": [
        "a:has-text('PDF')",
        "button:has-text('PDF')",
        "a[aria-label*='pdf' i]",
        "button[aria-label*='pdf' i]",
        "a[title*='pdf' i]",
        "button[title*='pdf' i]",
        "a[href*='.pdf' i]",
    ],
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Nomura US Daily Commentary auto downloader"
    )
    parser.add_argument(
        "--init-session", action="store_true", help="初始化或更新登入狀態"
    )
    parser.add_argument("--show-browser", action="store_true", help="顯示瀏覽器視窗")
    parser.add_argument(
        "--target-date", type=str, default="", help="指定目標日期，格式 YYYY-MM-DD"
    )
    return parser.parse_args()


def load_config() -> Dict[str, Any]:
    if not CONFIG_PATH.exists():
        raise FileNotFoundError(f"找不到設定檔：{CONFIG_PATH}")

    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        config = json.load(f)

    merged = DEFAULT_SELECTORS.copy()
    merged.update(config.get("selectors", {}))
    config["selectors"] = merged

    config.setdefault("headless", True)
    config.setdefault("timeout_ms", 30000)
    config.setdefault("download_timeout_ms", 60000)
    config.setdefault("session_init_timeout_ms", 300000)
    config.setdefault(
        "expected_keywords", ["US Daily Commentary", "LATEST RESEARCH", "Americas"]
    )
    from integrations.brokers.runtime_paths import broker_runtime_paths

    config.update(broker_runtime_paths("nomura"))
    return config


def ensure_dirs(config: Dict[str, Any]) -> None:
    for key in ["download_dir", "log_dir", "state_dir", "user_data_dir"]:
        Path(config[key]).mkdir(parents=True, exist_ok=True)


def setup_logging(config: Dict[str, Any]) -> None:
    log_file = Path(config["log_dir"]) / f"nomura_{datetime.now():%Y-%m-%d}.log"
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(message)s",
        handlers=[
            logging.FileHandler(log_file, encoding="utf-8-sig"),
            logging.StreamHandler(sys.stdout),
        ],
        force=True,
    )


def load_history(history_path: Path) -> Dict[str, Any]:
    if not history_path.exists():
        return {"downloaded_reports": []}
    with open(history_path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_history(history_path: Path, history: Dict[str, Any]) -> None:
    history_path.parent.mkdir(parents=True, exist_ok=True)
    with open(history_path, "w", encoding="utf-8") as f:
        json.dump(history, f, ensure_ascii=False, indent=2)


def normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip()


def sanitize_filename(text: str) -> str:
    text = normalize_text(text)
    text = re.sub(r'[\\/*?"<>|:]+', "", text)
    text = text.replace("&", "and")
    text = text.replace("-", " ")
    text = re.sub(r"\s+", "_", text).strip("_")
    return text


def nth_weekday_of_month(year: int, month: int, weekday: int, n: int) -> date:
    first_day = date(year, month, 1)
    offset = (weekday - first_day.weekday()) % 7
    return first_day + timedelta(days=offset + (n - 1) * 7)


def last_weekday_of_month(year: int, month: int, weekday: int) -> date:
    if month == 12:
        next_month = date(year + 1, 1, 1)
    else:
        next_month = date(year, month + 1, 1)
    last_day = next_month - timedelta(days=1)
    offset = (last_day.weekday() - weekday) % 7
    return last_day - timedelta(days=offset)


def observed_holiday(d: date) -> date:
    if d.weekday() == 5:
        return d - timedelta(days=1)
    if d.weekday() == 6:
        return d + timedelta(days=1)
    return d


def get_us_market_holidays(year: int) -> set[date]:
    holidays = set()
    holidays.add(observed_holiday(date(year, 1, 1)))
    holidays.add(nth_weekday_of_month(year, 1, 0, 3))
    holidays.add(nth_weekday_of_month(year, 2, 0, 3))
    holidays.add(last_weekday_of_month(year, 5, 0))
    if year >= 2022:
        holidays.add(observed_holiday(date(year, 6, 19)))
    holidays.add(observed_holiday(date(year, 7, 4)))
    holidays.add(nth_weekday_of_month(year, 9, 0, 1))
    holidays.add(nth_weekday_of_month(year, 11, 3, 4))
    holidays.add(observed_holiday(date(year, 12, 25)))
    return holidays


def is_us_market_holiday(d: date) -> bool:
    return d in get_us_market_holidays(d.year)


def get_previous_business_day(today: Optional[date] = None) -> date:
    if today is None:
        today = datetime.today().date()
    candidate = today - timedelta(days=1)
    while candidate.weekday() >= 5 or is_us_market_holiday(candidate):
        candidate -= timedelta(days=1)
    return candidate


def parse_target_date(raw: str) -> Optional[date]:
    raw = (raw or "").strip()
    if not raw:
        return None
    return datetime.strptime(raw, "%Y-%m-%d").date()


def already_downloaded_for_business_date(
    history: Dict[str, Any], target_date: date
) -> bool:
    key = target_date.isoformat()
    return any(
        item.get("business_date") == key
        for item in history.get("downloaded_reports", [])
    )


def add_history_item(
    history: Dict[str, Any], business_date: date, report_title: str, file_path: str
) -> None:
    history.setdefault("downloaded_reports", []).append(
        {
            "business_date": business_date.isoformat(),
            "title": report_title,
            "file_path": file_path,
            "downloaded_at": datetime.now().isoformat(timespec="seconds"),
        }
    )


def save_debug_screenshot(page, config: Dict[str, Any], name: str) -> None:
    try:
        debug_dir = Path(config["log_dir"]) / "screenshots"
        debug_dir.mkdir(parents=True, exist_ok=True)
        file_path = debug_dir / f"nomura_{datetime.now():%Y%m%d_%H%M%S}_{name}.png"
        page.screenshot(path=str(file_path), full_page=True)
        logging.info(f"已保存除錯截圖：{file_path}")
    except Exception as e:
        logging.warning(f"保存截圖失敗：{e}")


def save_debug_html(page, config: Dict[str, Any], name: str) -> None:
    try:
        debug_dir = Path(config["log_dir"]) / "html"
        debug_dir.mkdir(parents=True, exist_ok=True)
        file_path = debug_dir / f"nomura_{datetime.now():%Y%m%d_%H%M%S}_{name}.html"
        file_path.write_text(page.content(), encoding="utf-8")
        logging.info(f"已保存除錯 HTML：{file_path}")
    except Exception as e:
        logging.warning(f"保存 HTML 失敗：{e}")


def launch_context(playwright, config: Dict[str, Any], show_browser: bool):
    headless = False if show_browser else config["headless"]
    return playwright.chromium.launch_persistent_context(
        **browser_launch_options(),
        user_data_dir=config["user_data_dir"],
        headless=headless,
        accept_downloads=True,
    )


def get_or_create_page(context):
    return context.pages[0] if context.pages else context.new_page()


def open_homepage(page, config: Dict[str, Any]) -> None:
    logging.info("開啟 Nomura 搜尋結果頁")
    timeout_ms = config["timeout_ms"]
    last_error = None

    for attempt in range(1, 3):
        try:
            logging.info(f"首頁載入嘗試第 {attempt} 次（domcontentloaded）")
            page.goto(
                config["portal_url"], wait_until="domcontentloaded", timeout=timeout_ms
            )
            page.wait_for_timeout(2500)
            return
        except PlaywrightTimeoutError as e:
            last_error = e
            logging.warning(
                f"首頁載入第 {attempt} 次等待 domcontentloaded 逾時，目前 URL：{page.url}"
            )
            try:
                logging.info(f"首頁載入嘗試第 {attempt} 次 fallback（commit）")
                page.goto(config["portal_url"], wait_until="commit", timeout=timeout_ms)
                page.wait_for_timeout(2500)
                return
            except PlaywrightTimeoutError as e2:
                last_error = e2
                logging.warning(
                    f"首頁載入第 {attempt} 次 fallback（commit）仍逾時，目前 URL：{page.url}"
                )
                if attempt < 2:
                    page.wait_for_timeout(5000)
            except Exception as e2:
                last_error = e2
                logging.warning(f"首頁載入第 {attempt} 次 fallback（commit）失敗：{e2}")
                if attempt < 2:
                    page.wait_for_timeout(5000)
        except Exception as e:
            last_error = e
            logging.warning(f"首頁載入第 {attempt} 次失敗：{e}")
            if attempt < 2:
                page.wait_for_timeout(5000)

    if last_error:
        raise last_error


def is_expected_results_page(page, config: Dict[str, Any]) -> bool:
    selectors = config["selectors"]
    for selector in selectors["search_results_ready_candidates"]:
        try:
            loc = page.locator(selector).first
            if loc.count() > 0 and loc.is_visible():
                return True
        except Exception:
            continue

    try:
        body_text = normalize_text(page.locator("body").inner_text(timeout=2000))
        return all(
            keyword in body_text for keyword in config.get("expected_keywords", [])
        )
    except Exception:
        return False


def wait_for_expected_results_page(
    page, config: Dict[str, Any], timeout_ms: int, success_log: str
) -> bool:
    start = time.time()
    last_url = ""
    while (time.time() - start) * 1000 < timeout_ms:
        try:
            if page.url != last_url:
                last_url = page.url
                logging.info(f"目前頁面：{last_url}")
        except Exception:
            pass

        if is_expected_results_page(page, config):
            logging.info(success_log)
            return True

        page.wait_for_timeout(2000)
    return False


def wait_for_manual_session_ready(page, config: Dict[str, Any]) -> bool:
    timeout_ms = config["session_init_timeout_ms"]
    logging.info("請在打開的瀏覽器中先確認 VPN 已連線，再手動完成 Nomura 登入。")
    logging.info("完成後請回到搜尋結果頁；程式會自動偵測是否到達預期頁面。")
    logging.info(f"最長等待 {timeout_ms // 1000} 秒。")

    if wait_for_expected_results_page(
        page, config, timeout_ms, "已偵測到預期搜尋結果頁，登入狀態可使用。"
    ):
        save_debug_screenshot(page, config, "init_session_success")
        return True

    logging.warning("等待手動登入逾時。")
    save_debug_screenshot(page, config, "init_session_timeout")
    save_debug_html(page, config, "init_session_timeout")
    return False


def ensure_session_ready(page, config: Dict[str, Any], init_session: bool) -> bool:
    open_homepage(page, config)

    # Nomura 有時會先經過幾次 redirect / React hydration，非 init 模式也先多等一下
    if wait_for_expected_results_page(
        page, config, 25000, "已使用既有登入狀態進入預期搜尋結果頁。"
    ):
        save_debug_screenshot(page, config, "existing_session_ok")
        return True

    save_debug_screenshot(page, config, "session_not_ready")
    save_debug_html(page, config, "session_not_ready")

    if init_session:
        return wait_for_manual_session_ready(page, config)

    logging.warning(
        "目前無法直接進入 Nomura 預期搜尋結果頁，可能是 VPN / 登入狀態失效，或頁面仍在 redirect。"
    )
    logging.warning("請先執行：python nomura_main.py --init-session --show-browser")
    return False


def extract_title_and_date(text: str) -> Tuple[str, Optional[date]]:
    title = normalize_text(text)
    title_date = None

    patterns = [
        r"\b(JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC)\.?\s+(\d{1,2}),?\s+(\d{4})\b",
        r"\b(\d{4})-(\d{2})-(\d{2})\b",
        r"\b(January|February|March|April|May|June|July|August|September|October|November|December)\s+(\d{1,2}),?\s+(\d{4})\b",
    ]

    for pattern in patterns:
        m = re.search(pattern, title, flags=re.I)
        if not m:
            continue
        try:
            if len(m.groups()) == 3 and m.group(1).isdigit():
                title_date = datetime.strptime("-".join(m.groups()), "%Y-%m-%d").date()
            else:
                raw = " ".join(m.groups())
                raw = raw.replace(".", "")
                try:
                    title_date = datetime.strptime(raw, "%b %d %Y").date()
                except ValueError:
                    title_date = datetime.strptime(raw, "%B %d %Y").date()
            break
        except Exception:
            continue

    return title, title_date


def find_best_report_link(page, config: Dict[str, Any], target_date: date):
    selectors = config["selectors"]
    candidates = []

    # 優先從卡片抓取標題 + 卡片日期，避免標題本身沒有日期時誤選第一筆
    try:
        links = page.locator("a[href*='/research/japi/publication/']")
        for i in range(links.count()):
            link = links.nth(i)
            if not link.is_visible():
                continue
            text = normalize_text(link.inner_text(timeout=1500))
            if "US Daily Commentary" not in text:
                continue

            title, detected_date = extract_title_and_date(text)
            try:
                card = link.locator("xpath=ancestor::div[contains(@class,'card')][1]")
                card_text = (
                    normalize_text(card.inner_text(timeout=1500))
                    if card.count() > 0
                    else ""
                )
                if not detected_date:
                    _, detected_date = extract_title_and_date(card_text)
            except Exception:
                pass

            candidates.append((link, title, detected_date))
    except Exception:
        pass

    if not candidates:
        for selector in selectors["result_title_links"]:
            try:
                locator = page.locator(selector)
                count = locator.count()
                for i in range(count):
                    link = locator.nth(i)
                    if not link.is_visible():
                        continue
                    text = normalize_text(link.inner_text(timeout=1500))
                    if "US Daily Commentary" not in text:
                        continue
                    title, detected_date = extract_title_and_date(text)
                    candidates.append((link, title, detected_date))
            except Exception:
                continue

    exact_date = [x for x in candidates if x[2] == target_date]
    if exact_date:
        logging.info(
            f"找到目標日期報告：{exact_date[0][1]} | {target_date.isoformat()}"
        )
        return exact_date[0][0], exact_date[0][1]

    if candidates:
        logging.info(
            f"未精準匹配到 {target_date.isoformat()}，先使用第一筆候選：{candidates[0][1]}"
        )
        return candidates[0][0], candidates[0][1]

    return None, None


def open_report_detail(page, report_link):
    logging.info("進入報告詳情頁")
    try:
        href = report_link.get_attribute("href") or ""
        with page.context.expect_page(timeout=5000) as new_page_info:
            report_link.click()
        detail_page = new_page_info.value
        detail_page.wait_for_load_state("domcontentloaded")
        detail_page.wait_for_timeout(2500)
        logging.info(f"已於新分頁開啟報告詳情頁：{detail_page.url}")
        return detail_page
    except Exception:
        try:
            href = report_link.get_attribute("href") or ""
            if href:
                detail_page = page.context.new_page()
                detail_page.goto(href, wait_until="domcontentloaded")
                detail_page.wait_for_timeout(2500)
                logging.info(f"已直接開啟報告詳情頁：{detail_page.url}")
                return detail_page
        except Exception:
            pass

    try:
        report_link.click()
        page.wait_for_load_state("domcontentloaded")
        page.wait_for_timeout(2500)
        logging.info(f"已於原分頁開啟報告詳情頁：{page.url}")
        return page
    except Exception:
        return None


def verify_detail_page(page, config: Dict[str, Any]) -> bool:
    selectors = config["selectors"]
    for selector in selectors["detail_title_candidates"]:
        try:
            loc = page.locator(selector).first
            if loc.count() > 0 and loc.is_visible():
                return True
        except Exception:
            continue

    try:
        body = normalize_text(page.locator("body").inner_text(timeout=2000))
        return "US Daily Commentary" in body and (
            "Review & Preview" in body or "Research Analysts" in body
        )
    except Exception:
        return False


def try_download_from_locator(
    page, locator, output_file: Path, timeout_ms: int
) -> bool:
    try:
        with page.expect_download(timeout=timeout_ms) as download_info:
            locator.click()
        download = download_info.value
        download.save_as(str(output_file))
        logging.info(f"下載完成：{output_file}")
        return True
    except PlaywrightTimeoutError:
        return False
    except Exception:
        return False


def save_bytes_to_file(data: bytes, output_file: Path) -> bool:
    try:
        output_file.parent.mkdir(parents=True, exist_ok=True)
        output_file.write_bytes(data)
        logging.info(f"下載完成：{output_file}")
        return True
    except Exception as e:
        logging.warning(f"寫入檔案失敗：{e}")
        return False


def try_download_via_href(page, locator, output_file: Path) -> bool:
    try:
        href = (locator.get_attribute("href") or "").strip()
        if not href or href.lower().startswith("javascript:") or href == "#":
            return False
        return download_pdf_from_url(page, href, output_file)
    except Exception:
        return False
    return False


def download_pdf_from_url(page, href: str, output_file: Path) -> bool:
    try:
        resolved = urllib.request.urljoin(page.url, href)
        cookies = page.context.cookies()
        opener = urllib.request.build_opener()
        cookie_header = "; ".join(
            [
                f"{c['name']}={c['value']}"
                for c in cookies
                if c.get("name") and c.get("value")
            ]
        )
        headers = {
            "User-Agent": page.evaluate("() => navigator.userAgent"),
            "Referer": page.url,
        }
        if cookie_header:
            headers["Cookie"] = cookie_header

        req = urllib.request.Request(resolved, headers=headers)
        with opener.open(req, timeout=60) as resp:
            content_type = (resp.headers.get("Content-Type") or "").lower()
            data = resp.read()
            if (
                b"%PDF" in data[:20]
                or "application/pdf" in content_type
                or resolved.lower().endswith(".file")
            ):
                return save_bytes_to_file(data, output_file)
    except Exception as e:
        logging.warning(f"直接下載 PDF URL 失敗：{href} | {e}")
        return False
    return False


def click_pdf_and_download(page, config: Dict[str, Any], output_file: Path) -> bool:
    logging.info("嘗試點擊 PDF 下載按鈕")

    # 方案 0：直接使用已知 DOM id / 明確 PDF URL
    try:
        direct_btn = page.locator("#pdf-download-btn").first
        if direct_btn.count() > 0:
            href = (direct_btn.get_attribute("href") or "").strip()
            if href:
                logging.info(f"已找到 pdf-download-btn：{href}")
                if download_pdf_from_url(page, href, output_file):
                    return True
    except Exception:
        pass

    # 方案 1：從 inline script 抓 setDownloadLink / publication xxx.file
    try:
        html = page.content()
        patterns = [
            r'id=["\']pdf-download-btn["\'][^>]*href=["\']([^"\']+\.file[^"\']*)["\']',
            r"publication/\d+\.file",
        ]
        for pattern in patterns:
            matches = re.findall(pattern, html, flags=re.I)
            for match in matches:
                href = match if isinstance(match, str) else match[0]
                if href:
                    logging.info(f"已從 HTML 抓到 PDF URL：{href}")
                    if download_pdf_from_url(page, href, output_file):
                        return True
    except Exception:
        pass

    # 方案 2：走 selector 候選
    for selector in config["selectors"]["pdf_button_candidates"]:
        try:
            locator = page.locator(selector)
            if locator.count() == 0:
                continue
            for i in range(locator.count()):
                btn = locator.nth(i)
                if not btn.is_visible():
                    continue
                if try_download_from_locator(
                    page, btn, output_file, config["download_timeout_ms"]
                ):
                    return True
                if try_download_via_href(page, btn, output_file):
                    return True
        except Exception:
            continue

    logging.info("改用全頁連結掃描可能的 PDF URL")
    try:
        anchors = page.locator("a")
        for i in range(anchors.count()):
            a = anchors.nth(i)
            href = (a.get_attribute("href") or "").lower()
            text = normalize_text(a.inner_text(timeout=500)).lower()
            title = (a.get_attribute("title") or "").lower()
            if (
                ".pdf" in href
                or ".file" in href
                or "pdf" in href
                or text == "pdf"
                or "open pdf" in title
            ):
                if try_download_via_href(page, a, output_file):
                    return True
    except Exception:
        pass

    logging.warning("PDF 下載未成功，可能需要依實際 HTML 微調 selector")
    return False


def build_output_filename(target_date: date, report_title: str) -> str:
    return f"Nomura_US_Daily_{target_date:%Y%m%d}.pdf"


def run_download(page, config: Dict[str, Any], target_date: date) -> Tuple[bool, str]:
    history_path = Path(config["history_file"])
    history = load_history(history_path)

    logging.info(f"目標工作日：{target_date.isoformat()}")

    if already_downloaded_for_business_date(history, target_date):
        return True, f"[跳過] {target_date.isoformat()} 報告已下載過"

    report_link, report_title = find_best_report_link(page, config, target_date)
    if not report_link:
        save_debug_screenshot(page, config, "report_not_found")
        save_debug_html(page, config, "report_not_found")
        return False, "[失敗] 搜尋結果頁找不到 US Daily Commentary 報告"

    detail_page = open_report_detail(page, report_link)
    if not detail_page:
        save_debug_screenshot(page, config, "open_detail_failed")
        return False, "[失敗] 無法進入報告詳情頁"

    if not verify_detail_page(detail_page, config):
        save_debug_screenshot(detail_page, config, "detail_unexpected")
        save_debug_html(detail_page, config, "detail_unexpected")
        return False, "[失敗] 登入後詳情頁不符合預期，請補充最新截圖或 HTML"

    output_file = Path(config["download_dir"]) / build_output_filename(
        target_date, report_title
    )
    if output_file.exists():
        add_history_item(history, target_date, report_title, str(output_file))
        save_history(history_path, history)
        return True, f"[完成] 檔案已存在，無需重抓：{output_file}"

    if not click_pdf_and_download(detail_page, config, output_file):
        save_debug_screenshot(detail_page, config, "pdf_download_failed")
        save_debug_html(detail_page, config, "pdf_download_failed")
        return False, "[失敗] 找到報告但無法下載 PDF，可能需要補 HTML 或更精準截圖"

    add_history_item(history, target_date, report_title, str(output_file))
    save_history(history_path, history)
    return True, f"[完成] 已下載報告：{output_file}"


def main() -> None:
    args = parse_args()
    config = load_config()
    ensure_dirs(config)
    setup_logging(config)

    target_date = parse_target_date(args.target_date) or get_previous_business_day()

    logging.info("=== NOMURA 任務開始 ===")
    logging.info(f"模式：{'初始化登入狀態' if args.init_session else '手動執行下載'}")

    with sync_playwright() as p:
        context = launch_context(
            p, config, show_browser=(args.show_browser or args.init_session)
        )
        page = get_or_create_page(context)

        try:
            if not ensure_session_ready(page, config, init_session=args.init_session):
                return

            if args.init_session:
                logging.info("登入狀態初始化完成。")
                return

            ok, message = run_download(page, config, target_date)
            if ok:
                logging.info(message)
            else:
                logging.warning(message)
        except Exception as e:
            logging.exception(f"執行失敗：{e}")
            save_debug_screenshot(page, config, "unexpected_error")
            save_debug_html(page, config, "unexpected_error")
        finally:
            context.close()
            logging.info("=== NOMURA 任務結束 ===")


if __name__ == "__main__":
    main()
