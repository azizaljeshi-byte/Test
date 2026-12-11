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


def cups_nohandle(w, with_handle):
    """Cup without a handle (owner, 10 Dec 2026: the book describes cups with a handle only, so this is the same cup
    read with no handle; the pivot is the high of the cup's LEFT RIM). Never shown for a left rim that already has a
    cup with handle. The right side is at its high with no pullback (still forming, or it broke out the next week).
    Same bands as the cup (length, depth, right side regained, prior rise); soft edges, never a hard cut."""
    H, L, C, V = w.High.values, w.Low.values, w.Close.values, w.Volume.values
    n = len(w)
    VA = w.Volume.rolling(10).mean().shift(1).values

    def vx(q):
        return V[q] / VA[q] if VA[q] == VA[q] and VA[q] > 0 else None

    taken = {c["i"] for c in with_handle}
    out = []
    for i in range(26, n - 6):
        if i in taken or H[i] != H[max(0, i - 4) : i + 1].max():
            continue
        pivot = H[i]
        p = next((q for q in range(i + 1, n) if H[q] > pivot), None)
        bk = None
        if p is not None:
            bk = next((q for q in range(p, min(p + 8, n)) if C[q] > pivot), None)
            if bk is None and p + 8 <= n:
                continue
        e = bk if bk is not None else n - 1
        if e - i < 5 or (p is not None and p < i + 4):
            continue
        r_end = bk - 1 if bk is not None else n - 1
        if r_end - i < 5:
            continue
        j = i + int(np.argmin(L[i : r_end + 1]))
        k = j + 1 + int(np.argmax(H[j + 1 : r_end + 1])) if j + 1 <= r_end else None
        if k is None or not (j - i >= 3 and r_end - j >= 2):
            continue
        if k != r_end:  # a pullback after the right side's high would be a handle
            continue
        if H[i : r_end + 1].max() > pivot * 1.03:
            continue
        low = L[j]
        d = (pivot - low) / pivot
        rec = (H[k] - low) / (pivot - low) if pivot > low else 0
        up = H[i] / L[max(0, i - BOOK["up_back"]) : i + 1].min() - 1
        st = dict(
            len=_band(k - i, "len"),
            depth=_band(d, "depth"),
            recover=_band(rec, "recover"),
            uptrend=_band(up, "uptrend"),
        )
        if min(st.values()) == 0:
            continue
        lab = dict(len="cup length", depth="cup depth", recover="right side only partly back up", uptrend="prior rise")
        near = [lab[kk] for kk, vv in st.items() if vv == 1]
        end = e + 1
        weeks = range(i + 1, end)
        turn_x = [x for x in (vx(q) for q in range(j, min(j + 5, k + 1))) if x is not None]
        out.append(
            dict(
                i=i,
                j=j,
                k=k,
                pivot=pivot,
                cup_wk=k - i,
                cup_depth=d * 100,
                handle_wk=0,
                handle_depth=0.0,
                handle_lows=None,
                nohandle=True,
                tight_wk=tight_run(list(C[i:end])),
                dry_x=None,
                turn_x=max(turn_x) if turn_x else None,
                up_vol_wks=sum(1 for q in weeks if C[q] > C[q - 1] and (vx(q) or 0) > 1),
                down_vol_wks=sum(1 for q in weeks if C[q] < C[q - 1] and (vx(q) or 0) > 1),
                buy_ext=(C[bk] / pivot - 1) if bk is not None else None,
                dry=False,
                vol_x=1.0,
                triggered=bk is not None,
                b=bk,
                buy_volx=(V[bk] / V[max(0, bk - 10) : bk].mean() if bk is not None else None),
                rec=rec * 100,
                up=up * 100,
                near=near,
                score=sum(st.values()),
            )
        )
    # one per left rim; a later left rim inside the same cup is the same cup
    keep = []
    for c in sorted(out, key=lambda c: (c["i"], -c["score"])):
        if any(abs(c["i"] - o["i"]) <= 4 for o in keep):
            continue
        keep.append(c)
    return keep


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


# Double bottom, read from the book's W pages: A = left peak, B = first low, C = middle peak, D = second low,
# optional E = handle high and F = handle low. Length and depth follow the cup's bands (flag near the edge).
# `gap` is only a sanity range for the weeks between the two lows (the old 5 to 16 week limit was too strict).
# Length and depth are measured against the cup's bands and only flagged, never a reason to drop a W.
P = dict(win=3, gap=(4, 80), match=0.05, rise=0.08, decline=0.15, lookback=26, wait=12)


def _bottom_volume(w, i, va):
    """Lowest weekly volume in the three weeks around a low, as a multiple of the prior 10-week average."""
    lo, hi = max(i - 1, 0), min(i + 2, len(w))
    base = va[i] if i < len(va) else np.nan
    if not np.isfinite(base) or base <= 0:
        return None
    return float(w.Volume.values[lo:hi].min() / base)


def _handle(w, b, k, mid):
    """A handle on the right side of the W after D: the right-side peak E and the weeks pulling back from it.

    Same bands as the cup's handle (soft, near-edge flagged, never a rejection inside them): the right side
    regained at least 70% of the fall from C to D (90% in range), the handle is 1 to 12 weeks (2 to 8 in range)
    and drops at most 17% (12% in range). Returns None when no handle stands at week k."""
    if k - b < 3:
        return None
    H, L = w.High.values, w.Low.values
    seg = H[b + 1 : k]
    p = b + 1 + int(np.argmax(seg))
    hl = k - 1 - p
    if hl < 1 or hl > BOOK["hlen"][1][1]:
        return None
    e = float(H[p])
    f = float(L[p + 1 : k].min())
    drop = (e - f) / e
    fall = mid - L[b]
    recover = (e - L[b]) / fall if fall > 0 else 0
    if drop > BOOK["hdrop"][1][1] or recover < BOOK["recover"][1][0]:
        return None
    near = []
    if not BOOK["hlen"][0][0] <= hl <= BOOK["hlen"][0][1]:
        near.append("handle length")
    if drop > BOOK["hdrop"][0][1]:
        near.append("handle drop")
    if recover < BOOK["recover"][0][0]:
        near.append("right side only partly back up")
    return dict(p=p, high=e, low=f, weeks=hl, depth=drop * 100, near=near, lows=handle_lows(L[p + 1 : k]))


def find(w):
    """Double bottoms, completed and forming. Pivot = the middle peak C, or the handle high E when there is a handle."""
    L, H, C = w.Low.values, w.High.values, w.Close.values
    n = len(w)
    va = w.Volume.rolling(10).mean().shift(1).values
    vx = lambda q: (w.Volume.values[q] / va[q]) if q < n and np.isfinite(va[q]) and va[q] > 0 else None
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
            mid = H[a : b + 1].max()
            mi = a + int(np.argmax(H[a : b + 1]))
            if mid / min(L[a], L[b]) - 1 < P["rise"]:
                continue
            lo0 = max(0, a - P["lookback"])
            if a <= lo0:
                continue
            ap = lo0 + int(np.argmax(H[lo0:a]))
            a_high = H[ap]
            depth = (a_high - min(L[a], L[b])) / a_high
            if not C[a] <= a_high * (1 - P["decline"]):
                continue
            dband = _band(depth, "depth")
            hit, forming = None, False
            for k in range(b + 1, min(n, b + 1 + P["wait"])):
                if L[b + 1 : k + 1].min() < min(L[a], L[b]) * (1 - P["match"]):
                    hit = None
                    break
                hd = _handle(w, b, k, mid)
                pivot = hd["high"] if hd else mid
                if C[k] > pivot:
                    hit = (k, pivot, hd)
                    break
            else:
                if n - 1 - b <= P["wait"] and not (L[b + 1 :].min() < min(L[a], L[b]) * (1 - P["match"])):
                    hd = _handle(w, b, n, mid)
                    pivot = hd["high"] if hd else mid
                    if C[-1] <= pivot:
                        hit, forming = (None, pivot, hd), True
            if hit is None:
                continue
            k, pivot, hd = hit
            end = k if k is not None else n - 1
            length = end - ap
            lband = _band(length, "len")
            # book: a third low within the match band makes it a triple bottom, a looser and weaker pattern (flag only)
            floor = min(L[a], L[b])
            third_low = any(
                b + P["win"] < s <= end
                and abs(L[s] / floor - 1) <= P["match"]
                and H[b : s + 1].max() >= L[s] * (1 + P["rise"])
                for s in sw
            )
            near = []
            if dband < 2:
                near.append("depth" if dband == 1 else "depth outside the cup range")
            if lband < 2:
                near.append("length" if lband == 1 else "length outside the cup range")
            if hd:
                near += hd["near"]
            row = dict(
                low1=w.index[a],
                low2=w.index[b],
                mid=mid,
                mid_wk=w.index[mi],
                pivot=float(pivot),
                pivot_wk=w.index[hd["p"]] if hd else w.index[mi],
                pivot_kind="handle high" if hd else "middle peak",
                forming=forming,
                status="forming" if forming else "break",
                break_wk=w.index[k] if k is not None else None,
                entry=float(C[k]) if k is not None else None,
                weeks_base=b - a,
                base_wk=length,
                depth=depth * 100,
                a_wk=w.index[ap],
                a_high=float(a_high),
                c_vs_a=(mid / a_high - 1) * 100,
                low2_vs_low1=(L[b] / L[a] - 1) * 100,
                third_low=bool(third_low),
                handle_wk=hd["weeks"] if hd else 0,
                handle_depth=hd["depth"] if hd else None,
                handle_lows=hd["lows"] if hd else None,
                near=near,
                dry1=_bottom_volume(w, a, va),
                dry2=_bottom_volume(w, b, va),
                turn_x=max([v for v in (vx(q) for q in range(b + 1, min(b + 5, n))) if v is not None], default=None),
                tight_wk=tight_run(list(C[ap : end + 1])),
                up_vol_wks=sum(1 for q in range(ap + 1, end + 1) if C[q] > C[q - 1] and (vx(q) or 0) > 1),
                down_vol_wks=sum(1 for q in range(ap + 1, end + 1) if C[q] < C[q - 1] and (vx(q) or 0) > 1),
                buy_ext=(C[k] / pivot - 1) if k is not None else None,
                k=k,
                a=a,
                b=b,
            )
            dv = lambda i: w.Volume.values[max(i - 1, 0) : i + 2].mean()
            row["dry_volume"] = bool(dv(b) <= dv(a))
            if k is not None:
                v10 = w.Volume.iloc[max(0, k - 10) : k].mean()
                e = C[k]
                ret = lambda h: ((C[k + h] / e - 1) * 100 if k + h < n else np.nan)
                row.update(
                    break_vol_x=float(w.Volume.values[k] / v10),
                    r4=ret(4),
                    r12=ret(12),
                    r26=ret(26),
                    dd4=((L[k + 1 : k + 5].min() / e - 1) * 100 if k + 1 < n else np.nan),
                )
            out.append(row)
    seen = {}
    # one W per trigger: the shortest base (the W closest to the break), then the tightest match
    for o in sorted(out, key=lambda o: (o["weeks_base"], abs(o["low2_vs_low1"]))):
        seen.setdefault(o["break_wk"] if o["break_wk"] is not None else "forming", o)
    return sorted(seen.values(), key=lambda o: o["k"] if o["k"] is not None else 10**9)


# Book (flat base / square box pages): 5 to 7 weeks (the owner allows 3 to 7), not more than 10% to 15% deep,
# after a 20% advance off a cup, saucer or double bottom. Lengths over 7 weeks and a prior rise
# of 15% to 20% are kept and flagged, never rejected. Depth stays at 15%: a wider window stops being flat
# (rise_near is a working number, not the book's).
FLAT = dict(
    minlen=3,
    maxlen=40,
    depth=0.15,
    rise=0.2,
    rise_near=0.15,
    prior=26,
    wait=8,
    volx=1.2,
    book_len=(5, 7),
    peak_back=8,  # working number: weeks before the base searched for a higher peak
)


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
        # A flat base starts at its own high. A higher peak just before the window means the real drop
        # from that peak is deeper than the limit (a pullback, not a flat base).
        peak = H[max(0, s - P["peak_back"]) : s].max() if (s and P["peak_back"]) else hi
        if peak > hi and (peak - lo) / peak > P["depth"]:
            continue
        up = C[s] / C[s - P["prior"] : s].min() - 1
        dry = np.median(V[s : e + 1]) / np.median(V[s - P["prior"] : s])
        prior_avg = V[max(0, s - 10) : s].mean()
        dry_x = float(V[s : e + 1].min() / prior_avg) if prior_avg > 0 else None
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
            dry_x=dry_x,
            tight_wk=tight_run(list(C[s : e + 1])),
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
        ok_up = b["rise"] >= P["rise_near"] * 100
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


# High tight flag (book pages 131 to 136): a stock runs up 100% to 120% or more in about 4 to 8 weeks (the flagpole),
# then moves sideways for 3 to 5 weeks, correcting no more than 10% to 25% from the top. The owner: no hard numbers.
# The book's ranges below only raise flags; the working numbers (marked) keep the shape recognisable.
HTF = dict(
    gain=0.75,  # working number: smallest run-up kept (the book says generally 100%, its examples run about 75% to 120%)
    book_gain=0.75,  # owner, 11 Dec 2026: the book's examples vary, so only a run-up under 75% is flagged
    pole_back=10,  # working number: weeks searched for the pole's low
    book_pole=(4, 8),
    minlen=3,
    maxlen=10,  # working number (the book says 3 to 5 weeks; 3 to 7 accepted); over 5 is flagged
    book_len=(3, 5),
    cap=0.3,  # working number: deepest flag kept (the book says 10% to 25%); over 25% is flagged
    book_depth=0.25,
    wait=8,
)


def htf_near(r, P=HTF):
    near = []
    if r["rise"] < P["book_gain"] * 100:
        near.append(f"run-up {r['rise']:.0f}% (the book: generally 100%, its examples 75% to 120%)")
    lo, hi = P["book_pole"]
    if not lo <= r["pole_len"] <= hi:
        near.append(f"run-up took {r['pole_len']} weeks (the book: {lo} to {hi})")
    lo, hi = P["book_len"]
    if not lo <= r["len"] <= hi:
        near.append(f"flag {r['len']} weeks (the book: {lo} to {hi})")
    if r["depth"] > P["book_depth"] * 100:
        near.append(f"flag {r['depth']:.0f}% deep (the book: 10% to 25%)")
    return near


def high_tight_flags(w, start="2023-01-01", P=HTF):
    """High tight flags: a fast run-up then a short sideways flag under the run-up's top. Flat-base-shaped rows (htf=True)."""
    H, L, C, V = (w.High.values, w.Low.values, w.Close.values, w.Volume.values)
    n = len(w)
    out = {}
    for pk in range(P["pole_back"], n - P["minlen"]):
        if w.index[pk] < pd.Timestamp(start):
            continue
        lo_i = max(0, pk - P["pole_back"]) + int(np.argmin(L[max(0, pk - P["pole_back"]) : pk + 1]))
        gain = H[pk] / L[lo_i] - 1
        if gain < P["gain"] or H[pk] < H[max(0, pk - P["pole_back"]) : pk].max():
            continue
        pivot, e_end, brk, failed = H[pk], None, None, False
        for e in range(pk + 1, min(n, pk + 1 + P["maxlen"] + P["wait"])):
            if C[e] > pivot:
                brk = e
                break
            low = L[pk + 1 : e + 1].min()
            if (pivot - low) / pivot > P["cap"]:
                failed = True
                break
            if e - pk <= P["maxlen"]:
                e_end = e
        if e_end is None or e_end - pk < P["minlen"]:
            continue
        s = pk + 1
        low = L[s : e_end + 1].min()
        prior = V[max(0, pk - 4) : pk + 1].mean()
        dry_x = float(V[s : e_end + 1].min() / prior) if prior > 0 else None
        r = dict(
            start=w.index[s], end=w.index[e_end], len=e_end - pk, pivot=pivot, low=low,
            depth=(pivot - low) / pivot * 100, rise=gain * 100, pole_len=pk - lo_i, pole_low=L[lo_i],
            dry=float(np.median(V[s : e_end + 1]) / prior) if prior > 0 else 1.0, dry_x=dry_x,
            s=s, e=e_end, hi_i=pk, tight_wk=tight_run(list(C[s : e_end + 1])),
            tight3=bool(C[max(s, e_end - 2) : e_end + 1].max() / C[max(s, e_end - 2) : e_end + 1].min() - 1 <= 0.03),
            ok_up=True, ok_dry=True, brk=brk if brk is not None and brk > e_end else None, htf=True,
        )
        r["ok_dry"] = r["dry"] <= 1.0
        if r["brk"] is not None:
            avg = pd.Series(V).shift(1).rolling(10).mean().values[r["brk"]]
            r["volx"], r["entry"] = V[r["brk"]] / avg, C[r["brk"]]
            for h in (4, 12):
                r[f"r{h}"] = (C[r["brk"] + h] / C[r["brk"]] - 1) * 100 if r["brk"] + h < n else None
            r["status"] = "break"
        elif failed:
            r["status"] = "broke down"
        else:
            r["status"] = "forming" if e_end == n - 1 else "no breakout"
        r["near"] = htf_near(r, P)
        out[e_end] = r if e_end not in out or r["rise"] > out[e_end]["rise"] else out[e_end]
    rows = sorted(out.values(), key=lambda d: d["start"])
    keep = []
    for r in rows:  # one per flag: the longest, when windows share their weeks
        if keep and r["s"] <= keep[-1]["e"]:
            if r["len"] >= keep[-1]["len"]:
                keep[-1] = r
        else:
            keep.append(r)
    return keep


# Ascending base (book pages 138 and 139): midway along a move up, after a run off an earlier base, three pullbacks of
# 10% to 20%, each low higher than the one before (A, B, C), usually while the market is falling. Examples run 11 to 14
# weeks. Buy: as soon as the stock makes a new price high after the third pullback (above the high before C).
# The owner: no hard numbers. The book's ranges only raise flags; the working numbers (marked) keep the shape recognisable.
ASC = dict(
    swing=0.07,  # working number: smallest move that counts as a swing when reading the three pullbacks
    cap=0.25,  # working number: deepest pullback kept (the book says 10% to 20%); outside 10% to 20% is flagged
    book_depth=(0.10, 0.20),
    minlen=6,  # working number: weeks, first high to the third low (the book's examples run 11 to 14)
    maxlen=26,  # working number
    prior=26,
    rise_near=0.15,  # working number: smallest run-up before the base kept (the book: it follows a run off an earlier base)
    rise=0.2,
    wait=12,  # working number: weeks after the third low to wait for the new high
)


def zigzag(H, L, thr):
    """Swing highs and lows: a swing is a move of at least `thr`. The last extreme is added (it may still be changing)."""
    n = len(H)
    piv, trend = [], 0
    hi, lo = (0, H[0]), (0, L[0])
    for i in range(1, n):
        if trend == 0:
            hi = (i, H[i]) if H[i] > hi[1] else hi
            lo = (i, L[i]) if L[i] < lo[1] else lo
            if H[i] >= lo[1] * (1 + thr) and lo[0] < i:
                piv.append((lo[0], "L", lo[1]))
                trend, hi = 1, (i, H[i])
            elif L[i] <= hi[1] * (1 - thr) and hi[0] < i:
                piv.append((hi[0], "H", hi[1]))
                trend, lo = -1, (i, L[i])
        elif trend == 1:
            if H[i] >= hi[1]:
                hi = (i, H[i])
            elif L[i] <= hi[1] * (1 - thr):
                piv.append((hi[0], "H", hi[1]))
                trend, lo = -1, (i, L[i])
        else:
            if L[i] <= lo[1]:
                lo = (i, L[i])
            elif H[i] >= lo[1] * (1 + thr):
                piv.append((lo[0], "L", lo[1]))
                trend, hi = 1, (i, H[i])
    if trend >= 0:
        piv.append((hi[0], "H", hi[1]))
    else:
        piv.append((lo[0], "L", lo[1]))
    return piv


def asc_near(r, P=ASC):
    near = []
    lo, hi = P["book_depth"]
    deep = [p["depth"] for p in r["pulls"] if not lo * 100 <= p["depth"] <= hi * 100]
    if deep:
        near.append("pullback of " + ", ".join(f"{d:.1f}%" for d in deep) + " (the book: 10% to 20%)")
    if r["rise"] < P["rise"] * 100:
        near.append(f"prior rise {r['rise']:.0f}% (the book: it follows a run off an earlier base)")
    if not (r["pulls"][0]["high"] < r["pulls"][1]["high"] < r["pulls"][2]["high"]):
        near.append("the highs before the pullbacks are not each higher (Titanium Metals shows 3 higher highs)")
    return near


def ascending_bases(w, start="2023-01-01", P=ASC):
    """Ascending bases: three pullbacks with each low higher than the last. Flat-base-shaped rows (asc=True, pulls = A, B, C)."""
    H, L, C, V = (w.High.values, w.Low.values, w.Close.values, w.Volume.values)
    n = len(w)
    if n < P["prior"] + P["minlen"]:
        return []
    piv = zigzag(H, L, P["swing"])
    found = {}
    for k in range(len(piv) - 5):
        seq = piv[k : k + 6]
        if [p[1] for p in seq] != ["H", "L", "H", "L", "H", "L"]:
            continue
        s, e = seq[0][0], seq[5][0]
        if w.index[s] < pd.Timestamp(start) or not P["minlen"] <= e - s + 1 <= P["maxlen"] or s < P["prior"]:
            continue
        lows = [seq[1][2], seq[3][2], seq[5][2]]
        if not lows[0] < lows[1] < lows[2]:
            continue
        pulls = []
        for j in range(3):
            hi_p, lo_p = seq[2 * j], seq[2 * j + 1]
            depth = (hi_p[2] - lo_p[2]) / hi_p[2]
            if depth > P["cap"]:
                break
            pulls.append(dict(high=hi_p[2], high_i=hi_p[0], low=lo_p[2], low_i=lo_p[0], depth=depth * 100))
        if len(pulls) < 3:
            continue
        rise = C[s] / C[s - P["prior"] : s].min() - 1
        if rise < P["rise_near"]:
            continue
        pivot = seq[4][2]
        prior = V[max(0, s - 10) : s].mean()
        brk, failed = None, False
        for q in range(e + 1, min(n, e + 1 + P["wait"])):
            if C[q] > pivot:
                brk = q
                break
            if C[q] < lows[2] * 0.97:
                failed = True
                break
        r = dict(
            start=w.index[s], end=w.index[e], len=e - s + 1, pivot=pivot, low=min(lows),
            depth=max(p["depth"] for p in pulls), rise=rise * 100, pulls=pulls,
            s=s, e=e, hi_i=seq[4][0], dry=float(np.median(V[s : e + 1]) / prior) if prior > 0 else 1.0, dry_x=None,
            tight_wk=tight_run(list(C[s : e + 1])),
            tight3=bool(C[max(s, e - 2) : e + 1].max() / C[max(s, e - 2) : e + 1].min() - 1 <= 0.03),
            ok_up=True, ok_dry=True, brk=brk, asc=True,
        )
        if brk is not None:
            avg = pd.Series(V).shift(1).rolling(10).mean().values[brk]
            r["volx"], r["entry"] = V[brk] / avg, C[brk]
            for h in (4, 12):
                r[f"r{h}"] = (C[brk + h] / C[brk] - 1) * 100 if brk + h < n else None
            r["status"] = "break"
        elif failed:
            r["status"] = "broke down"
        else:
            r["status"] = "forming" if e + P["wait"] >= n else "no breakout"
        r["near"] = asc_near(r, P)
        if e not in found or r["len"] > found[e]["len"]:
            found[e] = r
    keep = []
    for r in sorted(found.values(), key=lambda d: d["start"]):
        if keep and r["s"] <= keep[-1]["e"]:
            if r["len"] >= keep[-1]["len"]:
                keep[-1] = r
        else:
            keep.append(r)
    return keep


# Base on top of a base (book page 136-137): in the latter stages of a bear market a stock breaks out of a base, cannot
# gain the normal 20% to 30% because the market falls again, and builds a second base just above the first while the
# market keeps making lows. The buy point is the second base's breakout. The owner: no hard numbers, so only working
# numbers (marked) keep the shape recognisable; the book's 20% to 30% only raises a flag.
BOB = dict(
    within=26,  # working number: weeks from the first breakout to the start of the second base
    adv=0.3,  # working number: the most the stock may have gained from the first pivot to the second base's top
    book_adv=0.2,  # the book: it could not rise a normal 20% to 30%; over 20% is flagged
    sag=0.1,  # working number: the second base's low may sit this far under the first pivot ("just above the first base")
    market=0.08,  # working number: an S&P 500 pullback of 8% or more must overlap
)


def base_on_base(f, bases, spans, P=BOB):
    """Is flat base `f` a second base sitting just above an earlier base that broke out while the S&P 500 pulled back?

    `bases`: dicts with name, pivot, brk (date of that base's breakout week). `spans`: S&P 500 pullbacks (start, end, fall).
    Returns a dict (name, pivot, brk, adv, market, near) or None. Information only: never rejects a base."""
    if f.get("htf") or f.get("asc"):
        return None
    cand = [
        b for b in bases
        if b["brk"] < f["start"] and (f["start"] - b["brk"]).days <= P["within"] * 7 and f["pivot"] > b["pivot"]
    ]
    if not cand:
        return None
    b = max(cand, key=lambda x: x["brk"])
    adv = f["pivot"] / b["pivot"] - 1
    if adv > P["adv"] or f["low"] < b["pivot"] * (1 - P["sag"]):
        return None
    hi = f["end"]
    market = [(a, z, fall) for a, z, fall in spans if fall <= -P["market"] and a <= hi and z >= b["brk"]]
    if not market:
        return None
    a, z, fall = max(market, key=lambda m: m[1])
    near = [f"stock gained {adv*100:.0f}% from the first pivot (the book: it could not rise a normal 20% to 30%)"] if adv > P["book_adv"] else []
    return dict(name=b["name"], pivot=b["pivot"], brk=b["brk"], adv=adv * 100, market=(a, z, fall), near=near)


def flat_near(r, P=FLAT):
    """Flags for a flat base outside the book's ranges. Information only: nothing here removes a base."""
    near = []
    lo, hi = P["book_len"]
    if r["len"] < lo:
        near.append("short for a flat base (the book says 5 to 7 weeks)")
    if r["rise"] < P["rise"] * 100:
        near.append("prior rise 15% to 20%")
    return near


def distinct(res):
    """Keep real base candidates only (prior advance of at least 15%), one per base (longest window when windows overlap)."""
    ok = [r for r in res if r["ok_up"]]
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
    dbs = [row for row in find(w) if (row["break_wk"] or w.index[-1]) >= start]
    handled = cups_all(w)
    cups = [
        row for row in handled + cups_nohandle(w, handled) if w.index[row["i"]] >= start - pd.Timedelta(days=1)
    ]
    cups.sort(key=lambda row: row["k"])
    flats = distinct(flat_bases(w))
    for row in flats:
        row["status"] = status(w, row)
        row["near"] = flat_near(row)
    flats += [row for row in high_tight_flags(w) if row["status"] != "broke down"]
    flats += [row for row in ascending_bases(w) if row["status"] != "broke down"]
    flats.sort(key=lambda row: row["start"])
    flats = [row for row in flats if row["end"] >= start]
    ix = w.index
    items = []
    for number, row in enumerate(dbs):
        items.append(
            dict(
                key=("db", number),
                kind="double bottom",
                start=row["low1"],
                end=row["break_wk"] or w.index[-1],
                forming=row["forming"],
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
                name=cup_name(row["k"] - row["i"]).replace("with handle", "(no handle)") if row.get("nohandle") else cup_name(row["k"] - row["i"]),
                nohandle=bool(row.get("nohandle")),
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
                kind="high tight flag" if row.get("htf") else "ascending base" if row.get("asc") else "flat base",
                start=row["start"],
                end=end,
                forming=row["status"] == "forming",
            )
        )
    return dbs, cups, flats, *resolve_overlaps(items)


def resolve_overlaps(items):
    """Return hidden keys and labels using the retained 50%/85% rules."""
    priority = ["high tight flag", "cup with handle", "double bottom", "ascending base", "flat base"]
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
