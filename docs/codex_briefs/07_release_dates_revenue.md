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

`..., note, reported, reported_filed, reported_cover, reported_check, revenue, revenue_prior_year, revenue_yoy_pct, revenue_tag, revenue_note`

### 1. Release date (`reported`, `reported_filed`, `reported_cover`, `reported_check`)

An item 2.02 8-K can be **filed up to four business days after the public announcement**, and an 8-K's cover `reportDate` is the earliest event of the *whole filing* (it can be an earlier,
unrelated event). So neither the filing date nor the cover date is trusted as the release date. `reported` is only ever filled from **the earnings release itself**; the metadata dates are kept
beside it, labelled:

| Column | Meaning |
|---|---|
| `reported` | announcement date read from the press release (dateline), verified; blank when it cannot be verified |
| `reported_filed` | filing date of the matched 8-K (always filled when an 8-K matched; a proxy, never a release date) |
| `reported_cover` | the 8-K cover `reportDate` as found (metadata only) |
| `reported_check` | `verified`, `no dateline`, `period not identified`, `ambiguous`, `none` |

- One extra call per ticker: `https://data.sec.gov/submissions/CIK##########.json` (through `sec._get`). Use `filings.recent`; if its oldest `filingDate` is later than 2022-01-01, also read the
  older pages listed in `filings.files` until the oldest is on or before 2022-01-01.
- Candidates for a quarter row (period end `E`, 10-Q/10-K date `F`): **8-Ks whose `items` contain `2.02`** with `E + 7 days <= filingDate <= F` (the filing date bounds the window because it is always
  present; the cover date is not used to choose).
- **Every candidate is verified against its release text, even when there is only one** (blocking, from review). Fetch the 8-K's exhibit 99.1 (press release; fall back to the 8-K main document if
  there is no exhibit 99.x) and read its first 5,000 characters:
  1. **Period.** Find every phrase of the form `(quarter|three months|period|year|fiscal year) ended <Month D, YYYY>`. The release covers the row only if the **first** such phrase is within 3 days of `E`
     (52/53-week fiscal years) **and** no later date appears in any such phrase. A bare date elsewhere in the text, or a comparative ("compared with the quarter ended ... a year ago"), does not qualify a release.
     Not satisfied: the candidate is dropped (`period not identified` if it was the only one).
  2. **Announcement date.** The dateline or the first dated line of the release (for example "SAN JOSE, Calif., May 29, 2025" or "May 29, 2025") must be on or after `E + 7 days` and on or before the 8-K's
     filing date. If found: `reported` = that date, `reported_check = verified`. If the release has no parseable date: `reported` stays blank, `reported_check = no dateline` (the filing date is still in `reported_filed`).
  3. Exactly one candidate survives steps 1 and 2 (or step 1 only, for `no dateline`): accept it. Two or more survive: `ambiguous`, `reported` blank, reason in `note`. None qualified: `none`, `period not identified`, as above. Never copy `filed` into `reported`.
  4. An 8-K can be attached to **one** row only. If two rows pick the same 8-K, both go to `ambiguous`.
- `reported_cover` = the accepted 8-K's cover `reportDate` as returned (empty if absent). If `reported`, `reported_cover` and `reported_filed` do not all agree, say so in `note` ("announced 29 May, filed 2 Jun").
- Cost: one extra request per candidate release, so a first full run is about 20 more requests per ticker. Keep the four-per-second limit and **don't re-fetch a quarter that is already `verified`**
  on later runs. Allow about 45 minutes for the first full run.
- Examples that must hold (Marvell, fiscal quarter ending 3 May 2025, 10-Q filed 30 May 2025): the 8-Ks of 6 May 2025 (too early, it is before 10 May) and 29 May 2025 exist; `reported` must be
  **2025-05-29**, `reported_check = verified`. The 2 Nov 2026 8-K (item 2.02) for the quarter ending ~31 Oct 2026 has no 10-Q yet and must not be attached to any row.
- Do not guess the market timing (before open or after close). The file holds dates only; the analysis decides.

### 2. Revenue

- Tags in order: `RevenueFromContractWithCustomerExcludingAssessedTax`, `Revenues`, `SalesRevenueNet`. USD only. Same three-month (80 to 100 day) rule, same
  earliest-filing rule, same Q4 = annual minus nine months with the same split and basis checks (`derived`), same prior-year-from-the-same-filing rule as EPS.
- `revenue_yoy_pct` is blank when the prior-year figure is missing or zero; negative revenue is treated as unknown with a note.
- Banks, insurers and other issuers that do not use these tags (for example V, BRK-B, KKR) stay blank with a reason in `revenue_note`. Don't invent a substitute tag.
- Store values in USD (not millions) so the file has one unit.

### 3. Rerun and file format

- The old header no longer matches. On reading a file with the old header, **do not stop with an error**: treat every ticker as needing a refresh and write the new header
  (keep a copy of the old file as `<name>.old` first). A first full run is now two requests per ticker plus one per candidate press release (every candidate is read), still at most four a second; allow about 45 minutes the first time.
- Update `docs/QUARTERLY_EPS.md` for the new columns and say that `fiscal_year` follows the SEC `fy` field (for a January year-end such as Marvell, the fiscal year that ends
  in January 2026 is labelled 2026).

## Reference numbers (Marvell, checked by hand on 29 Nov 2026)

`docs/codex_briefs/07_release_dates_revenue_reference.csv` has Marvell's 18 quarters (release date, revenue in USD millions, same-quarter prior-year revenue, YoY). Use it as a
test fixture alongside the existing KO and ECL references. Q4 rows are derived (annual minus nine months) and must be marked `derived=true`.

## Checks

- Tests with fake `submissions` and `companyfacts` payloads: the 6 May versus 29 May case above; **a delayed filing** (announced 27 May per the release dateline, filed 30 May: `reported` = 27 May, `reported_filed` = 30 May, note says 3 days); **a multi-item 8-K** whose cover `reportDate` is an earlier unrelated event (12 March) and whose release is dated later (`reported` = the release date, `reported_cover` = 12 March); **a lone unrelated item 2.02** in the window (an investor update, or the release of a different quarter): it must NOT be accepted, `period not identified`; **a comparative date**: a release for another period that mentions "the quarter ended March 31, 2025" only as the year-ago column must not qualify for the March 2025 row; **an unrelated item 2.02 next to the real release** (only the real one survives; if both pass, `ambiguous`); a release with no parseable date (`no dateline`, `reported` blank); one 8-K claimed by two rows; a quarter with no release 8-K; two 8-Ks in the window; a ticker whose
  `filings.recent` is too short and needs an older page; a revenue ticker with no supported tag; a Q4 derived revenue; the old-header migration.
- `python -m pytest -q` and `python -m pyflakes stockwatch/*.py dashboard.py tests/*.py` pass.
- On the PC after the run: report how many quarters ended `verified`, `no dateline`, `period not identified`, `ambiguous`, `none`; spot-check Marvell's rows against the reference file, and report how many tickers have `reported` filled for at least 15 of their quarters.

## Do not

Don't commit the CSV files, don't change any scoring, signal or threshold, and don't make the dashboard read the file.
