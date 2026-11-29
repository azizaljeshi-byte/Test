# Brief 5: quarterly EPS for the S&P 500 (`stockwatch/quarterly_eps.py`, new)

Owner request, 29 Nov 2026. Branch `codex/quarterly-eps`, pull request into `claude/stock-dashboard-alerts-rr9r83`, template filled in.
Reviews: ChatGPT first, then Claude (`docs/COLLABORATION.md`). The owner merges. Methodology impact: **None** (new data only, nothing reads it yet).

**Why.** The new chart reader puts a thin earnings line above the weekly candles: each quarter's diluted EPS against the same quarter a year earlier,
placed on the week it was filed. Claude built it for two stocks by hand (ECL and KO). It needs the same numbers for all ~500 S&P 500 stocks, saved
on the owner's PC, so the next test (does heavy volume before a report predict faster EPS growth?) can run without new downloads.

## Build

A module plus a command, run on the owner's PC (the cloud sandbox cannot reach `data.sec.gov`, so Codex tests with fakes and the owner runs it for real):

```
python -m stockwatch.quarterly_eps --out data/quarterly_eps.csv [--tickers KO,ECL]
```

- Universe: the S&P 500 list the repo already keeps (see `stockwatch/rising.py` `universe()`, and `stockwatch/sec.py` `cik_for()` for tickers to CIKs). `--tickers` limits it.
- One SEC call per ticker: `https://data.sec.gov/api/xbrl/companyfacts/CIK##########.json` (reuse `sec._get`, which already limits to 4 in flight and sets the
  user agent from `SEC_USER_AGENT`). Keep the run resumable: skip tickers already in the output file unless `--refresh`.
- Output one row per fiscal quarter from Q1 2022 onward (the chart starts in Jan 2023 and needs a year-earlier quarter):
  `ticker, fiscal_year, fiscal_quarter, period_end, filed, eps, eps_prior_year, yoy_pct, derived, tag, note`.
  `eps_prior_year` is the same quarter a year earlier **as shown in the same filing** (a 10-Q reports both), so a stock split cannot mix two bases.
  `yoy_pct` is empty (unknown) when `eps_prior_year` is missing or zero or negative; put the reason in `note`. Never write 0 for a missing number.

## What the SEC data looks like (checked on KO and ECL, 29 Nov 2026)

- The same period appears many times: in its own 10-Q, again as the comparative in next year's 10-Q, and again under the 10-K. Pick by **duration**, not by the `fp`/`fy` of the row:
  a quarter is a fact lasting 80 to 100 days. For each period end, use the earliest-filed row for `eps`, and read `eps_prior_year` from that same filing's year-earlier 3-month row.
- Fiscal quarters are not calendar quarters. KO ends on 2024-03-29, 2024-06-28, 2024-09-27, 2025-03-28 and so on. Don't assume 31 March, 30 June and so on.
- Q4 is not filed alone by most companies. Take a 3-month fact ending at the fiscal year end when the 10-K has one (ECL's 10-K includes 2022-10-01 to 2022-12-31 = 0.93).
  Otherwise Q4 = full year minus the nine-month year-to-date from the Q3 10-Q, set `derived = true`, `filed` = the 10-K date. Leave Q4 unknown if either piece is missing.
- The EPS tag varies by company. Try in order: `EarningsPerShareDiluted`, `EarningsPerShareBasicAndDiluted`, `IncomeLossFromContinuingOperationsPerDilutedShare`.
  Record which one was used in `tag`. No tag found: write no rows, and list the ticker with the reason in a `data/quarterly_eps_unknown.csv`.
- Units are `USD/shares`. Ignore any other unit.
- Use the filing date (`filed`), not the period end, for placing a quarter on the chart.

## Reference numbers (the test fixtures: reproduce these exactly)

GAAP diluted EPS, as filed. `*` = Q4 derived (full year minus nine months) or taken from the 10-K's own 3-month fact.

| | KO | ECL |
|---|---|---|
| Q1 2025 | 0.77, filed 2025-05-01 | 1.41, filed 2025-05-08 |
| Q2 2025 | 0.88, filed 2025-07-24 | 1.84, filed 2025-08-07 |
| Q3 2025 | 0.86, filed 2025-10-23 | 2.05, filed 2025-10-30 |
| Q4 2025 | 0.53*, filed 2026-02-20 (3.04 - 2.51) | 1.98*, filed 2026-02-23 (7.28 - 5.30) |
| Q1 2026 | 0.91, filed 2026-04-30 | 1.52, filed 2026-05-07 |
| Q2 2026 | 1.03, filed 2026-07-29 | 1.90, filed 2026-08-06 |
| Q3 2026 | 0.93, filed 2026-10-28 | 1.95, filed 2026-10-29 |

Year-over-year: KO Q3 2026 = 0.93 / 0.86 - 1 = +8%. ECL Q3 2026 = 1.95 / 2.05 - 1 = -5%.
Claude's hand-built table for both stocks (2022 to 2026) is in `docs/codex_briefs/05_quarterly_eps_reference.csv`; the output should match it.

## Rules (from `CLAUDE.md`, they matter here)

- Missing or blocked data is "unknown", never 0. Say why (the `note` column).
- Respect the SEC limit: 4 in flight through `sec._get`; the SEC's own cap is 10 requests a second across everything the owner runs.
- No network in tests: fake SEC responses built from the fixtures above (include one split-adjusted company, one with a 52/53-week year like KO, one with no EPS tag, one with a negative prior-year EPS).
- Do not change scoring, signals, verdicts, trade plans or tier rules. Nothing in the app reads this file yet.
- The repo is public: no keys, no `SEC_USER_AGENT` value, no Google Sheet link, no holdings. The CSV goes under `data/` and is not committed.
- `python -m pytest -q` and `python -m pyflakes stockwatch/*.py dashboard.py tests/*.py` stay green.

## Deliver

The module, the command, tests, and a pull request note with: how many of the 500 got rows, how many are in the unknown file and why (top reasons), and the Q4-derived share.
Claude will then read the CSV in the chart earnings line and run the volume-before-earnings test.
