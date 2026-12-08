import numpy as np
import pandas as pd

from stockwatch.chart_reader import HEAVY_DOWN, HEAVY_WINDOW, heavy_selling


def daily(n=120, down_x=None, up_x=None, at=-3):
    idx = pd.bdate_range("2026-06-01", periods=n)
    c = np.full(n, 100.0) + np.arange(n) * 0.1
    v = np.full(n, 1000.0)
    if down_x:
        c[at] = c[at - 1] - 2
        v[at] = 1000.0 * down_x
    if up_x:
        c[at] = c[at - 1] + 2
        v[at] = 1000.0 * up_x
    return pd.DataFrame({"Close": c, "Volume": v}, index=idx)


def test_heavy_down_day_is_flagged():
    d = daily(down_x=2.1)
    out = heavy_selling(d, d.index[60])
    assert len(out) == 1 and out[0].startswith("RISK: heavy volume on price going down: 1 day")
    assert "2.1x" in out[0]


def test_heavy_up_day_is_not_flagged():
    d = daily(up_x=2.5)
    assert heavy_selling(d, d.index[60]) == []


def test_light_down_day_is_not_flagged():
    d = daily(down_x=1.1)
    assert heavy_selling(d, d.index[60]) == []


def test_before_the_pattern_or_outside_the_window_is_not_flagged():
    d = daily(down_x=2.0, at=-3)
    assert heavy_selling(d, d.index[-1]) == []
    old = daily(down_x=2.0, at=-(HEAVY_WINDOW + 5))
    assert heavy_selling(old, old.index[60]) == []


def test_short_history_gives_nothing_and_numbers_are_locked():
    d = daily(n=30, down_x=3.0, at=-2)
    assert heavy_selling(d, d.index[0]) == []
    assert HEAVY_DOWN == 1.2 and HEAVY_WINDOW == 40


def test_three_red_days_in_a_row_on_average_volume_are_flagged():
    import numpy as np
    import pandas as pd
    from stockwatch import chart_reader as cr

    idx = pd.bdate_range("2026-01-01", periods=80)
    close = np.full(80, 100.0)
    vol = np.full(80, 1_000_000.0)
    for k, i in enumerate((70, 71, 72)):
        close[i:] = close[i - 1] - 1
        vol[i] = 1_050_000.0  # under 1.2x, over 1.0x
    d = pd.DataFrame({"Close": close, "Volume": vol}, index=idx)
    out = cr.heavy_selling(d, idx[0])
    assert out and "3 days" in out[0]
