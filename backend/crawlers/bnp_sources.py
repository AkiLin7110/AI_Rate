"""BNP's original taxonomy, kept separately from internal cadence and tiers."""

import re
from urllib.parse import urlsplit

HOME_URL = (
    "https://markets360.bnpparibas.com/contentportal/portal-content-service/markets360"
)
ASSET_MAP = {
    "COMMODITIES": "multi_asset",
    "CROSS ASSET": "multi_asset",
    "ECONOMICS": "macro",
    "EQUITY DERIVATIVES STRATEGY": "equity",
    "FX": "fx",
    "MACRO QUANT": "macro",
    "RATES": "bond",
    "SUSTAINABILITY": "multi_asset",
}
TAXONOMY_FIELDS = ("source_asset_classes", "source_publication_types")


def taxonomy(values):
    if not isinstance(values, list) or len(values) > 50:
        raise ValueError("BNP 官方分類格式不正確")
    result = {}
    for value in values:
        if isinstance(value, str):
            value = dict(id=value, label=value)
        if not isinstance(value, dict):
            raise ValueError("BNP 官方分類項目格式不正確")
        label, identity = value.get("label"), value.get("id", value.get("label"))
        if (
            not isinstance(label, str)
            or not isinstance(identity, (str, int))
            or isinstance(identity, bool)
        ):
            raise ValueError("BNP 官方分類需有名稱與識別碼")
        label, identity = " ".join(label.split()), str(identity).strip()
        if (
            not label
            or len(label) > 200
            or not identity
            or len(identity) > 200
            or any(ord(c) < 32 for c in identity)
        ):
            raise ValueError("BNP 官方分類名稱或識別碼不正確")
        if label.upper() == "ALL":
            continue
        result[(identity, label)] = dict(id=identity, label=label)
    return sorted(result.values(), key=lambda v: (v["label"].casefold(), v["id"]))


def classify(item):
    result = dict(item)
    for field in TAXONOMY_FIELDS:
        result[field] = taxonomy(item.get(field, []))
    assets = {
        ASSET_MAP.get(v["label"].upper(), "unclassified")
        for v in result["source_asset_classes"]
    }
    result["asset_class"] = (
        next(iter(assets))
        if len(assets) == 1
        else "multi_asset" if assets else "unclassified"
    )
    return result


def merge_taxonomy(first, second):
    result = dict(first)
    for field in TAXONOMY_FIELDS:
        result[field] = taxonomy([*first.get(field, []), *second.get(field, [])])
    return classify(result)


def public_url(value):
    try:
        parsed = urlsplit(str(value))
        if (
            parsed.scheme != "https"
            or parsed.hostname
            not in {"markets360.bnpparibas.com", "ssologin.bnpparibas.com"}
            or parsed.username
            or parsed.password
            or parsed.port not in (None, 443)
        ):
            return ""
        if parsed.hostname == "ssologin.bnpparibas.com":
            return "https://ssologin.bnpparibas.com/"
        # The portal issues personal JWT-bearing links. Keep only observed,
        # account-free publisher slinks; never store a token-bearing URL.
        if re.fullmatch(r"/evo/slink/(?!eyJ)[A-Za-z0-9_-]{6,80}", parsed.path):
            return "https://markets360.bnpparibas.com" + parsed.path
        return HOME_URL
    except (ValueError, TypeError):
        return ""
