"""Daily view of a pivot break. Information only: the weekly rules are unchanged.

The book buys when price trades up through the pivot, not at a weekly close. The weekly reader
keeps its completed-weekly-close confirmation, and this adds the earlier steps from the daily bars:

1. pivot hit: the first day after the pivot was set whose high is above the pivot (the buy point;
   a gap up opens above it, so the entry is the open then);
2. daily close: the first day from then that closes above the pivot, or around it (within 1% below;
   a working number, not the book's);
3. weekly close: the existing confirmation.

The breakout-day volume is compared with the 50-day average (the book looks for 40% to 50% more)."""

from __future__ import annotations

import pandas as pd

AROUND = 0.01  # a daily close this far under the pivot counts as "around" it
VOLUME_DAYS = 50
BOOK_VOLUME = 1.4  # book: breakout volume about 40% to 50% above average


def daily_break(daily, pivot, anchor_wk, confirm_wk=None, last_complete=None):
    """Steps of the pivot break from daily bars, or None when price has not traded above the pivot.

    anchor_wk: Friday label of the week the pivot was set. confirm_wk: Friday label of the weekly
    close above the pivot (None while forming). The search stops at the end of that week, or at the
    last daily bar. Unknown, never zero, where daily bars are missing."""
    if daily is None or not len(daily) or pivot is None:
        return None
    d = daily.dropna(subset=["High", "Close", "Open"])
    anchor_start = pd.Timestamp(anchor_wk) - pd.Timedelta(days=6)
    in_anchor = d.loc[anchor_start : pd.Timestamp(anchor_wk)]
    set_day = None
    if len(in_anchor):
        near = in_anchor[in_anchor.High >= pivot * 0.9999]
        set_day = near.index[0] if len(near) else in_anchor.index[0]
    after = d.loc[set_day:] if set_day is not None else d.loc[anchor_start:]
    after = after.iloc[1:]
    if confirm_wk is not None:
        after = after.loc[: pd.Timestamp(confirm_wk)]
    over = after[after.High > pivot]
    if not len(over):
        return None
    day = over.index[0]
    row = over.iloc[0]
    entry = max(float(row.Open), float(pivot)) if row.Open > pivot else float(pivot)
    closes = after.loc[day:]
    ok = closes[closes.Close >= pivot * (1 - AROUND)]
    out = dict(
        hit=day,
        entry=entry,
        gap=bool(row.Open > pivot),
        close_day=ok.index[0] if len(ok) else None,
        close_px=float(ok.Close.iloc[0]) if len(ok) else None,
        close_around=bool(len(ok) and ok.Close.iloc[0] < pivot),
        unfinished=bool(last_complete is not None and day > pd.Timestamp(last_complete)),
        vol_x=None,
    )
    if "Volume" in d:
        before = d.loc[: day - pd.Timedelta(days=1), "Volume"].tail(VOLUME_DAYS)
        if len(before) >= 20 and before.mean() > 0 and pd.notna(d.Volume.loc[day]):
            out["vol_x"] = float(d.Volume.loc[day] / before.mean())
    return out


def describe(info, pivot, weekly_date=None, weekly_close=None):
    """Short text lines for the report notes."""
    if not info:
        return ["daily: price has not traded above the pivot yet"] if weekly_date is None else [
            "daily: no day above the pivot found in the price file (unknown)"
        ]
    lines = [
        f"daily pivot hit: {info['hit']:%Y-%m-%d} at ${info['entry']:.2f}"
        + (" (gapped above the pivot)" if info["gap"] else "")
        + (" (current week, unfinished)" if info["unfinished"] else "")
    ]
    if info["close_day"] is not None:
        lines.append(
            f"daily close {'around' if info['close_around'] else 'above'} the pivot: "
            f"{info['close_day']:%Y-%m-%d} at ${info['close_px']:.2f}"
        )
    else:
        lines.append("daily close above or around the pivot: not yet")
    if weekly_date is not None:
        lines.append(f"weekly close above the pivot: {pd.Timestamp(weekly_date):%Y-%m-%d} at ${weekly_close:.2f}")
    else:
        lines.append("weekly close above the pivot: not yet")
    if info.get("vol_x") is not None:
        word = "strong" if info["vol_x"] >= BOOK_VOLUME else "light"
        lines.append(f"hit-day volume: {word} ({info['vol_x']:.1f}x the 50-day average; the book looks for about 1.4x to 1.5x)")
    return lines


def short(info):
    """One label line for the chart box."""
    if not info:
        return None
    parts = [f"pivot hit {info['hit']:%b %d}" + (" (this week)" if info["unfinished"] else "")]
    if info["close_day"] is not None:
        parts.append(f"daily close {info['close_day']:%b %d}")
    return " | ".join(parts)
