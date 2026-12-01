"""Sector, industry and strength ranks: pure, offline, synthetic prices."""

import numpy as np
import pandas as pd

from stockwatch import chart_groups as g


def frame(drift, days=300, volume=1000, up_volume=None):
    close = 100 * np.cumprod(np.full(days, 1 + drift))
    f = pd.DataFrame({"Close": close, "Volume": float(volume)}, index=pd.bdate_range("2025-01-01", periods=days))
    return f


def test_strength_score_weights_latest_quarter_double():
    c = pd.Series(np.linspace(100, 200, 300))
    s = g.strength_score(c)
    last = c.iloc[-1]
    manual = 0.4 * last / c.iloc[-64] + 0.2 * last / c.iloc[-127] + 0.2 * last / c.iloc[-190] + 0.2 * last / c.iloc[-253]
    assert abs(s - manual) < 1e-9
    assert g.strength_score(c.iloc[:200]) is None  # under a year: unknown, not zero


def test_ranks_sector_industry_and_group():
    prices = {"SPY": frame(0.0005)}
    uni = {}
    for i in range(5):  # one industry of five stocks, increasing strength
        prices[f"A{i}"] = frame(0.0002 * (i + 1))
        uni[f"A{i}"] = ("Tech", "Software")
    for i in range(4):  # a weaker industry of four
        prices[f"B{i}"] = frame(0.00005 * (i + 1))
        uni[f"B{i}"] = ("Tech", "Hardware")
    prices["C0"] = frame(0.0003)
    uni["C0"] = ("Tech", "Lonely")  # one stock: group not ranked
    out = g.compute(prices, "2026-12-01", universe=uni)
    assert "SPY" not in out
    assert out["A4"]["rs"] > out["A0"]["rs"] > out["B0"]["rs"]
    assert out["A4"]["industry_rank"] == 1 and out["A4"]["industry_n"] == 5
    assert out["A4"]["sector_n"] == 10 and out["A4"]["sector_rank"] == 1
    assert out["A0"]["group_rank"] == 1 and out["B0"]["group_rank"] == 2 and out["A0"]["group_n"] == 2
    assert "group_rank" not in out["C0"]
    assert 1 <= min(r["rs"] for r in out.values()) and max(r["rs"] for r in out.values()) <= 99


def test_outside_universe_and_short_history_are_unknown():
    prices = {"SPY": frame(0.0005), "X": frame(0.001), "NEW": frame(0.001, days=100)}
    out = g.compute(prices, "2026-12-01", universe={})
    assert out["X"]["sector"] is None and "industry_rank" not in out["X"]
    assert "NEW" not in out
    lines = "\n".join(g.report_lines(out["X"]))
    assert "unknown (not in the S&P 500 universe file)" in lines
    assert "Unknown" in "\n".join(g.report_lines(None))


def test_cutoff_ignores_later_days():
    prices = {"SPY": frame(0.0005), "X": frame(0.001)}
    early = g.compute(prices, prices["X"].index[270], universe={})
    assert early["X"]["rs"] >= 1  # computed without error on a truncated history
    assert g.accumulation(frame(0.001).iloc[:10]) is None


def test_report_includes_group_block():
    from tests.test_chart_reader import reading
    from stockwatch import chart_reader as reader

    r = reading("APD")
    r.groups = dict(sector="Materials", industry="Industrial Gases", rs=88, universe=499, sector_rank=2, sector_n=24,
                    industry_rank=1, industry_n=2, ad="B")
    text = reader.build_report(r)
    assert "## Group and strength" in text and "2 of 24" in text and "not ranked" in text
    assert "## Group and strength" in reader.build_report(reading("APD"))  # unknown block, never missing


def test_strength_history_matches_compute_and_leaves_short_history_unknown():
    prices = {"SPY": frame(0.0005)}
    for i in range(6):
        prices[f"S{i}"] = frame(0.0001 * (i + 1))
    closes = g.close_matrix(prices)
    last = prices["S0"].index[-1]
    now = g.compute(prices, last, universe={})
    for ticker in ("S0", "S3", "S5"):
        assert g.strength_history(closes, ticker, [last])[last] == now[ticker]["rs"]
    early = prices["S0"].index[100]
    assert g.strength_history(closes, "S0", [early]) == {}  # under a year before that week: unknown
    assert g.strength_history(closes, "NOPE", [last]) == {}


def test_top_of_industry_and_industry_performance():
    prices = {"SPY": frame(0.0005)}
    uni = {}
    for i in range(4):
        prices[f"A{i}"] = frame(0.0002 * (i + 1))
        uni[f"A{i}"] = ("Tech", "Software")
    out = g.compute(prices, "2026-12-01", universe=uni)
    row = out["A0"]
    assert [t for t, _ in row["industry_top"]] == ["A3", "A2", "A1"]
    i13, i52 = row["industry_ret"]
    assert i13 is not None and i52 is not None and i52 > i13 > 0
    assert row["spy_ret"][0] is not None
    text = "\n".join(g.report_lines(row))
    assert "Top of industry" in text and "Industry performance" in text


def test_versus_leaders_table():
    prices = {"SPY": frame(0.0005)}
    uni = {}
    for i in range(4):
        prices[f"A{i}"] = frame(0.0002 * (i + 1))
        uni[f"A{i}"] = ("Tech", "Software")
    row = g.compute(prices, "2026-12-01", universe=uni)["A0"]
    text = "\n".join(g.report_lines(row))
    assert "## Versus the industry leaders" in text
    assert "| **This stock** |" in text and "A3 (leader)" in text and "S&P 500 |" in text
