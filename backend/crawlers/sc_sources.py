"""User-selected Standard Chartered source membership and safe public identity."""

import hashlib
import re
from urllib.parse import urlsplit

BASE_URL = "https://research.sc.com/research/api/application"
HOME_URL = BASE_URL + "/static/"
SOURCE_URLS = {"fx": BASE_URL + "/static/fx", "rates": BASE_URL + "/static/rates"}
SOURCE_LABELS = {"fx": "FX", "rates": "Rate"}
SOURCE_ASSETS = {"fx": "fx", "rates": "bond"}


def content_fingerprint(text):
    # Official PDFs stamp each page with downloader and retrieval time. Ignore
    # only this observed watermark for revision comparison; keep the original.
    text = re.sub(
        r"(?m)^[ \t]*Downloaded by [^\r\n]{1,500}\[\d{1,2} "
        r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) "
        r"\d{4} \d{2}:\d{2}(?::\d{2})? GMT\][ \t]*\r?$",
        "",
        str(text or ""),
    )
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def article_identity(value):
    try:
        parsed = urlsplit(str(value))
        if (
            parsed.scheme != "https"
            or parsed.hostname != "research.sc.com"
            or parsed.username
            or parsed.password
            or parsed.port not in (None, 443)
        ):
            return ""
        match = re.fullmatch(
            r"/research/api/application/(?:static/reports|protected/rp/api/data/render)/(\d+)/?",
            parsed.path,
        )
        return "sc:" + match[1] if match else ""
    except (ValueError, TypeError):
        return ""


def public_url(value):
    identity = article_identity(value)
    if identity:
        return BASE_URL + "/static/reports/" + identity.partition(":")[2]
    try:
        parsed = urlsplit(str(value))
        if (
            parsed.scheme == "https"
            and parsed.hostname == "research.sc.com"
            and not parsed.username
            and not parsed.password
            and parsed.port in (None, 443)
        ):
            clean = "https://research.sc.com" + parsed.path.rstrip("/")
            return clean if clean in SOURCE_URLS.values() else HOME_URL
    except (ValueError, TypeError):
        pass
    return ""


def labels(values):
    if not isinstance(values, list) or len(values) > 50:
        raise ValueError("渣打來源分類格式不正確")
    result = {}
    for item in values:
        if isinstance(item, str):
            item = dict(id=item, label=item)
        if not isinstance(item, dict) or not isinstance(item.get("label"), str):
            raise ValueError("渣打來源分類格式不正確")
        label = " ".join(item["label"].split())
        identity = item.get("id", label)
        if not isinstance(identity, (str, int)) or isinstance(identity, bool):
            raise ValueError("渣打來源分類識別碼不正確")
        identity = str(identity).strip()
        if (
            not label
            or len(label) > 200
            or not identity
            or len(identity) > 200
            or any(ord(c) < 32 for c in identity)
        ):
            raise ValueError("渣打來源分類名稱不正確")
        if label.upper() != "ALL":
            result[(identity, label)] = dict(id=identity, label=label)
    return sorted(result.values(), key=lambda v: (v["label"].casefold(), v["id"]))


def classify(item):
    result = dict(item)
    sections = set()
    for value in labels(item.get("source_asset_classes", [])):
        section = {"FX": "fx", "RATE": "rates", "RATES": "rates"}.get(
            value["label"].upper()
        )
        if not section:
            raise ValueError("渣打報告需屬於 FX 或 Rate 指定來源")
        sections.add(section)
    if item.get("source_section") in SOURCE_URLS:
        sections.add(item["source_section"])
    if not sections:
        raise ValueError("渣打報告缺少 FX 或 Rate 來源依據")
    result["source_asset_classes"] = [
        dict(id=s, label=SOURCE_LABELS[s]) for s in sorted(sections)
    ]
    result["source_publication_types"] = labels(
        item.get("source_publication_types", [])
    )
    assets = {SOURCE_ASSETS[s] for s in sections}
    result["asset_class"] = next(iter(assets)) if len(assets) == 1 else "multi_asset"
    return result


def merge_classification(first, second):
    result = dict(first)
    for field in ["source_asset_classes", "source_publication_types"]:
        result[field] = labels([*first.get(field, []), *second.get(field, [])])
    return classify(result)
