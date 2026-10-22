"""Fetch official source bytes with TLS verification on Windows and macOS."""

from urllib.parse import urljoin, urlparse

import requests


def fetch_official_document(
    url: str, *, timeout: int = 25, expected_host: str | None = None
) -> bytes:
    for _ in range(6):
        parsed = urlparse(url)
        if parsed.scheme != "https" or (
            expected_host and parsed.hostname != expected_host
        ):
            raise ValueError("Unexpected official source URL or redirect")
        response = requests.get(
            url,
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=timeout,
            allow_redirects=False,
        )
        if response.is_redirect:
            url = urljoin(url, response.headers["Location"])
            continue
        response.raise_for_status()
        return response.content
    raise ValueError("Too many official source redirects")
