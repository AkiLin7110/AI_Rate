"""Retain negative primary-source findings without promoting a policy claim."""

import hashlib
import json

from backend.storage.sqlite_store import ROOT


def run():
    specs = {
        "Pierre Wunsch": dict(
            path="wunsch_tanea_20260905.html",
            url="https://www.nbb.be/en/nieuws/ta-nea-pierre-wunsch-nbb-we-are-low-risk-low-return-society",
            finding="已取得 2026-09-05 NBB 官方訪談介紹，但頁面只有一則 Eurosclerosis 引語，完整訪談連至外部報紙；不足以核對原有個人政策訊號、鷹鴿分類或完整訪談。需取得全文並核對具名原話。",
        ),
        "José Luis Escrivá": dict(
            path="escriva_bis_20260922.html",
            url="https://www.bis.org/speeches/20260922-spanish-survey-household-finances-eff-more-20-years-research-experience-and-way-forward",
            finding="已取得 BIS 官方轉載頁，日期欄為 2026-09-22，但演講介紹寫 Madrid, 4 September 2026；演講日期與頁面日期衝突尚未由西班牙央行原始文件釐清，未將頁面日期作為演講日期，亦未核實原有政策訊號。需央行原稿或活動紀錄確認。",
        ),
        "Álvaro Santos Pereira": dict(
            path="pereira_bis_20251110.html",
            url="https://www.bis.org/speeches/20251110-artificial-intelligence-and-financial-stability-navigating-risks-and-opportunities",
            finding="已取得 BIS 官方頁及其 PDF。頁面標示 AI 與金融穩定演講，介紹日期 2025-10-27，日期欄為 2025-11-10；PDF 實際封面是 Single Resolution Mechanism 十週年、2025-09-29，題名及日期均不一致。不能用此錯配 PDF 核實該頁演講；需葡萄牙央行對應原稿。",
            pdf="pereira_bis_20251110.pdf",
        ),
    }
    p = ROOT / "data/official_sources/official_profile_source_reviews_20260927.json"
    data = json.loads(p.read_text())
    for row in data["reviews"]:
        spec = specs.get(row["speaker"])
        if not spec:
            continue
        paths = [ROOT / "data/official_sources" / spec["path"]]
        if spec.get("pdf"):
            paths.append(ROOT / "data/official_sources" / spec["pdf"])
        row["additional_primary_source_review"] = dict(
            checked_at="2026-09-27",
            source_url=spec["url"],
            finding=spec["finding"],
            status="unverified",
            raw_sources=[
                dict(
                    path=str(f.relative_to(ROOT)),
                    sha256=hashlib.sha256(f.read_bytes()).hexdigest(),
                )
                for f in paths
            ],
        )
        previous = row["reason"].split("；2026-09-27 補查：")[0]
        row["reason"] = (
            previous
            + "；2026-09-27 補查："
            + spec["finding"]
            + " 目前補查來源："
            + spec["url"]
        )
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    print({"unverified_primary_findings_recorded": len(specs)})


if __name__ == "__main__":
    run()
