"""Dated findings for legacy values. Component evidence never certifies a composite."""

import hashlib
import json

from backend.settings import ROOT

# BLS CPI archive checked by reference month, including revised release dates.
CPI_RELEASES = {
    "2025-09": "10242025",
    "2025-10": None,
    "2025-11": "12182025",
    "2025-12": "01132026",
    "2026-01": "02132026",
    "2026-02": "03112026",
    "2026-03": "04102026",
    "2026-04": "05122026",
    "2026-05": "06102026",
    "2026-06": "07142026",
    "2026-07": "08122026",
    "2026-08": "09112026",
}
COMPONENTS = {
    "CUUR0000SASLE": "3aaded1fb4c3bdcf680f8dbae05bfc4514e80c1fc86e15f0bce0c2454275d13d",
    "CUUR0000SAH1": "6f000dd4b920feb054b679aafb6b7537b4282bc1fb6e9f62205125873441a852",
}
TABLE = "https://data.sca.isr.umich.edu/data-archive/mine.php"


def checked_file(name, expected):
    path = ROOT / "data/official_sources" / name
    if path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == expected:
        return path
    return None


def pending_reviews():
    results = {}
    components = {}
    paths = []
    for code, digest in COMPONENTS.items():
        path = checked_file(f"bls_supercore_{code}_20260927.json", digest)
        if not path:
            continue
        data = json.loads(path.read_bytes())
        (series,) = data["Results"]["series"]
        if data["status"] == "REQUEST_SUCCEEDED" and series["seriesID"] == code:
            components[code] = {
                r["year"] + "-" + r["period"][1:]: r["value"] for r in series["data"]
            }
            paths.append(str(path.relative_to(ROOT)))
    for period, release in CPI_RELEASES.items():
        url = (
            f"https://www.bls.gov/news.release/archives/cpi_{release}.htm"
            if release
            else "https://www.bls.gov/cpi/additional-resources/2025-federal-government-shutdown-impact-cpi-faq.htm"
        )
        inputs = "、".join(
            f"{code} {series[period]}"
            for code, series in components.items()
            if period in series
        )
        results["US_SUPERCORE_CPI", period] = dict(
            reason=(
                f"{period} 的 BLS 公告未列出可對應這筆 Supercore 的序列。除能源服務指數仍含住房，缺少原始權重、季調與鏈結公式。"
                if release
                else "2025 年 10 月美國政府撥款中斷，BLS 未發布當月 CPI。服務除能源及住房兩個輸入指數均為缺值，無法驗算原值。"
            ),
            next_action="取得原發布者的序列代碼或完整公式與各期權重。保留原值待核，不以其他服務指數或插值代替。",
            observation_notes=f"2026-12-13 查核。BLS 未季調分項僅供查核，{inputs}。"
            if inputs
            else "缺少可重查的 BLS 分項檔案。",
            official_source_url=url,
            supporting_artifacts=paths,
            reviewed_at="2026-12-13",
        )
    table = checked_file(
        "umich_annual32_20261213.html",
        "3d6f86ef55c3bf018d894842846a157a58684689f08474cecece85c4ca32b360",
    )
    results["MACRO_US_SURVEYS_HEADLINE", "2026 YTD"] = dict(
        reason="密西根大學 Table 32 年表查無 2026 年數值。兩筆舊紀錄均未明訂截止月份，缺少完整受訪樣本與權重，無法核實年初至今的合併中位數。",
        next_action="確認截止月份後取得同期間官方合併中位數，或以完整微觀資料依官方方法重算。不得平均各月中位數。",
        observation_notes="2026-12-13 查核 Table 32，選 Annual、2026 與 Median 欄。現有本機微觀樣本僅到 2026 年 2 月。"
        if table
        else "本機缺少本次官方年表查詢紀錄。",
        official_source_url=TABLE,
        supporting_artifacts=[str(table.relative_to(ROOT))] if table else [],
        reviewed_at="2026-12-13",
    )
    return results
