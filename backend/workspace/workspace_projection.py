"""Trader-facing official audit data plus a clearly separated desk-analysis layer."""

import hashlib
import json
import re
from datetime import datetime, timezone

from backend.market.country_accounts import (
    build_country_ledger_scorecards,
    country_ledger_history,
)
from backend.market.forecast_archive import central_bank_forecasts
from backend.market.policy_analysis import central_bank_analysis
from backend.storage.sqlite_store import COUNTRY_DIR, ROOT, connect
from backend.validation.data_audit import build_data_quality_report
from backend.validation.official_bank_facts import verified_central_banks
from backend.validation.official_fiscal_facts import verified_fiscal
from backend.validation.official_industry_facts import verified_regional_industry
from backend.validation.official_international_facts import verified_international
from backend.validation.regional_review import regional_review

CATEGORIES = {
    "inflation": "通膨",
    "growth": "成長",
    "employment": "就業",
    "wages": "薪資",
    "surveys": "調查",
    "other": "其他已核實數據",
}
HIDDEN_WORKSPACE_SERIES = {
    ("US", "US_INDUSTRIAL_PRODUCTION"),
    # Keep the annual medians in the audit. The live survey card uses monthly data.
    ("US", "MACRO_US_SURVEYS_HEADLINE"),
}
BLS_CPI_SERIES = {
    "CPI_US_ALL": ("CUUR0000SA0", "CPI-U：全體城市消費者、全項目"),
    "CPI_US_CORE": ("CUUR0000SA0L1E", "核心 CPI-U：排除食品與能源"),
}


def euro_area_hicp_breadth():
    """Project the saved Eurostat country matrix into the active workspace.

    This is intentionally a narrow projection: it exposes only the official
    all-items HICP observations and the ECB voting rotation needed by the
    country threshold view, rather than re-enabling the retired market-map API.
    """
    config = json.loads(
        (ROOT / "config" / "central_banks.json").read_text(encoding="utf-8")
    )["hicp"]
    reference_period = config["voting_rights"]["reference_period"]
    observation_date = reference_period + "-01"
    country_names = {
        item["country"]: item["name"]
        for item in config["series"]
        if item["country"] != "EA"
    }
    voting_countries = set(config["voting_rights"]["countries_with_vote"])
    with connect(COUNTRY_DIR / "market_ea.sqlite3") as conn:
        rows = conn.execute(
            """SELECT series_id,value,unit,source,received_at
               FROM macro_observations
               WHERE observation_date=?
                 AND series_id LIKE 'HICP_%_ALL_ITEMS_YOY'
                 AND series_id!='HICP_EA_ALL_ITEMS_YOY'
               ORDER BY series_id""",
            (observation_date,),
        ).fetchall()
    countries = []
    for row in rows:
        code = row["series_id"][5:7]
        if code not in country_names:
            continue
        countries.append(
            {
                "country": code,
                "name": country_names[code],
                "annual_rate": float(row["value"]),
                "unit": row["unit"],
                "has_vote": code in voting_countries,
                "received_at": row["received_at"],
            }
        )
    threshold = float(config.get("threshold", 2.0))
    above_count = sum(item["annual_rate"] >= threshold for item in countries)
    return {
        "reference_period": reference_period,
        "released_at": config["released_at"],
        "threshold": threshold,
        "source_name": config["source"],
        "source_url": config["source_url"],
        "voting_source_url": config["voting_rights"]["source_url"],
        "countries": countries,
        "country_count": len(countries),
        "above_threshold_count": above_count,
        "voting_country_count": sum(item["has_vote"] for item in countries),
    }


def regional_structure_snapshot():
    """Return the saved regional display data in the shape used by the workspace.

    The reviewed regional dataset remains the authority for current source/status
    labels.  This snapshot restores the richer regional tables that were retained
    in config/regional_structure.json but had stopped being projected to the UI.
    """
    path = ROOT / "config" / "regional_structure.json"
    if not path.exists():
        return {"as_of": "", "methodology": "", "markets": {}}
    data = json.loads(path.read_text(encoding="utf-8"))
    markets = data.get("markets", [])
    return {
        "as_of": data.get("as_of", ""),
        "methodology": data.get("methodology", ""),
        "markets": {
            market["code"]: market
            for market in markets
            if isinstance(market, dict) and market.get("code")
        },
    }


def bls_cpi_source(row):
    spec = BLS_CPI_SERIES.get(row["series_id"])
    if row["country"] != "US" or not spec or row["status"] != "verified":
        return None
    sid, scope = spec
    api_url = "https://api.bls.gov/publicAPI/v2/timeseries/data/" + sid
    if row["source_url"] != api_url or row["unit"] != "% y/y":
        return None
    return dict(
        agency="美國勞工統計局（BLS）",
        series_id=sid,
        scope=scope,
        adjustment="未季節調整（NSA）",
        frequency="每月",
        formula="（本月未季調指數 ÷ 去年同月未季調指數 − 1）× 100；四捨五入至小數一位",
        snapshot_date=row["release_vintage"],
        data_url="https://data.bls.gov/timeseries/" + sid,
        api_url=api_url,
        release_url="https://www.bls.gov/news.release/cpi.toc.htm",
    )


def period_key(period):
    p = re.sub(r"[ -]?Q", "Q", period)
    if "YTD" in p:
        return p[:4] + "-99"
    if re.fullmatch(r"\d{4}Q[1-4]", p):
        return p[:4] + f"-{int(p[-1])*3:02d}"
    if re.fullmatch(r"\d{4}", p):
        return p + "-12"
    return p


def desk_energy_monitor():
    """Load the structural energy monitor as a clearly labelled desk-analysis layer."""
    path = ROOT / "config" / "energy_monitor.json"
    if not path.exists():
        return {"as_of": "", "methodology": "", "status": "unavailable", "markets": []}
    raw = json.loads(path.read_text(encoding="utf-8"))
    return {
        "as_of": raw.get("as_of", ""),
        "methodology": raw.get("methodology", ""),
        "status": "desk_analysis_pending_field_verification",
        "markets": raw.get("markets", []),
    }


def sovereign_context_snapshots():
    """Expose the reviewed sovereign GDP context used by the country workspace."""
    path = ROOT / "config" / "sovereign_context.json"
    if not path.exists():
        return {}
    raw = json.loads(path.read_text(encoding="utf-8"))
    return {country["code"]: country for country in raw.get("countries", [])}


def tax_system_snapshots():
    """Expose tax system, revenue mix, reforms, and fixed income tax rules."""
    path = ROOT / "config" / "tax_system.json"
    if not path.exists():
        return {}
    raw = json.loads(path.read_text(encoding="utf-8"))
    as_of = raw.get("as_of", "")
    return {
        market["code"]: {**market, "as_of": as_of}
        for market in raw.get("markets", [])
    }


def fiscal_playbook_snapshots():
    """Expose budget process and political calendar per country."""
    path = ROOT / "config" / "country_playbook.json"
    if not path.exists():
        return {}
    raw = json.loads(path.read_text(encoding="utf-8"))
    as_of = raw.get("as_of", "")
    return {
        market["code"]: {
            "code": market["code"],
            "name": market.get("name", ""),
            "as_of": as_of,
            "budget_process": market.get("budget_process"),
            "political_calendar": market.get("political_calendar", []),
        }
        for market in raw.get("markets", [])
    }


def navigation_labels():
    labels = {}
    data = json.loads((ROOT / "config/macro_detail.json").read_text())
    for market in data["markets"]:
        for category, dimension in market["dimensions"].items():
            labels[
                (market["code"], f'MACRO_{market["code"]}_{category.upper()}_HEADLINE')
            ] = (CATEGORIES.get(category, category) + "年度／YTD", category)
            for indicator in dimension.get("indicators", []):
                labels[(market["code"], indicator["series_id"])] = (
                    indicator.get("label", indicator["series_id"]),
                    category,
                )
    return labels


def fallback_label(sid):
    names = {
        "ECONOMIC_SENTIMENT": ("經濟信心指數", "surveys"),
        "GDP": ("GDP", "growth"),
        "GDP_MONTHLY": ("月度 GDP", "growth"),
        "INDUSTRIAL_PRODUCTION": ("工業生產", "growth"),
        "RETAIL_TRADE": ("零售貿易", "growth"),
        "RETAIL_SALES": ("零售銷售", "growth"),
        "UNEMPLOYMENT": ("失業率", "employment"),
        "WAGES": ("薪資成長", "wages"),
        "PAYE": ("PAYE 受僱人數", "employment"),
        "JOLTS": ("JOLTS 職缺", "employment"),
        "PAYROLLS": ("非農就業", "employment"),
    }
    return names.get(sid.partition("_")[2], (sid, "other"))


def _workspace_observations(rows):
    """Group by display series without changing the audit identity of each point."""
    grouped = {}
    for row in rows:
        country, sid, period = row["country"], row["series_id"], row["period"]
        if (country, sid) in HIDDEN_WORKSPACE_SERIES:
            continue
        if row["status"] not in {"verified", "official_missing"}:
            continue
        # The legacy BEA series also holds quarters absent from the release feed.
        if (country, sid) == ("US", "GDP_US_REAL"):
            if row["unit"] != "% SAAR" or not re.fullmatch(r"\d{4}-Q[1-4]", period):
                continue
            sid = "US_GDP"
        key = (country, sid, period)
        old = grouped.get(key)
        # On equal vintages prefer the primary series, independent of input order.
        if old is None or (row["release_vintage"], row["series_id"] == sid) > (
            old["release_vintage"],
            old["series_id"] == sid,
        ):
            grouped[key] = row
    return grouped


def _entity_key(row):
    return f'macro:{row["series_id"]}:{row["period"]}'


def project(audit, updates):
    labels = navigation_labels()
    grouped = _workspace_observations(audit["observation_inventory"])
    current = {(row["country"], _entity_key(row)): row for row in grouped.values()}
    items = []
    for receipt in updates["items"]:
        if receipt.get("kind") == "report":
            items.append(receipt)
            continue
        row = current.get((receipt["country"], receipt["entity_key"]))
        if (
            row
            and row["value"] is not None
            and receipt.get("source_url") == row["source_url"]
            and receipt.get("display") == f"{row['value']:g} {row['unit']}"
        ):
            items.append(receipt)
    updates = {
        **updates,
        "items": items,
        "counts": {
            k: sum(r["change_type"] == k for r in items)
            for k in ("new", "changed", "synced")
        },
    }
    changed = {(r["country"], r["entity_key"]): r for r in items}
    series = {}
    for (country, sid, period), row in grouped.items():
        label, category = labels.get((country, sid), fallback_label(sid))
        entity_key = _entity_key(row)
        receipt = changed.get((country, entity_key))
        if receipt and (
            row["value"] is None
            or receipt.get("source_url") != row["source_url"]
            or receipt.get("display") != f"{row['value']:g} {row['unit']}"
        ):
            receipt = None
        point = {
            k: row.get(k)
            for k in (
                "country",
                "series_id",
                "period",
                "release_vintage",
                "value",
                "unit",
                "status",
                "verification_kind",
                "verified_at",
                "source_url",
                "source_artifact",
                "reference_url",
                "observation_notes",
                "source_flags",
                "version_label",
                "calculation",
            )
        }
        point.update(
            id=f'{country}:{row["series_id"]}:{period}:{row["release_vintage"]}',
            entity_key=entity_key,
            label=label,
            category=category,
            source_name=row["current_source"],
            verification_scope=(
                "bloomberg_history"
                if row["verification_kind"] == "bloomberg"
                else "official_inputs_and_calculation"
                if row["verification_kind"] == "calculated"
                else (
                    "published_observation"
                    if row["status"] == "verified"
                    else "official_missing"
                )
            ),
            update=receipt,
        )
        point["official_series"] = bls_cpi_source(row)
        series.setdefault(
            (country, sid),
            dict(
                country=country,
                series_id=sid,
                label=label,
                category=category,
                history=[],
            ),
        )["history"].append(point)
    observations = []
    for item in series.values():
        item["history"].sort(key=lambda p: (period_key(p["period"]), p["period"]))
        # A missing latest period must remain missing, not fall back silently.
        item["latest"] = item["history"][-1]
        observations.append(item)
    communications = []
    allowed = (
        "kind",
        "country",
        "bank",
        "date",
        "speaker",
        "title",
        "summary",
        "source_url",
        "official_source_url",
        "verified_at",
        "original_excerpt",
        "verification_scope",
        "source_section",
        "date_scope",
        "identity_source_url",
    )
    for row in audit["speech_inventory"]:
        if row["status"] != "verified":
            continue
        record = {k: row.get(k, "") for k in allowed}
        record["id"] = hashlib.sha256(
            json.dumps(record, sort_keys=True, ensure_ascii=False).encode()
        ).hexdigest()[:24]
        communications.append(record)
    communications.sort(key=lambda r: r["date"], reverse=True)
    officials = [
        dict(
            country=r["country"],
            speaker=r["speaker"],
            role=r["title"],
            source_url=r["identity_source_url"],
            verified_at=r["identity_verified_at"],
        )
        for r in audit["speech_inventory"]
        if r.get("identity_status") == "verified"
    ]
    from backend.validation.verified_dashboard_facts import FACTS

    decision_urls = {
        f["source_url"] for f in FACTS if f["id"].startswith(("fed-", "boe-", "ecb-"))
    }
    decisions = [
        r
        for r in communications
        if r["verification_scope"] == "reviewed_decision_facts"
        or (
            r["verification_scope"] == "reviewed_summary_or_decision"
            and r["source_url"] in decision_urls
        )
    ]
    # Bloomberg product marks are served separately by /api/products.
    unavailable = {
        "rates-fiscal": "官方歷史、財政／稅制、標售紀錄、預算與政治制度、房貸傳導與市場慣例已恢復顯示；部分國別細項仍標註口徑範圍與參考來源。",
        "energy": "能源價格、依賴與風險情境尚未逐項核對。",
        "calendar": "尚無已核實的未來發布日程；歷史統計期間不能替代發布日曆。",
    }
    ledger = country_ledger_history()
    ledger_with_scores = {
        **ledger,
        "scorecards": build_country_ledger_scorecards(ledger),
    }
    return dict(
        generated_at=datetime.now(timezone.utc).isoformat(),
        categories=CATEGORIES,
        countries=["US", "UK", "EA", "DE", "FR", "IT", "ES"],
        series=sorted(
            observations, key=lambda r: (r["country"], r["category"], r["label"])
        ),
        communications=communications,
        officials=officials,
        decisions=decisions,
        updates=updates,
        quality=audit["summary"],
        unavailable=unavailable,
        country_ledger=ledger_with_scores,
        sovereign_context=sovereign_context_snapshots(),
        tax_system=tax_system_snapshots(),
        fiscal_playbook=fiscal_playbook_snapshots(),
        energy_monitor=desk_energy_monitor(),
        fiscal_review=verified_fiscal(),
        central_bank_frameworks=verified_central_banks(),
        regional_industry=verified_regional_industry(),
        regional_structure=regional_structure_snapshot(),
        regional_review=regional_review(),
        central_bank_analysis=central_bank_analysis(),
        central_bank_forecasts=central_bank_forecasts(),
        hicp_breadth=euro_area_hicp_breadth(),
        quotes=[],
        international_events=verified_international(),
        valuation_available=False,
    )


def trader_workspace():
    from backend.market.daily_refresh import today_updates

    audit = build_data_quality_report()
    return project(audit, today_updates())


def manual_record(kind, row):
    """Project manual inputs and explicit rate estimates; exclude legacy valuations."""
    fields = {
        "positions": "id external_position_id deleted_at group_id book trade_date asset_class country currency ticker direction quantity notional entry_price maturity_date tenor_bucket status linked_trade_sheet_id strategy_combo combo_leg paired_ticker combo_notes created_at updated_at",
        "trades": "id title asset_class country tenor status market_pricing view_difference catalyst rationale invalidation holding_period liquidity_exit linked_position_id created_at updated_at",
        "reviews": "id review_date pnl_attribution judgment execution learning tomorrow_plan morning_checkin_at evening_checkout_at created_at updated_at",
    }[kind].split()
    result = {k: row.get(k) for k in fields}
    result.update(record_source="legacy_record", valuation_available=False)
    if kind == "positions" and row.get("source") in {"manual", "csv"}:
        result["record_source"] = "user_input"
    if kind == "positions":
        from backend.workspace.position_rate_pnl import estimate

        details = row.get("details")
        result["exit_rate"] = (
            details.get("exit_rate") if isinstance(details, dict) else None
        )
        result["rate_pnl_estimate"] = estimate(row)
        result["has_executions"] = (
            bool(details.get("execution_ledger"))
            if isinstance(details, dict)
            else False
        )
        cfg = details.get("bbg_valuation") if isinstance(details, dict) else None
        cfg = cfg if isinstance(cfg, dict) else {}
        result.update(
            {
                "bbg_" + key: value
                for key, value in cfg.items()
                if key
                in {"model", "ticker", "field", "effective_from", "dv01", "multiplier"}
            }
        )
    if kind == "trades":
        scenarios = row.get("scenarios") or {}
        result["manual_legs"] = (
            scenarios.get("manual_legs", []) if isinstance(scenarios, dict) else []
        )
        result["reference_ids"] = (
            scenarios.get("reference_ids", []) if isinstance(scenarios, dict) else []
        )
        if (
            isinstance(scenarios, dict)
            and scenarios.get("record_source") == "user_input"
        ):
            result["record_source"] = "user_input"
    if kind == "reviews":
        snapshot = row.get("snapshot") or {}
        result["reference_ids"] = (
            snapshot.get("user_reference_ids", []) if isinstance(snapshot, dict) else []
        )
        if isinstance(snapshot, dict) and snapshot.get("record_source") == "user_input":
            result["record_source"] = "user_input"
    return result


def validate_references(payload):
    if "reference_ids" not in payload:
        return []
    refs = payload["reference_ids"]
    if (
        not isinstance(refs, list)
        or len(refs) > 100
        or any(not isinstance(r, str) for r in refs)
    ):
        return ["引用必須是最多100個已核實觀測識別"]
    if not refs:
        return []
    audit = build_data_quality_report()
    valid = {
        f'{r["country"]}:{r["series_id"]}:{r["period"]}:{r["release_vintage"]}'
        for r in audit["observation_inventory"]
        if r["status"] == "verified"
    }
    return ["引用已失效或不是已核實觀測：" + r for r in refs if r not in valid]
