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
