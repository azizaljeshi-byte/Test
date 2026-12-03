"""Pivot alerts: a phone push the minute a watched stock trades through its pivot point.

Runs on its own (own PowerShell window), so it never touches the tracker or the page:
    python -m stockwatch.pivot_watch            (checks every minute while the US market is open; Ctrl+C stops it)
    python -m stockwatch.pivot_watch --once     (one check, then exit)

The list lives in data/pivot_watch.json on the owner's PC, never in the repo:
    [{"ticker": "MRNA", "pivot": 254.48, "pattern": "high tight flag"}, ...]
A stock is alerted once per pivot. What was sent is kept in data/pivot_watch_state.json, so a restart sends nothing twice.
The push uses the same ntfy settings as the app (NTFY_TOPIC and the others). Information only: no trading.
The buy rule stays as in the rulebook: the pivot hit is the alert, then the daily close, then the weekly close.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import time
from pathlib import Path

from . import notify
from .data import YahooProvider, us_session

log = logging.getLogger("stockwatch.pivot_watch")
EVERY_S = 60
LIST = Path("data") / "pivot_watch.json"
STATE = Path("data") / "pivot_watch_state.json"


def load_list(path=LIST):
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    out, seen = [], set()
    for row in raw if isinstance(raw, list) else []:
        try:
            t, p = str(row["ticker"]).strip().upper(), float(row["pivot"])
        except (KeyError, TypeError, ValueError):
            continue
        if t and p > 0 and t not in seen:
            seen.add(t)
            out.append({"ticker": t, "pivot": p, "pattern": str(row.get("pattern") or "pattern")})
    return out


def load_state(path=STATE):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def price_of(quote):
    """The live price during the regular session, else None (a pre-market spike is not a pivot hit)."""
    if not isinstance(quote, dict) or quote.get("market_state") != "REGULAR":
        return None
    p = quote.get("live_price")
    return float(p) if isinstance(p, (int, float)) and p > 0 else None


def due(items, quotes, state):
    """Stocks whose price is through the pivot and not alerted yet at this pivot."""
    out = []
    for it in items:
        p = price_of(quotes.get(it["ticker"]))
        if p is not None and p > it["pivot"] and state.get(it["ticker"]) != it["pivot"]:
            out.append((it, p))
    return out


def message(it, price):
    pct = (price / it["pivot"] - 1) * 100
    return (f"{it['ticker']} traded through its pivot ${it['pivot']:.2f} ({it['pattern']}): now ${price:.2f}, {pct:+.1f}%. "
            "The book: confirm with a daily close above or around the pivot, then the weekly close.")


def link(ticker):
    base = (os.getenv("DASHBOARD_URL") or "").rstrip("/")
    return f"{base}/?view=target&t={ticker}" if base else None


def run_once(items, provider, state, send=notify.ntfy_send):
    """One check. Returns the tickers alerted. A failed push is retried next minute (the state is only saved on success)."""
    if not items:
        return []
    quotes = provider.bulk_quotes([it["ticker"] for it in items])
    sent = []
    for it, price in due(items, quotes, state):
        try:
            res = send(f"{it['ticker']} hit its pivot", message(it, price), priority=4, tags="chart_with_upwards_trend", click=link(it["ticker"]))
        except notify.DeliveryError as e:
            log.warning("push failed for %s: %s", it["ticker"], e)
            continue
        if res == "sent":
            state[it["ticker"]] = it["pivot"]
            sent.append(it["ticker"])
        else:
            log.warning("ntfy is not configured (set NTFY_TOPIC): %s not sent", it["ticker"])
    return sent


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--once", action="store_true")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    provider = YahooProvider()  # not the cached one: every minute must be a fresh quote
    while True:
        items, state = load_list(), load_state()
        if us_session() == "REGULAR" or args.once:
            try:
                sent = run_once(items, provider, state)
                if sent:
                    STATE.write_text(json.dumps(state), encoding="utf-8")
                    print("alerted:", ", ".join(sent), flush=True)
            except Exception as e:  # a bad minute never stops the watcher
                log.warning("check failed: %s", " ".join(str(e).split())[:120])
        if args.once:
            return 0
        time.sleep(EVERY_S)


if __name__ == "__main__":
    raise SystemExit(main())
