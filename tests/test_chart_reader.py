"""Offline command integration, weekly completion and report/chart consistency."""

import csv
from datetime import datetime
from pathlib import Path
import pickle
import socket
from zoneinfo import ZoneInfo

import pandas as pd
import pytest

from stockwatch import chart_reader as reader

FIXTURES = (
    Path(__file__).resolve().parents[1]
    / "docs/codex_briefs/08_chart_reference/fixtures"
)
NY = ZoneInfo("America/New_York")
NOW = datetime(2026, 11, 29, 12, tzinfo=NY)


def fixture(ticker):
    frame = pd.read_csv(
        FIXTURES / f"{ticker}_weekly.csv", index_col=0, parse_dates=True
    )
    frame.index.name = "Date"
    return frame


def reading(ticker="APD"):
    # A single daily bar on each Friday reproduces the retained OHLCV weekly fixture.
    return reader.read_chart(ticker, fixture(ticker), fixture("SPY"), now=NOW)


def test_weekly_aggregation_short_and_partial_weeks():
    daily = pd.DataFrame(
        {
            "Open": [10, 12, 11, 15, 16],
            "High": [12, 14, 13, 17, 18],
            "Low": [9, 11, 10, 14, 15],
            "Close": [11, 13, 12, 16, 17],
            "Volume": [100, 200, 300, 400, 500],
        },
        index=pd.to_datetime(
            ["2026-11-23", "2026-11-24", "2026-11-27", "2026-11-30", "2026-12-01"]
        ),
    )
    weekly, last = reader.weekly_bars(daily)
    assert weekly.loc["2026-11-27"].tolist() == [10, 14, 9, 12, 600]
    assert weekly.loc["2026-12-04"].tolist() == [15, 18, 14, 17, 900]
    assert last == pd.Timestamp("2026-12-01")
    completed = reader.completed_weeks(weekly, datetime(2026, 12, 1, 18, tzinfo=NY))
    assert list(completed.index) == [pd.Timestamp("2026-11-27")]


@pytest.mark.parametrize(
    "clock,expected",
    [
        (datetime(2026, 11, 27, 15, 59, tzinfo=NY), "2026-11-20"),
        (datetime(2026, 11, 27, 16, 1, tzinfo=NY), "2026-11-27"),
        (datetime(2026, 11, 28, 12, tzinfo=NY), "2026-11-27"),
        (datetime(2026, 7, 10, 15, tzinfo=NY), "2026-07-03"),
        (datetime(2026, 7, 10, 17, tzinfo=NY), "2026-07-10"),
    ],
)
def test_completed_week_cutoff_both_seasons(clock, expected):
    week = pd.DataFrame(
        {"Close": [1, 2]},
        index=pd.date_range(
            pd.Timestamp(expected) - pd.Timedelta(days=7), periods=2, freq="W-FRI"
        ),
    )
    assert reader.completed_weeks(week, clock).index[-1] == pd.Timestamp(expected)


def test_unfinished_move_above_pivot_never_confirms_then_friday_can():
    daily = fixture("APD")
    tuesday = pd.DataFrame(
        {
            "Open": [320],
            "High": [335],
            "Low": [319],
            "Close": [330],
            "Volume": [4000000],
        },
        index=pd.to_datetime(["2026-12-01"]),
    )
    frames = pd.concat([daily, tuesday])
    r = reader.read_chart(
        "APD", frames, fixture("SPY"), now=datetime(2026, 12, 1, 18, tzinfo=NY)
    )
    cup = [c for c in r.cups if c["b"] is None][-1]
    assert cup["pivot"] == 324
    report = reader.build_report(r)
    assert "daily pivot hit: 2026-12-01 at $324.00 (current week, unfinished)" in report
    assert "weekly close above the pivot: not yet" in report
    friday = pd.DataFrame(
        {
            "Open": [330],
            "High": [334],
            "Low": [318],
            "Close": [320],
            "Volume": [1000000],
        },
        index=pd.to_datetime(["2026-12-04"]),
    )
    r = reader.read_chart(
        "APD",
        pd.concat([frames, friday]),
        fixture("SPY"),
        now=datetime(2026, 12, 4, 17, tzinfo=NY),
    )
    assert not [
        c
        for c in r.cups
        if c.get("b") is not None
        and r.complete.index[c["b"]] == pd.Timestamp("2026-12-04")
    ]
    friday.loc[:, "Close"] = 332
    r = reader.read_chart(
        "APD",
        pd.concat([frames, friday]),
        fixture("SPY"),
        now=datetime(2026, 12, 4, 17, tzinfo=NY),
    )
    buys = [
        c
        for c in r.cups
        if c.get("b") is not None
        and r.complete.index[c["b"]] == pd.Timestamp("2026-12-04")
    ]
    assert buys
    assert "BUY" in reader.cup_status(buys[-1])


@pytest.mark.parametrize("ticker", ["IEX", "PODD", "APD"])
def test_report_fixture_rows_and_forming_details(ticker):
    r = reading(ticker)
    text = reader.build_report(r)
    expected = pd.read_csv(FIXTURES.parent / "expected_cups.csv")
    for _, row in expected[expected.ticker == ticker].iterrows():
        assert row.left_rim_week in text
        assert row.bottom_week in text
        assert row.right_rim_week in text
        assert f"${row.pivot:.2f}" in text
        assert f"{row.cup_weeks} wk / {row.cup_depth_pct:.1f}%" in text
    if ticker == "APD":
        assert "| APD | $324.00 | $319.09 |" in text
        assert "9 wk / 17.5%" in text
        assert "3 wk / 8.5%" in text
        assert "37.0" in text
    else:
        assert not [c for c in r.cups if c.get("b") is None]  # any forming row is a double bottom
    for c in r.cups:
        if c.get("b") is not None:
            change = (
                r.complete.Close.iloc[-1] / r.complete.Close.iloc[c["b"]] - 1
            ) * 100
            assert f"last completed close vs buy close {change:+.1f}%" in text


def test_unknown_growth_filing_proxy_and_gaap_warning(tmp_path):
    path = tmp_path / "eps.csv"
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "ticker",
                "fiscal_year",
                "fiscal_quarter",
                "filed",
                "reported",
                "eps",
                "eps_prior_year",
            ],
        )
        writer.writeheader()
        writer.writerows(
            [
                dict(
                    ticker="APD",
                    fiscal_year=2026,
                    fiscal_quarter=1,
                    filed="2026-02-03",
                    reported="",
                    eps="-2",
                    eps_prior_year="-1",
                ),
                dict(
                    ticker="APD",
                    fiscal_year=2026,
                    fiscal_quarter=2,
                    filed="2026-05-03",
                    reported="2026-05-01",
                    eps="4",
                    eps_prior_year="1",
                ),
            ]
        )
    eps, notes = reader.load_earnings(path)
    assert not notes
    assert eps["APD"][0]["yoy"] is None
    assert eps["APD"][0]["filed"]
    r = reading()
    r.earnings = eps["APD"]
    text = reader.build_report(r)
    assert "2026-02-03 (filed)" in text
    assert "2026-05-01 |" in text
    assert "n/a" in text
    assert "one-off charges can distort this" in text


def test_chart_and_report_share_low_volume_buy_wording(tmp_path, monkeypatch):
    r = reading("IEX")
    r.cups[0]["buy_volx"] = 1.0
    report = reader.build_report(r)
    assert "BUY $234.62 (light volume 1.0x)" in report
    import matplotlib.axes

    annotations = []
    original = matplotlib.axes.Axes.annotate

    def capture(self, text, *args, **kwargs):
        annotations.append(text)
        return original(self, text, *args, **kwargs)

    monkeypatch.setattr(matplotlib.axes.Axes, "annotate", capture)
    reader.render_chart(r, tmp_path / "chart.png")
    assert any("BUY $234.62 (light volume 1.0x)" in label for label in annotations)
    assert (tmp_path / "chart.png").stat().st_size > 1000


def test_cli_offline_smoke_and_missing_ticker(tmp_path, capsys, monkeypatch):
    def blocked(*args, **kwargs):
        raise AssertionError("chart command must never reach the network")

    monkeypatch.setattr(socket.socket, "connect", blocked)
    path = tmp_path / "prices.pkl"
    with path.open("wb") as f:
        pickle.dump({"APD": fixture("APD"), "SPY": fixture("SPY")}, f)
    assert (
        reader.main(
            [
                "APD",
                "MISSING",
                "--prices",
                str(path),
                "--eps",
                str(tmp_path / "absent.csv"),
                "--out",
                str(tmp_path / "out"),
            ]
        )
        == 0
    )
    assert len(list((tmp_path / "out").glob("APD_weekly_*.png"))) == 1
    reports = list((tmp_path / "out").glob("APD_report_*.md"))
    assert "forming" in reports[0].read_text()
    output = capsys.readouterr().out
    assert "MISSING: skipped" in output
    assert "earnings file missing" in output
    assert "Forming now — all tickers" in output


def test_missing_spy_and_short_history_are_diagnosed(tmp_path, capsys):
    path = tmp_path / "prices.pkl"
    with path.open("wb") as f:
        pickle.dump({"APD": fixture("APD")}, f)
    assert (
        reader.main(
            ["APD", "--prices", str(path), "--eps", str(tmp_path / "absent.csv")]
        )
        == 1
    )
    assert "SPY is missing" in capsys.readouterr().out
    with pytest.raises(ValueError, match="under 60 completed weeks"):
        reader.read_chart("APD", fixture("APD").tail(20), fixture("SPY"), now=NOW)


def test_cup_flags_and_notes_are_information_not_a_veto():
    cup = dict(
        b=5, pivot=10.0, buy_volx=1.5, handle_lows="wedging", tight_wk=4, dry_x=0.5,
        turn_x=1.6, up_vol_wks=3, down_vol_wks=1, buy_ext=0.08,
    )
    assert reader.cup_status(cup).startswith("BUY $10.00 (strong volume 1.5x)")
    assert reader.cup_flags(cup) == ["WEDGING handle", "tight 4wk", "dry-up", "turn vol", "extended +8%"]
    notes = " | ".join(reader.cup_notes(cup, "handle fell 20% while the S&P 500 was in a 12% pullback"))
    assert "wedging handle, the book calls this high risk" in notes
    assert "tight area: yes (4 weeks" in notes and "buy zone: extended" in notes and "S&P 500 was in a 12% pullback" in notes
    quiet = dict(b=None, pivot=10.0, handle_lows=None, tight_wk=1, dry_x=None, turn_x=None, buy_ext=None)
    assert reader.cup_flags(quiet) == []
    assert "too short to judge" in " ".join(reader.cup_notes(quiet))
    assert "longest run 1 week)" in " ".join(reader.cup_notes(quiet))


def test_buy_zone_marks():
    assert reader.buy_zone(None) is None
    assert reader.buy_zone(0.05) == "in the buy zone"
    assert reader.buy_zone(0.0501) == "extended"
    assert reader.buy_zone(0.10) == "extended"
    assert reader.buy_zone(0.1001) == "too late"


def test_light_and_strong_volume_labels():
    assert reader.volume_label(1.19) == "light volume 1.2x"
    assert reader.volume_label(1.2) == "strong volume 1.2x"
    assert reader.volume_label(None) == "volume n/a"


def test_report_has_cup_notes_and_the_buy_stays():
    r = reading("IEX")
    report = reader.build_report(r)
    assert "## Cup notes" in report and "**Cup #1**" in report
    assert "BUY $234.62" in report


def test_ten_week_position_is_a_note_with_pivot_overlap():
    f = reader.ten_week_position
    assert f(110, 100, 130) == "above (+10.0%)"
    assert f(90, 100, 130) == "below (-10.0%)"
    assert f(101, 100, 130) == "right around (+1.0%)"
    assert f(98, 100, 130) == "right around (-2.0%)"
    assert f(105, 100, 101) == "same area as pivot (+5.0%)"  # average at the pivot: pivot note wins
    assert f(100, None, 130).startswith("unknown")


def test_forming_rows_carry_the_ten_week_note():
    r = reading("APD")
    rows = reader.forming_rows(r)
    assert rows and rows[-1][-2].split(" (")[0] in {"above", "below", "right around", "same area as pivot"}
    assert "vs 10-week line" in reader.build_report(r)


def test_wide_cups_are_named_saucer_in_report_and_chart(tmp_path, monkeypatch):
    r = reading("IEX")
    r.cups[0]["cup_wk"] = 41
    report = reader.build_report(r)
    assert "**Saucer #1**" in report and "| Saucer |" in report
    r.cups[0]["cup_wk"] = 39
    assert "**Cup #1**" in reader.build_report(r)
    assert reader.cup_word(dict(cup_wk=40)) == "Saucer" and reader.cup_word(dict()) == "Cup"
    import matplotlib.axes

    labels = []
    original = matplotlib.axes.Axes.annotate

    def capture(self, text, *args, **kwargs):
        labels.append(text)
        return original(self, text, *args, **kwargs)

    monkeypatch.setattr(matplotlib.axes.Axes, "annotate", capture)
    r.cups[0]["cup_wk"] = 41
    reader.render_chart(r, tmp_path / "c.png")
    assert any(label.startswith("SAUCER #1") for label in labels)


def _db(**extra):
    d = dict(
        low2_vs_low1=-1.5, c_vs_a=-8.0, handle_wk=3, handle_depth=5.0, handle_lows="wedging", dry1=0.5, dry2=0.9,
        turn_x=1.8, tight_wk=3, up_vol_wks=4, down_vol_wks=2, buy_ext=0.07, pivot=50.0, pivot_kind="handle high", near=[],
    )
    d.update(extra)
    return d


def test_double_bottom_notes_and_flags_are_information_only():
    notes = " | ".join(reader.db_notes(_db()))
    assert "pivot $50.00 (handle high)" in notes and "undercut, which the book expects" in notes
    assert "8.0% below the left peak" in notes and "handle 3 weeks, 5.0% down" in notes and "wedging" in notes
    assert "dry-up at the first low: yes" in notes and "second low: no" in notes
    assert "turn off the second low: yes" in notes and "buy zone: extended" in notes
    assert reader.db_flags(_db()) == ["handle 3wk", "WEDGING handle", "dry-up", "turn vol", "tight 3wk", "extended +7%"]
    no_undercut = " | ".join(reader.db_notes(_db(low2_vs_low1=1.2, handle_wk=0, handle_lows=None)))
    assert "no undercut" in no_undercut and "almost double bottom" in no_undercut and "no handle" in no_undercut
    assert reader.db_flags(_db(low2_vs_low1=1.2))[0] == "NO UNDERCUT"


def test_report_and_forming_rows_include_forming_double_bottoms_and_strength():
    r = reading("PODD")
    forming = [d for d in r.dbs if d.get("forming")]
    assert forming
    rows = reader.forming_rows(r)
    assert any(str(row[4]).startswith("double bottom") for row in rows)
    r.strength = {r.complete.index[-1]: 77}
    report = reader.build_report(r)
    assert "## Double bottom notes" in report and "Strength rating" in report
    assert reader.strength_at(r, r.complete.index[-1]) == "77"
    assert reader.strength_at(r, pd.Timestamp("1999-01-01")) == "unknown"
    assert any(row[-1] == "77" for row in reader.forming_rows(r))


def test_pattern_boxes_avoid_candles():
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.dates as md
    import matplotlib.pyplot as plt
    import numpy as np
    import pandas as pd

    from stockwatch import chart_reader

    idx = pd.date_range("2025-01-03", periods=30, freq="W-FRI")
    bars = pd.DataFrame({"Low": np.linspace(100, 130, 30), "High": np.linspace(110, 140, 30)}, index=idx)
    fig, ax = plt.subplots(figsize=(8, 4))
    ax.set_xlim(md.date2num(idx[0]) - 7, md.date2num(idx[-1]) + 25)
    ax.set_ylim(80, 200)
    pt = (md.date2num(idx[15]), 120)
    label = ax.annotate("BOX\\nBOX\\nBOX", pt, xytext=(0, -20), textcoords="offset points",
                        bbox={"facecolor": "white"})
    chart_reader._separate_pattern_labels(fig, ax, [label], bars)
    renderer = fig.canvas.get_renderer()
    box = label.get_bbox_patch().get_window_extent(renderer)
    lo = ax.transData.transform(np.column_stack([md.date2num(idx) - 2.5, bars.Low]))
    hi = ax.transData.transform(np.column_stack([md.date2num(idx) + 2.5, bars.High]))
    hit = (lo[:, 0] < box.x1) & (hi[:, 0] > box.x0) & (lo[:, 1] < box.y1) & (hi[:, 1] > box.y0)
    assert not hit.any()
    plt.close(fig)
