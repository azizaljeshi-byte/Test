import pandas as pd

from stockwatch import chart_reader as cr


def weeks(close, volume):
    idx = pd.date_range("2026-01-02", periods=len(close), freq="W-FRI")
    return pd.DataFrame({"Close": close, "Volume": volume}, index=idx)


def test_dry_up_with_steady_price_is_a_strength_point():
    w = weeks([10.0] * 20, [100.0] * 20)
    pts = cr.volume_points(w, 19, 0.5, "handle")
    assert any("dried up in the handle while the price held steady" in p and "0.50x" in p for p in pts)


def test_no_dry_up_is_no_point_and_never_a_warning():
    w = weeks([10.0] * 20, [100.0] * 20)
    assert cr.volume_points(w, 19, 1.3) == []


def test_volume_up_with_price_up_before_the_breakout():
    close = [10.0] * 17 + [10.0, 10.3, 10.4]
    vol = [100.0] * 17 + [100.0, 140.0, 80.0]
    pts = cr.volume_points(weeks(close, vol), 19, None)
    assert len(pts) == 1 and "volume up with the price up just before the breakout" in pts[0] and "1.40x" in pts[0]


def test_heavy_volume_on_a_down_week_is_not_a_point():
    close = [10.0] * 17 + [10.0, 9.7, 9.8]
    vol = [100.0] * 17 + [100.0, 300.0, 80.0]
    assert cr.volume_points(weeks(close, vol), 19, None) == []


def test_volume_need_not_be_1_2x():
    close = [10.0] * 17 + [10.0, 10.2, 10.2]
    vol = [100.0] * 17 + [100.0, 101.0, 90.0]
    assert cr.volume_points(weeks(close, vol), 19, None)


def test_held_steady_in_a_market_pullback():
    w = weeks([100.0] * 10 + [99.0] * 10, [100.0] * 20)
    a, b = w.index[5], w.index[12]
    pts = cr.held_steady(w, [(a, b, -0.10)], w.index[2], w.index[19])
    assert len(pts) == 1 and "held steady in the S&P 500's 10% pullback" in pts[0] and "-1.0%" in pts[0]


def test_stock_that_fell_with_the_market_gets_no_point():
    w = weeks([100.0] * 6 + [90.0] * 14, [100.0] * 20)
    a, b = w.index[5], w.index[12]
    assert cr.held_steady(w, [(a, b, -0.10)], w.index[2], w.index[19]) == []


def test_pullback_outside_the_pattern_weeks_is_ignored():
    w = weeks([100.0] * 20, [100.0] * 20)
    assert cr.held_steady(w, [(w.index[1], w.index[3], -0.10)], w.index[8], w.index[19]) == []


def test_russell_file_gives_sector_only_groups(tmp_path):
    from stockwatch import chart_groups

    f = tmp_path / "r.csv"
    f.write_text("ticker,name,sector,price\nABC,Abc,Health Care,10\nBRK B,x,Financials,9\n")
    got = chart_groups.load_russell(f)
    assert got["ABC"] == ("Health Care", "Health Care (sector only)")
    assert chart_groups.load_russell(tmp_path / "missing.csv") == {}
