import numpy as np
import pandas as pd

from stockwatch import chart_reader as reader
from stockwatch.chart_reader_patterns import (
    FLAT,
    distinct,
    flat_bases,
    flat_near,
    status,
)


def weekly(base_weeks, base_volume=60, break_close=120.0):
    idx = pd.date_range("2025-01-03", periods=29 + base_weeks + 1, freq="W-FRI")
    close = list(np.linspace(50, 62, 27)) + [72.0, 86.0] + [100 + (0.4 if i % 2 else -0.4) for i in range(base_weeks)]
    close += [break_close]
    close = np.array(close, dtype=float)
    high = close + 1.5
    low = close - 1.5
    vol = np.array([100.0] * 29 + [float(base_volume)] * base_weeks + [200.0])
    return pd.DataFrame({"Open": close, "High": high, "Low": low, "Close": close, "Volume": vol}, index=idx)


def bases(w):
    out = distinct(flat_bases(w, start="2025-01-01"))
    for r in out:
        r["status"] = status(w, r)
        r["near"] = flat_near(r)
    return out


def test_book_length_flat_base_has_no_flags_and_breaks_out():
    out = bases(weekly(6))
    assert len(out) == 1
    f = out[0]
    assert f["len"] == 6 and f["status"] == "break" and f["near"] == []
    assert f["tight_wk"] >= 3 and f["dry_x"] is not None and f["dry_x"] <= 0.75


def test_short_base_is_flagged_and_long_base_is_kept_without_a_warning():
    short = bases(weekly(3))
    assert short and any("short" in n for n in short[0]["near"])
    long_ = bases(weekly(9))
    assert long_ and not any("longer than the book" in n for n in long_[0]["near"])


def test_too_deep_is_not_a_flat_base_and_volume_flag_is_not_a_filter():
    w = weekly(6)
    w.loc[w.index[32], ["Low", "Close"]] = [70, 72]  # 25% range in the middle of the base
    assert not [r for r in bases(w) if r["len"] >= 6]
    loud = bases(weekly(6, base_volume=150))
    assert loud and "volume higher than before the base" not in loud[0]["near"]


def test_notes_and_label_flags_are_plain():
    f = bases(weekly(6))[0]
    f["follows"] = "second-stage base: follows cup #1 (buy 2025-01-10)"
    text = "\n".join(reader.flat_notes(f))
    assert "6 weeks" in text and "the square-box shape" in text and "second-stage base" in text
    assert "volume dry-up in the base: yes" in text
    assert reader.flat_flags(f)[-1] == "dry-up"
    assert FLAT["book_len"] == (5, 7)


def test_pullback_from_a_higher_peak_is_not_a_flat_base():
    idx = pd.date_range("2025-01-03", periods=27 + 4 + 6 + 1, freq="W-FRI")
    close = list(np.linspace(50, 62, 27)) + [72.0, 86.0, 100.0, 120.0]
    close += [100 + (0.4 if i % 2 else -0.4) for i in range(6)] + [118.0]
    close = np.array(close, dtype=float)
    w = pd.DataFrame(
        {"Open": close, "High": close + 1.5, "Low": close - 1.5, "Close": close, "Volume": np.full(len(close), 100.0)},
        index=idx,
    )
    # the 6 sideways weeks sit about 19% under the peak of 121.5, over the 15% limit
    assert [b for b in flat_bases(w, start="2025-01-01") if b["pivot"] < 110] == []
