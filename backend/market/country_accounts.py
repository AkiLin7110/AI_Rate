"""Historical ledger with independently evidenced monetary companions."""

import csv
import hashlib
import json
import math
import re
from functools import lru_cache
from io import StringIO
from urllib.parse import urlsplit

from backend.storage.sqlite_store import ROOT

HOSTS = {"ec.europa.eu", "fred.stlouisfed.org", "www.ons.gov.uk"}
COUNTRIES = {"US", "UK", "EA", "DE", "FR", "IT", "ES"}

ACCOUNT_LABELS = {
    "real": "實體經濟帳",
    "government": "政府財政帳",
    "financing": "債務融資帳",
    "private": "私人部門帳",
    "external": "對外帳",
}
ACCOUNT_WEIGHTS = {
    "real": 15,
    "government": 30,
    "financing": 25,
    "private": 10,
    "external": 20,
}


def _clamp_score(value):
    return round(max(0.0, min(100.0, value)), 1)


def _pair(item):
    history = item.get("history", [])
    latest = history[-1]
    previous = history[-2] if len(history) > 1 else latest
    return latest, previous


def _signed_balance(item, value):
    # ONS A3PT is net borrowing (positive means deficit); the other saved
    # balance series are net lending/surplus (positive means surplus).
    return -value if item.get("id") == "A3PT" else value


def _pct_gdp(item, value, nominal_gdp):
    if "% GDP" in item.get("unit", ""):
        return value
    if item.get("unit") == "USD bn" and nominal_gdp:
        return value / nominal_gdp * 100
    return None


def _pressure_band(score):
    if score >= 70:
        return "顯著長端上行／熊陡壓力"
    if score >= 60:
        return "偏高長端上行壓力"
    if score >= 45:
        return "中性／雙向拉鋸"
    if score >= 35:
        return "偏低長端壓力"
    return "低壓／較有利久期"


def _dimension_signal(score):
    if score >= 65:
        return "上行壓力偏高"
    if score >= 55:
        return "溫和上行壓力"
    if score >= 45:
        return "中性"
    if score >= 35:
        return "溫和下行緩衝"
    return "下行緩衝偏強"


def build_country_ledger_scorecards(data):
    """Translate the five-account framework into an explainable rates score.

    The score is a structural long-end yield/term-premium pressure indicator,
    not a credit rating or a forecast.  It uses only the latest two saved
    official observations and keeps every component visible to the UI.
    """
    scorecards = {}
    for country, market in data["countries"].items():
        series = market.get("series", [])
        by_account = {
            account: [item for item in series if item.get("account") == account]
            for account in ACCOUNT_WEIGHTS
        }

        nominal_gdp = None
        real_series = by_account["real"][0]
        if real_series.get("absolute"):
            nominal_gdp = real_series["absolute"]["history"][-1]["value"]

        dimensions = []

        real_latest, real_previous = _pair(real_series)
        real_delta = real_latest["value"] - real_previous["value"]
        real_score = _clamp_score(
            50 + 8 * (real_latest["value"] - 1.5) + 6 * real_delta
        )
        dimensions.append(
            {
                "key": "real",
                "label": ACCOUNT_LABELS["real"],
                "weight": ACCOUNT_WEIGHTS["real"],
                "score": real_score,
                "signal": _dimension_signal(real_score),
                "evidence": [
                    f"{real_series['label']} {real_latest['value']:.1f}{real_series['unit']}（{real_latest['period']}）",
                    f"較前期 {real_delta:+.1f} 個百分點",
                ],
            }
        )

        government = by_account["government"]
        balance_item = next(
            item
            for item in government
            if item["id"] in {"FYFSGDA188S", "A3PT", "government_balance_gdp"}
        )
        balance_latest, balance_previous = _pair(balance_item)
        balance = _signed_balance(balance_item, balance_latest["value"])
        previous_balance = _signed_balance(balance_item, balance_previous["value"])
        balance_delta = balance - previous_balance
        balance_score = _clamp_score(50 + 4 * (-balance - 3) - 6 * balance_delta)
        interest_item = next(
            (item for item in government if item is not balance_item), None
        )
        government_evidence = [
            f"財政餘額 {balance:+.1f}% GDP（{balance_latest['period']}）",
            f"餘額較前期 {balance_delta:+.1f} 個百分點",
        ]
        if interest_item:
            interest_latest, interest_previous = _pair(interest_item)
            interest_delta = interest_latest["value"] - interest_previous["value"]
            interest_score = _clamp_score(
                50 + 10 * (interest_latest["value"] - 2) + 5 * interest_delta
            )
            government_score = _clamp_score(balance_score * 0.7 + interest_score * 0.3)
            government_evidence.append(
                f"利息支出 {interest_latest['value']:.1f}% GDP（{interest_latest['period']}）"
            )
        else:
            government_score = balance_score
        dimensions.append(
            {
                "key": "government",
                "label": ACCOUNT_LABELS["government"],
                "weight": ACCOUNT_WEIGHTS["government"],
                "score": government_score,
                "signal": _dimension_signal(government_score),
                "evidence": government_evidence,
            }
        )

        financing = by_account["financing"]
        debt_item = next(
            item
            for item in financing
            if item["id"] in {"FYPUGDA188S", "A3PW", "government_debt_gdp"}
        )
        debt_latest, debt_previous = _pair(debt_item)
        debt_delta = debt_latest["value"] - debt_previous["value"]
        debt_score = _clamp_score(
            50 + 0.45 * (debt_latest["value"] - 70) + 5 * debt_delta
        )
        short_item = next(
            (item for item in financing if item.get("id") == "short_term_debt_gdp"),
            None,
        )
        financing_evidence = [
            f"政府債務 {debt_latest['value']:.1f}% GDP（{debt_latest['period']}）",
            f"債務比率較前期 {debt_delta:+.1f} 個百分點",
        ]
        if short_item:
            short_latest, short_previous = _pair(short_item)
            short_delta = short_latest["value"] - short_previous["value"]
            short_score = _clamp_score(
                50 + 3 * (short_latest["value"] - 5) + 5 * short_delta
            )
            financing_score = _clamp_score(debt_score * 0.75 + short_score * 0.25)
            financing_evidence.append(
                f"短期政府債務 {short_latest['value']:.1f}% GDP（{short_latest['period']}）"
            )
        else:
            financing_score = debt_score
        dimensions.append(
            {
                "key": "financing",
                "label": ACCOUNT_LABELS["financing"],
                "weight": ACCOUNT_WEIGHTS["financing"],
                "score": financing_score,
                "signal": _dimension_signal(financing_score),
                "evidence": financing_evidence,
            }
        )

        private_item = by_account["private"][0]
        private_latest, private_previous = _pair(private_item)
        private_delta = private_latest["value"] - private_previous["value"]
        private_score = _clamp_score(
            50 - 2 * (private_latest["value"] - 10) - 5 * private_delta
        )
        dimensions.append(
            {
                "key": "private",
                "label": ACCOUNT_LABELS["private"],
                "weight": ACCOUNT_WEIGHTS["private"],
                "score": private_score,
                "signal": _dimension_signal(private_score),
                "evidence": [
                    f"家庭儲蓄率 {private_latest['value']:.1f}%（{private_latest['period']}）",
                    f"較前期 {private_delta:+.1f} 個百分點",
                ],
            }
        )

        external = by_account["external"]
        current_item = next(
            item
            for item in external
            if "current" in item["id"].lower() or item["id"] in {"IEABCA", "AA6H"}
        )
        current_latest, current_previous = _pair(current_item)
        current_ratio = _pct_gdp(current_item, current_latest["value"], nominal_gdp)
        previous_nominal_gdp = None
        if real_series.get("absolute"):
            previous_nominal_gdp = real_series["absolute"]["history"][-2]["value"]
        previous_current_ratio = _pct_gdp(
            current_item, current_previous["value"], previous_nominal_gdp or nominal_gdp
        )
        if current_ratio is None or previous_current_ratio is None:
            raise ValueError(
                f"{country} current account cannot be normalized for scoring"
            )
        current_delta = current_ratio - previous_current_ratio
        current_score = _clamp_score(50 - 5 * current_ratio - 3 * current_delta)
        external_evidence = [
            f"經常帳 {current_ratio:+.1f}% GDP（{current_latest['period']}）",
            f"較前期 {current_delta:+.1f} 個百分點",
        ]
        niip_item = next((item for item in external if item is not current_item), None)
        if niip_item:
            niip_latest, niip_previous = _pair(niip_item)
            niip_ratio = _pct_gdp(niip_item, niip_latest["value"], nominal_gdp)
            previous_niip_ratio = _pct_gdp(
                niip_item, niip_previous["value"], previous_nominal_gdp or nominal_gdp
            )
            if niip_ratio is not None and previous_niip_ratio is not None:
                niip_delta = niip_ratio - previous_niip_ratio
                niip_score = _clamp_score(50 - 0.2 * niip_ratio - 0.8 * niip_delta)
                external_score = _clamp_score(current_score * 0.65 + niip_score * 0.35)
                external_evidence.append(
                    f"淨國際投資部位 {niip_ratio:+.1f}% GDP（{niip_latest['period']}）"
                )
            else:
                external_score = current_score
        else:
            external_score = current_score
        dimensions.append(
            {
                "key": "external",
                "label": ACCOUNT_LABELS["external"],
                "weight": ACCOUNT_WEIGHTS["external"],
                "score": external_score,
                "signal": _dimension_signal(external_score),
                "evidence": external_evidence,
            }
        )

        total = _clamp_score(
            sum(row["score"] * row["weight"] / 100 for row in dimensions)
        )
        periods = sorted(
            {item["history"][-1]["period"] for item in series if item.get("history")}
        )
        scorecards[country] = {
            "country": country,
            "score": total,
            "band": _pressure_band(total),
            "coverage_pct": round(len(dimensions) / len(ACCOUNT_WEIGHTS) * 100),
            "periods": periods,
            "dimensions": dimensions,
            "interpretation": (
                "分數越高，代表成長、財政缺口、再融資、私人儲蓄與海外融資結構"
                "共同推升長端殖利率／期限溢價的壓力越大。"
            ),
        }
    return scorecards


def _observations(history):
    if not history:
        raise ValueError("ledger history is missing")
    periods = [row.get("period") for row in history]
    if (
        len(set(periods)) != len(periods)
        or periods != sorted(periods)
        or any(not re.fullmatch(r"20\d{2}", period or "") for period in periods)
    ):
        raise ValueError("ledger history periods are invalid or duplicated")
    for row in history:
        value = row.get("value")
        if type(value) not in (int, float) or not math.isfinite(value):
            raise ValueError("ledger history contains a non-finite observation")


@lru_cache(maxsize=128)
def _proof(artifact, fingerprint):
    path = ROOT / artifact
    resolved = path.resolve()
    cache_root = ROOT / "data/reference-source"
    if resolved.parent.parent != cache_root.resolve() or not re.fullmatch(
        r"ledger-absolute-\d{8}", resolved.parent.name
    ):
        raise ValueError("absolute ledger proof is outside its evidence directory")
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != fingerprint:
        raise ValueError(
            "absolute ledger original artifact does not match its fingerprint"
        )
    return raw.decode("utf-8-sig")


def _source_values(country, original, absolute):
    """Recompute unit conversion from the retained original, not from a ratio."""
    proof = absolute["provenance"]
    raw = _proof(proof["artifact"], proof["sha256"])
    host = urlsplit(proof["url"]).hostname
    if host == "ec.europa.eu":
        data = json.loads(raw)
        ids, sizes = data["id"], data["size"]
        # Every categorical axis was explicitly filtered. Time is the only varying axis.
        if any(size != 1 for key, size in zip(ids, sizes) if key != "time"):
            raise ValueError("absolute ledger Eurostat query has unfiltered dimensions")
        time_axis = ids.index("time")
        categories = data["dimension"]["time"]["category"]["index"]
        times = {index: period for period, index in categories.items()}
        result = {}
        for key, value in data.get("value", {}).items():
            stride = math.prod(sizes[time_axis + 1 :])
            period = times[(int(key) // stride) % sizes[time_axis]]
            if original["frequency"] == "Q4":
                if not period.endswith("-Q4"):
                    continue
                period = period[:4]
            if re.fullmatch(r"20\d{2}", period):
                result[period] = round(value / 1000, 4)
        return result
    if host == "www.ons.gov.uk":
        data = json.loads(raw)
        rows = data["quarters" if original["frequency"] == "Q4" else "years"]
        result = {}
        sign = -1 if country == "UK" and original["id"] == "A3PT" else 1
        for row in rows:
            period = row["date"]
            if original["frequency"] == "Q4":
                if not period.endswith(" Q4"):
                    continue
                period = period[:4]
            if re.fullmatch(r"20\d{2}", period) and row["value"] not in {"", ".."}:
                result[period] = round(float(row["value"]) * sign / 1000, 4)
        return result
    rows = list(csv.DictReader(StringIO(raw)))
    code = absolute["id"]
    scale = 0.001 if code in {"FYFSD", "FYOINT"} else 1
    grouped = {}
    for row in rows:
        value = row.get(code)
        if value not in {None, "", "."}:
            grouped.setdefault(row["observation_date"][:4], []).append(
                float(value) * scale
            )
    if code == "PMSAVE":
        return {
            year: round(sum(values) / 12, 4)
            for year, values in grouped.items()
            if len(values) == 12
        }
    if any(len(values) != 1 for values in grouped.values()):
        raise ValueError("annual absolute ledger series is not annual")
    return {year: round(values[0], 4) for year, values in grouped.items()}


def validate_country_ledger(data):
    if set(data.get("countries", {})) != COUNTRIES or not data.get(
        "absolute_generated_at"
    ):
        raise ValueError("absolute ledger must cover all seven countries")
    for country, market in data["countries"].items():
        for item in market["series"]:
            _observations(item["history"])
            absolute = item.get("absolute")
            if not absolute:
                if not (
                    country == "US"
                    and item["id"] in {"IEABCA", "IIPUSNETIA"}
                    and item["unit"] == "USD bn"
                ):
                    raise ValueError(
                        "non-monetary ledger is missing an absolute companion"
                    )
                continue
            _observations(absolute["history"])
            if absolute.get("unit") != {"US": "USD bn", "UK": "GBP bn"}.get(
                country, "EUR bn"
            ):
                raise ValueError("absolute ledger currency does not match its country")
            if absolute.get("relation") not in {"context", "numerator"}:
                raise ValueError("absolute ledger relationship must be explicit")
            if not all(
                absolute.get(key)
                for key in ("label", "definition", "note", "source_name", "source_url")
            ):
                raise ValueError("absolute ledger source definition is incomplete")
            urls = [absolute["source_url"], absolute["provenance"]["url"]]
            if not absolute["provenance"].get("retrieved_at"):
                raise ValueError("absolute ledger retrieval vintage is missing")
            for url in urls:
                parsed = urlsplit(url)
                if (
                    parsed.scheme != "https"
                    or parsed.hostname not in HOSTS
                    or parsed.username
                    or parsed.password
                ):
                    raise ValueError("absolute ledger does not have an official source")
            evidence = _source_values(country, item, absolute)
            for row in absolute["history"]:
                if (
                    row["period"] not in evidence
                    or abs(row["value"] - evidence[row["period"]]) > 0.00001
                ):
                    raise ValueError(
                        "absolute ledger observation differs from its official original"
                    )
            if not {row["period"] for row in absolute["history"]} & {
                row["period"] for row in item["history"]
            }:
                raise ValueError("absolute ledger has no exactly matching period")
    return data


@lru_cache(maxsize=1)
def _read_snapshot(mtime):
    return validate_country_ledger(
        json.loads((ROOT / "config/country_ledger_history.json").read_text())
    )


def country_ledger_history():
    return _read_snapshot(
        (ROOT / "config/country_ledger_history.json").stat().st_mtime_ns
    )
