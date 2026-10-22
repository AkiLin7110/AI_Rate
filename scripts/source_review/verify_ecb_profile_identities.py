"""Verify remaining ECB identities while keeping unsupported policy claims unresolved."""

import hashlib
import json

import lxml.html

from backend.storage.sqlite_store import COUNTRY_DIR, ROOT, connect, utc_now


def run():
    path = ROOT / "data/official_sources/ecb_governing_council_roster_20260927.html"
    doc = lxml.html.fromstring(path.read_bytes())
    roles = {}
    for node in doc.xpath('//div[@class="header"]/div[@class="title"]'):
        parent = node.getparent().getparent()
        parts = parent.xpath('./div[@class="content-box"]/p')
        if parts:
            roles[" ".join(node.itertext())] = " ".join(
                " ".join(parts[0].itertext()).split()
            )
    existing = json.loads(
        (
            ROOT
            / "data/official_sources/reviewed_official_profile_summaries_20260927.json"
        ).read_text()
    )["reviews"]
    passed = {r["speaker"] for r in existing}
    archive = ROOT / "data/audits/official_profile_original_claims_20260927.json"
    old = json.loads(archive.read_text())
    ids = {r["id"] for r in old["rows"]}
    proofs = []
    with connect(COUNTRY_DIR / "market_ea.sqlite3") as c:
        for raw in c.execute("SELECT * FROM central_bank_officials").fetchall():
            row = dict(raw)
            name = row["name"]
            if name in passed:
                continue
            if name not in roles:
                raise ValueError("Official roster identity absent: " + name)
            if row["id"] not in ids:
                old["rows"].append(row)
                ids.add(row["id"])
            proof = dict(
                bank="ECB",
                speaker=name,
                role=roles[name],
                status="identity_only",
                verified_at="2026-09-27",
                source_url="https://www.ecb.europa.eu/ecb/decisions/govc/html/index.en.html",
                raw_sources=[
                    dict(
                        path=str(path.relative_to(ROOT)),
                        sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                    )
                ],
            )
            proofs.append(proof)
            signal = "姓名與現任職稱已對照 ECB 官方名單；尚無經核對的個人政策摘要或鷹鴿立場。原有分類已撤回，原值及來源保存在查核紀錄。"
            # A roster is not a speech. Keep the original speech date/source in the
            # archive, and do not manufacture a statement date from the retrieval day.
            c.execute(
                "UPDATE central_bank_officials SET role=?,stance='unclassified',signal=?,evidence_date='',source_url=?,updated_at=? WHERE id=?",
                (roles[name], signal, proof["source_url"], utc_now(), row["id"]),
            )
        archive.write_text(json.dumps(old, ensure_ascii=False, indent=2) + "\n")
    (
        ROOT
        / "data/official_sources/reviewed_official_profile_identities_20260927.json"
    ).write_text(json.dumps({"reviews": proofs}, ensure_ascii=False, indent=2) + "\n")
    return dict(
        verified_identities=len(proofs),
        policy_claims="unverified; not promoted by identity verification",
    )


if __name__ == "__main__":
    print(run())
