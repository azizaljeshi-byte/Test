# Brief 6: one saved price file for the S&P 500, topped up daily (`stockwatch/price_cache.py`, new)

Owner request, 29 Nov 2026. Branch `codex/price-cache`, pull request into `claude/stock-dashboard-alerts-rr9r83`, template filled in.
Reviews: ChatGPT first, then Claude (`docs/COLLABORATION.md`). The owner merges. Methodology impact: **None** (new data file only, nothing reads it yet).

**Why.** The owner's PC already keeps a 5-year daily price file, `data/ema_cache_5y.pkl` (not made by anything in this repo), but it stops on 10 Nov 2026
and nothing refreshes it. Claude's chart and pattern tests run in a cloud sandbox that cannot reach Yahoo, so every test starts by pulling the missing weeks
by hand. One file that is always current, for all 500 stocks, ends that.

## Build

A module plus a command, run on the owner's PC (tests use fakes; Codex cannot reach Yahoo either):

```
python -m stockwatch.price_cache --out data/price_cache_5y.pkl [--tickers KO,ECL] [--extra SPY,SPCX] [--rebuild]
```

- Universe: the S&P 500 list the repo already keeps (`stockwatch/rising.py` `universe()`), plus `--extra` tickers (SPY is needed for the market panel;
  non-S&P names like SPCX are added by the owner).
- File format: a pickled `dict[ticker] -> DataFrame`, index `Date` (daily, no timezone), columns `Open, High, Low, Close, Adj Close, Volume`.
  Same shape as `ema_cache_5y.pkl` plus the `Adj Close` column. Write to a temp file and rename, so a crash never leaves half a file.
- **Do not use `auto_adjust=True` and do not seed from the old file.** The old file is dividend and spin-off adjusted (checked: T's close on 26 May 2023 is
  12.85 in the old file against 15.50 as traded), so mixing it with fresh downloads would leave a jump at the seam. Use `auto_adjust=False`: `Open/High/Low/Close`
  are then as traded, split-adjusted only, and `Adj Close` carries the adjusted series for anyone who wants it. Charts and pattern reads use `Close`.
- First run (no output file, or `--rebuild`): 5 years of daily bars for every ticker. Later runs: read the file, download only from 7 days before each
  ticker's last date, replace overlapping dates with the fresh values (they can be corrected after a split), append the rest. Run time on a daily top-up should be minutes.
- Use bulk downloads (`yf.download` in chunks, like `Data.bulk_history` in `stockwatch/data.py`), not one call per ticker. Respect the Yahoo limit
  (`@_yahoo`, 3 in flight). A ticker that fails is skipped and listed at the end, never filled with zeros or copied bars.
- Drop a bar only if every price field is empty. A partial day (today's session still open) must not be saved: only keep dates before today's New York
  date unless the New York close has passed (`data.us_session`, not Yahoo's `marketState`).
- Print one summary line: tickers updated, newest date, tickers with a gap of more than 5 trading days, tickers that failed.

## Hook up the daily run

Add one line to whatever the owner already runs at the start of the day (look at `jobs.py` and the existing scheduled jobs) so the top-up runs once a day
after the US close, off the page's request path (see the "auto-reload" rule in `CLAUDE.md`: long work runs on the tracker thread, never inline). Keep it
switchable (`STOCKWATCH_PRICE_CACHE=0` turns it off) and log the summary line.

## Checks

- Tests with fake downloads: a first build, a top-up that adds 3 days, a top-up where yesterday's bar was corrected, a ticker that fails, a partial
  day that must be dropped, and a split (new `Close` history replaces the old overlap).
- On the owner's PC, after the first real run: spot-check KO, ECL and T against the weekly closes in the old file for dates before 10 Nov. They will
  differ for T and other adjusted names (expected, see above) but must match to the cent for stocks with no dividend or spin-off in the period.
- `python -m pytest -q` and `python -m pyflakes stockwatch/*.py dashboard.py tests/*.py` pass.

## Do not

Don't commit the data file (it is large and the repo is public: add `data/price_cache_5y.pkl` to `.gitignore` if it is not covered), don't change any
scoring, signal or threshold, and don't make the dashboard read the file yet.
