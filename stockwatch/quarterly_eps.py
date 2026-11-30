"""Quarterly diluted EPS from SEC companyfacts; standalone, resumable PC research.

python -m stockwatch.quarterly_eps --out data/quarterly_eps.csv --tickers KO,ECL

No app integration. Unknown numbers are blank in CSV, with a reason in note.
Fiscal labels belong to the filing's report period, not its comparative facts.
"""
from __future__ import annotations

import argparse
import csv
import os
import re
import shutil
import urllib.request
import tempfile
import time
from collections import Counter, defaultdict
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path

from . import sec
from . import quarterly_release as release

TAGS = ("EarningsPerShareDiluted", "EarningsPerShareBasicAndDiluted",
        "IncomeLossFromContinuingOperationsPerDilutedShare")
BASE_FIELDS = ("ticker", "fiscal_year", "fiscal_quarter", "period_end", "filed", "eps",
               "eps_prior_year", "yoy_pct", "derived", "tag", "note")
REVENUE_TAGS = ("RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues", "SalesRevenueNet")
RELEASE_FIELDS = ("reported", "reported_filed", "reported_cover", "reported_check")
REVENUE_FIELDS = ("revenue", "revenue_prior_year", "revenue_yoy_pct", "revenue_tag", "revenue_note")
PRE_COVERAGE_FIELDS = BASE_FIELDS + RELEASE_FIELDS + REVENUE_FIELDS
BEST_FIELDS = ("reported_best", "reported_basis")
FIELDS = PRE_COVERAGE_FIELDS + BEST_FIELDS
UNKNOWN_FIELDS = ("ticker", "reason")
MIN_YEAR = 2022
REQUEST_SECONDS = 0.25  # serial requests, at most four a second; sec._get retains its shared four-in-flight limit


def _number(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        n = Decimal(str(value))
        return n if n.is_finite() else None
    except InvalidOperation:
        return None


def _facts(raw):
    out = []
    for r in raw:
        try:
            start, end, filed = (date.fromisoformat(r[k]) for k in ("start", "end", "filed"))
            form = r["form"].removesuffix("/A")
            if form not in ("10-Q", "10-K") or start > end or filed < end:
                continue
            out.append({**r, "start": start, "end": end, "filed": filed, "form": form,
                        "val": _number(r.get("val")), "days": (end - start).days + 1})
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
    return out


def _filings(facts):
    groups = defaultdict(list)
    for f in facts:
        groups[f.get("accn") or (f["filed"], f["form"])].append(f)
    filings = {}
    for key, rows in groups.items():
        end = max(r["end"] for r in rows)
        own = [r for r in rows if r["end"] == end]
        anchor = max(own, key=lambda r: r["days"])
        try:
            year = int(anchor["fy"])
            q = 4 if anchor["form"] == "10-K" else int(str(anchor["fp"]).removeprefix("Q"))
            if not 1 <= q <= 4 or not 1900 <= year <= 2200:
                continue
        except (KeyError, TypeError, ValueError):
            continue
        filings[key] = {"rows": rows, "end": end, "fy": year, "q": q,
                        "filed": anchor["filed"], "accn": anchor.get("accn"), "form": anchor["form"]}
    return filings


def _label(fact, filing):
    # Date offsets are fiscal quarter offsets, independent of calendar months. 52/53-week
    # years and leap years fit the tolerance. fp/fy anchor only the CURRENT filing.
    age = (filing["end"] - fact["end"]).days
    offset = round(age / 91.3125)
    if age < 0 or abs(age - offset * 91.3125) > 20:
        return None
    index = filing["fy"] * 4 + filing["q"] - 1 - offset
    return index // 4, index % 4 + 1


def _one(rows):
    """Conflicting contexts in one filing are unknown, never arbitrary first-row wins."""
    values = {r["val"] for r in rows}
    return next(iter(values)) if len(values) == 1 else None


def _prior(rows, current, low, high):
    return [r for r in rows if low <= r["days"] <= high
            and 350 <= (current["end"] - r["end"]).days <= 385
            and 350 <= (current["start"] - r["start"]).days <= 385]


def _same_filing(a, b):
    return bool(a.get("accn")) and a.get("accn") == b.get("accn")


def _basis_safe(annual, nine, filing, earlier, payload):
    if _same_filing(annual, nine):
        return True
    # An exact overlapping EPS context with the same value attests the same basis.
    old = {(r["start"], r["end"]): r["val"] for r in earlier["rows"] if r["val"] is not None}
    overlaps = [(old[(r["start"], r["end"])], r["val"]) for r in filing["rows"]
                if (r["start"], r["end"]) in old and r["val"] is not None]
    if any(a != b for a, b in overlaps):
        return False
    # Explicit split facts dated between Q3 and the annual filing block subtraction.
    concepts = (payload.get("facts") or {}).get("us-gaap") or {}
    for name, concept in concepts.items():
        if "StockSplit" not in name:
            continue
        for unit_rows in (concept.get("units") or {}).values():
            for r in unit_rows:
                try:
                    if nine["end"] <= date.fromisoformat(r["end"]) <= annual["filed"] and date.fromisoformat(r["filed"]) <= annual["filed"]:
                        if _number(r.get("val")) not in (None, Decimal(1)):
                            return False
                except (KeyError, TypeError, ValueError):
                    continue
    if any(a != 0 for a, _ in overlaps):
        return True  # zero EPS is unchanged by a split and cannot attest a share basis
    # If EPS contexts do not overlap, require denominator evidence. A large change
    # (split, reverse split or major recapitalisation) is not guessed or normalised.
    shares = _facts((concepts.get("WeightedAverageNumberOfDilutedSharesOutstanding") or {})
                    .get("units", {}).get("shares", []))
    def denominator(source):
        return _one([r for r in shares if _same_filing(r, source) and
                     r["start"] == source["start"] and r["end"] == source["end"]])
    a, b = denominator(annual), denominator(nine)
    return a is not None and b is not None and a > 0 and b > 0 and Decimal("0.8") <= a / b <= Decimal("1.25")


def _derive(annual, filing, filings, payload):
    """Current Q4 and its comparative use matched annual/Q3 filing pairs, never a saved EPS."""
    same = [r for r in filing["rows"] if 250 <= r["days"] <= 300 and
            r["start"] == annual["start"] and 80 <= (annual["end"] - r["end"]).days <= 100]
    options = [(r, filing) for r in same]
    if not options:
        for f in filings.values():
            if f["form"] != "10-Q" or f["filed"] > annual["filed"]:
                continue
            options.extend((r, f) for r in f["rows"] if 250 <= r["days"] <= 300
                           and r["end"] == f["end"] and r["start"] == annual["start"]
                           and 80 <= (annual["end"] - r["end"]).days <= 100)
    if not options or annual["val"] is None:
        return None, None, "Q4 unknown: annual or nine-month EPS missing"
    # Prefer same-filing nine months; otherwise the last Q3 filing available by the 10-K.
    options.sort(key=lambda pair: pair[0]["filed"], reverse=True)
    nine, earlier = options[0]
    peers = [r for r, f in options if f is earlier and r["start"] == nine["start"] and r["end"] == nine["end"]]
    amount = _one(peers)
    if amount is None:
        return None, None, "Q4 unknown: conflicting or missing nine-month EPS"
    if not _basis_safe(annual, nine, filing, earlier, payload):
        return None, None, "Q4 unknown: split/share basis cannot be reconciled between Q3 and 10-K"
    value = annual["val"] - amount
    # The annual comparison must come from THIS 10-K. The nine-month comparison
    # must come from the SAME filing as the selected nine-month amount.
    py_annual = _one(_prior(filing["rows"], annual, 330, 380)) if filing["accn"] else None
    py_nine = _one(_prior(earlier["rows"], nine, 250, 300)) if earlier["accn"] else None
    prior = py_annual - py_nine if py_annual is not None and py_nine is not None else None
    note = "Q4 derived: annual EPS minus nine-month EPS"
    if not _same_filing(annual, nine):
        note += "; Q3/10-K matched using overlapping EPS or stable diluted-share denominators"
    return value, prior, note


def _row(ticker, label, source, tag, eps, prior, derived=False, note=""):
    notes = [note] if note else []
    yoy = None
    if eps is None:
        notes.append("EPS unknown: missing or conflicting filing facts")
    if prior is None:
        notes.append("Prior-year EPS unknown: same-filing comparison unavailable")
    elif prior <= 0:
        notes.append("YoY unknown: prior-year EPS is zero or negative")
    elif eps is not None:
        yoy = ((eps / prior - 1) * 100).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    return dict(zip(BASE_FIELDS, (ticker, label[0], label[1], source["end"].isoformat(),
                            source["filed"].isoformat(), eps, prior, yoy, derived, tag, "; ".join(notes))))


def _extract_metric(ticker, payload, tags=TAGS, unit="USD/shares"):
    """Pure parser. Earliest filing wins for each period; no later restatement replaces it."""
    concepts = (payload.get("facts") or {}).get("us-gaap") or {}
    result = {}
    found_tag = False
    # A company can change EPS concepts. Anchor the filing's report date across all
    # supported EPS tags, so an old-tag comparative is not mistaken for current EPS.
    all_eps = [r for tag in tags for r in _facts((concepts.get(tag) or {}).get("units", {}).get(unit, []))]
    anchors = _filings(all_eps)
    for tag in tags:
        raw = (concepts.get(tag) or {}).get("units", {}).get(unit, [])
        facts = _facts(raw)
        if not facts:
            continue
        found_tag = True
        filings = _filings(facts)
        for key, filing in filings.items():
            if key in anchors:
                filing.update({k: v for k, v in anchors[key].items() if k != "rows"})
        candidates = defaultdict(list)
        missing_contexts = []
        for filing in filings.values():
            for r in filing["rows"]:
                label = _label(r, filing)
                if label and label[0] >= MIN_YEAR and 80 <= r["days"] <= 100:
                    candidates[r["end"]].append((r, filing, label, False))
            if filing["form"] == "10-Q" and not any(80 <= r["days"] <= 100 and r["end"] == filing["end"] for r in filing["rows"]):
                own = [r for r in filing["rows"] if r["end"] == filing["end"]]
                if own:
                    missing_contexts.append((max(own, key=lambda r: r["days"]), filing))
            if filing["form"] == "10-K":
                annuals = [r for r in filing["rows"] if r["end"] == filing["end"] and 330 <= r["days"] <= 380]
                if annuals and filing["fy"] >= MIN_YEAR and not any(80 <= r["days"] <= 100 and r["end"] == filing["end"] for r in filing["rows"]):
                    candidates[filing["end"]].append((annuals[0], filing, (filing["fy"], 4), True))
        # Preserve a reported period with unknown EPS when only its YTD fact exists.
        # A genuine later three-month fact for that period still takes precedence.
        for source, filing in missing_contexts:
            if source["end"] not in candidates and filing["fy"] >= MIN_YEAR:
                candidates[source["end"]].append((source, filing, (filing["fy"], filing["q"]), False))
        for options in candidates.values():
            options.sort(key=lambda o: (o[0]["filed"], o[3], str(o[0].get("accn") or "")))
            source, filing, label, derived = options[0]
            if derived:
                same_annual = [r for r in filing["rows"] if r["start"] == source["start"] and r["end"] == source["end"] and 330 <= r["days"] <= 380]
                source = {**source, "val": _one(same_annual)}
                eps, prior, note = _derive(source, filing, filings, payload)
                # An explicit comparative quarter in the same 10-K takes precedence.
                # A comparative Q4 matches the year-earlier end and a three-month duration.
                py = [r for r in filing["rows"] if 80 <= r["days"] <= 100 and
                      350 <= (source["end"] - r["end"]).days <= 385]
                direct_prior = _one(py) if filing["accn"] else None
                if direct_prior is not None:
                    prior = direct_prior
            else:
                peers = [r for r in filing["rows"] if r["start"] == source["start"] and r["end"] == source["end"] and 80 <= r["days"] <= 100]
                eps = _one(peers)
                prior = _one(_prior(filing["rows"], source, 80, 100)) if filing["accn"] else None
                note = ""
            row = _row(ticker, label, source, tag, eps, prior, derived, note)
            previous = result.get(label)
            if previous is None or (previous["eps"] is None and row["eps"] is not None):
                result[label] = row
    if not found_tag:
        return [], "No supported diluted-EPS tag with USD/shares facts"
    if not result:
        return [], "No usable fiscal-quarter facts from 2022 onward"
    return [result[k] for k in sorted(result)], None



def extract(ticker, payload):
    """Add revenue from the same payload, retaining the EPS selection and provenance."""
    rows, reason = _extract_metric(ticker, payload)
    revenues, _ = _extract_metric(ticker, payload, REVENUE_TAGS, "USD")
    indexed = {(r["fiscal_year"], r["fiscal_quarter"], r["period_end"]): r for r in revenues}
    for row in rows:
        revenue = indexed.get((row["fiscal_year"], row["fiscal_quarter"], row["period_end"]))
        row.update({key: None for key in RELEASE_FIELDS + REVENUE_FIELDS + BEST_FIELDS})
        row["reported_check"] = "none"
        if revenue is None:
            row["revenue_note"] = "Revenue unknown: no supported USD tag or quarterly context"
            continue
        value, prior = revenue["eps"], revenue["eps_prior_year"]
        notes = revenue["note"].replace("EPS", "revenue").replace("YoY", "Revenue YoY")
        if value is not None and value < 0:
            value = None
            notes += "; Revenue unknown: negative value"
        if prior is not None and prior < 0:
            prior = None
            notes += "; Prior-year revenue unknown: negative value"
        growth = ((value / prior - 1) * 100).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP) if value is not None and prior is not None and prior > 0 else None
        if prior == 0:
            notes += "; Revenue YoY unknown: prior-year revenue is zero"
        if revenue["filed"] != row["filed"]:
            notes += "; revenue earliest filing " + revenue["filed"]
        if revenue["derived"]:
            notes += "; Revenue Q4 derived=true"
        row.update(revenue=value, revenue_prior_year=prior, revenue_yoy_pct=growth,
                   revenue_tag=revenue["tag"], revenue_note=notes)
    return rows, reason


def _release_text(document):
    """Legacy one-exhibit helper; the collector now evaluates every candidate exhibit."""
    texts = release.release_texts(document)
    if len(texts) != 1:
        raise ValueError("Multiple potential earnings exhibits")
    return texts[0]


def verify_release(text, period_end, filed, fiscal_year=None, fiscal_quarter=None):
    return release.verify(text, period_end, filed, fiscal_year, fiscal_quarter)


def _submission_rows(data):
    forms = data.get("form", [])
    keys = ("form", "items", "filingDate", "reportDate", "accessionNumber", "primaryDocument")
    return [{key: (data.get(key) or [])[i] if i < len(data.get(key) or []) else "" for key in keys}
            for i in range(len(forms))]


def release_filings(cik, request):
    sub = request(f"https://data.sec.gov/submissions/CIK{int(cik):010d}.json")
    rows = _submission_rows(sub.get("filings", {}).get("recent", {}))
    # Historical pages carry the same parallel arrays at the top level.
    oldest = min((r["filingDate"] for r in rows if r["filingDate"]), default="9999")
    pages = sorted(sub.get("filings", {}).get("files", []), key=lambda p: p.get("filingTo", ""), reverse=True)
    for page in pages:
        if oldest <= "2022-01-01":
            break
        name = page.get("name", "")
        if not re.fullmatch(r"CIK\d{10}-submissions-\d+\.json", name):
            continue
        older = _submission_rows(request("https://data.sec.gov/submissions/" + name))
        rows.extend(older)
        oldest = min(oldest, min((r["filingDate"] for r in older if r["filingDate"]), default="9999"))
    unique = {r["accessionNumber"]: r for r in rows if r["form"] == "8-K" and "2.02" in re.findall(r"\d+\.\d+", str(r["items"])) and re.fullmatch(r"\d{10}-\d{2}-\d{6}", r["accessionNumber"])}
    return list(unique.values())


def _identity(row):
    return tuple(str(row.get(k, "")) for k in ("ticker", "fiscal_year", "fiscal_quarter", "period_end"))


def _best(row):
    row["reported_best"] = row.get("reported") if row.get("reported_check") == "verified" else None
    row["reported_basis"] = "verified" if row["reported_best"] else "none"


def add_release_dates(rows, filings, cik, text_request, saved=(), text_cache=None, diagnostics=None, persist_selection=True):
    frozen = {_identity(r): r for r in saved if r.get("reported_check") == "verified"}
    texts_by_accession, claims = {}, defaultdict(list)
    protected = set()
    for row in rows:
        previous = frozen.get(_identity(row))
        if previous:
            # Keep every original field exactly as read, including EPS, revenue,
            # notes and formatting. New best/basis fields are appended separately.
            row.update({k: previous.get(k) for k in PRE_COVERAGE_FIELDS})
            protected.add(id(row))
            _best(row)
            for f in filings:
                if f["filingDate"] == previous.get("reported_filed") and (f.get("reportDate") or "") == (previous.get("reported_cover") or ""):
                    claims[f["accessionNumber"]].append(row)
            continue
        end, filed = date.fromisoformat(row["period_end"]), date.fromisoformat(row["filed"])
        candidates, in_window, evidence = [], [], {}
        row.update(reported=None, reported_filed=None, reported_cover=None, reported_check="none")
        _best(row)
        for filing in filings:
            try:
                filing_day = date.fromisoformat(filing["filingDate"])
            except (ValueError, KeyError):
                continue
            if not end + timedelta(days=7) <= filing_day <= filed:
                continue
            in_window.append(filing)
            accn = filing["accessionNumber"]
            url = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{accn.replace('-', '')}/{accn}.txt"
            if accn not in texts_by_accession:
                try:
                    texts_by_accession[accn] = (text_cache.texts(accn, (lambda: text_request(url)) if text_request else None)
                                                if text_cache else release.release_texts(text_request(url)))
                except Exception:
                    texts_by_accession[accn] = None
            texts = texts_by_accession[accn]
            evidence[accn] = texts
            if not texts:
                candidates.append((filing, None, "ambiguous", None))
                if diagnostics is not None:
                    diagnostics.append((row, filing, "cache missing or release unreadable", ""))
                continue
            for text in texts:
                announced, status = verify_release(text, end, filing_day, row["fiscal_year"], row["fiscal_quarter"])
                if diagnostics is not None:
                    diagnostics.append((row, filing, status, text))
                if status != "period not identified":
                    candidates.append((filing, announced, status, text))
        if len(candidates) == 1 and candidates[0][2] != "ambiguous":
            filing, announced, status, text = candidates[0]
            row.update(reported=announced, reported_filed=filing["filingDate"], reported_cover=filing.get("reportDate") or None, reported_check=status)
            claims[filing["accessionNumber"]].append(row)
            if text_cache and persist_selection:
                text_cache.selected(filing["accessionNumber"], text)
            if not (announced == filing.get("reportDate") == filing["filingDate"]):
                row["note"] = (row.get("note") or "") + f"; announced {announced or 'unknown'}, cover {filing.get('reportDate') or 'unknown'}, filed {filing['filingDate']}"
                if announced and announced != filing["filingDate"]:
                    days = (date.fromisoformat(filing["filingDate"]) - date.fromisoformat(announced)).days
                    row["note"] += f"; filed {days} days after the announcement"
        else:
            status = "ambiguous" if candidates else ("period not identified" if in_window else "none")
            row["reported_check"] = status
        _best(row)
        # A labelled proxy needs readable evidence and no contradictory date or
        # period. Lack of access is not evidence that a release agrees.
        if not row["reported_best"] and len(in_window) == 1 and row["reported_check"] != "ambiguous":
            f = in_window[0]
            texts = evidence.get(f["accessionNumber"])
            if texts and all(t.strip() for t in texts) and f.get("reportDate") == f["filingDate"]:
                no_conflict = all(release.period_check(t, end, row["fiscal_year"], row["fiscal_quarter"]) is not False
                                  and (release.dateline(t) is None or release.dateline(t).isoformat() == f["filingDate"])
                                  for t in texts)
                if no_conflict:
                    row.update(reported_best=f["filingDate"], reported_basis="filing_and_cover",
                               reported_filed=f["filingDate"], reported_cover=f["reportDate"])
                    claims[f["accessionNumber"]].append(row)
        if row["reported_check"] != "verified":
            note = re.sub(r";? ?Release date unknown:[^;]*", "", row.get("note") or "")
            row["note"] = note + "; Release date unknown: " + row["reported_check"]
    for claimed in claims.values():
        # One row can claim via both its identified period and proxy path.
        unique = {id(r): r for r in claimed}
        if len(unique) > 1:
            for row in unique.values():
                if id(row) in protected:
                    continue
                row.update(reported=None, reported_check="ambiguous", reported_best=None, reported_basis="none")
                row["note"] += "; Release date unknown: same 8-K claimed by multiple quarters"
    return rows


def _get_text(url):
    request = urllib.request.Request(url, headers={"User-Agent": sec._user_agent(), "Accept": "text/html,text/plain"})
    with sec._SEC_SLOTS, urllib.request.urlopen(request, timeout=30) as response:
        return response.read().decode("utf-8", errors="replace")


class _Requests:
    """One serial clock for JSON and exhibit requests, including historical pages."""
    def __init__(self, fetch, text_fetch):
        self.fetch, self.text_fetch, self.last = fetch, text_fetch, None

    def __call__(self, url, text=False):
        if self.last is not None:
            time.sleep(max(0, REQUEST_SECONDS - (time.monotonic() - self.last)))
        self.last = time.monotonic()
        return (self.text_fetch if text else self.fetch)(url)

def _read_csv(path, fields):
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        if tuple(reader.fieldnames or ()) != tuple(fields):
            raise ValueError("Existing CSV has an unexpected header; use a different output path")
        return list(reader)


def _atomic_csv(path, fields, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    name = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="", dir=path.parent, delete=False) as fh:
            name = fh.name
            writer = csv.DictWriter(fh, fieldnames=fields)
            writer.writeheader()
            for row in rows:
                writer.writerow({k: ("true" if v is True else "false" if v is False else "" if v is None else v)
                                 for k, v in row.items()})
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(name, path)
    finally:
        if name is not None and os.path.exists(name):
            os.unlink(name)


def _load_coverage_rows(path, backup=True):
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8") as stream:
        header = tuple(next(csv.reader(stream), ()))
    if header == PRE_COVERAGE_FIELDS:
        backup_path = path.with_name(path.name + ".pre_coverage.old")
        if backup and backup_path.exists() and backup_path.read_bytes() != path.read_bytes():
            raise ValueError("A different coverage migration backup exists")
        if backup and not backup_path.exists():
            shutil.copy2(path, backup_path)
        rows = _read_csv(path, PRE_COVERAGE_FIELDS)
        for row in rows:
            _best(row)
        return rows
    return _read_csv(path, FIELDS)


def coverage(rows):
    checks = Counter(r.get("reported_check") or "none" for r in rows)
    bases = Counter(("verified" if r.get("reported_check") == "verified" and r.get("reported") else r.get("reported_basis") or "none") for r in rows)
    verified = Counter(r["ticker"] for r in rows if r.get("reported_check") == "verified" and r.get("reported"))
    usable = sum(bool(r.get("reported_best") or (r.get("reported") if r.get("reported_check") == "verified" else None)) for r in rows)
    return {"rows": len(rows), "verified": sum(verified.values()), "verified_15": sum(n >= 15 for n in verified.values()),
            "checks": dict(checks), "bases": dict(bases), "usable": usable,
            "usable_pct": round(100 * usable / len(rows), 2) if rows else 0.0}


def _assert_frozen(before, after):
    current = {_identity(r): r for r in after}
    # Compare original columns, not appended provenance fields.
    changed = [r for r in before if r.get("reported_check") == "verified" and
               (_identity(r) not in current or any(r.get(k) != current[_identity(r)].get(k) for k in PRE_COVERAGE_FIELDS))]
    if changed:
        raise ValueError("Refusing to change previously verified rows")


def collect(tickers, out, refresh=False, fetch=None, cik_for=None, fetch_text=None, text_cache=None):
    """Refresh companyfacts and fill missing text snapshots; verified rows are immutable."""
    out = Path(out)
    unknown_path = out.with_name(out.stem + "_unknown.csv")
    migrated, migration_tickers = False, []
    if out.exists():
        with out.open(newline="", encoding="utf-8") as stream:
            header = tuple(next(csv.reader(stream), ()))
        if header == BASE_FIELDS:
            backup = out.with_name(out.name + ".old")
            if backup.exists() and backup.read_bytes() != out.read_bytes():
                raise ValueError("A different migration backup already exists")
            if not backup.exists():
                shutil.copy2(out, backup)
            migration_tickers = [r["ticker"] for r in _read_csv(out, BASE_FIELDS)]
            migrated = True
    rows = [] if migrated else _load_coverage_rows(out)
    original = [dict(r) for r in rows]
    unknown = {r["ticker"]: r["reason"] for r in _read_csv(unknown_path, UNKNOWN_FIELDS)}
    tickers = list(dict.fromkeys(sec._norm(t) for t in list(tickers) + migration_tickers))
    before = coverage([r for r in rows if r["ticker"] in tickers])
    cache = release.TextCache(text_cache) if text_cache is not None else None
    fetch = fetch or sec._get
    cik_for = cik_for or sec.cik_for
    fetched = skipped = 0
    request = _Requests(fetch, fetch_text or _get_text)
    for ticker in tickers:
        if not re.fullmatch(r"[A-Z][A-Z0-9-]{0,9}", ticker):
            unknown[ticker] = "Invalid ticker"
            continue
        saved = [r for r in rows if r["ticker"] == ticker]
        reason, new = None, []
        try:
            cik = cik_for(ticker)
            if not cik:
                reason = "CIK unavailable"
            else:
                fetched += 1
                payload = request(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{int(cik):010d}.json")
                new, reason = extract(ticker, payload)
                if new:
                    # Keep verified history even if a later provider payload drops it.
                    present = {_identity(r) for r in new}
                    new.extend(dict(r) for r in saved if r.get("reported_check") == "verified" and _identity(r) not in present)
                    try:
                        verified = {_identity(r) for r in saved if r.get("reported_check") == "verified"}
                        if all(_identity(r) in verified for r in new):
                            skipped += 1
                            filings = []
                        else:
                            filings = release_filings(cik, request)
                            if cache:
                                cache.submissions(ticker, {"cik": int(cik), "filings": filings})
                        add_release_dates(new, filings, cik, lambda url: request(url, text=True), saved, cache)
                    except Exception:
                        locked = {_identity(r): r for r in saved if r.get("reported_check") == "verified"}
                        for row in new:
                            old = locked.get(_identity(row))
                            if old:
                                row.update({k: old.get(k) for k in PRE_COVERAGE_FIELDS})
                                _best(row)
                            else:
                                row["note"] = (row.get("note") or "") + "; Release date unknown: SEC submissions request failed"
        except Exception as exc:
            code = getattr(exc, "code", None)
            reason = f"SEC request failed (HTTP {code})" if isinstance(code, int) else "SEC request or companyfacts parsing failed"
        if new:
            rows = [r for r in rows if r["ticker"] != ticker] + new
            unknown.pop(ticker, None)
        else:
            unknown[ticker] = reason or "No quarterly EPS rows"
        rows.sort(key=lambda r: (r["ticker"], int(r["fiscal_year"]), int(r["fiscal_quarter"])))
        _assert_frozen(original, rows)
        _atomic_csv(out, FIELDS, rows)
        _atomic_csv(unknown_path, UNKNOWN_FIELDS, [{"ticker": t, "reason": unknown[t]} for t in sorted(unknown)])
        print(f"{ticker}: {len(new)} quarters" if new else f"{ticker}: unknown ({unknown[ticker]})")
    _assert_frozen(original, rows)
    _atomic_csv(out, FIELDS, rows)
    _atomic_csv(unknown_path, UNKNOWN_FIELDS, [{"ticker": t, "reason": unknown[t]} for t in sorted(unknown)])
    selected = [r for r in rows if r["ticker"] in tickers]
    q4 = [r for r in selected if int(r["fiscal_quarter"]) == 4 and _number(r["eps"]) is not None]
    derived = sum(str(r["derived"]).lower() == "true" for r in q4)
    after = coverage(selected)
    return {"requested": len(tickers), "with_rows": len({r["ticker"] for r in selected}),
            "unknown": sum(t in unknown for t in tickers), "fetched": fetched, "skipped": skipped,
            "q4_known": len(q4), "q4_derived": derived,
            "release_checks": after["checks"], "reported_15": after["verified_15"],
            "before": before, "after": after, "verified_changed": [],
            "top_reasons": Counter(unknown[t] for t in tickers if t in unknown).most_common(5)}


def reverify(out, text_cache, tickers=None, explain=False):
    """Strictly offline. Missing snapshots are reported, never fetched."""
    out = Path(out)
    rows = _load_coverage_rows(out, backup=not explain)
    if not out.exists():
        raise ValueError("Saved quarterly CSV is required")
    original = [dict(r) for r in rows]
    names = set(sec._norm(t) for t in tickers) if tickers is not None else {r["ticker"] for r in rows}
    selected = [r for r in rows if r["ticker"] in names]
    before = coverage(selected)
    cache = release.TextCache(text_cache)
    missing, diagnostics = [], []
    for ticker in sorted(names):
        current = [r for r in selected if r["ticker"] == ticker]
        if not current:
            missing.append(ticker + ": no saved quarterly rows")
            continue
        if all(r.get("reported_check") == "verified" for r in current):
            for row in current:
                _best(row)
            continue
        try:
            snapshot = cache.submissions(ticker)
            add_release_dates(current, snapshot["filings"], snapshot["cik"], None, original, cache, diagnostics, persist_selection=not explain)
        except (OSError, ValueError, KeyError, TypeError):
            missing.append(ticker + ": submissions snapshot missing or invalid")
    missing.extend(sorted({f"{r['ticker']}: {f['accessionNumber']} release text missing or invalid"
                           for r, f, status, _ in diagnostics if status == "cache missing or release unreadable"}))
    _assert_frozen(original, rows)
    if explain:
        unresolved_before = {_identity(r) for r in original if r.get("reported_check") != "verified"}
        for row, filing, status, text in diagnostics:
            if _identity(row) not in unresolved_before:
                continue
            print(f"{row['ticker']} FY{row['fiscal_year']} Q{row['fiscal_quarter']} period {row['period_end']}: {filing['accessionNumber']}: candidate {status}; row {row.get('reported_check') or 'none'}")
            print("\n".join(text.splitlines()[:12]) if text else "  (no readable cached release)")
        for row in selected:
            if row.get("reported_check") != "verified" and not any(d[0] is row for d in diagnostics):
                print(f"{row['ticker']} FY{row['fiscal_year']} Q{row['fiscal_quarter']}: no cached candidate; {row.get('reported_check') or 'none'}")
        for reason in missing:
            print(reason)
    else:
        _atomic_csv(out, FIELDS, rows)
    return {"before": before, "after": coverage(selected), "verified_changed": [], "cache_missing": missing,
            "remaining_reasons": dict(Counter(r.get("reported_check") or "none" for r in selected if r.get("reported_check") != "verified"))}


def _print_coverage(summary):
    import json
    print("Coverage before: " + json.dumps(summary["before"], sort_keys=True))
    print("Coverage after: " + json.dumps(summary["after"], sort_keys=True))
    print("Previously verified rows changed: 0 (original fields preserved)")
    if summary["after"]["usable_pct"] < 85:
        print("Below 85% target; remaining reasons: " + json.dumps(summary.get("remaining_reasons", summary["after"]["checks"]), sort_keys=True))
    for reason in summary.get("cache_missing", []):
        print("Cache missing: " + reason)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Save quarterly diluted EPS from SEC filings (standalone PC job)")
    parser.add_argument("--out", type=Path, default=Path("data/quarterly_eps.csv"))
    parser.add_argument("--tickers", help="Comma-separated subset of tickers; default is the bundled S&P 500")
    parser.add_argument("--refresh", action="store_true", help="Refresh facts/unresolved dates; previously verified rows remain locked")
    parser.add_argument("--text-cache", type=Path, default=Path("data/release_text_cache"))
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--reverify", action="store_true", help="Recheck saved text/submissions strictly offline")
    mode.add_argument("--explain", metavar="TICKERS", help="Explain unresolved cached releases, comma-separated tickers; offline")
    args = parser.parse_args(argv)
    if args.reverify or args.explain is not None:
        if args.refresh:
            parser.error("--refresh is only for the network collector")
        names = args.explain if args.explain is not None else args.tickers
        try:
            summary = reverify(args.out, args.text_cache,
                               [t.strip() for t in names.split(",") if t.strip()] if names is not None else None,
                               explain=args.explain is not None)
        except (OSError, ValueError):
            print("Cannot read saved quarterly CSV/cache; run the normal collector to populate it first.")
            return 1
        _print_coverage(summary)
        return 1 if summary["cache_missing"] else 0
    if args.tickers is None:
        from .rising import universe
        tickers = universe()
    else:
        tickers = [t.strip() for t in args.tickers.split(",") if t.strip()]
    if not tickers:
        parser.error("No tickers selected")
    try:
        summary = collect(tickers, args.out, args.refresh, text_cache=args.text_cache)
    except (OSError, ValueError):
        print("Cannot read or save the CSV; check its header, permissions and whether another program has it open.")
        return 1
    print(f"{summary['with_rows']}/{summary['requested']} tickers with rows; {summary['unknown']} in unknown file; "
          f"{summary['fetched']} fetched, {summary['skipped']} skipped; "
          f"Q4 derived: {summary['q4_derived']}/{summary['q4_known']} known Q4 rows.")
    print(f"Release checks: {summary['release_checks']}; {summary['reported_15']} tickers with at least 15 release dates.")
    _print_coverage(summary)
    for reason, count in summary["top_reasons"]:
        print(f"  {count}: {reason}")
    return 1 if summary["unknown"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
