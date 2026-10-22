import argparse
import json
import logging
import re
import sys
import time
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright

from backend.runtime import browser_launch_options

CONFIG_PATH = Path(__file__).parent / "config.json"

DEFAULT_SELECTORS = {
    "search_input": 'input[placeholder*="Search for keywords"]',
    "search_button": 'button:has-text("Search")',
    "sort_recent": "text=Recent",
    "result_links": "a",
    "pdf_button_candidates": [
        'button[aria-label*="pdf" i]',
        'a[aria-label*="pdf" i]',
        'button[title*="pdf" i]',
        'a[title*="pdf" i]',
        'button[aria-label*="download" i]',
        'a[aria-label*="download" i]',
        'button[title*="download" i]',
        'a[title*="download" i]',
        'button:has-text("PDF")',
        'a:has-text("PDF")',
        'button:has-text("Download")',
        'a:has-text("Download")',
    ],
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Morgan Stanley report auto downloader"
    )
    parser.add_argument(
        "--init-session", action="store_true", help="首次建立或更新登入狀態"
    )
    parser.add_argument(
        "--show-browser", action="store_true", help="強制顯示瀏覽器視窗"
    )
    return parser.parse_args()


def load_config() -> Dict[str, Any]:
    if not CONFIG_PATH.exists():
        raise FileNotFoundError(f"找不到設定檔：{CONFIG_PATH}")
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        config = json.load(f)

    if "selectors" not in config:
        config["selectors"] = DEFAULT_SELECTORS
    else:
        merged = DEFAULT_SELECTORS.copy()
        merged.update(config["selectors"])
        config["selectors"] = merged

    config.setdefault("headless", True)
    config.setdefault("timeout_ms", 30000)
    config.setdefault("download_timeout_ms", 60000)
    config.setdefault("session_init_timeout_ms", 300000)

    from integrations.brokers.runtime_paths import broker_runtime_paths

    config.update(broker_runtime_paths("ms"))
    return config


def ensure_dirs(config: Dict[str, Any]) -> None:
    Path(config["download_dir"]).mkdir(parents=True, exist_ok=True)
    Path(config["log_dir"]).mkdir(parents=True, exist_ok=True)
    Path(config["state_dir"]).mkdir(parents=True, exist_ok=True)
    Path(config["user_data_dir"]).mkdir(parents=True, exist_ok=True)


def setup_logging(config: Dict[str, Any]) -> None:
    log_file = Path(config["log_dir"]) / f"{datetime.now():%Y-%m-%d}.log"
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
    text = text.replace(":", "")
    text = re.sub(r'[\\/*?"<>|]+', "", text)
    text = text.replace(",", "")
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


def describe_skipped_non_business_days(today: date, target_date: date) -> List[str]:
    skipped = []
    candidate = today - timedelta(days=1)
    while candidate > target_date:
        if candidate.weekday() >= 5:
            skipped.append(f"{candidate.isoformat()} 週末")
        elif is_us_market_holiday(candidate):
            skipped.append(f"{candidate.isoformat()} 美國市場假日")
        candidate -= timedelta(days=1)
    return skipped


def build_target_prefix(target_date: date) -> str:
    return f"{target_date.strftime('%B')} {target_date.day}:"


def build_output_filename(target_date: date, report_title: str) -> str:
    return f"Global Macro Commentary_{target_date:%Y%m%d}.pdf"


def already_downloaded_for_business_date(
    history: Dict[str, Any], target_date: date
) -> bool:
    target_key = target_date.isoformat()
    for item in history.get("downloaded_reports", []):
        if item.get("business_date") == target_key:
            return True
    return False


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
        file_path = debug_dir / f"{datetime.now():%Y%m%d_%H%M%S}_{name}.png"
        page.screenshot(path=str(file_path), full_page=True)
        logging.info(f"已保存除錯截圖：{file_path}")
    except Exception as e:
        logging.warning(f"保存截圖失敗：{e}")


def launch_context(playwright, config: Dict[str, Any], show_browser: bool):
    headless = False if show_browser else config["headless"]
    context = playwright.chromium.launch_persistent_context(
        **browser_launch_options(),
        user_data_dir=config["user_data_dir"],
        headless=headless,
        accept_downloads=True,
    )
    return context


def get_or_create_page(context):
    return context.pages[0] if context.pages else context.new_page()


def open_homepage(page, config: Dict[str, Any]) -> None:
    logging.info("開啟 Morgan Stanley Research Portal")
    page.goto(
        config["portal_url"],
        wait_until="domcontentloaded",
        timeout=config["timeout_ms"],
    )
    page.wait_for_timeout(1500)


def is_search_ready(page, config: Dict[str, Any]) -> bool:
    selector = config["selectors"]["search_input"]
    try:
        page.locator(selector).first.wait_for(state="visible", timeout=5000)
        return True
    except Exception:
        return False


def wait_for_manual_session_ready(page, config: Dict[str, Any]) -> bool:
    timeout_ms = config["session_init_timeout_ms"]
    start = time.time()
    logging.info(
        "目前尚未進入搜尋首頁，請在打開的瀏覽器中手動完成 Access Verification / 登入。"
    )
    logging.info(
        f"最長等待 {timeout_ms // 1000} 秒，完成後程式會自動偵測並保存登入狀態。"
    )

    while (time.time() - start) * 1000 < timeout_ms:
        if is_search_ready(page, config):
            logging.info("已偵測到搜尋框，登入狀態已可使用。")
            return True
        page.wait_for_timeout(2000)

    logging.warning("等待手動登入逾時。")
    return False


def ensure_session_ready(page, config: Dict[str, Any], init_session: bool) -> bool:
    open_homepage(page, config)

    if is_search_ready(page, config):
        logging.info("已使用既有登入狀態進入首頁。")
        return True

    save_debug_screenshot(page, config, "session_not_ready")

    if init_session:
        return wait_for_manual_session_ready(page, config)

    logging.warning("目前無法直接進入搜尋首頁，可能是登入狀態失效。")
    logging.warning("請先執行：python main.py --init-session --show-browser")
    return False


def perform_search(page, config: Dict[str, Any]) -> None:
    selectors = config["selectors"]
    keyword = config["search_keyword"]

    logging.info(f"輸入搜尋關鍵字：{keyword}")
    page.locator(selectors["search_input"]).first.wait_for(
        state="visible", timeout=config["timeout_ms"]
    )
    page.locator(selectors["search_input"]).first.fill(keyword)
    page.locator(selectors["search_button"]).first.click()
    page.wait_for_load_state("domcontentloaded")
    page.wait_for_timeout(2500)

    # 優先切到 Recent，避免結果因 Relevance 導致舊報告排序太後面
    try:
        recent = page.locator(selectors["sort_recent"]).first
        if recent.count() > 0 and recent.is_visible():
            recent.click()
            page.wait_for_load_state("domcontentloaded")
            page.wait_for_timeout(2000)
            logging.info("已切換排序為 Recent")
    except Exception:
        logging.info("未切換排序為 Recent，將沿用目前排序")

    logging.info("已送出搜尋")


def find_target_report_link(page, config: Dict[str, Any], target_prefix: str):
    selectors = config["selectors"]
    logging.info(f"開始掃描搜尋結果，目標標題前綴：{target_prefix}")

    page.wait_for_timeout(2000)

    # 方案 1：搜尋結果卡片的標題通常是 h3/h2 文字，先找文字節點再往上找連結
    title_nodes = page.locator(f"text=/{re.escape(target_prefix)}/i")
    title_count = title_nodes.count()
    for i in range(title_count):
        try:
            node = title_nodes.nth(i)
            title = normalize_text(node.inner_text(timeout=1500))
            if not title.startswith(target_prefix):
                continue

            card = node.locator("xpath=ancestor::*[self::div or self::article][1]")
            card_text = (
                normalize_text(card.inner_text(timeout=1500))
                if card.count() > 0
                else ""
            )
            if "Global Macro Commentary" not in card_text:
                continue

            clickable = node.locator("xpath=ancestor-or-self::a[1]")
            if clickable.count() == 0 and card.count() > 0:
                clickable = card.locator("a").first

            if clickable.count() > 0:
                logging.info(f"找到目標報告（結果卡片匹配）：{title}")
                return clickable.first, title
        except Exception:
            continue

    # 方案 2：直接找包含標題的 a 標籤
    direct_link = page.locator(f'a:has-text("{target_prefix}")')
    if direct_link.count() > 0:
        for i in range(direct_link.count()):
            try:
                link = direct_link.nth(i)
                title = normalize_text(link.inner_text(timeout=1500))
                container = link.locator(
                    "xpath=ancestor::*[self::div or self::article][1]"
                )
                container_text = (
                    normalize_text(container.inner_text(timeout=1500))
                    if container.count() > 0
                    else ""
                )
                if (
                    title.startswith(target_prefix)
                    and "Global Macro Commentary" in container_text
                ):
                    logging.info(f"找到目標報告（直接連結匹配）：{title}")
                    return link, title
            except Exception:
                continue

    # 方案 3：回退到掃描所有 a 標籤
    links = page.locator(selectors["result_links"])
    count = links.count()
    matched = []
    for i in range(count):
        try:
            link = links.nth(i)
            text = normalize_text(link.inner_text(timeout=1000))
            if not text:
                continue
            if target_prefix in text or text.startswith(target_prefix):
                matched.append((i, text))
        except Exception:
            continue

    if not matched:
        logging.warning("未找到符合前一工作日的標題")
        return None, None

    idx, title = matched[0]
    logging.info(f"找到目標報告（全頁連結掃描）：{title}")
    return links.nth(idx), title


NEGATIVE_TERMS = [
    "directory",
    "who covers what",
    "disclaimer",
    "disclosure",
    "user guide",
    "privacy",
    "terms",
    "contact",
    "analyst listing",
    "help",
    "cookie",
    "accessibility",
]


def is_negative_element(el) -> bool:
    try:
        attrs = [
            el.get_attribute("href") or "",
            el.get_attribute("title") or "",
            el.get_attribute("aria-label") or "",
            el.inner_text(timeout=500) or "",
        ]
        combined = " ".join(attrs).lower()
        return any(term in combined for term in NEGATIVE_TERMS)
    except Exception:
        return False


def is_valid_report_pdf(pdf_path: Path, expected_title: str) -> bool:
    try:
        from pypdf import PdfReader

        if not pdf_path.exists() or pdf_path.stat().st_size < 1000:
            return False
        reader = PdfReader(pdf_path)
        if not reader.pages:
            return False
        text = "\n".join(page.extract_text() or "" for page in reader.pages[:3]).lower()
        if "global cross-asset directory" in text or "who covers what" in text:
            logging.warning(
                "下載檔案屬於研究員名錄 (Global Cross-Asset Directory)，非研究報告內文，予以排除"
            )
            return False
        if "morgan stanley" not in text and "morganstanley" not in text:
            logging.warning("下載檔案未包含 Morgan Stanley 券商標識")
            return False
        tokens = [
            t
            for t in re.findall(r"[a-z]{4,}", expected_title.lower())
            if t
            not in (
                "barclays",
                "morgan",
                "stanley",
                "nomura",
                "research",
                "report",
                "global",
                "daily",
            )
        ]
        if tokens:
            matches = sum(t in text for t in set(tokens))
            if matches < max(1, round(len(set(tokens)) * 0.5)):
                logging.warning(
                    f"PDF 內容與標題關鍵字匹配不足 (匹配 {matches}/{len(tokens)}: {tokens})，繼續尋找相符的下載來源"
                )
                return False
        return True
    except Exception as e:
        logging.warning(f"PDF 內容核驗失敗: {e}")
        return False


def open_report_detail(page, report_link):
    logging.info("進入報告詳情頁")
    initial_pages = set(page.context.pages)
    report_link.click()
    page.wait_for_timeout(2000)
    new_pages = set(page.context.pages) - initial_pages
    if new_pages:
        active_page = list(new_pages)[0]
        active_page.wait_for_load_state("domcontentloaded")
        active_page.wait_for_timeout(2500)
        logging.info(f"報告已於新分頁開啟：{active_page.url}")
        return active_page
    page.wait_for_load_state("domcontentloaded")
    page.wait_for_timeout(2500)
    return page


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
        href = locator.get_attribute("href")
        if not href:
            return False
        href = href.strip()
        if not href:
            return False

        # javascript: / # 無法直接下載
        if href.lower().startswith("javascript:") or href == "#":
            return False

        full_url = page.url if href.startswith("data:") else page.url
        resolved = urllib.request.urljoin(full_url, href)

        # data URL 先不處理
        if resolved.startswith("data:"):
            return False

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
            if b"%PDF" in data[:20] or "application/pdf" in content_type:
                return save_bytes_to_file(data, output_file)
    except Exception:
        return False
    return False


def click_pdf_and_download(
    page, config: Dict[str, Any], output_file: Path, report_title: str = ""
) -> bool:
    selectors = config["selectors"]
    candidates = selectors["pdf_button_candidates"]
    temp_file = output_file.with_suffix(".tmp.pdf")

    logging.info("嘗試點擊 PDF 下載按鈕")

    # 方案 1：先用常見屬性 selector 嘗試 click download
    for selector in candidates:
        try:
            locator = page.locator(selector)
            if locator.count() == 0:
                continue

            for i in range(locator.count()):
                btn = locator.nth(i)
                try:
                    if not btn.is_visible() or is_negative_element(btn):
                        continue
                    downloaded = False
                    if try_download_from_locator(
                        page, btn, temp_file, config["download_timeout_ms"]
                    ):
                        downloaded = True
                    elif try_download_via_href(page, btn, temp_file):
                        downloaded = True
                    if downloaded:
                        if is_valid_report_pdf(temp_file, report_title):
                            temp_file.replace(output_file)
                            logging.info(f"下載完成且內容驗證通過：{output_file}")
                            return True
                        else:
                            temp_file.unlink(missing_ok=True)
                except Exception:
                    continue
        except Exception:
            continue

    # 方案 2：依報告標題下方的圓形圖示列做位置啟發式判斷
    logging.info("改用圖示列位置啟發式嘗試 PDF 按鈕")
    clickables = page.locator("button, a")
    icon_candidates = []
    try:
        total = clickables.count()
        for i in range(total):
            try:
                item = clickables.nth(i)
                if not item.is_visible() or is_negative_element(item):
                    continue
                box = item.bounding_box()
                if not box:
                    continue
                if not (350 <= box["x"] <= 980 and 180 <= box["y"] <= 460):
                    continue
                if not (20 <= box["width"] <= 80 and 20 <= box["height"] <= 80):
                    continue
                text = normalize_text(item.inner_text(timeout=500))
                if len(text) > 4:
                    continue
                icon_candidates.append((i, box["x"], box["y"], item))
            except Exception:
                continue
    except Exception:
        pass

    icon_candidates.sort(key=lambda x: (round(x[2] / 10), x[1]))
    if icon_candidates:
        logging.info(
            "已找到圖示列候選按鈕，將優先嘗試由左至右第 2 顆（依截圖判斷為 PDF）"
        )
        ordered = []
        if len(icon_candidates) >= 2:
            ordered.append(icon_candidates[1][3])
        ordered.extend([x[3] for idx, x in enumerate(icon_candidates) if idx != 1])

        for btn in ordered:
            downloaded = False
            if try_download_from_locator(
                page, btn, temp_file, config["download_timeout_ms"]
            ):
                downloaded = True
            elif try_download_via_href(page, btn, temp_file):
                downloaded = True
            if downloaded:
                if is_valid_report_pdf(temp_file, report_title):
                    temp_file.replace(output_file)
                    logging.info(f"下載完成且內容驗證通過：{output_file}")
                    return True
                else:
                    temp_file.unlink(missing_ok=True)

    # 方案 3：直接攔截網頁上的 PDF 連結
    logging.info("改用頁面連結掃描 PDF URL")
    try:
        pdf_links = []
        anchors = page.locator("a")
        total = anchors.count()
        for i in range(total):
            try:
                a = anchors.nth(i)
                if is_negative_element(a):
                    continue
                href = a.get_attribute("href") or ""
                href_l = href.lower()
                if any(key in href_l for key in ["pdf", "document", "download"]):
                    pdf_links.append(a)
            except Exception:
                continue

        for a in pdf_links:
            if try_download_via_href(page, a, temp_file):
                if is_valid_report_pdf(temp_file, report_title):
                    temp_file.replace(output_file)
                    logging.info(f"下載完成且內容驗證通過：{output_file}")
                    return True
                else:
                    temp_file.unlink(missing_ok=True)
    except Exception:
        pass

    logging.warning("候選 selector、圖示列啟發式、PDF URL 掃描都未成功下載相符的 PDF")
    return False


def run_download(page, config: Dict[str, Any]) -> Tuple[bool, str]:
    history_path = Path(config["history_file"])
    history = load_history(history_path)

    today = datetime.today().date()
    target_date = get_previous_business_day(today)
    target_prefix = build_target_prefix(target_date)

    logging.info(f"執行日期：{today.isoformat()}")
    logging.info(f"目標工作日：{target_date.isoformat()}")
    skipped_days = describe_skipped_non_business_days(today, target_date)
    for item in skipped_days:
        logging.info(f"略過非交易日：{item}")
    logging.info(f"目標標題前綴：{target_prefix}")

    perform_search(page, config)

    report_link, report_title = find_target_report_link(page, config, target_prefix)
    if not report_link:
        save_debug_screenshot(page, config, "search_result_not_found")
        return False, f"[失敗] 未找到 {target_prefix} 開頭的報告"

    if already_downloaded_for_business_date(history, target_date):
        # 檢查已下載檔案是否確實有效
        existing_item = next(
            (
                r
                for r in history.get("downloaded_reports", [])
                if r.get("business_date") == target_date.isoformat()
            ),
            None,
        )
        if (
            existing_item
            and Path(existing_item.get("file_path", "")).exists()
            and is_valid_report_pdf(Path(existing_item["file_path"]), report_title)
        ):
            return True, f"[跳過] {target_date.isoformat()} 報告已下載過"

    detail_page = open_report_detail(page, report_link)

    output_name = build_output_filename(target_date, report_title)
    output_file = Path(config["download_dir"]) / output_name

    if output_file.exists():
        if is_valid_report_pdf(output_file, report_title):
            logging.info(f"檔案已存在且內容驗證通過，無需重抓：{output_file}")
            add_history_item(history, target_date, report_title, str(output_file))
            save_history(history_path, history)
            return True, f"[完成] 檔案已存在，無需重抓：{output_file}"
        else:
            logging.warning(
                f"本地既有檔案未通過內容核驗，刪除並重新下載：{output_file}"
            )
            output_file.unlink(missing_ok=True)

    success = click_pdf_and_download(detail_page, config, output_file, report_title)
    if not success:
        save_debug_screenshot(detail_page, config, "pdf_button_not_found")
        return (
            False,
            "[失敗] 找到報告但無法下載相符的 PDF，請檢查報告頁按鈕或是否為純網頁簡評",
        )

    add_history_item(history, target_date, report_title, str(output_file))
    save_history(history_path, history)
    return True, f"[完成] 已下載 {target_date.isoformat()} 報告：{output_file}"


def main():
    args = parse_args()
    config = load_config()
    ensure_dirs(config)
    setup_logging(config)

    logging.info("=== 任務開始 ===")
    logging.info(f"模式：{'初始化登入狀態' if args.init_session else '自動下載'}")

    with sync_playwright() as p:
        context = launch_context(
            p, config, show_browser=(args.show_browser or args.init_session)
        )
        page = get_or_create_page(context)

        try:
            if not ensure_session_ready(page, config, init_session=args.init_session):
                return

            if args.init_session:
                logging.info("登入狀態初始化完成，可關閉瀏覽器並改用排程執行。")
                return

            ok, message = run_download(page, config)
            if ok:
                logging.info(message)
            else:
                logging.warning(message)

        except Exception as e:
            logging.exception(f"執行失敗：{e}")
            save_debug_screenshot(page, config, "unexpected_error")
        finally:
            context.close()
            logging.info("=== 任務結束 ===")


if __name__ == "__main__":
    main()
