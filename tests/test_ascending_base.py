import numpy as np
import pandas as pd

from stockwatch.chart_reader_patterns import ASC, ascending_bases, zigzag


def weekly(lows=(90.0, 93.0, 96.0), highs=(105.0, 108.0, 111.0), brk_close=None, tail=2):
    """A run-up, then three pullbacks with rising lows, then optionally a breakout week."""
    close = [60.0] * 12 + list(np.linspace(62, 100, 18))
    h0 = highs[0]
    path = [h0]
    for lo, hi in zip(lows, list(highs[1:]) + [highs[2] - 2]):
        path += [lo, (lo + hi) / 2, hi]
    series = close + [h0 * 0.99] + path
    series += [path[-1]] * tail
    if brk_close:
        series += [brk_close]
    c = np.array(series, dtype=float)
    idx = pd.date_range("2025-01-03", periods=len(c), freq="W-FRI")
    return pd.DataFrame({"Open": c, "High": c * 1.003, "Low": c * 0.997, "Close": c, "Volume": 100.0}, index=idx)


def test_three_rising_lows_make_an_ascending_base():
    out = ascending_bases(weekly(), start="2025-01-01")
    assert out and out[0]["asc"] and len(out[0]["pulls"]) == 3
    lows = [p["low"] for p in out[0]["pulls"]]
    assert lows == sorted(lows)


def test_falling_lows_are_not_ascending():
    assert ascending_bases(weekly(lows=(90.0, 88.0, 86.0)), start="2025-01-01") == []


def test_pullback_deeper_than_the_cap_is_dropped():
    assert ascending_bases(weekly(lows=(60.0, 93.0, 96.0)), start="2025-01-01") == []


def test_pullback_outside_10_to_20_is_flagged_not_rejected():
    out = ascending_bases(weekly(lows=(81.0, 93.0, 96.0)), start="2025-01-01")
    assert out and any("10% to 20%" in n for n in out[0]["near"])


def test_zigzag_finds_swings():
    H = np.array([10, 12, 11, 9, 10, 13, 14, 12], dtype=float)
    piv = zigzag(H, H - 0.1, 0.07)
    kinds = [k for _, k, _ in piv]
    assert all(a != b for a, b in zip(kinds, kinds[1:]))
    assert (1, "H", 12.0) in piv and (3, "L", 8.9) in [(i, k, round(v, 1)) for i, k, v in piv]


def test_working_numbers_are_locked():
    assert ASC["swing"] == 0.07 and ASC["cap"] == 0.25 and ASC["minlen"] == 6 and ASC["maxlen"] == 26
