import numpy as np
import pandas as pd

from stockwatch import weekly_eval as we


def _bars(n=80, last_move=0.0, last_volume=1_000_000):
    idx = pd.bdate_range(end="2026-12-11", periods=n)
    close = np.full(n, 100.0)
    close[-1] = 100.0 * (1 + last_move)
    df = pd.DataFrame(
        {"Open": close, "High": close * 1.01, "Low": close * 0.99, "Close": close, "Volume": 1_000_000.0},
        index=idx,
    )
    df.iloc[-1, df.columns.get_loc("Volume")] = last_volume
    return df


def test_week_days_is_monday_to_friday_of_last_bar():
    days = we.week_days(_bars())
    assert [d.strftime("%a") for d in days] == ["Mon", "Tue", "Wed", "Thu", "Fri"]


def test_unusual_volume_flags_red_and_green_days():
    red = we.week_stats(_bars(last_move=-0.01, last_volume=2_000_000), we.week_days(_bars()))
    assert red["heavy"] == ["Fri RED 2.0x (-1.0%)"]
    green = we.week_stats(_bars(last_move=0.01, last_volume=2_000_000), we.week_days(_bars()))
    assert green["heavy"] == ["Fri green 2.0x (+1.0%)"]
    quiet = we.week_stats(_bars(last_move=0.01, last_volume=1_200_000), we.week_days(_bars()))
    assert quiet["heavy"] == []


def test_wild_day_needs_size_and_a_big_multiple_of_the_usual_move():
    # flat stock: a 5% move is wild; a 1% move is under the 2% floor
    assert we.week_stats(_bars(last_move=0.05), we.week_days(_bars()))["wild"] == ["Fri +5.0%"]
    assert we.week_stats(_bars(last_move=0.01), we.week_days(_bars()))["wild"] == []


def test_week_change_and_too_little_history():
    stats = we.week_stats(_bars(last_move=0.05), we.week_days(_bars()))
    assert abs(stats["week"] - 0.05) < 1e-9
    try:
        we.week_stats(_bars(n=30), we.week_days(_bars(n=30)))
    except ValueError:
        return
    raise AssertionError("short history must be unknown, not zero")


def test_judge_verdicts():
    forming = ("flat base", "forming", None, 100.0, 90.0)
    assert we.judge(forming, 98.0)[0].startswith("VALID: flat base still forming")
    assert we.judge(forming, 93.0)[0].startswith("WEAK")  # more than 5% under the pivot
    assert we.judge(forming, 89.0)[0].startswith("BROKEN")  # under the base low
    broke = ("cup with handle", "broke", 1, 100.0, 80.0)
    assert we.judge(broke, 103.0)[0].startswith("VALID: cup with handle broke out 1 wk ago")
    assert we.judge(broke, 97.0)[0].startswith("FAILED") and "hard stop" not in we.judge(broke, 97.0)[0]
    assert "under the hard stop" in we.judge(broke, 94.0)[0]
    assert we.judge(None, 50.0) == ("No pattern read now", None, None)
    assert we.judge(None, 50.0, tracked_pivot=60.0)[0].startswith("OLD PATTERN")


def test_hard_stop_is_five_percent_under_pivot_but_not_under_the_base_low():
    assert we.judge(("flat base", "forming", None, 100.0, 90.0), 99.0)[2] == 95.0
    assert we.judge(("flat base", "forming", None, 100.0, 97.0), 99.0)[2] == 97.0


def test_pick_pattern_prefers_fresh_breakout_then_nearest_forming():
    fresh = ("cup with handle", "broke", 0, 100.0, 80.0)
    forming = ("flat base", "forming", None, 105.0, 95.0)
    assert we.pick_pattern([forming, fresh], 101.0)[0] == fresh
    assert we.pick_pattern([forming], 101.0)[0] == forming
    assert we.pick_pattern([forming], 101.0, tracked_pivot=200.0)[0] is None
