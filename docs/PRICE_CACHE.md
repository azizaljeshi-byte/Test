# PC daily price archive

Run from the repository directory using the Python environment with `requirements.txt` installed:

```powershell
python -m stockwatch.price_cache --out data/price_cache_5y.pkl --extra SPCX
```

The first run downloads five years for the bundled S&P universe, SPY, and extras. `--tickers KO,ECL` selects a smaller universe (SPY remains included). Repeat the same `--extra` setting in the daily task: previously saved extras remain in the archive but are refreshed only when requested. `--rebuild` starts from Yahoo again; it never reads the old EMA file. Never rename the dividend-adjusted EMA archive to this archive's name. Pickles must be trusted local files.

Later runs fetch seven overlapping calendar days per ticker, replace corrected overlapping rows, and add completed daily bars. An overlap close changing by more than 0.5% or a newly reported split causes a full five-year download of that ticker before it is replaced. Split requests use the same three-slot Yahoo throttle as bulk requests. A failed ticker keeps its previously saved history and is named in the summary; an all-failed rebuild leaves the existing file untouched. No partial rebuild is spliced into an old scale. An OS lock prevents two scheduled/manual writers from overwriting each other's updates.

Saved columns are `Open, High, Low, Close, Volume`, with a timezone-free daily `Date` index. Yahoo's `auto_adjust=False` prices retain split adjustment and exclude dividend adjustment; `Adj Close` is never saved. Rows whose four price fields are all empty are dropped. Missing individual fields remain missing, never filled with invented prices. Dates later than the last completed regular session cutoff are excluded. Before 16:00 New York, even a shortened session's current day is conservatively excluded until 16:00.

The single summary prints to the terminal and appends to `data/price_cache_5y.log`. It includes updated count, newest saved date, failed tickers/reasons, rebuild reasons, and tickers over five trading days behind. Gap counting excludes weekends, standard NYSE holidays and the January 2025 closure; unexpected exchange closures are not inferred. A nonzero exit means at least one ticker failed, or the file could not be safely updated. Read the per-ticker failures even when the newest date looks current.

## Windows daily task

The app in the handoff runs on Streamlit Cloud. Its tracker cannot write the PC's archive, so use the brief's Windows Task Scheduler fallback. This task is created by the owner on the PC after installing the code. No cloud scheduler or dashboard hook is added.

Open **PowerShell** in the PC's repository directory. The following one-line command assumes a local `.venv` containing the installed requirements; change the Python path if your environment has another name. It runs daily at **02:00 Riyadh**, after the New York close in both seasons. The PC's Windows timezone must be Riyadh/Arab Standard Time; otherwise choose the corresponding local time after both seasonal closes. It runs under the current user's interactive login and catches a missed start when the PC next wakes/logs in.

```powershell
$repo=(Get-Location).Path; Register-ScheduledTask -TaskName 'StockWatchPriceCache' -Action (New-ScheduledTaskAction -Execute "$repo\.venv\Scripts\python.exe" -Argument '-m stockwatch.price_cache --out data/price_cache_5y.pkl --extra SPCX' -WorkingDirectory $repo) -Trigger (New-ScheduledTaskTrigger -Daily -At '02:00') -Settings (New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew) -Description 'Local daily prices after the US close' -Force
```

The daily command takes the same arguments as a manual run. Remove `--extra SPCX` if not wanted or list more comma-separated tickers. The archive and log remain local and untracked. Review the log after the first scheduled run. No real PC task was installed by Codex.

Set the user environment variable `STOCKWATCH_PRICE_CACHE=0` to make future collector invocations exit without downloads or writes (restart the login session for a scheduled task to inherit environment changes). Alternatively, disable the task immediately:

```powershell
Disable-ScheduledTask -TaskName StockWatchPriceCache
```

Re-enable with `Enable-ScheduledTask -TaskName StockWatchPriceCache`. Run `python -m stockwatch.price_cache --tickers KO,ECL,T` first to check the local setup and spot-check raw closes against independent as-traded records. Divergence from dividend-adjusted old history is expected. Nothing in the dashboard reads this archive and no scoring, signals or thresholds change.
