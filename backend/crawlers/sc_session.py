"""Standard Chartered research-only local session bridge."""

from backend.crawlers.edge_cookies import save_cookies

SESSION_ENDPOINT = "/api/crawler/sc/edge-session"
EXTENSION_ORIGIN = "chrome-extension://nklcobninlobcpcbndoomekjlepdjipg"
COOKIE_HOSTS = frozenset({"sc.com", "research.sc.com"})


def save_edge_cookies(root, payload):
    cookies = payload.get("cookies") if isinstance(payload, dict) else None
    if isinstance(cookies, list) and any(
        isinstance(c, dict)
        and isinstance(c.get("domain"), str)
        and c["domain"].lower() == "sc.com"
        for c in cookies
    ):
        raise ValueError("不接受僅 sc.com 根網站適用的 Cookie")
    return save_cookies(root, payload, hosts=COOKIE_HOSTS, label="渣打")
