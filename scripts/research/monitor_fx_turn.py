"""Read-only EUR/USD and USD/CAD dollar-turn monitor. Run as a module."""

from __future__ import annotations

import argparse
import calendar
import json
import math
import os
import subprocess
from datetime import date, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from zoneinfo import ZoneInfo

import QuantLib as ql

TENORS = {"1W": "1Z", "2W": "2Z", "3W": "3Z", "1M": "A"}
OIS = {"EUR": "EESWE", "CAD": "CDSO", "USD": "USOSFR"}
FX = [c + t + " Curncy" for c in ("EUR", "CAD") for t in ("", *TENORS)]
RATES = [p + t + " Curncy" for p in OIS.values() for t in TENORS.values()]
DEFAULTS = dict(
    usd=1_000_000,
    fixed_bp=12,
    roll_bp=12,
    reserve_bp=0,
    ticket=5,
    stress_bp=25,
    spread_multiple=2,
    residual_shock=0.05,
    roll_shock_bp=25,
)
DAY = timedelta(days=1)
SOFR = ql.UnitedStates(ql.UnitedStates.SOFR)
NY = ZoneInfo("America/New_York")
TAIPEI = ZoneInfo("Asia/Taipei")


def fixing_day(d):
    return SOFR.adjust(ql.Date(d.day, d.month, d.year), ql.Preceding).to_date()


def sr1(d):
    return f"SER{'FGHJKMNQUVXZ'[d.month - 1]}{d.year % 10} Comdty"


def contracts(d):
    first = d.replace(day=1)
    second = (first + 32 * DAY).replace(day=1)
    return [sr1(first), sr1(second)] + ([sr1(second + 32 * DAY)] if d.day >= 23 else [])


def project(asof, fixings, prices):
    """Strip already determined calendar days from SR1. Compound by fixing block."""
    first = asof.replace(day=1)
    known = {k: v for k, v in fixings.items() if k < asof}
    projected = dict(known)
    months = []
    for sec in contracts(asof):
        bid, ask = prices[sec]
        n = calendar.monthrange(first.year, first.month)[1]
        days = [fixing_day(first + i * DAY) for i in range(n)]
        if any(z < asof and z not in known for z in days):
            raise ValueError("缺 SOFR fixing，停止估計")
        unknown = [z for z in days if z not in projected]
        total = sum(projected.get(z, 0) for z in days)
        avg = (100 - (bid + ask) / 2) / 100
        forecast = (avg * n - total) / len(unknown) if unknown else None
        if forecast is not None:
            if not -0.1 < forecast < 0.5:
                raise ValueError("SR1 implied rate out of bounds")
            projected.update({z: forecast for z in unknown})
        months.append(
            dict(
                ticker=sec,
                month=first.isoformat()[:7],
                bid=bid,
                ask=ask,
                avg=avg,
                days=n,
                unknown=len(unknown),
                known_sum=total,
                forecast=forecast,
            )
        )
        first += n * DAY
    return projected, months


def compound(start, end, curve):
    value = 1.0
    while start < end:
        anchor = fixing_day(start)
        nxt = start + DAY
        while nxt < end and fixing_day(nxt) == anchor:
            nxt += DAY
        value *= 1 + curve[anchor] * (nxt - start).days / 360
        start = nxt
    return value - 1


def check_settings(c):
    if set(c) != set(DEFAULTS) or any(
        type(x) not in (float, int) or not math.isfinite(x) or x < 0 for x in c.values()
    ):
        raise ValueError("請檢查成本設定與單位")
    if c["usd"] <= 0 or c["residual_shock"] >= 1 or c["spread_multiple"] < 1:
        raise ValueError("請檢查本金及壓測設定")


def market_rows(asof, quotes, dates, rates, fixings):
    """Assemble two-sided swaps and exact calendar intervals. OIS are tenor proxies."""
    for b, a in quotes.values():
        if not (math.isfinite(b) and math.isfinite(a) and b <= a):
            raise ValueError("Invalid bid/ask")
    if not all(math.isfinite(r) and -0.2 < r < 0.5 for r in rates.values()):
        raise ValueError("Invalid OIS")
    curve, monthly = project(asof, fixings, quotes)
    rows = []
    for c in ("EUR", "CAD"):
        eur = c == "EUR"
        spot = quotes[c + " Curncy"]
        s = sum(spot) / 2
        if min(spot) <= 0:
            raise ValueError("Invalid spot")
        legs = ["", *TENORS]
        dates_c = [dates[c + t + " Curncy"] for t in legs]
        if dates_c[0] < asof or any(y <= x for x, y in zip(dates_c, dates_c[1:])):
            raise ValueError("Invalid settlement schedule")
        for near_idx, near in enumerate(legs[:-1]):
            p, n = dates_c[0], dates_c[near_idx]
            nb, na = quotes[c + near + " Curncy"] if near else (0, 0)
            for j in range(near_idx + 1, len(legs)):
                far = legs[j]
                t = dates_c[j]
                if t > max(curve) + 7 * DAY:
                    raise ValueError("SOFR 曲線未覆蓋到期日")
                fb, fa = quotes[c + far + " Curncy"]
                w, d = (n - p).days, (t - n).days

                def factor(k):
                    def rate(term):
                        return rates[OIS[k] + TENORS[term] + " Curncy"] if term else 0

                    base = 365 if k == "CAD" else 360
                    return (1 + rate(far) * (w + d) / base) / (
                        1 + rate(near) * w / base
                    ) - 1

                rows.append(
                    dict(
                        ccy=c,
                        trade=(near + "×" if near else "") + far,
                        side="B/S" if eur else "S/B",
                        turn=n.year != t.year,
                        spot=s,
                        near=near,
                        far=far,
                        start=n.isoformat(),
                        end=t.isoformat(),
                        days=d,
                        wait=w,
                        nb=nb,
                        na=na,
                        fb=fb,
                        fa=fa,
                        bid=fb - na,
                        ask=fa - nb,
                        local=factor(c),
                        fixed=factor("USD"),
                        rolling=compound(n, t, curve),
                    )
                )
    return rows, monthly


def value(row, c):
    """Fixed USD principal, source currency tails marked at entry spot."""
    eur = row["ccy"] == "EUR"
    ff = bool(row["near"])
    s = row["spot"]
    D = c["usd"]
    d, w = row["days"], row["wait"]
    m = s + (row["na"] if eur else row["nb"]) / 1e4
    N = D / m if eur else D
    p = row["bid"] if eur else row["ask"]
    pip = N / 1e4 if eur else D / s / 1e4
    x = row["local"]

    def gross(p, m, shock=0):
        # Positive (negative) foreign cash is sold (bought) at adverse FX.
        tail = D * x / m * s if eur else D * (m * x - p / 1e4) / s
        return (D / m * p / 1e4 if eur else 0) + tail / (
            1 + shock if tail >= 0 else 1 - shock
        )

    synthetic = gross(p, m)
    sign = 1 if eur else -1

    def cost(bp, pre):
        return D * (d * bp + w * pre) / 3.6e6 + c["ticket"] * (1 + int(ff))

    result = dict(
        **row,
        usd=D,
        notional=N,
        m=m,
        points=p,
        pip=pip,
        implied=synthetic / D * 360 / d,
        premium=(synthetic / D - row["fixed"]) * 3.6e6 / d,
        reverse_be=p - sign * (D * w * c["reserve_bp"] / 3.6e6 + 3 * c["ticket"]) / pip
        if ff
        else None,
    )
    extra = (c["spread_multiple"] - 1) / 2
    wide_p = p - sign * extra * (row["ask"] - row["bid"])
    wide_m = m + sign * extra * (row["na"] - row["nb"]) / 1e4
    # A waived pre-start charge stays waived even when funding spreads widen.
    reserve = c["reserve_bp"]
    stressed_reserve = max(reserve, c["stress_bp"]) if reserve else 0
    for name, bp in (("fixed", "fixed_bp"), ("rolling", "roll_bp")):
        fee = cost(c[bp], c["reserve_bp"])
        net = synthetic - D * row[name] - fee
        adverse = (
            gross(wide_p, wide_m, c["residual_shock"])
            - D * row[name]
            - cost(max(c[bp], c["stress_bp"]), stressed_reserve)
        )
        if name == "rolling":
            adverse -= D * c["roll_shock_bp"] * d / 3.6e6
        result[name + "_fee"] = fee
        result[name + "_net"] = net
        result[name + "_be"] = p - sign * net / pip
        result[name + "_stress"] = adverse
        result[name + "_limit"] = c[bp] + net * 3.6e6 / D / d
    return result


def signal(r, fresh):
    if not r["turn"]:
        return "未跨年"
    if not fresh:
        return "僅參考"
    ok = [
        tag
        for k, tag in [("fixed", "固定"), ("rolling", "滾動")]
        if min(r[k + "_net"], r[k + "_stress"]) > 0
    ]
    return "兩者可詢" if len(ok) == 2 else ok[0] + "詢價" if ok else "略過"


def exits(rows, history, c):
    """Reprice previous indicative FF trades only when BOTH dates match."""
    out = []
    for snap in history:
        for prev in snap["rows"]:
            if not prev["near"] or not prev["turn"]:
                continue
            for r in rows:
                if r["near"] or (r["ccy"], r["start"], r["end"]) != (
                    prev["ccy"],
                    prev["start"],
                    prev["end"],
                ):
                    continue
                eur = r["ccy"] == "EUR"
                sign = -1 if eur else 1
                q = r["ask"] if eur else r["bid"]
                fx = 1 if eur else 1 / r["spot"]
                gap = sign * prev["notional"] * (prev["m"] - r["spot"])
                amt = sign * prev["notional"] * (q - prev["points"]) / 1e4 + gap * (
                    r["fixed"] if eur else r["local"]
                )
                fees = (
                    prev["usd"] * prev["wait"] * snap["cost"]["reserve_bp"] / 3.6e6
                    + 2 * snap["cost"]["ticket"]
                    + c["ticket"]
                )
                fees += abs(gap * fx) * r["days"] * c["fixed_bp"] / 3.6e6
                out.append(
                    dict(
                        entry=snap["asof"],
                        ccy=r["ccy"],
                        trade=prev["trade"],
                        start=r["start"],
                        end=r["end"],
                        reverse=r["trade"],
                        q=q,
                        gap=gap,
                        fees=fees,
                        exit_net=amt * fx - fees,
                        hold=prev["fixed_net"],
                        principal=prev["usd"],
                    )
                )
    return out


def build_snapshot(day, source, book, settle, fixings, config, captured):
    splits = contracts(day)
    quotes = {
        k: (float(book[k]["PX_BID"]), float(book[k]["PX_ASK"])) for k in FX + splits
    }
    rates = {k: float(book[k]["PX_LAST"]) / 100 for k in RATES}
    dates = {k: date.fromisoformat(settle[k][:10]) for k in FX}
    raw, months = market_rows(day, quotes, dates, rates, fixings)
    open_day = all(
        cal.isBusinessDay(ql.Date(day.day, day.month, day.year))
        for cal in (ql.TARGET(), ql.Canada(), SOFR)
    )
    fresh = source == "BDP" and day == captured.astimezone(NY).date() and open_day
    rows = [value(row, config) for row in raw]
    for row in rows:
        row["signal"] = signal(row, fresh)
    return dict(
        asof=day.isoformat(),
        source=source,
        captured=captured.isoformat(timespec="seconds"),
        fresh=fresh,
        cost=config,
        rows=rows,
        monthly=months,
        fixes={k.isoformat(): v for k, v in fixings.items() if k < day},
        dates=settle,
        book=book,
    )


def capture(config, requested=None):
    from backend.market import bloomberg_parallels as b

    cfg = (
        b.bloomberg_ssh.configuration()
        if b.bloomberg_ssh.configured()
        else b.configuration()
    )
    start_time = datetime.now(TAIPEI)
    today = start_time.astimezone(NY).date()
    end = requested or today
    if end > today:
        raise ValueError("不可採用未來日期")

    def history(keys, field, lo, hi):
        return b.historical_rows(
            keys,
            field,
            lo.isoformat(),
            hi.isoformat(),
            trading_days_only=True,
            config=cfg,
        )

    lo = end - 10 * DAY
    fix = {
        date.fromisoformat(r["date"]): r["value"] / 100
        for r in history(
            ["SOFRRATE Index"], "PX_LAST", lo.replace(day=1) - 8 * DAY, end - DAY
        )
    }
    if (
        not requested
        and today.weekday() < 5
        and today == start_time.date()
        and start_time.astimezone(NY).hour >= 8
    ):
        symbols = FX + contracts(today) + RATES
        fields = ["PX_BID", "PX_ASK", "PX_LAST", "LAST_UPDATE_DT", "SETTLE_DT"]
        ref = b.reference_rows(symbols, fields, config=cfg)
        book = {r["security"]: r["fields"] for r in ref}
        if (
            len(ref) == len(book) == len(symbols)
            and all(
                book.get(k, {}).get("LAST_UPDATE_DT", "")[:10] == today.isoformat()
                and all(
                    book[k].get(f) not in (None, "")
                    for f in (["PX_LAST"] if k in RATES else ["PX_BID", "PX_ASK"])
                )
                for k in symbols
            )
            and all(book[k].get("SETTLE_DT") for k in FX)
        ):
            return build_snapshot(
                today,
                "BDP",
                book,
                {k: book[k]["SETTLE_DT"] for k in FX},
                fix,
                config,
                datetime.now(TAIPEI),
            )
    # No previous-value filling. Join complete two-sided daily observations on date.
    candidates = {}
    futures = sorted(set(contracts(lo) + contracts(end)))
    for field, group in [
        ("PX_BID", FX + futures),
        ("PX_ASK", FX + futures),
        ("PX_LAST", RATES),
    ]:
        for r in history(group, field, lo, end):
            record = candidates.setdefault(
                date.fromisoformat(r["date"]), {}
            ).setdefault(r["ticker"], {})
            if field in record:
                raise ValueError("Duplicate historical data")
            record[field] = r["value"]
    for day in sorted(candidates, reverse=True):
        if (requested and requested != day) or day.weekday() > 4:
            continue
        book = candidates[day]
        if not all(
            "PX_BID" in book.get(k, {}) and "PX_ASK" in book[k]
            for k in FX + contracts(day)
        ):
            continue
        if not all("PX_LAST" in book.get(k, {}) for k in RATES):
            continue
        ref = b._execute(
            "reference_override",
            cfg,
            compact_worker=True,
            securities=FX,
            fields=["SETTLE_DT"],
            overrides=[dict(fieldId="REFERENCE_DATE", value=day.strftime("%Y%m%d"))],
        )["rows"]
        settle = {r["security"]: r["fields"]["SETTLE_DT"] for r in ref}
        return build_snapshot(
            day, "BDH", book, settle, fix, config, datetime.now(TAIPEI)
        )
    raise ValueError("無完整同日雙邊價，停止產生新訊號")


def save_json(path, doc):
    path.write_text(
        json.dumps(doc, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )


def render(working, out):
    runtime = Path(
        os.environ.get(
            "CODEX_DEPENDENCIES",
            Path.home() / ".cache/codex-runtimes/codex-primary-runtime/dependencies",
        )
    )
    node = runtime / "node" / "bin" / "node"
    command = [
        str(node) if node.exists() else "node",
        str(Path(__file__).with_suffix(".mjs")),
        str(working),
        str(runtime / "node"),
    ]
    subprocess.run(command, check=True, cwd=working)
    tools = os.environ.get("SPREADSHEET_TOOLS")
    if tools:
        import sys

        py = runtime / "python/bin/python3"
        common = [str(py) if py.exists() else sys.executable]
        opts = json.loads((working / "opts.json").read_text())
        for script, mode in [
            ("set_default_font", "print"),
            ("set_default_font", "print"),
            ("check_style", "style"),
            ("check_formulas", "formula"),
            ("check_worksheet_order", "order"),
        ]:
            result = subprocess.run(
                common + [str(Path(tools) / (script + ".py")), str(out)] + opts[mode],
                capture_output=True,
                text=True,
            )
            if result.returncode:
                raise RuntimeError(
                    script + " " + (result.stdout + result.stderr)[-1400:]
                )


def reprice_reserve(snap, reserve_bp):
    """Reprice indicative history without changing archived quotes or other inputs."""
    cost = dict(snap["cost"], reserve_bp=reserve_bp)
    rows = []
    for old in snap["rows"]:
        raw = {
            key: old[key]
            for key in (
                "ccy",
                "trade",
                "side",
                "turn",
                "spot",
                "near",
                "far",
                "start",
                "end",
                "days",
                "wait",
                "nb",
                "na",
                "fb",
                "fa",
                "bid",
                "ask",
                "local",
                "fixed",
                "rolling",
            )
        }
        row = value(raw, cost)
        row["signal"] = signal(row, snap["fresh"])
        rows.append(row)
    return dict(snap, cost=cost, rows=rows)


def timing_sessions(ccy, year, trade):
    """Expected joint valuation dates, indexed before any quote exclusions."""
    local = ql.TARGET() if ccy == "EUR" else ql.Canada()
    joint = ql.JointCalendar(local, ql.UnitedStates(ql.UnitedStates.FederalReserve))
    near, far = trade.split("×")
    sessions = {}
    for offset in range(41, -1, -1):
        day = date(year, 12, 31) - offset * DAY
        d = ql.Date(day.day, day.month, year)
        if not joint.isBusinessDay(d):
            continue
        days = 2 if ccy == "EUR" else 1
        spot = joint.adjust((local if days == 2 else joint).advance(d, days, ql.Days))
        start = joint.advance(spot, int(near[0]), ql.Weeks, ql.Following)
        end = (
            joint.advance(spot, 1, ql.Months, ql.ModifiedFollowing, True)
            if far == "1M"
            else joint.advance(spot, int(far[0]), ql.Weeks, ql.Following)
        )
        if start.year() == year and end.year() == year + 1:
            sessions[day.isoformat()] = (
                start.to_date().isoformat(),
                end.to_date().isoformat(),
            )
    return sessions


def timing_table(snap, reference):
    """Join local six-year research averages without altering live pricing or signals."""
    asof = snap["asof"]
    year = date.fromisoformat(asof).year
    if year <= 2025 or not reference:
        return []
    result = []
    for row in snap["rows"]:
        if not row["near"]:
            continue
        ccy, trade = row["ccy"], row["trade"]
        sessions = timing_sessions(ccy, year, trade)
        days = list(sessions)
        if not days:
            continue
        candidates = [q for q in reference if q["ccy"] == ccy and q["trade"] == trade]
        seq = None
        if asof in sessions and sessions[asof] == (row["start"], row["end"]):
            seq = days.index(asof) + 1
            status = f"第 {seq} 日"
        elif row["turn"] or asof in sessions:
            status = "核對交割"
        elif asof < days[0]:
            status = "尚未跨年"
        elif asof > days[-1]:
            status = "已過窗口"
        else:
            status = "休市"
        now = next((q for q in candidates if q["seq"] == seq), None)
        out = dict(
            ccy=ccy,
            trade=trade,
            seq=seq,
            status=status,
            first=days[0],
            last=days[-1],
            current=now,
        )
        for mode in ("fixed", "rolling"):
            peak = max(
                (q for q in candidates if q["n"] == 6),
                key=lambda q: (q[mode], -q["seq"]),
                default=None,
            )
            target = (
                days[peak["seq"] - 1]
                if peak and 1 <= peak["seq"] <= len(days)
                else None
            )
            out[mode] = dict(target=target, peak=peak)
        result.append(out)
    return result


def publish(root, snap):
    day = snap["asof"]
    history = root / "history"
    history.mkdir(exist_ok=True)
    old = [
        json.loads(file.read_text())
        for file in sorted(history.glob("????-??-??.json"))
        if file.stem < day
    ][-35:]
    old = [reprice_reserve(x, snap["cost"]["reserve_bp"]) for x in old]
    pack = dict(snap, exits=exits(snap["rows"], old, snap["cost"]))
    reference = root / "timing.json"
    pack["timing"] = timing_table(
        snap, json.loads(reference.read_text()) if reference.exists() else []
    )
    pack["trend"] = [
        dict(asof=x["asof"], **r) for x in old + [snap] for r in x["rows"] if r["turn"]
    ]
    with TemporaryDirectory(dir=root) as tmp:
        working = Path(tmp)
        save_json(working / "data.json", pack)
        save_json(working / "day.json", snap)
        out = working / "monitor.xlsx"
        render(working, out)
        for file in working.glob("view*.png"):
            file.replace(root / file.name)
        (working / "day.json").replace(history / (day + ".json"))
        (working / "data.json").replace(root / "latest.json")
        out.replace(root / "跨年美元監控.xlsx")
    print(
        day,
        snap["source"],
        snap["captured"],
        "可檢視詢價條件" if snap["fresh"] else "僅供參考，無即時訊號",
    )
    for r in snap["rows"]:
        if r["turn"]:
            print(
                r["ccy"],
                r["trade"],
                r["start"],
                r["end"],
                r["signal"],
                "溢價bp %.2f 固定 %.2f 滾動 %.2f 兩平 %.4f / %.4f"
                % (
                    r["premium"],
                    r["fixed_net"],
                    r["rolling_net"],
                    r["fixed_be"],
                    r["rolling_be"],
                ),
            )
    for row in pack["timing"]:
        if row["seq"] or row["status"] == "核對交割":
            print(
                row["ccy"],
                row["trade"],
                row["status"],
                "歷史觀察日 固定／滾動",
                row["fixed"]["target"],
                row["rolling"]["target"],
            )
    print("同起訖歷史 FF 試算筆數", len(pack["exits"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--as-of",
        type=date.fromisoformat,
        help="Historical common BDH date, written to a separate folder",
    )
    args = parser.parse_args()
    root = args.output.resolve()
    root.mkdir(parents=True, exist_ok=True)
    settings = root / "costs.json"
    if not settings.exists():
        save_json(settings, DEFAULTS)
    config = json.loads(settings.read_text())
    check_settings(config)
    if args.as_of:
        root = root / "replay" / args.as_of.isoformat()
        root.mkdir(parents=True, exist_ok=True)
    snap = capture(config, args.as_of)
    current = root / "latest.json"
    if current.exists():
        last = json.loads(current.read_text())
        if snap["asof"] < last["asof"] or (
            last["fresh"] and snap["asof"] == last["asof"] and not snap["fresh"]
        ):
            raise ValueError("舊報價不覆蓋已驗證的快照。請勿沿用歷史訊號。")
    publish(root, snap)


if __name__ == "__main__":
    main()
