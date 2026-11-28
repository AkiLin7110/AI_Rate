"""Evidence for dates, curves, execution and causality, without invented PnL.

Reference-date calculations are not archived historical observations. A successful
Bloomberg transport may still contain native field errors; retain both.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from backend.market import fx_swap_aud_events as aud
from backend.market import fx_swap_costs as costs
from backend.market import fx_swap_curves as curves
from backend.market import fx_swap_event_study as study
from backend.market import fx_swap_execution as execution
from backend.market import fx_swap_local_operations as local_ops
from backend.market import fx_swap_nzd as nzd
from backend.market import fx_swap_pnl as pnl
from backend.market import fx_swap_research_data as data

SAMPLE_DAYS = (
    "2020-03-16",
    "2020-12-24",
    "2021-06-29",
    "2022-09-28",
    "2023-03-10",
    "2024-06-27",
    "2025-12-24",
    "2026-06-26",
    "2026-10-29",
    "2026-11-26",
    "2026-11-27",
)


def capture_request(
    directory: Path, name: str, operation: str, parameters: dict, execute=None
) -> dict:
    """Resume only the same request; preserve unsuccessful attempts separately."""
    from backend.market import bloomberg_parallels as bridge

    execute = execute or bridge._execute
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{name}.json"
    key = dict(operation=operation, parameters=parameters)
    if path.exists():
        previous = json.loads(path.read_text())
        if all(previous.get(k) == v for k, v in key.items()) and previous.get(
            "response"
        ):
            return previous
    result = dict(
        **key, requested_at=datetime.now(timezone.utc).isoformat(), attempts=[]
    )
    for attempt in range(2):
        started = datetime.now(timezone.utc).isoformat()
        try:
            response = execute(
                operation,
                bridge.configuration(),
                compact_worker=True,
                **parameters,
                request_nonce=f"{name}-{attempt}",
            )
            result["response"] = response
            result["attempts"].append(dict(started_at=started, transport="ok"))
            break
        except (RuntimeError, OSError, ValueError) as exc:
            result["attempts"].append(
                dict(started_at=started, transport="error", error=str(exc))
            )
    result["received_at"] = datetime.now(timezone.utc).isoformat()
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result


def date_rows(receipt: dict, day: str) -> tuple[list[dict], list[dict]]:
    """Extract complete near/far calculations, never current or error responses."""
    expected = [dict(fieldId="REFERENCE_DATE", value=day.replace("-", ""))]
    if (
        receipt.get("operation") != "reference_override"
        or receipt.get("parameters", {}).get("overrides") != expected
    ):
        raise ValueError("A matching historical reference-date override is required")
    raw = receipt.get("response", {}).get("rows", [])
    mapped = {}
    for row in raw:
        key = row.get("security", "").upper()
        if key in mapped:
            raise ValueError("Duplicate Bloomberg security response")
        mapped[key] = row
    result, errors = [], []
    for pair, (local, spot, _, _) in study.PAIRS.items():
        for tenor in data.TENORS:
            near_row = mapped.get(spot.upper(), {})
            far_row = mapped.get(f"{local}{tenor} Curncy".upper(), {})
            try:
                if any(
                    r.get("errors") or r.get("invalid") or r.get("error")
                    for r in (near_row, far_row)
                ):
                    raise ValueError("Native Bloomberg security/field error")
                near = date.fromisoformat(
                    near_row["fields"]["SETTLE_DT"][:10]
                ).isoformat()
                far = date.fromisoformat(
                    far_row["fields"]["SETTLE_DT"][:10]
                ).isoformat()
                if not day <= near < far:
                    raise ValueError("Invalid settlement date order")
                model_near, model_far = study.model_value_dates(pair, day, tenor)
                result.append(
                    dict(
                        pair=pair,
                        day=day,
                        tenor=tenor,
                        near=near,
                        far=far,
                        model_near=model_near,
                        model_far=model_far,
                        matches_model=(near, far) == (model_near, model_far),
                        source_type="bloomberg_reference_date_calculation",
                        archived_historical=False,
                    )
                )
            except (KeyError, ValueError, TypeError) as exc:
                errors.append(dict(pair=pair, day=day, tenor=tenor, reason=str(exc)))
    return result, errors


def capture_dates(
    directory: Path, days=SAMPLE_DAYS, execute=None, progress=None
) -> dict:
    securities = [
        ticker
        for local, spot, _, _ in study.PAIRS.values()
        for ticker in (spot, *[f"{local}{t} Curncy" for t in data.TENORS])
    ]
    rows, errors = [], []
    for day in days:
        date.fromisoformat(day)
        receipt = capture_request(
            directory,
            f"dates-{day}",
            "reference_override",
            dict(
                securities=securities,
                fields=["SETTLE_DT"],
                overrides=[dict(fieldId="REFERENCE_DATE", value=day.replace("-", ""))],
            ),
            execute,
        )
        complete, failed = date_rows(receipt, day)
        rows.extend(complete)
        errors.extend(failed)
        if progress:
            progress(dict(day=day, rows=len(complete), errors=len(failed)))
    output = dict(
        rows=rows,
        errors=errors,
        model_mismatches=sum(not r["matches_model"] for r in rows),
        scope="sample_only_vendor_recalculation_not_historical_archive",
    )
    (directory / "date-comparison.json").write_text(
        json.dumps(output, indent=2), encoding="utf-8"
    )
    return output


def quote_coverage(database: Path) -> dict:
    with closing(data.connect(database)) as conn:
        return dict(
            quotes=conn.execute("SELECT count(*) FROM quotes").fetchone()[0],
            imported_value_dates=conn.execute(
                "SELECT count(*) FROM value_dates"
            ).fetchone()[0],
            imported_events=conn.execute("SELECT count(*) FROM events").fetchone()[0],
            quote_groups=[
                dict(r)
                for r in conn.execute(
                    "SELECT ticker,field,count(*) AS rows,min(day) AS first,max(day) AS last "
                    "FROM quotes GROUP BY ticker,field ORDER BY ticker,field"
                )
            ],
        )


def curve_nodes(receipt: dict) -> list[dict]:
    """Read native bulk rows, preserving all dated nodes and their curve identity."""
    params = receipt.get("parameters", {})
    overrides = {r["fieldId"]: r["value"] for r in params.get("overrides", [])}
    if (
        receipt.get("operation") != "reference_override"
        or "REFERENCE_DATE" not in overrides
        or "INTEREST_RATE_CURVE_ANALYTICS" not in params.get("fields", [])
    ):
        raise ValueError("Historical curve date is required")
    day = datetime.strptime(overrides["REFERENCE_DATE"], "%Y%m%d").date().isoformat()
    expected = {s.upper() for s in params.get("securities", [])}
    rows = []
    messages = "\n".join(receipt.get("response", {}).get("messages", []))
    for segment in re.split(r'(?m)(?=^\s*security\s*=\s*")', messages):
        match = re.search(r'security\s*=\s*"([^"]+)"', segment)
        if not match:
            continue
        security = match[1]
        if security.upper() not in expected or re.search(
            r"\b(?:errorInfo|securityError|responseError)\s*=", segment
        ):
            continue
        for body in re.findall(
            r"INTEREST_RATE_CURVE_ANALYTICS\s*=\s*\{([^{}]*)\}", segment
        ):

            def value(name):
                m = re.search(r"(?m)^\s*" + re.escape(name) + r"\s*=\s*(.*?)\s*$", body)
                if not m:
                    raise ValueError("Incomplete curve node")
                return m[1].strip('"')

            node_day = date.fromisoformat(value("DATE")).isoformat()
            df = float(value("DISCOUNT FACTOR"))
            zero = float(value("ZERO RATE"))
            if (
                node_day <= day
                or df <= 0
                or not all(math.isfinite(v) for v in (df, zero))
            ):
                raise ValueError("Invalid curve date or discount factor")
            rows.append(
                dict(
                    security=security,
                    curve_date=day,
                    date=node_day,
                    term=value("TERM"),
                    discount_factor=df,
                    zero_rate=zero,
                )
            )
    for security in {r["security"] for r in rows}:
        anchors = [r for r in rows if r["security"] == security and r["term"] == "1D"]
        expected_day = (date.fromisoformat(day) + timedelta(days=1)).isoformat()
        if not anchors or any(r["date"] != expected_day for r in anchors):
            raise ValueError("Curve date override is not corroborated by its 1D node")
    return rows


def capture_curves(
    directory: Path, days=("2020-03-16", "2026-06-26"), execute=None, progress=None
):
    rows, failures = [], []
    for day in days:
        receipt = capture_request(
            directory,
            f"eur-usd-curves-{day}",
            "reference_override",
            dict(
                securities=["YCSW0514 Index", "YCSW0490 Index"],
                fields=["INTEREST_RATE_CURVE_ANALYTICS"],
                overrides=[dict(fieldId="REFERENCE_DATE", value=day.replace("-", ""))],
            ),
            execute,
        )
        nodes = curve_nodes(receipt)
        rows.extend(nodes)
        missing = {"YCSW0514 Index", "YCSW0490 Index"} - {r["security"] for r in nodes}
        failures.extend(dict(day=day, security=s) for s in sorted(missing))
        if progress:
            progress(dict(day=day, nodes=len(nodes), missing=sorted(missing)))
    result = dict(
        rows=rows,
        failures=failures,
        scope="Historical standalone EUR ESTR and USD SOFR analytics; not a CSA-matched FX valuation",
    )
    (directory / "curve-samples.json").write_text(
        json.dumps(result, indent=2), encoding="utf-8"
    )
    return result


def ledger_mark(record: dict, *, execution_assumption: dict | None = None) -> dict:
    """Mechanical valuation only; requires dated evidence and funded cash accounts.

    Passing this function establishes neither real execution nor profitability.
    Discount factors must already be collateral- and basis-consistent.
    """
    assumed = bool(execution_assumption and execution_assumption.get("enabled"))
    if assumed and execution_assumption.get("scenario_id") != execution.SCENARIO_ID:
        raise ValueError("Unknown execution assumption")
    required = (
        "trade_id",
        "pair",
        "near_date",
        "far_date",
        "valuation_at",
        "market_available_at",
        "execution_source",
        "csa_source",
        "curve_source",
        "funding_source",
        "cost_source",
        "spot",
        "base_cash",
        "quote_cash",
        "far_base",
        "far_quote",
        "base_df",
        "quote_df",
        "curve_maturity_date",
        "curve_valuation_date",
        "costs_quote",
    )
    missing = [
        k
        for k in required
        if not (assumed and k == "execution_source")
        and (record.get(k) is None or record.get(k) == "")
    ]
    if missing:
        return dict(
            status="blocked_missing_inputs",
            missing=missing,
            net_pv_quote=None,
            execution_assumed=assumed,
            execution_verified=False,
        )
    if record["pair"] not in study.PAIRS:
        raise ValueError("Unsupported FX pair")
    as_of = datetime.fromisoformat(record["valuation_at"])
    available = datetime.fromisoformat(record["market_available_at"])
    if as_of.tzinfo is None or available.tzinfo is None or available > as_of:
        raise ValueError("Market data must have known timezone-aware availability")
    near, far = date.fromisoformat(record["near_date"]), date.fromisoformat(
        record["far_date"]
    )
    if not near <= as_of.date() < far:
        raise ValueError("Post-near, pre-far funded ledger is required")
    if date.fromisoformat(record["curve_maturity_date"]) != far:
        raise ValueError(
            "Discount factors must target the original far date, not a new tenor"
        )
    if date.fromisoformat(record["curve_valuation_date"]) != as_of.date():
        raise ValueError("Curve valuation date must match the ledger mark")
    numeric = (
        "spot",
        "base_cash",
        "quote_cash",
        "far_base",
        "far_quote",
        "base_df",
        "quote_df",
        "costs_quote",
    )
    values = {k: float(record[k]) for k in numeric}
    if not all(math.isfinite(v) for v in values.values()):
        raise ValueError("Non-finite ledger amount")
    if record.get("costs_embedded_in_cashflows") is True and values["costs_quote"] != 0:
        raise ValueError(
            "Spread or fees already embedded in cashflows must not be deducted twice"
        )
    value = study.contract_pv_quote(
        [
            dict(
                date=far.isoformat(), base=values["far_base"], quote=values["far_quote"]
            )
        ],
        as_of.date().isoformat(),
        values["spot"],
        lambda _: values["base_df"],
        lambda _: values["quote_df"],
        base_cash=values["base_cash"],
        quote_cash=values["quote_cash"],
        costs_quote=values["costs_quote"],
    )
    return dict(
        status=(
            "assumed_execution_valuation_only"
            if assumed
            else "mechanical_valuation_only"
        ),
        missing=[],
        net_pv_quote=value,
        components_quote=dict(
            funded_base_cash=values["base_cash"] * values["spot"],
            funded_quote_cash=values["quote_cash"],
            original_far_base_pv=values["far_base"]
            * values["spot"]
            * values["base_df"],
            original_far_quote_pv=values["far_quote"] * values["quote_df"],
            explicit_cost_deduction=-values["costs_quote"],
        ),
        original_far_date=far.isoformat(),
        curve_maturity_date=record["curve_maturity_date"],
        report_currency=record["pair"].split("/")[1],
        execution_verified=False,
        execution_assumed=assumed,
        execution_scenario_id=execution.SCENARIO_ID if assumed else None,
        profitable_strategy_established=False,
    )


def build_verification(database: Path, receipts: Path, study_report: dict) -> dict:
    def read(name):
        path = receipts / name
        return json.loads(path.read_text()) if path.exists() else {}

    comparison_path = receipts / "date-comparison.json"
    comparison = (
        json.loads(comparison_path.read_text())
        if comparison_path.exists()
        else dict(rows=[], errors=[])
    )
    coverage = quote_coverage(database)
    definitions = {
        r["id"]: r for r in read("official-definitions.json").get("checks", [])
    }
    internal_absent = read("internal-records.json").get("user_reported_absent") is True
    contracts = read("contract-status.json")
    signed = (
        contracts.get("isda_signed") is True and contracts.get("csa_signed") is True
    )
    curve_help = bool(
        read("discount-field-search.json").get("response", {}).get("messages")
    )
    curve_samples = read("curve-samples.json")
    quotes = data.load_quotes(database)
    matched_curves = curves.match_samples(
        comparison["rows"], curve_samples.get("rows", []), quotes
    )
    execution_assumption = execution.execution_policy(read("execution-assumption.json"))
    assumed = execution_assumption["enabled"]
    assumed_fills = execution.execution_samples(
        execution_assumption, comparison["rows"], quotes
    )
    cost_assumption = costs.cost_policy(read("cost-assumption.json"))
    if cost_assumption["enabled"]:
        execution_assumption["funding_roll_capital"] = (
            "excluded_from_spread_only_estimate_not_verified_zero"
        )
    spread_costs = costs.cost_samples(
        cost_assumption, execution_assumption, comparison["rows"], quotes
    )
    nzd_data = nzd.load_evidence(receipts)
    nzd_research = nzd.summary(nzd_data)
    aud_inventory = read("aud-inventory.json")
    aud_research = aud.summary(aud.load_evidence(receipts))
    local_operations = local_ops.summary(local_ops.load_evidence(receipts))
    artifacts = []
    for path in sorted(
        [
            *receipts.glob("*.json"),
            *receipts.glob("nzd/*.xlsx"),
            *receipts.glob("ops-*.xlsx"),
            *receipts.glob("ops-*.csv"),
        ]
    ):
        artifacts.append(
            dict(
                file=str(path.relative_to(receipts)),
                bytes=path.stat().st_size,
                sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
            )
        )
    matrix = [
        dict(
            item="交割日",
            data_status="部分核實" if comparison["rows"] else "未核實",
            evidence=f"{len(comparison['rows'])}筆Bloomberg日期回算；歷史存檔日期尚未取得",
            missing="全樣本覆蓋、歷史規則／臨時假日版本及獨立交易確認",
            trade_status="未成立",
            causal_status="未成立",
            evidence_files=[
                "date-comparison.json",
                "field-info-small.json",
                "eur-date-history.json",
            ],
        ),
        dict(
            item="曲線",
            data_status="部分核實" if curve_help else "未核實",
            evidence=(
                f"已取得Bloomberg欄位說明及{len(curve_samples.get('rows',[]))}筆歷史獨立OIS曲線節點；"
                f"{matched_curves['matched']}組已按near／far配對，{matched_curves['fx_matched']}組可作USD抵押情境診斷；尚非已核實CSA估值"
                if curve_help
                else "沒有曲線欄位核實回條"
            ),
            missing="同起訖日、歷史CSA／FX basis一致曲線及獨立估值對帳",
            trade_status="未成立",
            causal_status="未成立",
            evidence_files=[
                "discount-field-search.json",
                "curve-identities.json",
                "curve-samples.json",
            ],
        ),
        dict(
            item="ISDA／CSA",
            data_status="已確認簽署；條款待核實" if signed else "未核實",
            evidence=(
                "使用者確認已簽署ISDA及CSA；尚未核實適用範圍與估值條款"
                if signed
                else "尚未確認簽署狀態及適用條款"
            ),
            missing="適用交易對手／生效期間、合格抵押幣別／資產、抵押利息、補繳及門檻",
            trade_status="未成立",
            causal_status="未成立",
            evidence_files=["contract-status.json"] if contracts else [],
        ),
        dict(
            item="成交與成本",
            data_status=(
                "研究假設成交；以進出場價差估算成本"
                if assumed and cost_assumption["enabled"]
                else "研究假設成交；成本未核實" if assumed else "未核實"
            ),
            execution_gate_status="assumed_pass" if assumed else "unverified",
            cost_gate_status=(
                "spread_only_assumed" if cost_assumption["enabled"] else "unverified"
            ),
            evidence=(
                f"使用者授權按bid／ask全額成交、無拒單／額外滑價；已生成{assumed_fills['baseline_fills']}筆基準假設成交。"
                + (
                    f"成本以進出場各半個價差估算，{spread_costs['baseline_samples']}組基準預算，另列2／3倍情境。"
                    if cost_assumption["enabled"]
                    else ""
                )
                + "真實成交未核實。"
                if assumed
                else (
                    "使用者尚無可提供的RFQ、成交確認及融資／費用原始紀錄"
                    if internal_absent
                    else "尚未取得原始成交／成本紀錄"
                )
            ),
            missing=(
                "原合約毛損益及剩餘日期估值；融資／roll／資本等費用依使用者指示不納入本輪價差估算"
                if assumed and cost_assumption["enabled"]
                else (
                    "融資現金帳、roll／避險／資本成本；RFQ規模及接受紀錄不再阻擋本研究情境"
                    if assumed
                    else "可成交時間／規模／方向、融資現金帳與成本"
                )
            ),
            trade_status="未成立",
            causal_status="未成立",
            evidence_files=(["execution-assumption.json"] if assumed else [])
            + (["cost-assumption.json"] if cost_assumption["enabled"] else [])
            + (["internal-records.json"] if internal_absent else []),
        ),
        dict(
            item="NZD現金",
            data_status=(
                "日／月歷史檔已取得；時點及日頻FX淨方向待核實"
                if nzd_research
                else (
                    "定義已核實；歷史資料未取得"
                    if "rbnz_d12" in definitions
                    else "未核實"
                )
            ),
            evidence=(
                f"D12日資料{nzd_research['daily_rows']}筆、D10月資料{nzd_research['monthly_rows']}筆、SRF本金流{nzd_research['srf_principal_legs']}腿；均附來源雜湊與日期。"
                if nzd_research
                else (
                    "RBNZ D12官方定義與下載回條；尚無完整歷史序列"
                    if "rbnz_d12" in definitions
                    else "沒有官方定義查核回條"
                )
            ),
            missing=(
                "歷史發布時刻／vintage、日頻FX swap有向交割／到期資料及跨來源差異解釋；月度淨額不展開為逐日操作"
                if nzd_research
                else "日現金序列、歷史known-at及有方向的淨操作"
            ),
            trade_status="未成立",
            causal_status="未成立",
            evidence_files=(
                [
                    "nzd-evidence.json",
                    *[s["file"] for s in nzd_research["source_files"]],
                ]
                if nzd_research
                else ["official-definitions.json", "downloads.json"]
            ),
        ),
        dict(
            item="AUD發債",
            data_status=(
                "收盤可得採研究假設；部分宇宙事件已整理"
                if aud_research
                else "部分核實" if aud_inventory else "未核實"
            ),
            evidence=(
                f"名單{aud_research['source_rows']}筆；{aud_research['aligned_securities']}筆可對齊為{aud_research['binary_events']}個收盤後發行日二元事件。不以當前金額加權，亦不假定FX方向。"
                if aud_research
                else f"既有Kangaroo存續名單{aud_inventory.get('tables',{}).get('kangaroo_deals',0)}筆；非完整歷史發行宇宙"
            ),
            missing=(
                "完整歷史發行宇宙、逐次增額、pricing／公告原始回條及換匯比例／時刻；known-at依使用者採發債日收盤假設"
                if aud_research
                else "已到期／增額發行、公告版本、pricing／settlement與換匯證據"
            ),
            trade_status="未成立",
            causal_status="未成立",
            evidence_files=(
                [
                    "aud-evidence.json",
                    "aud-assumption.json",
                    aud_research["source_file"],
                ]
                if aud_research
                else ["aud-inventory.json"]
            ),
        ),
        dict(
            item="EUR候選交易帳",
            data_status=(
                "行情／統計已有輸出；交易輸入不足"
                if coverage["quotes"] and study_report.get("replicated_candidates")
                else "未核實"
            ),
            evidence=f"原研究{len(study_report.get('replicated_candidates',[]))}項跨期重現比較；不等同獨立交易策略",
            missing=(
                "凍結交易規則、CSA／成本及原合約殘餘期限逐日估值；成交採使用者假設"
                if assumed
                else "凍結交易規則、實際執行／CSA／成本；原合約殘餘期限逐日估值"
            ),
            trade_status="未成立",
            causal_status="未成立",
            evidence_files=["internal-records.json", "date-comparison.json"],
        ),
        dict(
            item="GBP／SGD",
            data_status=(
                "官方逐筆日期已取得；發布時點及全系統流量待核實"
                if local_operations
                else (
                    "官方定義已核實；歷史檔未完整取得"
                    if {"boe_apf", "mas_bills"} <= set(definitions)
                    else "未核實"
                )
            ),
            evidence=(
                f"BoE {local_operations['boe_operations']}次操作／{local_operations['boe_bond_rows']}列債券、MAS {local_operations['mas_bills']}筆票券，拆成{local_operations['phase_events']}個階段事件；合併同日限定工具現金流。"
                if local_operations
                else (
                    "BoE與MAS官方定義查核回條；尚無完整逐日事件輸入"
                    if {"boe_apf", "mas_bills"} <= set(definitions)
                    else "沒有完整官方定義查核回條"
                )
            ),
            missing=(
                "完整公告及歷史精確發布時刻；GBP repo／LDI流與MAS其他操作，未把票券淨額當全系統或FX淨操作"
                if local_operations
                else "完整歷史事件、發布版本；GBP repo／LDI與MAS有方向操作證據"
            ),
            trade_status="未成立",
            causal_status="未成立",
            evidence_files=(
                [
                    "local-operations-evidence.json",
                    *[r["file"] for r in local_operations["source_files"]],
                ]
                if local_operations
                else ["official-definitions.json", "downloads.json"]
            ),
        ),
    ]
    findings = []
    if comparison["rows"]:
        findings.append(
            dict(
                finding=f"{len(comparison['rows'])}組回溯日期；模型不一致{sum(not r['matches_model'] for r in comparison['rows'])}組",
                scope="僅預先指定樣本、當前vendor規則回算；不證明全樣本或當時存檔",
                evidence_files=["date-comparison.json"],
            )
        )
    native_history = "".join(
        read("eur-date-history.json").get("response", {}).get("messages", [])
    )
    if "NOT_APPLICABLE_TO_HIST_DATA" in native_history:
        findings.append(
            dict(
                finding="SETTLE_DT直接歷史請求被Bloomberg拒絕",
                scope="Transport回應成功不代表欄位可用；需區分歷史序列與reference-date計算",
                evidence_files=["eur-date-history.json", "field-info-small.json"],
            )
        )
    identities = read("curve-identities.json").get("response", {}).get("rows", [])
    for row in identities:
        if row.get("fields", {}).get("CRNCY") and not row.get("errors"):
            findings.append(
                dict(
                    finding=f"{row['security']}：{row['fields']['CRNCY']}",
                    scope="只核實幣別；基準、CSA與歷史估值尚未核實",
                    evidence_files=["curve-identities.json"],
                )
            )
    if curve_samples.get("rows"):
        findings.append(
            dict(
                finding=f"取得{len(curve_samples['rows'])}筆EUR／USD歷史曲線節點",
                scope="獨立OIS曲線分析資料；尚缺同步報價、CSA與跨幣別basis校準及獨立估值對帳",
                evidence_files=["curve-samples.json", "curve-override-help.json"],
            )
        )
    candidates = [
        dict(
            candidate_id=f"EUR-{i+1}",
            **r,
            ledger_status="blocked_missing_inputs",
            net_pnl_quote=None,
            execution_assumed=assumed,
            cost_status=(
                "spread_only_estimate_enabled"
                if cost_assumption["enabled"]
                else "missing_cost_inputs"
            ),
            required_inputs=[
                *([] if assumed else ["execution_source"]),
                "csa_source",
                "curve_source",
                "curve_maturity_date",
                "curve_valuation_date",
                *(
                    []
                    if cost_assumption["enabled"]
                    else ["funding_source", "cost_source"]
                ),
                "original_contract_mid_gross_pnl",
            ],
        )
        for i, r in enumerate(study_report.get("replicated_candidates", []))
        if r["pair"] == "EUR/USD"
    ]
    return dict(
        created_at=datetime.now(timezone.utc).isoformat(),
        matrix=matrix,
        verified_findings=findings,
        scope="核實進度；回算日期非歷史存檔，模擬核對非真實獲利證明",
        data_verified=False,
        net_trade_established=False,
        causal_explanation_established=False,
        date_comparison=comparison,
        curve_samples=curve_samples,
        quote_coverage=coverage,
        evidence_artifacts=artifacts,
        definition_sources=list(definitions.values()),
        contract_status=contracts,
        csa_scenario=curves.research_csa(),
        matched_curves=matched_curves,
        execution_assumption=execution_assumption,
        assumed_fills=assumed_fills,
        cost_assumption=cost_assumption,
        spread_costs=spread_costs,
        nzd_research=nzd_research,
        aud_research=aud_research,
        local_operations=local_operations,
        pnl_method=pnl.method_example(),
        eur_candidates=candidates,
        net_pnl=None,
        causal_checks=[
            "固定原合約及跨turn／不跨turn相鄰期限",
            "同步時間與美元共同因子",
            "直接跨幣別差異、事件前趨勢與假事件日期",
            "操作內生性與公告／結果／交割分離",
            "凍結規則後未看過的新期間；成本及資本占用完整",
        ],
    )
