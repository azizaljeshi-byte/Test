from datetime import datetime, timezone
import pickle
from types import SimpleNamespace

import pandas as pd
import pytest

from stockwatch import price_cache as pc

NOW = datetime(2026, 11, 20, 22, tzinfo=timezone.utc)
YAHOO_DOWNLOAD = pc._download


def bars(start="2026-10-01", end="2026-11-20", value=100):
    idx = pd.bdate_range(start, end, name="Date")
    return pd.DataFrame({"Open": value, "High": value + 1, "Low": value - 1,
                         "Close": value, "Volume": 1000, "Adj Close": value - 10}, index=idx, dtype=float)


class Feed:
    def __init__(self, data):
        self.data = data
        self.calls = []

    def __call__(self, names, start, end):
        self.calls.append((names, start, end))
        return pd.concat({t: self.data.get(t, bars().iloc[:0]).loc[str(start):str(end)] for t in names}, axis=1)


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def blocked(*a, **k):
        raise AssertionError("unexpected Yahoo call")
    monkeypatch.setattr(pc, "_download", blocked)
    monkeypatch.setattr(pc, "_splits", blocked)


def run(path, feed, **kwargs):
    options = dict(tickers=["KO"], now=NOW, download=feed, splits=lambda t: pd.Series(dtype=float))
    options.update(kwargs)
    return pc.update(path, **options)


def read(path):
    with path.open("rb") as stream:
        return pickle.load(stream)


def test_first_build_bulk_format_universe_and_extras(tmp_path, monkeypatch):
    monkeypatch.setattr(pc, "universe", lambda: ["KO", "BRK.B"])
    feed = Feed({t: bars() for t in ["KO", "BRK-B", "SPY", "SPCX"]})
    out = tmp_path / "price.pkl"
    result = run(out, feed, tickers=None, extra=["SPCX"])
    assert set(result["updated"]) == {"KO", "BRK-B", "SPY", "SPCX"}
    assert len(feed.calls) == 1
    assert str(feed.calls[0][1]) == "2021-11-20"
    assert str(feed.calls[0][2]) == "2026-11-21"
    for frame in read(out).values():
        assert list(frame.columns) == pc.COLUMNS
        assert frame.index.name == "Date" and frame.index.tz is None
    assert "failed=none" in result["summary"]


def test_topup_three_days_corrects_yesterday_without_duplicates(tmp_path):
    out = tmp_path / "price.pkl"
    run(out, Feed({t: bars(end="2026-11-17") for t in ["KO", "SPY"]}))
    old = read(out)["KO"]
    new = bars()
    new.loc["2026-11-17", "Close"] = 100.2  # below rebuild threshold, ordinary late correction
    feed = Feed({"KO": new, "SPY": bars()})
    result = run(out, feed)
    frame = read(out)["KO"]
    assert len(frame) == len(old) + 3
    assert frame.loc["2026-11-17", "Close"] == 100.2
    assert frame.index.is_unique
    assert str(feed.calls[0][1]) == "2026-11-10"
    assert not result["rebuilt"]


@pytest.mark.parametrize("cause", ["overlap", "event"])
def test_split_replaces_first_and_middle_outside_overlap(tmp_path, cause):
    out = tmp_path / "price.pkl"
    old = bars(start="2022-01-03", end="2026-11-17", value=200)
    run(out, Feed({"KO": old, "SPY": bars()}))
    adjusted = bars(start="2022-01-03", value=100)
    if cause == "event":
        # Simulate a split with unchanged overlap (the independent event must still rebuild).
        adjusted.loc["2026-11-10":"2026-11-17", "Close"] = 200
    feed = Feed({"KO": adjusted, "SPY": bars()})
    splits = lambda t: pd.Series([2.0], index=pd.DatetimeIndex(["2026-11-18"], tz="America/New_York")) if t == "KO" and cause == "event" else pd.Series(dtype=float)
    result = run(out, feed, splits=splits)
    frame = read(out)["KO"]
    assert "KO" in result["rebuilt"]
    assert frame.iloc[0].Close == 100
    assert frame.loc["2024-01-03", "Close"] == 100
    assert any(str(start) == "2021-11-20" and names == ("KO",) for names, start, end in feed.calls)


def test_failed_ticker_keeps_saved_history_and_names_failure(tmp_path):
    out = tmp_path / "price.pkl"
    run(out, Feed({t: bars(end="2026-11-02") for t in ["KO", "SPY"]}))
    old = read(out)["KO"]
    result = run(out, Feed({"SPY": bars()}))
    pd.testing.assert_frame_equal(read(out)["KO"], old)
    assert "KO" in result["failed"] and "KO" in result["gaps"]
    assert "newest=2026-11-20" in result["summary"]


def test_failed_split_rebuild_never_splices_scales(tmp_path):
    out = tmp_path / "price.pkl"
    run(out, Feed({t: bars(end="2026-11-17", value=200) for t in ["KO", "SPY"]}))
    old = read(out)["KO"]
    feed = Feed({"KO": bars(value=100), "SPY": bars(value=200)})

    def flaky(names, start, end):
        if names == ("KO",) and str(start) == "2021-11-20":
            raise OSError("full fetch failed")
        return feed(names, start, end)
    result = run(out, flaky)
    assert "KO" in result["failed"]
    pd.testing.assert_frame_equal(read(out)["KO"], old)


def test_partial_day_and_empty_prices_but_volume_present(tmp_path):
    out = tmp_path / "price.pkl"
    frame = bars()
    frame.loc["2026-11-18", pc.COLUMNS[:4]] = float("nan")
    frame.loc["2026-11-17", "Open"] = float("nan")
    result = run(out, Feed({"KO": frame, "SPY": bars()}), now=datetime(2026, 11, 20, 18, tzinfo=timezone.utc))
    saved = read(out)["KO"]
    assert saved.index[-1] == pd.Timestamp("2026-11-19")
    assert pd.Timestamp("2026-11-18") not in saved.index
    assert pd.isna(saved.loc["2026-11-17", "Open"])
    assert "newest=2026-11-19" in result["summary"]


@pytest.mark.parametrize("utc,expected", [("2026-07-10T19:59:00+00:00", "2026-07-09"),
    ("2026-07-10T20:00:00+00:00", "2026-07-10"), ("2026-11-20T20:59:00+00:00", "2026-11-19"),
    ("2026-11-20T21:00:00+00:00", "2026-11-20"), ("2026-11-21T23:00:00+00:00", "2026-11-21")])
def test_seasonal_cutoff(utc, expected):
    assert str(pc.completed_date(datetime.fromisoformat(utc))) == expected


def test_write_crash_leaves_previous_file_and_no_temp(tmp_path, monkeypatch):
    out = tmp_path / "price.pkl"
    run(out, Feed({t: bars() for t in ["KO", "SPY"]}))
    original = out.read_bytes()
    monkeypatch.setattr(pc.os, "replace", lambda *a: (_ for _ in ()).throw(OSError("disk failure")))
    with pytest.raises(OSError, match="disk failure"):
        run(out, Feed({t: bars() for t in ["KO", "SPY"]}))
    assert out.read_bytes() == original
    assert not list(tmp_path.glob("*.tmp"))


def test_rebuild_does_not_seed_old_values_and_all_failed_preserves_file(tmp_path):
    out = tmp_path / "price.pkl"
    out.write_bytes(b"old or incompatible pickle")
    original = out.read_bytes()
    result = run(out, Feed({}), rebuild=True)
    assert result["failed"] and out.read_bytes() == original
    run(out, Feed({"KO": bars(), "SPY": bars()}), rebuild=True)
    assert read(out)["KO"].iloc[0].Close == 100


def test_reject_incompatible_file_without_modifying_it(tmp_path):
    out = tmp_path / "price.pkl"
    pc._save(out, {"KO": bars()})  # Adj Close is incompatible
    original = out.read_bytes()
    with pytest.raises(ValueError, match="incompatible"):
        run(out, Feed({}))
    assert out.read_bytes() == original


def test_disabled_cli_does_nothing(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("STOCKWATCH_PRICE_CACHE", "0")
    out = tmp_path / "new" / "price.pkl"
    assert pc.main(["--out", str(out)]) == 0
    assert "disabled" in capsys.readouterr().out
    assert not out.parent.exists()


def test_cli_logs_summary(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("STOCKWATCH_PRICE_CACHE", raising=False)
    monkeypatch.setattr(pc, "_download", Feed({"KO": bars(), "SPY": bars()}))
    monkeypatch.setattr(pc, "_splits", lambda t: pd.Series(dtype=float))
    out = tmp_path / "price.pkl"
    assert pc.main(["--out", str(out), "--tickers", "KO"]) == 0
    summary = capsys.readouterr().out.strip()
    assert summary in out.with_suffix(".log").read_text()


def test_download_requests_unadjusted_no_internal_threads(monkeypatch):
    import sys
    calls = []
    monkeypatch.setitem(sys.modules, "yfinance", SimpleNamespace(download=lambda *a, **k: calls.append((a, k))))
    YAHOO_DOWNLOAD(["KO", "SPY"], "2026-11-01", "2026-11-21")
    assert calls[0][1]["auto_adjust"] is False
    assert calls[0][1]["threads"] is False
    assert calls[0][1]["interval"] == "1d"


def test_lock_prevents_competing_write(tmp_path):
    out = tmp_path / "price.pkl"
    with pc._locked(out):
        with pytest.raises(OSError):
            with pc._locked(out):
                pytest.fail("second writer obtained lock")


def test_gap_count_uses_exchange_holidays(tmp_path):
    out = tmp_path / "price.pkl"
    # Wed before Thanksgiving to following Thursday: six weekdays but only five sessions.
    frame = bars(start="2026-11-25", end="2026-11-25")
    result = run(out, Feed({"KO": frame, "SPY": frame}),
                 now=datetime(2026, 12, 3, 22, tzinfo=timezone.utc))
    assert "KO" not in result["gaps"]
