import pandas as pd
from stockwatch.chart_reader import cup_shape


def test_cup_shape_goes_rim_low_rim_then_handle():
    idx = pd.date_range("2026-01-02", periods=20, freq="W-FRI")
    hi = [10 + (abs(i - 6) * 1.0 if i <= 12 else 4) for i in range(20)]
    w = pd.DataFrame({"High": hi, "Low": [h - 1 for h in hi]}, index=idx)
    c = {"i": 0, "j": 6, "k": 12, "handle_wk": 3, "pivot": float(w.High.iloc[12])}
    cx, cy, hx, hy = cup_shape(w, c)
    assert cx == sorted(cx)
    assert abs(cy[0] - w.High.iloc[0]) < 1e-9 and abs(cy[-1] - w.High.iloc[12]) < 1e-9
    assert min(cy) == w.Low.iloc[6]
    assert hx and hy[-1] == c["pivot"] and min(hy) <= cy[-1]


def test_cup_shape_without_handle_has_no_arc():
    idx = pd.date_range("2026-01-02", periods=10, freq="W-FRI")
    w = pd.DataFrame({"High": [10, 8, 6, 8, 10] + [10] * 5, "Low": [9, 7, 5, 7, 9] + [9] * 5}, index=idx)
    assert cup_shape(w, {"i": 0, "j": 2, "k": 4, "handle_wk": 0, "pivot": 10})[2] == []


def test_benchmark_names_and_missing_benchmark(tmp_path, capsys):
    import pickle
    from stockwatch import chart_reader as cr

    assert cr.BENCH_NAMES["IWM"] == "Russell 2000" and cr.BENCH_NAMES["SPY"] == "S&P 500"
    f = tmp_path / "p.pkl"
    f.write_bytes(pickle.dumps({"SPY": None}))
    assert cr.main(["AAA", "--prices", str(f), "--eps", str(tmp_path / "e.csv"), "--out", str(tmp_path), "--benchmark", "IWM"]) == 1
    assert "IWM is missing" in capsys.readouterr().out
    assert cr.BENCH["tag"] == "SPY"


def test_recent_break_rows_lists_a_fresh_hit_and_skips_old_ones():
    import types
    import pandas as pd
    from stockwatch import chart_reader as cr

    weeks = pd.date_range("2026-09-04", periods=14, freq="W-FRI")
    complete = pd.DataFrame({"Close": [20.0] * 13 + [22.06]}, index=weeks)
    hit = lambda day: dict(hit=pd.Timestamp(day), close_day=pd.Timestamp(day), close_px=22.0)
    fresh = dict(status="break", pivot=22.0, brk=13, htf=False, daily=hit("2026-11-30"))
    old = dict(status="break", pivot=19.85, brk=2, htf=False, daily=hit("2026-09-14"))
    reading = types.SimpleNamespace(ticker="X", complete=complete, cups=[], dbs=[], flats=[old, fresh])
    rows = cr.recent_break_rows(reading)
    assert len(rows) == 1
    assert rows[0][2] == "$22.00" and rows[0][3] == "2026-11-30" and rows[0][-2] == "in the buy zone" and rows[0][-1] == "none"


def test_attach_faulty_flags_marks_short_base_triple_and_heavy():
    import pandas as pd
    from stockwatch import chart_reader as cr

    idx = pd.date_range("2026-01-02", periods=12, freq="W-FRI")
    w = pd.DataFrame({"Close": [10.0] * 12, "High": [11.0] * 12, "Low": [9.0] * 12}, index=idx)
    db = {"a_wk": idx[0], "break_wk": None, "base_wk": 5, "third_low": True, "heavy": True}
    cr.attach_faulty_flags(w, [], [db], [])
    assert db["risk_flags"] == ["HEAVY SELLING", "SHORT BASE 5wk", "THREE BOTTOMS"]
    assert all(n.startswith("RISK") for n in db["vol_pts"])


def test_lower_half_share_flags_a_base_that_sits_low():
    import pandas as pd
    from stockwatch import chart_reader as cr

    idx = pd.date_range("2026-01-02", periods=8, freq="W-FRI")
    closes = [20, 10, 10, 10, 10, 10, 10, 20]
    w = pd.DataFrame({"Close": closes, "High": closes, "Low": closes}, index=idx)
    assert cr.lower_half_share(w, idx[0], idx[-1]) > cr.LOWER_HALF


def _supply_frame(peak_high=100.0):
    import numpy as np
    import pandas as pd

    idx = pd.date_range("2025-01-03", periods=60, freq="W-FRI")
    close = np.concatenate([np.linspace(60, peak_high, 15), np.linspace(peak_high, 60, 15), np.full(30, 62.0)])
    return pd.DataFrame({"Close": close, "High": close * 1.01, "Low": close * 0.99}, index=idx)


def test_overhead_supply_flags_an_old_peak_above_the_pivot():
    from stockwatch import chart_reader as cr

    w = _supply_frame()
    got = cr.overhead_supply(w, 70.0, w.index[40])
    assert got and got[0] == "OVERHEAD SUPPLY" and "RISK" in got[1]


def test_overhead_supply_is_silent_at_a_new_high_or_when_far_above():
    from stockwatch import chart_reader as cr

    w = _supply_frame()
    assert cr.overhead_supply(w, 120.0, w.index[40]) is None  # pivot above the old peak: no supply
    assert cr.overhead_supply(w, 40.0, w.index[40]) is None  # zone starts far above the pivot (more than 30%)


def test_overhead_supply_becomes_cleared_after_two_closes_above_the_peak():
    from stockwatch import chart_reader as cr

    w = _supply_frame()
    w.iloc[-2:, w.columns.get_loc("Close")] = 120.0
    got = cr.overhead_supply(w, 70.0, w.index[40])
    assert got[0] == "SUPPLY CLEARED" and got[1].startswith("PLUS") and got[2]["cleared"]


def test_held_steady_ignores_a_pullback_after_an_unbroken_old_base_ended():
    import pandas as pd
    from stockwatch import chart_reader as cr

    idx = pd.date_range("2024-01-05", periods=120, freq="W-FRI")
    w = pd.DataFrame({"Close": 100.0, "High": 101.0, "Low": 99.0}, index=idx)
    spans = [(idx[100], idx[110], -0.12)]  # a pullback long after the base
    assert cr.held_steady(w, spans, idx[0], idx[20]) == []
    assert cr.held_steady(w, spans, idx[0], idx[105])  # inside the base's weeks: still noted


def test_recent_break_rows_says_back_under_the_pivot_when_price_fell_back():
    import re
    from stockwatch import chart_reader as cr

    src = open(cr.__file__).read()
    assert re.search(r'"back under the pivot" if ext < 0', src)


def test_overhead_supply_picks_the_nearest_zone_above_the_pivot():
    import numpy as np
    import pandas as pd
    from stockwatch import chart_reader as cr

    idx = pd.date_range("2025-01-03", periods=70, freq="W-FRI")
    close = np.concatenate([np.linspace(50, 120, 12), np.linspace(120, 60, 12), np.linspace(60, 90, 10), np.linspace(90, 55, 10), np.full(26, 56.0)])
    w = pd.DataFrame({"Close": close, "High": close * 1.01, "Low": close * 0.99}, index=idx)
    got = cr.overhead_supply(w, 58.0, idx[50])
    assert got and got[2]["high"] < 95  # the 90 peak is nearer than the 120 peak


def test_overhead_supply_only_marks_live_patterns_and_draws_one_band():
    from stockwatch import chart_reader as cr

    w = _supply_frame()
    old = {"i": 40, "b": 45, "pivot": 70.0, "k": 41, "handle_wk": 2}
    live = {"i": 50, "b": None, "pivot": 70.0, "k": 51, "handle_wk": 2}
    cr.attach_overhead_supply(w, [old, live], [], [])
    assert "supply" not in old and live["supply"]["draw"]


def _rs_reading(ratings_now, ratings_then, rel):
    import types
    import numpy as np
    idx = pd.date_range("2025-01-03", periods=len(rel), freq="W-FRI")
    complete = pd.DataFrame({"Close": np.asarray(rel, float) * 100}, index=idx)
    spy = pd.DataFrame({"Close": np.full(len(rel), 100.0)}, index=idx)
    strength = {idx[-1]: ratings_now, idx[-11]: ratings_then}
    live = {"status": "forming", "pivot": 10.0, "start": idx[10]}
    return types.SimpleNamespace(complete=complete, spy=spy, strength=strength, cups=[], dbs=[], flats=[live]), live


def test_strength_flags_laggard_under_70_and_sign_falls():
    from stockwatch.chart_reader import attach_strength_flags, strength_sign
    r, live = _rs_reading(62, 71, [1.0] * 60)
    attach_strength_flags(r)
    assert "LAGGARD (strength 62)" in live["risk_flags"]
    assert strength_sign(r) == "-"


def test_strength_rising_is_a_plus_and_70_plus_is_not_a_laggard():
    from stockwatch.chart_reader import attach_strength_flags, strength_sign
    r, live = _rs_reading(78, 64, [1.0] * 60)
    attach_strength_flags(r)
    assert "RS rising" in live["risk_flags"]
    assert not any(f.startswith("LAGGARD") for f in live["risk_flags"])
    assert any("very strong" in n for n in live["vol_pts"])
    assert strength_sign(r) == "+"


def test_strength_unknown_is_silent_not_zero():
    from stockwatch.chart_reader import attach_strength_flags, strength_sign
    r, live = _rs_reading(None, None, [1.0] * 60)
    attach_strength_flags(r)
    assert not live.get("risk_flags")
    assert strength_sign(r) == ""


def test_rs_line_falling_flags_a_long_slide_and_a_sharp_drop():
    from stockwatch.chart_reader import rs_line_decline
    slide, _ = _rs_reading(80, 80, [1.0 - 0.005 * i for i in range(60)])
    assert "sinking" in rs_line_decline(slide)
    flat, _ = _rs_reading(80, 80, [1.0] * 60)
    assert rs_line_decline(flat) is None
    sharp, _ = _rs_reading(80, 80, [1.0] * 43 + [1.0 - 0.015 * i for i in range(17)])
    assert "sharply" in rs_line_decline(sharp)


def _corr_data(stock_closes):
    import numpy as np
    n = len(stock_closes)
    idx = pd.date_range("2026-01-02", periods=n, freq="W-FRI")
    complete = pd.DataFrame({"Close": np.asarray(stock_closes, float)}, index=idx)
    market = [100, 100, 100, 95, 90, 90, 95, 100, 105, 110][:n] + [110] * max(0, n - 10)
    return complete, pd.Series(market, index=idx, dtype=float)


def test_correction_rows_measures_stock_fall_against_market_fall():
    from stockwatch.chart_reader import correction_rows
    complete, spy = _corr_data([50, 50, 50, 45, 40, 40, 45, 50, 55, 60])
    rows = correction_rows(complete, spy)
    assert len(rows) == 1
    assert round(rows[0]["market"], 2) == -0.10
    assert round(rows[0]["stock"], 2) == -0.20
    assert round(rows[0]["ratio"], 1) == 2.0


def test_weak_in_correction_flag_over_2_5x_and_replaces_held_steady():
    from stockwatch.chart_reader import attach_correction_flags
    complete, spy = _corr_data([50, 50, 50, 42, 34, 34, 40, 46, 52, 58])
    live = {"status": "forming", "pivot": 60.0, "start": complete.index[2], "vol_pts": ["strength: held steady in the S&P 500's 10% pullback"]}
    attach_correction_flags(complete, [], [], [live], spy)
    assert "VERY WEAK IN CORRECTION" in live["risk_flags"] or "WEAK IN CORRECTION" in live["risk_flags"]
    assert not any("held steady" in n for n in live["vol_pts"])


def test_normal_fall_gives_no_flag_and_small_fall_a_plus_note():
    from stockwatch.chart_reader import attach_correction_flags
    complete, spy = _corr_data([50, 50, 50, 46, 43, 43, 47, 51, 55, 60])
    normal = {"status": "forming", "pivot": 60.0, "start": complete.index[2]}
    attach_correction_flags(complete, [], [], [normal], spy)
    assert not normal.get("risk_flags")
    complete, spy = _corr_data([50, 50, 50, 49, 48, 48, 50, 52, 55, 60])
    good = {"status": "forming", "pivot": 60.0, "start": complete.index[2]}
    attach_correction_flags(complete, [], [], [good], spy)
    assert not good.get("risk_flags")
    assert any("1.5x to 2.5x is normal" in n for n in good["vol_pts"])


def test_correction_rows_unknown_market_is_empty_not_zero():
    from stockwatch.chart_reader import correction_rows
    complete, _ = _corr_data([50] * 10)
    assert correction_rows(complete, None) == []


def test_long_flat_base_gets_a_strength_note_not_a_warning():
    import numpy as np
    from stockwatch.chart_reader import attach_volume_points
    idx = pd.date_range("2026-01-02", periods=40, freq="W-FRI")
    complete = pd.DataFrame(
        {"Open": 10.0, "High": 10.5, "Low": 9.5, "Close": 10.0, "Volume": np.full(40, 1000.0)}, index=idx
    )
    long_base = {"status": "forming", "len": 25, "dry_x": None, "start": idx[10], "end": idx[-1]}
    short_base = {"status": "forming", "len": 6, "dry_x": None, "start": idx[30], "end": idx[-1]}
    attach_volume_points(complete, [], [], [long_base, short_base], None, None)
    assert any("long base, 25 weeks" in n for n in long_base["vol_pts"])
    assert not any("long base" in n for n in short_base["vol_pts"])


def _nohandle_frame(tail):
    import numpy as np
    from stockwatch import chart_reader_patterns as P

    n0 = 60
    close = list(np.linspace(20, 50, n0))  # prior rise well over 30%
    close += list(np.linspace(50, 40, 5)) + list(np.linspace(40, 49.5, 6)) + tail
    idx = pd.date_range("2025-01-03", periods=len(close), freq="W-FRI")
    c = pd.Series(close, index=idx)
    w = pd.DataFrame({"Open": c, "High": c * 1.005, "Low": c * 0.995, "Close": c, "Volume": 1e6}, index=idx)
    w.iloc[n0 - 1, w.columns.get_loc("High")] = 50.5
    w.iloc[n0 - 1, w.columns.get_loc("Close")] = 50.0
    return P, w


def test_cup_without_handle_pivot_is_the_left_rim_high():
    P, w = _nohandle_frame([])
    found = P.cups_nohandle(w, [])
    assert found, "a cup that climbs straight back to the left rim should be read"
    c = found[0]
    assert c["nohandle"] and c["handle_wk"] == 0 and c["handle_lows"] is None
    assert abs(c["pivot"] - w.High.iloc[c["i"]]) < 1e-9
    assert not c["triggered"]


def test_cup_without_handle_skips_a_left_rim_that_already_has_a_handle():
    P, w = _nohandle_frame([])
    first = P.cups_nohandle(w, [])
    assert P.cups_nohandle(w, [dict(i=c["i"]) for c in first]) == []


def test_cup_without_handle_triggers_on_the_first_close_above_the_left_rim():
    P, w = _nohandle_frame([51.5, 52.0, 52.5])
    found = P.cups_nohandle(w, [])
    assert found and found[0]["triggered"] and found[0]["b"] is not None


def test_rising_volume_in_the_advance_gives_a_plus_note_and_flat_volume_none():
    import numpy as np
    from stockwatch.chart_reader import rising_volume_note

    idx = pd.date_range("2025-01-03", periods=30, freq="W-FRI")
    close = pd.Series(np.linspace(10, 20, 30) + np.where(np.arange(30) % 3 == 0, -0.8, 0), index=idx)
    rising = pd.DataFrame({"Close": close, "Volume": np.linspace(1e6, 3e6, 30) * np.where(close.diff() > 0, 1.3, 1.0)}, index=idx)
    flat = rising.assign(Volume=1e6)
    assert rising_volume_note(rising, 29) and "volume rose" in rising_volume_note(rising, 29)[0]
    assert rising_volume_note(flat, 29) == []
    assert rising_volume_note(flat, None) == []
