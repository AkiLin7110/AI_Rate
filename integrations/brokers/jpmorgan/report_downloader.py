from __future__ import annotations

import json
import re
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

from backend.runtime import selenium_browser

CODE_DIR = Path(__file__).parent.resolve()
from backend.settings import DATA_DIR

LOCAL_ROOT = DATA_DIR / "crawlers/jpm"
DOWNLOAD_DIR = LOCAL_ROOT / "downloads"
PROFILE_DIR = LOCAL_ROOT / "profile"
ARTICLE_URL = "https://markets.jpmorgan.com/jpmm/research.article_page?action=open&doc=GPS-5351471-0"

LOG_DIR = LOCAL_ROOT / "logs"
LOG_DIR.mkdir(parents=True, exist_ok=True)
LOG_PATH = LOG_DIR / "jpm_run_manual_download.log"

STATE_DIR = LOCAL_ROOT / "state"
STATE_DIR.mkdir(parents=True, exist_ok=True)
HISTORY_PATH = STATE_DIR / "jpm_download_history.json"

SCREENSHOT_DIR = LOG_DIR / "screenshots"
SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)
SCREENSHOT_PATH = SCREENSHOT_DIR / "jpm_manual_download_fail.png"


def log(msg: str) -> None:
    line = f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {msg}"
    with LOG_PATH.open("a", encoding="utf-8") as f:
        f.write(line + "\n")
    try:
        print(line)
    except UnicodeEncodeError:
        enc = getattr(sys.stdout, "encoding", None) or "utf-8"
        print(line.encode(enc, errors="replace").decode(enc, errors="replace"))


def get_observed_date(d: datetime) -> datetime:
    if d.weekday() == 5:
        return d - timedelta(days=1)
    if d.weekday() == 6:
        return d + timedelta(days=1)
    return d


def nth_weekday_of_month(year: int, month: int, weekday: int, nth: int) -> datetime:
    d = datetime(year, month, 1)
    while d.weekday() != weekday:
        d += timedelta(days=1)
    return d + timedelta(days=7 * (nth - 1))


def last_weekday_of_month(year: int, month: int, weekday: int) -> datetime:
    if month == 12:
        d = datetime(year + 1, 1, 1) - timedelta(days=1)
    else:
        d = datetime(year, month + 1, 1) - timedelta(days=1)
    while d.weekday() != weekday:
        d -= timedelta(days=1)
    return d


def easter_sunday(year: int) -> datetime:
    a = year % 19
    b = year // 100
    c = year % 100
    d = b // 4
    e = b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i = c // 4
    k = c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = ((h + l - 7 * m + 114) % 31) + 1
    return datetime(year, month, day)


def us_market_holidays(year: int) -> set[str]:
    holidays = set()
    fixed = [
        get_observed_date(datetime(year, 1, 1)),
        get_observed_date(datetime(year, 6, 19)),
        get_observed_date(datetime(year, 7, 4)),
        get_observed_date(datetime(year, 12, 25)),
        nth_weekday_of_month(year, 1, 0, 3),
        nth_weekday_of_month(year, 2, 0, 3),
        last_weekday_of_month(year, 5, 0),
        nth_weekday_of_month(year, 9, 0, 1),
        nth_weekday_of_month(year, 11, 3, 4),
        easter_sunday(year) - timedelta(days=2),
    ]
    for d in fixed:
        holidays.add(d.strftime("%Y-%m-%d"))
    return holidays


def previous_us_market_day(from_dt: datetime) -> datetime:
    d = from_dt.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=1)
    while True:
        if d.weekday() < 5 and d.strftime("%Y-%m-%d") not in us_market_holidays(d.year):
            return d
        d -= timedelta(days=1)


def build_driver(headless=False):
    options = Options()
    if headless:
        options.add_argument("--headless=new")
    options.add_argument(f"--user-data-dir={PROFILE_DIR}")
    options.add_argument("--start-maximized")
    if LOCAL_ROOT:
        DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
    prefs = {
        "download.default_directory": str(DOWNLOAD_DIR),
        "download.prompt_for_download": False,
        "download.directory_upgrade": True,
        "plugins.always_open_pdf_externally": True,
        "safebrowsing.enabled": True,
    }
    options.add_experimental_option("prefs", prefs)
    driver = selenium_browser(options)
    driver.set_page_load_timeout(90)
    return driver


def load_history():
    if not HISTORY_PATH.exists():
        return []
    try:
        return json.loads(HISTORY_PATH.read_text(encoding="utf-8"))
    except Exception:
        return []


def save_history(items):
    HISTORY_PATH.write_text(
        json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def parse_date_text(text: str):
    text = re.sub(r"\s+", " ", (text or "").strip())
    for fmt in ["%d %b %Y", "%d %B %Y", "%B %d, %Y", "%B %d %Y"]:
        try:
            return datetime.strptime(text, fmt)
        except Exception:
            pass
    return None


def exists(driver, by, value):
    try:
        return len(driver.find_elements(by, value)) > 0
    except Exception:
        return False


def get_text(driver, by, value):
    try:
        return (driver.find_element(by, value).text or "").strip()
    except Exception:
        return ""


def extract_doc_id_from_href(href: str):
    if not href:
        return None
    m = re.search(r"doc=(GPS-\d+-\d+)", href)
    return m.group(1) if m else None


def switch_to_article_frame(driver, timeout=30):
    if exists(driver, By.CSS_SELECTOR, ".research-document-title") or exists(
        driver,
        By.XPATH,
        "//a[@title='View PDF' or contains(normalize-space(.), 'PDF')]",
    ):
        return False

    driver.switch_to.default_content()
    WebDriverWait(driver, timeout).until(
        lambda d: d.execute_script("return document.readyState") == "complete"
    )
    selectors = [
        (By.CSS_SELECTOR, "iframe[title='Research']"),
        (By.CSS_SELECTOR, "iframe[id*='research.article_page']"),
        (
            By.XPATH,
            "//iframe[contains(@appiframeurl,'/research/CFP?page=article_page') or contains(@src,'/research/CFP?page=article_page')]",
        ),
    ]
    frame = None
    for by, sel in selectors:
        try:
            frame = WebDriverWait(driver, 5).until(
                EC.presence_of_element_located((by, sel))
            )
            if frame:
                break
        except Exception:
            pass
    if frame is None:
        frames = driver.find_elements(By.TAG_NAME, "iframe")
        if frames:
            frame = frames[0]
    if frame is None:
        return False
    driver.switch_to.frame(frame)
    WebDriverWait(driver, timeout).until(
        lambda d: d.execute_script("return document.readyState") == "complete"
    )
    return True


REPORT_TARGETS = [
    {
        "report_key": "JPM_Daily_Economic_Brief",
        "title_keyword": "Daily Economic Briefing",
        "entry_url": "https://markets.jpmorgan.com/jpmm/research.article_page?action=open&doc=GPS-5351471-0",
        "file_prefix": "JPM_Daily_Economic_Brief",
    },
    {
        "report_key": "JPM_US_Treasury_Market_Daily",
        "title_keyword": "US Treasury Market Daily",
        "entry_url": "https://markets.jpmorgan.com/jpmm/research.article_page?action=open&doc=GPS-5254591-0",
        "file_prefix": "JPM_US_Treasury_Market_Daily",
    },
]


def wait_article_ready(
    driver, title_keyword: str = "Daily Economic Briefing", timeout=60
):
    deadline = time.time() + timeout
    kw_lower = title_keyword.lower()
    while time.time() < deadline:
        h1 = get_text(driver, By.CSS_SELECTOR, ".research-document-title")
        pdf_exists = exists(
            driver,
            By.XPATH,
            "//a[@title='View PDF' or contains(normalize-space(.), 'PDF')]",
        )
        if h1 and kw_lower in h1.lower() and pdf_exists:
            return True
        time.sleep(2)
    return False


def open_article(driver, href: str, title_keyword: str = "Daily Economic Briefing"):
    driver.switch_to.default_content()
    driver.get(href)
    WebDriverWait(driver, 30).until(
        lambda d: d.execute_script("return document.readyState") == "complete"
    )
    switched = switch_to_article_frame(driver, timeout=30)
    log(f"OpenArticleHref={href}")
    log(f"OpenArticleInIframe={switched}")
    if not wait_article_ready(driver, title_keyword=title_keyword, timeout=60):
        raise RuntimeError(f"Article page not ready for {title_keyword}.")


def current_article_info(driver):
    body_text = get_text(driver, By.TAG_NAME, "body")
    title = get_text(driver, By.CSS_SELECTOR, ".research-document-title")
    subtitle = get_text(driver, By.CSS_SELECTOR, ".research-document-subtitle")
    date_text = get_text(
        driver, By.XPATH, "//*[contains(@class,'branding-date') or self::time][1]"
    )
    if not date_text:
        m = re.search(r"\b\d{1,2} [A-Za-z]+ \d{4}\b", body_text)
        if m:
            date_text = m.group(0)
    doc_id = None
    pdf_href = ""
    try:
        pdf_el = driver.find_element(
            By.XPATH, "//a[@title='View PDF' or contains(normalize-space(.), 'PDF')]"
        )
        pdf_href = pdf_el.get_attribute("href") or ""
        doc_id = extract_doc_id_from_href(pdf_href)
    except Exception:
        pass
    return {
        "doc_id": doc_id,
        "title": title,
        "subtitle": subtitle,
        "date_text": date_text,
        "publish_date": parse_date_text(date_text),
        "pdf_href": pdf_href,
    }


def find_target_from_past_issues(
    driver, target_date, title_keyword: str = "Daily Economic Briefing"
):
    links = driver.find_elements(
        By.XPATH, "//a[contains(@href, 'article-archived-research')]"
    )
    if not links:
        links = driver.find_elements(
            By.XPATH,
            "//*[contains(.,'Past Issues')]/following::a[contains(@href,'doc=GPS-')]",
        )
    if not links:
        links = driver.find_elements(By.XPATH, "//a[contains(@href,'doc=GPS-')]")
    latest = None
    kw_lower = title_keyword.lower()
    for a in links:
        try:
            href = (a.get_attribute("href") or "").strip()
            text = (a.get_attribute("textContent") or a.text or "").strip()
            if kw_lower not in text.lower():
                continue
            container_text = ""
            for xp in [
                "./ancestor::article[1]",
                "./ancestor::li[1]",
                "./ancestor::div[1]",
                "..",
            ]:
                try:
                    c_el = a.find_element(By.XPATH, xp)
                    container_text = (
                        c_el.get_attribute("textContent") or c_el.text or ""
                    ).strip()
                    if container_text:
                        break
                except Exception:
                    pass
            m = re.search(
                r"([A-Za-z]+ \d{1,2}, \d{4}|\d{1,2} [A-Za-z]+ \d{4})", container_text
            )
            pub = parse_date_text(m.group(1)) if m else None
            if pub:
                doc_id = a.get_attribute("data-doc-id") or extract_doc_id_from_href(
                    href
                )
                item = {"href": href, "doc_id": doc_id, "publish_date": pub}
                if latest is None or pub.date() > latest["publish_date"].date():
                    latest = item
                if pub.date() == target_date.date():
                    return {
                        "href": href,
                        "doc_id": doc_id,
                        "publish_date": pub,
                        "found": True,
                        "latest": latest,
                    }
        except Exception:
            pass
    return {"found": False, "latest": latest}


def wait_for_download(
    doc_id_core: str, target_date_str: str, started_at: float, timeout=120
):
    deadline = time.time() + timeout
    doc_core_lower = doc_id_core.lower()
    while time.time() < deadline:
        pdfs = sorted(
            DOWNLOAD_DIR.glob("*.pdf"), key=lambda p: p.stat().st_mtime, reverse=True
        )
        for p in pdfs[:20]:
            try:
                mtime = p.stat().st_mtime
                name = p.name.lower()
                if mtime < started_at - 2:
                    continue
                # Require doc_id_core to be in filename or newly created file
                if doc_core_lower not in name:
                    continue
                if Path(str(p) + ".crdownload").exists():
                    continue
                size1 = p.stat().st_size
                time.sleep(2)
                if p.exists() and p.stat().st_size == size1 and size1 > 1024:
                    return p
            except Exception:
                pass
        time.sleep(2)
    return None


def is_valid_history_entry(item, report_key: str, target_date_str: str) -> bool:
    item_key = item.get("report_key")
    if item_key:
        if item_key != report_key:
            return False
    else:
        prefix = report_key.lower()
        saved_name = Path(item.get("saved_path") or "").name.lower()
        if prefix not in saved_name:
            return False

    if item.get("publish_date") != target_date_str:
        return False
    saved_path = item.get("saved_path") or ""
    if not saved_path:
        return False
    p = Path(saved_path)
    if not p.exists():
        return False
    return target_date_str in p.name or target_date_str.replace("-", "") in p.name


def try_direct_pdf_download(
    driver, selected_doc: str, target_date_str: str, started_at: float
):
    pdf_url = (
        f"https://markets.jpmorgan.com/research/ArticleServlet?doc={selected_doc}.pdf"
    )
    log(f"Open PDF url directly: {pdf_url}")
    driver.switch_to.default_content()
    driver.get(pdf_url)
    WebDriverWait(driver, 30).until(
        lambda d: d.execute_script("return document.readyState") == "complete"
    )
    time.sleep(5)

    core = selected_doc.split("-")[1]
    downloaded = wait_for_download(core, target_date_str, started_at, timeout=15)
    if downloaded:
        return downloaded

    current_url = driver.current_url or ""
    body = get_text(driver, By.TAG_NAME, "body")
    preview = body.replace("\n", " ").replace("\r", " ")[:300]
    log(f"PDFLandingCurrentUrl={current_url}")
    log(f"PDFLandingBodyPreview={preview}")

    m = re.search(
        r'href="(?P<h>/research/PubServlet\?forcePdf=1[^\"]*)"',
        driver.page_source or "",
    )
    if m:
        href = "https://markets.jpmorgan.com" + m.group("h").replace("&amp;", "&")
        log(f"Open forcePdf url: {href}")
        driver.get(href)
        WebDriverWait(driver, 30).until(
            lambda d: d.execute_script("return document.readyState") == "complete"
        )
        time.sleep(5)
        downloaded = wait_for_download(core, target_date_str, started_at, timeout=20)
        if downloaded:
            return downloaded

    for xp in [
        "//a[contains(normalize-space(.),'Download PDF')]",
        "//a[contains(normalize-space(.),'Open')]",
        "//button[contains(normalize-space(.),'Open')]",
        "//button[contains(normalize-space(.),'開啟')]",
        "//a[contains(normalize-space(.),'開啟')]",
    ]:
        try:
            els = driver.find_elements(By.XPATH, xp)
            if els:
                href = (els[0].get_attribute("href") or "").strip()
                log(f"PDFLandingOpenElementFound xpath={xp} href={href}")
                if href:
                    driver.get(href)
                else:
                    driver.execute_script("arguments[0].click();", els[0])
                time.sleep(5)
                downloaded = wait_for_download(
                    core, target_date_str, started_at, timeout=20
                )
                if downloaded:
                    return downloaded
                break
        except Exception as e:
            log(f"PDFLandingOpenElementError xpath={xp} err={e}")

    return None


def main() -> int:
    driver = None
    try:
        log("Mode=ManualDownloadArticlePage (Multi-Report)")
        log(f"CodeDir={CODE_DIR}")
        log(f"DownloadDir={DOWNLOAD_DIR}")
        log(f"ProfileDir={PROFILE_DIR}")
        target = previous_us_market_day(datetime.now())
        target_str = target.strftime("%Y-%m-%d")
        target_nodash = target.strftime("%Y%m%d")
        log(f"Target previous US market day: {target_str}")

        history = load_history()
        driver = build_driver()
        log("Chrome launched.")

        success_count = 0
        error_count = 0

        for rtarget in REPORT_TARGETS:
            report_key = rtarget["report_key"]
            title_keyword = rtarget["title_keyword"]
            entry_url = rtarget["entry_url"]
            file_prefix = rtarget["file_prefix"]

            log(f"=== Processing report target: {report_key} ({title_keyword}) ===")

            already_done = False
            for item in history:
                if is_valid_history_entry(item, report_key, target_str):
                    log(
                        f"History already contains valid file for {report_key} on {target_str}. Skip."
                    )
                    already_done = True
                    break

            if not already_done:
                existing_files = list(
                    DOWNLOAD_DIR.glob(f"*{file_prefix}*{target_str}*.pdf")
                ) + list(DOWNLOAD_DIR.glob(f"*{file_prefix}*{target_nodash}*.pdf"))
                if existing_files:
                    log(
                        f"File already exists on disk for {report_key}: {existing_files[0]}. Skip."
                    )
                    already_done = True
                    doc_m = re.search(r"(\d{7})", existing_files[0].name)
                    doc_id = f"GPS-{doc_m.group(1)}-0" if doc_m else ""
                    history.append(
                        {
                            "report_key": report_key,
                            "doc_id": doc_id,
                            "publish_date": target_str,
                            "saved_path": str(existing_files[0]),
                            "downloaded_at": datetime.now().strftime(
                                "%Y-%m-%d %H:%M:%S"
                            ),
                            "status": "downloaded",
                        }
                    )
                    save_history(history)

            if already_done:
                success_count += 1
                continue

            try:
                open_article(driver, entry_url, title_keyword)
                log(f"Initial article page ready for {title_keyword}.")

                info = current_article_info(driver)
                log(f"CurrentArticleDocId={info.get('doc_id')}")
                log(f"CurrentArticleDate={info.get('date_text')}")
                log(f"CurrentArticleTitle={info.get('title')}")

                selected_doc = None
                report_date_str = target_str
                report_date_nodash = target_nodash

                if (
                    info.get("publish_date")
                    and info["publish_date"].date() == target.date()
                ):
                    selected_doc = info.get("doc_id")
                    report_date_str = info["publish_date"].strftime("%Y-%m-%d")
                    report_date_nodash = info["publish_date"].strftime("%Y%m%d")
                    log(
                        f"Current article already matches target date for {title_keyword}."
                    )
                else:
                    target_item = find_target_from_past_issues(
                        driver, target, title_keyword
                    )
                    if not target_item.get("found"):
                        latest = target_item.get("latest")
                        if latest and latest.get("publish_date"):
                            log(
                                f"Target date {target_str} not found for {title_keyword}. Using latest available issue: {latest['publish_date'].strftime('%Y-%m-%d')} ({latest.get('doc_id')})."
                            )
                            selected_doc = latest.get("doc_id")
                            report_date_str = latest["publish_date"].strftime(
                                "%Y-%m-%d"
                            )
                            report_date_nodash = latest["publish_date"].strftime(
                                "%Y%m%d"
                            )
                            if latest.get("href"):
                                try:
                                    open_article(driver, latest["href"], title_keyword)
                                except Exception as e:
                                    log(
                                        f"Optional open_article for latest issue bypassed: {e}"
                                    )
                        else:
                            driver.save_screenshot(str(SCREENSHOT_PATH))
                            log(
                                f"Target date for {title_keyword} not found in Past Issues. Screenshot={SCREENSHOT_PATH}"
                            )
                            error_count += 1
                            continue
                    else:
                        selected_doc = target_item["doc_id"]
                        report_date_str = target_item["publish_date"].strftime(
                            "%Y-%m-%d"
                        )
                        report_date_nodash = target_item["publish_date"].strftime(
                            "%Y%m%d"
                        )
                        log(f"PastIssuesTargetDocId={selected_doc}")
                        log(f"PastIssuesTargetHref={target_item['href']}")
                        try:
                            open_article(driver, target_item["href"], title_keyword)
                            info = current_article_info(driver)
                            log(f"TargetArticleDate={info.get('date_text')}")
                        except Exception as e:
                            log(f"Optional open_article bypassed: {e}")

                if not selected_doc:
                    selected_doc = extract_doc_id_from_href(entry_url)
                if not selected_doc:
                    log(f"Could not determine selected doc id for {title_keyword}.")
                    error_count += 1
                    continue

                doc_core = selected_doc.split("-")[1]
                existing = list(DOWNLOAD_DIR.glob(f"*{doc_core}*.pdf"))
                if existing:
                    log(f"File already exists by doc_id: {existing[0]}")
                    entry = {
                        "report_key": report_key,
                        "doc_id": selected_doc,
                        "publish_date": report_date_str,
                        "saved_path": str(existing[0]),
                        "downloaded_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                        "status": "downloaded",
                    }
                    history.append(entry)
                    save_history(history)
                    success_count += 1
                    continue

                download_started_at = time.time()
                downloaded = try_direct_pdf_download(
                    driver, selected_doc, report_date_str, download_started_at
                )
                if not downloaded:
                    driver.save_screenshot(str(SCREENSHOT_PATH))
                    log(
                        f"PDF download not detected for {title_keyword}. Screenshot={SCREENSHOT_PATH}"
                    )
                    error_count += 1
                    continue

                final_path = downloaded
                target_name = f"{file_prefix}_{report_date_nodash}.pdf"
                target_path = DOWNLOAD_DIR / target_name
                if downloaded.exists() and downloaded != target_path:
                    try:
                        if target_path.exists():
                            target_path.unlink()
                        downloaded.rename(target_path)
                        final_path = target_path
                        log(
                            f"Renamed downloaded file to standard name ({report_date_nodash}): {target_path}"
                        )
                    except Exception as re_err:
                        log(f"Failed to rename file: {re_err}")

                entry = {
                    "report_key": report_key,
                    "doc_id": selected_doc,
                    "publish_date": report_date_str,
                    "saved_path": str(final_path),
                    "downloaded_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    "status": "downloaded",
                }
                history.append(entry)
                save_history(history)
                log(f"Download completed for {report_key}: {final_path}")
                success_count += 1
            except Exception as item_err:
                log(f"Error processing {report_key}: {item_err}")
                error_count += 1

        log(
            f"Multi-report run finished. Success/Skipped={success_count}, Errors={error_count}"
        )
        return 0 if error_count == 0 else 1
    except Exception as e:
        if driver:
            try:
                driver.save_screenshot(str(SCREENSHOT_PATH))
            except Exception:
                pass
        log(f"ERROR: {e}")
        return 1
    finally:
        if driver:
            try:
                driver.quit()
            except Exception:
                pass


if __name__ == "__main__":
    raise SystemExit(main())
