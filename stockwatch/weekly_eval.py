"""Weekly evaluation of a list of stocks, run from local price files (no network).

Run: python -m stockwatch.weekly_eval T1 T2 ... --prices data/price_cache_5y.pkl --out weekly

Four checks per stock for the last week in the price file:
1. total price change for the week, next to the market's (SPY, or IWM for Russell 2000 names);
2. wild days: a daily move of 2% or more that is at least 2.5x the stock's usual daily move;
3. unusual volume days: volume at 1.5x the 50-day average or more, on a green or a red day;
4. is the pattern still valid: forming, broke out and holding, failed, weak or none.

Thresholds are the owner's working numbers, not the book's. Missing data is "unknown", never 0.
"""

import argparse
import csv
import pickle
from pathlib import Path

import pandas as pd

from stockwatch import chart_html, chart_reader as cr

UNUSUAL_VOLUME = 1.5  # times the 50-session average volume
WILD_MULT = 2.5  # times the stock's 50-session average absolute daily move
WILD_MIN = 0.02  # and at least this big
RANGE_FLAG = 0.12  # high to low range of the week worth highlighting
STOP_PCT = 0.05  # hard stop: 5% below the pivot, but never below the base low
LOOKBACK = 50
BENCH_NAMES = {"SPY": "S&P 500", "IWM": "Russell 2000"}


def _clean(daily):
    d = daily.dropna(subset=["Close"]).copy()
    d.index = pd.to_datetime(d.index).normalize()
    return d.sort_index()


def week_days(daily, week_end=None):
    """Trading days of the last week in the file (or the week holding week_end)."""
    d = _clean(daily)
    if d.empty:
        raise ValueError("no price bars")
    last = pd.Timestamp(week_end).normalize() if week_end else d.index[-1]
    monday = last - pd.Timedelta(days=last.weekday())
    days = d.index[(d.index >= monday) & (d.index <= monday + pd.Timedelta(days=6))]
    if not len(days):
        raise ValueError("no bars in that week")
    return list(days)


def week_stats(daily, days):
    """Week change, range, wild days and unusual-volume days. Unknown stays None."""
    d = _clean(daily)
    first = d.index.get_loc(days[0])
    if first < LOOKBACK + 1:
        raise ValueError("under 50 sessions before the week")
    prior = float(d.Close.iloc[first - 1])
    moves = d.Close.pct_change()
    usual = float(moves.abs().iloc[first - LOOKBACK : first].mean())
    rows, wild, heavy = [], [], []
    for day in days:
        pos = d.index.get_loc(day)
        move = float(moves.iloc[pos])
        volume = d.Volume.iloc[pos] if "Volume" in d else float("nan")
        base = d.Volume.iloc[pos - LOOKBACK : pos].mean() if "Volume" in d else float("nan")
        ratio = float(volume / base) if base and base == base and volume == volume else None
        label = day.strftime("%a")
        rows.append({"day": label, "move": move, "volume_x": ratio})
        if abs(move) >= WILD_MIN and abs(move) >= WILD_MULT * usual:
            wild.append(f"{label} {move * 100:+.1f}%")
        if ratio is not None and ratio >= UNUSUAL_VOLUME:
            heavy.append(f"{label} {'green' if move >= 0 else 'RED'} {ratio:.1f}x ({move * 100:+.1f}%)")
    window = d.loc[days[0] : days[-1]]
    return {
        "week": float(d.Close.loc[days[-1]]) / prior - 1,
        "range": float(window.High.max() / window.Low.min() - 1),
        "close": float(d.Close.loc[days[-1]]),
        "days": rows,
        "wild": wild,
        "heavy": heavy,
    }


def find_patterns(reading):
    """Current patterns as (name, state, weeks_since_break, pivot, base_low)."""
    c = reading.complete
    n = len(c)
    out = []
    for x in reading.cups:
        low = float(c.Low.iloc[x["i"] : x["k"] + 1].min())
        if x.get("b") is None:
            out.append(("cup with handle", "forming", None, float(x["pivot"]), low))
        elif n - 1 - x["b"] <= 4:
            out.append(("cup with handle", "broke", n - 1 - x["b"], float(x["pivot"]), low))
    for x in reading.dbs:
        if x.get("forming"):
            low = float(c.Low.loc[x["low1"] : x["low2"]].min())
            out.append(("double bottom", "forming", None, float(x["pivot"]), low))
    for x in reading.flats:
        name = cr.flat_name(x)
        if x["status"] == "forming":
            out.append((name, "forming", None, float(x["pivot"]), float(x["low"])))
        elif x["status"] == "break" and x.get("brk") is not None and n - 1 - x["brk"] <= 4:
            out.append((name, "broke", n - 1 - x["brk"], float(x["pivot"]), float(x["low"])))
    return out


def pick_pattern(patterns, close, tracked_pivot=None):
    """The pattern to judge. A tracked pivot picks the one at that pivot (within 0.6%)."""
    if tracked_pivot:
        match = [p for p in patterns if abs(p[3] / tracked_pivot - 1) < 0.006]
        return (match[0] if match else None), "tracked"
    fresh = sorted((p for p in patterns if p[1] == "broke" and p[2] <= 1), key=lambda p: p[2])
    if fresh:
        return fresh[0], "reader"
    forming = sorted((p for p in patterns if p[1] == "forming"), key=lambda p: abs(close / p[3] - 1))
    if forming:
        return forming[0], "reader"
    older = sorted((p for p in patterns if p[1] == "broke"), key=lambda p: p[2])
    return (older[0] if older else None), "reader"


def judge(pattern, close, tracked_pivot=None, source="reader"):
    """Is the pattern still valid at the weekly close? Returns (verdict, pivot, hard_stop)."""
    if pattern is None:
        if tracked_pivot:
            side = "above" if close >= tracked_pivot else "under"
            return f"OLD PATTERN: no longer read, price {side} its old pivot", tracked_pivot, None
        return "No pattern read now", None, None
    name, state, wk, pivot, low = pattern
    stop = round(max(pivot * (1 - STOP_PCT), low), 2)
    if state == "broke":
        if close >= pivot:
            when = "this week" if wk == 0 else f"{wk} wk ago"
            return f"VALID: {name} broke out {when}, holding above pivot", pivot, stop
        under = " and under the hard stop" if close < stop else ""
        return f"FAILED: {name} broke out, now back under pivot{under}", pivot, stop
    if close < low:
        return f"BROKEN: {name} closed under the base low", pivot, stop
    if close < stop:
        return f"WEAK: {name} forming but more than 5% under pivot", pivot, stop
    return f"VALID: {name} still forming, {abs(close / pivot - 1) * 100:.1f}% under pivot", pivot, stop


def market_week(bench_daily, days):
    """The market's week over the same days, or None (unknown) when its bars stop short."""
    have = set(_clean(bench_daily).index)
    if not all(d in have for d in days):
        return None
    return week_stats(bench_daily, days)


def evaluate(ticker, daily, bench_daily, reading=None, tracked_pivot=None, week_end=None):
    days = week_days(daily, week_end)
    stats = week_stats(daily, days)
    bench = market_week(bench_daily, days)
    stats["vs_market"] = None if bench is None else stats["week"] - bench["week"]
    verdict, pivot, stop = "No pattern read (unknown)", None, None
    if reading is not None:
        pattern, source = pick_pattern(find_patterns(reading), stats["close"], tracked_pivot)
        verdict, pivot, stop = judge(pattern, stats["close"], tracked_pivot, source)
    stats.update(ticker=ticker, verdict=verdict, pivot=pivot, stop=stop, days_list=days)
    return stats


def _pct(v):
    return "unknown" if v is None else f"{v * 100:+.1f}%"


def build_report(rows, bench, bench_tag):
    name = BENCH_NAMES.get(bench_tag, bench_tag)
    first, last = rows[0]["days_list"][0], rows[0]["days_list"][-1]
    lines = [f"# Weekly evaluation: {first:%d %b} to {last:%d %b %Y}", ""]
    if bench is None:
        lines += [f"Market ({name}) this week: unknown (its price bars stop before the end of the week); vs market is unknown.", ""]
    else:
        lines += [f"Market ({name}) this week: {_pct(bench['week'])}; wild days {', '.join(bench['wild']) or 'none'}.", ""]
    lines += ["## Week at a glance", "", "| Ticker | Week | vs market | Range | Pattern check | Pivot | Hard stop |", "| --- | --- | --- | --- | --- | --- | --- |"]
    for r in rows:
        flag = " (wild range)" if r["range"] >= RANGE_FLAG else ""
        pivot = f"${r['pivot']:.2f}" if r["pivot"] else "-"
        stop = f"${r['stop']:.2f}" if r["stop"] else "-"
        lines.append(f"| {r['ticker']} | {_pct(r['week'])} | {_pct(r['vs_market'])} | {r['range'] * 100:.0f}%{flag} | {r['verdict']} | {pivot} | {stop} |")
    lines += ["", f"## Unusual volume days ({UNUSUAL_VOLUME}x the {LOOKBACK}-day average or more, green or red)", ""]
    hits = [(r["ticker"], h) for r in rows for h in r["heavy"]]
    lines += [f"- {t}: {h}" for t, h in hits] or ["None this week."]
    lines += ["", f"## Wild days (a move of {WILD_MIN * 100:.0f}% or more and {WILD_MULT}x the stock's usual)", ""]
    hits = [(r["ticker"], w) for r in rows for w in r["wild"]]
    lines += [f"- {t}: {w}" for t, w in hits] or ["None this week."]
    lines += ["", "## Day by day (close change, volume vs the 50-day average)", ""]
    labels = [d["day"] for d in rows[0]["days"]]
    lines += ["| Ticker | " + " | ".join(labels) + " |", "| --- |" + " --- |" * len(labels)]
    for r in rows:
        cells = [f"{_pct(d['move'])} ({d['volume_x']:.1f}x)" if d["volume_x"] is not None else f"{_pct(d['move'])} (vol unknown)" for d in r["days"]]
        lines.append(f"| {r['ticker']} | " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"


def _load(path):
    with Path(path).open("rb") as f:
        data = pickle.load(f)
    if not isinstance(data, dict):
        raise ValueError("price file must contain a ticker-to-DataFrame dictionary")
    return data


def _read_pivots(path):
    if not path:
        return {}
    with Path(path).open(newline="", encoding="utf-8") as f:
        return {r["ticker"].upper(): float(r["pivot"]) for r in csv.DictReader(f) if r.get("pivot")}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tickers", nargs="+")
    parser.add_argument("--prices", default="data/price_cache_5y.pkl")
    parser.add_argument("--out", default="weekly")
    parser.add_argument("--benchmark", default="SPY", help="SPY (S&P 500) or IWM (Russell 2000)")
    parser.add_argument("--benchmark-prices", default=None, help="price file holding the benchmark (default: --prices)")
    parser.add_argument("--pivots", default=None, help="optional CSV with columns ticker,pivot: judge the pattern at that pivot")
    parser.add_argument("--week-end", default=None, help="any date in the week to evaluate (default: last week in the file)")
    args = parser.parse_args(argv)
    try:
        prices = _load(args.prices)
        bench_prices = _load(args.benchmark_prices) if args.benchmark_prices else prices
        pivots = _read_pivots(args.pivots)
    except (OSError, ValueError, KeyError, pickle.UnpicklingError, EOFError) as exc:
        print(f"Cannot read local research files: {exc}")
        return 1
    tag = args.benchmark.upper()
    if tag not in bench_prices or "SPY" not in prices:
        print(f"Cannot evaluate: {tag if tag not in bench_prices else 'SPY'} is missing from the local price file")
        return 1
    rows = []
    for ticker in dict.fromkeys(t.upper().strip() for t in args.tickers):
        if ticker not in prices:
            print(f"{ticker}: skipped (missing from local price file)")
            continue
        try:
            reading = cr.read_chart(ticker, prices[ticker], prices["SPY"], (), args.prices, 24)
        except (ValueError, TypeError, KeyError, IndexError):
            reading = None  # pattern check becomes "unknown"; the price and volume checks still run
        try:
            rows.append(evaluate(ticker, prices[ticker], bench_prices[tag], reading, pivots.get(ticker), args.week_end))
        except (ValueError, TypeError, KeyError, IndexError) as exc:
            print(f"{ticker}: skipped ({exc})")
    if not rows:
        print("Nothing to evaluate")
        return 1
    days = rows[0]["days_list"]
    bench = market_week(bench_prices[tag], days)
    report = build_report(rows, bench, tag)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    stamp = f"{days[-1]:%Y-%m-%d}"
    (out / f"weekly_evaluation_{stamp}.md").write_text(report, encoding="utf-8")
    (out / f"weekly_evaluation_{stamp}.html").write_text(chart_html.build_page("Weekly evaluation", report, None), encoding="utf-8")
    with (out / f"weekly_evaluation_{stamp}.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["Ticker", "Week change", "vs market", "High-low range", "Wild days", "Unusual volume days", "Pattern check", "Pivot", "Hard stop"])
        for r in rows:
            w.writerow([r["ticker"], f"{r['week']:.4f}", ("" if r["vs_market"] is None else f"{r['vs_market']:.4f}"), f"{r['range']:.4f}", "; ".join(r["wild"]), "; ".join(r["heavy"]), r["verdict"], r["pivot"] or "", r["stop"] or ""])
    print(report)
    print(f"Saved to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
