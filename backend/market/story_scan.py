"""Batch source-linked leads for a desk scan; originals remain to be verified."""

import sqlite3
from datetime import timedelta

from backend.market.deviation_reasons import _day, match_reasons
from backend.settings import SHARED_DB


def story_scan(items, as_of):
    """One bounded DB read, cached by market/asset; no per-product PDF parsing."""
    cutoff = _day(as_of)
    if cutoff is None:
        return [dict(status="unavailable", as_of=as_of, leads=[]) for _ in items]
    try:
        with sqlite3.connect(SHARED_DB.as_uri() + "?mode=ro", uri=True) as conn:
            conn.row_factory = sqlite3.Row
            rows = [
                dict(row)
                for row in conn.execute(
                    """SELECT t.report_id, t.original_paragraph,
                    t.created_at AS theme_created_at, t.updated_at AS theme_updated_at,
                    r.created_at AS report_created_at, r.updated_at AS report_updated_at,
                    r.title AS report_title, r.tags, r.source_name, r.source_url,
                    r.published_date, r.report_date
                    FROM trading_themes t JOIN reports r ON r.id=t.report_id
                    WHERE COALESCE(NULLIF(r.published_date,''), r.report_date) >= ?
                    AND COALESCE(NULLIF(r.published_date,''), r.report_date) <= ?
                    ORDER BY COALESCE(NULLIF(r.published_date,''), r.report_date) DESC, t.id
                    LIMIT 500""",
                    ((cutoff - timedelta(days=30)).isoformat(), as_of + "T23:59:59Z"),
                )
            ]
    except (sqlite3.Error, OSError):
        return [dict(status="unavailable", as_of=as_of, leads=[]) for _ in items]
    return match_story_rows(rows, items, as_of)


def match_story_rows(rows, items, as_of):
    cutoff = _day(as_of)
    rows = [
        row
        for row in rows
        if cutoff is not None
        and _day(row.get("published_date") or row.get("report_date")) is not None
        and cutoff - timedelta(days=30)
        <= _day(row.get("published_date") or row.get("report_date"))
        <= cutoff
    ]
    cache, results = {}, []
    for item in items:
        key = (
            item.get("kind", "yield"),
            item["country"],
            tuple(sorted(item.get("countries", []))),
            tuple(sorted(item.get("evidence_countries", []))),
            tuple(sorted(leg["country"] for leg in item.get("legs", []))),
        )
        if key not in cache:
            accepted_reports = set()

            def indexed_excerpt(row):
                # The shared matcher limits excerpts; apply report dedup first so
                # many paragraphs in one report cannot crowd out other sources.
                if row["report_id"] in accepted_reports:
                    return None
                accepted_reports.add(row["report_id"])
                return dict(quote=row.get("original_paragraph", ""), page=None)

            matched = match_reasons(
                rows,
                item,
                as_of,
                indexed_excerpt,
            )
            # These are indexed excerpts, not PDF-verified causal evidence.
            leads, seen = [], set()
            for evidence in matched["evidence"]:
                if evidence["report_id"] in seen:
                    continue
                seen.add(evidence["report_id"])
                leads.append(
                    {
                        k: evidence[k]
                        for k in (
                            "report_id",
                            "report_title",
                            "source_name",
                            "source_url",
                            "published_date",
                            "market",
                            "factors",
                        )
                    }
                )
                if len(leads) == 3:
                    break
            cache[key] = dict(
                status="leads" if leads else "no_match",
                as_of=as_of,
                verification="original_not_checked",
                leads=leads,
            )
        results.append(cache[key])
    return results
