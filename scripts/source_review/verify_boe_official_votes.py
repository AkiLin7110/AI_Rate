"""Replace unsupported BoE personal outlooks with explicit dated official votes."""

import hashlib
import json
import re

from backend.storage.sqlite_store import COUNTRY_DIR, ROOT, connect, utc_now


def run():
    roster_path = ROOT / "data/official_sources/boe_mpc_roster_web_20260927.json"
    minutes_path = ROOT / "data/official_sources/boe_web_captures/capture_001.json"
    roster = json.loads(roster_path.read_text())
    minutes = json.loads(minutes_path.read_text())
    if not isinstance(roster["raw"], str):
        raise ValueError("Roster capture must retain primary text")
    if "Published on 30 July 2026" not in minutes["raw"]:
        raise ValueError("Minutes publication date absent")
    vote = next(x for x in minutes["raw"].splitlines() if x.startswith("L52:"))
    names = re.findall(r"\(([^)]+)\)", vote)
    if (
        len(names) != 2
        or "Six members" not in vote
        or "Three members" not in vote
        or "to 4%" not in vote
    ):
        raise ValueError("Explicit member voting paragraph absent")
    groups = [[n.strip() for n in s.replace(" and ", ", ").split(",")] for s in names]
    roles = {
        "Andrew Bailey": "Governor, Bank of England",
        "Sarah Breeden": "Deputy Governor, Financial Stability",
        "Swati Dhingra": "External member, Monetary Policy Committee",
        "Megan Greene": "External member, Monetary Policy Committee",
        "Clare Lombardelli": "Deputy Governor, Monetary Policy",
        "Catherine L Mann": "External member, Monetary Policy Committee",
        "Huw Pill": "Chief Economist and Executive Director, Monetary Analysis",
        "Dave Ramsden": "Deputy Governor, Markets and Banking",
        "Alan Taylor": "External member, Monetary Policy Committee",
    }
    proofs = []
    with connect(COUNTRY_DIR / "market_uk.sqlite3") as c:
        old = [
            dict(x)
            for x in c.execute("SELECT * FROM central_bank_officials WHERE bank='BOE'")
        ]
        archive = ROOT / "data/audits/official_profile_original_claims_20260927.json"
        if not archive.exists():
            archive.write_text(
                json.dumps({"rows": old}, ensure_ascii=False, indent=2) + "\n"
            )
        schema = c.execute(
            "SELECT sql FROM sqlite_master WHERE name='central_bank_officials'"
        ).fetchone()[0]
        if "unclassified" not in schema:
            c.execute(
                schema.replace(
                    "central_bank_officials", "officials_vote_migration", 1
                ).replace(
                    "CHECK(stance IN ('hawkish','neutral','dovish'))",
                    "CHECK(stance IN ('hawkish','neutral','dovish','unclassified'))",
                )
            )
            c.execute(
                "INSERT INTO officials_vote_migration SELECT * FROM central_bank_officials"
            )
            c.execute("DROP TABLE central_bank_officials")
            c.execute(
                "ALTER TABLE officials_vote_migration RENAME TO central_bank_officials"
            )
            c.execute(
                "CREATE INDEX idx_cb_officials_bank_stance ON central_bank_officials(bank,stance,sort_order)"
            )
        for row in old:
            name = row["name"]
            role = roles[name]
            credits = [
                line
                for line in roster["raw"].splitlines()
                if name in line and role in line
            ]
            if len(credits) != 1:
                raise ValueError("Exact official roster role not found: " + name)
            if name in groups[0]:
                action = "投票維持 Bank Rate"
            elif name in groups[1]:
                action = "投票反對維持 Bank Rate，偏好提高 0.25 個百分點至 4%"
            else:
                raise ValueError("Individual not explicitly listed in vote: " + name)
            signal = (
                "2026-07-30 公布的 MPC 會議紀錄："
                + action
                + "。此為該次投票，不代表目前立場或未來利率預測。"
            )
            proof = dict(
                bank="BOE",
                speaker=name,
                role=role,
                signal=signal,
                date="2026-07-30",
                stance="unclassified",
                source_url=minutes["url"],
                verification_scope="explicit_meeting_vote_only",
                verified_at="2026-09-27",
                source_section="MPC minutes paragraph 17; named individual vote; official member roster",
                raw_sources=[
                    dict(
                        path=str(p.relative_to(ROOT)),
                        sha256=hashlib.sha256(p.read_bytes()).hexdigest(),
                    )
                    for p in (minutes_path, roster_path)
                ],
                identity_source_url=roster["url"],
            )
            proofs.append(proof)
            c.execute(
                "UPDATE central_bank_officials SET role=?,stance='unclassified',signal=?,evidence_date=?,source_url=?,updated_at=? WHERE id=?",
                (
                    role,
                    signal,
                    proof["date"],
                    proof["source_url"],
                    utc_now(),
                    row["id"],
                ),
            )
    proof_path = (
        ROOT / "data/official_sources/reviewed_official_profile_votes_20260927.json"
    )
    previous = (
        json.loads(proof_path.read_text())["reviews"] if proof_path.exists() else []
    )
    proofs = [r for r in previous if r["bank"] != "BOE"] + proofs
    proof_path.write_text(
        json.dumps({"reviews": proofs}, ensure_ascii=False, indent=2) + "\n"
    )
    return dict(
        verified=len(proofs), scope="explicit dated vote and official roster only"
    )


if __name__ == "__main__":
    print(run())
