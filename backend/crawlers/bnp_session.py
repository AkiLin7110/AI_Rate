"""BNP-only session bridge; no access to passwords or other browser data."""

from backend.crawlers.edge_cookies import save_cookies

SESSION_ENDPOINT = "/api/crawler/bnp/edge-session"
EXTENSION_ORIGIN = "chrome-extension://hjofjfojelcegcjjljebooidbmbjnepj"
COOKIE_HOSTS = frozenset(
    {"bnpparibas.com", "markets360.bnpparibas.com", "ssologin.bnpparibas.com"}
)


def save_edge_cookies(root, payload):
    return save_cookies(root, payload, hosts=COOKIE_HOSTS, label="BNP")
