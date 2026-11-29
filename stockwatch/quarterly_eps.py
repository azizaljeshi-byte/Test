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
import tempfile
import time
from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path

from . import sec

TAGS = ("EarningsPerShareDiluted", "EarningsPerShareBasicAndDiluted",
        "IncomeLossFromContinuingOperationsPerDilutedShare")
FIELDS = ("ticker", "fiscal_year", "fiscal_quarter", "period_end", "filed", "eps",
          "eps_prior_year", "yoy_pct", "derived", "tag", "note")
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
    return dict(zip(FIELDS, (ticker, label[0], label[1], source["end"].isoformat(),
                            source["filed"].isoformat(), eps, prior, yoy, derived, tag, "; ".join(notes))))


def extract(ticker, payload):
    """Pure parser. Earliest filing wins for each period; no later restatement replaces it."""
    concepts = (payload.get("facts") or {}).get("us-gaap") or {}
    result = {}
    found_tag = False
    # A company can change EPS concepts. Anchor the filing's report date across all
    # supported EPS tags, so an old-tag comparative is not mistaken for current EPS.
    all_eps = [r for tag in TAGS for r in _facts((concepts.get(tag) or {}).get("units", {}).get("USD/shares", []))]
    anchors = _filings(all_eps)
    for tag in TAGS:
        raw = (concepts.get(tag) or {}).get("units", {}).get("USD/shares", [])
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


def collect(tickers, out, refresh=False, fetch=None, cik_for=None):
    """One companyfacts request per fetched ticker. Each ticker is atomically checkpointed."""
    out = Path(out)
    unknown_path = out.with_name(out.stem + "_unknown.csv")
    rows = _read_csv(out, FIELDS)
    unknown = {r["ticker"]: r["reason"] for r in _read_csv(unknown_path, UNKNOWN_FIELDS)}
    tickers = list(dict.fromkeys(sec._norm(t) for t in tickers))
    fetch = fetch or sec._get
    cik_for = cik_for or sec.cik_for
    fetched = skipped = 0
    last = None
    for ticker in tickers:
        if not re.fullmatch(r"[A-Z][A-Z0-9-]{0,9}", ticker):
            unknown[ticker] = "Invalid ticker"
            continue
        if any(r["ticker"] == ticker for r in rows) and not refresh:
            skipped += 1
            continue
        reason, new = None, []
        try:
            cik = cik_for(ticker)
            if not cik:
                reason = "CIK unavailable"
            else:
                if last is not None:
                    time.sleep(max(0, REQUEST_SECONDS - (time.monotonic() - last)))
                last = time.monotonic()
                fetched += 1
                payload = fetch(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{int(cik):010d}.json")
                new, reason = extract(ticker, payload)
        except Exception as e:
            code = getattr(e, "code", None)
            reason = f"SEC request failed (HTTP {code})" if isinstance(code, int) else "SEC request or companyfacts parsing failed"
        if new:
            rows = [r for r in rows if r["ticker"] != ticker] + new
            unknown.pop(ticker, None)
        else:
            unknown[ticker] = reason or "No quarterly EPS rows"
        rows.sort(key=lambda r: (r["ticker"], int(r["fiscal_year"]), int(r["fiscal_quarter"])))
        _atomic_csv(out, FIELDS, rows)
        _atomic_csv(unknown_path, UNKNOWN_FIELDS, [{"ticker": t, "reason": unknown[t]} for t in sorted(unknown)])
        print(f"{ticker}: {len(new)} quarters" if new else f"{ticker}: unknown ({unknown[ticker]})")
    # Also initialise empty outputs when every ticker was skipped or invalid.
    _atomic_csv(out, FIELDS, rows)
    _atomic_csv(unknown_path, UNKNOWN_FIELDS, [{"ticker": t, "reason": unknown[t]} for t in sorted(unknown)])
    selected = [r for r in rows if r["ticker"] in tickers]
    q4 = [r for r in selected if int(r["fiscal_quarter"]) == 4 and _number(r["eps"]) is not None]
    derived = sum(str(r["derived"]).lower() == "true" for r in q4)
    return {"requested": len(tickers), "with_rows": len({r["ticker"] for r in selected}),
            "unknown": sum(t in unknown for t in tickers), "fetched": fetched, "skipped": skipped,
            "q4_known": len(q4), "q4_derived": derived,
            "top_reasons": Counter(unknown[t] for t in tickers if t in unknown).most_common(5)}


def main(argv=None):
    parser = argparse.ArgumentParser(description="Save quarterly diluted EPS from SEC filings (standalone PC job)")
    parser.add_argument("--out", type=Path, default=Path("data/quarterly_eps.csv"))
    parser.add_argument("--tickers", help="Comma-separated subset of tickers; default is the bundled S&P 500")
    parser.add_argument("--refresh", action="store_true", help="Refetch tickers already in the CSV")
    args = parser.parse_args(argv)
    if args.tickers is None:
        from .rising import universe
        tickers = universe()
    else:
        tickers = [t.strip() for t in args.tickers.split(",") if t.strip()]
    if not tickers:
        parser.error("No tickers selected")
    try:
        summary = collect(tickers, args.out, args.refresh)
    except (OSError, ValueError):
        print("Cannot read or save the CSV; check its header, permissions and whether another program has it open.")
        return 1
    print(f"{summary['with_rows']}/{summary['requested']} tickers with rows; {summary['unknown']} in unknown file; "
          f"{summary['fetched']} fetched, {summary['skipped']} skipped; "
          f"Q4 derived: {summary['q4_derived']}/{summary['q4_known']} known Q4 rows.")
    for reason, count in summary["top_reasons"]:
        print(f"  {count}: {reason}")
    return 1 if summary["unknown"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
