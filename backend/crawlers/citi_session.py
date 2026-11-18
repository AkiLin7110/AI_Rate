"""Citi-only session import; never access Edge's password or profile database."""

from backend.crawlers.edge_cookies import save_cookies

SESSION_ENDPOINT = "/api/crawler/citi/edge-session"
EXTENSION_ORIGIN = "chrome-extension://kkpkpepafboicgenahcpnfmebakaalhm"
COOKIE_HOSTS = frozenset(
    {"citivelocity.com", "www.citivelocity.com", "content.citivelocity.com"}
)


def save_edge_cookies(root, payload):
    return save_cookies(root, payload, hosts=COOKIE_HOSTS, label="Citi")
