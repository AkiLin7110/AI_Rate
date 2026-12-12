"""Published AFT and European Commission examples. No network access."""

import unittest
from datetime import date
from unittest.mock import patch

from lxml import html

from backend.market import auctions_ea as ea
from backend.market import auctions_fr as fr


def table(*rows):
    return (
        "<main><table>"
        + "".join(
            "<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>"
            for row in rows
        )
        + "</table></main>"
    )


class FrenchAuctions(unittest.TestCase):
    def test_award_excludes_later_noncompetitive_bids(self):
        release = table(
            ("", "BTF 3 mois"),
            ("Date d’adjudication", "07/12/2026"),
            ("Ligne", "14 semaines"),
            ("Échéance", "17/03/2027"),
            ("Volume demandé*", "7\u00a0475"),
            ("Volume adjugé*", "3 000"),
            ("Volume total émis*", "3 232"),
            ("Taux moyen pondéré", "2,930 %"),
            ("Code ISIN", "FR0129886158"),
        )
        (row,) = fr._aft_table(release, fr.AFT)
        self.assertEqual((row["auction"], row["tenor"]), ("2026-12-07", "14W"))
        self.assertEqual(
            (row["bids"], row["awarded"], row["rate"], row["cover"]),
            (7.475, 3, 2.93, 2.49),
        )
        with self.assertRaises(ValueError):
            fr._aft_table(release.replace("3 000", "9 000"), fr.AFT)

    def test_btf_individual_cap_and_shared_oat_announcement(self):
        notice = table(
            ("Date d'adjudication", "14/12/2026"),
            ("Ligne", "13 semaines"),
            ("Échéance", "17/03/2027"),
            ("Volume annoncé*", "&lt; 2 600 -- 3 000 &gt;"),
            ("Code ISIN", "FR0129886158"),
        )
        (row,) = fr._aft_table(notice, fr.AFT)
        self.assertFalse(row["result"])
        self.assertEqual(row["offer"], 3)
        self.assertIsNone(row["awarded"])
        joint = table(
            ("", "OAT 25/11/2030 0,00 %", "OAT 25/11/2031 0,00 %"),
            ("Date d'adjudication", "19/11/2026", "19/11/2026"),
            ("Volume annoncé*", "10 000 -- 12 000"),
            ("Code ISIN", "FR0013516549", "FR0014002WK3"),
        )
        rows = fr._aft_table(joint, fr.AFT)
        self.assertEqual([r["tenor"] for r in rows], ["4Y", "5Y"])
        self.assertEqual([r["offer"] for r in rows], [None, None])

    def test_press_archive_filters_old_and_external_stories(self):
        release = fr.PRESS + "07-decembre-2026-emission-btf"
        text = (
            f'<a href="{release}">07/12/2026 : Émission de l’AFT de BTF</a>'
            f'<a href="{fr.PRESS}old">01/09/2026 : Émission de l’AFT d’OAT</a>'
            '<a href="https://example.org/">11/12/2026 : Prochaine émission de BTF</a>'
        )
        self.assertEqual(fr._aft_links(text, date(2026, 12, 13)), [release])

    def test_reuters_fallback_has_its_own_source_and_mixed_units(self):
        article = (
            fr.NEWS + "bourse/actualites/details-de-l-adjudication-de-btf-" + "a" * 32
        )
        sitemap = fr.NEWS + "sitemap/news_short_A.xml"
        body = (
            "<title>09/11/2026</title><article><p>BTF 43 SEMAINES</p>"
            "<p>VOLUME ADJUGE 599 MLNs EUROS</p><p>VOLUME DEMANDE 2,381 MDS EUROS</p>"
            "<p>TAUX MOYEN PONDERE 3,148%</p></article>"
        )

        def get(url):
            if url == fr.AFT:
                raise fr.requests.HTTPError()
            return {fr.NEWS + "sitemaps.xml": sitemap, sitemap: article, article: body}[
                url
            ]

        with (
            patch.object(fr, "_get", side_effect=get),
            patch.object(fr, "datetime") as clock,
        ):
            clock.now.return_value.date.return_value = date(2026, 12, 13)
            data = fr.fetch()
        self.assertEqual(data["url"], article)
        self.assertIn("Reuters", data["source"])
        (row,) = data["rows"]
        self.assertEqual(
            (row["awarded"], row["bids"], row["tenor"]), (0.599, 2.381, "43W")
        )
        self.assertIsNone(row["maturity"])
        self.assertIsNone(row["isin"])


class EuropeanCommissionAuctions(unittest.TestCase):
    day = date(2026, 12, 7)
    bond = (
        ("ISIN", "EU000A3L1CN4"),
        ("Competitive auction", "07/12/2026"),
        ("Maturity", "05/10/2029"),
    )

    def test_reuse_only_older_confirmed_auctions_with_same_url(self):
        older = ("EU-Bonds", date(2026, 11, 2), True, ea.NEWS + "prior")
        latest = ("EU-Bonds", self.day, True, ea.NEWS + "latest")
        notice = ("EU-Bills", date(2026, 12, 14), False, ea.NEWS + "planned")
        previous = {
            "rows": [
                dict(instrument=k, auction=d.isoformat(), result=r, url=url)
                for k, d, r, url in (older, latest, notice)
            ]
        }
        with (
            ea.ThreadPoolExecutor(1) as pool,
            patch.object(ea, "_read", return_value=[]) as read,
        ):
            rows = ea._results(pool, [older, latest, notice], previous)
            self.assertEqual(rows, previous["rows"][:1])
            self.assertEqual([c.args[0] for c in read.call_args_list], [latest, notice])

    def test_auction_date_dedup_and_upcoming(self):
        page = html.fromstring(
            '<main><a href="/news-and-media/news/result">Results of 07-12-2026 auction (EU-Bonds)</a>'
            '<a href="/news-and-media/news/notice">Announcement of next auction (EU-Bonds) on 07-12-2026</a>'
            '<a href="https://example.org/other">Results of 02-12-2026 auction</a></main>'
        )
        self.assertEqual(
            ea._links(page, self.day), {self.day: (True, ea.NEWS + "result")}
        )
        self.assertEqual(
            ea._links(page, date(2026, 12, 4)), {self.day: (False, ea.NEWS + "notice")}
        )
        notice = html.fromstring(
            table(*self.bond, ("Announced volume *", "up to 2500"))
        )
        (row,) = ea._parse(notice, "EU-Bonds", self.day, False, ea.NEWS)
        self.assertEqual(
            (row["offer"], row["result"], row["awarded"]), (2.5, False, None)
        )

    def test_bond_competitive_amount_and_weighted_yield(self):
        result = table(
            *self.bond,
            ("Volume bids *", "2 551"),
            ("Volume allotment *", "2 178"),
            ("Non-competitive allocation *", "286"),
            ("Weighted average yield", "3.287%"),
            ("Cover ratio", "1.17"),
        )
        (row,) = ea._parse(html.fromstring(result), "EU-Bonds", self.day, True, ea.NEWS)
        self.assertEqual(
            (row["tenor"], row["bids"], row["awarded"], row["rate"]),
            ("3Y", 2.551, 2.178, 3.287),
        )
        with self.assertRaises(ValueError):
            ea._parse(
                html.fromstring(result.replace("1.17", "2.40")),
                "EU-Bonds",
                self.day,
                True,
                ea.NEWS,
            )

    def test_bill_specific_date_heading_and_multiple_isins(self):
        result = table(
            ("ISIN", "EU000A4EQY98", "EU000A4EVJR7"),
            ("Date of auction", "02/12/2026", "02/12/2026"),
            ("Maturity", "05/03/2027", "04/06/2027"),
            ("Volume bids *", "2 375", "3 466"),
            ("Volume allotment *", "1 450", "1 800"),
            ("Cover ratio", "1.64", "1.93"),
            ("Weighted average yield", "2.816%", "3.026%"),
        )
        rows = ea._parse(
            html.fromstring(result), "EU-Bills", date(2026, 12, 2), True, ea.NEWS
        )
        self.assertEqual([r["tenor"] for r in rows], ["3M", "6M"])
        self.assertEqual([r["cover"] for r in rows], [1.64, 1.93])
