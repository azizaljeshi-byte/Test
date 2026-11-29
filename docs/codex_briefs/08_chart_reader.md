# Brief 8: one command that draws the pattern chart for a ticker (`stockwatch/chart_reader.py`, new)

Owner request, 29 Nov 2026. Branch `codex/chart-reader`, pull request into `claude/stock-dashboard-alerts-rr9r83`, template filled in.
Reviews: ChatGPT first, then Claude (`docs/COLLABORATION.md`). The owner merges. Methodology impact: **None** (research tool, not imported by the app; the pattern
numbers below are the owner's locked reading of the book, so copy them, don't tune them).

**Why.** Claude and the owner have been testing the chart patterns one stock at a time (cup with handle, double bottom, flat base). Each chart is built by hand in a cloud
sandbox that cannot reach Yahoo, so every stock starts with a manual price pull. The owner wants to type a ticker on his PC and get the chart.

Not the same as `stockwatch/chart_patterns.py` (research on 20/40/60-day shapes, adjusted prices). Leave that file alone; this one reads **weekly candles of as-traded prices**.

## Build

```
python -m stockwatch.chart_reader PODD [EXR ECL ...] [--prices data/price_cache_5y.pkl] [--eps data/quarterly_eps.csv] [--out charts] [--months 60]
```

- **Prices:** the file from brief 6 (`stockwatch/price_cache.py`, `dict[ticker] -> daily Open/High/Low/Close/Volume`, as traded). Build **weekly** candles from the daily bars:
  Monday to Friday, labelled with the Friday date, Open = first, High = max, Low = min, Close = last, Volume = sum. An **unfinished week** (its Friday has not passed in New York, per `data.us_session`, and the last saved day is not that Friday) is **shown on the chart as it stands but is never used to confirm anything**: the pattern reader only sees completed weeks. If the unfinished week trades above a pivot, the label says `above the pivot this week (unfinished, not a buy yet)`; it becomes `BUY` only if the week closes above it. Never give a BUY a future Friday date.
  A ticker missing from the file, or with under 60 weeks of history, prints why and is skipped (never charted from zeros or copied bars). If brief 6 is not merged yet, build against the
  fixtures and a small loader that is easy to swap.
- **S&P 500 panel:** SPY from the same file, weekly candles (fixture `fixtures/SPY_weekly.csv` shows the shape).
- **Earnings strip:** from `data/quarterly_eps.csv` (brief 5; if brief 7 is merged use `reported` as the placing date). When `reported` is blank (brief 7 allows that), place the dot on `filed` as a **hollow dot labelled "(filed)"** and say so in the strip's footnote: never drop a quarter silently and never present a filing date as a release date. Before brief 7 is merged every dot is hollow and the footnote says "placed on the 10-Q/10-K filing date". Diluted GAAP EPS per quarter against the same
  quarter a year earlier. YoY is **unknown** (grey, "n/a", never 0) when last year's EPS is zero or negative or missing. Dots clipped at +/-38% on the strip but labelled with the real number.
  Thin line right above the candles.
- **Output:** `charts/<TICKER>_weekly_<last week date>.png` (add `charts/` to `.gitignore`). Also print and save the report described in the next section. Several tickers in one call produce one PNG each and one combined summary.
- `matplotlib` is needed (add to the dev requirements if it is not there). Use the `Agg` backend; the command must work with no display.

## The three patterns

Reference code from the working session is in `docs/codex_briefs/08_chart_reference/` (`pscan.py` = chart and cup reader, `flat.py`, `dbl.py`, `earn.py`). It ran in the working session, but it is research code
(`exec` tricks, paths into the sandbox; the data loader `candles.py` is not included, use the fixtures instead): **port the logic, don't copy the structure**. Port every number as it is.

1. **Cup with handle** (`cups_all` in `pscan.py`). Source: *How to Read Charts Like a Pro* pp. 112 to 117. Every book number is a **band, not a wall**: inside the book's range = fits,
   just outside = "near the edge" (still counts, listed on the chart and in the table), far outside = rejected. The owner insisted on this: a 10% deep cup must not be dropped because the book says 12%.
   The `BOOK` dict holds the bands (fit, then near-edge): cup length 7 to 65 weeks (near 5 to 80); depth 12 to 33% (near 8 to 40%); right rim regained at least 90% of the fall (near 70%);
   right rim above the left rim by at most 8% (near 15%); prior rise at least 30% (near 20%), counted from the lowest low in the 104 weeks before the left rim, shown as unknown when there is
   less than 26 weeks of history; handle 2 to 8 weeks (near 1 to 12); handle drop at most 12% (near 17%); handle low in the upper half of the cup (near: up to 15% of the depth below the mid-point);
   handle closes above the 10-week average (near: up to 3% below). A pattern with any check outside its near band is rejected. **Both ends of each band are inclusive** (exactly 40.0% deep is accepted as near-edge; 40.1% is rejected). The numbers are the owner's; if a test needs a boundary case, use the number as written here.
   **Buy = the first weekly close above the handle high** (the pivot), within 8 weeks of the handle; volume of that week against the previous 10-week average is reported (1.2x or more is the book's
   good sign) but does not decide whether it is a cup **or whether it is a BUY**. **The owner's decision (29 Nov 2026): BUY stays the first completed weekly close above the pivot, and a buy on less than 1.2x volume is flagged, not dropped**: the chart label reads `BUY $x (low volume 0.8x)` instead of `BUY $x (1.4x vol)`, and the report's cups table and forming line carry the same `low volume` flag. A cup with no completed weekly close above the pivot yet is **forming** (no buy). One cup per left rim (the one with the highest pivot before the first buy),
   one per right rim.
2. **Double bottom** (`dbl.py`, constant `P`) and 3. **flat base** (`flat.py`, constant `FLAT`): port unchanged. (The 5 to 16 week gap in `P` is known to be too strict and the owner will
   decide when to change it; do not change it here.)

**Pattern reader** (`resolve` in `pscan.py`): priority cup with handle, then double bottom, then flat base. Where two patterns cover 50% or more of the same stretch, show the higher
priority one and add "also reads as: ..." to its label. Two patterns of the same kind hide each other only if one lies 85% or more inside the other. **A cup that is still forming is never
hidden behind an older cup.**

## The chart (the owner's standing rules, all of them)

Five panels, top to bottom: S&P 500 candles with its 40-week average; earnings strip; price candles with the 10-week average; weekly volume; relative strength against the S&P 500.
- Candlesticks only, weekly, green up / red down.
- S&P 500 on top with market corrections marked: red band for a fall of 10% or more from the peak, amber for 5 to 10%, labelled with the size, across **all** panels.
- Volume: bars at 1.2x the previous 10-week average or more get an orange edge and the ratio printed; 2x or more get a black edge and a star under the candle.
- Every pattern is labelled on the price panel: marked lows (triangles), rims (dots), dotted cup outline, dashed pivot line, a box with `CUP #n: BUY $x` (or `forming, pivot $x`), size and
  "also: ..." notes. A `*` after the number means a book range is only near its edge. Keep the label short; the details go in the printed table, not the chart. Stagger label heights so they do not overlap.
- Title says the ticker, the window, "pattern reader + quarterly EPS" and which patterns are marked.

## The report after each chart (same as Claude's)

Each chart comes with a short text report, printed and saved as `charts/<TICKER>_report_<last week date>.md`. It is what the owner gets from Claude after every chart, in plain English, tables first,
facts only (the program gives no advice and does not rank cups; the owner reads and decides). Sections, in this order:

1. **Headline** (one line): ticker, last completed week, last close, stock vs S&P 500 over the chart window (`APD +7% vs S&P 500 +85%`).
2. **Forming now** (only when a cup is still forming; otherwise one line "no cup forming now"). Table: pivot, last close, distance to the pivot in %, cup (weeks, % deep), handle (weeks, % deep),
   prior rise %, book checks ("all inside range" or the near-edge list), and the line "Buy needs a completed weekly close above $X; 1.2x volume or more is a supporting sign" (the same rule as the chart: BUY is the first completed weekly close above the pivot, volume is reported beside it and flagged `low volume` under 1.2x). Same for a forming flat base.
3. **Cups found** (all of them, oldest first). Table: left rim, bottom, right rim (dates), size (weeks, % deep), handle (weeks, % deep), buy week and pivot (or "forming"), buy-week volume
   against the 10-week average (x), near-edge flags. Then, for each cup with a buy, **what happened after**: close of the last completed week against the buy close in %, and the biggest fall from the
   buy close before the next high (a plain number, no judgement).
4. **Other patterns** found (double bottom, flat base): one row each with dates, pivot or buy price and status (`break`, `broke down`, `no breakout`, `forming`).
5. **Also reads as** notes where patterns overlap.
6. **Strength and earnings**, two or three lines: the relative-strength line against the S&P 500 now against 13 and 52 weeks ago (up or down, with the numbers); the last four quarters' EPS and YoY
   (unknown shown as "n/a", dates labelled "(filed)" when `reported` is blank); a warning line when any shown EPS is negative or a YoY swing is beyond +/-200% ("reported GAAP; one-off charges can distort this").
7. **Data notes**: price source file and its last date, weeks of history, anything skipped and why (never silent).

Keep it short enough to read on a phone: tables, no paragraphs longer than two lines. Wording for statuses and flags is exactly the wording used on the chart. The same report for several tickers is
printed one after the other, then a final "forming now" table across all of them (ticker, pivot, last close, % below the pivot, weeks, flags) sorted by distance to the pivot.

Test it: for the IEX, PODD and APD fixtures the report must contain the expected rows (compare the cup table against `expected_cups.csv`), the forming-now row for APD (pivot 324.00, 9 weeks, 17.5% deep,
handle 3 weeks, 8.5% deep, prior rise 37.0%), "no cup forming now" for IEX and PODD, and the after-buy numbers computed from the fixture's closes.

## Checks

- Fixtures in `08_chart_reference/fixtures/` (weekly bars for IEX, PODD, APD, MRVL, T, SNAP, plus SPY) and `08_chart_reference/expected_cups.csv`: the cups your port finds on each fixture must match
  the expected file row for row (dates, pivot to the cent, weeks, depth to one decimal, near-edge flags).
- Unit tests for the bands, with a tiny synthetic series each: a 10% deep cup is accepted and flagged `cup depth`; exactly 40.0% deep is accepted and flagged, 45% deep is rejected; right rim 9% above the left is accepted and flagged,
  20% above is rejected; handle low under the mid-point by 10% of the depth is accepted and flagged; a handle closing 5% under the 10-week line is rejected; a close above the pivot is the buy, a close
  below keeps it forming; fewer than 26 weeks before the left rim gives prior rise "unknown", not a rejection; a forming cup stays visible when an older cup lies inside it.
- A test that builds weekly candles from a few weeks of fake daily bars (week boundaries, a short week, the current partial week).
- Partial week: on a Tuesday the week's candle trades above the pivot; the reader must report **forming** and the unfinished label, not BUY. Then the same week closes below the pivot on Friday: still forming. Then it closes above: BUY, dated that Friday.
- **Report and chart agree:** a completed breakout week on 1.0x volume is `BUY` on the chart and in the report, with the volume shown as 1.0x and the `low volume` flag in both places, never `not a buy` in one and `BUY` in the other.
- A smoke test that charts one fixture to a temp folder and checks that the PNG exists.
- `python -m pytest -q` and `python -m pyflakes stockwatch/*.py dashboard.py tests/*.py` pass. Tests need no network.
- On the PC after merging: run `python -m stockwatch.chart_reader PODD EXR ECL APD IEX`, and compare by eye with the charts the owner already has in his Drive folder `Study results\Charts`.

## Do not

No network calls in the command or the tests, no changes to scoring, signals or thresholds, don't import this module from the dashboard or the agent, don't commit generated charts, and don't change any
number in `BOOK`, `P` or `FLAT` without the owner asking.
