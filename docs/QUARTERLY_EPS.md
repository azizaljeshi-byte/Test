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
resume. Tickers already in the output are skipped; use --refresh to fetch them
again. Failed/no-tag tickers remain in quarterly_eps_unknown.csv and are retried
on a later run. A failed refresh keeps the old output for that ticker.

Each completed ticker is checkpointed using a temporary file and an atomic
replacement. Keep the CSV between runs and run only one collector against it.
The collector sends one companyfacts request per fetched ticker through sec._get,
sequentially and paced at no more than four a second. The bundled CIK mappings
need no download; an explicit non-member ticker can trigger sec.cik_for's existing
ticker-map lookup. Do not run several SEC download jobs at once: SEC's limit
covers all requests from your connection.

The final summary reports coverage, unknown tickers and top reasons, fetched and
skipped counts, and derived Q4 rows out of Q4 rows with known EPS. Save that summary
when reporting the real run. Live coverage is not established by offline fixtures.

## Reading the output

Rows start in fiscal 2022. The reference's ECL 2021 Q4 is used as a comparative,
but is outside the requested output range. Dates are real period ends from the
facts, not assumed calendar quarter ends. The filing date places each point on
the future chart.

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
