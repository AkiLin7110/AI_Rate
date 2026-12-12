"""Italian and Spanish primary-auction units, cutoffs and allocation rules."""

import unittest
from datetime import date
from unittest.mock import patch

from backend.market import auctions_es as es
from backend.market import auctions_it as it


class ItalianAuctions(unittest.TestCase):
    def test_ordinary_rows_only_and_bill_yield_in_separate_column(self):
        headers = (
            ["data asta", "data regolamento", "ISIN"]
            + [""] * 12
            + [
                "rendimento aggiudicazione (BOT)",
                "rendimento aggiudicazione (altri titoli)",
            ]
        )
        bill = [
            "09-01-2026",
            "14-01-2026",
            "IT0005689887",
            1,
            "O",
            "BOT 365 gg 14.1.2026 - 14.1.2027",
            "14-01-2027",
            1,
            "BOT",
            8000,
            0,
            0,
            11579.991,
            8000,
            97.904,
            2.112,
            0,
        ]
        supplement = [*bill[:4], "S", *bill[5:]]
        # Archived OOXML uses Excel date serials and string-valued numbers.
        bond = [
            "46002",
            "46006",
            "IT0005654642",
            8,
            "O",
            "BTP 2,7% 11.6.2025 - 1.10.2030",
            "47757",
            1,
            "BTP",
            "1000",
            "750",
            "1000",
            "1956",
            "1000",
            "99.34",
            "0",
            "2.87",
        ]
        sheet = [
            [],
            headers,
            [""] * 12 + ["richiesto", "assegnato"],
            bill,
            supplement,
            bond,
        ]
        first, second = it._history(sheet, it.URL, date(2026, 12, 11))
        self.assertEqual(
            (first["bids"], first["awarded"], first["cover"]), (11.579991, 8, 1.45)
        )
        self.assertEqual((first["tenor"], first["rate"]), ("12M", 2.112))
        self.assertEqual(
            (second["tenor"], second["rate"], second["offer"]), ("5Y", 2.87, 1)
        )
        self.assertEqual(second["maturity"], "2030-10-01")
        headers[15], headers[16] = headers[16], headers[15]
        with self.assertRaises(ValueError):
            list(it._history(sheet, it.URL, date(2026, 12, 11)))

    def test_press_euros_and_official_tenor_exclude_buybacks(self):
        text = """Tipo titolo BTPei 1,1% 5 anni
Data emissione 27-06-2025
Data scadenza 15-08-2031
ISIN IT0005657348
Importo massimo offerto 750.000.000
Importo richiesto 1.361.300.000
Importo assegnato 750.000.000
Rapporto di copertura 1,82
Rendimento lordo (%) 1,73"""
        day = date(2026, 11, 25)
        (row,) = it._release(day, it.PRESS, text)
        self.assertEqual(
            (row["instrument"], row["tenor"], row["rate"]), ("BTP€i", "5Y", 1.73)
        )
        self.assertEqual(
            (row["bids"], row["awarded"], row["cover"]), (1.3613, 0.75, 1.82)
        )
        self.assertEqual(
            list(it._release(day, it.PRESS, "aste di acquisto\n" + text)), []
        )
        with self.assertRaises(ValueError):
            list(it._release(day, it.PRESS, text.replace("1,82", "2,82")))

    def test_offer_upper_limits_and_auction_date(self):
        text = """BTP 3%
IT0005716839 / 11
15/06/2026 - 15/09/2029
BTP 3,35%
IT0005722845 / 9
15/07/2026 - 15/09/2033
Importo offerto (mln. €) 1.500/2.000 2.500/3.000
Data asta 11/12/2026 11/12/2026"""
        rows = list(it._offers(date(2026, 12, 10), it.NOTICE, text))
        self.assertEqual([r["offer"] for r in rows], [2, 3])
        self.assertTrue(all(not r["result"] and r["awarded"] is None for r in rows))
        self.assertEqual(list(it._offers(date(2026, 12, 12), it.NOTICE, text)), [])


class SpanishAuctions(unittest.TestCase):
    def test_monthly_shared_date_first_round_and_no_syndication(self):
        sheet = {
            6: dict(
                C="SOLICITADO",
                E="ADJUDICADO",
                F="MARGINAL",
                I="SOLICITADO",
                K="ADJUDICADO",
                M="MARGINAL",
            ),
            9: dict(A="46030", H="B-5a", I="6219", J="612", K="3426", M="2.512"),
            10: dict(H="O€i-10a", I="1376", J="158", K="884", M="1.517"),
            11: dict(A="46035", B="L-6m", C="3909", D="42", E="1990", F="2.002"),
            12: dict(A="46077", H="O-30a (s)", I="119582", K="7000", M="3.98"),
        }
        bond, indexed, bill = es._annual(sheet)
        self.assertEqual(
            (bond["auction"], indexed["auction"]), ("2026-01-08", "2026-01-08")
        )
        self.assertEqual(
            (bond["bids"], bond["awarded"], bond["cover"]), (6.219, 2.814, 2.21)
        )
        self.assertEqual(
            (indexed["instrument"], indexed["tenor"]), ("Obligaciones €i", "10Y")
        )
        self.assertEqual(
            (bill["tenor"], bill["awarded"], bill["rate"]), ("6M", 1.948, 2.002)
        )
        sheet[9]["J"] = "3500"
        with self.assertRaises(ValueError):
            list(es._annual(sheet))

    def test_only_official_detail_links_after_monthly_cutoff(self):
        html = """<ul>
        <li class="subastas-historico__item"><a href="?id=1"></a><div>10/12/2026</div></li>
        <li class="subastas-historico__item"><a href="?id=2"></a><div>19/11/2026</div></li>
        <li class="subastas-historico__item"><a href="https://example.org"></a><div>10/12/2026</div></li>
        </ul>"""
        self.assertEqual(
            list(es._recent(html.encode(), "2026-11-19")),
            [("2026-12-10", es.URL + "?id=1")],
        )

    def test_detail_uses_marginal_rate_and_first_round_nominal(self):
        fields = {
            "Plazo": "5 AÑOS",
            "Denominación": "B 2,35%",
            "Fecha subasta": "10/12/2026",
            "Fecha vencimiento": "30/03/2029",
            "Nominal solicitado": "3.898,69",
            "Nominal adjudicado": "1.783,32",
            "Nominal adjudicado (2ª vuelta)": "[1]",
            "Tipo de interés marginal": "3,147",
            "Tipo de interés medio": "3,091",
            "Ratio de cobertura": "2,19",
        }
        lines = "".join(f"<tr><td>{k}</td><td>{v}</td></tr>" for k, v in fields.items())
        table = f'<table class="kv-table">{lines}</table>'.encode()
        with patch.object(es, "_download", return_value=table):
            row = es._detail(("2026-12-10", es.URL))
            with self.assertRaises(ValueError):
                es._detail(("2026-12-09", es.URL))
        self.assertEqual(
            (row["bids"], row["awarded"], row["cover"]), (3.89869, 1.78332, 2.19)
        )
        self.assertEqual(
            (row["tenor"], row["rate"], row["maturity"]), ("5Y", 3.147, "2029-03-30")
        )
