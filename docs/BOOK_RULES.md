# Book rules: the chart reader's rulebook

Read this before every chart test or pattern change. It is the single place for what the owner and Claude have agreed. The numbers live in code (`stockwatch/chart_reader_patterns.py`: `BOOK`, `READ`; `docs/codex_briefs/08_chart_reference/`: `P`, `FLAT`). If this file and the code disagree, the code is what runs: say so and fix whichever is wrong. Last updated 1 Dec 2026.

## How we work
- Follow the book strictly. Never invent rules from hindsight. A first entry needs confirmation (a breakout) first.
- The book's numbers are soft: flag a pattern that is just outside a range, do not reject it (the code still rejects past the near band; see open items).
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
| Double bottom | Closed 1 Dec 2026: handle, forming, undercut and volume notes done; gap widened |
| Flat base | Built 2 Dec 2026, awaiting owner tests |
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
- **BUY** (changed 2 Dec 2026, owner's decision, option C). The book buys as price trades up through the pivot, so the steps are:
  1. **Pivot hit (daily)**: the first day after the pivot was set whose high is above it. This is the buy point, at the pivot price (the open if it gapped above). The label says `BUY $pivot` and shows the date.
  2. **Daily close**: the first day from the hit that closes above the pivot, or around it (within 1% under; a working number, not the book's).
  3. **Weekly close**: the first completed weekly close above the pivot, within 8 weeks of the handle. This stays the final confirmation, and a wick that closes back below does not confirm.
  Hit-day volume is shown against the 50-day average (the book looks for about 40% to 50% more; flag at 1.4x). Flag only. The weekly 1.2x label stays. The hit is shown for cups, saucers, double bottoms and flat bases that are forming or broke out; the weekly rules decide which patterns exist.
- **Volume label** on the BUY: `strong volume Nx` at 1.2x or more, `light volume Nx` below 1.2x (against the previous 10-week average). Flag only.
- One cup per left rim and per right rim. A forming cup is never hidden behind an older one.

## Cup notes (information only)
| Note | Rule |
|---|---|
| Handle lows | Flat or rising (no weekly low more than 1% under the first handle week's low) = wedging, the book calls it high risk. Drifting down is what the book wants. Under 3 handle weeks: too short to judge |
| Tight area | Longest run of weeks closing within 1.5% of the previous close; 3 weeks or more = yes |
| Handle dry-up | Lowest of the last 3 handle weeks at or under 0.75x the prior 10-week average = yes |
| Volume at the turn | Biggest week in the 4 weeks off the cup low at 1.2x or more = yes |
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
Book (pages 123 to 127): a W with points A (left peak), B (first low), C (middle peak), D (second low), and optionally E (handle high) and F (handle low). The second low should match the first or, in almost all cases, clearly undercut it by a little (a shakeout of weaker holders); failing to undercut makes a faulty "almost" double bottom, more failure-prone. Depth and length are similar to a cup. The pivot is the middle peak C, a little below the left peak A; with a handle, the handle high E is the pivot. The charts show volume drying up at the bottoms and rising on the turn, and often 3 weeks of tight closes.

How the reader follows it (everything below is a note or flag unless stated):
- Detection: swing lows 3 weeks each side; the second low within 5% of the first; the middle peak at least 8% above the lows; a 15% or larger fall from the left peak (26-week lookback); the two lows 4 to 80 weeks apart (the old 5 to 16 week limit was too strict). A third, lower low breaks the W. One W per trigger: the shortest base.
- Pivot and BUY: pivot is the handle high when there is a handle, else the middle peak. BUY is the first completed weekly close above the pivot, within 12 weeks of the second low.
- Handle: same soft bands as the cup handle (regained 70% or more of the fall from C to D, 90% in range; 1 to 12 weeks, 2 to 8 in range; drop up to 17%, 12% in range).
- Forming: a W past its second low with the pivot not yet broken is shown as forming, with its pivot and the distance to it.
- Undercut note: how far the second low is below (undercut, as the book expects) or above (no undercut, almost double bottom) the first. Note only.
- Middle peak vs left peak: how far below (the book: a little below) or above. Note only.
- Length and depth are measured against the cup's bands (length from the left peak to the pivot or last week): near-edge or outside the cup range is flagged, never a reason to drop the W.
- Same volume notes as the cup, at both lows and at the turn off the second low: dry-up (lowest of the 3 weeks around a low at 0.75x or less of the prior 10-week average), turn volume (1.2x or more in the 4 weeks after), tight closes (3 weeks or more), up and down volume weeks, buy zone.

## Flat base
Constant `FLAT`: 3 to 40 weeks, high-to-low depth within 15%, after a prior advance of 20% or more (26-week lookback), break within 8 weeks, volume 1.2x as the supporting sign.

## Overlaps
Flat base from the book pages (2 Dec 2026; the owner's words on length):
- Depth: hard limit 15% high to low (book: 10% to 15%).
- Length: the book says 5 to 7 weeks; the owner accepts 3 to 7. 5 to 7 is the clean range; 3 to 4 is flagged "short". Longer is welcome (10 Dec 2026, owner; Deere 1935 shows a 25-week base): a base over 7 weeks gets a strength note "long base, N weeks" and no warning, up to 40 weeks, as long as it stays within the 15% depth. A longer base is more reliable than a shorter one. Never rejected.
- Prior advance: 20% or more (book). 15% to 20% is kept and flagged. Missing advance below 15%: not shown.
- Second stage: a note says whether it follows a cup, saucer or double bottom in the last 26 weeks.
- Tight closes (1.5%) and volume dry-up (lowest week against the ten-week average before) are notes, not filters. The old flag "volume higher than before the base" was removed on 2 Dec 2026: volume in a base is fine unless it is heavy on price going down.
- Buy point: base high. Breakout volume and the daily pivot hit follow the BUY rule above.
- Square-box note when the base is 4 to 7 weeks and within 15%.
- Starts at its own high (2 Dec 2026): if a higher peak in the 8 weeks before the window puts the drop from that peak over 15%, it is a pullback, not a flat base, and is not shown (NUE Feb to Apr 2026: 14.4% from the window's own high, 21.2% from the 13 Feb peak). The 8 weeks is a working number.
- Known limit: the window is the longest stretch within 15%, so it can include the last weeks of the advance and read longer than the sideways part.

Priority: cup with handle, then double bottom, then flat base. When two patterns cover 50% or more of the same stretch, show the higher one and add "also reads as". Same-kind patterns hide each other only when one lies 85% or more inside the other.

## Earnings strip
Quarterly EPS year over year. A solid dot uses a verified release date; a hollow "(filed)" dot uses the 10-Q or 10-K filing date. Missing or zero prior EPS = unknown growth. GAAP EPS can include one-offs; say so.

## Deliberately not done
- No add, sell or exit signals. The Stop & Shop page shows adds on big volume and on the 1st and 2nd pullback to the 10-week line; for now only the 10-week note above exists.
- Breakout-day volume now shown from daily bars against the 50-day average (flag at 1.4x); the weekly 1.2x label stays.
- Dry-up at the cup low was dropped (it showed on only 3 of 25 reference cups).
- "Wide and erratic" warning: held until it can be tested against outcomes.

## Open items
- Detection still drops a pattern outside the near band; the owner wants soft bands. Decide how to show those.
- Double bottom: the 4 to 80 week gap and the shortest-base choice are working settings; revise against outcomes. The forming W needs 3 weeks after the second low to confirm it as a swing low.
- Whether to flag cups with a 17% to 30% handle drop that overlap a market pullback, or keep the note only.
- Earnings release dates: about 65% usable; brief for the rest depends on `--explain` output.

## Running a test
`python -m stockwatch.chart_reader TICKER --prices data/price_cache_5y.pkl --eps data/quarterly_eps.csv --out charts`. Offline; reads the local price file (S&P 500 plus SPY and any `--extra` tickers). Output: a weekly PNG and a Markdown report per ticker, then the forming-cup table. Check the result against this file before sending it.

## Volume strength points (2 Dec 2026, owner's reading of the book's charts)
Two plain plus points on cups, double bottoms and flat bases. Notes only: they never reject a pattern or change a score.
| Point | Rule |
|---|---|
| Dry-up while the price holds steady | Lowest week in the handle or base at 0.75x the prior ten-week average or less (the existing dry-up number) |
| Volume up with price up just before the breakout | In the last three weeks before the breakout week (or the last three completed weeks, when still forming): a week that closed up and traded at 1.0x its ten-week average or more. Working number: the book's charts show some of these at the average line, so no 1.2x is needed. |
Absent points are not warnings. Volume in a base is fine unless it is heavy on price going down (not built; the up and down volume week counts remain).

### Strength point: held steady in a market pullback
Owner's rule: if the stock held steady while the S&P 500 pulled back (especially the most recent one), the stock is holding up well.
- Pullbacks counted: S&P 500 weekly-close falls of 8% or more that overlap the pattern's weeks. **Working number, not from the book.**
- "Held steady": the stock's weekly close fell no more than a quarter of the S&P's fall, or rose. **Working number.**
- If the stock fell with the market in any of those pullbacks, no point. Otherwise the latest one is named in the note.

## High tight flag (book pages 131 to 136)
Book: a stock runs up 100% to 120% or more in about 4 to 8 weeks (the flagpole), then goes sideways 3 to 5 weeks, correcting no more than 10% to 25% from the top. Rare, the strongest pattern, risky. Volume is high in the run-up, dries up in the flag, and rises on the breakout. Tight closes are a bonus. Buy point: above the top of the flag.
Owner: no hard numbers. Every range only raises a flag; nothing is rejected inside the working limits.

| Part | Book | Reader |
|---|---|---|
| Run-up | 100% to 120%+, 4 to 8 weeks | kept from 75% (**working number**; owner 11 Dec 2026: the book says generally 100% but its examples run about 75% to 120%), looked for in the 10 weeks before the flag (**working number**); flagged under 75% or outside 4 to 8 weeks |
| Flag length | 3 to 5 weeks | 3 to 10 weeks kept (**working number**); flagged outside 3 to 5 |
| Flag depth | 10% to 25% from the top | kept to 30% (**working number**); flagged over 25% |
| Flagpole top | the pivot | pivot = the run-up's top; buy rules as for every pattern (pivot hit, daily close, weekly close) |
| Volume | dry-up in the flag, up on the breakout | the same strength notes as the flat base |
It outranks a flat base over the same weeks; the chart labels it and notes "also reads as a flat base". A slow climb is not a flagpole.

## Base on top of a base (book pages 136 and 137)
Book: late in a bear market a strong stock breaks out of a base but cannot gain the normal 20% to 30% because the market falls again. It builds a second base just above the first while the market keeps making lows, and is often one of the first to a new high when the market turns. Ascend, Oracle and Coca-Cola show a tight flat base on the 10-week line (3 to 5 weeks of tight closes), buy at its breakout, volume up. It is a position, not a new shape. Owner: no hard numbers.

| Part | Book | Reader |
|---|---|---|
| First base | any base that broke out | a detected cup, double bottom or flat base with a breakout |
| Second base | flat, tight, just above the first | a flat base starting within 26 weeks of that breakout (**working number**), top above the first pivot, low no more than 10% under it (**working number**) |
| Advance in between | under the normal 20% to 30% | kept to 30% (**working number**); flagged over 20% |
| Market | falling or making new lows | an S&P 500 pullback of 8% or more overlapping (**working number**); none = not marked |
| Buy | breakout of the second base | the usual pivot hit, daily close, weekly close |
Label: "flat base (base on base)" with a note naming the first base and the S&P 500 pullback. Tight closes and volume notes are the flat base's own.

## Ascending base (book pages 138 and 139)
Book: midway along a move up, after a run off an earlier base, a stock makes three pullbacks of 10% to 20%, each low higher than the one before (A, B, C), usually while the market is declining. Examples run 11 to 14 weeks (Boeing 13, Redman 11). Volume rises toward the breakout. Buy point: as soon as the stock makes a new price high after the third pullback. Titanium Metals shows 3 higher lows and 3 higher highs. Owner: no hard numbers; ranges only raise flags.

| Part | Book | Reader |
|---|---|---|
| Swing | a pullback | a move of 7% or more counts as a swing (**working number**) |
| Three pullbacks | 10% to 20% each | kept to 25% deep (**working number**); flagged outside 10% to 20% |
| Lows | each higher than the last | required (this is the shape) |
| Highs | Titanium: 3 higher highs | note only when the highs are not each higher |
| Length | examples 11 to 14 weeks | 6 to 26 weeks kept (**working number**), first high to third low; the examples are a note, not a rule |
| Run before | follows a run off an earlier base | 15% or more in the 26 weeks before (**working number**); flagged under 20% |
| Market | each pullback while the market declines | note: how many of the 3 pullbacks overlapped an S&P 500 decline of 3% or more (**working number**); not a filter |
| Pivot | new high after the third pullback | the high before pullback C; buy rules as for every pattern (pivot hit, daily close, weekly close) |
| Wait | | up to 12 weeks after the third low for the new high (**working number**); a close more than 3% under the C low = broke down |
Chart label "ASCENDING BASE" with A, B, C marked under the three lows. Over the same weeks it outranks a flat base ("also reads as a flat base").

## Heavy volume on a falling price (RISK flag, flag only)

The book: volume during a base is fine unless it is heavy volume on a falling price. The reader shows this as a **RISK flag** (chart label "HEAVY SELLING", report table, risk note: the base may be breaking, risky to enter), never a rejection and never a score change.

| Working number (mine, not the book's) | Value |
| --- | --- |
| Heavy | a down day (close under the previous close) on 1.2x the 50-day average volume or more |, or 3 red days in a row each on at least the 50-day average volume (owner, working numbers)
| Window | the last 40 sessions, from the pattern start |
| Applies to | patterns still forming or broken out within the last 8 weeks |

## Faulty-pattern flags (book pages 146 to 148; flags only, no detector change)

Each adds a short chart flag, a report "Risk flags" entry and a RISK note. None rejects a pattern or changes a score.

| Flag | Rule | Working number (mine) |
| --- | --- | --- |
| HEAVY SELLING | heavy volume on down days inside the base (section above) | 1.2x the 50-day average |
| LOWER HALF | cups and flat bases only: most weekly closes sit below the mid-point of the base | 70% or more of weeks |
| SHORT BASE n wk | double bottom base under the book's 7 to 8 week minimum | under 7 weeks |
| THREE BOTTOMS | a third low within 5% of the double bottom's lows, after a rally of 8% or more (triple bottom: weaker than a double bottom) | 5% match, 8% rally |

Not added: head and shoulders and triple bottom as patterns (owner decision).

## Overhead supply (book pages 149 to 150; flag only)

The book: an old peak the stock fell from leaves sellers who want to break even when the price climbs back. Supply more than 2 years old creates less resistance; a stock at new high ground has none. A stock that fights through its supply is safer to buy.

| Part | Rule | Working number (mine) |
| --- | --- | --- |
| Look back | the 2 years before the base starts (book: older supply matters less) | 104 weeks |
| Old peak | the highest high in that window, above the pivot | |
| Counts as supply | the stock later fell from that peak by | 20% or more |
| Zone | the peak area (8 weeks up to the peak), bottom no lower than the pivot | |
| Flagged | the zone bottom is within this distance above the pivot (or the pivot is inside the zone) | 30% |

Chart label and report tables show "OVERHEAD SUPPLY"; the RISK note gives the zone prices and the gap to the pivot. No supply flag at a new high. The reader does not judge how heavy the supply is.

### Supply cleared and the zone band

If 2 weekly closes in a row (working number) sit above the old peak since the base started, the flag becomes "SUPPLY CLEARED" (a PLUS note, green band) instead of "OVERHEAD SUPPLY" (RISK, red band). The book: a stock that fights through its overhead supply may be safer to buy. Only the NEAREST zone (lowest zone low) is used, and only for patterns still forming or broken out in the last 8 weeks; older patterns carry no supply flag. One band is drawn, for the newest live pattern, from 2 weeks before the pattern to the last candle, labelled at its left end. Fewer bands, less clutter (owner request). Flag only.

## Strength rating (RS Rating) rules (10 Dec 2026, from the book's RS Rating pages)

The Strength rating (1 to 99, past 52 weeks, ranked against the price file) follows the book's RS Rating. Flags only, never a rejection; they sit on patterns still forming or broken out in the last 8 weeks.

| Rule | Flag or note | Number |
| --- | --- | --- |
| Under 70 lags the better performers; avoid the 40s, 50s, 60s | `LAGGARD (strength N)` RISK | 70 (book) |
| 85 or more | strength note (the best stocks averaged 87 before big run-ups) | 85 (working) |
| Rating up over the last 10 weeks | `RS rising` flag, strength point; "very strong" when also 70 or more | up 5 points or more (working) |
| Rating down over the last 10 weeks | RISK note | down 5 points or more (working) |
| RS line sinking 7 months or more, or sharp fall for 4 months or more: probably sell | `RS LINE FALLING` RISK | 30 weeks down 10% and sloping down; 17 weeks down 20% (working) |

Chart: a short green (up) or red (down) line sits just under the last 10 weeks of the RS line. Tables show the rating with a + or - for the 10-week direction. Unknown stays "unknown", never 0.

## Falls in a market correction (10 Dec 2026, from "Finding New Leaders during Market Corrections")

The book: good growth stocks usually fall 1.5 to 2.5 times the market (market down 10%, stock down 15% to 25%); the ones that fall least are usually the best picks; 35% to 40% in a 10% market drop "could be flashing a warning signal".

For every market pullback of 5% or more (weekly closes) the reader works out the stock's biggest weekly-close fall inside it and divides by the market's fall. Flags only; live patterns only; the most recent pullback that touches the pattern (or ended in the last 52 weeks) decides.

| Times the market | Reading | Flag |
| --- | --- | --- |
| Under 1.5x | better than normal | plus note |
| 1.5x to 2.5x | normal | none |
| Over 2.5x | weak | `WEAK IN CORRECTION` RISK |
| 3.5x or more | very weak (working number for the book's 35% to 40%) | `VERY WEAK IN CORRECTION` RISK |

A weak flag replaces any "held steady" note on the same pattern, so the chart never shows both. The report lists the last four pullbacks with market fall, stock fall and the ratio. Unknown market data gives no rows, never a zero. Benchmark follows the chart (S&P 500, or Russell 2000 for Russell stocks).

## Weekly review rules for stocks we hold (10 Dec 2026, owner; NOT BUILT, reader and charts unchanged)

Source: the book's Deere & Co 1935 weekly chart. These are for the weekly review of positions, not for the pattern reader: no add or sell marks go on the pattern charts. One answer per stock (HOLD, ADD or SELL), never two. Run on the weekly close. Numbers marked (to set) are for the owner to choose once real positions exist; the book gives none.

| Check | Result |
| --- | --- |
| Weekly close below the 10-week line, volume up from the week before and above the average weekly volume | SELL signal (the book's sell rule on the chart) |
| Close far below the 10-week line | strong sell warning (how far: to set) |
| Bounce off the 10-week line on volume | ADD point |
| Bounce back above the line after a dip | ADD point |
| Tight closes on low volume | holding well |
| Up 8 weeks in a row | strength note |
| Poor earnings report | sell review |

Plan: a new tab on the Drive sheet for the held stocks, one line each with the numbers behind the answer. A daily version comes later, after the weekly one is proven. Building it is a task for Codex.

## Cup without a handle (10 Dec 2026, owner)
The book covers cups WITH a handle only. Owner's rule for a cup that climbs straight back with no handle (Schenley 1943):
- **Pivot = the high of the cup's left rim** (the cup's start). Buy order is the same: pivot hit, daily close above or around it, then weekly close.
- Same cup bands as the cup with handle (length, depth, right side regained, prior rise 30%+). Labelled "cup (no handle)".
- Right side must sit at its high (forming) or break out the week after; a pullback after the right-side high is a handle, so it is read as a cup with handle instead.
- A left rim that already has a cup with handle is never also shown as a no-handle cup.
- Flag-only: no scoring change.

## Rising volume in the advance before a base (10 Dec 2026, owner; working numbers)
Plus note on cups, double bottoms and flat bases: volume in the later half of the advance is at least 1.2x the earlier half AND up weeks average at least 1.2x down weeks. Advance = from the lowest close in the 52 weeks before the base to the base start. Note only.

## Added to the weekly review list (NOT BUILT)
- 5 weeks up in a row, all closing at the high of the week: strength note.
- Climax top sell: deferred by the owner, review only, never on the chart.
