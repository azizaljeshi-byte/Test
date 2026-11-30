"""Synthetic release text only; dates anchor brief examples, not copied real filings."""
import csv
from datetime import date
import io

import pytest

from stockwatch import quarterly_eps as qe
from stockwatch import quarterly_release as qr
from test_quarterly_eps import fact, payload
from test_quarterly_release_revenue import filing, release, row


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def blocked(*args, **kwargs):
        pytest.fail("unexpected network request")
    monkeypatch.setattr(qe.sec, "_get", blocked)
    monkeypatch.setattr(qe, "_get_text", blocked)
    monkeypatch.setattr(qe.sec, "cik_for", blocked)
    monkeypatch.setattr(qe.time, "sleep", lambda n: None)


def check(text, year=2026, q=3, end="2026-09-30", filed="2026-10-23"):
    return qe.verify_release(text, date.fromisoformat(end), date.fromisoformat(filed), year, q)


@pytest.mark.parametrize("period", ["Q3 2026", "Q3 FY26", "third quarter 2026", "third quarter of fiscal 2026",
    "fiscal third quarter\nFiscal 2026", "quarter ended September 2026",
    "third quarter ended September 30, 2026",
    "for the three months ended Sept. 30, 2026", "quarter ended 30 September 2026"])
def test_new_period_forms_positive(period):
    assert check("Oct. 22, 2026\nResults for " + period) == ("2026-10-22", "verified")


@pytest.mark.parametrize("period", ["compared with Q3 2026", "Q3 2025", "Q4 2026", "Q3 2026; outlook Q4 2026",
    "quarter ended October 2026", "for the three months ended Sept. 30, 2025", "quarter ended 30 September 2025",
    "fiscal third quarter", "Q3 2026; fiscal year 2027 Q1", "comparative quarter ended September 2026"])
def test_period_negatives_are_unknown(period):
    assert check("Oct. 22, 2026\nResults " + period)[0] is None


def test_fourth_quarter_full_year_and_non_calendar_fiscal_year():
    assert check("Jan. 30, 2026\nfourth quarter and full year 2025", 2025, 4, "2025-12-31", "2026-02-01")[1] == "verified"
    assert check("May 29, 2025\nQ1 FY26", 2026, 1, "2025-05-03", "2025-05-30")[0] == "2025-05-29"
    assert check("May 29, 2025\nQ1 2025", 2026, 1, "2025-05-03", "2025-05-30")[0] is None


@pytest.mark.parametrize("dateline", ["Oct. 22, 2026", "Oct 22, 2026", "22 October 2026",
    "AUSTIN, Texas--(BUSINESS WIRE)--Oct. 22, 2026", "NEW YORK, Oct. 22, 2026 /PRNewswire/"])
def test_dateline_variants(dateline):
    assert check(dateline + "\nQ3 2026 results")[0] == "2026-10-22"


@pytest.mark.parametrize("dateline", ["Oct. 1, 2026", "Oct. 24, 2026", "quarter ended Oct. 22, 2026", "", "Copyright Oct. 22, 2026"])
def test_dateline_negatives(dateline):
    assert check(dateline + "\nQ3 2026 results")[0] is None


def document(*texts):
    return "".join(f"<DOCUMENT>\n<TYPE>EX-99.{i + 1}\n<TEXT><p>{text}</p></TEXT></DOCUMENT>" for i, text in enumerate(texts))


def test_each_exhibit_is_checked_and_two_matching_are_ambiguous():
    f = filing()
    correct = release()
    wrong = release(end="February 1, 2025")
    def attach(text):
        return qe.add_release_dates([row()], [f], 1, lambda u: text)[0]
    assert attach(document(wrong, correct))["reported_check"] == "verified"
    result = attach(document(correct, correct))
    assert result["reported_check"] == "ambiguous" and result["reported_basis"] == "none"


@pytest.mark.parametrize("text,cover,basis", [
    ("Results for the quarter ended May 3, 2025.", "2025-05-30", "filing_and_cover"),
    ("May 30, 2025\nUnsupported period format", "2025-05-30", "filing_and_cover"),
    (release("May 27, 2025", "February 1, 2025"), "2025-05-30", "none"),
    ("May 27, 2025\nUnsupported period format", "2025-05-30", "none"),
    ("No period or date", "2025-03-12", "none"),
    ("May 30, 2025\nCompared with Q1 FY26", "2025-05-30", "none"),
])
def test_metadata_proxy_is_labelled_and_contradictions_veto_it(text, cover, basis):
    f = filing(cover=cover)
    r = qe.add_release_dates([row()], [f], 1, lambda u: text)[0]
    assert r["reported"] is None
    assert r["reported_basis"] == basis
    assert r["reported_best"] == (f["filingDate"] if basis == "filing_and_cover" else None)


def test_two_filings_or_unreadable_text_never_get_proxy():
    one, two = filing(cover="2025-05-30"), filing(2, cover="2025-05-30")
    result = qe.add_release_dates([row()], [one, two], 1, lambda u: "Unsupported format")[0]
    assert result["reported_best"] is None
    empty = qe.add_release_dates([row()], [one], 1, lambda u: "")[0]
    assert empty["reported_best"] is None
    def fail(url):
        raise OSError("blocked")
    result = qe.add_release_dates([row()], [one], 1, fail)[0]
    assert result["reported_best"] is None


def test_verified_basis_never_uses_10q_date():
    f = filing(filed="2025-05-29", cover="2025-05-29")
    r = qe.add_release_dates([row()], [f], 1, lambda u: release("May 29, 2025"))[0]
    assert r["reported_best"] == "2025-05-29" != r["filed"]
    assert r["reported_basis"] == "verified"


def test_cache_all_exhibits_bounded_and_second_read_zero_requests(tmp_path):
    cache = qr.TextCache(tmp_path)
    accession = filing()["accessionNumber"]
    calls = []
    raw = document("A" * 6000, "B" * 6000)
    first = cache.texts(accession, lambda: calls.append(1) or raw)
    second = cache.texts(accession, lambda: pytest.fail("cached filing fetched again"))
    assert first == second and [len(t) for t in first] == [5000, 5000] and calls == [1]
    assert (tmp_path / (accession + ".txt")).exists()
    assert (tmp_path / (accession + ".exhibits.json")).exists()


def test_cache_refuses_path_traversal_and_corruption(tmp_path):
    cache = qr.TextCache(tmp_path)
    with pytest.raises(ValueError):
        cache.texts("../escape")
    accession = filing()["accessionNumber"]
    (tmp_path / (accession + ".exhibits.json")).write_text('{"not": "exhibits"}')
    with pytest.raises(ValueError):
        cache.texts(accession, lambda: pytest.fail("corruption must not silently refetch"))


def snapshot(cache, ticker="MRVL", texts=None, filings=None):
    filings = filings or [filing()]
    cache.submissions(ticker, {"cik": 1, "filings": filings})
    for f in filings:
        cache.texts(f["accessionNumber"], lambda: release() if texts is None else texts)


def test_reverify_offline_reports_before_after_and_only_changes_unverified(tmp_path, monkeypatch):
    out = tmp_path / "quarters.csv"
    cache = qr.TextCache(tmp_path / "text")
    f = filing(filed="2025-05-29", cover="2025-05-29")
    snapshot(cache, texts=release("May 29, 2025"), filings=[f, filing(3, "2026-11-02")])
    unresolved = row()
    unresolved["reported_check"] = "period not identified"
    qe._atomic_csv(out, qe.FIELDS, [unresolved])
    first = qe.reverify(out, cache.directory)
    assert first["before"]["verified"] == 0 and first["after"]["verified"] == 1
    assert first["after"]["usable_pct"] == 100
    original = out.read_bytes()
    qe.reverify(out, cache.directory)
    assert out.read_bytes() == original
    assert not first["cache_missing"]


def csv_row(row, fields):
    stream = io.StringIO(newline="")
    csv.writer(stream).writerow([row.get(k, "") for k in fields])
    return stream.getvalue().encode()


def test_previous_verified_fields_byte_identical_even_refresh_and_changed_facts(tmp_path):
    out = tmp_path / "quarters.csv"
    verified = row()
    verified.update(reported="2025-05-29", reported_check="verified", reported_filed="2025-05-30",
                    reported_cover="2025-05-27", note="original; punctuation, and precision", eps="1.0000")
    qe._atomic_csv(out, qe.PRE_COVERAGE_FIELDS, [verified])
    old_csv = out.read_bytes()
    before = list(csv.DictReader(out.open()))[0]
    eps = [fact("2025-02-02", "2025-05-03", 99, 2026, "Q1", "2025-05-30", "report")]
    result = qe.collect(["MRVL"], out, refresh=True, fetch=lambda u: payload(eps), cik_for=lambda t: 1,
                        fetch_text=lambda u: pytest.fail("verified release refetched"), text_cache=tmp_path / "cache")
    after = list(csv.DictReader(out.open()))[0]
    assert csv_row(before, qe.PRE_COVERAGE_FIELDS) == csv_row(after, qe.PRE_COVERAGE_FIELDS)
    assert after["reported_best"] == before["reported"] and after["reported_basis"] == "verified"
    assert out.with_name(out.name + ".pre_coverage.old").read_bytes() == old_csv
    assert result["verified_changed"] == []


def test_verified_row_not_changed_by_new_conflicting_claim():
    previous = row()
    previous.update(reported="2025-05-27", reported_filed="2025-05-30", reported_cover="2025-05-27", reported_check="verified")
    before = dict(previous)
    rows = qe.add_release_dates([row(), row(end="2025-05-02")], [filing()], 1, lambda u: release(), [previous])
    assert {k: rows[0].get(k) for k in qe.PRE_COVERAGE_FIELDS} == {k: before.get(k) for k in qe.PRE_COVERAGE_FIELDS}
    assert rows[1]["reported_check"] == "ambiguous" and rows[1]["reported_best"] is None


def test_changed_rule_only_reverifies_affected_rows_and_explain_is_read_only(tmp_path, monkeypatch, capsys):
    out = tmp_path / "quarters.csv"
    cache = qr.TextCache(tmp_path / "cache")
    snapshot(cache)
    pending = row()
    pending["reported_check"] = "no dateline"
    qe._atomic_csv(out, qe.FIELDS, [pending])
    before = out.read_bytes()
    monkeypatch.setattr(qe, "verify_release", lambda *a: (None, "period not identified"))
    qe.reverify(out, cache.directory, explain=True)
    assert out.read_bytes() == before
    printed = capsys.readouterr().out
    assert filing()["accessionNumber"] in printed and "period not identified" in printed and "SAN JOSE" in printed
    monkeypatch.setattr(qe, "verify_release", lambda *a: ("2025-05-27", "verified"))
    result = qe.reverify(out, cache.directory)
    assert result["after"]["verified"] == 1


def test_missing_snapshot_is_reported_and_never_fetched(tmp_path):
    out = tmp_path / "quarters.csv"
    qe._atomic_csv(out, qe.FIELDS, [row()])
    result = qe.reverify(out, tmp_path / "cache")
    assert result["cache_missing"] and result["after"]["usable"] == 0
    cache = qr.TextCache(tmp_path / "cache")
    cache.submissions("MRVL", {"cik": 1, "filings": [filing()]})
    result = qe.reverify(out, cache.directory)
    assert "release text" in result["cache_missing"][0]


def test_collector_cache_then_second_run_reuses_text(tmp_path):
    out = tmp_path / "quarters.csv"
    cache = tmp_path / "text"
    eps = [fact("2025-02-02", "2025-05-03", 1, 2026, "Q1", "2025-05-30", "report")]
    f = filing(cover="2025-05-30")
    def fetch(url):
        return payload(eps) if "companyfacts" in url else {"filings": {"recent": {k: [v] for k, v in f.items()}}}
    calls = []
    text = "Unrecognized period and date"  # unresolved, so the second run really retries the cached text
    qe.collect(["MRVL"], out, fetch=fetch, cik_for=lambda t: 1,
               fetch_text=lambda u: calls.append(u) or text, text_cache=cache)
    qe.collect(["MRVL"], out, fetch=fetch, cik_for=lambda t: 1,
               fetch_text=lambda u: pytest.fail("cached text fetched twice"), text_cache=cache)
    assert len(calls) == 1
    assert qr.TextCache(cache).submissions("MRVL")["cik"] == 1


def test_offline_cli_counts_and_explain(tmp_path, capsys):
    out = tmp_path / "quarters.csv"
    cache = qr.TextCache(tmp_path / "cache")
    snapshot(cache, texts="No supported period/date")
    qe._atomic_csv(out, qe.FIELDS, [row()])
    arguments = ["--out", str(out), "--text-cache", str(cache.directory)]
    assert qe.main(arguments + ["--explain", "MRVL"]) == 0
    assert "Coverage before:" in capsys.readouterr().out
    assert qe.main(arguments + ["--reverify", "--tickers", "MRVL"]) == 0
    assert "Previously verified rows changed: 0" in capsys.readouterr().out


def test_explain_includes_previously_unverified_text_even_if_new_rules_accept_it(tmp_path, capsys):
    out = tmp_path / "quarters.csv"
    cache = qr.TextCache(tmp_path / "cache")
    snapshot(cache)
    qe._atomic_csv(out, qe.PRE_COVERAGE_FIELDS, [row()])
    original = out.read_bytes()
    result = qe.reverify(out, cache.directory, explain=True)
    assert result["after"]["verified"] == 1
    assert "SAN JOSE" in capsys.readouterr().out
    assert out.read_bytes() == original
    assert not out.with_name(out.name + ".pre_coverage.old").exists()


def test_reverify_missing_csv_refuses_without_creating_output(tmp_path):
    out = tmp_path / "missing.csv"
    assert qe.main(["--reverify", "--out", str(out), "--text-cache", str(tmp_path)]) == 1
    assert not out.exists()
