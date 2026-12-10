"""Offline weekly pattern charts and reports from the owner's local research files.

python -m stockwatch.chart_reader PODD EXR ECL --prices data/price_cache_5y.pkl

This module is deliberately separate from the dashboard and its scored signals.
"""

from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
from datetime import datetime
import math
from pathlib import Path
import pickle
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from . import chart_groups
from . import chart_daily
from . import chart_html
from . import chart_reader_patterns as patterns

NY = ZoneInfo("America/New_York")
COLUMNS = ["Open", "High", "Low", "Close", "Volume"]
GREEN, RED, INK, PURPLE, ORANGE = "#1e8e5a", "#c0392b", "#1d2d4c", "#7a4bbf", "#e08a1e"


def _number(value):
    try:
        number = float(value)
        return number if math.isfinite(number) else None
    except (ValueError, TypeError):
        return None


def _fmt(value, precision=1, sign=False):
    n = _number(value)
    return "n/a" if n is None else format(n, f"{'+' if sign else ''}.{precision}f")


def _date(value):
    return pd.Timestamp(value).strftime("%Y-%m-%d")


def weekly_bars(daily, require_volume=True):
    """Monday-Friday OHLCV, labelled Friday; empty weeks are never invented."""
    required = COLUMNS if require_volume else COLUMNS[:4]
    if not isinstance(daily, pd.DataFrame) or not set(required).issubset(daily.columns):
        raise ValueError("missing daily Open/High/Low/Close/Volume columns")
    d = daily[[c for c in COLUMNS if c in daily]].copy()
    d.index = pd.to_datetime(d.index, errors="raise")
    if d.index.tz is not None:
        d.index = d.index.tz_convert(NY).tz_localize(None)
    d.index = d.index.normalize()
    d = d[~d.index.duplicated(keep="last")].sort_index()
    d = d[d.index.day_of_week < 5].apply(pd.to_numeric, errors="coerce")
    # A malformed partial bar is unknown, not an input to a candle or pattern.
    d = d.dropna(subset=required)
    if d.empty:
        raise ValueError("no complete daily bars")
    aggregation = {"Open": "first", "High": "max", "Low": "min", "Close": "last"}
    if "Volume" in d:
        aggregation["Volume"] = "sum"
    w = d.resample("W-FRI").agg(aggregation)
    w = w.dropna(subset=["Open", "High", "Low", "Close"])
    w.index.name = "Date"
    return w, d.index[-1]


def completed_weeks(weekly, now=None):
    """A displayed current candle cannot confirm a pattern before Friday's close."""
    from .data import us_session

    clock = (now or datetime.now(NY)).astimezone(NY)
    today = pd.Timestamp(clock.date())
    friday = today + pd.Timedelta(days=4 - clock.weekday())
    friday_finished = clock.weekday() > 4 or (
        clock.weekday() == 4
        and us_session(clock) in ("POST", "CLOSED")
        and clock.hour >= 16
    )
    if not friday_finished:
        friday -= pd.Timedelta(days=7)
    return weekly.loc[weekly.index <= friday]


def load_earnings(path):
    if not Path(path).is_file():
        return {}, [f"earnings file missing: {path} (unknown)"]
    result, skipped = {}, 0
    with Path(path).open(newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        if not {
            "ticker",
            "fiscal_year",
            "fiscal_quarter",
            "filed",
            "eps",
            "eps_prior_year",
        }.issubset(reader.fieldnames or []):
            raise ValueError("quarterly file is missing required EPS columns")
        for raw in reader:
            ticker = raw.get("ticker", "").strip().upper()
            try:
                year, quarter = int(raw["fiscal_year"]), int(raw["fiscal_quarter"])
                if not 1 <= quarter <= 4:
                    skipped += 1
                    continue
                reported = pd.to_datetime(raw.get("reported"), errors="coerce")
                filed = pd.to_datetime(raw.get("filed"), errors="coerce")
                placing = reported if pd.notna(reported) else filed
                eps, prior = _number(raw.get("eps")), _number(raw.get("eps_prior_year"))
                yoy = (
                    (eps / prior - 1) * 100
                    if eps is not None and prior is not None and prior > 0
                    else None
                )
                result.setdefault(ticker, []).append(
                    dict(
                        year=year,
                        quarter=quarter,
                        date=placing,
                        filed=pd.isna(reported),
                        eps=eps,
                        yoy=yoy,
                    )
                )
            except (ValueError, TypeError):
                skipped += 1
                continue
    for rows in result.values():
        rows.sort(key=lambda r: (r["year"], r["quarter"]))
    return result, (
        [f"Skipped {skipped} malformed earnings rows (unknown)."] if skipped else []
    )


def volume_label(volume):
    if _number(volume) is None:
        return "volume n/a"
    return f"light volume {volume:.1f}x" if volume < 1.2 else f"strong volume {volume:.1f}x"


def buy_zone(ext):
    """Book: more than 5% to 10% past the pivot is buying late. A label, never a reason to drop the buy."""
    if ext is None:
        return None
    low, high = patterns.READ["zone"]
    return "in the buy zone" if ext <= low else "extended" if ext <= high else "too late"


def market_notes(reading):
    """Cups whose handle fell during a marked S&P pullback. A note only; detection is unchanged."""
    w, out = reading.complete, {}
    spans = episodes(reading.spy.Close)
    for ci, c in enumerate(reading.cups):
        if not c.get("handle_wk") or c["handle_depth"] <= 12:  # no handle, or inside the book's handle drop
            continue
        start = w.index[c["k"] + 1]
        stop = w.index[min(c["k"] + c["handle_wk"], len(w) - 1)]
        hit = [(a, b, f) for a, b, f in spans if a <= stop and b >= start]
        if hit:
            a, b, f = min(hit, key=lambda e: e[2])
            out[ci] = (
                f"handle fell {c['handle_depth']:.1f}% while the {BENCH['name']} was in a {f*100:.0f}% pullback "
                f"({_date(a)} to {_date(b)}): the drop may come from the market, not the stock"
            )
    return out


def cup_full(c):
    """Lower-case pattern name: 'cup with handle', or 'cup (no handle)' (and the saucer forms)."""
    word = cup_word(c).lower()
    return f"{word} (no handle)" if c.get("nohandle") else f"{word} with handle"


def cup_word(c):
    """Cup or Saucer, by cup length (label only; same pattern and rules)."""
    return "Saucer" if patterns.cup_name(c.get("cup_wk", 0)) == "saucer with handle" else "Cup"


def strength_at(reading, when):
    """Strength rating (1 to 99) in the week of `when`, from the full price file; unknown when not computed."""
    value = (reading.strength or {}).get(pd.Timestamp(when))
    return str(value) if value is not None else "unknown"


RS_LAG = 70  # book (page on RS Rating): below 70 the stock lags the better-performing stocks
RS_STRONG = 85  # working number: the book says the best stocks averaged 87 before their big run-ups
RS_TREND_WEEKS = 10  # owner: is the rating rising over the last 10 weeks
RS_RISE_POINTS = 5  # working number: a rise of this many points or more counts as RISING
RS_SINK_WEEKS = 30  # book: RS line sinking seven months or more (about 30 weeks)
RS_SINK_DROP = 0.10  # working number: line at least 10% lower than 30 weeks ago and still falling
RS_SHARP_WEEKS = 17  # book: sharp decline for four months or more (about 17 weeks)
RS_SHARP_DROP = 0.20  # working number: line at least 20% lower than 17 weeks ago


def strength_trend(reading):
    """(rating now, rating 10 weeks ago) as ints, from the full price file; None when either is unknown."""
    w = reading.complete
    st = reading.strength or {}
    if len(w) <= RS_TREND_WEEKS:
        return None
    now, then = st.get(pd.Timestamp(w.index[-1])), st.get(pd.Timestamp(w.index[-1 - RS_TREND_WEEKS]))
    if now is None or then is None:
        return None
    return int(now), int(then)


def strength_sign(reading):
    """'+' when the rating rose over the last 10 weeks, '-' when it fell, '' when level or unknown."""
    t = strength_trend(reading)
    if not t:
        return ""
    return "+" if t[0] > t[1] else "-" if t[0] < t[1] else ""


def strength_now(reading):
    """Latest rating with its 10-week sign, for tables (unknown stays 'unknown')."""
    return strength_at(reading, reading.complete.index[-1]) + strength_sign(reading)


def rs_line_decline(reading):
    """Book (RS line): sinking seven months or more, or a sharp fall for four months or more, 'probably sell'.
    Returns plain wording or None. Flag only; the numbers are working numbers (the book gives none)."""
    w = reading.complete
    rel = (w.Close / reading.spy.Close.reindex(w.index)).dropna()
    if len(rel) > RS_SHARP_WEEKS:
        drop = 1 - rel.iloc[-1] / rel.iloc[-1 - RS_SHARP_WEEKS]
        if drop >= RS_SHARP_DROP:
            return f"RS line fell sharply for {RS_SHARP_WEEKS // 4} months or more (down {drop*100:.0f}% in {RS_SHARP_WEEKS} weeks)"
    if len(rel) > RS_SINK_WEEKS:
        seg = rel.iloc[-1 - RS_SINK_WEEKS:]
        slope = np.polyfit(np.arange(len(seg)), seg.values, 1)[0]
        drop = 1 - seg.iloc[-1] / seg.iloc[0]
        if slope < 0 and drop >= RS_SINK_DROP:
            return f"RS line has been sinking for {RS_SINK_WEEKS // 4} months or more (down {drop*100:.0f}% in {RS_SINK_WEEKS} weeks)"
    return None


def attach_strength_flags(reading):
    """Flags and notes from the book's RS rule, only on live patterns (same set as OVERHEAD SUPPLY). Never rejects.

    Rating under 70: LAGGARD risk flag. Rising 10-week rating: a strength point (very strong when also 70 or more).
    RS line sinking 7 months or sharply 4 months: RS LINE FALLING risk flag."""
    w = reading.complete
    t = strength_trend(reading)
    decline = rs_line_decline(reading)
    if not t and not decline:
        return
    flags, notes = [], []
    if t:
        now, then = t
        if now < RS_LAG:
            flags.append(f"LAGGARD (strength {now})")
            notes.append(f"RISK: strength rating {now} is under {RS_LAG} (the book: stocks under 70 lag the better performers; avoid the 40s, 50s and 60s)")
        elif now >= RS_STRONG:
            notes.append(f"strength: rating {now}, {RS_STRONG} or more (the book: the best stocks averaged 87 before their big run-ups)")
        if now - then >= RS_RISE_POINTS:
            flags.append("RS rising")
            very = " (very strong: 70 or more and rising)" if now >= RS_LAG else ""
            notes.append(f"strength: rating {now}, up from {then} ten weeks ago{very}")
        elif then - now >= RS_RISE_POINTS:
            notes.append(f"RISK: strength rating {now}, down from {then} ten weeks ago")
    if decline:
        flags.append("RS LINE FALLING")
        notes.append(f"RISK: {decline} (the book: probably sell)")
    for item, _start in live_patterns(w, reading.cups, reading.dbs, reading.flats):
        item["risk_flags"] = list(item.get("risk_flags") or []) + flags
        item["vol_pts"] = list(item.get("vol_pts") or []) + notes


def pattern_dates(reading):
    """Weeks at which a rating is wanted: each buy or break week, plus the last completed week."""
    w = reading.complete
    dates = {w.index[-1]}
    if len(w) > RS_TREND_WEEKS:
        dates.add(w.index[-1 - RS_TREND_WEEKS])
    for c in reading.cups:
        dates.add(w.index[c["b"]] if c.get("b") is not None else w.index[-1])
    for d in reading.dbs:
        dates.add(d["break_wk"] if d.get("break_wk") is not None else w.index[-1])
    for f in reading.flats:
        dates.add(w.index[f["brk"]] if f.get("brk") is not None else w.index[-1])
    return sorted(dates)


def db_flags(d):
    """Short chart flags for a double bottom; the full wording is in the report's double-bottom notes."""
    flags = []
    if d["low2_vs_low1"] > 0:
        flags.append("NO UNDERCUT")
    if d.get("handle_wk"):
        flags.append(f"handle {d['handle_wk']}wk")
        if d.get("handle_lows") == "wedging":
            flags.append("WEDGING handle")
    dry = [v for v in (d.get("dry1"), d.get("dry2")) if v is not None]
    if dry and min(dry) <= patterns.READ["dry"]:
        flags.append("dry-up")
    if d.get("turn_x") is not None and d["turn_x"] >= patterns.READ["turn"]:
        flags.append("turn vol")
    if (d.get("tight_wk") or 0) >= patterns.READ["tight_weeks"]:
        flags.append(f"tight {d['tight_wk']}wk")
    zone = buy_zone(d.get("buy_ext"))
    if zone and zone != "in the buy zone":
        flags.append(f"{zone} {d['buy_ext']*100:+.0f}%")
    flags.extend(d.get("risk_flags") or [])
    return flags


def db_notes(d):
    """Plain-English double-bottom notes: information only, never a rejection."""
    gap = d["low2_vs_low1"]
    if gap < 0:
        second = f"second low {abs(gap):.1f}% below the first: undercut, which the book expects (a shakeout)"
    elif gap > 0:
        second = f"second low {gap:.1f}% above the first: no undercut; the book calls this an almost double bottom, more failure-prone"
    else:
        second = "second low matches the first"
    notes = [
        f"pivot ${d['pivot']:.2f} ({d['pivot_kind']})",
        *(d.get("daily_lines") or []),
        second,
        f"middle peak {abs(d['c_vs_a']):.1f}% {'below' if d['c_vs_a'] <= 0 else 'above'} the left peak (the book: a little below)",
    ]
    if d.get("handle_wk"):
        lows = {"wedging": ", lows flat or rising: wedging, high risk", "drifting down": ", lows drift down"}.get(d.get("handle_lows"), "")
        notes.append(f"handle {d['handle_wk']} weeks, {d['handle_depth']:.1f}% down{lows}")
    else:
        notes.append("no handle (the book: not essential)")
    for label, key in (("first", "dry1"), ("second", "dry2")):
        if d.get(key) is not None:
            yes = d[key] <= patterns.READ["dry"]
            notes.append(f"volume dry-up at the {label} low: {'yes' if yes else 'no'} (lowest week {d[key]:.2f}x the ten-week average)")
    if d.get("turn_x") is not None:
        yes = d["turn_x"] >= patterns.READ["turn"]
        notes.append(f"volume at the turn off the second low: {'yes' if yes else 'no'} (peak {d['turn_x']:.2f}x in the four weeks after it)")
    tight = d.get("tight_wk") or 0
    notes.append(
        f"tight area: yes ({tight} weeks closing within 1.5% of the previous close)"
        if tight >= patterns.READ["tight_weeks"]
        else f"tight area: no (longest run {tight} week{'' if tight == 1 else 's'})"
    )
    notes.append(f"up-volume weeks {d.get('up_vol_wks', 0)}, down-volume weeks {d.get('down_vol_wks', 0)} (closes on above-average volume)")
    notes.extend(d.get("vol_pts") or [])
    zone = buy_zone(d.get("buy_ext"))
    if zone:
        notes.append(f"buy zone: {zone} (weekly close {d['buy_ext']*100:+.1f}% from the pivot)")
    if d["near"]:
        notes.append("outside or near the edge of the cup's bands: " + "; ".join(d["near"]))
    return notes


def cup_flags(c, market=False):
    """Short chart flags for the cup label; the full wording is in the report's cup notes."""
    flags = []
    if c.get("handle_lows") == "wedging":
        flags.append("WEDGING handle")
    if (c.get("tight_wk") or 0) >= patterns.READ["tight_weeks"]:
        flags.append(f"tight {c['tight_wk']}wk")
    if c.get("dry_x") is not None and c["dry_x"] <= patterns.READ["dry"]:
        flags.append("dry-up")
    if c.get("turn_x") is not None and c["turn_x"] >= patterns.READ["turn"]:
        flags.append("turn vol")
    zone = buy_zone(c.get("buy_ext"))
    if zone in ("extended", "too late"):
        flags.append(f"{zone} +{c['buy_ext']*100:.0f}%")
    if market:
        flags.append(("S&P" if BENCH["tag"] == "SPY" else BENCH["name"]) + " pullback")
    flags.extend(c.get("risk_flags") or [])
    return flags


def cup_notes(c, market=None):
    """Plain-English cup notes: information for the reader, never a rejection."""
    lows = (
        "no handle: the pivot is the high of the cup's left rim (the book describes cups with a handle only; owner's rule, 10 Dec 2026)"
        if c.get("nohandle")
        else {
            "wedging": "handle lows are flat or rising: wedging handle, the book calls this high risk",
            "drifting down": "handle lows drift down, which the book wants",
        }.get(c.get("handle_lows"), "handle under three weeks: too short to judge the lows")
    )
    tight = c.get("tight_wk") or 0
    notes = list(c.get("daily_lines") or []) + [
        lows,
        (
            f"tight area: yes ({tight} weeks closing within 1.5% of the previous close)"
            if tight >= patterns.READ["tight_weeks"]
            else f"tight area: no (longest run {tight} week{'' if tight == 1 else 's'})"
        ),
    ]
    if c.get("dry_x") is not None:
        yes = c["dry_x"] <= patterns.READ["dry"]
        notes.append(f"handle volume dry-up: {'yes' if yes else 'no'} (lowest of the last handle weeks {c['dry_x']:.2f}x the ten-week average)")
    if c.get("turn_x") is not None:
        yes = c["turn_x"] >= patterns.READ["turn"]
        notes.append(f"volume at the turn off the low: {'yes' if yes else 'no'} (peak {c['turn_x']:.2f}x in the four weeks after it)")
    notes.append(f"up-volume weeks {c.get('up_vol_wks', 0)}, down-volume weeks {c.get('down_vol_wks', 0)} (closes on above-average volume)")
    notes.extend(c.get("vol_pts") or [])
    zone = buy_zone(c.get("buy_ext"))
    if zone:
        notes.append(f"buy zone: {zone} (weekly close {c['buy_ext']*100:+.1f}% from the pivot)")
    if market:
        notes.append(market)
    return notes


def daily_cell(item):
    info = item.get("daily")
    return f"{info['hit']:%Y-%m-%d}" if info else "not yet"


def cup_status(cup):
    if cup.get("b") is None:
        return f"forming, pivot ${cup['pivot']:.2f}"
    return f"BUY ${cup['pivot']:.2f} ({volume_label(cup.get('buy_volx'))})"


def episodes(close, threshold=0.05):
    """Market pullbacks measured from weekly closing peaks to troughs."""
    if close.empty:
        return []
    out = []
    peak = trough = close.iloc[0]
    peak_date = trough_date = close.index[0]
    for stamp, value in close.items():
        if value >= peak:
            if trough / peak - 1 <= -threshold:
                out.append((peak_date, trough_date, trough / peak - 1))
            peak = trough = value
            peak_date = trough_date = stamp
        elif value < trough:
            trough, trough_date = value, stamp
    if trough / peak - 1 <= -threshold:
        out.append((peak_date, trough_date, trough / peak - 1))
    return out


def _table(headers, rows):
    if not rows:
        return "None.\n"

    def cell(x):
        return str(x).replace("|", "/").replace("\n", " ")

    return (
        "\n".join(
            [
                "| " + " | ".join(headers) + " |",
                "| " + " | ".join("---" for _ in headers) + " |",
            ]
            + ["| " + " | ".join(cell(x) for x in row) + " |" for row in rows]
        )
        + "\n"
    )


BENCH = {"name": "S&P 500", "tag": "SPY"}  # the market line; Russell stocks use IWM (set in main)
BENCH_NAMES = {"IWM": "Russell 2000", "SPY": "S&P 500"}


@dataclass
class Reading:
    ticker: str
    weekly: pd.DataFrame
    complete: pd.DataFrame
    spy: pd.DataFrame
    source: str
    last_daily: pd.Timestamp
    earnings: list
    notes: list
    start: pd.Timestamp
    dbs: list
    cups: list
    flats: list
    hide: set
    overlap: dict
    groups: dict | None = None
    strength: dict | None = None


def read_chart(
    ticker,
    daily,
    spy_daily,
    earnings=(),
    source="local prices",
    months=60,
    now=None,
    notes=(),
):
    weekly, last_daily = weekly_bars(daily)
    spy, _ = weekly_bars(spy_daily, require_volume=False)
    complete = completed_weeks(weekly, now)
    if len(complete) < 60:
        raise ValueError(f"under 60 completed weeks of history ({len(complete)})")
    start = weekly.index[-1] - pd.DateOffset(months=months)
    dbs, cups, flats, hide, overlap = patterns.resolve(complete, start=start)
    local_notes = list(notes)
    if len(weekly) > len(complete):
        local_notes.append(
            "Current week is unfinished; shown only, never used to confirm a buy."
        )
    missing = weekly.index.difference(spy.index)
    if len(missing):
        local_notes.append(
            f"SPY missing {len(missing)} stock weeks; relative strength is unknown there."
        )
    if not earnings:
        local_notes.append("Quarterly EPS unavailable (unknown).")
    if any(pd.isna(e["date"]) for e in earnings):
        local_notes.append(
            "Earnings quarters with no usable release or filing date cannot be placed on the chart (unknown)."
        )
    if len(daily) and len(
        daily.dropna(subset=[c for c in COLUMNS if c in daily])
    ) < len(daily):
        local_notes.append("Incomplete daily bars skipped (unknown).")
    attach_daily(daily, complete, cups, dbs, flats)
    attach_second_stage(complete, cups, dbs, flats)
    attach_volume_points(complete, cups, dbs, flats, spy.Close, daily)
    attach_faulty_flags(complete, cups, dbs, flats)
    attach_overhead_supply(complete, cups, dbs, flats)
    attach_correction_flags(complete, cups, dbs, flats, spy.Close)
    attach_base_on_base(complete, cups, dbs, flats, spy.Close)
    attach_asc_market(complete, flats, spy.Close)
    for f in flats:
        if f.get("asc"):
            f["pull_dates"] = [complete.index[p["low_i"]] for p in f["pulls"]]
    for i, f in enumerate(flats):  # a base on base hidden under a higher pattern still gets named in that pattern's note
        if f.get("bob") and ("flat", i) in hide:
            for key, text in overlap.items():
                if "flat base" in text and "base on base" not in text:
                    overlap[key] = text.replace("flat base", "flat base (base on base)", 1)
    return Reading(
        ticker,
        weekly,
        complete,
        spy,
        source,
        last_daily,
        list(earnings),
        local_notes,
        pd.Timestamp(start),
        dbs,
        cups,
        flats,
        hide,
        overlap,
    )


UP_VOLUME = 1.0  # working number: an up week on volume at or above its ten-week average counts (the book's charts show some at the average line)


def volume_points(complete, end_i, dry_x, where="base"):
    """Two plain strength points from the book's volume pictures (information only, never a rejection).
    1. Volume dried up while the price held steady (the handle or base).
    2. Volume up with the price up in the last three weeks before the breakout."""
    pts = []
    if dry_x is not None and dry_x <= patterns.READ["dry"]:
        pts.append(f"strength: volume dried up in the {where} while the price held steady (lowest week {dry_x:.2f}x the ten-week average)")
    n = len(complete)
    if end_i is not None and 11 <= end_i < n:
        C = complete.Close.to_numpy(float)
        V = complete.Volume.to_numpy(float)
        best = None
        for i in range(max(11, end_i - 2), end_i + 1):
            base = V[i - 10 : i].mean()
            if base <= 0 or C[i] <= C[i - 1]:
                continue
            x = V[i] / base
            if x >= UP_VOLUME and (best is None or x > best[1]):
                best = (i, x, (C[i] / C[i - 1] - 1) * 100)
        if best:
            pts.append(
                f"strength: volume up with the price up just before the breakout (week of {_date(complete.index[best[0]])}: {best[2]:+.1f}% on {best[1]:.2f}x the ten-week average)"
            )
    return pts


HEAVY_DOWN = 1.2  # working number (owner): a down day on 1.2x the 50-day average volume or more is flagged (the book only says heavy volume on a falling price is a warning; it gives no number)
HEAVY_RUN = 3  # working number (owner): or HEAVY_RUN red days in a row, each on at least the 50-day average volume
HEAVY_WINDOW = 40  # working number: look at the last 40 sessions inside or after the pattern
HEAVY_WEEKS = 8  # working number: only for patterns still forming or broken out in the last 8 weeks


def heavy_selling(daily, start, end=None):
    """Warning (information only, never a rejection): days the price fell on heavy volume, from `start` to the last session.

    The book: volume during a base is fine unless it is heavy volume on a falling price."""
    if daily is None or len(daily) < 60 or "Volume" not in daily:
        return []
    close = daily.Close.astype(float)
    avg = daily.Volume.astype(float).rolling(50).mean().shift(1)
    x = daily.Volume / avg
    down = close < close.shift(1)
    run = down & (x >= 1.0)
    for k in range(1, HEAVY_RUN):
        run &= (down & (x >= 1.0)).shift(k, fill_value=False)
    run = run | run.shift(-1, fill_value=False) | run.shift(-2, fill_value=False)  # mark every day of the run
    mask = down & ((x >= HEAVY_DOWN) | run) & (daily.index >= pd.Timestamp(start))
    if end is not None:
        mask &= daily.index <= pd.Timestamp(end)
    mask &= daily.index >= daily.index[-HEAVY_WINDOW]
    days = daily.index[mask.to_numpy()]
    if len(days) == 0:
        return []
    shown = ", ".join(
        f"{_date(d)} {(close[d] / close.shift(1)[d] - 1) * 100:+.1f}% on {x[d]:.1f}x" for d in list(days)[-3:][::-1]
    )
    return [f"RISK: heavy volume on price going down: {len(days)} day{'s' if len(days) > 1 else ''} in the last {HEAVY_WINDOW} sessions ({shown} the 50-day average): the base may be breaking, risky to enter"]


CORRECTION = 0.08  # working number: only S&P 500 pullbacks of 8% or more count
HELD_STEADY = 0.25  # working number: the stock fell no more than a quarter of the S&P 500's fall (or rose)


def held_steady(complete, spans, lo, hi):
    """Strength point: the stock held up in a marked S&P 500 pullback that fell inside the pattern's weeks (lo..hi, dates)."""
    C = complete.Close
    best = None
    for a, b, f in spans:
        if f > -CORRECTION or a > hi or b < lo or b > complete.index[-1]:
            continue
        sa, sb = C.asof(a), C.asof(b)
        if pd.isna(sa) or pd.isna(sb) or sa <= 0:
            continue
        ret = sb / sa - 1
        if ret < f * HELD_STEADY:
            return []  # fell with the market in one of them: no point
        if best is None or b > best[1]:
            best = (a, b, f, ret)
    if best:
        a, b, f, ret = best
        return [
            f"strength: held steady in the {BENCH['name']}'s {abs(f)*100:.0f}% pullback ({_date(a)} to {_date(b)}): the stock {ret*100:+.1f}%"
        ]
    return []


RISE_VOL_X = 1.2  # working number: volume in the later half of the advance at least 1.2x the earlier half, and up weeks at least 1.2x down weeks


def rising_volume_note(complete, start_pos):
    """Owner's strength note (Schenley 1943): volume grows through the advance that leads into the base. Plus note only, never a rejection."""
    if start_pos is None or start_pos < 12:
        return []
    lo = max(0, start_pos - 52)
    a = lo + int(complete.Close.iloc[lo : start_pos + 1].values.argmin())
    seg = complete.iloc[a : start_pos + 1]
    if len(seg) < 8:
        return []
    half = len(seg) // 2
    v1, v2 = seg.Volume.iloc[:half].mean(), seg.Volume.iloc[half:].mean()
    chg = seg.Close.diff()
    up, dn = seg.Volume[chg > 0].mean(), seg.Volume[chg < 0].mean()
    if not (v1 > 0 and dn > 0 and v2 / v1 >= RISE_VOL_X and up / dn >= RISE_VOL_X):
        return []
    return [f"strength: volume rose through the advance into the base ({v2 / v1:.1f}x the earlier half; up weeks {up / dn:.1f}x down weeks)"]


def attach_volume_points(complete, cups, dbs, flats, spy_close=None, daily=None):
    """Add the strength points (two volume points and held-steady-in-a-pullback) to every cup, double bottom and flat base."""
    n = len(complete)
    spans = episodes(spy_close) if spy_close is not None else []
    idx = complete.index
    for c in cups:
        b = c.get("b")
        c["vol_pts"] = volume_points(complete, (b - 1) if b is not None else n - 1, c.get("dry_x"), "handle")
        c["vol_pts"] += rising_volume_note(complete, c["i"])
        c["vol_pts"] += held_steady(complete, spans, idx[c["i"]], idx[b] if b is not None else idx[min(n - 1, c["k"] + c["handle_wk"])])
        if b is None or b >= n - HEAVY_WEEKS:
            c["heavy"] = bool(heavy_selling(daily, idx[c["i"]]))
            c["vol_pts"] += heavy_selling(daily, idx[c["i"]])
    for d in dbs:
        dry = [v for v in (d.get("dry1"), d.get("dry2")) if v is not None]
        end_i = None
        if d.get("forming"):
            end_i = n - 1
        elif d.get("break_wk") is not None and d["break_wk"] in complete.index:
            end_i = complete.index.get_loc(d["break_wk"]) - 1
        d["vol_pts"] = volume_points(complete, end_i, min(dry) if dry else None, "base")
        d["vol_pts"] += rising_volume_note(complete, idx.get_loc(d["a_wk"]) if d["a_wk"] in idx else None)
        d_end = d["break_wk"] if d.get("break_wk") is not None else (idx[-1] if d.get("forming") else idx[min(n - 1, idx.get_loc(d["a_wk"]) + int(d["weeks_base"]))])  # an unbroken old base ends with its own weeks, not today
        d["vol_pts"] += held_steady(complete, spans, d["a_wk"], d_end)
        if d.get("forming") or (d.get("break_wk") is not None and d["break_wk"] in idx and idx.get_loc(d["break_wk"]) >= n - HEAVY_WEEKS):
            d["heavy"] = bool(heavy_selling(daily, d["a_wk"]))
            d["vol_pts"] += heavy_selling(daily, d["a_wk"])
    for f in flats:
        end_i = n - 1 if f["status"] == "forming" else (f["brk"] - 1 if f.get("brk") is not None else None)
        f["vol_pts"] = volume_points(complete, end_i, f.get("dry_x"), "base")
        f["vol_pts"] += rising_volume_note(complete, idx.get_loc(f["start"]) if f.get("start") in idx else None)
        f["vol_pts"] += held_steady(complete, spans, f["start"], idx[f["brk"]] if f.get("brk") is not None else f["end"])
        if f.get("len", 0) > patterns.FLAT["book_len"][1]:
            f["vol_pts"].append(
                f"strength: long base, {f['len']} weeks (a longer base is more reliable while it stays shallow; the book's flat base is 5 to 7 weeks)"
            )
        if f["status"] == "forming" or (f.get("brk") is not None and f["brk"] >= n - HEAVY_WEEKS):
            f["heavy"] = bool(heavy_selling(daily, f["start"]))
            f["vol_pts"] += heavy_selling(daily, f["start"])


LOWER_HALF = 0.7  # working number: "most weeks" = at least 70% of the base's weekly closes below its mid-point (cups and flat bases; a double bottom's W shape sits low by nature)
DB_MIN_WEEKS = 7  # book: the most reliable bases need a minimum of 7 to 8 weeks of consolidation


def lower_half_share(complete, start, end):
    """Share of the weekly closes from `start` to `end` that sit in the lower half of the base's high-low range, or None."""
    sl = complete.loc[start:end]
    if len(sl) < 4:
        return None
    hi, lo = float(sl.High.max()), float(sl.Low.min())
    if hi <= lo:
        return None
    return float((sl.Close < (hi + lo) / 2).mean())


def attach_faulty_flags(complete, cups, dbs, flats):
    """Book (faulty price patterns and base structures, pages 146 to 148): flags only, never a rejection.

    Heavy volume on a falling price (set earlier), most weeks in the lower half of the base, a double bottom
    on a base under 7 weeks, and a triple bottom (three lows in the match band). Each adds a short chart flag and a RISK note."""
    idx = complete.index

    def add(item, share, short_weeks=None, triple=False):
        flags, notes = [], []
        if item.get("heavy"):
            flags.append("HEAVY SELLING")
        if share is not None and share > LOWER_HALF:
            flags.append("LOWER HALF")
            notes.append(
                f"RISK: {share*100:.0f}% of the base's weekly closes sit in its lower half (the book's Qualcomm example: most weeks in the lower half of the base, do not buy)"
            )
        if short_weeks is not None and short_weeks < DB_MIN_WEEKS:
            flags.append(f"SHORT BASE {short_weeks}wk")
            notes.append(f"RISK: the base is only {short_weeks} weeks; the book says the most reliable bases need a minimum of 7 to 8 weeks of consolidation")
        if triple:
            flags.append("THREE BOTTOMS")
            notes.append("RISK: three lows within 5% of each other (a triple bottom): the book calls it a looser, weaker pattern than a double bottom")
        item["risk_flags"] = flags
        item["vol_pts"] = list(item.get("vol_pts") or []) + notes

    for c in cups:
        b = c.get("b")
        end = idx[b - 1] if b is not None and b - 1 > c["i"] else idx[-1]
        add(c, lower_half_share(complete, idx[c["i"]], end))
    for d in dbs:
        bw = d.get("break_wk")
        end = idx[idx.get_loc(bw) - 1] if bw is not None and bw in idx and idx.get_loc(bw) > 0 else idx[-1]
        add(d, None, d.get("base_wk"), bool(d.get("third_low")))
    for f in flats:
        if f.get("htf") or f.get("asc"):
            add(f, None)
            continue
        end = idx[f["brk"] - 1] if f.get("brk") is not None and f["brk"] - 1 >= 0 else idx[-1]
        add(f, lower_half_share(complete, f["start"], end))


SUPPLY_YEARS_WEEKS = 104  # book: supply areas more than two years old create less resistance
SUPPLY_DROP = 0.20  # working number: the old peak counts as supply when the stock later fell 20% or more from it
SUPPLY_CLOSES = 2  # working number: the supply is cleared after this many weekly closes in a row above the old peak
SUPPLY_NEAR = 0.30  # working number: only supply whose bottom is within 30% above the pivot is flagged


def overhead_supply(complete, pivot, start):
    """Book (what is overhead supply, page 149 to 150): the old peak zone above the pivot that the stock fell from.

    Looks at the two years before the base starts and returns only the NEAREST zone above the pivot (owner: one zone
    next to the pattern, not every old peak). Returns (flag, note, zone) or None. Information only, never a rejection."""
    w = complete.loc[:start].iloc[:-1].iloc[-SUPPLY_YEARS_WEEKS:]
    if len(w) < 8 or not pivot:
        return None
    local = w.High.where(w.High == w.High.rolling(9, center=True, min_periods=1).max())
    best = None
    for peak_wk, peak in local.dropna().items():
        peak = float(peak)
        if peak <= pivot:
            continue
        after = complete.loc[peak_wk:start]
        if float(after.Low.min()) > peak * (1 - SUPPLY_DROP):
            continue
        low = max(float(w.loc[:peak_wk].iloc[-8:].Low.min()), pivot)
        if low > pivot * (1 + SUPPLY_NEAR):
            continue
        if best is None or low < best[0] or (low == best[0] and peak_wk > best[2]):
            best = (low, peak, peak_wk, float(after.Low.min()))
    if best is None:
        return None
    low, peak, peak_wk, fell_to = best
    since = complete.loc[start:].Close
    above = (since > peak).astype(int)
    cleared = bool((above.rolling(SUPPLY_CLOSES).sum() >= SUPPLY_CLOSES).any())
    zone = dict(low=low, high=peak, peak_wk=peak_wk, cleared=cleared)
    if cleared:
        return (
            "SUPPLY CLEARED",
            f"PLUS: SUPPLY CLEARED: {SUPPLY_CLOSES} weekly closes in a row above the old peak zone ${low:.2f} to ${peak:.2f} (peak of {_date(peak_wk)}); the book: a stock that fights through its overhead supply may be safer to buy",
            zone,
        )
    where = "the pivot is inside the zone" if low <= pivot else f"starts {(low / pivot - 1) * 100:.0f}% above the pivot"
    return (
        "OVERHEAD SUPPLY",
        f"RISK: OVERHEAD SUPPLY ${low:.2f} to ${peak:.2f} (nearest old peak of {_date(peak_wk)}, the stock fell {(1 - fell_to / peak) * 100:.0f}% from it): {where}; sellers wanting to break even are likely there",
        zone,
    )


def live_patterns(complete, cups, dbs, flats):
    """[(item, start week)] for patterns still forming or broken out in the last HEAVY_WEEKS weeks."""
    idx = complete.index
    n = len(idx)
    live = []
    for c in cups:
        b = c.get("b")
        if b is None or b >= n - HEAVY_WEEKS:
            live.append((c, idx[c["i"]]))
    for d in dbs:
        bw = d.get("break_wk")
        if d.get("forming") or (bw is not None and bw in idx and idx.get_loc(bw) >= n - HEAVY_WEEKS):
            live.append((d, d["a_wk"]))
    for f in flats:
        if f["status"] == "forming" or (f.get("brk") is not None and f["brk"] >= n - HEAVY_WEEKS):
            start = f.get("start") if f.get("start") is not None else (idx[f["hi_i"]] if f.get("hi_i") is not None else None)
            if start is not None:
                live.append((f, start))
    return live


CORR_GOOD = 1.5  # book: good growth stocks correct 1.5 to 2.5 times the market; under 1.5x is better than normal
CORR_WEAK = 2.5  # above 2.5x the market's fall is weaker than a good stock should be (the book's 25% to 40% in a 10% market drop)
CORR_VERY_WEAK = 3.5  # working number for the book's "35% to 40% in a 10% market drop could be a warning signal"


def correction_rows(complete, spy_close):
    """The market's pullbacks (5% or more, weekly closes) with how far the stock fell in each.

    Stock fall = its largest weekly-close drop from a peak to a later low inside the market's peak-to-trough weeks.
    Ratio = stock fall / market fall (0 when the stock did not fall). Unknown market data gives no rows."""
    if spy_close is None or complete.empty:
        return []
    market = spy_close.reindex(complete.index).dropna()
    rows = []
    for a, b, f in episodes(market):
        seg = complete.Close.loc[a:b].dropna()
        if len(seg) < 2 or f >= 0:
            continue
        drop = float((seg / seg.cummax() - 1).min())
        rows.append({"a": a, "b": b, "market": f, "stock": drop, "ratio": max(0.0, -drop / -f)})
    return rows


def attach_correction_flags(complete, cups, dbs, flats, spy_close):
    """Book (finding new leaders during corrections): flags only, on live patterns, never a rejection.

    Uses the most recent market pullback that touches the pattern's weeks or ended within the last 52 weeks.
    Over 2.5x the market's fall: WEAK IN CORRECTION (3.5x or more: VERY WEAK), a RISK note; under 1.5x: a plus note.
    One answer only: a weak flag replaces any 'held steady' note on that pattern."""
    rows = correction_rows(complete, spy_close)
    if not rows:
        return
    last = complete.index[-1]
    recent = [r for r in rows if r["b"] >= last - pd.Timedelta(weeks=52)]
    for item, start in live_patterns(complete, cups, dbs, flats):
        touching = [r for r in rows if r["b"] >= start]
        cand = touching or recent
        if not cand:
            continue
        r = max(cand, key=lambda x: x["b"])
        text = (
            f"fell {abs(r['stock'])*100:.0f}% in the {BENCH['name']}'s {abs(r['market'])*100:.0f}% pullback "
            f"({_date(r['a'])} to {_date(r['b'])}): {r['ratio']:.1f}x the market"
        )
        if r["ratio"] >= CORR_WEAK:
            very = r["ratio"] >= CORR_VERY_WEAK
            item["risk_flags"] = list(item.get("risk_flags") or []) + [("VERY WEAK" if very else "WEAK") + " IN CORRECTION"]
            note = f"RISK: {text}; the book: good stocks fall 1.5 to 2.5 times the market, {'35% to 40% in a 10% market drop is a warning signal' if very else 'those falling more are usually the weaker ones'}"
            item["vol_pts"] = [n for n in (item.get("vol_pts") or []) if "held steady" not in n] + [note]
        elif r["ratio"] < CORR_GOOD and r["stock"] < 0:
            item["vol_pts"] = list(item.get("vol_pts") or []) + [f"strength: {text} (the book: 1.5x to 2.5x is normal; the stock that falls least is usually the best pick)"]


def attach_overhead_supply(complete, cups, dbs, flats):
    """Adds the OVERHEAD SUPPLY flag and RISK note only to LIVE patterns (forming, or broke out in the last HEAVY_WEEKS weeks).

    Owner: the chart shows the nearest supply zone next to the newest live pattern only; old patterns stay quiet."""
    live = live_patterns(complete, cups, dbs, flats)
    newest = None
    for item, start in live:
        got = overhead_supply(complete, item.get("pivot"), start)
        if got:
            item["risk_flags"] = list(item.get("risk_flags") or []) + [got[0]]
            item["vol_pts"] = list(item.get("vol_pts") or []) + [got[1]]
            item["supply"] = got[2]
            if newest is None or start > newest[1]:
                newest = (item, start)
    if newest:
        newest[0]["supply"]["draw"] = True  # one band on the chart: the newest live pattern's nearest zone
        newest[0]["supply"]["from"] = newest[1]  # drawn from the pattern, not from the old peak


def attach_second_stage(complete, cups, dbs, flats, weeks=26):
    """Book: a flat base is a second-stage base, after a 20% advance off a cup, saucer or double bottom.

    Says which detected breakout the base follows (within `weeks` weeks before it starts). Information only."""
    for f in flats:
        if f.get("htf"):
            continue
        starts = []
        for ci, c in enumerate(cups):
            if c.get("b") is not None and complete.index[c["b"]] < f["start"]:
                starts.append((complete.index[c["b"]], f"{cup_word(c).lower()} #{ci+1}"))
        for di, d in enumerate(dbs):
            if d.get("break_wk") is not None and d["break_wk"] < f["start"]:
                starts.append((d["break_wk"], f"double bottom #{di+1}"))
        starts = [x for x in starts if (f["start"] - x[0]).days <= weeks * 7]
        if starts:
            when, name = max(starts)
            f["follows"] = f"second-stage base: follows {name} (buy {when:%Y-%m-%d})"
        else:
            f["follows"] = "not after a detected cup, saucer or double bottom in the last 26 weeks (the book calls it a second-stage base)"


def attach_base_on_base(complete, cups, dbs, flats, spy_close=None):
    """Book: a base on top of a base. Marks a flat base that sits just above an earlier base which broke out while the
    S&P 500 pulled back (the stock could not gain the normal 20% to 30%). Information only."""
    spans = episodes(spy_close) if spy_close is not None else []
    bases = []
    for ci, c in enumerate(cups):
        if c.get("b") is not None:
            bases.append(dict(name=f"{cup_full(c)} #{ci+1}", pivot=c["pivot"], brk=complete.index[c["b"]]))
    for di, d in enumerate(dbs):
        if d.get("break_wk") is not None:
            bases.append(dict(name=f"double bottom #{di+1}", pivot=d["pivot"], brk=d["break_wk"]))
    for fi, g in enumerate(flats):
        if g.get("brk") is not None:
            bases.append(dict(name=f"{flat_name(g)} #{fi+1}", pivot=g["pivot"], brk=complete.index[g["brk"]]))
    for f in flats:
        f["bob"] = patterns.base_on_base(f, [b for b in bases if b["brk"] < f["start"]], spans)


def attach_asc_market(complete, flats, spy_close=None):
    """Book: each ascending-base pullback occurs while the general market is declining. Counts the pullbacks that overlap an
    S&P 500 decline (information only)."""
    spans = episodes(spy_close) if spy_close is not None else []
    idx = complete.index
    for f in flats:
        if not f.get("asc"):
            continue
        hit = 0
        for p in f["pulls"]:
            a, b = idx[p["high_i"]], idx[p["low_i"]]
            p["market"] = any(x <= b and z >= a and fall <= -0.03 for x, z, fall in spans)
            hit += p["market"]
        f["market_hits"] = hit


def flat_name(f):
    if f.get("htf"):
        return "high tight flag"
    if f.get("asc"):
        return "ascending base"
    return "flat base (base on base)" if f.get("bob") else "flat base"


def bob_note(f):
    """Plain-English base-on-base note (book pages 136 and 137)."""
    b = f.get("bob")
    if not b:
        return []
    a, z, fall = b["market"]
    out = [
        f"base on top of a base: sits just above {b['name']} (broke out {_date(b['brk'])}, pivot ${b['pivot']:.2f}); "
        f"the stock gained {b['adv']:.0f}% from that pivot while the {BENCH['name']} fell {abs(fall)*100:.0f}% ({_date(a)} to {_date(z)}). "
        "The book: the base forms while the market makes new lows, and the stock is often one of the first to a new high after it"
    ]
    if b["near"]:
        out.append("outside or near the edge of the book's range: " + "; ".join(b["near"]))
    return out


def asc_notes(f, last=None, average=None):
    """Plain-English ascending base notes: information only, never a rejection."""
    names = "ABC"
    pulls = "; ".join(
        f"{names[i]}: {_date(complete_i)} low ${p['low']:.2f} ({p['depth']:.0f}% down)"
        for i, (p, complete_i) in enumerate(zip(f["pulls"], f["pull_dates"]))
    )
    notes = [
        f"pivot ${f['pivot']:.2f} (the high before pullback C); first low ${f['low']:.2f}",
        f"three pullbacks, each low higher: {pulls} (the book: 10% to 20% each)",
        f"{f['len']} weeks (the book's examples: 11 to 14 weeks)",
        f"prior rise {f['rise']:.0f}% (the book: it follows a run off an earlier base)",
        f["follows"] if f.get("follows") else "second-stage check unavailable",
        f"market: {f.get('market_hits', 0)} of 3 pullbacks overlapped a {BENCH['name']} decline (the book: each occurs while the market declines)",
    ]
    tight = f.get("tight_wk") or 0
    notes.append(
        f"tight closes: yes ({tight} weeks)" if tight >= patterns.READ["tight_weeks"] else f"tight closes: no (longest run {tight} weeks)"
    )
    notes.extend(f.get("vol_pts") or [])
    notes.extend(f.get("daily_lines") or [])
    if f.get("brk") is not None and f.get("volx") is not None:
        notes.append(f"weekly breakout volume: {volume_label(f['volx'])}")
    if f["status"] == "forming" and last is not None:
        notes.append(f"vs 10-week line: {ten_week_position(last, average, f['pivot'])}")
    if f.get("near"):
        notes.append("outside or near the edge of the book's ranges: " + "; ".join(f["near"]))
    return notes


def htf_notes(f, last=None, average=None):
    """Plain-English high tight flag notes: information only, never a rejection."""
    notes = [
        f"pivot ${f['pivot']:.2f} (top of the run-up); flag low ${f['low']:.2f}",
        f"run-up {f['rise']:.0f}% in {f['pole_len']} weeks (the book: 100% to 120% or more in about 4 to 8 weeks)",
        f"flag {f['len']} weeks, {f['depth']:.1f}% deep (the book: 3 to 5 weeks, no more than 10% to 25%)",
        "the book calls it rare and risky: the strongest pattern, hard to read correctly",
    ]
    tight = f.get("tight_wk") or 0
    notes.append(
        f"tight closes: yes ({tight} weeks)" if tight >= patterns.READ["tight_weeks"] else f"tight closes: no (longest run {tight} weeks)"
    )
    if f.get("dry_x") is not None:
        yes = f["dry_x"] <= patterns.READ["dry"]
        notes.append(f"volume dry-up in the flag: {'yes' if yes else 'no'} (lowest week {f['dry_x']:.2f}x the volume at the top of the run-up)")
    notes.extend(f.get("vol_pts") or [])
    notes.extend(f.get("daily_lines") or [])
    if f.get("brk") is not None and f.get("volx") is not None:
        notes.append(f"weekly breakout volume: {volume_label(f['volx'])}")
    if f["status"] == "forming" and last is not None:
        notes.append(f"vs 10-week line: {ten_week_position(last, average, f['pivot'])}")
    if f.get("near"):
        notes.append("outside or near the edge of the book's ranges: " + "; ".join(f["near"]))
    return notes


def flat_flags(f):
    """Short chart flags for a flat base."""
    flags = []
    if f.get("tight_wk", 0) >= patterns.READ["tight_weeks"]:
        flags.append(f"tight {f['tight_wk']}wk")
    if f.get("dry_x") is not None and f["dry_x"] <= patterns.READ["dry"]:
        flags.append("dry-up")
    flags.extend(f.get("risk_flags") or [])
    return flags


def flat_notes(f, last=None, average=None):
    """Plain-English flat base notes: information only, never a rejection."""
    if f.get("htf"):
        return htf_notes(f, last, average)
    if f.get("asc"):
        return asc_notes(f, last, average)
    lo, hi = patterns.FLAT["book_len"]
    notes = [
        f"pivot ${f['pivot']:.2f} (base high); low ${f['low']:.2f}",
        f"{f['len']} weeks, {f['depth']:.1f}% deep (the book: {lo} to {hi} weeks, not over 10% to 15%)"
        + ("; the square-box shape" if 4 <= f["len"] <= 7 and f["depth"] <= 15 else ""),
        f"prior rise {f['rise']:.1f}% (the book: 20% or more)",
        f["follows"] if f.get("follows") else "second-stage check unavailable",
    ]
    notes.extend(bob_note(f))
    tight = f.get("tight_wk") or 0
    notes.append(
        f"tight closes: yes ({tight} weeks closing within 1.5% of the previous close)"
        if tight >= patterns.READ["tight_weeks"]
        else f"tight closes: no (longest run {tight} weeks)"
    )
    if f.get("dry_x") is not None:
        yes = f["dry_x"] <= patterns.READ["dry"]
        notes.append(f"volume dry-up in the base: {'yes' if yes else 'no'} (lowest week {f['dry_x']:.2f}x the ten-week average before it)")
    notes.extend(f.get("vol_pts") or [])
    notes.extend(f.get("daily_lines") or [])
    if f.get("brk") is not None and f.get("volx") is not None:
        notes.append(f"weekly breakout volume: {volume_label(f['volx'])}")
    if f.get("brk") is not None and f.get("entry") is not None:
        zone = buy_zone(f["entry"] / f["pivot"] - 1)
        if zone:
            notes.append(f"buy zone: {zone} (weekly close {(f['entry']/f['pivot']-1)*100:+.1f}% from the pivot)")
    if f["status"] == "forming" and last is not None:
        notes.append(f"vs 10-week line: {ten_week_position(last, average, f['pivot'])}")
    if f.get("near"):
        notes.append("outside or near the edge of the book's ranges: " + "; ".join(f["near"]))
    return notes


def attach_daily(daily, complete, cups, dbs, flats):
    """Add the daily pivot-hit steps to every cup, double bottom and flat base that is forming or broke out."""
    last = complete.index[-1]
    items = []
    for c in cups:
        b = c.get("b")
        items.append(
            (c, c["pivot"], complete.index[c["k"]], complete.index[b] if b is not None else None)
        )
    for d in dbs:
        items.append((d, d["pivot"], d["pivot_wk"], d.get("break_wk")))
    for f in flats:
        if f["status"] in ("forming", "break"):
            k = f.get("brk")
            items.append((f, f["pivot"], complete.index[f["hi_i"]], complete.index[k] if k is not None else None))
    for item, pivot, anchor, confirm in items:
        info = chart_daily.daily_break(daily, pivot, anchor, confirm, last)
        item["daily"] = info
        wclose = float(complete.Close.loc[confirm]) if confirm is not None else None
        item["daily_lines"] = chart_daily.describe(info, pivot, confirm, wclose)


TEN_WEEK_BAND = 0.02  # "right around" the 10-week average: a display band, not a rule


def ten_week_position(last, average, pivot, band=TEN_WEEK_BAND):
    """Where the last completed close sits against the 10-week average. Information only.

    When the average sits at the pivot (within the band) the two levels are the
    same area, so only the pivot note applies."""
    if average is None or not math.isfinite(average) or average <= 0:
        return "unknown (under 10 weeks of data)"
    gap = round(last / average - 1, 6)
    if abs(pivot / average - 1) <= band:
        return f"same area as pivot ({gap*100:+.1f}%)"
    where = "right around" if abs(gap) <= band else ("above" if gap > 0 else "below")
    return f"{where} ({gap*100:+.1f}%)"


def forming_rows(reading):
    last = reading.complete.Close.iloc[-1]
    average = reading.complete.Close.rolling(10).mean().iloc[-1]
    rows = []
    for c in reading.cups:
        if c.get("b") is None:
            rows.append(
                [
                    reading.ticker,
                    f"${c['pivot']:.2f}",
                    f"${last:.2f}",
                    f"{(c['pivot']/last-1)*100:.1f}%",
                    f"{c['cup_wk']} wk / {c['cup_depth']:.1f}%",
                    f"{c['handle_wk']} wk / {c['handle_depth']:.1f}%" if c.get("handle_wk") else "no handle",
                    _fmt(c.get("up")),
                    "; ".join(c["near"] + (c.get("risk_flags") or [])) or "all inside range",
                    ten_week_position(last, average, c["pivot"]),
                    strength_now(reading),
                ]
            )
    for d in reading.dbs:
        if d.get("forming"):
            rows.append(
                [
                    reading.ticker,
                    f"${d['pivot']:.2f}",
                    f"${last:.2f}",
                    f"{(d['pivot']/last-1)*100:.1f}%",
                    f"double bottom {d['base_wk']} wk / {d['depth']:.1f}%",
                    f"{d['handle_wk']} wk / {d['handle_depth']:.1f}%" if d.get("handle_wk") else "none",
                    "n/a",
                    "; ".join(d["near"] + (d.get("risk_flags") or [])) or "all inside range",
                    ten_week_position(last, average, d["pivot"]),
                    strength_now(reading),
                ]
            )
    return rows


def _after_buy(w, cup):
    b = cup["b"]
    entry = w.Close.iloc[b]
    future = w.iloc[b + 1 :]
    # End the drawdown window at the first new closing high over the buy close.
    higher = np.flatnonzero(future.Close.to_numpy() > entry)
    stop = higher[0] + 1 if len(higher) else len(future)
    fall = min(0.0, (future.Low.iloc[:stop].min() / entry - 1) * 100) if stop else 0.0
    return (w.Close.iloc[-1] / entry - 1) * 100, fall if math.isfinite(fall) else None


def recent_break_rows(reading, weeks=4):
    """Patterns whose daily pivot hit came in the last `weeks` weeks, newest hit first.

    Information only: it surfaces a fresh breakout that the "Forming now" table (patterns still under
    their pivot) leaves out, so a far-off forming pattern never hides one."""
    w = reading.complete
    last_wk = w.index[-1]
    since = last_wk - pd.Timedelta(weeks=weeks)
    last = float(w.Close.iloc[-1])
    items = []
    for c in reading.cups:
        b = c.get("b")
        items.append((cup_full(c), c, c["pivot"], w.index[b] if b is not None else None))
    for d in reading.dbs:
        items.append(("double bottom", d, d["pivot"], d.get("break_wk")))
    for f in reading.flats:
        if f["status"] in ("forming", "break"):
            k = f.get("brk")
            items.append((flat_name(f), f, f["pivot"], w.index[k] if k is not None else None))
    rows = []
    for name, item, pivot, confirm in items:
        info = item.get("daily")
        if not info or pd.Timestamp(info["hit"]) < since:
            continue
        ext = last / pivot - 1
        rows.append(
            (
                pd.Timestamp(info["hit"]),
                [
                    reading.ticker,
                    name,
                    f"${pivot:.2f}",
                    f"{info['hit']:%Y-%m-%d}",
                    f"{info['close_day']:%Y-%m-%d}" if info.get("close_day") is not None else "not yet",
                    f"{confirm:%Y-%m-%d}" if confirm is not None else "waiting",
                    f"{ext*100:+.1f}%",
                    ("back under the pivot" if ext < 0 else buy_zone(ext) or "below the pivot"),
                    ", ".join(item.get("risk_flags") or []) or "none",
                ],
            )
        )
    rows.sort(key=lambda r: r[0], reverse=True)
    return [r[1] for r in rows]


def build_report(reading):
    r, w = reading, reading.complete
    shown = w.loc[w.index >= r.start]
    matched = pd.concat(
        [shown.Close.rename("stock"), r.spy.Close.rename("spy")], axis=1
    ).dropna()
    matched = matched.loc[shown.index[0] : shown.index[-1]]
    if len(matched) >= 2:
        stock_return = (matched.stock.iloc[-1] / matched.stock.iloc[0] - 1) * 100
        spy_return = (matched.spy.iloc[-1] / matched.spy.iloc[0] - 1) * 100
        returns = f"{r.ticker} {stock_return:+.1f}% vs {BENCH['name']} {spy_return:+.1f}%"
    else:
        returns = f"stock vs {BENCH['name']} unknown (no shared window)"
    lines = [
        f"# {r.ticker} — {_date(w.index[-1])}, close ${w.Close.iloc[-1]:.2f}; {returns}",
        "",
        *chart_groups.report_lines(r.groups),
    ]
    recent = recent_break_rows(r)
    if recent:
        lines.extend(
            [
                "## Broke out in the last 4 weeks",
                "",
                _table(
                    ["Ticker", "Pattern", "Pivot", "Pivot hit (daily)", "Daily close", "Weekly close", "Last close vs pivot", "Buy zone", "Risk flags"],
                    recent,
                ),
                "",
            ]
        )
    lines.extend(["## Forming now", ""])
    rows = forming_rows(r)
    if rows:
        lines.append(
            _table(
                [
                    "Ticker",
                    "Pivot",
                    "Last close",
                    "Below pivot",
                    "Cup",
                    "Handle",
                    "Prior rise %",
                    "Book checks",
                    "vs 10-week line",
                    "Strength rating",
                ],
                rows,
            )
        )
        for c in r.cups:
            if c.get("b") is None:
                lines.append(
                    f"Buy point: price trading up through ${c['pivot']:.2f}; then a daily close above or around it, then a weekly close above it. 1.2x volume or more is a supporting sign.\n"
                )
                lines.extend(f"- {n}" for n in c.get("daily_lines") or [])
                lines.extend(f"- {n}" for n in c.get("vol_pts") or [])
                lines.append("")
    else:
        lines.append("no cup forming now\n")
    for f in r.flats:
        if f["status"] == "forming":
            lines.append(
                f"{flat_name(f).capitalize()} forming: pivot ${f['pivot']:.2f}, {f['len']} weeks, {f['depth']:.1f}% deep.\n"
            )
            lines.append(
                f"Buy point: price trading up through ${f['pivot']:.2f}; then a daily close above or around it, then a weekly close above it. 1.2x volume or more is a supporting sign.\n"
            )
            lines.extend(f"- {n}" for n in f.get("daily_lines") or [])
            lines.extend(f"- {n}" for n in f.get("vol_pts") or [])
            lines.append("")
    lines.extend(["## Cups found", ""])
    cup_rows = []
    for c in sorted(r.cups, key=lambda c: c["i"]):
        cup_rows.append(
            [
                cup_word(c),
                _date(w.index[c["i"]]),
                _date(w.index[c["j"]]),
                _date(w.index[c["k"]]),
                f"{c['cup_wk']} wk / {c['cup_depth']:.1f}%",
                f"{c['handle_wk']} wk / {c['handle_depth']:.1f}%" if c.get("handle_wk") else "no handle",
                _date(w.index[c["b"]]) if c.get("b") is not None else "forming",
                daily_cell(c),
                cup_status(c),
                (
                    _fmt(c.get("buy_volx")) + "x"
                    if c.get("buy_volx") is not None
                    else "n/a"
                ),
                "; ".join(c["near"]) or "all inside range",
                strength_at(r, w.index[c["b"]] if c.get("b") is not None else w.index[-1]),
            ]
        )
    lines.append(
        _table(
            [
                "Type",
                "Left rim",
                "Bottom",
                "Right rim",
                "Cup",
                "Handle",
                "Buy week (weekly close)",
                "Pivot hit (daily)",
                "Status / pivot",
                "Buy volume",
                "Near edge",
                "Strength rating",
            ],
            cup_rows,
        )
    )
    for c in sorted(r.cups, key=lambda c: c["i"]):
        if c.get("b") is not None:
            change, fall = _after_buy(w, c)
            lines.append(
                f"Buy {_date(w.index[c['b']])}: last completed close vs buy close {_fmt(change, sign=True)}%; biggest fall before next closing high {_fmt(fall, sign=True)}%.\n"
            )
    if r.cups:
        lines.extend(["## Cup notes", ""])
        market = market_notes(r)
        for ci, c in enumerate(r.cups):
            lines.append(f"**{cup_word(c)} #{ci+1}** (left rim {_date(w.index[c['i']])})")
            lines.extend(f"- {n}" for n in cup_notes(c, market.get(ci)))
            lines.append("")
    if r.dbs:
        lines.extend(["## Double bottom notes", ""])
        for di, d in enumerate(r.dbs):
            lines.append(f"**Double bottom #{di+1}** (left peak {_date(d['a_wk'])}, lows {_date(d['low1'])} and {_date(d['low2'])})")
            lines.extend(f"- {n}" for n in db_notes(d))
            lines.append("")
    if r.flats:
        lines.extend(["## Flat base and high tight flag notes", ""])
        last_close = w.Close.iloc[-1]
        ten = w.Close.rolling(10).mean().iloc[-1]
        for fi, f in enumerate(r.flats):
            lines.append(f"**{flat_name(f).capitalize()} #{fi+1}** ({_date(f['start'])} to {_date(f['end'])}, {f['status']})")
            lines.extend(f"- {n}" for n in flat_notes(f, last_close, ten))
            lines.append("")
    lines.extend(["## Other patterns", ""])
    other = [
        [
            "double bottom",
            _date(d["low1"]),
            _date(d["low2"]),
            f"${d['pivot']:.2f}",
            d["status"],
            _date(d["break_wk"]) if d.get("break_wk") is not None else "n/a",
            daily_cell(d),
            strength_at(r, d["break_wk"] if d.get("break_wk") is not None else w.index[-1]),
        ]
        for d in r.dbs
    ]
    other += [
        [
            flat_name(f),
            _date(f["start"]),
            _date(f["end"]),
            f"${f['pivot']:.2f}",
            f["status"],
            _date(w.index[f["brk"]]) if f["brk"] is not None else "n/a",
            daily_cell(f) if f["status"] in ("forming", "break") else "n/a",
            strength_at(r, w.index[f["brk"]] if f["brk"] is not None else w.index[-1]),
        ]
        for f in r.flats
    ]
    lines.append(
        _table(
            ["Pattern", "Start", "End", "Pivot", "Status", "Break week (weekly close)", "Pivot hit (daily)", "Strength rating"],
            other,
        )
    )
    lines.extend(["## Also reads as", ""])
    lines.extend(
        [f"- {key[0]} #{key[1]+1}: {note}" for key, note in r.overlap.items()]
        or ["None."]
    )
    lines.extend(["", "## Strength and earnings", ""])
    relative = (w.Close / r.spy.Close.reindex(w.index)).dropna()
    if len(relative):

        def change(back):
            if len(relative) <= back:
                return "n/a"
            change = (relative.iloc[-1] / relative.iloc[-1 - back] - 1) * 100
            direction = "up" if change > 0 else "down" if change < 0 else "unchanged"
            return f"{direction} {_fmt(change, sign=True)}%"

        lines.append(
            f"Relative strength now vs 13 weeks ago: {change(13)}; vs 52 weeks ago: {change(52)}.\n"
        )
        trend = strength_trend(r)
        if trend:
            now, then = trend
            word = "rising" if now > then else "falling" if now < then else "level"
            lines.append(
                f"Strength rating {now}, {word} over the last {RS_TREND_WEEKS} weeks (was {then}). The book: 70 or more is good, under 70 lags.\n"
            )
        decline = rs_line_decline(r)
        if decline:
            lines.append(f"RISK: {decline} (the book: probably sell).\n")
    else:
        lines.append(f"Relative strength: n/a ({BENCH['tag']} unavailable).\n")
    corr = correction_rows(r.complete, r.spy.Close)
    if corr:
        lines.extend(["", f"### Falls in the {BENCH['name']}'s pullbacks (book: good stocks fall 1.5x to 2.5x the market)", ""])
        lines.append(
            _table(
                ["Pullback", f"{BENCH['name']} fall", "Stock fall", "Times the market", "Reading"],
                [
                    [
                        f"{_date(c['a'])} to {_date(c['b'])}",
                        f"{abs(c['market'])*100:.0f}%",
                        f"{abs(c['stock'])*100:.0f}%",
                        f"{c['ratio']:.1f}x",
                        "very weak (3.5x or more)" if c["ratio"] >= CORR_VERY_WEAK else "weak (over 2.5x)" if c["ratio"] >= CORR_WEAK else "better than normal (under 1.5x)" if c["ratio"] < CORR_GOOD else "normal",
                    ]
                    for c in corr[-4:]
                ],
            )
        )
    earnings = r.earnings[-4:]
    lines.append(
        _table(
            ["Quarter", "Date", "GAAP EPS", "YoY"],
            [
                [
                    f"{e['year']} Q{e['quarter']}",
                    ("n/a" if pd.isna(e["date"]) else _date(e["date"]))
                    + (" (filed)" if e["filed"] else ""),
                    _fmt(e["eps"], 2),
                    _fmt(e["yoy"], sign=True) + ("%" if e["yoy"] is not None else ""),
                ]
                for e in earnings
            ],
        )
    )
    if any(
        (e["eps"] is not None and e["eps"] < 0)
        or (e["yoy"] is not None and abs(e["yoy"]) > 200)
        for e in earnings
    ):
        lines.append("reported GAAP; one-off charges can distort this\n")
    lines.extend(
        [
            "## Data notes",
            "",
            f"Price source: {r.source}; last daily bar {_date(r.last_daily)}; {len(r.weekly)} weeks of history.",
            "Hollow dots labelled (filed) use the 10-Q/10-K filing date when a verified release date is unavailable.",
        ]
    )
    lines.extend(r.notes)
    return "\n".join(lines).rstrip() + "\n"


def cup_shape(w, c, steps=24):
    """Smooth U for the cup and a small arc for the handle, as (day numbers, prices).
    Drawn only to show what the reader captured: rim, low, rim, handle."""
    import numpy as np
    import matplotlib.dates as md

    xi, xj, xk = (md.date2num(w.index[c[k]]) for k in ("i", "j", "k"))
    left, low, right = w.High.iloc[c["i"]], w.Low.iloc[c["j"]], w.High.iloc[c["k"]]
    t = np.linspace(0, 1, steps)
    bend = (1 + np.cos(np.pi * t)) / 2
    cx = list(xi + (xj - xi) * t) + list(xj + (xk - xj) * t[1:])
    cy = list(low + (left - low) * bend) + list(right + (low - right) * bend[1:])
    hx, hy = [], []
    h = c.get("handle_wk") or 0
    if h:
        seg = w.iloc[c["k"] + 1 : c["k"] + h + 1]
        if len(seg):
            hl = seg.Low.min()
            xl = md.date2num(seg.Low.idxmin())
            xe = md.date2num(seg.index[-1])
            if xe <= xl:
                xe = xl + 3
            u = np.linspace(0, 1, steps)
            d1 = (1 - np.cos(np.pi * u)) / 2
            hx = list(xk + (xl - xk) * u) + list(xl + (xe - xl) * u[1:])
            hy = list(right + (hl - right) * d1) + list(hl + (c["pivot"] - hl) * d1[1:])
    return cx, cy, hx, hy


def render_chart(reading, output):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import matplotlib.dates as md
    from matplotlib.patches import Rectangle

    r, w = reading, reading.complete
    x = r.weekly.loc[r.weekly.index >= r.start]
    s = r.spy.loc[r.spy.index >= x.index[0]]
    s = s.loc[s.index <= x.index[-1]]
    fig, axes = plt.subplots(
        5,
        1,
        figsize=(14, 15),
        sharex=True,
        gridspec_kw={"height_ratios": [1.5, 0.7, 3.8, 1.1, 1]},
    )
    market, earn, price, volume, relative = axes

    def candles(ax, data):
        for dt, bar in data.iterrows():
            color = GREEN if bar.Close >= bar.Open else RED
            ax.vlines(dt, bar.Low, bar.High, color=color, linewidth=0.8)
            ax.add_patch(
                Rectangle(
                    (md.date2num(dt) - 2, min(bar.Open, bar.Close)),
                    4,
                    max(abs(bar.Close - bar.Open), 0.001),
                    facecolor=color,
                    edgecolor=color,
                )
            )
        ax.autoscale_view()

    candles(market, s)
    candles(price, x)
    market.plot(
        s.index,
        r.spy.Close.rolling(40).mean().reindex(s.index),
        color=ORANGE,
        linewidth=1,
        label="40-week average",
    )
    market.legend(fontsize=7, loc="upper left")
    market.set_ylabel(f"{BENCH['name']} / {BENCH['tag']} ($)")
    for peak, trough, fall in episodes(r.spy.Close):
        if trough < x.index[0]:
            continue
        color = RED if fall <= -0.1 else ORANGE
        for ax in axes:
            ax.axvspan(
                max(peak, x.index[0]), trough, color=color, alpha=0.10, linewidth=0
            )
        market.annotate(
            f"{fall*100:.0f}%",
            (trough, r.spy.Close.loc[trough]),
            fontsize=7,
            color=color,
        )
    price.plot(
        x.index,
        r.weekly.Close.rolling(10).mean().reindex(x.index),
        color=ORANGE,
        linewidth=1,
        label="10-week average",
    )
    ratios = r.weekly.Volume / r.weekly.Volume.shift(1).rolling(10).mean()
    for dt, bar in x.iterrows():
        ratio = ratios.loc[dt]
        edge = "black" if ratio >= 2 else ORANGE if ratio >= 1.2 else "none"
        volume.bar(
            dt,
            bar.Volume / 1e6,
            width=5,
            color=GREEN if bar.Close >= bar.Open else RED,
            edgecolor=edge,
            linewidth=1.5,
            alpha=0.65,
        )
        if ratio >= 1.2:
            volume.annotate(
                f"{ratio:.1f}x",
                (dt, bar.Volume / 1e6),
                xytext=(0, 3),
                textcoords="offset points",
                ha="center",
                fontsize=6,
            )
        if ratio >= 2:
            price.scatter(
                [dt], [bar.Low * 0.985], marker="*", color="black", s=50, zorder=5
            )
    volume.plot(
        x.index,
        r.weekly.Volume.shift(1).rolling(10).mean().reindex(x.index) / 1e6,
        color=INK,
        linewidth=0.8,
        linestyle="--",
    )
    volume.set_ylabel("Volume (M)")
    visible_names, pattern_labels = [], []
    market_by_cup = market_notes(r)
    for ci, c in enumerate(r.cups):
        if ("cup", ci) in r.hide:
            continue
        visible_names.append(patterns.cup_name(c["cup_wk"]))
        dates = [w.index[c[k]] for k in ("i", "j", "k")]
        values = [w.High.iloc[c["i"]], w.Low.iloc[c["j"]], w.High.iloc[c["k"]]]
        price.plot(dates, values, color=PURPLE, linestyle=":", linewidth=0.8)
        cx, cy, hx, hy = cup_shape(w, c)
        price.plot(cx, cy, color=PURPLE, linewidth=2.6, alpha=0.75, zorder=4)
        if hx:
            price.plot(hx, hy, color=ORANGE, linewidth=2.6, alpha=0.85, zorder=4)
        price.annotate("cup", (md.date2num(dates[1]), values[1]), xytext=(0, -14), textcoords="offset points", ha="center", fontsize=7, color=PURPLE, fontweight="bold")
        if hx:
            price.annotate("handle", (hx[len(hx) // 2], min(hy)), xytext=(0, -14), textcoords="offset points", ha="center", fontsize=7, color=ORANGE, fontweight="bold")
        price.scatter(
            [dates[0], dates[2]], [values[0], values[2]], color=ORANGE, marker="o", s=28
        )
        price.scatter([dates[1]], [values[1]], color=ORANGE, marker="^", s=40)
        end = w.index[c["b"]] if c.get("b") is not None else x.index[-1]
        price.hlines(
            c["pivot"], dates[2], end, color=PURPLE, linestyle="--", linewidth=1
        )
        if c.get("handle_wk"):
            low = w.Low.iloc[c["k"] + 1 : c["k"] + c["handle_wk"] + 1].min()
            price.add_patch(
                Rectangle(
                    (md.date2num(dates[2]), low),
                    max(4, (end - dates[2]).days),
                    c["pivot"] - low,
                    color=PURPLE,
                    alpha=0.09,
                )
            )
        label = f"{cup_word(c).upper()}{' (NO HANDLE)' if c.get('nohandle') else ''} #{ci+1}{'*' if c['near'] else ''}: {cup_status(c)}\n{c['cup_wk']} wk, {c['cup_depth']:.1f}% deep; {'pivot = left rim' if c.get('nohandle') else 'handle ' + str(c['handle_wk']) + ' wk'}"
        flags = cup_flags(c, ci in market_by_cup)
        if flags:
            label += "\n" + " | ".join(flags)
        label += "\nstrength " + strength_at(r, w.index[c["b"]] if c.get("b") is not None else w.index[-1])
        if ("cup", ci) in r.overlap:
            label += "\n" + r.overlap[("cup", ci)].replace("also reads as:", "also:")
        if chart_daily.short(c.get("daily")):
            label += "\n" + chart_daily.short(c.get("daily"))
        pattern_labels.append(
            price.annotate(
                label,
                (dates[2], c["pivot"]),
                xytext=(0, 30 + 30 * (ci % 4)),
                textcoords="offset points",
                ha="center",
                fontsize=6.5,
                color=PURPLE,
                arrowprops={"arrowstyle": "->", "color": PURPLE},
                bbox={
                    "facecolor": "white",
                    "edgecolor": PURPLE,
                    "linewidth": 0.5,
                    "alpha": 0.9,
                },
            )
        )
    for i, d in enumerate(r.dbs):
        if ("db", i) in r.hide:
            continue
        visible_names.append("double bottom")
        end = d["break_wk"] if d.get("break_wk") is not None else x.index[-1]
        price.plot(
            [d["a_wk"], d["low1"], d["mid_wk"], d["low2"]],
            [d["a_high"], w.Low.loc[d["low1"]], d["mid"], w.Low.loc[d["low2"]]],
            color=PURPLE,
            linestyle="-",
            linewidth=2.6,
            alpha=0.75,
            zorder=4,
        )
        for tag, wk, val in (("low 1", d["low1"], w.Low.loc[d["low1"]]), ("middle", d["mid_wk"], d["mid"]), ("low 2", d["low2"], w.Low.loc[d["low2"]])):
            price.annotate(tag, (wk, val), xytext=(0, -14 if tag != "middle" else 7), textcoords="offset points", ha="center", fontsize=7, color=PURPLE, fontweight="bold")
        price.scatter(
            [d["low1"], d["low2"]],
            [w.Low.loc[d["low1"]], w.Low.loc[d["low2"]]],
            marker="^",
            color=ORANGE,
            s=40,
        )
        price.hlines(
            d["pivot"],
            d["mid_wk"],
            end,
            color=PURPLE,
            linestyle="--",
            linewidth=1,
        )
        head = (
            f"BUY ${d['entry']:.2f} ({volume_label(d['break_vol_x'])})"
            if d.get("break_wk") is not None
            else f"forming, pivot ${d['pivot']:.2f}"
        )
        label = f"DOUBLE BOTTOM #{i+1}{'*' if d['near'] else ''}: {head}\n{d['base_wk']} wk, {d['depth']:.1f}% deep; {'handle ' + str(d['handle_wk']) + ' wk' if d.get('handle_wk') else 'no handle'}"
        flags = db_flags(d)
        if flags:
            label += "\n" + " | ".join(flags)
        label += "\nstrength " + strength_at(r, end if d.get("break_wk") is not None else w.index[-1])
        if chart_daily.short(d.get("daily")):
            label += "\n" + chart_daily.short(d.get("daily"))
        if ("db", i) in r.overlap:
            label += "\n" + r.overlap[("db", i)].replace("also reads as:", "also:")
        pattern_labels.append(
            price.annotate(
                label,
                (end, d["entry"] if d.get("entry") is not None else d["pivot"]),
                xytext=(0, -35 - 20 * (i % 3)),
                textcoords="offset points",
                ha="center",
                fontsize=6.5,
                bbox={"facecolor": "white", "edgecolor": PURPLE, "linewidth": 0.5},
            )
        )
    for i, f in enumerate(r.flats):
        if ("flat", i) in r.hide:
            continue
        visible_names.append(flat_name(f))
        end = w.index[f["brk"]] if f["brk"] is not None else f["end"]
        price.add_patch(
            Rectangle(
                (md.date2num(f["start"]), f["low"]),
                max(4, (f["end"] - f["start"]).days),
                f["pivot"] - f["low"],
                color="#2f6fb0",
                alpha=0.1,
            )
        )
        price.hlines(
            f["pivot"], f["start"], end, color="#2f6fb0", linestyle="--", linewidth=0.9
        )
        for letter, p, when in zip("ABC", f.get("pulls") or [], f.get("pull_dates") or []):
            price.annotate(letter, (when, p["low"]), xytext=(0, -11), textcoords="offset points", ha="center", fontsize=7, color="#2f6fb0", fontweight="bold")
        pattern_labels.append(
            price.annotate(
                f"{flat_name(f).upper()} #{i+1}{'*' if f.get('near') else ''}: "
                + (
                    f"BUY ${f['pivot']:.2f} ({volume_label(f.get('volx'))})"
                    if f["brk"] is not None
                    else f"{f['status']}, pivot ${f['pivot']:.2f}"
                )
                + f"\n{f['len']} wk, {f['depth']:.1f}% deep"
                + ("\n" + " | ".join(flat_flags(f)) if flat_flags(f) else "")
                + "\nstrength "
                + strength_at(r, w.index[f["brk"]] if f["brk"] is not None else w.index[-1])
                + ("\n" + chart_daily.short(f.get("daily")) if chart_daily.short(f.get("daily")) else "")
                + (
                    "\n" + r.overlap[("flat", i)].replace("also reads as:", "also:")
                    if ("flat", i) in r.overlap
                    else ""
                ),
                (end, f["pivot"]),
                xytext=(0, -24 - 20 * (i % 3)),
                textcoords="offset points",
                ha="center",
                fontsize=6.5,
                color="#2f6fb0",
                bbox={"facecolor": "white", "edgecolor": "#2f6fb0", "linewidth": 0.5},
            )
        )
    relative_values = r.weekly.Close / r.spy.Close.reindex(r.weekly.index)
    valid_relative = relative_values.dropna()
    if len(valid_relative):
        relative.plot(
            x.index,
            (relative_values / valid_relative.iloc[0] * 100).reindex(x.index),
            color=RED,
            linewidth=1,
        )
    if len(valid_relative):
        # Owner: a short line just below the recent RS line showing its 10-week direction (green up, red down).
        norm = (relative_values / valid_relative.iloc[0] * 100).reindex(x.index).dropna()
        recent = norm.iloc[-(RS_TREND_WEEKS + 1):]
        if len(recent) >= 3:
            slope, icpt = np.polyfit(np.arange(len(recent)), recent.values, 1)
            fit = icpt + slope * np.arange(len(recent))
            span = float(norm.max() - norm.min()) or 1.0
            up = fit[-1] > fit[0]
            relative.plot(recent.index, fit - 0.16 * span, color=GREEN if up else RED, linewidth=2.6, solid_capstyle="round")
            relative.annotate(
                f"{RS_TREND_WEEKS}-week trend {'UP' if up else 'DOWN'}",
                (recent.index[0], fit[0] - 0.16 * span),
                xytext=(-6, 0),
                textcoords="offset points",
                ha="right",
                va="center",
                fontsize=6.5,
                color=GREEN if up else RED,
            )
    relative.set_ylabel(f"Relative strength\nvs {BENCH['name']}")
    if len(r.weekly) > len(w):
        for ax in (price, volume):
            ax.axvspan(
                x.index[-1] - pd.Timedelta(days=3),
                x.index[-1] + pd.Timedelta(days=3),
                color="#777",
                alpha=0.12,
            )
        price.annotate(
            "unfinished",
            (x.index[-1], x.Low.iloc[-1]),
            xytext=(-30, -15),
            textcoords="offset points",
            fontsize=7,
        )
    visible_eps = [
        e
        for e in r.earnings
        if pd.notna(e["date"])
        and x.index[0] - pd.Timedelta(days=6) <= e["date"] <= r.last_daily
    ]
    for e in visible_eps:
        pos = min(x.index.searchsorted(e["date"]), len(x) - 1)
        stamp = x.index[pos]
        yoy = e["yoy"]
        value = 0 if yoy is None else np.clip(yoy, -38, 38)
        color = "#888" if yoy is None else GREEN if yoy >= 0 else RED
        earn.scatter(
            [stamp],
            [value],
            s=22,
            facecolors="none" if e["filed"] else color,
            edgecolors=color,
            linewidths=1,
        )
        label = f"{e['year']} Q{e['quarter']}{' (filed)' if e['filed'] else ''}\n${_fmt(e['eps'], 2)} / {_fmt(yoy, 0, True)}{'%' if yoy is not None else ''}"
        earn.annotate(
            label,
            (stamp, value),
            xytext=(0, 6 if value >= 0 else -6),
            textcoords="offset points",
            ha="center",
            va="bottom" if value >= 0 else "top",
            fontsize=5.5,
            color=color,
        )
    if not visible_eps:
        earn.text(
            0.5,
            0.7,
            "earnings: no data in this window (unknown)",
            transform=earn.transAxes,
            ha="center",
            va="center",
            color="#888",
            fontsize=8,
        )
    earn.axhline(0, color="#aaa", linewidth=0.5)
    earn.set_ylim(-100, 100)
    earn.set_yticks([])
    earn.set_ylabel("Quarterly EPS\nYoY")
    earn.set_title(
        "Hollow (filed) dots use the 10-Q/10-K filing date; n/a means unknown growth.",
        fontsize=7,
        loc="left",
    )
    drawn = set()
    for item in list(r.cups) + list(r.dbs) + list(r.flats):
        z = item.get("supply")
        if not z or not z.get("draw") or (round(z["low"], 1), round(z["high"], 1)) in drawn:
            continue
        drawn.add((round(z["low"], 1), round(z["high"], 1)))
        left = max(z.get("from", z["peak_wk"]) - pd.Timedelta(weeks=2), x.index[0])
        col = GREEN if z["cleared"] else RED
        price.add_patch(
            Rectangle((md.date2num(left), z["low"]), max(4, (x.index[-1] - left).days), z["high"] - z["low"], color=col, alpha=0.07, zorder=0)
        )
        price.text(
            md.date2num(left) - 2, z["high"], ("SUPPLY CLEARED" if z["cleared"] else "OVERHEAD SUPPLY") + f" \\${z['low']:.0f} to \\${z['high']:.0f}",
            ha="right", va="top", fontsize=7, color=col, fontweight="bold",
            bbox=dict(facecolor="white", edgecolor="none", alpha=0.7, pad=1),
        )
    price.set_ylabel("Price ($)")
    price.set_ylim(x.Low.min() * 0.93, x.High.max() * 1.4)
    price.legend(fontsize=7, loc="upper left")
    title = f"{r.ticker} | {_date(x.index[0])} to {_date(x.index[-1])} | pattern reader + quarterly EPS | {', '.join(sorted(set(visible_names))) or 'no pattern found'}"
    g = getattr(r, "groups", None) or {}
    if g.get("industry_top"):
        i13, i52 = g["industry_ret"]
        title += (
            f"\n{g['industry']}: top {', '.join(t for t, _ in g['industry_top'])} | "
            f"industry 13 wk {chart_groups._pct(i13)}, 52 wk {chart_groups._pct(i52)}"
        )
    fig.suptitle(title, fontsize=11, y=0.995)
    for ax in axes:
        ax.spines[["top", "right"]].set_visible(False)
        ax.grid(axis="y", alpha=0.12)
    axes[-1].xaxis.set_major_locator(md.AutoDateLocator(minticks=6, maxticks=14))
    axes[-1].xaxis.set_major_formatter(
        md.ConciseDateFormatter(axes[-1].xaxis.get_major_locator())
    )
    axes[-1].set_xlim(
        x.index[0] - pd.Timedelta(days=7), x.index[-1] + pd.Timedelta(days=25)
    )
    fig.tight_layout(rect=(0, 0, 1, 0.98))
    _separate_pattern_labels(fig, price, pattern_labels, x)
    fig.savefig(output, dpi=140, bbox_inches="tight")
    plt.close(fig)


def _separate_pattern_labels(fig, ax, labels, bars=None):
    import matplotlib.dates as md

    """Place pattern boxes where they cover neither other boxes nor candles.

    `bars` is the weekly frame; each candle is treated as an obstacle. If no
    clear spot exists the box with the least candle cover is used.
    """
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    placed = []
    bounds = ax.get_window_extent(renderer)
    candles = []
    if bars is not None and len(bars):
        left = ax.transData.transform(
            np.column_stack([md.date2num(bars.index) - 2.5, bars.Low.to_numpy()])
        )
        right = ax.transData.transform(
            np.column_stack([md.date2num(bars.index) + 2.5, bars.High.to_numpy()])
        )
        candles = np.column_stack([left[:, 0], left[:, 1], right[:, 0], right[:, 1]])

    def box_of(label):
        label.update_positions(renderer)
        label.update_bbox_position_size(renderer)
        patch = label.get_bbox_patch()
        return (
            patch.get_window_extent(renderer)
            if patch is not None
            else label.get_window_extent(renderer)
        )

    def candle_cover(box):
        if not len(candles):
            return 0
        hit = (
            (candles[:, 0] < box.x1)
            & (candles[:, 2] > box.x0)
            & (candles[:, 1] < box.y1)
            & (candles[:, 3] > box.y0)
        )
        return int(hit.sum())

    offsets = sorted(
        ((dx, dy) for dy in range(-330, 331, 12) for dx in range(-260, 261, 20)),
        key=lambda o: (abs(o[0]) * 0.6 + abs(o[1]), o),
    )
    for label in labels:
        base_x, base_y = label.get_position()
        best, best_key = None, None
        for dx, dy in offsets:
            label.set_position((base_x + dx, base_y + dy))
            box = box_of(label)
            if (
                box.x0 < bounds.x0
                or box.x1 > bounds.x1
                or box.y0 < bounds.y0
                or box.y1 > bounds.y1
            ):
                continue
            if any(box.expanded(1.03, 1.15).overlaps(o) for o in placed):
                continue
            cover = candle_cover(box)
            key = (cover, abs(dx) * 0.6 + abs(dy))
            if best_key is None or key < best_key:
                best, best_key = (dx, dy, box), key
            if cover == 0:
                break
        if best is None:
            label.set_position((base_x, base_y))
            best = (0, 0, box_of(label))
        else:
            label.set_position((base_x + best[0], base_y + best[1]))
            box_of(label)
        placed.append(best[2])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tickers", nargs="+")
    parser.add_argument("--prices", default="data/price_cache_5y.pkl")
    parser.add_argument("--eps", default="data/quarterly_eps.csv")
    parser.add_argument("--out", default="charts")
    parser.add_argument("--months", type=int, default=60)
    parser.add_argument("--benchmark", default="SPY", help="market line: SPY (S&P 500) or IWM (Russell 2000)")
    parser.add_argument("--benchmark-prices", default=None, help="price file holding the benchmark (default: --prices)")
    args = parser.parse_args(argv)
    if args.months < 1:
        parser.error("--months must be positive")
    try:
        with Path(args.prices).open("rb") as f:
            prices = pickle.load(f)
        if not isinstance(prices, dict):
            raise ValueError("price file must contain a ticker-to-DataFrame dictionary")
        earnings, notes = load_earnings(args.eps)
    except (OSError, ValueError, pickle.UnpicklingError, EOFError) as exc:
        print(f"Cannot read local research files: {exc}")
        return 1
    tag = args.benchmark.upper()
    bench = prices
    if args.benchmark_prices:
        try:
            with Path(args.benchmark_prices).open("rb") as f:
                bench = pickle.load(f)
        except (OSError, pickle.UnpicklingError, EOFError) as exc:
            print(f"Cannot read benchmark prices: {exc}")
            return 1
    if tag not in bench or "SPY" not in prices:
        print(f"Cannot chart: {tag if tag not in bench else 'SPY'} is missing from the local price file")
        return 1
    BENCH["tag"], BENCH["name"] = tag, BENCH_NAMES.get(tag, tag)
    output = Path(args.out)
    output.mkdir(parents=True, exist_ok=True)
    try:
        spy_weeks, _ = weekly_bars(prices["SPY"], require_volume=False)
        groups = chart_groups.compute(prices, completed_weeks(spy_weeks, None).index[-1])
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        groups = {}
    try:
        closes = chart_groups.close_matrix(prices)
    except (ValueError, TypeError, KeyError):
        closes = None
    success, combined, pages = 0, [], []
    for ticker in dict.fromkeys(t.upper().strip() for t in args.tickers):
        if not ticker.replace("-", "").replace(".", "").isalnum():
            print(f"{ticker}: skipped (invalid ticker)")
            continue
        if ticker not in prices:
            print(f"{ticker}: skipped (missing from local price file)")
            continue
        try:
            reading = read_chart(
                ticker,
                prices[ticker],
                bench[tag],
                earnings.get(ticker, []),
                args.prices,
                args.months,
                notes=notes,
            )
            reading.groups = groups.get(ticker)
            if closes is not None:
                reading.strength = chart_groups.strength_history(closes, ticker, pattern_dates(reading))
                attach_strength_flags(reading)
            stamp = _date(reading.weekly.index[-1])
            report = build_report(reading)
            render_chart(reading, output / f"{ticker}_weekly_{stamp}.png")
            (output / f"{ticker}_report_{stamp}.md").write_text(
                report, encoding="utf-8"
            )
            png = output / f"{ticker}_weekly_{stamp}.png"
            page = output / f"{ticker}_{stamp}.html"
            page.write_text(
                chart_html.build_page(
                    ticker, report, png.read_bytes() if png.exists() else None
                ),
                encoding="utf-8",
            )
            pages.append((ticker, page.name, f"week of {stamp}"))
            print(report)
            combined.extend(forming_rows(reading))
            success += 1
        except (ValueError, TypeError, KeyError, IndexError) as exc:
            print(f"{ticker}: skipped ({exc})")
    print("Forming now — all tickers")
    combined.sort(key=lambda row: abs(float(row[3].removesuffix("%"))))
    forming_table = _table(
            [
                "Ticker",
                "Pivot",
                "Last close",
                "Below pivot",
                "Cup",
                "Handle",
                "Prior rise %",
                "Flags",
                "vs 10-week line",
                "Strength rating",
            ],
            combined,
        )
    print(forming_table)
    if pages:
        (output / "index.html").write_text(
            chart_html.build_index(pages, forming_table if combined else ""),
            encoding="utf-8",
        )
        print(f"Open {output / 'index.html'} (or a ticker's .html file) in a browser.")
    return 0 if success else 1


if __name__ == "__main__":
    raise SystemExit(main())
