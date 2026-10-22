"""Apply individually reviewed September BoE speeches; preserve original claims."""

import json

from backend.storage.sqlite_store import COUNTRY_DIR, ROOT, connect, utc_now

CHECKS = [
    dict(
        bank="BOE",
        date="2026-09-24",
        speaker="Clare Lombardelli",
        title="The outlook for inflation",
        summary="Clare Lombardelli 說明能源衝擊的直接、間接、需求及第二輪通膨傳導。她表示，若能源價格持續偏高，且沒有明確的通膨下降或經濟活動轉弱證據，政策愈可能需要收緊；是否升息取決於經濟狀態與衝擊傳導，不能機械式跟隨能源現貨價格。",
        source_url="https://www.bankofengland.co.uk/speech/2026/september/clare-lombardelli-speech-at-the-sixth-biennial-conference-poland",
        original_excerpt="policy is increasingly likely to need to tighten if elevated energy prices persist",
        source_section="Speech: opening three messages and concluding policy outlook",
        focus="inflation",
    ),
    dict(
        bank="BOE",
        date="2026-09-23",
        speaker="Ruth Smith",
        title="No bank too big to fail, and none too small to resolve",
        summary="Ruth Smith 說明英國中小型銀行的倒閉處置規劃、不同規模銀行適用的工具，以及 Silicon Valley Bank UK 處置經驗；討論透明度、比例原則與處置工具的選擇彈性。此摘要不將銀行處置議題歸類為貨幣政策立場。",
        source_url="https://www.bankofengland.co.uk/speech/2026/september/ruth-smith-speech-florence-school-of-banking-and-finance-european-university-institute-florence",
        original_excerpt="Today I am focusing on banks",
        source_section="Official introductory summary and Speech opening paragraphs",
        focus="financial_stability",
    ),
]


def apply():
    archive = ROOT / "data/audits/replaced_boe_speeches_20260927.json"
    with connect(COUNTRY_DIR / "market_uk.sqlite3") as conn:
        old = []
        for check in CHECKS:
            records = conn.execute(
                "SELECT * FROM central_bank_communications WHERE source_url=? AND published_date=?",
                (check["source_url"], check["date"]),
            ).fetchall()
            if len(records) != 1:
                raise ValueError("Expected one speech per exact source/date")
            old.extend(dict(row) for row in records)
        if not archive.exists():
            archive.write_text(
                json.dumps({"old_rows": old}, ensure_ascii=False, indent=2) + "\n"
            )
        for check in CHECKS:
            conn.execute(
                """UPDATE central_bank_communications SET official_name=?,title=?,summary=?,
                            signal='unclassified',focus=?,stance_score=0,trigger_reason='',
                            macro_context_json='[]',reaction_weights_json='{}',updated_at=?
                            WHERE source_url=? AND published_date=?""",
                (
                    check["speaker"],
                    check["title"],
                    check["summary"],
                    check["focus"],
                    utc_now(),
                    check["source_url"],
                    check["date"],
                ),
            )
    (ROOT / "data/official_sources/boe_speeches_reviewed_20260927.json").write_text(
        json.dumps(
            dict(
                verified_at="2026-09-27",
                review_method="Individual official full-text review",
                communications=CHECKS,
            ),
            ensure_ascii=False,
            indent=2,
        )
        + "\n"
    )
    return len(CHECKS)


if __name__ == "__main__":
    print(apply())
