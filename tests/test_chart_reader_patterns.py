"""Owner-locked pattern fixtures and independent boundary/overlap cases."""

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from stockwatch.chart_reader_patterns import (
    BOOK,
    FLAT,
    P,
    _band,
    cups_all,
    distinct,
    find,
    flat_near,
    flat_bases,
    resolve,
    resolve_overlaps,
    status,
)

REFERENCE = Path(__file__).resolve().parents[1] / "docs/codex_briefs/08_chart_reference"


def fixture(ticker):
    return pd.read_csv(
        REFERENCE / "fixtures" / f"{ticker}_weekly.csv", index_col=0, parse_dates=True
    )


@pytest.mark.parametrize("ticker", ["IEX", "PODD", "APD", "MRVL", "T", "SNAP"])
def test_every_expected_cup_row(ticker):
    """Compare every retained result, not just selected examples/counts."""
    expected = pd.read_csv(REFERENCE / "expected_cups.csv").astype(object).fillna("")
    expected = expected[expected.ticker == ticker].to_dict("records")
    weekly = fixture(ticker)
    actual = []
    for cup in cups_all(weekly):
        day = lambda index: str(weekly.index[index].date())
        actual.append(
            dict(
                ticker=ticker,
                left_rim_week=day(cup["i"]),
                bottom_week=day(cup["j"]),
                right_rim_week=day(cup["k"]),
                buy_week=day(cup["b"]) if cup["b"] is not None else "",
                pivot=round(cup["pivot"], 2),
                cup_weeks=cup["cup_wk"],
                cup_depth_pct=round(cup["cup_depth"], 1),
                handle_weeks=cup["handle_wk"],
                handle_depth_pct=round(cup["handle_depth"], 1),
                prior_rise_pct=round(cup["up"], 1) if cup["up"] is not None else "",
                near_edge_flags="; ".join(cup["near"]),
            )
        )
    assert actual == expected


def synthetic_cup(depth=0.10, buy=True):
    """Known cup at weeks 30/36/42, followed by a two-week handle."""
    high = np.r_[
        np.linspace(51, 99, 30),
        100 - np.array([0, 1, 2, 3, 4, 5, 6, 5, 4, 3, 2, 1, 0]) / 6 * (depth * 100 - 2),
        99,
        99,
        102,
    ]
    low = high - 2
    low[43:45] = 97
    close = (high + low) / 2
    close[-1] = 101 if buy else 99
    if not buy:
        high[-1] = 99
        low[-1] = 97
    return pd.DataFrame(
        dict(Open=close, High=high, Low=low, Close=close, Volume=100.0),
        index=pd.date_range("2020-01-03", periods=len(high), freq="W-FRI"),
    )


@pytest.mark.parametrize("depth,accepted", [(0.10, True), (0.40, True), (0.45, False)])
def test_synthetic_depth_bands(depth, accepted):
    cups = cups_all(synthetic_cup(depth))
    assert bool(cups) is accepted
    if accepted:
        assert "cup depth" in cups[0]["near"]
        assert cups[0]["cup_depth"] == pytest.approx(depth * 100)


def test_weekly_close_confirms_without_volume_gate():
    forming = cups_all(synthetic_cup(buy=False))[0]
    confirmed = cups_all(synthetic_cup(buy=True))[0]
    assert forming["b"] is None and not forming["triggered"]
    assert confirmed["b"] == 45 and confirmed["triggered"]
    assert confirmed["buy_volx"] == 1.0


def test_unknown_prior_rise_is_not_rejected():
    cups = cups_all(synthetic_cup().iloc[22:])
    assert cups and cups[0]["up"] is None
    assert "prior rise unknown (too little history)" in cups[0]["near"]


def test_inclusive_locked_bands():
    assert _band(0.40, "depth") == 1
    assert _band(0.401, "depth") == 0
    assert _band(0.09, "over") == 1
    assert _band(0.20, "over") == 0
    assert BOOK["half_tol"] == 0.15 and BOOK["ma_tol"] == 0.03
    assert P == dict(
        win=3, gap=(4, 80), match=0.05, rise=0.08, decline=0.15, lookback=26, wait=12
    )
    assert FLAT == dict(
        minlen=3,
        maxlen=40,
        depth=0.15,
        rise=0.20,
        rise_near=0.15,
        prior=26,
        wait=8,
        volx=1.2,
        book_len=(5, 7), peak_back=8,
    )


def test_forming_cup_is_not_hidden_by_old_cup():
    day = pd.Timestamp("2024-01-05")
    old = dict(
        key=("cup", 0),
        kind="cup with handle",
        start=day,
        end=day + pd.Timedelta(weeks=20),
        forming=False,
    )
    forming = dict(
        key=("cup", 1),
        kind="cup with handle",
        start=day,
        end=day + pd.Timedelta(weeks=24),
        forming=True,
    )
    hidden, notes = resolve_overlaps([old, forming])
    assert ("cup", 1) not in hidden
    assert ("cup", 0) in hidden
    assert "also reads as:" in notes[("cup", 1)]


def test_cross_pattern_overlap_priority_and_threshold():
    day = pd.Timestamp("2024-01-05")
    cup = dict(
        key=("cup", 0),
        kind="cup with handle",
        start=day,
        end=day + pd.Timedelta(weeks=10),
        forming=False,
    )
    double = dict(
        key=("db", 0),
        kind="double bottom",
        start=day + pd.Timedelta(weeks=5),
        end=day + pd.Timedelta(weeks=15),
        forming=False,
    )
    hidden, notes = resolve_overlaps([double, cup])
    assert hidden == {("db", 0)}
    assert notes[("cup", 0)] == "also reads as: double bottom"
    double["start"] += pd.Timedelta(days=1)
    double["end"] += pd.Timedelta(days=1)
    assert not resolve_overlaps([double, cup])[0]


def test_resolve_is_pure_and_flat_and_double_outputs_are_consistent():
    weekly = fixture("APD")
    original = weekly.copy(deep=True)
    double, cups, flats, hidden, notes = resolve(weekly)
    assert double == find(weekly)
    assert [c for c in cups if not c.get("nohandle")] == cups_all(weekly)
    expected_flats = distinct(flat_bases(weekly))
    for row in expected_flats:
        row["status"] = status(weekly, row)
        row["near"] = flat_near(row)
    # high tight flags and ascending bases are added to the same list; this test is about the plain flat bases
    assert [f for f in flats if not f.get("htf") and not f.get("asc")] == expected_flats
    assert isinstance(hidden, set) and isinstance(notes, dict)
    pd.testing.assert_frame_equal(weekly, original)


@pytest.mark.parametrize("overshoot,accepted", [(0.09, True), (0.20, False)])
def test_synthetic_right_rim_overshoot(overshoot, accepted):
    weekly = synthetic_cup(0.20)
    weekly.iloc[42, weekly.columns.get_loc("High")] = 100 * (1 + overshoot)
    weekly.iloc[42, weekly.columns.get_loc("Close")] = 100 * (1 + overshoot) - 1
    for column in ["High", "Low", "Close", "Open"]:
        weekly.iloc[43:45, weekly.columns.get_loc(column)] += overshoot * 100
    weekly.iloc[45] = [
        100 * (1 + overshoot) + 1,
        100 * (1 + overshoot) + 2,
        100 * (1 + overshoot),
        100 * (1 + overshoot) + 1,
        100,
    ]
    cups = cups_all(weekly)
    assert bool(cups) is accepted
    if accepted:
        assert "right rim well above the left one" in cups[0]["near"]


def test_synthetic_handle_below_midpoint_near_band():
    weekly = synthetic_cup(0.20)
    weekly.iloc[43:45, weekly.columns.get_loc("Low")] = 88
    cup = cups_all(weekly)[0]
    assert "handle low under the cup mid-point" in cup["near"]


def test_synthetic_handle_five_percent_under_average_is_rejected():
    weekly = synthetic_cup(0.20)
    for index in [43, 44]:
        previous_nine = weekly.Close.iloc[index - 9 : index].sum()
        close = 0.95 * previous_nine / (10 - 0.95)
        weekly.iloc[index, weekly.columns.get_loc("Close")] = close
        weekly.iloc[index, weekly.columns.get_loc("Low")] = close - 1
    assert (weekly.Close / weekly.Close.rolling(10).mean() - 1).iloc[
        43
    ] == pytest.approx(-0.05)
    assert cups_all(weekly) == []


def test_completed_wick_above_pivot_without_confirming_close_stays_forming():
    weekly = synthetic_cup(buy=False)
    weekly.iloc[-1, weekly.columns.get_loc("High")] = 102
    cup = cups_all(weekly)[0]
    assert cup["pivot"] == 100
    assert cup["b"] is None and not cup["triggered"]
    assert cup["handle_wk"] == 2


def test_unconfirmed_wick_expires_after_retained_eight_week_wait():
    weekly = synthetic_cup(buy=False)
    weekly.iloc[-1, weekly.columns.get_loc("High")] = 102
    more = pd.DataFrame(
        dict(Open=98.0, High=99.0, Low=97.0, Close=98.0, Volume=100.0),
        index=pd.date_range(
            weekly.index[-1] + pd.Timedelta(weeks=1), periods=7, freq="W-FRI"
        ),
    )
    cups = cups_all(pd.concat([weekly, more]))
    assert not any(cup["i"] == 30 and cup["k"] == 42 for cup in cups)


def test_handle_lows_rule_from_the_book():
    from stockwatch.chart_reader_patterns import handle_lows

    assert handle_lows([210, 205, 203, 205]) == "drifting down"
    assert handle_lows([176, 177.4, 177.3]) == "wedging"  # rising
    assert handle_lows([21.3, 21.5, 21.2, 21.2]) == "wedging"  # flat inside 1%
    assert handle_lows([100, 99.0, 100]) == "wedging"  # exactly 1% under is still flat
    assert handle_lows([100, 98.9, 100]) == "drifting down"
    assert handle_lows([100, 105]) is None  # under three weeks: unknown, never a flag
    assert handle_lows([]) is None


def test_tight_run_counts_consecutive_tight_closes():
    from stockwatch.chart_reader_patterns import tight_run

    assert tight_run([100, 100.5, 101, 100.2, 110, 110.5]) == 3
    assert tight_run([100, 110, 120]) == 0
    assert tight_run([100]) == 0


def _cups_by_buy(tickers):
    seen = {}
    for ticker in tickers:
        weekly = fixture(ticker)
        for cup in cups_all(weekly):
            if cup["b"] is not None:
                seen[(ticker, str(weekly.index[cup["b"]].date()))] = cup
    return seen


def test_wedging_flag_on_the_reference_cups():
    expected = {
        ("IEX", "2024-02-02"): "drifting down",
        ("IEX", "2026-01-09"): "wedging",
        ("IEX", "2026-06-19"): "drifting down",
        ("PODD", "2024-11-08"): "drifting down",
        ("PODD", "2025-01-24"): "wedging",
        ("APD", "2024-09-27"): "drifting down",
        ("APD", "2026-04-10"): "wedging",
        ("MRVL", "2024-03-01"): "drifting down",
        ("T", "2023-01-06"): "drifting down",
        ("T", "2024-11-15"): "wedging",
        ("IEX", "2022-11-25"): None,
        ("MRVL", "2024-01-12"): None,
    }
    seen = _cups_by_buy(["IEX", "PODD", "APD", "MRVL", "T"])
    for key, value in expected.items():
        assert seen[key]["handle_lows"] == value, key


def test_volume_and_tightness_measures_on_reference_cups():
    seen = _cups_by_buy(["IEX", "PODD", "T"])
    cup = seen[("IEX", "2026-01-09")]
    assert cup["tight_wk"] == 4 and round(cup["dry_x"], 2) == 0.42
    assert (cup["up_vol_wks"], cup["down_vol_wks"]) == (7, 4)
    assert round(cup["buy_ext"] * 100, 1) == 0.9
    assert seen[("PODD", "2025-01-24")]["tight_wk"] == 7
    assert seen[("T", "2024-11-15")]["tight_wk"] == 6
    assert round(seen[("PODD", "2023-05-12")]["turn_x"], 1) == 12.0


def test_every_cup_has_the_measure_keys():
    for cup in cups_all(fixture("IEX")):
        for key in ("handle_lows", "tight_wk", "dry_x", "turn_x", "up_vol_wks", "down_vol_wks", "buy_ext"):
            assert key in cup


def test_cup_and_saucer_are_one_pattern_with_two_names():
    from stockwatch.chart_reader_patterns import cup_name

    assert cup_name(39) == "cup with handle"
    assert cup_name(40) == "saucer with handle"
    assert cup_name(75) == "saucer with handle"


def synthetic_w(points, weeks=95, volume=1000.0, low_volume_at=()):
    """A weekly frame whose closes follow straight lines between (week, price) points."""
    xs, ys = zip(*points)
    close = np.interp(np.arange(weeks), xs, ys)
    index = pd.date_range("2024-01-05", periods=weeks, freq="W-FRI")
    frame = pd.DataFrame(
        {"Open": close, "High": close + 0.5, "Low": close - 0.5, "Close": close, "Volume": volume}, index=index
    )
    for week in low_volume_at:
        frame.iloc[week, frame.columns.get_loc("Volume")] = volume * 0.4
    return frame


W_WITH_HANDLE = [(0, 60), (40, 100), (50, 80), (58, 92), (66, 77), (72, 90), (74, 87), (77, 95), (94, 110)]
W_NO_HANDLE = [(0, 60), (40, 100), (50, 80), (58, 92), (66, 77), (72, 85), (75, 96), (94, 110)]


def test_double_bottom_with_handle_pivots_on_the_handle_high():
    found = [d for d in find(synthetic_w(W_WITH_HANDLE, low_volume_at=(50, 66))) if not d["forming"]]
    d = found[0]
    assert d["pivot_kind"] == "handle high" and d["handle_wk"] >= 1
    assert d["pivot"] < d["mid"]  # the handle high sets the pivot, below the middle peak here
    assert d["low2_vs_low1"] < 0  # second low undercuts the first: the book's shakeout
    assert d["a_high"] > d["mid"] and d["c_vs_a"] < 0
    assert d["dry1"] is not None and d["dry1"] < 0.75 and d["dry2"] < 0.75
    assert d["entry"] > d["pivot"] and d["break_wk"] is not None


def test_double_bottom_without_handle_pivots_on_the_middle_peak():
    d = [d for d in find(synthetic_w(W_NO_HANDLE)) if not d["forming"]][0]
    assert d["pivot_kind"] == "middle peak" and d["handle_wk"] == 0
    assert d["pivot"] == d["mid"] and d["entry"] > d["mid"]


def test_forming_double_bottom_has_a_pivot_and_no_buy():
    w = synthetic_w(W_WITH_HANDLE, weeks=76)  # data stops before the breakout week
    rows = [d for d in find(w) if d["forming"]]
    assert rows and rows[0]["break_wk"] is None and rows[0]["entry"] is None and rows[0]["status"] == "forming"
    assert rows[0]["pivot"] >= w.Close.iloc[-1]


def test_no_undercut_is_noted_not_rejected():
    points = [(0, 60), (40, 100), (50, 80), (58, 92), (66, 81), (72, 90), (74, 87), (77, 95), (94, 110)]
    d = [d for d in find(synthetic_w(points)) if not d["forming"]][0]
    assert d["low2_vs_low1"] > 0  # second low above the first: still found, flagged by the reader


def test_long_base_is_flagged_outside_the_cup_range_never_dropped():
    points = [(0, 60), (40, 100), (50, 80), (58, 92), (125, 77), (131, 90), (133, 87), (136, 95), (150, 110)]
    found = find(synthetic_w(points, weeks=152))
    assert found and any("length" in note for note in found[0]["near"])
