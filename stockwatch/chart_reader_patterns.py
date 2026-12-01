"""Pure weekly pattern readers for the offline chart command.

The owner-locked BOOK/P/FLAT numbers and selection rules are ported from
the retained brief-8 research reference; no loader or chart side effects.
Callers supply completed weekly bars only.
"""

import numpy as np
import pandas as pd

BOOK = dict(
    len=((7, 65), (5, 80)),
    depth=((0.12, 0.33), (0.08, 0.4)),
    recover=((0.9, 9), (0.7, 9)),
    over=((-9, 0.08), (-9, 0.15)),
    uptrend=((0.3, 9), (0.2, 9)),
    hdrop=((0, 0.12), (0, 0.17)),
    hlen=((2, 8), (1, 12)),
    half_tol=0.15,
    ma_tol=0.03,
    up_back=104,
)


# Soft reading aids from the book's volume, tightness and handle pages (flags and notes only,
# never a reason to drop a cup). Each number is a mark for a label, not a hard cut-off.
READ = dict(
    wedge_tol=0.01,  # handle lows within 1% under the first handle week's low are flat or rising
    tight_close=0.015,  # a week closing within 1.5% of the previous close is a tight close
    tight_weeks=3,  # "several consecutive weeks"
    dry=0.75,  # lowest of the last three handle weeks at or under this share of the prior 10-week average
    turn=1.5,  # biggest volume in the four weeks off the cup low, as a multiple of the same average
    saucer_weeks=40,  # owner's working split (not from the book): a cup this long or longer is named a saucer with handle
    zone=(0.05, 0.10),  # buy close up to 5% over the pivot is in the zone, to 10% extended, beyond too late
)


def cup_name(weeks):
    """Same pattern, two names: the book calls the wider, shallower version a saucer with handle. Label only."""
    return "saucer with handle" if weeks >= READ["saucer_weeks"] else "cup with handle"


def handle_lows(lows, tolerance=None):
    """Book: a handle that wedges up or runs flat along its lows is high risk; a sound one drifts down.

    Needs three handle weeks to judge, so a shorter handle is None (unknown, never a flag).
    """
    tolerance = READ["wedge_tol"] if tolerance is None else tolerance
    lows = list(lows)
    if len(lows) < 3:
        return None
    return "wedging" if min(lows) >= lows[0] * (1 - tolerance) else "drifting down"


def tight_run(closes):
    """Longest run of consecutive weeks closing within the tight band of the previous close."""
    best = run = 0
    for prev, now in zip(closes[:-1], closes[1:]):
        run = run + 1 if abs(now / prev - 1) <= READ["tight_close"] else 0
        best = max(best, run)
    return best


def _band(v, key):
    (a, b), (c, d) = BOOK[key]
    return 2 if a <= v <= b else 1 if c <= v <= d else 0


def cups_all(w):
    """every cup with handle in the history, read by the book with soft edges. Needs the right side's first weekly close above the handle high to be a BUY."""
    H = w.High.values
    L = w.Low.values
    C = w.Close.values
    V = w.Volume.values
    n = len(w)
    MA = w.Close.rolling(10).mean().values
    VA = w.Volume.rolling(10).mean().shift(1).values  # prior ten-week average volume

    def vx(q):
        return V[q] / VA[q] if VA[q] == VA[q] and VA[q] > 0 else None
    cands = []
    for k in range(8, n - 1):
        if H[k] != H[max(0, k - 4) : k + 1].max():
            continue
        p = next((q for q in range(k + 1, n) if H[q] > H[k]), None)
        end = p if p is not None else n
        hl = end - k - 1
        if hl < 1 or hl > BOOK["hlen"][1][1]:
            continue
        buy = None
        if p is not None:
            buy = next((q for q in range(p, min(p + 8, n)) if C[q] > H[k]), None)
            # A wick above the pivot is not a weekly close. Keep the
            # candidate forming while its unchanged eight-week wait is open.
            if buy is None and p + 8 <= n:
                continue
        hlow = L[k + 1 : end].min()
        hd = (H[k] - hlow) / H[k]
        hma = [C[q] / MA[q] - 1 for q in range(k + 1, end) if MA[q] == MA[q]]
        mworst = min(hma) if hma else 0
        best = None
        for i in range(k - 5, max(k - BOOK["len"][1][1], 3) - 1, -1):
            j = i + int(np.argmin(L[i : k + 1]))
            peak = max(H[i], H[k])
            low = L[j]
            if not (j - i >= 3 and k - j >= 3):
                continue
            if H[i] != H[max(0, i - 4) : j + 1].max():
                continue
            if H[i : k + 1].max() > peak * 1.03:
                continue
            d = (peak - low) / peak
            rec = (H[k] - low) / (H[i] - low)
            mid = (peak + low) / 2
            up = (
                H[i] / L[max(0, i - BOOK["up_back"]) : i + 1].min() - 1
                if i >= 26
                else None
            )
            st = dict(
                len=_band(k - i, "len"),
                depth=_band(d, "depth"),
                recover=_band(rec, "recover"),
                over=_band(H[k] / H[i] - 1, "over"),
                hdrop=_band(hd, "hdrop"),
                hlen=_band(hl, "hlen"),
                half=(
                    2
                    if hlow >= mid
                    else 1 if hlow >= mid - BOOK["half_tol"] * (peak - low) else 0
                ),
                ma=2 if mworst >= 0 else 1 if mworst >= -BOOK["ma_tol"] else 0,
            )
            if up is not None:
                st["uptrend"] = _band(up, "uptrend")
            if min(st.values()) == 0:
                continue
            sc = sum(st.values())
            if best is None or sc > best[0] or (sc == best[0] and k - i < k - best[1]):
                best = (sc, i, j, d, rec, up, st, peak, low)
        if best is None:
            continue
        sc, i, j, d, rec, up, st, peak, low = best
        hv = V[k + 1 : end].mean()
        cv = V[i : k + 1].mean()
        near = []
        lab = dict(
            len="cup length",
            depth="cup depth",
            recover="right side only partly back up",
            over="right rim well above the left one",
            hdrop="handle drop",
            hlen="handle length",
            half="handle low under the cup mid-point",
            ma="handle dips under the 10-week line",
            uptrend="prior rise",
        )
        for kk, vv in st.items():
            if vv == 1:
                near.append(lab[kk])
        if up is None:
            near.append("prior rise unknown (too little history)")
        hv_x = [x for x in (vx(q) for q in range(max(k + 1, end - 3), end)) if x is not None]
        turn_x = [x for x in (vx(q) for q in range(j, min(j + 5, k))) if x is not None]
        weeks = range(i + 1, end)
        cands.append(
            dict(
                i=i,
                j=j,
                k=k,
                pivot=H[k],
                cup_wk=k - i,
                cup_depth=d * 100,
                handle_wk=hl,
                handle_depth=hd * 100,
                handle_lows=handle_lows(L[k + 1 : end]),
                tight_wk=tight_run(list(C[i : end])),
                dry_x=min(hv_x) if hv_x else None,
                turn_x=max(turn_x) if turn_x else None,
                up_vol_wks=sum(1 for q in weeks if C[q] > C[q - 1] and (vx(q) or 0) > 1),
                down_vol_wks=sum(1 for q in weeks if C[q] < C[q - 1] and (vx(q) or 0) > 1),
                buy_ext=(C[buy] / H[k] - 1) if buy is not None else None,
                dry=bool(hv < cv),
                vol_x=hv / cv,
                triggered=buy is not None,
                b=buy,
                buy_volx=(
                    V[buy] / V[max(0, buy - 10) : buy].mean()
                    if buy is not None
                    else None
                ),
                rec=rec * 100,
                up=up * 100 if up is not None else None,
                near=near,
                score=sc,
            )
        )
    out = []
    for i_ in sorted({c["i"] for c in cands}):
        cs = [c for c in cands if c["i"] == i_]
        first = min((c["b"] if c["b"] is not None else 10**6 for c in cs))
        cs = [c for c in cs if c["k"] < first]
        out.append(
            max(cs, key=lambda c: (c["pivot"], -c["k"]))
            if cs
            else min(cands, key=lambda c: c["k"])
        )
    byk = {}
    for c in out:
        o = byk.get(c["k"])
        if o is None or (c["score"], -c["cup_wk"]) > (o["score"], -o["cup_wk"]):
            byk[c["k"]] = c
    return sorted(byk.values(), key=lambda c: c["k"])


def episodes(c, lo=0.05):
    """market drops measured on weekly closes: peak -> trough, until a new high"""
    out = []
    if c.empty:
        return out
    peak = c.iloc[0]
    pk = c.index[0]
    tr = peak
    tk = pk
    open_ = False
    for dt, p in c.items():
        if p >= peak:
            if open_ and tr / peak - 1 <= -lo:
                out.append((pk, tk, tr / peak - 1))
            peak, pk, tr, tk, open_ = (p, dt, p, dt, False)
        else:
            open_ = True
            if p < tr:
                tr, tk = (p, dt)
    if open_ and tr / peak - 1 <= -lo:
        out.append((pk, tk, tr / peak - 1))
    return out


P = dict(win=3, gap=(5, 16), match=0.05, rise=0.08, decline=0.15, lookback=26, wait=12)


def find(w):
    L = w.Low.values
    n = len(w)
    out = []
    sw = [
        i
        for i in range(P["win"], n - P["win"])
        if L[i] == L[i - P["win"] : i + P["win"] + 1].min()
    ]
    for a in sw:
        for b in sw:
            if not P["gap"][0] <= b - a <= P["gap"][1]:
                continue
            if abs(L[b] / L[a] - 1) > P["match"]:
                continue
            mid = w.High.iloc[a : b + 1].max()
            mi = a + int(np.argmax(w.High.values[a : b + 1]))
            if mid / min(L[a], L[b]) - 1 < P["rise"]:
                continue
            hi = w.High.iloc[max(0, a - P["lookback"]) : a].max()
            if not w.Close.iloc[a] <= hi * (1 - P["decline"]):
                continue
            for k in range(b + 1, min(n, b + 1 + P["wait"])):
                if w.Low.iloc[b + 1 : k + 1].min() < min(L[a], L[b]) * (1 - P["match"]):
                    break
                if w.Close.iloc[k] > mid:
                    v10 = w.Volume.iloc[max(0, k - 10) : k].mean()
                    dry = (
                        w.Volume.iloc[max(b - 1, 0) : b + 2].mean()
                        <= w.Volume.iloc[max(a - 1, 0) : a + 2].mean()
                    )
                    e = w.Close.iloc[k]
                    ret = lambda h: (
                        (w.Close.iloc[k + h] / e - 1) * 100 if k + h < n else np.nan
                    )
                    out.append(
                        dict(
                            low1=w.index[a],
                            low2=w.index[b],
                            mid=mid,
                            mid_wk=w.index[mi],
                            break_wk=w.index[k],
                            entry=e,
                            weeks_base=b - a,
                            low2_vs_low1=(L[b] / L[a] - 1) * 100,
                            dry_volume=dry,
                            break_vol_x=w.Volume.iloc[k] / v10,
                            r4=ret(4),
                            r12=ret(12),
                            r26=ret(26),
                            dd4=(
                                (w.Low.iloc[k + 1 : k + 5].min() / e - 1) * 100
                                if k + 1 < n
                                else np.nan
                            ),
                            k=k,
                            a=a,
                            b=b,
                        )
                    )
                    break
    seen = {}
    for o in sorted(out, key=lambda o: abs(o["low2_vs_low1"])):
        seen.setdefault(o["break_wk"], o)
    return sorted(seen.values(), key=lambda o: o["k"])


FLAT = dict(minlen=3, maxlen=40, depth=0.15, rise=0.2, prior=26, wait=8, volx=1.2)


def flat_bases(w, start="2023-01-01", P=FLAT, verbose=False):
    """Variable-length flat base: the longest window ending at each week whose high-low depth is within P['depth'].
    Needs a prior advance and volume no higher than before. Returns list of dicts (distinct bases).
    """
    H, L, C, V = (w.High.values, w.Low.values, w.Close.values, w.Volume.values)
    n = len(w)
    found = {}
    for e in range(P["prior"] + P["minlen"], n):
        if w.index[e] < pd.Timestamp(start):
            continue
        best = None
        for ln in range(P["minlen"], P["maxlen"] + 1):
            s = e - ln + 1
            if s < P["prior"]:
                break
            hi, lo = (H[s : e + 1].max(), L[s : e + 1].min())
            if (hi - lo) / hi <= P["depth"]:
                best = (s, hi, lo)
            else:
                break
        if not best:
            continue
        s, hi, lo = best
        ln = e - s + 1
        up = C[s] / C[s - P["prior"] : s].min() - 1
        dry = np.median(V[s : e + 1]) / np.median(V[s - P["prior"] : s])
        key = round(hi, 2)
        hi_i = s + int(np.argmax(H[s : e + 1]))
        cand = dict(
            start=w.index[s],
            end=w.index[e],
            len=ln,
            pivot=hi,
            low=lo,
            depth=(hi - lo) / hi * 100,
            rise=up * 100,
            dry=dry,
            s=s,
            e=e,
            hi_i=hi_i,
            tight3=(
                C[e - 2 : e + 1].max() / C[e - 2 : e + 1].min() - 1 <= 0.03
                if ln >= 3
                else False
            ),
        )
        if key not in found or cand["e"] >= found[key]["e"]:
            found[key] = cand
    out = sorted(found.values(), key=lambda d: d["start"])
    res = []
    for b in out:
        ok_up = b["rise"] >= P["rise"] * 100
        ok_dry = b["dry"] <= 1.0
        brk = None
        for k in range(b["e"] + 1, min(b["e"] + 1 + P["wait"], n)):
            if C[k] > b["pivot"]:
                brk = k
                break
            if C[k] < b["low"] * 0.97:
                break
        r = dict(b)
        r.update(ok_up=ok_up, ok_dry=ok_dry, brk=brk)
        if brk is not None:
            avg = pd.Series(V).shift(1).rolling(10).mean().values[brk]
            r["volx"] = V[brk] / avg
            r["entry"] = C[brk]
            for h in (4, 12):
                r[f"r{h}"] = (C[brk + h] / C[brk] - 1) * 100 if brk + h < n else None
        res.append(r)
    return res


def distinct(res):
    """Keep real base candidates only (prior advance + volume not higher than before), one per base (longest window when windows overlap)."""
    ok = [r for r in res if r["ok_up"] and r["ok_dry"]]
    ok.sort(key=lambda r: r["s"])
    out = []
    for r in ok:
        if out and r["s"] <= out[-1]["e"]:
            if r["len"] >= out[-1]["len"]:
                out[-1] = r
        else:
            out.append(r)
    return out


def status(w, r, P=FLAT):
    n = len(w)
    C = w.Close.values
    if r["brk"] is not None:
        return "break"
    for k in range(r["e"] + 1, min(r["e"] + 1 + P["wait"], n)):
        if C[k] < r["low"] * 0.97:
            return "broke down"
    return "no breakout" if r["e"] + P["wait"] < n else "forming"


def resolve(w, start=None):
    """Read patterns and resolve overlaps without hiding a forming cup.

    Returns ``(double_bottoms, cups, flats, hidden_keys, notes)``. Keys in
    the last two collections are (kind, index), where kind is db/cup/flat.
    All positions are into the caller's completed weekly frame.
    """
    if w.empty:
        return [], [], [], set(), {}
    start = pd.Timestamp(start) if start is not None else w.index[0]
    dbs = [row for row in find(w) if row["break_wk"] >= start]
    cups = [
        row for row in cups_all(w) if w.index[row["i"]] >= start - pd.Timedelta(days=1)
    ]
    flats = distinct(flat_bases(w))
    for row in flats:
        row["status"] = status(w, row)
    flats = [row for row in flats if row["end"] >= start]
    ix = w.index
    items = []
    for number, row in enumerate(dbs):
        items.append(
            dict(
                key=("db", number),
                kind="double bottom",
                start=row["low1"],
                end=row["break_wk"],
                forming=False,
            )
        )
    for number, row in enumerate(cups):
        end = (
            row["b"]
            if row["b"] is not None
            else min(row["k"] + row["handle_wk"], len(ix) - 1)
        )
        items.append(
            dict(
                key=("cup", number),
                kind="cup with handle",
                name=cup_name(row["k"] - row["i"]),
                start=ix[row["i"]],
                end=ix[end],
                forming=not row["triggered"],
            )
        )
    for number, row in enumerate(flats):
        end = ix[row["brk"]] if row["brk"] is not None else row["end"]
        items.append(
            dict(
                key=("flat", number),
                kind="flat base",
                start=row["start"],
                end=end,
                forming=row["status"] == "forming",
            )
        )
    return dbs, cups, flats, *resolve_overlaps(items)


def resolve_overlaps(items):
    """Return hidden keys and labels using the retained 50%/85% rules."""
    priority = ["cup with handle", "double bottom", "flat base"]
    items = sorted(
        items,
        key=lambda row: (
            priority.index(row["kind"]),
            0 if row["forming"] and row["kind"] == "cup with handle" else 1,
            (row["end"] - row["start"]).days,
        ),
    )
    hidden, notes = set(), {}
    for index, first in enumerate(items):
        if first["key"] in hidden:
            continue
        for second in items[index + 1 :]:
            if second["key"] in hidden:
                continue
            intersection = (
                min(first["end"], second["end"]) - max(first["start"], second["start"])
            ).days
            shorter = max(
                1,
                min(
                    (first["end"] - first["start"]).days,
                    (second["end"] - second["start"]).days,
                ),
            )
            threshold = 0.85 if first["kind"] == second["kind"] else 0.5
            if intersection <= 0 or intersection / shorter < threshold:
                continue
            hidden.add(second["key"])
            label = second.get("name", second["kind"])
            if first["kind"] == second["kind"]:
                label = (
                    "a longer "
                    if second["end"] - second["start"] > first["end"] - first["start"]
                    else "a shorter "
                ) + label
            notes.setdefault(first["key"], []).append(label)
    return hidden, {
        key: "also reads as: " + ", ".join(sorted(set(labels)))
        for key, labels in notes.items()
    }
