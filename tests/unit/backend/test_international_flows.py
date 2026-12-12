import unittest
from datetime import date

from backend.market import euro_flows, foreign_flows

TODAY = date(2025, 10, 20)


class InvestorFlows(unittest.TestCase):
    def test_tic_uses_issuer_and_government_bond_columns_only(self):
        lines = [
            "country\tcountry_code\tdate\tus_lt_total_net\tus_lt_govt_bond_pos\tus_lt_govt_bond_net\tus_lt_govt_bond_valchg",
            "EU\t16721\t2025-09\t1\t1\t9999\t1",
            "UK\t13005\t2025-08\t1\t700\t0\tn.a.",
            *[
                f"country\t{code}\t2025-09\t111\t500\t-{code}\t55"
                for code in foreign_flows.ISSUERS
            ],
        ]
        data = foreign_flows._parse("\n".join(lines), TODAY)
        self.assertEqual(data["asOf"], "2025-09-30")
        rows = data["issuers"]
        self.assertEqual(
            rows["EA"], [None, dict(holding=500, net=-16713, valuation=55)]
        )
        self.assertEqual(rows["UK"][0], dict(holding=700, net=0, valuation=None))
        self.assertEqual(rows["ES"][1]["net"], -12505)
        for broken in (
            lines[:-1],
            lines + lines[-1:],
            [lines[0].replace("govt_bond_net", "corp_bond_net"), *lines[1:]],
        ):
            with self.assertRaises(ValueError):
                foreign_flows._parse("\n".join(broken), TODAY)

    def test_ecb_monthly_liability_transactions_keep_suppressed_values_missing(self):
        lines = [
            "KEY,REF_AREA,UNIT_MULT,TIME_PERIOD,OBS_VALUE,OBS_STATUS,CONF_STATUS",
            *[
                f"BPS.{euro_flows.SERIES.format(area)},{area},6,2025-08,0,A,F"
                for area in euro_flows.AREAS
            ],
            f"BPS.{euro_flows.SERIES.format('FR')},FR,6,2025-09,-55.85,E,F",
            f"BPS.{euro_flows.SERIES.format('ES')},ES,6,2025-09,,Q,F",
            f"BPS.{euro_flows.SERIES.format('IT')},IT,6,2025-09,15,A,C",
        ]
        text = "\n".join(lines)
        data = euro_flows._parse(text, TODAY)
        self.assertEqual(data["months"], ["2025-08", "2025-09"])
        rows = data["issuers"]
        self.assertEqual(rows["FR"][1], dict(net=-55.85, status="E"))
        self.assertIsNone(rows["ES"][1]["net"])
        self.assertIsNone(rows["IT"][1]["net"])
        self.assertEqual(rows["EA"], [dict(net=0, status="A"), None])
        for bad in (
            "",
            text + "\n" + lines[-1],
            text.replace("S13", "S1"),
            text.replace(",6,", ",3,"),
            text.replace("-55.85", "nan"),
            text.replace("2025-09", "2025-10"),
        ):
            with self.assertRaises(ValueError):
                euro_flows._parse(bad, TODAY)
