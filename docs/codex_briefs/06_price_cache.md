# Brief 6: one saved price file for the S&P 500, topped up daily (`stockwatch/price_cache.py`, new)

Owner request, 29 Nov 2026. Branch `codex/price-cache`, pull request into `claude/stock-dashboard-alerts-rr9r83`, template filled in.
Reviews: ChatGPT first, then Claude (`docs/COLLABORATION.md`). The owner merges. Methodology impact: **None** (new data file only, nothing reads it yet).

**Why.** The owner's PC already keeps a 5-year daily price file, `data/ema_cache_5y.pkl` (not made by anything in this repo), but it stops on 10 Nov 2026
and nothing refreshes it. Claude's chart and pattern tests run in a cloud sandbox that cannot reach Yahoo, so every test starts by pulling the missing weeks
by hand. One file that is always current, for all 500 stocks, ends that.

## Build

A module plus a command, run on the owner's PC (tests use fakes; Codex cannot reach Yahoo either):

```
python -m stockwatch.price_cache --out data/price_cache_5y.pkl [--tickers KO,ECL] [--extra SPCX] [--rebuild]
```

- Universe: the S&P 500 list the repo already keeps (`stockwatch/rising.py` `universe()`), **plus SPY always** (the market panel needs it), plus any
  `--extra` tickers (non-S&P names like SPCX are added by the owner).
- File format: a pickled `dict[ticker] -> DataFrame`, index `Date` (daily, no timezone), columns `Open, High, Low, Close, Volume`. **No `Adj Close` column**: a dividend rewrites every earlier adjusted value, which a 7-day top-up cannot keep consistent (ChatGPT review of PR #91). Charts and pattern reads use `Close`.
  Same shape as `ema_cache_5y.pkl`. Write to a temp file and rename, so a crash never leaves half a file.
- **Do not use `auto_adjust=True` and do not seed from the old file.** The old file is dividend adjusted (checked: T's close on 26 May 2023 is
  12.85 in the old file against 15.50 as traded; T pays about a 5 to 7% yield, which accounts for the whole gap, not a spin-off), so mixing it with fresh downloads would leave a jump at the seam. Use `auto_adjust=False`: `Open/High/Low/Close`
  are then as traded, split-adjusted only. Download `Adj Close` is dropped before saving.
- First run (no output file, or `--rebuild`): 5 years of daily bars for every ticker. Later runs: read the file, download only from 7 days before each
  ticker's last date, replace overlapping dates with the fresh values (late corrections), append the rest. Run time on a daily top-up should be minutes.
- **Splits (blocking, from review).** Yahoo restates the whole history on a split, so a 7-day top-up would leave older bars on the old scale. Before
  appending, compare the fresh overlap bars with the saved ones: if any `Close` differs by more than 0.5%, or Yahoo reports a split after the saved last date
  (`yf.Ticker(t).splits`), **discard that ticker's saved history and re-download the full 5 years**. Log the ticker and reason in the summary line.
  Test: save a ticker, run a top-up whose fresh data is 2:1 split-adjusted, and assert that dates **outside the 7-day overlap** are rewritten to the new scale
  (the first and middle bars, not just the last week).
- Use bulk downloads (`yf.download` in chunks, like `Data.bulk_history` in `stockwatch/data.py`), not one call per ticker. Respect the Yahoo limit
  (`@_yahoo`, 3 in flight). A ticker that fails is skipped and listed at the end, never filled with zeros or copied bars.
- Drop a bar only if every price field is empty. A partial day (today's session still open) must not be saved: only keep dates before today's New York
  date unless the New York close has passed (`data.us_session`, not Yahoo's `marketState`).
- Print one summary line: tickers updated, newest date, tickers with a gap of more than 5 trading days, tickers that failed.

## Hook up the daily run

The file lives on the owner's PC, so the job must run **on the PC**; a cloud or scheduled-agent job cannot update a local file. Run it from the
tracker thread that already runs on the PC (`live.py` / `jobs.py`), once a day after the US close (New York clock, 16:00 New York, not a Riyadh time), off the page's request path (see the
"auto-reload" rule in `CLAUDE.md`: long work never runs inline). If that is not practical, say so in the pull request and add instead a one-line Windows
Task Scheduler command to `docs/` (`python -m stockwatch.price_cache --out data/price_cache_5y.pkl`). The US close is 16:00 New York, which is **00:00 Riyadh in winter and 23:00 in summer**, so a fixed Riyadh time must be after both: use **02:00 Riyadh** (or any New York-aware schedule, e.g. 17:30 New York). A run before the close would skip that day's bar and leave the file one session behind. Keep it switchable
(`STOCKWATCH_PRICE_CACHE=0` turns it off) and log the summary line.

## Checks

- Tests with fake downloads: a first build, a top-up that adds 3 days, a top-up where yesterday's bar was corrected, a ticker that fails, a partial
  day that must be dropped, and the split case above.
- On the owner's PC, after the first real run: spot-check KO, ECL and T against the weekly closes in the old file for dates before 10 Nov. They will
  differ for T and other adjusted names (expected, see above) but must match to the cent for stocks with no dividend in the period.
- `python -m pytest -q` and `python -m pyflakes stockwatch/*.py dashboard.py tests/*.py` pass.

## Do not

Don't commit the data file (it is large and the repo is public: add `data/price_cache_5y.pkl` to `.gitignore` if it is not covered), don't change any
scoring, signal or threshold, and don't make the dashboard read the file yet.
