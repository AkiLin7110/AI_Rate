"""Dated facts manually checked against the linked primary releases.

These are historical release snapshots, not live quotes or forecasts.  A new
release must be checked and added explicitly before the dashboard displays it.
"""

FACTS = [
    {
        "id": "fed-2026-09-16",
        "country": "US",
        "label": "Fed 聯邦基金利率目標區間",
        "value": "3.75–4.00%",
        "period": "2026-09-16 決議",
        "detail": "升息 25bp；FOMC 以 12–0 通過聲明",
        "source_name": "Federal Reserve",
        "source_url": "https://www.federalreserve.gov/newsevents/pressreleases/monetary20260916a.htm",
    },
    {
        "id": "boe-2026-09-17",
        "country": "UK",
        "label": "BoE Bank Rate",
        "value": "3.75%",
        "period": "2026-09-17 決議",
        "detail": "維持利率；MPC 以 6–3 決議，3 人主張升息",
        "source_name": "Bank of England",
        "source_url": "https://www.bankofengland.co.uk/monetary-policy-summary-and-minutes/2026/september-2026",
    },
    {
        "id": "ecb-2026-09-10",
        "country": "EA",
        "label": "ECB 存款機制利率",
        "value": "2.50%",
        "period": "2026-09-10 決議；09-16 生效",
        "detail": "調升 25bp",
        "source_name": "European Central Bank",
        "source_url": "https://www.ecb.europa.eu/press/pr/date/2026/html/ecb.mp260910~314e508016.en.html",
    },
    {
        "id": "ons-cpih-2026-08",
        "country": "UK",
        "label": "英國 CPIH 年增率",
        "value": "3.3%",
        "period": "2026-08；09-16 發布",
        "detail": "前期 3.1%；CPIH 包含自有住宅居住成本",
        "source_name": "Office for National Statistics",
        "source_url": "https://www.ons.gov.uk/economy/inflationandpriceindices/bulletins/consumerpriceinflation/august2026",
    },
]
