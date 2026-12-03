# Offline weekly chart command

Install the repository requirements, build the local price file (brief 6), and optionally collect quarterly EPS (briefs 5/7). Then run on the PC:

```powershell
python -m stockwatch.chart_reader PODD EXR ECL --prices data/price_cache_5y.pkl --eps data/quarterly_eps.csv --out charts --months 60
```

The command never makes a network request. It reads a trusted local pickle containing daily `Open, High, Low, Close, Volume` frames by ticker, including SPY. It writes one PNG and one Markdown report per ticker, prints those reports, then prints a combined forming-cup table. Output under `charts/` is ignored by git. A missing ticker or fewer than 60 completed weeks produces a skip reason. Missing EPS leaves the chart usable with an unknown-data note; missing SPY prevents a chart.

The chart contains SPY candles and its 40-week average, quarterly EPS, stock candles and its 10-week average, volume, and relative strength. Weekly candles cover Monday through Friday and use Friday labels. The current unfinished week is displayed, shaded and labelled; only completed weeks reach the pattern reader. The New York clock determines the Friday cutoff in both daylight-saving seasons. A local file with incomplete daily OHLCV bars skips those bars and notes the omission. Missing SPY weeks produce gaps rather than copied values.

The independent research reader ports the locked `BOOK`, `P` and `FLAT` constants from `docs/codex_briefs/08_chart_reference/`; no app scoring or trading code imports it. BUY is the first completed weekly close above the pivot. Volume below 1.2 times the previous ten-week average is labelled `light volume` (1.2 or more is `strong volume`), and does not suppress BUY. Each cup also gets plain-English notes and short chart flags from the book's handle, tightness, volume and buy-zone pages (wedging handle, tight area, handle dry-up, volume at the turn, up and down volume weeks, buy zone, and a note when the handle fell during a marked S&P 500 pullback). They are information only: they never remove a cup or a BUY. A completed week that wicks above a pivot without closing above it keeps the cup forming during the existing eight-week confirmation window. Volume and the chart/report wording share the same status helper.

Reports list cups, other patterns, overlap notes, forming pivots, relative strength and EPS. After-buy change is the last completed close versus the buy close. The reported biggest fall uses subsequent weekly lows through the first subsequent close above the buy close; if no such close exists it uses all subsequent completed bars. These are descriptive measurements, not rankings or forecasts. Missing prior EPS, or prior EPS at zero or below, gives unknown growth. Verified `reported` dates place solid earnings dots; otherwise a hollow `(filed)` dot uses the 10-Q/10-K filing date, with an explicit footnote.

Fixture tests reproduce every retained expected cup row to the specified precision. Synthetic tests cover boundaries, weekly completion, low-volume confirmation and unknown EPS. They use no live data. The final PC check remains comparing `PODD EXR ECL APD IEX` against the owner's existing charts with the actual local price/EPS files.

Double bottoms follow the book's W pages: forming and completed, a handle that sets the pivot, undercut, middle peak against left peak, and dry-up and turn volume at the lows, all as notes. Every cup, saucer, double bottom and flat base also shows its strength rating in the week of its buy (today's for a forming one). See `docs/BOOK_RULES.md`.

Each run also writes one `TICKER_DATE.html` per ticker (report tables plus the chart, tap to zoom) and an `index.html` listing the run. One file, no installs: open it on the PC, or send it to a phone and open it there.

Pivot breaks use the daily bars as well: the report and labels show the day price first traded above the pivot (the buy point), the first daily close above or around it, and the weekly close that confirms it. See `docs/BOOK_RULES.md`.

Flat bases follow the book's flat base and square box pages: 15% deep at most, 5 to 7 weeks (3 to 7 accepted, outside flagged), after a 20% advance, with second-stage, tight-close and dry-up notes and a `## Flat base notes` report section. See `docs/BOOK_RULES.md`.

## Pivot alerts (`stockwatch/pivot_watch.py`)
A separate watcher, run in its own PowerShell window: `python -m stockwatch.pivot_watch`. Every minute in the regular US session it asks Yahoo for fresh quotes of the stocks in `data/pivot_watch.json` (kept on the owner's PC, not in the repo) and sends one ntfy push when a price trades through its pivot. Once per pivot; restarts do not resend. Pre-market and after-hours moves do not count. It is information only; the daily and weekly close steps stay as in `docs/BOOK_RULES.md`.
