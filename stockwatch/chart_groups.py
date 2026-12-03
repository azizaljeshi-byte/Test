"""Sector, industry and strength ranks for the offline chart report. Information only.

Built from the local daily price file and the S&P 500 universe file, no network.
The strength score follows the published IBD-style weighting (latest quarter counts double);
ranks are against the S&P 500 stocks in the price file, not the whole market, so they will
differ from IBD's own ratings. Industries are GICS sub-industries, not IBD's groups."""

from __future__ import annotations

import csv
from pathlib import Path

import numpy as np
import pandas as pd

UNIVERSE = Path(__file__).resolve().parent / "universe" / "sp500.csv"
QUARTER = 63  # trading days
MIN_INDUSTRY = 4  # same floor as the funnel: a smaller industry is not ranked
AD_DAYS = 65  # about 13 weeks


def load_universe(path=UNIVERSE):
    out = {}
    with Path(path).open(newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            out[row["ticker"].strip().upper().replace(".", "-")] = (row["sector"], row["industry"])
    return out


RUSSELL = Path("data") / "russell2000_universe.csv"  # optional: ticker,name,sector (the iShares file has no industry)


def load_russell(path=RUSSELL):
    """Russell 2000 file: sector only, so the sector stands in for the industry group (said so on screen)."""
    out = {}
    path = Path(path)
    if not path.exists():
        return out
    with path.open(newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row.get("ticker") and row.get("sector"):
                out[row["ticker"].strip().upper().replace(".", "-")] = (row["sector"], row["sector"] + " (sector only)")
    return out


def strength_score(close):
    """0.4 x last quarter + 0.2 x each of the three earlier quarters, as price ratios. None if under a year."""
    c = close.dropna()
    if len(c) < 4 * QUARTER + 1:
        return None
    last = c.iloc[-1]
    return float(sum(w * last / c.iloc[-1 - q * QUARTER] for w, q in ((0.4, 1), (0.2, 2), (0.2, 3), (0.2, 4))))


def accumulation(daily):
    """Share of 13-week volume on up days minus the share on down days (-1 to +1). None if too short."""
    d = daily.dropna(subset=["Close", "Volume"]).tail(AD_DAYS + 1)
    if len(d) < AD_DAYS + 1:
        return None
    change = d.Close.diff().iloc[1:]
    vol = d.Volume.iloc[1:]
    total = vol.sum()
    return float((vol[change > 0].sum() - vol[change < 0].sum()) / total) if total > 0 else None


def _returns(close):
    """(13-week, 52-week) price change as a fraction; None where history is too short."""
    c = close.dropna()
    out = []
    for n in (QUARTER, 4 * QUARTER):
        out.append(float(c.iloc[-1] / c.iloc[-1 - n] - 1) if len(c) > n else None)
    return tuple(out)


def _mean(values, members):
    got = [values[m] for m in members if values.get(m) is not None]
    return float(np.mean(got)) if got else None


def _pct(x):
    return "unknown" if x is None else f"{x * 100:+.1f}%"


def _percentile(values):
    """1 to 99 by rank within the list (99 = strongest)."""
    s = pd.Series(values, dtype=float)
    pct = s.rank(method="average", pct=True)
    return {k: int(min(99, max(1, round(v * 99)))) for k, v in pct.items()}


def _grade(pct):
    return "A" if pct >= 0.8 else "B" if pct >= 0.6 else "C" if pct >= 0.4 else "D" if pct >= 0.2 else "E"


def compute(prices, cutoff, universe=None):
    """{ticker: dict} with sector, industry, rs, rank in sector and industry, industry rank, A/D grade.

    prices: {ticker: daily frame}; cutoff: last completed Friday (later days are ignored)."""
    universe = {**load_russell(), **load_universe()} if universe is None else universe
    cut = pd.Timestamp(cutoff)
    score, acc, ret13, ret52 = {}, {}, {}, {}
    spy_ret = (None, None)
    if isinstance(prices.get("SPY"), pd.DataFrame) and "Close" in prices["SPY"]:
        spy_ret = _returns(prices["SPY"].loc[:cut].Close)
    for t, df in prices.items():
        if t == "SPY" or not isinstance(df, pd.DataFrame) or "Close" not in df:
            continue
        d = df.loc[:cut]
        s = strength_score(d.Close)
        if s is not None:
            score[t] = s
            ret13[t], ret52[t] = _returns(d.Close)
        if "Volume" in d:
            a = accumulation(d)
            if a is not None:
                acc[t] = a
    rs = _percentile(score)
    ad_pct = pd.Series(acc, dtype=float).rank(pct=True) if acc else pd.Series(dtype=float)
    by_sector, by_industry = {}, {}
    for t in score:
        if t in universe:
            sector, industry = universe[t]
            by_sector.setdefault(sector, []).append(t)
            by_industry.setdefault(industry, []).append(t)
    group_mean = {i: float(np.mean([score[t] for t in m])) for i, m in by_industry.items() if len(m) >= MIN_INDUSTRY}
    group_rank = {i: n + 1 for n, (i, _) in enumerate(sorted(group_mean.items(), key=lambda kv: -kv[1]))}
    out = {}
    for t in score:
        sector, industry = universe.get(t, (None, None))
        row = dict(sector=sector, industry=industry, rs=rs[t], universe=len(score), ad=_grade(ad_pct[t]) if t in ad_pct else None)
        if sector:
            peers = sorted(by_sector[sector], key=lambda x: -score[x])
            row.update(sector_rank=peers.index(t) + 1, sector_n=len(peers))
            peers = sorted(by_industry[industry], key=lambda x: -score[x])
            row.update(industry_rank=peers.index(t) + 1, industry_n=len(peers))
            row["industry_top"] = [(x, rs[x]) for x in peers[:3]]
            row["industry_ret"] = (_mean(ret13, peers), _mean(ret52, peers))
            row["spy_ret"] = spy_ret
            row["versus"] = [(x, rs[x], ret13.get(x), ret52.get(x)) for x in peers[:3]]
            row["self_ret"] = (ret13.get(t), ret52.get(t))
            if industry in group_rank:
                row.update(group_rank=group_rank[industry], group_n=len(group_rank))
        out[t] = row
    return out


def report_lines(g):
    """Markdown block for the report; unknowns are said, never zero."""
    if not g:
        return ["## Group and strength", "", "Unknown: not enough price history (needs a year) or the full price file.", ""]
    rows = [("Strength rating (1 to 99)", f"{g['rs']} (against {g['universe']} stocks in the price file)")]
    if g.get("sector"):
        rows += [
            ("Sector", g["sector"]),
            ("Rank in sector", f"{g['sector_rank']} of {g['sector_n']}"),
            ("Industry", g["industry"]),
            ("Rank in industry", f"{g['industry_rank']} of {g['industry_n']}"),
            ("Industry group rank", f"{g['group_rank']} of {g['group_n']}" if g.get("group_rank") else f"not ranked (under {MIN_INDUSTRY} stocks)"),
        ]
        if g.get("industry_top"):
            rows.append(("Top of industry (strength)", ", ".join(f"{t} ({r})" for t, r in g["industry_top"])))
            i13, i52 = g["industry_ret"]
            s13, s52 = g.get("spy_ret", (None, None))
            rows.append(("Industry performance, 13 weeks / 52 weeks", f"{_pct(i13)} / {_pct(i52)} (S&P 500 {_pct(s13)} / {_pct(s52)}); average of the {g['industry_n']} stocks in it"))
    else:
        rows.append(("Sector and industry", "unknown (not in the S&P 500 universe file)"))
    rows.append(("Accumulation/distribution (A best, 13 weeks)", g["ad"] or "unknown (under 13 weeks of volume)"))
    out = ["## Group and strength", "", "| Item | Value |", "| --- | --- |"]
    out += [f"| {a} | {b} |" for a, b in rows]
    out.append("")
    if g.get("versus"):
        s13, s52 = g.get("spy_ret", (None, None))
        i13, i52 = g["industry_ret"]
        me13, me52 = g.get("self_ret", (None, None))
        out += ["## Versus the industry leaders", "", "| | Strength | 13 weeks | 52 weeks |", "| --- | --- | --- | --- |"]
        out.append(f"| **This stock** | {g['rs']} | {_pct(me13)} | {_pct(me52)} |")
        for t, r, a, b in g["versus"]:
            out.append(f"| {t} (leader) | {r} | {_pct(a)} | {_pct(b)} |")
        out.append(f"| Industry average | | {_pct(i13)} | {_pct(i52)} |")
        out.append(f"| S&P 500 | | {_pct(s13)} | {_pct(s52)} |")
        out.append("")
    return out


def close_matrix(prices):
    """One table of daily closes, a column per ticker (SPY left out), for rating history."""
    cols = {t: df.Close for t, df in prices.items() if t != "SPY" and isinstance(df, pd.DataFrame) and "Close" in df}
    return pd.DataFrame(cols).sort_index().ffill(limit=5)


def strength_history(closes, ticker, dates):
    """{date: rating 1 to 99} for one ticker as of each date (the last trading day at or before it).

    Same score and ranking as `compute`, against every ticker in `closes`; a date with under a year of
    history is left out (unknown, never zero)."""
    out = {}
    if ticker not in closes:
        return out
    for when in dates:
        pos = int(closes.index.searchsorted(pd.Timestamp(when), side="right")) - 1
        if pos < 4 * QUARTER:
            continue
        last = closes.iloc[pos]
        score = sum(w * last / closes.iloc[pos - q * QUARTER] for w, q in ((0.4, 1), (0.2, 2), (0.2, 3), (0.2, 4)))
        score = score.dropna()
        if ticker in score.index:
            out[pd.Timestamp(when)] = _percentile(score.to_dict())[ticker]
    return out
