from __future__ import annotations

import json
import re
import sqlite3
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, Iterator, List, Optional

from backend.settings import COUNTRY_DIR, DATA_DIR, ROOT, SHARED_DB

UNIVERSE_PATH = ROOT / "config" / "universe.json"
CENTRAL_BANKS_PATH = ROOT / "config" / "central_banks.json"
COUNTRY_PLAYBOOK_PATH = ROOT / "config" / "country_playbook.json"
MACRO_DETAIL_PATH = ROOT / "config" / "macro_detail.json"
COUNTRIES = ("US", "UK", "EA", "DE", "FR", "IT", "ES")


def utc_now() -> str:
    return (
        datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0).isoformat() + "Z"
    )


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:16]}"


_transaction: ContextVar[tuple[Path, sqlite3.Connection] | None] = ContextVar(
    "rates_transaction", default=None
)


@contextmanager
def atomic_connection(path: Path) -> Iterator[sqlite3.Connection]:
    """Share one transaction with nested storage helpers in this request only."""
    with connect(path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        token = _transaction.set((path.resolve(), conn))
        try:
            yield conn
        finally:
            _transaction.reset(token)


@contextmanager
def connect(path: Path) -> Iterator[sqlite3.Connection]:
    active = _transaction.get()
    if active is not None and active[0] == path.resolve():
        yield active[1]
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA synchronous = NORMAL")
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def rows_to_dicts(rows: Iterable[sqlite3.Row]) -> List[Dict[str, Any]]:
    return [dict(row) for row in rows]


def init_databases() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    COUNTRY_DIR.mkdir(parents=True, exist_ok=True)
    with connect(SHARED_DB) as conn:
        from backend.crawlers.sync_state import ensure_schema

        ensure_schema(conn)
        statements = [
            """CREATE TABLE IF NOT EXISTS bloomberg_surprise (
                ticker TEXT NOT NULL,
                stage TEXT NOT NULL,
                period TEXT NOT NULL,
                release_at TEXT NOT NULL,
                payload TEXT NOT NULL,
                fetched_at TEXT NOT NULL,
                PRIMARY KEY (ticker, stage, period)
            )""",
            """CREATE TABLE IF NOT EXISTS bloomberg_surprise_calendar (
                ticker TEXT NOT NULL,
                release_at TEXT NOT NULL,
                PRIMARY KEY (ticker, release_at)
            )""",
            """CREATE TABLE IF NOT EXISTS bloomberg_surprise_moves (
                market TEXT NOT NULL,
                release_at TEXT NOT NULL,
                payload TEXT NOT NULL,
                fetched_at TEXT NOT NULL,
                PRIMARY KEY (market, release_at)
            )""",
            """CREATE TABLE IF NOT EXISTS desk_records (
                kind TEXT NOT NULL CHECK(kind IN ('pricing','surprise')),
                record_key TEXT NOT NULL,
                data TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (kind, record_key)
            )""",
            """CREATE TABLE IF NOT EXISTS position_groups (
                id TEXT PRIMARY KEY,
                group_code TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                linked_trade_sheet_id TEXT,
                created_at TEXT NOT NULL
            )""",
            """CREATE TABLE IF NOT EXISTS position_executions (
                id TEXT PRIMARY KEY,
                position_id TEXT NOT NULL REFERENCES positions(id),
                execution_ref TEXT NOT NULL,
                executed_at TEXT NOT NULL,
                action TEXT NOT NULL CHECK(action IN ('open','add','reduce','close')),
                rate REAL NOT NULL,
                dv01 REAL NOT NULL CHECK(dv01>0),
                fees REAL NOT NULL DEFAULT 0 CHECK(fees>=0),
                direction REAL NOT NULL CHECK(direction IN (-1,1)),
                currency TEXT NOT NULL,
                notes TEXT NOT NULL DEFAULT '',
                voided_at TEXT,
                created_at TEXT NOT NULL,
                UNIQUE(position_id,execution_ref)
            )""",
            """CREATE TABLE IF NOT EXISTS positions (
                id TEXT PRIMARY KEY,
                external_position_id TEXT NOT NULL UNIQUE,
                book TEXT NOT NULL,
                trade_date TEXT NOT NULL,
                asset_class TEXT NOT NULL CHECK(asset_class IN ('cash','bond','irs','future','fx_swap')),
                country TEXT NOT NULL,
                currency TEXT NOT NULL,
                ticker TEXT NOT NULL,
                direction REAL NOT NULL DEFAULT 1,
                quantity REAL NOT NULL DEFAULT 0,
                notional REAL NOT NULL DEFAULT 0,
                entry_price REAL NOT NULL DEFAULT 0,
                market_price REAL,
                maturity_date TEXT,
                tenor_bucket TEXT NOT NULL DEFAULT '10Y',
                status TEXT NOT NULL DEFAULT 'active',
                dv01 REAL NOT NULL DEFAULT 0,
                realized_pnl REAL NOT NULL DEFAULT 0,
                fx_to_twd REAL NOT NULL DEFAULT 1,
                linked_trade_sheet_id TEXT,
                details_json TEXT NOT NULL DEFAULT '{}',
                source TEXT NOT NULL DEFAULT 'manual',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )""",
            """CREATE TABLE IF NOT EXISTS position_snapshots (
                id TEXT PRIMARY KEY,
                position_id TEXT NOT NULL,
                valuation_date TEXT NOT NULL,
                market_price REAL,
                pnl_daily_native REAL NOT NULL DEFAULT 0,
                pnl_mtd_native REAL NOT NULL DEFAULT 0,
                pnl_twd REAL NOT NULL DEFAULT 0,
                unrealized_pnl REAL NOT NULL DEFAULT 0,
                realized_pnl REAL NOT NULL DEFAULT 0,
                dv01 REAL NOT NULL DEFAULT 0,
                source TEXT NOT NULL,
                source_time TEXT NOT NULL,
                details_json TEXT NOT NULL DEFAULT '{}',
                FOREIGN KEY(position_id) REFERENCES positions(id),
                UNIQUE(position_id, valuation_date)
            )""",
            """CREATE TABLE IF NOT EXISTS position_pnl_entries (
                position_id TEXT NOT NULL REFERENCES positions(id),
                pnl_date TEXT NOT NULL,
                currency TEXT NOT NULL,
                realized REAL NOT NULL,
                unrealized_change REAL NOT NULL,
                carry REAL NOT NULL,
                fees REAL NOT NULL CHECK(fees >= 0),
                other REAL NOT NULL,
                notes TEXT NOT NULL DEFAULT '',
                source TEXT NOT NULL CHECK(source IN ('manual','csv')),
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                PRIMARY KEY(position_id, pnl_date)
            )""",
            """CREATE INDEX IF NOT EXISTS idx_position_pnl_date
               ON position_pnl_entries(pnl_date, currency)""",
            """CREATE TABLE IF NOT EXISTS position_bbg_valuations (
                id TEXT PRIMARY KEY,
                position_id TEXT NOT NULL REFERENCES positions(id),
                config_hash TEXT NOT NULL,
                settings_json TEXT NOT NULL,
                quotes_json TEXT NOT NULL,
                source_time TEXT NOT NULL,
                error TEXT NOT NULL DEFAULT ''
            )""",
            """CREATE INDEX IF NOT EXISTS idx_position_bbg_config
               ON position_bbg_valuations(position_id,config_hash,source_time)""",
            """CREATE TABLE IF NOT EXISTS risk_limits (
                id TEXT PRIMARY KEY,
                scope_type TEXT NOT NULL,
                scope_value TEXT NOT NULL,
                metric TEXT NOT NULL,
                warning_value REAL NOT NULL,
                critical_value REAL NOT NULL,
                enabled INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE(scope_type, scope_value, metric)
            )""",
            """CREATE TABLE IF NOT EXISTS trade_sheets (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                asset_class TEXT NOT NULL,
                country TEXT NOT NULL,
                tenor TEXT,
                status TEXT NOT NULL DEFAULT 'draft',
                market_pricing TEXT NOT NULL DEFAULT '',
                view_difference TEXT NOT NULL DEFAULT '',
                catalyst TEXT NOT NULL DEFAULT '',
                rationale TEXT NOT NULL DEFAULT '',
                carry_roll_funding TEXT NOT NULL DEFAULT '',
                scenarios_json TEXT NOT NULL DEFAULT '{}',
                invalidation TEXT NOT NULL DEFAULT '',
                max_loss REAL NOT NULL DEFAULT 0,
                holding_period TEXT NOT NULL DEFAULT '',
                liquidity_exit TEXT NOT NULL DEFAULT '',
                linked_position_id TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )""",
            """CREATE TABLE IF NOT EXISTS reports (
                id TEXT PRIMARY KEY,
                report_date TEXT NOT NULL,
                report_type TEXT NOT NULL,
                title TEXT NOT NULL,
                body TEXT NOT NULL,
                tags TEXT NOT NULL DEFAULT '',
                key_points TEXT NOT NULL DEFAULT '',
                inference TEXT NOT NULL DEFAULT '',
                outcome TEXT NOT NULL DEFAULT '',
                zh_key_points TEXT NOT NULL DEFAULT '',
                zh_inference TEXT NOT NULL DEFAULT '',
                zh_outcome TEXT NOT NULL DEFAULT '',
                pdf_filename TEXT NOT NULL DEFAULT '',
                pdf_size INTEGER NOT NULL DEFAULT 0,
                linked_ids_json TEXT NOT NULL DEFAULT '[]',
                version INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )""",
            """CREATE TABLE IF NOT EXISTS daily_reviews (
                id TEXT PRIMARY KEY,
                review_date TEXT NOT NULL UNIQUE,
                pnl_attribution TEXT NOT NULL DEFAULT '',
                judgment TEXT NOT NULL DEFAULT '',
                execution TEXT NOT NULL DEFAULT '',
                learning TEXT NOT NULL DEFAULT '',
                tomorrow_plan TEXT NOT NULL DEFAULT '',
                morning_checkin_at TEXT NOT NULL DEFAULT '',
                evening_checkout_at TEXT NOT NULL DEFAULT '',
                snapshot_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )""",
            """CREATE TABLE IF NOT EXISTS fetch_ledger (
                id TEXT PRIMARY KEY,
                fingerprint TEXT NOT NULL UNIQUE,
                source TEXT NOT NULL,
                country TEXT,
                dataset TEXT NOT NULL,
                mode TEXT NOT NULL,
                start_date TEXT,
                end_date TEXT,
                status TEXT NOT NULL,
                attempt_date TEXT NOT NULL,
                rows_written INTEGER NOT NULL DEFAULT 0,
                params_json TEXT NOT NULL DEFAULT '{}',
                error TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )""",
            """CREATE TABLE IF NOT EXISTS refresh_jobs (
                id TEXT PRIMARY KEY,
                mode TEXT NOT NULL,
                status TEXT NOT NULL,
                progress REAL NOT NULL DEFAULT 0,
                message TEXT NOT NULL DEFAULT '',
                result_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )""",
            """CREATE TABLE IF NOT EXISTS idempotency_keys (
                key TEXT PRIMARY KEY,
                response_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            )""",
            """CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value_json TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )""",
            """CREATE TABLE IF NOT EXISTS international_context_snapshots (
                as_of TEXT PRIMARY KEY,
                payload_json TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )""",
            "CREATE INDEX IF NOT EXISTS idx_positions_active_grouping ON positions(status, country, asset_class, tenor_bucket)",
            "CREATE INDEX IF NOT EXISTS idx_snapshots_date ON position_snapshots(valuation_date, position_id)",
            "CREATE INDEX IF NOT EXISTS idx_reports_date_type ON reports(report_date, report_type)",
            "CREATE INDEX IF NOT EXISTS idx_fetch_attempt_status ON fetch_ledger(attempt_date, status)",
        ]
        for statement in statements:
            conn.execute(statement)
        if "request_hash" not in {
            r["name"] for r in conn.execute("PRAGMA table_info(idempotency_keys)")
        }:
            conn.execute(
                "ALTER TABLE idempotency_keys ADD COLUMN request_hash TEXT NOT NULL DEFAULT ''"
            )
        report_columns = {
            row["name"] for row in conn.execute("PRAGMA table_info(reports)").fetchall()
        }
        for name, definition in {
            "key_points": "TEXT NOT NULL DEFAULT ''",
            "inference": "TEXT NOT NULL DEFAULT ''",
            "outcome": "TEXT NOT NULL DEFAULT ''",
            "zh_key_points": "TEXT NOT NULL DEFAULT ''",
            "zh_inference": "TEXT NOT NULL DEFAULT ''",
            "zh_outcome": "TEXT NOT NULL DEFAULT ''",
            "pdf_filename": "TEXT NOT NULL DEFAULT ''",
            "original_format": "TEXT NOT NULL DEFAULT ''",
            "source_asset_classes_json": "TEXT NOT NULL DEFAULT '[]'",
            "source_publication_types_json": "TEXT NOT NULL DEFAULT '[]'",
            "pdf_size": "INTEGER NOT NULL DEFAULT 0",
            "trading_themes_json": "TEXT NOT NULL DEFAULT '[]'",
            "source_url": "TEXT NOT NULL DEFAULT ''",
            "source_name": "TEXT NOT NULL DEFAULT ''",
            "published_date": "TEXT NOT NULL DEFAULT ''",
            "asset_class": "TEXT NOT NULL DEFAULT 'bond'",
            "report_cadence": "TEXT NOT NULL DEFAULT ''",
            "report_tier": "TEXT NOT NULL DEFAULT 'weekly'",
            "parent_report_id": "TEXT NOT NULL DEFAULT ''",
            "child_reports_json": "TEXT NOT NULL DEFAULT '[]'",
            # HeatMap scores: -2=強烈看空, -1=看空, 0=中性, 1=看多, 2=強烈看多, None=未填
            "econ_score": "INTEGER",  # 經濟展望
            "strategy_score": "INTEGER",  # 策略方向
            "theme_score": "INTEGER",  # 交易主題偏好
        }.items():
            if name not in report_columns:
                conn.execute(f"ALTER TABLE reports ADD COLUMN {name} {definition}")
        conn.execute(
            "UPDATE reports SET published_date=report_date WHERE published_date=''"
        )
        conn.execute("""UPDATE reports
               SET source_name=CASE WHEN source_name='' THEN 'Barclays Live - Research' ELSE source_name END
               WHERE LOWER(title || ' ' || tags) LIKE '%barclays%'""")
        conn.execute("""UPDATE reports
               SET source_name=CASE WHEN source_name='' THEN 'J.P. Morgan Research' ELSE source_name END
               WHERE LOWER(title || ' ' || tags) LIKE '%j.p. morgan%'
                  OR LOWER(title || ' ' || tags) LIKE '%jpm%'""")
        # Migrate positions table — combo/multi-leg fields
        position_columns = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(positions)").fetchall()
        }
        for name, definition in {
            "deleted_at": "TEXT",
            "group_id": "TEXT",
            "strategy_combo": "TEXT NOT NULL DEFAULT ''",
            "combo_leg": "TEXT NOT NULL DEFAULT 'outright'",
            "paired_ticker": "TEXT NOT NULL DEFAULT ''",
            "combo_notes": "TEXT NOT NULL DEFAULT ''",
        }.items():
            if name not in position_columns:
                conn.execute(f"ALTER TABLE positions ADD COLUMN {name} {definition}")
        # Migrate trade_sheets table — evaluation fields
        trade_columns = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(trade_sheets)").fetchall()
        }
        for name, definition in {
            "decision": "TEXT NOT NULL DEFAULT 'watch'",
            "win_rate": "REAL NOT NULL DEFAULT 0",
            "reward_risk_ratio": "REAL NOT NULL DEFAULT 0",
            "decision_reason": "TEXT NOT NULL DEFAULT ''",
            "target_profit": "REAL NOT NULL DEFAULT 0",
            "funding_cost": "TEXT NOT NULL DEFAULT ''",
            "carry_bp": "REAL",
            "roll_down_bp": "REAL",
            "auto_analysis_json": "TEXT NOT NULL DEFAULT '{}'",
            "source_theme_id": "TEXT NOT NULL DEFAULT ''",
            "source_theme_title": "TEXT NOT NULL DEFAULT ''",
            "source_theme_ids_json": "TEXT NOT NULL DEFAULT '[]'",
            "source_theme_titles_json": "TEXT NOT NULL DEFAULT '[]'",
            "product_group": "TEXT NOT NULL DEFAULT ''",
        }.items():
            if name not in trade_columns:
                conn.execute(f"ALTER TABLE trade_sheets ADD COLUMN {name} {definition}")
        conn.execute("""CREATE TABLE IF NOT EXISTS trading_themes (
                id TEXT PRIMARY KEY,
                report_id TEXT NOT NULL DEFAULT '',
                country TEXT NOT NULL,
                title TEXT NOT NULL,
                driver TEXT NOT NULL,
                recommended_expression TEXT NOT NULL,
                horizon TEXT NOT NULL DEFAULT '核心配置',
                risk_catalyst TEXT NOT NULL DEFAULT '',
                source TEXT NOT NULL DEFAULT 'Barclays Live',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )""")
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_trading_themes_country ON trading_themes(country)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_trading_themes_report ON trading_themes(report_id)"
        )
        theme_columns = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(trading_themes)").fetchall()
        }
        if "asset_class" not in theme_columns:
            conn.execute(
                "ALTER TABLE trading_themes ADD COLUMN asset_class TEXT NOT NULL DEFAULT 'bond'"
            )
        if "research_recommendation" not in theme_columns:
            conn.execute(
                "ALTER TABLE trading_themes ADD COLUMN research_recommendation TEXT NOT NULL DEFAULT ''"
            )
        for col_name in (
            "driver_zh",
            "original_section",
            "original_page",
            "original_paragraph",
        ):
            if col_name not in theme_columns:
                conn.execute(
                    f"ALTER TABLE trading_themes ADD COLUMN {col_name} TEXT NOT NULL DEFAULT ''"
                )
        review_columns = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(daily_reviews)").fetchall()
        }
        for name in ("morning_checkin_at", "evening_checkout_at"):
            if name not in review_columns:
                conn.execute(
                    f"ALTER TABLE daily_reviews ADD COLUMN {name} TEXT NOT NULL DEFAULT ''"
                )
        conn.execute("PRAGMA optimize")

    from backend.market.fx_rate_curves import fx_rate_instruments
    from backend.market.product_reactions import (
        fx_swap_instruments,
        product_instruments,
    )

    universe = json.loads(UNIVERSE_PATH.read_text(encoding="utf-8"))
    instruments = [
        *universe["instruments"],
        *product_instruments(),
        *fx_swap_instruments(),
        *fx_rate_instruments(),
    ]
    for country in COUNTRIES:
        path = COUNTRY_DIR / f"market_{country.lower()}.sqlite3"
        with connect(path) as conn:
            statements = [
                """CREATE TABLE IF NOT EXISTS instruments (
                    series_id TEXT PRIMARY KEY,
                    country TEXT NOT NULL,
                    asset_class TEXT NOT NULL,
                    name TEXT NOT NULL,
                    ticker TEXT NOT NULL,
                    field TEXT NOT NULL,
                    tenor TEXT,
                    unit TEXT,
                    transform TEXT NOT NULL DEFAULT 'identity',
                    active INTEGER NOT NULL DEFAULT 1,
                    validation_status TEXT NOT NULL DEFAULT 'pending',
                    validation_message TEXT,
                    updated_at TEXT NOT NULL
                )""",
                """CREATE TABLE IF NOT EXISTS observations (
                    series_id TEXT NOT NULL,
                    observation_date TEXT NOT NULL,
                    value REAL,
                    raw_value TEXT,
                    source TEXT NOT NULL,
                    source_run_id TEXT,
                    received_at TEXT NOT NULL,
                    PRIMARY KEY(series_id, observation_date),
                    FOREIGN KEY(series_id) REFERENCES instruments(series_id)
                )""",
                """CREATE TABLE IF NOT EXISTS events (
                    id TEXT PRIMARY KEY,
                    event_date TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    title TEXT NOT NULL,
                    summary TEXT,
                    source_name TEXT,
                    source_url TEXT,
                    as_of TEXT NOT NULL
                )""",
                """CREATE TABLE IF NOT EXISTS macro_observations (
                    series_id TEXT NOT NULL,
                    observation_date TEXT NOT NULL,
                    value REAL,
                    frequency TEXT NOT NULL,
                    unit TEXT,
                    source TEXT NOT NULL,
                    received_at TEXT NOT NULL,
                    PRIMARY KEY(series_id, observation_date)
                )""",
                """CREATE TABLE IF NOT EXISTS labor_release_observations (
                    series_id TEXT NOT NULL,
                    reference_period TEXT NOT NULL,
                    release_vintage TEXT NOT NULL,
                    actual REAL,
                    consensus REAL,
                    original_actual REAL,
                    prior REAL,
                    revised_prior REAL,
                    unit TEXT NOT NULL,
                    source_url TEXT NOT NULL,
                    received_at TEXT NOT NULL,
                    PRIMARY KEY(series_id, reference_period, release_vintage)
                )""",
                """CREATE TABLE IF NOT EXISTS macro_release_vintages (
                    series_id TEXT NOT NULL,
                    reference_period TEXT NOT NULL,
                    release_vintage TEXT NOT NULL,
                    value REAL,
                    unit TEXT,
                    source TEXT NOT NULL,
                    source_url TEXT,
                    received_at TEXT NOT NULL,
                    PRIMARY KEY(series_id, reference_period, release_vintage)
                )""",
                """CREATE TABLE IF NOT EXISTS supply (
                    id TEXT PRIMARY KEY,
                    auction_date TEXT NOT NULL,
                    instrument TEXT NOT NULL,
                    tenor TEXT,
                    amount REAL,
                    currency TEXT,
                    status TEXT NOT NULL DEFAULT 'scheduled',
                    source_url TEXT,
                    updated_at TEXT NOT NULL
                )""",
                """CREATE TABLE IF NOT EXISTS country_profile (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    source_url TEXT,
                    as_of TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )""",
                """CREATE TABLE IF NOT EXISTS central_bank_profile (
                    bank TEXT PRIMARY KEY,
                    committee TEXT NOT NULL,
                    mandate TEXT NOT NULL,
                    target TEXT NOT NULL,
                    structure TEXT NOT NULL,
                    source_url TEXT NOT NULL,
                    mandate_url TEXT NOT NULL,
                    as_of TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )""",
                """CREATE TABLE IF NOT EXISTS central_bank_officials (
                    id TEXT PRIMARY KEY,
                    bank TEXT NOT NULL,
                    name TEXT NOT NULL,
                    role TEXT NOT NULL,
                    voting INTEGER NOT NULL DEFAULT 1,
                    stance TEXT NOT NULL CHECK(stance IN ('hawkish','neutral','dovish')),
                    signal TEXT NOT NULL,
                    evidence_date TEXT NOT NULL,
                    sort_order INTEGER NOT NULL DEFAULT 99,
                    source_url TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    UNIQUE(bank, name)
                )""",
                """CREATE TABLE IF NOT EXISTS central_bank_communications (
                    id TEXT PRIMARY KEY,
                    bank TEXT NOT NULL,
                    published_date TEXT NOT NULL,
                    official_name TEXT NOT NULL,
                    title TEXT NOT NULL,
                    signal TEXT NOT NULL CHECK(signal IN ('hawkish','neutral','dovish','unclassified')),
                    summary TEXT NOT NULL,
                    source_url TEXT NOT NULL,
                    event_type TEXT NOT NULL DEFAULT 'speech',
                    focus TEXT NOT NULL DEFAULT 'policy',
                    stance_score REAL NOT NULL DEFAULT 0,
                    trigger_reason TEXT NOT NULL DEFAULT '',
                    macro_context_json TEXT NOT NULL DEFAULT '[]',
                    reaction_weights_json TEXT NOT NULL DEFAULT '{}',
                    updated_at TEXT NOT NULL,
                    UNIQUE(bank, published_date, official_name, title)
                )""",
                """CREATE TABLE IF NOT EXISTS central_bank_votes (
                    bank TEXT NOT NULL,
                    decision_date TEXT NOT NULL,
                    outcome TEXT NOT NULL,
                    target_range TEXT NOT NULL,
                    votes_for INTEGER NOT NULL,
                    votes_against INTEGER NOT NULL,
                    voters_for_json TEXT NOT NULL DEFAULT '[]',
                    dissents_json TEXT NOT NULL DEFAULT '[]',
                    trigger_reason TEXT NOT NULL,
                    source_url TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY(bank, decision_date)
                )""",
                """CREATE TABLE IF NOT EXISTS statistics_release_calendars (
                    country TEXT NOT NULL,
                    calendar_year INTEGER NOT NULL,
                    agency TEXT NOT NULL,
                    indicator TEXT NOT NULL,
                    frequency TEXT NOT NULL,
                    release_pattern TEXT NOT NULL,
                    dates_json TEXT NOT NULL DEFAULT '[]',
                    source_url TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY(country, calendar_year, agency, indicator)
                )""",
                """CREATE TABLE IF NOT EXISTS central_bank_forecast_vintages (
                    id TEXT PRIMARY KEY,
                    bank TEXT NOT NULL,
                    forecast_date TEXT NOT NULL,
                    name TEXT NOT NULL,
                    source_url TEXT NOT NULL,
                    note TEXT NOT NULL,
                    paths_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    UNIQUE(bank, forecast_date)
                )""",
                """CREATE TABLE IF NOT EXISTS sovereign_context_snapshots (
                    country TEXT NOT NULL,
                    as_of TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY(country, as_of)
                )""",
                """CREATE TABLE IF NOT EXISTS macro_heatmap_snapshots (
                    country TEXT NOT NULL,
                    as_of TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY(country, as_of)
                )""",
                """CREATE TABLE IF NOT EXISTS regional_structure_snapshots (
                    country TEXT NOT NULL,
                    as_of TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY(country, as_of)
                )""",
                """CREATE TABLE IF NOT EXISTS country_playbook_snapshots (
                    country TEXT NOT NULL,
                    as_of TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY(country, as_of)
                )""",
                """CREATE TABLE IF NOT EXISTS energy_monitor_snapshots (
                    country TEXT NOT NULL,
                    as_of TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY(country, as_of)
                )""",
                """CREATE TABLE IF NOT EXISTS tax_system_snapshots (
                    country TEXT NOT NULL,
                    as_of TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY(country, as_of)
                )""",
                """CREATE TABLE IF NOT EXISTS tax_reform_events (
                    country TEXT NOT NULL,
                    event_date TEXT NOT NULL,
                    title TEXT NOT NULL,
                    status TEXT NOT NULL,
                    impact TEXT,
                    source_url TEXT,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY(country, event_date, title)
                )""",
                """CREATE TABLE IF NOT EXISTS energy_price_observations (
                    series_id TEXT NOT NULL,
                    observation_date TEXT NOT NULL,
                    category TEXT NOT NULL,
                    consumer TEXT NOT NULL,
                    value REAL,
                    unit TEXT,
                    source TEXT NOT NULL,
                    source_url TEXT,
                    received_at TEXT NOT NULL,
                    PRIMARY KEY(series_id, observation_date, consumer)
                )""",
                """CREATE TABLE IF NOT EXISTS energy_tariff_components (
                    country TEXT NOT NULL,
                    category TEXT NOT NULL,
                    consumer TEXT NOT NULL,
                    component TEXT NOT NULL,
                    as_of TEXT NOT NULL,
                    share_pct REAL NOT NULL,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY(country, category, consumer, component, as_of)
                )""",
                """CREATE TABLE IF NOT EXISTS energy_policy_snapshots (
                    country TEXT NOT NULL,
                    as_of TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY(country, as_of)
                )""",
                """CREATE TABLE IF NOT EXISTS energy_policy_events (
                    country TEXT NOT NULL,
                    event_date TEXT NOT NULL,
                    title TEXT NOT NULL,
                    status TEXT NOT NULL,
                    channel TEXT,
                    source_url TEXT,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY(country, event_date, title)
                )""",
                "CREATE INDEX IF NOT EXISTS idx_observations_date ON observations(observation_date, series_id)",
                "CREATE INDEX IF NOT EXISTS idx_labor_release_latest ON labor_release_observations(series_id,reference_period,release_vintage DESC)",
                "CREATE INDEX IF NOT EXISTS idx_macro_release_latest ON macro_release_vintages(series_id,reference_period,release_vintage DESC)",
                "CREATE INDEX IF NOT EXISTS idx_events_date_type ON events(event_date, event_type)",
                "CREATE INDEX IF NOT EXISTS idx_supply_date ON supply(auction_date)",
                "CREATE INDEX IF NOT EXISTS idx_tax_reforms_date ON tax_reform_events(country,event_date)",
                "CREATE INDEX IF NOT EXISTS idx_energy_prices_lookup ON energy_price_observations(category,consumer,observation_date DESC)",
                "CREATE INDEX IF NOT EXISTS idx_energy_policy_events_date ON energy_policy_events(country,event_date)",
                "CREATE INDEX IF NOT EXISTS idx_cb_officials_bank_stance ON central_bank_officials(bank,stance,sort_order)",
                "CREATE INDEX IF NOT EXISTS idx_cb_communications_date ON central_bank_communications(bank,published_date DESC)",
                "CREATE INDEX IF NOT EXISTS idx_cb_votes_date ON central_bank_votes(bank,decision_date DESC)",
                "CREATE INDEX IF NOT EXISTS idx_statistics_calendar_country_year ON statistics_release_calendars(country,calendar_year,agency)",
                "CREATE INDEX IF NOT EXISTS idx_cb_forecast_vintages_date ON central_bank_forecast_vintages(bank,forecast_date DESC)",
            ]
            for statement in statements:
                conn.execute(statement)
            allow_unclassified_communications(conn)
            communication_columns = {
                row["name"]
                for row in conn.execute(
                    "PRAGMA table_info(central_bank_communications)"
                ).fetchall()
            }
            communication_migrations = {
                "event_type": "TEXT NOT NULL DEFAULT 'speech'",
                "focus": "TEXT NOT NULL DEFAULT 'policy'",
                "stance_score": "REAL NOT NULL DEFAULT 0",
                "trigger_reason": "TEXT NOT NULL DEFAULT ''",
                "macro_context_json": "TEXT NOT NULL DEFAULT '[]'",
                "reaction_weights_json": "TEXT NOT NULL DEFAULT '{}'",
            }
            for name, definition in communication_migrations.items():
                if name not in communication_columns:
                    conn.execute(
                        f"ALTER TABLE central_bank_communications ADD COLUMN {name} {definition}"
                    )
            now = utc_now()
            for item in instruments:
                if item["country"] != country:
                    continue
                conn.execute(
                    """INSERT INTO instruments(series_id,country,asset_class,name,ticker,field,tenor,unit,transform,active,updated_at)
                       VALUES(?,?,?,?,?,?,?,?,?,?,?)
                       ON CONFLICT(series_id) DO UPDATE SET name=excluded.name,ticker=excluded.ticker,field=excluded.field,
                       tenor=excluded.tenor,unit=excluded.unit,transform=excluded.transform,active=excluded.active,updated_at=excluded.updated_at""",
                    (
                        item["series_id"],
                        item["country"],
                        item["asset_class"],
                        item["name"],
                        item["ticker"],
                        item["field"],
                        item.get("tenor"),
                        item.get("unit"),
                        item.get("transform", "identity"),
                        1 if item.get("active", True) else 0,
                        now,
                    ),
                )
            conn.execute("PRAGMA optimize")
    # Configuration files are not an ingestion receipt.  Keep schema creation
    # separate from verified data imports so startup cannot republish stale
    # policy decisions or demonstration statistics into the live databases.


def allow_unclassified_communications(conn: sqlite3.Connection) -> None:
    """Permit a sourced statement without inventing a hawkish/dovish stance."""
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='central_bank_communications'"
    ).fetchone()
    schema = str(row["sql"] if row else "")
    if "unclassified" in schema:
        return
    old = "CHECK(signal IN ('hawkish','neutral','dovish'))"
    if old not in schema:
        raise RuntimeError("Unexpected central_bank_communications schema")
    temp = "central_bank_communications_signal_migration"
    conn.execute(
        schema.replace("central_bank_communications", temp, 1).replace(
            old, "CHECK(signal IN ('hawkish','neutral','dovish','unclassified'))"
        )
    )
    conn.execute(f"INSERT INTO {temp} SELECT * FROM central_bank_communications")
    conn.execute("DROP TABLE central_bank_communications")
    conn.execute(f"ALTER TABLE {temp} RENAME TO central_bank_communications")
    conn.execute(
        "CREATE INDEX idx_cb_communications_date ON central_bank_communications(bank,published_date DESC)"
    )


def insert_position(
    conn: sqlite3.Connection, payload: Dict[str, Any], source: str = "manual"
) -> Dict[str, Any]:
    if not conn.in_transaction:
        conn.execute("BEGIN IMMEDIATE")
    now = utc_now()
    external_id = str(payload.get("external_position_id") or new_id("ext"))
    existing = conn.execute(
        "SELECT * FROM positions WHERE external_position_id=?",
        (external_id,),
    ).fetchone()
    if existing and existing["deleted_at"]:
        raise ValueError("此外部部位編號已刪除，請先復原或使用新的編號")
    from backend.workspace.position_groups import validate_membership

    if payload.get("id"):
        original = conn.execute(
            "SELECT external_position_id,group_id,details_json,deleted_at FROM positions WHERE id=?",
            (payload["id"],),
        ).fetchone()
        if original and original["deleted_at"]:
            raise ValueError("此部位已刪除，請先復原後再修改")
        if (
            original
            and original["external_position_id"] != external_id
            and (
                original["group_id"]
                or json.loads(original["details_json"] or "{}").get("execution_ledger")
            )
        ):
            raise ValueError("已有組合或逐批成交的部位不可更改外部編號")
    group_id = (
        payload.get("group_id")
        if "group_id" in payload
        else (existing["group_id"] if existing else None)
    )
    group_id = group_id or None
    validate_membership(conn, existing, group_id, payload)
    position_id = existing["id"] if existing else new_id("pos")
    created_at = existing["created_at"] if existing else now
    details = payload.get("details") or payload.get("details_json") or {}
    if isinstance(details, str):
        try:
            details = json.loads(details)
        except json.JSONDecodeError:
            details = {"raw": details}
    if existing and isinstance(details, dict):
        previous_details = json.loads(existing["details_json"] or "{}")
        if isinstance(previous_details, dict):
            for key in (
                "bbg_valuation",
                "exit_rate",
            ):
                if key not in details and key in previous_details:
                    details[key] = previous_details[key]

    if isinstance(details, dict):
        previous_details = (
            json.loads(existing["details_json"] or "{}") if existing else {}
        )
        for key in ("execution_ledger", "execution_original_status"):
            if isinstance(previous_details, dict) and key in previous_details:
                details[key] = previous_details[key]
            else:
                details.pop(key, None)

    def execution_value(key, default):
        value = payload.get(key)
        if value in (None, ""):
            return existing[key] if existing else default
        return value

    values = (
        position_id,
        external_id,
        payload.get("book", "Main"),
        group_id,
        payload.get("trade_date")
        or (existing["trade_date"] if existing else date.today().isoformat()),
        payload.get("asset_class", "cash"),
        payload.get("country", "UK"),
        payload.get("currency", "GBP"),
        payload.get("ticker", ""),
        float(execution_value("direction", 1)),
        float(execution_value("quantity", 0)),
        float(execution_value("notional", 0)),
        float(execution_value("entry_price", 0)),
        _optional_float(payload.get("market_price")),
        payload.get("maturity_date"),
        payload.get("tenor_bucket", "10Y"),
        execution_value("status", "active"),
        float(payload.get("dv01", 0) or 0),
        float(payload.get("realized_pnl", 0) or 0),
        float(payload.get("fx_to_twd", 1) or 1),
        payload.get("linked_trade_sheet_id"),
        json.dumps(details, ensure_ascii=False),
        source,
        payload.get("strategy_combo", ""),
        payload.get("combo_leg", "outright"),
        payload.get("paired_ticker", ""),
        payload.get("combo_notes", ""),
        created_at,
        now,
    )
    conn.execute(
        """INSERT INTO positions(id,external_position_id,book,group_id,trade_date,asset_class,country,currency,ticker,direction,quantity,
           notional,entry_price,market_price,maturity_date,tenor_bucket,status,dv01,realized_pnl,fx_to_twd,linked_trade_sheet_id,
           details_json,source,strategy_combo,combo_leg,paired_ticker,combo_notes,created_at,updated_at)
           VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
           ON CONFLICT(external_position_id) DO UPDATE SET book=excluded.book,group_id=excluded.group_id,trade_date=excluded.trade_date,
           asset_class=excluded.asset_class,country=excluded.country,currency=excluded.currency,ticker=excluded.ticker,
           direction=excluded.direction,quantity=excluded.quantity,notional=excluded.notional,entry_price=excluded.entry_price,
           market_price=excluded.market_price,maturity_date=excluded.maturity_date,tenor_bucket=excluded.tenor_bucket,
           status=excluded.status,dv01=excluded.dv01,realized_pnl=excluded.realized_pnl,fx_to_twd=excluded.fx_to_twd,
           linked_trade_sheet_id=excluded.linked_trade_sheet_id,details_json=excluded.details_json,source=excluded.source,
           strategy_combo=excluded.strategy_combo,combo_leg=excluded.combo_leg,
           paired_ticker=excluded.paired_ticker,combo_notes=excluded.combo_notes,
           updated_at=excluded.updated_at""",
        values,
    )

    return get_position(position_id, conn)


def _optional_float(value: Any) -> Optional[float]:
    if value in (None, ""):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def decode_row(row: Dict[str, Any]) -> Dict[str, Any]:
    for key in (
        "details_json",
        "scenarios_json",
        "linked_ids_json",
        "source_theme_ids_json",
        "source_theme_titles_json",
        "auto_analysis_json",
        "snapshot_json",
        "result_json",
        "params_json",
        "source_asset_classes_json",
        "source_publication_types_json",
    ):
        if key in row and isinstance(row[key], str):
            try:
                row[key.removesuffix("_json")] = json.loads(row[key])
            except json.JSONDecodeError:
                row[key.removesuffix("_json")] = row[key]
    return row


def get_position(
    position_id: str,
    conn: Optional[sqlite3.Connection] = None,
    *,
    include_deleted: bool = False,
) -> Dict[str, Any]:
    if conn is not None:
        row = conn.execute(
            "SELECT * FROM positions WHERE id=?"
            + ("" if include_deleted else " AND deleted_at IS NULL"),
            (position_id,),
        ).fetchone()
        return decode_row(dict(row)) if row else {}
    with connect(SHARED_DB) as own:
        return get_position(position_id, own, include_deleted=include_deleted)


def list_positions(status: Optional[str] = "active") -> List[Dict[str, Any]]:
    with connect(SHARED_DB) as conn:
        if status == "deleted":
            rows = conn.execute(
                "SELECT * FROM positions WHERE deleted_at IS NOT NULL ORDER BY deleted_at DESC,id"
            ).fetchall()
        elif status:
            rows = conn.execute(
                "SELECT * FROM positions WHERE deleted_at IS NULL AND status=? ORDER BY book,country,asset_class",
                (status,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM positions WHERE deleted_at IS NULL ORDER BY updated_at DESC"
            ).fetchall()
        return [decode_row(dict(row)) for row in rows]


def list_table(table: str, order_by: str, limit: int = 200) -> List[Dict[str, Any]]:
    allowed = {
        "risk_limits": "updated_at DESC",
        "trade_sheets": "updated_at DESC",
        "reports": "report_date DESC,updated_at DESC",
        "daily_reviews": "review_date DESC",
        "refresh_jobs": "created_at DESC",
    }
    if table not in allowed:
        raise ValueError("Unsupported table")
    with connect(SHARED_DB) as conn:
        rows = conn.execute(
            f"SELECT * FROM {table} ORDER BY {allowed[table]} LIMIT ?", (limit,)
        ).fetchall()
        return [decode_row(dict(row)) for row in rows]


def get_country_instruments(country: Optional[str] = None) -> List[Dict[str, Any]]:
    result: List[Dict[str, Any]] = []
    selected = [country.upper()] if country else list(COUNTRIES)
    for code in selected:
        with connect(COUNTRY_DIR / f"market_{code.lower()}.sqlite3") as conn:
            result.extend(
                rows_to_dicts(
                    conn.execute(
                        "SELECT * FROM instruments ORDER BY asset_class,tenor,name"
                    ).fetchall()
                )
            )
    return result


OFFICIAL_CURVE_SOURCES: Dict[str, Dict[str, str]] = {
    "US": {
        "name": "U.S. Treasury Daily Par Yield Curve Rates",
        "url": "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/TextView?type=daily_treasury_yield_curve",
        "coverage": "Daily official 2Y and 10Y history; available from 1990",
    },
    "UK": {
        "name": "Bank of England daily government liability curve",
        "url": "https://www.bankofengland.co.uk/statistics/yield-curves",
        "coverage": "Daily official fitted nominal gilt curve; available from 1979",
    },
    "EA": {
        "name": "ECB euro-area yield curves / Bundesbank Bund benchmark",
        "url": "https://data.ecb.europa.eu/key-figures/financial-markets-and-securities/financial-markets-and-interest-rates",
        "coverage": "Daily official euro-area and member-state history",
    },
    "DE": {
        "name": "Deutsche Bundesbank current Federal securities yields",
        "url": "https://www.bundesbank.de/en/statistics/overview-of-the-statistical-series/-/3-yields-of-current-federal-securities-914558",
        "coverage": "Daily official 2Y Schatz and 10Y Bund history",
    },
    "FR": {
        "name": "ECB Data Portal long-term government interest rates",
        "url": "https://data.ecb.europa.eu/data/datasets/IRS",
        "coverage": "Official historical sovereign rates; Bloomberg remains the daily trading mark",
    },
    "IT": {
        "name": "ECB Data Portal long-term government interest rates",
        "url": "https://data.ecb.europa.eu/data/datasets/IRS",
        "coverage": "Official historical sovereign rates; Bloomberg remains the daily trading mark",
    },
    "ES": {
        "name": "ECB Data Portal long-term government interest rates",
        "url": "https://data.ecb.europa.eu/data/datasets/IRS",
        "coverage": "Official historical sovereign rates; Bloomberg remains the daily trading mark",
    },
}


def _requested_countries(country: str) -> tuple[str, ...]:
    normalized = (country or "ALL").upper()
    if normalized == "ALL":
        return COUNTRIES
    if normalized not in COUNTRIES:
        raise ValueError(f"unsupported country: {normalized}")
    return (normalized,)


def get_macro_data(country: str, dimension: str, history_range: str) -> Dict[str, Any]:
    """Read cached macro detail; this function never calls an external provider."""
    dimensions = ("inflation", "growth", "employment", "wages", "surveys")
    requested_dimension = (dimension or "all").lower()
    if requested_dimension != "all" and requested_dimension not in dimensions:
        raise ValueError(f"unsupported macro dimension: {requested_dimension}")
    if history_range not in ("12m", "5y"):
        raise ValueError("range must be 12m or 5y")
    detail_config = json.loads(MACRO_DETAIL_PATH.read_text(encoding="utf-8"))
    configured = {item["code"]: item for item in detail_config.get("markets", [])}
    playbook_config = json.loads(COUNTRY_PLAYBOOK_PATH.read_text(encoding="utf-8"))
    playbooks = {item["code"]: item for item in playbook_config.get("markets", [])}
    result: Dict[str, Any] = {
        "as_of": detail_config["as_of"],
        "methodology": detail_config.get("methodology", ""),
        "range": history_range,
        "macro_impact_timeline": detail_config.get("macro_impact_timeline", []),
        "markets": {},
    }
    for code in _requested_countries(country):
        configured_market = configured.get(code, {"code": code, "dimensions": {}})
        with connect(COUNTRY_DIR / f"market_{code.lower()}.sqlite3") as conn:
            snapshot = conn.execute(
                """SELECT payload_json FROM macro_heatmap_snapshots
                   WHERE country=? ORDER BY as_of DESC LIMIT 1""",
                (code,),
            ).fetchone()
            heatmap_market = (
                json.loads(snapshot["payload_json"]) if snapshot else {"metrics": {}}
            )
            market_result = {"code": code, "dimensions": {}}
            selected = (
                dimensions if requested_dimension == "all" else (requested_dimension,)
            )
            for key in selected:
                detail = json.loads(
                    json.dumps(configured_market.get("dimensions", {}).get(key, {}))
                )
                # CBI releases are forward-looking surveys.  Older configuration
                # duplicated them under growth, which made refreshed values appear
                # in two different positions on the UK page.
                if code == "UK" and key != "surveys":
                    detail["indicators"] = [
                        item
                        for item in detail.get("indicators", [])
                        if not str(item.get("series_id", "")).startswith("CBI_")
                    ]
                primary_history_12m = (
                    heatmap_market.get("metrics", {}).get(key, {}).get("history", [])
                )
                if history_range == "12m":
                    metric = heatmap_market.get("metrics", {}).get(key, {})
                    detail["history"] = metric.get("history", [])
                    detail["history_unit"] = metric.get("display", "").split(" ", 1)[-1]
                    detail["headline"] = {
                        "label": metric.get("label"),
                        "display": metric.get("display"),
                        "period": metric.get("period"),
                        "released_at": metric.get("released_at"),
                        "signal": metric.get("signal"),
                        "frequency": metric.get("frequency"),
                        "source_url": metric.get("source_url"),
                    }
                else:
                    rows = conn.execute(
                        """SELECT reference_period,value,unit FROM macro_release_vintages
                           WHERE series_id=? ORDER BY reference_period""",
                        (f"MACRO_{code}_{key.upper()}_HEADLINE",),
                    ).fetchall()
                    detail["history"] = [
                        {"period": row["reference_period"], "value": row["value"]}
                        for row in rows
                    ] or detail.get("history_5y", [])
                if history_range == "5y":
                    detail.pop("history_5y", None)
                extensions = (
                    playbooks.get(code, {}).get("macro_extensions", {}).get(key, [])
                )
                extension_by_label = {item.get("label"): item for item in extensions}
                for index, indicator in enumerate(detail.get("indicators", [])):
                    rows = conn.execute(
                        """SELECT reference_period,value,release_vintage,unit,source,source_url
                           FROM macro_release_vintages WHERE series_id=?
                           ORDER BY reference_period,release_vintage""",
                        (indicator["series_id"],),
                    ).fetchall()
                    by_period: Dict[str, sqlite3.Row] = {}
                    for row in rows:
                        by_period[row["reference_period"]] = row
                    embedded_12m = indicator.get("history_12m", [])
                    embedded_5y = indicator.get("history_5y", [])
                    embedded_urls_12m = {
                        item["period"]: item.get("source_url")
                        for item in embedded_12m
                        if item.get("source_url")
                    }
                    embedded_urls_5y = {
                        item["period"]: item.get("source_url")
                        for item in embedded_5y
                        if item.get("source_url")
                    }
                    exact_history = [
                        {
                            "period": period,
                            "value": row["value"],
                            "source_url": row["source_url"]
                            or embedded_urls_12m.get(period)
                            or embedded_urls_5y.get(period)
                            or indicator.get("source_url"),
                        }
                        for period, row in sorted(by_period.items())
                        if row["value"] is not None
                    ]
                    extension = extension_by_label.get(indicator.get("label"), {})
                    if exact_history:
                        history_12m = exact_history[-12:]
                        history_5y = exact_history
                        latest_period, latest_row = sorted(by_period.items())[-1]
                        previous_rows = sorted(by_period.items())[:-1]
                        latest_value = latest_row["value"]
                        prior_value = (
                            previous_rows[-1][1]["value"] if previous_rows else None
                        )
                        unit = latest_row["unit"] or indicator.get("history_unit") or ""
                        indicator["period"] = latest_period
                        indicator["value"] = latest_value
                        indicator["prior_value"] = prior_value
                        indicator["display"] = f"{latest_value:+g} {unit}".strip()
                        indicator["source"] = latest_row["source"]
                        indicator["source_url"] = latest_row[
                            "source_url"
                        ] or indicator.get("source_url")
                        indicator["release_vintage"] = latest_row["release_vintage"]
                        # A URL identifies a possible source; it is not evidence
                        # that this value and vintage were checked against it.
                        indicator["validation_status"] = "review_required"
                    else:
                        history_12m = embedded_12m or extension.get("history", [])
                        history_5y = embedded_5y
                    # The first card is the dimension's official headline, so its
                    # already-cached headline path is an exact, not proxy, match.
                    if index == 0:
                        history_12m = history_12m or primary_history_12m
                        history_5y = history_5y or configured_market.get(
                            "dimensions", {}
                        ).get(key, {}).get("history_5y", [])
                    if not history_12m:
                        current_value = _numeric_display_value(
                            indicator.get("display", "")
                        )
                        history_12m = (
                            [
                                {
                                    "period": indicator.get("period", "latest"),
                                    "value": current_value,
                                    "source_url": indicator.get("source_url"),
                                }
                            ]
                            if current_value is not None
                            else []
                        )
                    if not history_5y:
                        history_5y = history_12m
                    for pt in history_12m:
                        if not pt.get("source_url"):
                            pt["source_url"] = embedded_urls_12m.get(
                                pt.get("period")
                            ) or indicator.get("source_url")
                    for pt in history_5y:
                        if not pt.get("source_url"):
                            pt["source_url"] = embedded_urls_5y.get(
                                pt.get("period")
                            ) or indicator.get("source_url")
                    indicator["history_12m"] = history_12m
                    indicator["history_5y"] = history_5y
                    indicator["history_unit"] = indicator.get(
                        "history_unit"
                    ) or detail.get("history_unit", "")
                    indicator["coverage"] = {
                        "status": (
                            "complete"
                            if len(history_12m) >= 12 and len(history_5y) >= 5
                            else "partial"
                        ),
                        "points_12m": len(history_12m),
                        "points_5y": len(history_5y),
                        "note": "Only official-source cache points are shown; missing history is never filled with sample values.",
                    }
                    indicator["validation_status"] = "review_required"
                # The summary card and the official-path cards must be projections
                # of the same series objects.  Previously the summary extensions
                # came from country_playbook snapshots, so a fresh database value
                # could update the lower card while the upper card stayed stale.
                canonical_indicators = detail.get("indicators", [])
                if canonical_indicators:
                    primary = canonical_indicators[0]
                    selected_history = (
                        primary.get("history_12m", [])
                        if history_range == "12m"
                        else primary.get("history_5y", [])
                    )
                    detail["history"] = selected_history or detail.get("history", [])
                    detail["history_unit"] = primary.get("history_unit") or detail.get(
                        "history_unit", ""
                    )
                    previous_headline = detail.get("headline", {})
                    detail["headline"] = {
                        "series_id": primary.get("series_id"),
                        "label": primary.get("label"),
                        "display": primary.get("display"),
                        "period": primary.get("period"),
                        "released_at": primary.get("release_vintage")
                        or previous_headline.get("released_at"),
                        "signal": previous_headline.get("signal"),
                        "frequency": primary.get("frequency"),
                        "source": primary.get("source"),
                        "source_url": primary.get("source_url"),
                        "validation_status": primary.get("validation_status"),
                    }
                detail["summary_indicators"] = (
                    canonical_indicators[1:] if key in {"inflation", "growth"} else []
                )
                market_result["dimensions"][key] = detail
            result["markets"][code] = market_result
    return result


def _numeric_display_value(value: str) -> Optional[float]:
    match = re.search(r"[-+−]?\d+(?:\.\d+)?", str(value).replace(",", ""))
    if not match:
        return None
    return float(match.group(0).replace("−", "-"))


def list_trading_themes(
    country: Optional[str] = None, asset_class: Optional[str] = None
) -> List[Dict[str, Any]]:
    with connect(SHARED_DB) as conn:
        select_sql = """SELECT t.*,
            COALESCE(NULLIF(r.source_name, ''), t.source) AS source_name,
            COALESCE(r.source_url, '') AS source_url,
            COALESCE(NULLIF(r.published_date, ''), r.report_date, '') AS published_date,
            COALESCE(r.pdf_filename, '') AS pdf_filename,
            COALESCE(r.pdf_size, 0) AS pdf_size,
            COALESCE(r.title, '') AS report_title
            FROM trading_themes t
            LEFT JOIN reports r ON r.id=t.report_id"""
        clauses = []
        params = []
        if country and country.upper() != "ALL":
            clauses.append("UPPER(t.country)=?")
            params.append(country.upper())
        if asset_class and asset_class.lower() != "all":
            clauses.append("LOWER(t.asset_class)=?")
            params.append(asset_class.lower())
        where_str = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = conn.execute(
            f"{select_sql}{where_str} ORDER BY t.created_at DESC", params
        ).fetchall()
        return [dict(row) for row in rows]
