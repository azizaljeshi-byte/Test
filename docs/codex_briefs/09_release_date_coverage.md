# Brief 9: release-date coverage for the quarterly file (extend `stockwatch/quarterly_eps.py`)

Owner request, 30 Nov 2026. Branch `codex/release-date-coverage`, pull request into `claude/stock-dashboard-alerts-rr9r83`, template filled in.
Reviews: ChatGPT first, then Claude (`docs/COLLABORATION.md`). The owner merges. Methodology impact: **None** (data columns only, nothing reads them yet).

**Why.** Brief 7 ran on the owner's PC on 30 Nov 2026 (`SEC_USER_AGENT` set, 9,285 rows, 496 tickers). The checks are correct but too strict, so most release dates stay unknown:

| `reported_check` | Rows |
|---|---|
| `verified` | 2,508 (27%) |
| `period not identified` | 4,580 |
| `no dateline` | 1,998 |
| `ambiguous` | 143 |
| `none` | 56 |

Only 235 tickers have even one verified date and only 90 have 15 or more. The next test (heavy volume before a report) needs most tickers covered. Tesla is a typical failure: all eight quarters are
`period not identified`, because its release says "Q3 2026" and never "quarter ended <date>".

**What the data already says** (computed on the 2,508 verified rows): the verified release date equals the 8-K **filing date** in 98.2% of rows and equals the 8-K **cover date** in 96.1%.
Metadata dates are right almost always, but not always, so they may be used only as a clearly labelled second tier, never as `verified`.

## Build

Extend the module and command (same arguments). Do not change any row that is already `verified`: a rerun must leave those 2,508 rows byte-identical (regression test).

### 1. Cache the release text (do this first, it makes everything else cheap)

- New option `--text-cache DIR` (default `data/release_text_cache/`, ignored by Git). Save each fetched release's first 5,000 characters (after exhibit selection) as `<accession>.txt`. A rerun reads the cache and makes **no** request for a cached filing.
- New command `python -m stockwatch.quarterly_eps --reverify [--tickers ...]`: re-runs only the release-date step from the cache and the saved submissions data, without any request. A first full download took about
  2.5 hours; changing a rule must not cost that again. Filings missing from the cache are fetched (4 a second as before), everything else is offline.
- `--explain TICKER` prints, for each quarter not `verified`, the 8-K accession, the first 12 non-empty lines of the cached text and the reason it was rejected. Use it to see real failures before changing a rule.
  If your environment cannot reach SEC, ask the owner to run `--explain TSLA,KO,AAPL,JPM,XOM` and paste the output. Do not invent release text for fixtures that you describe as real.

### 2. Widen the period check (still `verified`)

Keep the existing rule ("quarter/three months/period/year ended <date>" within 3 days of period end, no later date). Add these ways to identify the period, each equally strict about comparatives and later periods:

- A fiscal-quarter label that matches the row's `fiscal_year` and `fiscal_quarter` (SEC `fy` convention, as in `docs/QUARTERLY_EPS.md`): `Q3 2026`, `Q3 FY26`, `third quarter 2026`, `third quarter of fiscal 2026`, `fiscal third quarter`, `fourth quarter and full year 2025`.
  The first label in the text must be the current one. A label for a later quarter, or a comparative ("compared with Q3 2025"), rejects it.
- Month and year words: `quarter ended September 2026`, `for the three months ended Sept. 30, 2026` (abbreviated months with a dot: Jan., Feb., Aug., Sept., Oct., Nov., Dec.).
- Day-first dates: `30 September 2026`.

### 3. Widen the dateline check (still `verified`)

- Accept abbreviated months with or without a dot (`Oct. 22, 2026`, `Sept 4, 2026`) and day-first dates (`22 October 2026`).
- Accept the date in the first 12 lines even when a wire tag sits on the line (`NEW YORK, Nov. 4, 2026 /PRNewswire/`, `AUSTIN, Texas--(BUSINESS WIRE)--Oct. 22, 2026`). The existing rule still applies: on or after `E + 7 days` and on or before the 8-K filing date; a line that describes a reporting period is still not a dateline.
- If an 8-K has several exhibits (the current code raises "Multiple potential earnings exhibits"), **check each one** and use the one whose text identifies the period; two that both identify it is `ambiguous`.

### 4. Second tier: best available date (new columns, clearly labelled)

Add `reported_best` and `reported_basis`. `reported` keeps its exact meaning (verified only).

| `reported_basis` | When | `reported_best` |
|---|---|---|
| `verified` | `reported_check = verified` | the same date as `reported` |
| `filing_and_cover` | not verified; exactly one item 2.02 8-K in the window; its `reportDate` (cover) equals its `filingDate`; and the release text does not contradict it (no different date in the dateline) | that filing date |
| `none` | everything else | blank |

Never use the 10-Q/10-K `filed` date as `reported_best`. `reported_basis` must travel with `reported_best` everywhere the file is read (the chart reader shows `(filed)` for anything that is not `verified`; leave that as it is for now).

## Tests

- Regression: the 2,508 currently verified rows are unchanged (use a small fixture that includes the Marvell 29 May 2025 example and the 2 Nov 2026 8-K that must stay unattached).
- Each new rule has a positive and a negative test, including a comparative, a later-quarter label, an abbreviated month, a wire tag, two exhibits (one identifies the period, one does not) and a text with no date.
- Cache: second run makes zero text requests; `--reverify` makes zero requests when everything is cached; a changed rule changes only the affected rows.
- `reported_best` never equals the 10-Q/10-K `filed` date unless that is also the 8-K filing date and `reported_basis` says so.

## Done when (report these numbers in the pull request, from the owner's real run)

- Verified rows and tickers with at least 15 verified dates before and after, and the counts per `reported_check` and per `reported_basis`.
- Share of rows with `reported_best` filled. **Target 85% or more**; if lower, list the most common remaining reasons from `--explain`.
- Any ticker whose verified date changed from its earlier value (should be none).
- Update `docs/QUARTERLY_EPS.md`. Allow about 2.5 hours for the first download with the text cache, then minutes for each `--reverify`.
