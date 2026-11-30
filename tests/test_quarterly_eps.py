"""Fake companyfacts only. The committed KO/ECL reference is the acceptance oracle."""
import copy
import csv
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from stockwatch import quarterly_eps as qe

REFERENCE = Path(__file__).resolve().parents[1] / "docs/codex_briefs/05_quarterly_eps_reference.csv"


def fact(start, end, value, fy, fp, filed, accn, form="10-Q"):
    return dict(start=str(start), end=str(end), val=value, fy=fy, fp=fp, filed=filed, accn=accn, form=form)


def payload(rows, tag=qe.TAGS[0], shares=()):
    return {"facts": {"us-gaap": {
        tag: {"units": {"USD/shares": rows}},
        "WeightedAverageNumberOfDilutedSharesOutstanding": {"units": {"shares": list(shares)}}}}}


def reference_facts(ticker):
    with REFERENCE.open(newline="", encoding="utf-8") as fh:
        expected = [r for r in csv.DictReader(fh) if r["ticker"] == ticker]
    values = {(int(r["fiscal_year"]), int(r["fiscal_quarter"])): Decimal(r["eps"]) for r in expected}
    ko_ends = {2021: date(2021, 12, 24), 2022: date(2022, 12, 30), 2023: date(2023, 12, 29),
               2024: date(2024, 12, 27), 2025: date(2025, 12, 26), 2026: date(2027, 1, 1)}

    def year_end(y):
        return ko_ends[y] if ticker == "KO" else date(y, 12, 31)

    def period(y, q):
        if ticker == "KO":
            start = year_end(y - 1) + timedelta(days=1 + 91 * (q - 1))
            end = year_end(y) if q == 4 else year_end(y - 1) + timedelta(days=91 * q)
        else:
            start = date(y, (q - 1) * 3 + 1, 1)
            end = date(y, q * 3 + 1, 1) - timedelta(days=1) if q < 4 else date(y, 12, 31)
        return start, end

    rows, shares = [], []
    for r in expected:
        y, q = int(r["fiscal_year"]), int(r["fiscal_quarter"])
        if y < 2022:
            continue
        filed, accn = r["filed"], f"{ticker}-{y}-{q}"
        fp, form = (f"Q{q}", "10-Q") if q < 4 else ("FY", "10-K")
        if q < 4 or (ticker == "ECL" and y == 2022):
            for py in (y, y - 1):
                if (py, q) in values:
                    start, end = period(py, q)
                    rows.append(fact(start, end, str(values[py, q]), y, fp, filed, accn, form))
        if q in (2, 3, 4):
            for py in (y, y - 1):
                upto = 4 if q == 4 else q
                if all((py, k) in values for k in range(1, upto + 1)):
                    start, end = period(py, 1)[0], period(py, upto)[1]
                    value = sum(values[py, k] for k in range(1, upto + 1))
                    rows.append(fact(start, end, str(value), y, fp, filed, accn, form))
                    shares.append(fact(start, end, 1_000_000, y, fp, filed, accn, form))
    return payload(rows, shares=shares), expected


@pytest.mark.parametrize("ticker", ["KO", "ECL"])
def test_all_in_scope_reference_eps_dates_and_growth(ticker):
    data, expected = reference_facts(ticker)
    rows, error = qe.extract(ticker, data)
    assert error is None
    indexed = {(r["fiscal_year"], r["fiscal_quarter"]): r for r in rows}
    assert len(indexed) == 19
    for r in expected:
        if int(r["fiscal_year"]) < 2022:
            continue
        actual = indexed[int(r["fiscal_year"]), int(r["fiscal_quarter"])]
        assert actual["eps"] == Decimal(r["eps"])
        assert actual["filed"] == r["filed"]
        assert actual["yoy_pct"] == (Decimal(r["yoy_pct"]) if r["yoy_pct"] else None)
    if ticker == "KO":
        assert indexed[2024, 1]["period_end"] == "2024-03-29"
        assert indexed[2025, 1]["period_end"] == "2025-03-28"
        assert indexed[2025, 4]["eps"] == Decimal("0.53")
        assert indexed[2025, 4]["derived"]
    else:
        assert indexed[2022, 4]["eps"] == Decimal("0.93")
        assert indexed[2022, 4]["derived"] is False
        assert indexed[2025, 4]["eps"] == Decimal("1.98")
    # Reversing API row order must not alter earliest-filing selection.
    reversed_data = copy.deepcopy(data)
    for concept in reversed_data["facts"]["us-gaap"].values():
        for unit in concept["units"].values():
            unit.reverse()
    assert qe.extract(ticker, reversed_data)[0] == rows


def test_split_adjusted_comparison_uses_current_filing_not_old_saved_eps():
    rows = [
        fact("2024-01-01", "2024-03-31", 2, 2024, "Q1", "2024-05-01", "old"),
        fact("2025-01-01", "2025-03-31", 0.6, 2025, "Q1", "2025-05-01", "new"),
        fact("2024-01-01", "2024-03-31", 0.5, 2025, "Q1", "2025-05-01", "new"),
    ]
    out, _ = qe.extract("SYNTH", payload(rows))
    assert out[0]["eps"] == Decimal(2)  # original basis is kept for the historical point
    assert out[1]["eps_prior_year"] == Decimal("0.5")
    assert out[1]["yoy_pct"] == Decimal("20.0")


@pytest.mark.parametrize("prior", [0, -1, None])
def test_unknown_or_nonpositive_prior_has_no_growth(prior):
    rows = [fact("2025-01-01", "2025-03-31", 1, 2025, "Q1", "2025-05-01", "new")]
    if prior is not None:
        rows.append(fact("2024-01-01", "2024-03-31", prior, 2025, "Q1", "2025-05-01", "new"))
    out, _ = qe.extract("SYNTH", payload(rows))
    row = [r for r in out if r["fiscal_year"] == 2025][0]
    assert row["yoy_pct"] is None and "unknown" in row["note"]
    assert row["eps_prior_year"] == (Decimal(prior) if prior is not None else None)


@pytest.mark.parametrize("tag", qe.TAGS)
def test_tag_fallback_and_units(tag):
    f = fact("2025-01-01", "2025-03-31", 0, 2025, "Q1", "2025-05-01", "test")
    data = payload([f], tag=tag)
    if tag != qe.TAGS[0]:
        data["facts"]["us-gaap"][qe.TAGS[0]] = {"units": {"EUR/shares": [f]}}
    out, _ = qe.extract("SYNTH", data)
    assert out[0]["eps"] == 0 and out[0]["tag"] == tag
    assert qe.extract("NONE", {"facts": {}})[0] == []


def test_comparative_fy_fp_and_ytd_are_not_mistaken_for_quarter():
    rows = [
        fact("2025-01-01", "2025-06-30", 7, 2025, "Q2", "2025-08-01", "report"),
        fact("2025-04-01", "2025-06-30", 2, 2025, "Q2", "2025-08-01", "report"),
        fact("2024-04-01", "2024-06-30", 1, 2025, "Q2", "2025-08-01", "report"),
    ]
    out, _ = qe.extract("SYNTH", payload(rows))
    assert [(r["fiscal_year"], r["fiscal_quarter"], r["eps"]) for r in out] == [(2024, 2, 1), (2025, 2, 2)]
    assert out[-1]["yoy_pct"] == 100


def test_fiscal_year_is_not_calendar_year():
    rows = [fact("2025-11-02", "2026-01-31", 1, 2025, "FY", "2026-03-01", "fy", "10-K")]
    out, _ = qe.extract("SYNTH", payload(rows))
    assert out[0]["fiscal_year"] == 2025 and out[0]["fiscal_quarter"] == 4


def test_missing_q3_and_unreconciled_split_basis_make_q4_unknown():
    annual = fact("2025-01-01", "2025-12-31", 3.04, 2025, "FY", "2026-02-20", "annual", "10-K")
    out, _ = qe.extract("SYNTH", payload([annual]))
    assert out[0]["eps"] is None and "nine-month" in out[0]["note"]
    nine = fact("2025-01-01", "2025-09-30", 10.04, 2025, "Q3", "2025-10-23", "nine")
    out, _ = qe.extract("SYNTH", payload([annual, nine]))
    assert out[-1]["eps"] is None and "basis" in out[-1]["note"]


def test_no_future_nine_month_fact_can_rewrite_q4():
    annual = fact("2025-01-01", "2025-12-31", 3.04, 2025, "FY", "2026-02-20", "annual", "10-K")
    future = fact("2025-01-01", "2025-09-30", 2.51, 2026, "Q3", "2026-10-01", "later")
    out, _ = qe.extract("SYNTH", payload([annual, future]))
    q4 = next(r for r in out if r["fiscal_year"] == 2025 and r["fiscal_quarter"] == 4)
    assert q4["eps"] is None


def test_same_date_is_not_same_filing_and_conflicting_contexts_are_unknown():
    rows = [
        fact("2025-01-01", "2025-03-31", 1, 2025, "Q1", "2025-05-01", "current"),
        fact("2024-01-01", "2024-03-31", 0.5, 2024, "Q1", "2025-05-01", "different"),
    ]
    out, _ = qe.extract("SYNTH", payload(rows))
    assert out[-1]["eps_prior_year"] is None
    rows.append({**rows[0], "val": 1.2})
    out, _ = qe.extract("SYNTH", payload(rows))
    assert out[-1]["eps"] is None


def test_resumable_atomic_csv_refresh_and_failed_refresh_preserves_existing(tmp_path, monkeypatch):
    data, _ = reference_facts("KO")
    out = tmp_path / "quarterly_eps.csv"
    calls = []
    def fetch(url):
        calls.append(url)
        return data
    monkeypatch.setattr(qe.time, "sleep", lambda n: None)
    summary = qe.collect(["KO", "KO"], out, fetch=fetch, cik_for=lambda t: 1)
    assert summary["with_rows"] == 1 and summary["unknown"] == 0 and len(calls) == 2
    assert calls[0].endswith("CIK0000000001.json")
    before = out.read_bytes()
    # No matching releases in this fake: unresolved quarters must be retried.
    # Fully verified resume is covered in test_quarterly_release_revenue.
    again = qe.collect(["KO"], out, fetch=fetch, cik_for=lambda t: 1)
    assert again["skipped"] == 0 and again["fetched"] == 1
    assert qe.collect(["KO"], out, refresh=True, fetch=fetch, cik_for=lambda t: 1)["fetched"] == 1
    def blocked(url):
        raise RuntimeError("PRIVATE USER AGENT VALUE")
    failed = qe.collect(["KO"], out, refresh=True, fetch=blocked, cik_for=lambda t: 1)
    assert failed["unknown"] == 1 and out.read_bytes() == before
    assert "PRIVATE" not in (tmp_path / "quarterly_eps_unknown.csv").read_text()
    assert qe.collect(["KO"], out, refresh=True, fetch=fetch, cik_for=lambda t: 1)["unknown"] == 0


def test_unknown_file_no_tag_cik_and_no_zero_for_missing_data(tmp_path):
    out = tmp_path / "eps.csv"
    summary = qe.collect(["NONE", "NOCIK"], out, fetch=lambda u: {"facts": {}},
                         cik_for=lambda t: None if t == "NOCIK" else 1)
    assert summary["unknown"] == 2 and summary["with_rows"] == 0 and summary["fetched"] == 1
    with (tmp_path / "eps_unknown.csv").open(newline="") as fh:
        unknown = list(csv.DictReader(fh))
    assert {r["reason"] for r in unknown} == {"CIK unavailable", "No supported diluted-EPS tag with USD/shares facts"}
    assert out.read_text().strip() == ",".join(qe.FIELDS)


def test_interrupted_run_keeps_completed_ticker(tmp_path):
    out = tmp_path / "eps.csv"
    data, _ = reference_facts("KO")
    def fetch(url):
        if "0000000002" in url:
            raise KeyboardInterrupt
        return data
    with pytest.raises(KeyboardInterrupt):
        qe.collect(["KO", "ECL"], out, fetch=fetch, cik_for=lambda t: 1 if t == "KO" else 2)
    with out.open(newline="") as fh:
        assert {r["ticker"] for r in csv.DictReader(fh)} == {"KO"}


def test_existing_wrong_header_is_refused(tmp_path):
    out = tmp_path / "eps.csv"
    out.write_text("ticker,wrong\nKO,1\n")
    with pytest.raises(ValueError):
        qe.collect(["KO"], out, fetch=lambda u: pytest.fail("bad file must be refused"))


def test_cli_summary_and_ticker_subset(tmp_path, monkeypatch, capsys):
    data, _ = reference_facts("KO")
    monkeypatch.setattr(qe.sec, "_get", lambda url: data)
    monkeypatch.setattr(qe.sec, "cik_for", lambda ticker: 1)
    assert qe.main(["--tickers", "KO", "--out", str(tmp_path / "eps.csv"), "--text-cache", str(tmp_path / "cache")]) == 0
    text = capsys.readouterr().out
    assert "1/1 tickers with rows" in text and "Q4 derived: 4/4" in text


def test_ytd_only_period_is_preserved_with_unknown_quarterly_eps():
    rows = [fact("2025-01-01", "2025-06-30", 7, 2025, "Q2", "2025-08-01", "report")]
    out, _ = qe.extract("SYNTH", payload(rows))
    assert len(out) == 1
    assert (out[0]["fiscal_year"], out[0]["fiscal_quarter"]) == (2025, 2)
    assert out[0]["period_end"] == "2025-06-30" and out[0]["filed"] == "2025-08-01"
    assert out[0]["eps"] is None and "EPS unknown" in out[0]["note"]


@pytest.mark.parametrize("basis", ["stable", "split", "large_share_change"])
def test_cross_filing_q4_requires_reconciled_share_basis(basis):
    annual = fact("2025-01-01", "2025-12-31", 3.04, 2025, "FY", "2026-02-20", "annual", "10-K")
    nine = fact("2025-01-01", "2025-09-30", 2.51, 2025, "Q3", "2025-10-23", "nine")
    shares = [{**annual, "val": 4_000_000 if basis == "large_share_change" else 1_000_000},
              {**nine, "val": 1_000_000}]
    data = payload([annual, nine], shares=shares)
    if basis == "split":
        data["facts"]["us-gaap"]["StockSplitConversionRatio"] = {"units": {"pure": [
            {"end": "2025-12-15", "filed": "2026-02-20", "val": 4}]}}
    out, _ = qe.extract("SYNTH", data)
    q4 = next(r for r in out if r["fiscal_quarter"] == 4)
    assert q4["eps"] == (Decimal("0.53") if basis == "stable" else None)


def test_changed_eps_tag_does_not_relabel_old_comparative_as_current():
    old = fact("2024-01-01", "2024-03-31", 0.5, 2025, "Q1", "2025-05-01", "same")
    current = fact("2025-01-01", "2025-03-31", 0.6, 2025, "Q1", "2025-05-01", "same")
    data = payload([old])
    data["facts"]["us-gaap"][qe.TAGS[1]] = {"units": {"USD/shares": [old, current]}}
    out, error = qe.extract("SYNTH", data)
    assert error is None
    assert [(r["fiscal_year"], r["eps"]) for r in out] == [(2024, Decimal("0.5")), (2025, Decimal("0.6"))]
    assert out[-1]["tag"] == qe.TAGS[1] and out[-1]["yoy_pct"] == Decimal("20.0")


def test_zero_eps_overlap_cannot_hide_a_split_between_q3_and_annual():
    annual = fact("2025-01-01", "2025-12-31", 3.04, 2025, "FY", "2026-02-20", "annual", "10-K")
    nine = fact("2025-01-01", "2025-09-30", 2.51, 2025, "Q3", "2025-10-23", "nine")
    overlap_old = fact("2024-07-01", "2024-09-30", 0, 2025, "Q3", "2025-10-23", "nine")
    overlap_new = {**overlap_old, "fp": "FY", "form": "10-K", "filed": "2026-02-20", "accn": "annual"}
    shares = [{**annual, "val": 4_000_000}, {**nine, "val": 1_000_000}]
    out, _ = qe.extract("SYNTH", payload([annual, nine, overlap_old, overlap_new], shares=shares))
    q4 = next(r for r in out if r["fiscal_year"] == 2025 and r["fiscal_quarter"] == 4)
    assert q4["eps"] is None and "basis" in q4["note"]
