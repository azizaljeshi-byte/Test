import pandas as pd

from stockwatch import chart_daily as cd


def bars(rows):
    idx = pd.to_datetime([r[0] for r in rows])
    return pd.DataFrame(
        {"Open": [r[1] for r in rows], "High": [r[2] for r in rows], "Low": [r[3] for r in rows],
         "Close": [r[4] for r in rows], "Volume": [r[5] for r in rows]},
        index=idx,
    )


def base_days():
    # 25 quiet days of volume 100, then the pivot day (high 50), then days after it
    days = pd.bdate_range("2026-09-01", periods=25)
    rows = [(d, 48, 49, 47, 48, 100) for d in days]
    return rows


def test_hit_is_first_day_high_above_pivot_after_pivot_set():
    rows = base_days()
    rows.append(("2026-10-05", 48, 50.0, 47, 49, 100))   # pivot set here, Mon of anchor week
    rows.append(("2026-10-06", 49, 49.5, 48, 49, 100))
    rows.append(("2026-10-07", 49, 50.4, 49, 49.7, 160))  # trades through 50: hit, close "around" (-0.6%)
    rows.append(("2026-10-08", 50, 51, 50, 50.8, 120))    # first close above
    d = bars(rows)
    info = cd.daily_break(d, 50.0, pd.Timestamp("2026-10-09"), pd.Timestamp("2026-10-16"), pd.Timestamp("2026-10-16"))
    assert info["hit"] == pd.Timestamp("2026-10-07") and info["entry"] == 50.0
    assert info["close_day"] == pd.Timestamp("2026-10-07") and info["close_around"] is True
    assert info["vol_x"] is not None and abs(info["vol_x"] - 1.6) < 1e-6
    assert not info["gap"]


def test_gap_up_enters_at_the_open_and_no_hit_gives_none():
    rows = base_days()
    rows.append(("2026-10-05", 48, 50.0, 47, 49, 100))
    rows.append(("2026-10-06", 51, 52, 50.5, 51.5, 100))  # gaps above
    d = bars(rows)
    info = cd.daily_break(d, 50.0, pd.Timestamp("2026-10-09"), None, pd.Timestamp("2026-10-09"))
    assert info["gap"] and info["entry"] == 51 and info["close_around"] is False
    assert cd.daily_break(d.iloc[:-1], 50.0, pd.Timestamp("2026-10-09"), None, pd.Timestamp("2026-10-09")) is None


def test_unfinished_week_hit_is_flagged_and_text_is_plain():
    rows = base_days()
    rows.append(("2026-10-05", 48, 50.0, 47, 49, 100))
    rows.append(("2026-10-12", 49, 51, 49, 50.5, 100))
    info = cd.daily_break(bars(rows), 50.0, pd.Timestamp("2026-10-09"), None, pd.Timestamp("2026-10-09"))
    assert info["unfinished"] is True
    assert "this week" in cd.short(info)
    text = "\n".join(cd.describe(info, 50.0, None, None))
    assert "weekly close above the pivot: not yet" in text
    assert cd.short(None) is None
