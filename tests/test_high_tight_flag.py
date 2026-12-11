import numpy as np
import pandas as pd

from stockwatch.chart_reader_patterns import HTF, high_tight_flags


def weekly(run_to=100.0, flag_weeks=4, flag_drop=0.15, flag_volume=30, break_close=None):
    n = 14 + 6 + flag_weeks + (1 if break_close else 0)
    idx = pd.date_range("2025-01-03", periods=n, freq="W-FRI")
    close = [50.0] * 14 + list(np.linspace(52, run_to, 6))
    low_close = run_to * (1 - flag_drop)
    close += [run_to * 0.97 if i % 2 == 0 else low_close * 1.02 for i in range(flag_weeks)]
    if break_close:
        close += [break_close]
    c = np.array(close, dtype=float)
    vol = np.array([100.0] * 14 + [300.0] * 6 + [float(flag_volume)] * flag_weeks + ([500.0] if break_close else []))
    return pd.DataFrame({"Open": c, "High": c * 1.01, "Low": c * 0.99, "Close": c, "Volume": vol}, index=idx)


def test_run_up_then_short_flag_is_a_high_tight_flag():
    out = high_tight_flags(weekly(), start="2025-01-01")
    assert len(out) == 1
    f = out[0]
    assert f["htf"] and f["status"] == "forming" and f["len"] == 4
    assert f["rise"] >= 100 and f["dry_x"] < 0.5


def test_breakout_week_is_found():
    f = high_tight_flags(weekly(break_close=130.0), start="2025-01-01")[0]
    assert f["status"] == "break" and f["brk"] is not None and f["volx"] > 1


def test_book_ranges_only_flag():
    f = high_tight_flags(weekly(run_to=92.0, flag_weeks=7, flag_drop=0.27), start="2025-01-01")
    assert f and f[0]["near"]
    text = " ".join(f[0]["near"])
    assert "run-up" in text and "flag 7 weeks" in text and "deep" in text


def test_slow_climb_is_not_a_flagpole():
    idx = pd.date_range("2025-01-03", periods=40, freq="W-FRI")
    c = np.linspace(50, 80, 40)
    w = pd.DataFrame({"Open": c, "High": c * 1.01, "Low": c * 0.99, "Close": c, "Volume": 100.0}, index=idx)
    assert high_tight_flags(w, start="2025-01-01") == []


def test_flag_that_gives_back_most_of_the_run_is_dropped():
    assert high_tight_flags(weekly(flag_drop=0.6), start="2025-01-01") == []


def test_working_numbers_are_locked():
    assert HTF["gain"] == 0.75 and HTF["book_gain"] == 0.75 and HTF["cap"] == 0.3 and HTF["maxlen"] == 10
