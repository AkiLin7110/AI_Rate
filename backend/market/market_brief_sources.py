"""Fixed public news endpoints and reference-market classification."""

import re
from urllib.parse import urlencode

SOURCES = (
    dict(
        id="fed-news",
        label="Federal Reserve · 公告",
        region="Global",
        timezone="America/New_York",
        host="www.federalreserve.gov",
        url="https://www.federalreserve.gov/feeds/feeds.htm",
        feed_url="https://www.federalreserve.gov/feeds/press_all.xml",
    ),
    dict(
        id="fed-speeches",
        label="Federal Reserve · 演說與證詞",
        region="Global",
        timezone="America/New_York",
        host="www.federalreserve.gov",
        url="https://www.federalreserve.gov/feeds/feeds.htm",
        feed_url="https://www.federalreserve.gov/feeds/speeches_and_testimony.xml",
    ),
    dict(
        id="boe-news",
        label="Bank of England · 公告",
        region="UK",
        timezone="Europe/London",
        host="www.bankofengland.co.uk",
        url="https://www.bankofengland.co.uk/rss",
        feed_url="https://www.bankofengland.co.uk/rss/news",
    ),
    dict(
        id="boe-speeches",
        label="Bank of England · 演說",
        region="UK",
        timezone="Europe/London",
        host="www.bankofengland.co.uk",
        url="https://www.bankofengland.co.uk/rss",
        feed_url="https://www.bankofengland.co.uk/rss/speeches",
    ),
    dict(
        id="ecb-news",
        label="European Central Bank · 公告與演說",
        region="EUR",
        timezone="Europe/Berlin",
        host="www.ecb.europa.eu",
        url="https://www.ecb.europa.eu/home/html/rss.en.html",
        feed_url="https://www.ecb.europa.eu/rss/press.html",
    ),
)

SOURCES += (
    dict(
        id="reuters-news",
        label="Reuters",
        kind="media",
        delivery="google_news",
        region="Global",
        timezone="America/New_York",
        host="news.google.com",
        publisher_host="www.reuters.com",
        url="https://www.reuters.com/markets/",
        feed_url="https://news.google.com/rss/search?"
        + urlencode(
            {
                "q": "site:reuters.com (markets OR economy OR bonds OR currencies OR central bank) when:7d",
                "hl": "en-US",
                "gl": "US",
                "ceid": "US:en",
            }
        ),
    ),
    dict(
        id="bloomberg-markets",
        label="Bloomberg · Markets",
        kind="media",
        region="Global",
        timezone="America/New_York",
        host="www.bloomberg.com",
        url="https://www.bloomberg.com/markets",
        feed_url="https://www.bloomberg.com/feeds/markets/news.rss",
    ),
    dict(
        id="bloomberg-economics",
        label="Bloomberg · Economics",
        kind="media",
        region="Global",
        timezone="America/New_York",
        host="www.bloomberg.com",
        url="https://www.bloomberg.com/economics",
        feed_url="https://www.bloomberg.com/feeds/economics/news.rss",
    ),
    dict(
        id="bbc-business",
        label="BBC · Business",
        kind="media",
        region="Global",
        timezone="Europe/London",
        host="www.bbc.co.uk",
        link_hosts=("www.bbc.co.uk", "www.bbc.com"),
        url="https://www.bbc.com/business",
        feed_url="https://feeds.bbci.co.uk/news/business/rss.xml",
    ),
    dict(
        id="bbc-world",
        label="BBC · World",
        kind="media",
        region="Global",
        timezone="Europe/London",
        host="www.bbc.co.uk",
        link_hosts=("www.bbc.co.uk", "www.bbc.com"),
        filter_market=True,
        url="https://www.bbc.com/news/world",
        feed_url="https://feeds.bbci.co.uk/news/world/rss.xml",
    ),
)

REGION_TERMS = {
    "UK": r"\b(?:uk|u\.k\.|britain|british|united kingdom|boe|bank of england|sterling|gilts?|pound)\b",
    "EUR": r"\b(?:ecb|eurozone|europe|european|germany|german|france|french|italy|italian|bunds?|euro|estr)\b",
    "Asia": r"\b(?:asia|japan|japanese|boj|china|chinese|pboc|yen|yuan|renminbi|hong kong|singapore|taiwan|korea|australia|india|aussie|rba)\b",
}
REFERENCE_ZONES = {
    "Global": "America/New_York",
    "UK": "Europe/London",
    "EUR": "Europe/Berlin",
    "Asia": "Asia/Tokyo",
}


def article_scope(source, title, summary):
    """Media dates use an explicit reference calendar, not an inferred event time."""
    if source.get("kind") != "media":
        return source["region"], [source["region"]], source["timezone"]
    text = f"{title} {summary}"
    matches = [
        (match.start(), region)
        for region, pattern in REGION_TERMS.items()
        if (match := re.search(pattern, text, re.I))
    ]
    regions = [region for _, region in sorted(matches)] or ["Global"]
    return regions[0], regions, REFERENCE_ZONES[regions[0]]
