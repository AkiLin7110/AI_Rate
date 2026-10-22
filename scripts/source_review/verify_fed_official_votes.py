"""Verify all twelve individually named FOMC votes in official July minutes."""

import hashlib
import json

import lxml.html

from backend.storage.sqlite_store import COUNTRY_DIR, ROOT, connect, utc_now


def run():
    proofs_path = (
        ROOT / "data/official_sources/reviewed_official_profile_votes_20260927.json"
    )
    proofs = json.loads(proofs_path.read_text())["reviews"]
    next(
        r["check"]
        for r in json.loads(
            (ROOT / "data/official_sources/fomc_statement_reviews.json").read_text()
        )["reviews"]
        if r["check"]["date"] == "2026-07-29"
    )
    statement_path = ROOT / "data/official_sources/fed_fomc_minutes_20260729.html"
    roster_path = ROOT / "data/official_sources/fed_fomc_roster_20260927.html"
    doc = lxml.html.fromstring(statement_path.read_bytes())
    body = " ".join(" ".join(" ".join(n.itertext()).split()) for n in doc.xpath("//p"))
    roster = lxml.html.fromstring(roster_path.read_bytes())
    against = ["Beth M. Hammack", "Neel Kashkari", "Lorie K. Logan"]
    for_paragraph = next(
        " ".join(" ".join(n.itertext()).split())
        for n in doc.xpath("//p")
        if " ".join(n.itertext()).strip().startswith("Voting for this action:")
    )
    for_names = [
        n.strip().rstrip(".")
        for n in for_paragraph.replace("Voting for this action:", "")
        .replace(", and ", ", ")
        .split(",")
    ]
    if len(for_names) != 9 or "July 28–29, 2026" not in " ".join(doc.itertext()):
        raise ValueError("Explicit meeting/date or nine named votes absent")
    names = for_names + against
    roles = {}
    for name in names:
        memberships = [
            " ".join(" ".join(n.itertext()).split())
            for n in roster.xpath("//li")
            if " ".join(" ".join(n.itertext()).split()).startswith(name + " , ")
        ]
        if len(memberships) != 1:
            raise ValueError("Unique official FOMC affiliation absent: " + name)
        roles[name] = "2026 FOMC member — " + memberships[0].split(" , ", 1)[1]
    sentence = "Voting against this action: Beth M. Hammack, Neel Kashkari, and Lorie K. Logan, who preferred to raise the target range for the federal funds rate by 1/4 percentage point at this meeting."
    if sentence not in body:
        raise ValueError("Exact named dissent paragraph absent")
    if "2026 Committee Members" not in " ".join(roster.itertext()):
        raise ValueError("Roster year absent")
    archive = ROOT / "data/audits/official_profile_original_claims_20260927.json"
    old = json.loads(archive.read_text())
    ids = {r["id"] for r in old["rows"]}
    added = []
    with connect(COUNTRY_DIR / "market_us.sqlite3") as c:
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
        for name in names:
            matches = [
                n
                for n in roster.xpath("//li")
                if " ".join(" ".join(n.itertext()).split())
                == name + " , " + roles[name].split(" — ")[1]
            ]
            if len(matches) != 1:
                raise ValueError("Exact roster member affiliation absent: " + name)
            row = dict(
                c.execute(
                    "SELECT * FROM central_bank_officials WHERE bank=? AND name=?",
                    ("FED", name),
                ).fetchone()
            )
            if row["id"] not in ids:
                old["rows"].append(row)
                ids.add(row["id"])
            action = (
                "投票反對當次維持利率的決定，偏好將聯邦基金利率目標區間提高 0.25 個百分點"
                if name in against
                else "投票贊成維持聯邦基金利率目標區間 3.50%–3.75%"
            )
            signal = (
                "2026-07-29 FOMC 正式會議紀錄："
                + action
                + "。此為該次投票，不代表目前立場或未來利率預測。"
            )
            proof = dict(
                bank="FED",
                speaker=name,
                role=roles[name],
                signal=signal,
                date="2026-07-29",
                stance="unclassified",
                source_url="https://www.federalreserve.gov/monetarypolicy/fomcminutes20260729.htm",
                verification_scope="explicit_meeting_vote_only",
                verified_at="2026-09-27",
                date_scope="指定會議日期為 2026-07-29；來源頁官方更新日期為 2026-08-19",
                source_section="Official FOMC minutes; explicitly named votes for and against policy action; official 2026 committee member list",
                identity_source_url="https://www.federalreserve.gov/monetarypolicy/fomc.htm",
                raw_sources=[
                    dict(
                        path=str(p.relative_to(ROOT)),
                        sha256=hashlib.sha256(p.read_bytes()).hexdigest(),
                    )
                    for p in (statement_path, roster_path)
                ],
            )
            added.append(proof)
            c.execute(
                "UPDATE central_bank_officials SET role=?,stance='unclassified',signal=?,evidence_date=?,source_url=?,updated_at=? WHERE id=?",
                (
                    proof["role"],
                    signal,
                    proof["date"],
                    proof["source_url"],
                    utc_now(),
                    row["id"],
                ),
            )
        archive.write_text(json.dumps(old, ensure_ascii=False, indent=2) + "\n")
    lookup = {(r["bank"], r["speaker"]): r for r in proofs}
    lookup.update({(r["bank"], r["speaker"]): r for r in added})
    proofs_path.write_text(
        json.dumps({"reviews": list(lookup.values())}, ensure_ascii=False, indent=2)
        + "\n"
    )
    return dict(
        verified=len(added),
        other_individual_votes="not inferred from aggregate vote count",
    )


if __name__ == "__main__":
    print(run())
