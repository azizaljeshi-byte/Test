# Quarterly diluted EPS on your PC

This is a standalone data collector. It does not change or feed the dashboard,
scores, calls, alerts or paper accounts.

From the repo folder on Windows, install the existing requirements in your
virtual environment. Set SEC_USER_AGENT in your Windows user environment to your
own name and contact email; keep its value private. Open a new terminal afterward.

Start with the reference companies:

```powershell
.venv\Scripts\python.exe -m stockwatch.quarterly_eps --out data/quarterly_eps.csv --tickers KO,ECL
```

Then collect the bundled S&P 500 by omitting --tickers. Rerun the same command to
resume. Previously verified release dates are reused; use --refresh to verify them
again. Companyfacts still refreshes to discover newly filed quarters, and
unresolved release dates are retried. Failed/no-tag tickers remain in quarterly_eps_unknown.csv and are retried
on a later run. A failed refresh keeps the old output for that ticker.

Each completed ticker is checkpointed using a temporary file and an atomic
replacement. Keep the CSV between runs and run only one collector against it.
Companyfacts and submissions JSON use sec._get; candidate release text uses the
same SEC identification and shared request slots. All collector requests run
sequentially and are paced at no more than four starts a second. The bundled CIK mappings
need no download; an explicit non-member ticker can trigger sec.cik_for's existing
ticker-map lookup. Do not run several SEC download jobs at once: SEC's limit
covers all requests from your connection.

The final summary reports coverage, unknown tickers and top reasons, fetched and
skipped counts, and derived Q4 rows out of Q4 rows with known EPS. Save that summary
when reporting the real run. Live coverage is not established by offline fixtures.

## Reading the output

Rows start in fiscal 2022. The reference's ECL 2021 Q4 is used as a comparative,
but is outside the requested output range. Dates are real period ends from the
facts, not assumed calendar quarter ends. Verified release dates place points on charts; unverified filing-date proxies
must be labelled as such.

The first available filing supplies a quarter's EPS. Later restatements do not
replace it. Its comparison uses a year-earlier quarter from the same accession,
never last year's saved output. Missing or nonpositive prior EPS gives blank YoY
with a reason; genuine zero EPS and zero percent growth remain valid numbers.

Q4 uses a direct three-month fact when available in the original annual filing.
Otherwise it subtracts nine-month EPS from annual EPS and marks derived=true.
If nine months comes from an earlier Q3 filing, the collector requires matching
overlapping EPS contexts or stable diluted-share denominators, and rejects
observed splits, revisions or large denominator changes. Insufficient evidence
leaves Q4 unknown. It never divides an old EPS by an assumed split factor.

Derived Q4 comparisons pair current/prior annual facts in the same 10-K with
current/prior nine-month facts in the same selected Q3 filing (or in that 10-K
when available). They never substitute the previous year's output. Derivation
is the brief's annual-minus-nine-month convention; weighted-average diluted
shares can make this differ from a separately reported three-month EPS.
Derived rows and their notes must stay distinguishable from direct facts.

Supported tags, in order, are EarningsPerShareDiluted,
EarningsPerShareBasicAndDiluted and
IncomeLossFromContinuingOperationsPerDilutedShare. Only USD/shares is used.
An unsupported issuer, missing CIK or blocked SEC response is listed in the
unknown CSV. Missing numbers are empty fields, never invented zeroes.

Keep generated CSVs private and out of commits. The default data/quarterly_eps.csv
and data/quarterly_eps_unknown.csv paths are ignored by Git. A custom --out path
has a matching <stem>_unknown.csv beside it; use a private folder for custom paths.

## Verified release dates and revenue (brief 7)

The additional columns are `reported`, `reported_filed`, `reported_cover`,
`reported_check`, `revenue`, `revenue_prior_year`, `revenue_yoy_pct`,
`revenue_tag` and `revenue_note`. `fiscal_year` follows the SEC `fy` field: a
Marvell fiscal year ending in January 2026 is labelled 2026.

`reported` is read only from the press release's own dateline, after checking
that the release identifies the quarter's period end. Every candidate item 2.02
8-K is checked, including a lone candidate. The 8-K filing date is kept in
`reported_filed`; the cover's earliest-event date is metadata in
`reported_cover`. Neither substitutes for an unknown announcement date.

Release status is `verified`, `no dateline`, `period not identified`,
`ambiguous` or `none`. Unsupported date formats or unclear period statements
remain unknown. The parser checks the first 5,000 visible text characters and
uses the release's first period phrase, with the brief's three-day fiscal-end
tolerance, rejecting comparative-only matches and later period dates. It does
not infer before-open or after-close timing. A release cannot belong to two
quarter rows. Failed or unreadable candidate releases prevent verification.

Revenue uses USD facts, in preference order:
`RevenueFromContractWithCustomerExcludingAssessedTax`, `Revenues`,
`SalesRevenueNet`. Values are dollars, not millions. Selection, fiscal-quarter
labelling, earliest-filing and same-filing year-ago comparisons follow the EPS
rules. Q4 uses annual minus nine months with the same conservative split/basis
checks; derived revenue is identified in `revenue_note`. Unsupported tags,
missing facts or negative revenue stay blank with a reason. Zero prior revenue
has blank growth. EPS and revenue remain separate measures.

On the first run after upgrading, an original-header CSV is copied byte for
byte to `<name>.old`, then all existing tickers and selected tickers are
refreshed under the new header. Keep that backup private too. Unknown headers
are refused; an existing, different backup is never overwritten. The default
backup is ignored by Git. All files use atomic replacement checkpoints.

A full run now makes a companyfacts and submissions request per ticker, older
submissions-page requests as needed, and a complete SEC submission text request
for each candidate release. Reading the complete submission locates its actual
EX-99.1 without guessing filenames or fetching a separate archive index. Other
99.x exhibits are used only when unambiguous; the main 8-K text is the fallback
when no 99.x exhibit exists. One shared serial clock paces all collector requests
to at most four starts per second, with the existing shared SEC slot limit.
Allow about 45 minutes initially; actual time depends on SEC responses.

On later runs, companyfacts refreshes to discover new quarters, but verified
quarters keep their release dates and their exhibits are not re-downloaded
unless `--refresh` is used. If all returned quarters are already verified, the
submissions request is skipped too (counted in the summary as `skipped`).
Unresolved quarters are retried. A failed companyfacts
refresh preserves that ticker's output. The summary includes counts by release
status and tickers with at least 15 release dates. Check MRVL against the
committed reference after the first real PC run. Offline tests do not establish
live SEC coverage or validate the hand-checked reference against live filings.
