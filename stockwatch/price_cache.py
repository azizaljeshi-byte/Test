"""PC-only daily price archive; standalone, never imported by the dashboard.

Run ``python -m stockwatch.price_cache --out data/price_cache_5y.pkl``.
The first run rebuilds five years from Yahoo, never from ema_cache_5y.pkl.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import logging
import os
from pathlib import Path
import pickle
import tempfile

import pandas as pd
from pandas.tseries.holiday import (
    AbstractHolidayCalendar, GoodFriday, Holiday, USLaborDay, USMartinLutherKingJr,
    USMemorialDay, USPresidentsDay, USThanksgivingDay, nearest_workday, sunday_to_monday,
)

from .data import NY, _yahoo, us_session
from .rising import universe

COLUMNS = ["Open", "High", "Low", "Close", "Volume"]
CHUNK = 50
log = logging.getLogger(__name__)


class _ExchangeHolidays(AbstractHolidayCalendar):
    rules = [Holiday("New Year", month=1, day=1, observance=sunday_to_monday),
             USMartinLutherKingJr, USPresidentsDay, GoodFriday, USMemorialDay,
             Holiday("Juneteenth", month=6, day=19, start_date="2022-01-01", observance=nearest_workday),
             Holiday("Independence Day", month=7, day=4, observance=nearest_workday),
             USLaborDay, USThanksgivingDay,
             Holiday("Christmas", month=12, day=25, observance=nearest_workday),
             Holiday("Carter funeral", year=2025, month=1, day=9)]


def completed_date(now=None):
    """Conservative regular-session cutoff, including before-open and overnight runs."""
    now = now or datetime.now(timezone.utc)
    local = now.astimezone(NY)
    after_close = us_session(now) == "POST" or local.hour >= 16
    return local.date() if after_close else local.date() - timedelta(days=1)


@_yahoo
def _download(tickers, start, end):
    import yfinance as yf
    return yf.download(list(tickers), start=str(start), end=str(end), interval="1d",
                       group_by="ticker", auto_adjust=False, actions=False,
                       threads=False, progress=False, timeout=30)


@_yahoo
def _splits(ticker):
    import yfinance as yf
    return yf.Ticker(ticker).splits


def _frame(raw, ticker, count):
    if not isinstance(raw, pd.DataFrame):
        raise ValueError("download is not a price table")
    if isinstance(raw.columns, pd.MultiIndex):
        if ticker in raw.columns.get_level_values(0):
            raw = raw[ticker]
        elif ticker in raw.columns.get_level_values(1):
            raw = raw.xs(ticker, axis=1, level=1)
        else:
            raise ValueError("ticker missing from bulk response")
    elif count != 1:
        raise ValueError("unlabelled multi-ticker response")
    if not set(COLUMNS).issubset(raw.columns):
        raise ValueError("missing price columns")
    return _normalise(raw)


def _normalise(frame):
    out = frame[COLUMNS].copy()
    out.index = pd.to_datetime(out.index).tz_localize(None).normalize()
    out.index.name = "Date"
    out = out.apply(pd.to_numeric, errors="coerce")
    # Volume alone is not a usable daily price. A partially missing price row stays unknown.
    out = out.dropna(subset=COLUMNS[:4], how="all")
    return out.loc[~out.index.duplicated(keep="last")].sort_index()


def _bulk(names, starts, end, download):
    groups = defaultdict(list)
    for ticker in names:
        groups[starts[ticker]].append(ticker)
    frames, errors = {}, {}
    for start, tickers in groups.items():
        for offset in range(0, len(tickers), CHUNK):
            chunk = tickers[offset:offset + CHUNK]
            try:
                raw = download(tuple(chunk), start, end)
            except Exception as exc:
                errors.update({t: f"download: {exc}" for t in chunk})
                continue
            for ticker in chunk:
                try:
                    frame = _frame(raw, ticker, len(chunk))
                    frame = frame.loc[(frame.index >= pd.Timestamp(start)) &
                                      (frame.index < pd.Timestamp(end))]
                    if frame.empty:
                        raise ValueError("no completed price bars")
                    frames[ticker] = frame
                except Exception as exc:
                    errors[ticker] = str(exc)
    return frames, errors


def _read(path):
    if not path.exists():
        return {}
    # Only load the owner's trusted local pickle, never an untrusted download.
    with path.open("rb") as stream:
        saved = pickle.load(stream)
    if not isinstance(saved, dict):
        raise ValueError("invalid cache; use --rebuild")
    for ticker, frame in saved.items():
        if not isinstance(ticker, str) or not isinstance(frame, pd.DataFrame) or list(frame.columns) != COLUMNS:
            raise ValueError("incompatible cache; use --rebuild (never seed from the old EMA cache)")
    return {ticker: _normalise(frame) for ticker, frame in saved.items()}


def _save(path, saved):
    path.parent.mkdir(parents=True, exist_ok=True)
    name = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=path.name + ".", suffix=".tmp", delete=False) as stream:
            name = stream.name
            pickle.dump(saved, stream, protocol=pickle.HIGHEST_PROTOCOL)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
    finally:
        if name is not None and os.path.exists(name):
            os.unlink(name)


@contextmanager
def _locked(path):
    """OS-released lock survives neither a crash nor a stopped Task Scheduler process."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.with_name(path.name + ".lock").open("a+b") as stream:
        if os.name == "nt":
            import msvcrt
            if stream.tell() == 0:
                stream.write(b"0")
                stream.flush()
            stream.seek(0)
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            yield
        finally:
            if os.name == "nt":
                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(stream, fcntl.LOCK_UN)


def update(out, tickers=None, extra=(), rebuild=False, now=None, download=None, splits=None):
    """Atomically update the archive. Failed tickers retain their prior history unchanged."""
    out = Path(out)
    if out.name == "ema_cache_5y.pkl":
        raise ValueError("choose a new output file; do not overwrite the old EMA cache")
    names = sorted({t.strip().upper().replace(".", "-") for t in
                    [*(universe() if tickers is None else tickers), *extra, "SPY"] if t.strip()})
    cutoff = completed_date(now)
    end = cutoff + timedelta(days=1)  # Yahoo end is exclusive
    first = (pd.Timestamp(cutoff) - pd.DateOffset(years=5)).date()
    with _locked(out):
        saved = {} if rebuild else _read(out)
        starts = {t: max(first, (saved[t].index[-1] - pd.Timedelta(days=7)).date())
                  if t in saved and not saved[t].empty else first for t in names}
        fresh, failed = _bulk(names, starts, end, download or _download)
        reloaded = {}

        def check(ticker):
            old = saved[ticker]
            # Both prices and split metadata are checked before any append.
            common = old.index.intersection(fresh[ticker].index)
            ratio = (fresh[ticker].loc[common, "Close"] / old.loc[common, "Close"] - 1).abs()
            changed = (ratio > 0.005 + 1e-12).any()
            events = (splits or _splits)(ticker)
            dates = pd.to_datetime(events.index).tz_localize(None).normalize()
            recent = ((dates > old.index[-1]) & (dates <= pd.Timestamp(cutoff)) &
                      (pd.to_numeric(events, errors="coerce").to_numpy() != 0)).any()
            return "overlap changed >0.5%" if changed else ("split reported" if recent else None)

        checks = [t for t in fresh if t in saved and not saved[t].empty]
        # Match the shared Yahoo semaphore. Never use yfinance's nested parallel downloader.
        with ThreadPoolExecutor(max_workers=3) as pool:
            futures = {t: pool.submit(check, t) for t in checks}
            for ticker, future in futures.items():
                try:
                    reason = future.result()
                    if reason:
                        reloaded[ticker] = reason
                except Exception as exc:
                    failed[ticker] = f"split check: {exc}"
        if reloaded:
            full, errors = _bulk(list(reloaded), dict.fromkeys(reloaded, first), end, download or _download)
            failed.update(errors)
            fresh.update(full)
        updated = []
        for ticker, frame in fresh.items():
            if ticker in failed:
                continue
            if ticker in saved and ticker not in reloaded:
                frame = pd.concat([saved[ticker], frame])
            saved[ticker] = _normalise(frame)
            updated.append(ticker)
        # An all-failed rebuild must not erase a previously good file.
        if updated:
            _save(out, saved)
        dates = {t: frame.index[-1].date() for t, frame in saved.items() if not frame.empty}
        business_day = pd.offsets.CustomBusinessDay(calendar=_ExchangeHolidays())
        gaps = [t for t in names if t not in dates or
                len(pd.date_range(dates[t] + timedelta(days=1), cutoff, freq=business_day)) > 5]
        newest = max(dates.values()).isoformat() if dates else "unknown"
        reload_text = ",".join(f"{t} ({why})" for t, why in sorted(reloaded.items())) or "none"
        fail_text = ",".join(f"{t} ({' '.join(why.split())})" for t, why in sorted(failed.items())) or "none"
        summary = (f"price cache: updated={len(updated)} newest={newest} "
                   f"gaps>5 trading days={','.join(gaps) or 'none'} failed={fail_text} rebuilt={reload_text}")
        log.info(summary)
        return {"summary": summary, "updated": updated, "failed": failed, "rebuilt": reloaded, "gaps": gaps}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default="data/price_cache_5y.pkl", type=Path)
    parser.add_argument("--tickers", help="comma-separated subset (SPY is always included)")
    parser.add_argument("--extra", default="", help="comma-separated extra symbols, e.g. SPCX")
    parser.add_argument("--rebuild", action="store_true")
    args = parser.parse_args(argv)
    if os.environ.get("STOCKWATCH_PRICE_CACHE", "1") == "0":
        print("price cache: disabled (STOCKWATCH_PRICE_CACHE=0)")
        return 0
    args.out.parent.mkdir(parents=True, exist_ok=True)
    handler = logging.FileHandler(args.out.with_suffix(".log"), encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
    log.addHandler(handler)
    log.setLevel(logging.INFO)
    try:
        result = update(args.out, args.tickers.split(",") if args.tickers is not None else None,
                        args.extra.split(","), args.rebuild)
        print(result["summary"])
        return 1 if result["failed"] else 0
    except Exception as exc:
        log.error("price cache: failed (%s)", ' '.join(str(exc).split()))
        print(f"price cache: failed ({exc})")
        return 1
    finally:
        log.removeHandler(handler)
        handler.close()


if __name__ == "__main__":
    raise SystemExit(main())
