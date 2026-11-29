"""Offline release identity, provenance, migration and revenue acceptance tests."""
import csv
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from stockwatch import quarterly_eps as qe
from test_quarterly_eps import fact, payload


def row(end="2025-05-03", filed="2025-05-30"):
    return dict(ticker="MRVL", fiscal_year=2026, fiscal_quarter=1, period_end=end, filed=filed,
                eps=Decimal(1), eps_prior_year=Decimal(1), yoy_pct=Decimal(0), derived=False,
                tag=qe.TAGS[0], note="", **{key: None for key in qe.RELEASE_FIELDS + qe.REVENUE_FIELDS})


def filing(number=1, filed="2025-05-30", cover="2025-05-27"):
    return dict(form="8-K", items="2.02,9.01", filingDate=filed, reportDate=cover,
                accessionNumber=f"0000000001-25-{number:06d}", primaryDocument="report.htm")


def release(announced="May 27, 2025", end="May 3, 2025"):
    return f"<p>SAN JOSE, Calif., {announced}</p><p>Results for the quarter ended {end}. Revenue grew.</p>"


def attach(rows, filings, texts):
    return qe.add_release_dates(rows, filings, 1, lambda url: texts[url.split('/')[-1].removesuffix('.txt')])


def test_delayed_filing_and_earlier_multi_item_cover_date_are_metadata_only():
    f = filing(cover="2025-03-12")
    actual = attach([row()], [f], {f["accessionNumber"]: release()})[0]
    assert actual["reported"] == "2025-05-27"
    assert actual["reported_filed"] == "2025-05-30"
    assert actual["reported_cover"] == "2025-03-12"
    assert actual["reported_check"] == "verified" and "3 days" in actual["note"]


def test_marvell_early_update_is_excluded_and_future_quarter_not_attached():
    early, actual, future = filing(1, "2025-05-06"), filing(2, "2025-05-29"), filing(3, "2026-11-02")
    out = attach([row()], [early, actual, future], {actual["accessionNumber"]: release("May 29, 2025")})
    assert out[0]["reported"] == "2025-05-29"


@pytest.mark.parametrize("text", [
    release(end="February 1, 2025"),
    "May 27, 2025\nInvestor update compared with the quarter ended May 3, 2025.",
    "May 27, 2025\nThe quarter ended May 3, 2024 was the comparative period.",
    "May 27, 2025\nThe quarter ended May 3, 2025; later quarter ended August 2, 2025.",
    "May 27, 2025\nA stray May 3, 2025 date appears, with no current-quarter statement.",
])
def test_lone_unrelated_release_or_comparative_cannot_qualify(text):
    f = filing()
    out = attach([row()], [f], {f["accessionNumber"]: text})[0]
    assert out["reported"] is None and out["reported_check"] == "period not identified"


def test_missing_dateline_has_metadata_and_never_copies_filing_date():
    f = filing()
    out = attach([row()], [f], {f["accessionNumber"]: "Results for the quarter ended May 3, 2025."})[0]
    assert out["reported"] is None and out["reported_check"] == "no dateline"
    assert out["reported_filed"] == "2025-05-30"


def test_multiple_candidates_only_verified_period_selected_and_ambiguity_unknown():
    one, two = filing(1), filing(2)
    texts = {one["accessionNumber"]: release(), two["accessionNumber"]: release(end="February 1, 2025")}
    assert attach([row()], [one, two], texts)[0]["reported_check"] == "verified"
    texts[two["accessionNumber"]] = release()
    actual = attach([row()], [one, two], texts)[0]
    assert actual["reported"] is None and actual["reported_check"] == "ambiguous"
    assert attach([row()], [], {})[0]["reported_check"] == "none"


def test_one_filing_cannot_attach_to_two_period_rows():
    f = filing()
    result = attach([row(), row(end="2025-05-02")], [f], {f["accessionNumber"]: release()})
    assert all(r["reported"] is None and r["reported_check"] == "ambiguous" for r in result)


def test_submission_exhibit_is_used_instead_of_cover_and_older_pages_loaded():
    f = filing()
    recent = {key: [value] for key, value in f.items()}
    older = {**f, "accessionNumber": "0000000001-21-000002", "filingDate": "2021-12-30"}
    pages = {key: [value] for key, value in older.items()}
    calls = []
    def fetch(url):
        calls.append(url)
        return {"filings": {"recent": recent, "files": [{"name": "CIK0000000001-submissions-001.json", "filingTo": "2021-12-30"}]}} if len(calls) == 1 else pages
    assert len(qe.release_filings(1, fetch)) == 2 and len(calls) == 2
    document = "<DOCUMENT>\n<TYPE>8-K\n<TEXT>Cover March 12, 2025</TEXT></DOCUMENT><DOCUMENT>\n<TYPE>EX-99.1\n<TEXT>" + release() + "</TEXT></DOCUMENT>"
    text = qe._release_text(document)
    assert qe.verify_release(text, date(2025, 5, 3), date(2025, 5, 30)) == ("2025-05-27", "verified")
    assert "March 12" not in text


def test_revenue_uses_same_filing_comparison_units_and_negative_unknowns():
    eps = [fact("2025-01-01", "2025-03-31", 1, 2025, "Q1", "2025-05-01", "report")]
    data = payload(eps)
    rev = [fact("2025-01-01", "2025-03-31", 150_000_000, 2025, "Q1", "2025-05-01", "report"),
           fact("2024-01-01", "2024-03-31", 100_000_000, 2025, "Q1", "2025-05-01", "report")]
    data["facts"]["us-gaap"][qe.REVENUE_TAGS[0]] = {"units": {"USD": rev}}
    out, _ = qe.extract("SYNTH", data)
    assert out[-1]["revenue"] == Decimal(150_000_000)
    assert out[-1]["revenue_yoy_pct"] == Decimal("50.0")
    rev[-1]["accn"] = "different"
    out, _ = qe.extract("SYNTH", data)
    assert out[-1]["revenue_prior_year"] is None
    rev[0]["val"] = -1
    out, _ = qe.extract("SYNTH", data)
    assert out[-1]["revenue"] is None and "negative" in out[-1]["revenue_note"]
    data["facts"]["us-gaap"].pop(qe.REVENUE_TAGS[0])
    out, _ = qe.extract("SYNTH", data)
    assert out[-1]["revenue"] is None and "supported" in out[-1]["revenue_note"]


def test_all_marvell_revenue_reference_rows_q4_and_release_dates():
    reference = Path(__file__).resolve().parents[1] / "docs/codex_briefs/07_release_dates_revenue_reference.csv"
    expected = list(csv.DictReader(reference.open()))
    values = {}
    for r in expected:
        y, q = int(r["fiscal_year"]), int(r["fiscal_quarter"])
        values[y, q] = Decimal(r["revenue_musd"]) * 1_000_000
        values[y-1, q] = Decimal(r["revenue_prior_year_musd"]) * 1_000_000
    def period(y, q):
        return date(y-1, (2, 5, 8, 11)[q-1], 1), (date(y, 1, 31) if q == 4 else date(y-1, (4, 7, 10)[q-1], (30, 31, 31)[q-1]))
    facts, eps, releases, texts = [], [], [], {}
    for i, r in enumerate(expected, 1):
        y, q = int(r["fiscal_year"]), int(r["fiscal_quarter"])
        report = f"report-{i}"
        filed = r["reported"]
        for py in (y, y-1):
            start, end = period(py, q)
            form = "10-K" if q == 4 else "10-Q"
            fp = "FY" if q == 4 else f"Q{q}"
            amount = values[py, q]
            if q == 4:
                start = period(py, 1)[0]
                amount = sum(values[py, k] for k in range(1, 5))
                nine = fact(start, period(py, 3)[1], str(sum(values[py, k] for k in range(1, 4))), y, fp, filed, report, form)
                facts.append(nine)
                eps.append({**nine, "val": "1"})
            current = fact(start, end, str(amount), y, fp, filed, report, form)
            facts.append(current)
            eps.append({**current, "val": "2" if q == 4 else "1"})
        f = filing(i, filed=filed, cover=filed)
        releases.append(f)
        end_text = period(y, q)[1].strftime("%B %d, %Y")
        announced = date.fromisoformat(filed).strftime("%B %d, %Y")
        texts[f["accessionNumber"]] = release(announced, end_text)
    data = payload(eps)
    data["facts"]["us-gaap"][qe.REVENUE_TAGS[0]] = {"units": {"USD": facts}}
    actual, error = qe.extract("MRVL", data)
    assert error is None
    attach(actual, releases, texts)
    indexed = {(r["fiscal_year"], r["fiscal_quarter"]): r for r in actual}
    for r in expected:
        a = indexed[int(r["fiscal_year"]), int(r["fiscal_quarter"])]
        assert a["revenue"] == Decimal(r["revenue_musd"]) * 1_000_000
        assert a["revenue_prior_year"] == Decimal(r["revenue_prior_year_musd"]) * 1_000_000
        assert abs(a["revenue_yoy_pct"] - Decimal(r["revenue_yoy_pct"])) <= Decimal("0.1")
        assert a["reported"] == r["reported"]
        assert a["derived"] == (r["derived"] == "true")


def test_migration_backs_up_old_header_and_verified_release_is_not_refetched(tmp_path, monkeypatch):
    monkeypatch.setattr(qe.time, "sleep", lambda n: None)
    out = tmp_path / "quarterly_eps.csv"
    old = row()
    qe._atomic_csv(out, qe.BASE_FIELDS, [{k: old[k] for k in qe.BASE_FIELDS}])
    before = out.read_bytes()
    f = filing()
    eps = [fact("2025-02-02", "2025-05-03", 1, 2026, "Q1", "2025-05-30", "report")]
    calls = []
    def fetch(url):
        calls.append(url)
        if "companyfacts" in url:
            return payload(eps)
        return {"filings": {"recent": {key: [value] for key, value in f.items()}}}
    summary = qe.collect(["MRVL"], out, fetch=fetch, cik_for=lambda t: 1, fetch_text=lambda u: release())
    assert out.with_name(out.name + ".old").read_bytes() == before
    assert summary["release_checks"] == {"verified": 1}
    assert tuple(next(csv.reader(out.open()))) == qe.FIELDS
    assert len(calls) == 2
    def verified_fetch(url):
        assert "companyfacts" in url  # new quarters must still be discovered
        return payload(eps)
    again = qe.collect(["MRVL"], out, fetch=verified_fetch, cik_for=lambda t: 1,
                       fetch_text=lambda u: pytest.fail("verified release must not be fetched"))
    assert again["skipped"] == 1 and again["fetched"] == 1


def test_verified_quarter_survives_unverified_sibling_retry_without_text_fetch():
    verified = row()
    verified.update(reported="2025-05-27", reported_filed="2025-05-30", reported_cover="2025-03-12", reported_check="verified")
    f = filing()
    out = qe.add_release_dates([row(), row(end="2025-08-02", filed="2025-08-29")], [f], 1,
                               lambda u: pytest.fail("verified quarter must not read exhibit"), [verified])
    assert out[0]["reported"] == "2025-05-27" and out[1]["reported_check"] == "none"


@pytest.mark.parametrize("split", [False, True])
def test_revenue_cross_filing_q4_obeys_same_basis_checks(split):
    annual = fact("2025-01-01", "2025-12-31", 400, 2025, "FY", "2026-02-20", "annual", "10-K")
    nine = fact("2025-01-01", "2025-09-30", 300, 2025, "Q3", "2025-10-23", "nine")
    shares = [{**annual, "val": 1_000_000}, {**nine, "val": 1_000_000}]
    data = payload([annual, nine], shares=shares)
    data["facts"]["us-gaap"][qe.REVENUE_TAGS[0]] = {"units": {"USD": [annual, nine]}}
    if split:
        data["facts"]["us-gaap"]["StockSplitConversionRatio"] = {"units": {"pure": [
            {"end": "2025-12-15", "filed": "2026-02-20", "val": 4}]}}
    rows, _ = qe.extract("SYNTH", data)
    q4 = next(r for r in rows if r["fiscal_quarter"] == 4)
    assert q4["revenue"] == (None if split else Decimal(100))
    assert ("basis" if split else "derived") in q4["revenue_note"]


def test_json_and_text_requests_share_the_same_four_per_second_clock(monkeypatch):
    clock, starts = [0.0], []
    monkeypatch.setattr(qe.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(qe.time, "sleep", lambda duration: clock.__setitem__(0, clock[0] + duration))
    def fetch(url):
        starts.append(clock[0])
        return {}
    request = qe._Requests(fetch, fetch)
    for index in range(8):
        request(str(index), text=index % 2 == 0)
    assert all(b - a >= 0.25 for a, b in zip(starts, starts[1:]))


def test_rerun_discovers_new_quarter_without_redownloading_verified_release(tmp_path, monkeypatch):
    monkeypatch.setattr(qe.time, "sleep", lambda n: None)
    out = tmp_path / "quarters.csv"
    saved = row()
    saved.update(reported="2025-05-27", reported_filed="2025-05-30", reported_cover="2025-05-27", reported_check="verified")
    qe._atomic_csv(out, qe.FIELDS, [saved])
    eps = [fact("2025-02-02", "2025-05-03", 1, 2026, "Q1", "2025-05-30", "q1"),
           fact("2025-05-04", "2025-08-02", 2, 2026, "Q2", "2025-08-29", "q2")]
    first, second = filing(), filing(2, "2025-08-29", "2025-08-28")
    recent = {key: [first[key], second[key]] for key in first}
    def fetch(url):
        return payload(eps) if "companyfacts" in url else {"filings": {"recent": recent}}
    text_calls = []
    def fetch_text(url):
        text_calls.append(url)
        assert second["accessionNumber"] in url
        return release("August 28, 2025", "August 2, 2025")
    summary = qe.collect(["MRVL"], out, fetch=fetch, fetch_text=fetch_text, cik_for=lambda t: 1)
    actual = list(csv.DictReader(out.open()))
    assert len(actual) == 2 and len(text_calls) == 1
    assert [r["reported"] for r in actual] == ["2025-05-27", "2025-08-28"]
    assert summary["release_checks"] == {"verified": 2}
