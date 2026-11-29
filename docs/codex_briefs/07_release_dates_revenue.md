# Brief 7: earnings release date and revenue for the quarterly file (extend `stockwatch/quarterly_eps.py`)

Owner request, 29 Nov 2026. Branch `codex/release-dates-revenue`, pull request into `claude/stock-dashboard-alerts-rr9r83`, template filled in.
Reviews: ChatGPT first, then Claude (`docs/COLLABORATION.md`). The owner merges. Methodology impact: **None** (new data columns only, nothing reads them yet).

**Why.** The quarterly EPS file (PR #90) is built and ran on the owner's PC for 496 of 503 stocks. Two things are missing for the next test (does heavy volume
in the weeks before a report predict faster growth?):

1. **The `filed` column is the 10-Q or 10-K date, not the day the company reported.** Companies release earnings 0 to 7 days before they file (Marvell: released
   29 May 2025, 10-Q filed 30 May). The test must look at the weeks *before the release*, and the reaction after it, so it needs the release date.
2. **EPS growth is blank when last year's EPS was zero or negative** (11% of rows; Marvell had 8 of its last 10 quarters blank). Revenue is always positive,
   comes from the same companyfacts payload (no extra request) and gives growth for those stocks.

## Build

Extend the existing module and command (same arguments). New columns are added at the end of the existing ones:

`..., note, reported, reported_filed, reported_check, revenue, revenue_prior_year, revenue_yoy_pct, revenue_tag, revenue_note`

### 1. Release date (`reported`, `reported_filed`, `reported_check`)

An item 2.02 8-K can be **filed up to four business days after the public announcement**, so its filing date is not the release date. Two dates are kept, never mixed:
`reported` = the announcement date, `reported_filed` = the 8-K's filing date (a proxy, always filled when an 8-K was matched).

- One extra call per ticker: `https://data.sec.gov/submissions/CIK##########.json` (through `sec._get`). Use `filings.recent`; if its oldest `filingDate` is later than
  2022-01-01, also read the older pages listed in `filings.files` until the oldest is on or before 2022-01-01.
- A candidate is an **8-K whose `items` contain `2.02`**. The submissions file gives each filing a `reportDate` (the cover page's "date of earliest event reported", which for an earnings
  release is the announcement date) and a `filingDate`.
- **Which quarter it belongs to (blocking, from review).** A date window alone does not prove the release covers that quarter (an investor update or another period's results can also be item 2.02).
  For each quarter row (period end `E`, 10-Q/10-K date `F`):
  1. Candidates are the 2.02 8-Ks with `E + 7 days <= reportDate <= F` (use `filingDate` only when `reportDate` is empty, and mark that in `reported_check`).
  2. **Exactly one candidate:** accept it, `reported_check = "single"`.
  3. **Two or more:** open each candidate's press release (the 8-K's exhibit 99.1; one request each) and keep only the one whose text contains the quarter's period-end date written out
     (for example "March 31, 2026") or the words "quarter ended" followed by that date. Exactly one passes: accept it, `reported_check = "text"`. Zero or several pass: leave `reported` empty,
     `reported_check = "ambiguous"`, and say why in `note`.
  4. **No candidate:** `reported` empty, `reported_check = "none"`, reason in `note`. Never copy `filed` into `reported`.
  5. An 8-K can be attached to **one** row only. If two rows pick the same 8-K, both go to `ambiguous`.
- `reported` = the accepted 8-K's `reportDate`; `reported_filed` = its `filingDate`. If they differ by more than 0 days, add "filed N days after the announcement" to `note`. If `reportDate`
  is empty, `reported` stays empty (`reported_check` says `filing date only`) and the filing date sits in `reported_filed` only.
- Examples that must hold (Marvell, fiscal quarter ending 3 May 2025, 10-Q filed 30 May 2025): the 8-Ks of 6 May 2025 (too early, it is before 10 May) and 29 May 2025 exist;
  `reported` must be **2025-05-29**, `reported_check = "single"`. The 2 Nov 2026 8-K (item 2.02) for the quarter ending ~31 Oct 2026 has no 10-Q yet and must not be attached to any row.
- Do not guess the market timing (before open or after close). The file holds dates only; the analysis decides.

### 2. Revenue

- Tags in order: `RevenueFromContractWithCustomerExcludingAssessedTax`, `Revenues`, `SalesRevenueNet`. USD only. Same three-month (80 to 100 day) rule, same
  earliest-filing rule, same Q4 = annual minus nine months with the same split and basis checks (`derived`), same prior-year-from-the-same-filing rule as EPS.
- `revenue_yoy_pct` is blank when the prior-year figure is missing or zero; negative revenue is treated as unknown with a note.
- Banks, insurers and other issuers that do not use these tags (for example V, BRK-B, KKR) stay blank with a reason in `revenue_note`. Don't invent a substitute tag.
- Store values in USD (not millions) so the file has one unit.

### 3. Rerun and file format

- The old header no longer matches. On reading a file with the old header, **do not stop with an error**: treat every ticker as needing a refresh and write the new header
  (keep a copy of the old file as `<name>.old` first). A first full run is now two requests per ticker plus one per candidate press release that needs the text check (only quarters with two or more candidates), still at most four a second; allow about ten minutes.
- Update `docs/QUARTERLY_EPS.md` for the new columns and say that `fiscal_year` follows the SEC `fy` field (for a January year-end such as Marvell, the fiscal year that ends
  in January 2026 is labelled 2026).

## Reference numbers (Marvell, checked by hand on 29 Nov 2026)

`docs/codex_briefs/07_release_dates_revenue_reference.csv` has Marvell's 18 quarters (release date, revenue in USD millions, same-quarter prior-year revenue, YoY). Use it as a
test fixture alongside the existing KO and ECL references. Q4 rows are derived (annual minus nine months) and must be marked `derived=true`.

## Checks

- Tests with fake `submissions` and `companyfacts` payloads: the 6 May versus 29 May case above; **a delayed filing** (`reportDate` 27 May, `filingDate` 30 May: `reported` = 27 May, `reported_filed` = 30 May, note says 3 days); **an unrelated item 2.02 inside the valid window** next to the real release (the text check must pick the real one; if both texts match or neither does, `ambiguous`); one 8-K claimed by two rows; a quarter with no release 8-K; two 8-Ks in the window; a ticker whose
  `filings.recent` is too short and needs an older page; a revenue ticker with no supported tag; a Q4 derived revenue; the old-header migration.
- `python -m pytest -q` and `python -m pyflakes stockwatch/*.py dashboard.py tests/*.py` pass.
- On the PC after the run: report how many quarters ended `single`, `text`, `ambiguous`, `none`; spot-check Marvell's rows against the reference file, and report how many tickers have `reported` filled for at least 15 of their quarters.

## Do not

Don't commit the CSV files, don't change any scoring, signal or threshold, and don't make the dashboard read the file.
