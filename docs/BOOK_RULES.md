# Book rules: the chart reader's rulebook

Read this before every chart test or pattern change. It is the single place for what the owner and Claude have agreed. The numbers live in code (`stockwatch/chart_reader_patterns.py`: `BOOK`, `READ`; `docs/codex_briefs/08_chart_reference/`: `P`, `FLAT`). If this file and the code disagree, the code is what runs: say so and fix whichever is wrong. Last updated 1 Dec 2026.

## How we work
- Follow the book strictly. Never invent rules from hindsight. A first entry needs confirmation (a breakout) first.
- The book's numbers are soft: flag a pattern that is just outside a range, do not reject it. The near-edge bands do that job; keep them until outcomes say otherwise (see open items).
- Notes and flags are information only. They never remove a cup and never change BUY.
- Test one stock at a time. Few words, tables, plain English; the owner reads on a phone.
- Name tasks Codex could take. Pull requests go through branches; the owner merges.
- Missing data is "unknown", never zero.
- Lists of tickers go out as one comma-separated line plus a text file.

## Chart (every chart, all of these)
- Weekly candlesticks only, green up and red down. Weeks are Monday to Friday, labelled with Friday. Only completed weeks (New York clock) reach the reader; the unfinished week is shown shaded and never confirms anything.
- Five panels: S&P 500 on top with its 40-week average; quarterly earnings strip; price with the 10-week average; weekly volume; relative strength against the S&P 500.
- Market corrections marked across all panels: red band for a fall of 10% or more from the peak, amber for 5% to 10%, with the size.
- Volume: 1.2x or more of the previous 10-week average gets an orange edge and the ratio; 2x or more gets a black edge and a star.
- Every pattern is labelled on the chart: marked lows, rims, dashed pivot line, a boxed note `BUY $x` or `forming, pivot $x`, size, and "also: ..." where patterns overlap. `*` means a range is only near its edge.

## Pattern status
| Pattern | Status |
|---|---|
| Cup with handle | Closed 1 Dec 2026: rules, notes, tests and 10-week note done |
| Saucer with handle | Closed 1 Dec 2026: same pattern as the cup, label only (see below) |
| Double bottom | Next to review against the book; gap limit open |
| Flat base | Next after the double bottom |
| Others (4 or 5 more) | Not started; owner supplies the book pages |

One pattern at a time: finish and close a pattern before starting the next. Each pattern gets a section here, a detector with tests on reference examples, a chart label, and a line in the overlap order.

## Cup with handle
| Check | In range | Near edge (flagged) |
|---|---|---|
| Cup length | 7 to 65 weeks | 5 to 80 |
| Cup depth | 12% to 33% | 8% to 40% |
| Right side regained | 90% of the fall | 70% |
| Right rim over left rim | up to +8% | up to +15% |
| Prior rise | 30% or more | 20% or more |
| Handle length | 2 to 8 weeks | 1 to 12 |
| Handle drop | up to 12% | up to 17% |
| Handle low | upper half of the cup | up to 15% of the depth below the mid-point |
| Handle closes vs 10-week line | above | up to 3% below |

- **Pivot** = the handle high, the resistance to break.
- **BUY** = the first completed weekly close above the pivot, within 8 weeks of the handle. Volume does not decide it. A wick above that closes back below does not count.
- **Volume label** on the BUY: `strong volume Nx` at 1.2x or more, `light volume Nx` below 1.2x (against the previous 10-week average). Flag only.
- One cup per left rim and per right rim. A forming cup is never hidden behind an older one.

## Saucer with handle
The book describes it as the cup with handle stretched over a longer period, so the pattern is shallower (Jack Eckerd, April 1967, about 50 weeks). Same detector, same rules, same BUY, same notes. Only the name changes: a cup of **40 weeks or more** is labelled "saucer with handle" (chart label `SAUCER #n`, report type "Saucer"); shorter is "cup with handle". The 40-week split is the owner's working number, not from the book; revise with testing (`READ["saucer_weeks"]`). Of 2,420 cups found across the S&P 500 on 30 Nov 2026, 219 (9%) are 40 weeks or more.

## Cup notes (information only)
| Note | Rule |
|---|---|
| Handle lows | Flat or rising (no weekly low more than 1% under the first handle week's low) = wedging, the book calls it high risk. Drifting down is what the book wants. Under 3 handle weeks: too short to judge |
| Tight area | Longest run of weeks closing within 1.5% of the previous close; 3 weeks or more = yes |
| Handle dry-up | Lowest of the last 3 handle weeks at or under 0.75x the prior 10-week average = yes |
| Volume at the turn | Biggest week in the 4 weeks off the cup low at 1.5x or more = yes |
| Up and down volume | Count of up-close and down-close weeks on above-average volume over the base |
| Buy zone | Buy close up to 5% over the pivot = in the buy zone; 5% to 10% = extended; over 10% = too late |
| Market note | Handle fell more than 12% while an S&P 500 pullback was marked: say the drop may come from the market |
| 10-week line | Forming cups only: last close above, right around (within 2%) or below the 10-week average; "same area as pivot" when the average sits at the pivot. A note, not a buy or add rule |

## 10-week line (every pattern)
- The 10-week average is drawn on the price panel for every chart.
- For any forming pattern, the report says whether the last completed close is above, right around (within 2%) or below the 10-week average. When the average sits at the pivot (within 2%), it says "same area as pivot" and only the pivot note applies.
- Book source: the Stop & Shop 1982 page shows adds on big volume and on the 1st and 2nd pullback to the 10-week line after a buy. We only show where price sits against the line. No add rule, no buy on a pullback.
- Inside the cup rules the 10-week line is also the handle check: handle closes above it (near edge up to 3% below).

## Double bottom
Constant `P`: low points confirmed over 3 weeks each side; second low within 5% of the first; the two lows 5 to 16 weeks apart; the middle peak at least 8% above them; a decline of 15% or more before the first low (26-week lookback); the break is the first close above the middle peak within 12 weeks; a third, lower low breaks the W.

## Flat base
Constant `FLAT`: 3 to 40 weeks, high-to-low depth within 15%, after a prior advance of 20% or more (26-week lookback), break within 8 weeks, volume 1.2x as the supporting sign.

## Overlaps
Priority: cup with handle, then double bottom, then flat base. When two patterns cover 50% or more of the same stretch, show the higher one and add "also reads as". Same-kind patterns hide each other only when one lies 85% or more inside the other.

## Group and strength (every report)
- Strength rating 1 to 99: 0.4 x the last quarter's price ratio plus 0.2 x each of the three earlier quarters (IBD-style weighting), ranked against the S&P 500 stocks in the price file. Needs a year of history, else unknown.
- Rank in sector and in industry (GICS) by the same score; industry group rank for industries with at least 4 stocks, by the average score; smaller industries are "not ranked".
- Accumulation/distribution A to E: up-day volume minus down-day volume over 13 weeks, as a share of total volume, graded by quintile across the S&P 500 stocks.
- Information only. Tickers outside the S&P 500 file (for example QTWO) get a strength rating but sector and industry are unknown.

## Earnings strip
Quarterly EPS year over year. A solid dot uses a verified release date; a hollow "(filed)" dot uses the 10-Q or 10-K filing date. Missing or zero prior EPS = unknown growth. GAAP EPS can include one-offs; say so.

## Deliberately not done
- No add, sell or exit signals. The Stop & Shop page shows adds on big volume and on the 1st and 2nd pullback to the 10-week line; for now only the 10-week note above exists.
- Not adopting the book's 40% to 50% breakout-volume rule; the weekly 1.2x label stays.
- No daily breakout-day volume figure.
- Dry-up at the cup low was dropped (it showed on only 3 of 25 reference cups).
- "Wide and erratic" warning: held until it can be tested against outcomes.

## Open items
- Near-edge bands: kept as they are (decided 1 Dec 2026). They reproduce all 25 reference cups; narrowing each limit by about 10% lost 10 of 25. Revise a band only when test outcomes show near-edge cups do worse. A cup past the near edge is still dropped silently.
- Double-bottom gap of 5 to 16 weeks is known to be too strict; the owner decides when to change it.
- Whether to flag cups with a 17% to 30% handle drop that overlap a market pullback, or keep the note only.
- Earnings release dates: about 65% usable; brief for the rest depends on `--explain` output.

- Fundamentals block (parked by the owner until the patterns are done): annual sales, margins and growth for the last 3 to 4 years from SEC or Yahoo, compared with the current year's quarterly growth. Revenue already sits in `quarterly_eps.csv`; annual margins would need new SEC pulls (brief for Codex).
- EPS Rating and SMR (sales, margins, ROE) depend on that fundamentals work.

## Running a test
`python -m stockwatch.chart_reader TICKER --prices data/price_cache_5y.pkl --eps data/quarterly_eps.csv --out charts`. Offline; reads the local price file (S&P 500 plus SPY and any `--extra` tickers). Output: a weekly PNG and a Markdown report per ticker, then the forming-cup table. Check the result against this file before sending it.
