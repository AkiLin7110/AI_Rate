import unittest
from datetime import date

from backend.market.treasury_flows import _parse

HEADER = "country\tcountry_code\tdate\tfor_lt_total_net\tfor_lt_treas_pos\tfor_lt_treas_net\tfor_lt_treas_valchg"
ROWS = [
    "Grand Total\t99996\t2024-02\t4000\t800\t10\t-63",
    "Official\t99990\t2024-02\t2000\t300\t-7\t-10",
    "Non-official\t99991\t2024-02\t2000\t500\t17\t-53",
    "Taiwan\t46302\t2024-02\t700\t160\t0\tn.a.",
]


def read(rows):
    return _parse("\n".join(["Title", HEADER, *rows]), date(2024, 3, 1))


class Flows(unittest.TestCase):
    def test_flow_is_net_us_sales_and_not_holdings_change_or_all_securities(self):
        result = read([*ROWS, ROWS[0].replace("2024-02", "2023-01")])
        self.assertEqual(result["asOf"], "2024-02-29")
        self.assertEqual(result["months"], ["2024-02"])
        by_code = {r["code"]: r["history"][0] for r in result["residents"]}
        self.assertEqual(by_code["99996"], dict(holding=800, net=10, valuation=-63))
        self.assertEqual(by_code["99990"]["net"], -7)
        self.assertEqual(by_code["46302"]["net"], 0)
        self.assertIsNone(by_code["46302"]["valuation"])
        self.assertIsNone(by_code["42609"])

    def test_missing_totals_duplicates_and_future_months_fail_closed(self):
        for rows in (
            ROWS[1:],
            ROWS[:2],
            [*ROWS, ROWS[0]],
            [*ROWS, ROWS[0].replace("2024-02", "2024-03")],
            [ROWS[0].replace("\t10\t", "\t18\t"), *ROWS[1:]],
        ):
            with self.assertRaises(ValueError):
                read(rows)
