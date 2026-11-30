"""Release-text parsing and local snapshots. No network calls in this module."""
from __future__ import annotations

import calendar
from datetime import date, timedelta
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import tempfile


class _Plain(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts, self.ignored = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.ignored += 1
        if tag in ("p", "div", "br", "tr", "h1", "h2", "h3"):
            self.parts.append("\n")
        elif tag in ("td", "th"):
            self.parts.append(" ")

    def handle_endtag(self, tag):
        if tag in ("script", "style") and self.ignored:
            self.ignored -= 1
        if tag in ("p", "div", "tr", "h1", "h2", "h3"):
            self.parts.append("\n")

    def handle_data(self, value):
        if not self.ignored:
            self.parts.append(value)


def release_texts(document):
    """Keep every 99.x exhibit, each bounded independently, so rules can be retried offline."""
    documents = re.findall(r"<DOCUMENT>(.*?)</DOCUMENT>", document, re.I | re.S)
    if documents:
        typed = []
        for part in documents:
            kind = re.search(r"<TYPE>\s*([^\r\n<]+)", part, re.I)
            body = re.search(r"<TEXT>(.*?)(?:</TEXT>|$)", part, re.I | re.S)
            if kind and body:
                typed.append((kind[1].strip().upper(), body[1]))
        selected = [body for kind, body in typed if kind.startswith("EX-99.")]
        if not selected:
            selected = [body for kind, body in typed if kind == "8-K"]
    else:
        selected = [document]
    result = []
    for body in selected:
        parser = _Plain()
        parser.feed(body)
        result.append("\n".join(" ".join(line.split()) for line in "".join(parser.parts).splitlines() if line.strip())[:5000])
    return result


MONTHS = {}
for number, name in enumerate(calendar.month_name):
    if name:
        MONTHS[name.lower()] = number
        MONTHS[name[:3].lower()] = number
MONTHS["sept"] = 9
MONTH = r"(?:" + "|".join(sorted(MONTHS, key=len, reverse=True)) + r")\.?"
FULL = rf"(?:{MONTH}\s+\d{{1,2}}(?:st|nd|rd|th)?[,]?\s+\d{{4}}|\d{{1,2}}\s+{MONTH}\s+\d{{4}})"
MONTH_YEAR = rf"{MONTH}\s+\d{{4}}"
DATE_RE = re.compile(rf"\b{FULL}\b", re.I)
PERIOD_RE = re.compile(rf"\b(?:fiscal\s+year|quarter|three\s+months|period|year)\s+ended\s+(?P<value>{FULL}|{MONTH_YEAR})\b", re.I)
LABEL_RE = re.compile(
    r"\b(?:fiscal\s+)?(?:Q(?P<num>[1-4])|(?P<word>first|second|third|fourth)\s+quarter)"
    r"(?:\s+and\s+(?:the\s+)?full\s+year)?"
    r"(?:\s+(?:of\s+)?(?:fiscal\s+(?:year\s+)?|FY\s*)?(?P<year>\d{4}|\d{2})\b)?", re.I)
YEAR_RE = re.compile(r"\b(?:fiscal(?:\s+year)?\s*|FY\s*)(\d{4}|\d{2})\b", re.I)
COMPARATIVE = re.compile(r"compared\s+(?:with|to)|comparative|year[ -]ago", re.I)


def _year(value):
    n = int(value)
    return n + 2000 if n < 100 else n


def _date(value, month_only=False):
    value = re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", value, flags=re.I)
    parts = value.replace(",", "").replace(".", "").split()
    try:
        if parts[0].isdigit():
            return date(int(parts[2]), MONTHS[parts[1].lower()], int(parts[0]))
        month = MONTHS[parts[0].lower()]
        if len(parts) == 2 and month_only:
            year = int(parts[1])
            return date(year, month, calendar.monthrange(year, month)[1])
        return date(int(parts[2]), month, int(parts[1]))
    except (ValueError, KeyError, IndexError):
        return None


def period_check(text, end, fiscal_year=None, fiscal_quarter=None):
    """True: identified; False: explicit contradiction; None: unsupported/unanchored."""
    periods = []
    for match in PERIOD_RE.finditer(text):
        value = _date(match["value"], month_only=True)
        if value is None:
            return False
        periods.append((match.start(), abs((value - end).days) <= 3, value > end + timedelta(days=3)))
    if fiscal_year is not None and fiscal_quarter is not None:
        target = int(fiscal_year) * 4 + int(fiscal_quarter)
        for match in LABEL_RE.finditer(text):
            q = int(match["num"]) if match["num"] else {"first": 1, "second": 2, "third": 3, "fourth": 4}[match["word"].lower()]
            year = match["year"]
            if not year:
                # A yearless fiscal label needs an explicit fiscal-year anchor. The
                # dateline's calendar year alone cannot establish an issuer's FY.
                anchors = {_year(m[1]) for m in YEAR_RE.finditer(text[:5000])}
                year = next(iter(anchors)) if len(anchors) == 1 else None
            if year is None:
                # "third quarter ended September 30, 2026" already has an
                # explicit period date. An unanchored label must not shadow it.
                # On its own, this label cannot prove a fiscal year.
                if q != int(fiscal_quarter):
                    return False
                continue
            index = _year(year) * 4 + q
            periods.append((match.start(), index == target, index > target))
    if not periods:
        return None
    periods.sort()
    start, matches, _ = periods[0]
    prefix = text[max(0, start - 100):start]
    if COMPARATIVE.search(prefix) or not matches or any(later for _, _, later in periods):
        return False
    return True


def dateline(text):
    """Return the first explicit opening-line date; never use period/cover dates."""
    for line in [line for line in text.splitlines() if line.strip()][:12]:
        if re.search(r"\bended\b|compared|comparative|copyright|date of report|earliest event", line, re.I):
            continue
        found = DATE_RE.search(line)
        if found:
            return _date(found[0])
    return None


def verify(text, end, filed, fiscal_year=None, fiscal_quarter=None):
    if period_check(text, end, fiscal_year, fiscal_quarter) is not True:
        return None, "period not identified"
    announced = dateline(text)
    if announced is not None and end + timedelta(days=7) <= announced <= filed:
        return announced.isoformat(), "verified"
    return None, "no dateline"


def atomic_text(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    name = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as stream:
            name = stream.name
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
    finally:
        if name and os.path.exists(name):
            os.unlink(name)


class TextCache:
    """Snapshots are local research data; a missing/corrupt entry never certifies a date."""
    def __init__(self, directory):
        self.directory = Path(directory)

    def _accession(self, accession):
        if not re.fullmatch(r"\d{10}-\d{2}-\d{6}", accession):
            raise ValueError("Invalid accession")
        return self.directory / accession

    def texts(self, accession, fetch=None):
        base = self._accession(accession)
        bundle = base.with_suffix(".exhibits.json")
        if bundle.exists():
            texts = json.loads(bundle.read_text(encoding="utf-8"))
            if not isinstance(texts, list) or not all(isinstance(t, str) and len(t) <= 5000 for t in texts):
                raise ValueError("Invalid text snapshot")
            return texts
        plain = base.with_suffix(".txt")
        if plain.exists():
            return [plain.read_text(encoding="utf-8")[:5000]]
        if fetch is None:
            raise FileNotFoundError("release text missing from cache")
        texts = release_texts(fetch())
        atomic_text(bundle, json.dumps(texts, ensure_ascii=False))
        if texts:
            atomic_text(plain, texts[0])
        return texts

    def selected(self, accession, text):
        atomic_text(self._accession(accession).with_suffix(".txt"), text[:5000])

    def submissions(self, ticker, value=None):
        if not re.fullmatch(r"[A-Z][A-Z0-9-]{0,9}", ticker):
            raise ValueError("Invalid ticker")
        path = self.directory / "submissions" / (ticker + ".json")
        if value is not None:
            atomic_text(path, json.dumps(value))
            return value
        value = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(value, dict) or not isinstance(value.get("filings"), list) or not isinstance(value.get("cik"), int):
            raise ValueError("Invalid submissions snapshot")
        return value
