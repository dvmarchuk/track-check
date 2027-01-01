"""
Chord names from notes. A chord can only start where something is struck; the whole song is split into chords at once,
the split that explains the notes best wins. Jazz chords, passing chords and single walking notes are kept.

N: piano notes (start, end, key number, strength, ...). B: bass notes (start, end, key number, unsteadiness, level).
The weights in W were fitted on made-up songs where every chord is known.
"""

import numpy as np

NM = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
# kind: (must have, belongs too, cost)
Q = {
    "": ((0, 4, 7), (), 0),
    "m": ((0, 3, 7), (), 0),
    "7": ((0, 4, 10), (7,), 0.25),
    "maj7": ((0, 4, 11), (7,), 0.25),
    "m7": ((0, 3, 10), (7,), 0.1),
    "sus4": ((0, 5, 7), (), 0.35),
    "7sus4": ((0, 5, 10), (7,), 0.45),
    "sus2": ((0, 2, 7), (), 0.45),
    "add9": ((0, 2, 4), (7,), 0.35),
    "madd9": ((0, 2, 3), (7,), 0.5),
    "9": ((0, 2, 4, 10), (7,), 0.45),
    "maj9": ((0, 2, 4, 11), (7,), 0.45),
    "m9": ((0, 2, 3, 10), (7,), 0.4),
    "6": ((0, 4, 9), (7,), 0.6),
    "m6": ((0, 3, 9), (7,), 0.8),
    "dim": ((0, 3, 6), (), 0.7),
    "dim7": ((0, 3, 6, 9), (), 0.6),
    "m7b5": ((0, 3, 6, 10), (), 0.5),
    "aug": ((0, 4, 8), (), 0.7),
    "7#5": ((0, 4, 8, 10), (), 0.7),
    "7b5": ((0, 4, 6, 10), (), 0.7),
    "maj7#5": ((0, 4, 8, 11), (), 0.75),
    "7b9": ((0, 1, 4, 10), (7,), 0.7),
    "7#9": ((0, 3, 4, 10), (7,), 0.8),
    "13": ((0, 4, 9, 10), (7,), 0.7),
    "5": ((0, 7), (), 0.6),
}
X3 = {"7no3": (0, 7, 10), "maj7no3": (0, 7, 11)}
KD = {
    **{k: "M" for k in ("", "7", "maj7", "add9", "9", "maj9", "6", "7b9", "7#9", "13", "7b5")},
    **{k: "m" for k in ("m", "m7", "madd9", "m9", "m6")},
    "dim": "d",
    "dim7": "d",
    "m7b5": "d",
    "aug": "a",
    "7#5": "a",
    "maj7#5": "a",
    "sus4": "s",
    "7sus4": "s",
    "sus2": "s",
    "5": "s",
}
CH = [(r, q) for q in Q for r in range(12)]
ROOT = np.array([r for r, q in CH])
COST = np.array([Q[q][2] for r, q in CH])
MUST = np.zeros((len(CH), 12))
BEL = np.zeros((len(CH), 12))
for i, (r, q) in enumerate(CH):
    m, b, _ = Q[q]
    for k in m:
        MUST[i, (r + k) % 12] = 1
    for k in b:
        BEL[i, (r + k) % 12] = 1
EXO = np.array([q in ("7b5", "7#5", "7b9", "7#9", "maj7#5", "aug") for r, q in CH]) * 1.0
NOT = 1 - np.maximum(MUST, BEL)
TH = np.zeros((len(CH), 12))
for i, (r, q) in enumerate(CH):
    if KD[q] in "Mmda":
        TH[i, (r + (3 if KD[q] in "md" else 4)) % 12] = 1
W = dict(
    hit=0.742,
    miss=1.573,
    bel=0.161,
    out=2.899,
    bass=1.184,
    bin=1.041,
    bout=0.658,
    cost=0.554,
    seg=0.727,
    dur=0.691,
    lin=0.128,
    short=0.424,
    one=2.82,
    mrg=0.418,
    noroot=0.597,
    n3=0.3,
    exo=0.35,
)


def events(N, B, a, z, gap=0.07):
    """moments where something is struck; close strikes count as one"""
    t = np.sort(np.r_[N[:, 0], B[:, 0]] if len(B) else N[:, 0])
    t = t[(t >= a) & (t < z)]
    o = []
    for x in t:
        if o and x - o[-1][0] < gap:
            o[-1].append(x)
        else:
            o.append([x])
    return np.array([np.median(x[: max(1, len(x))]) for x in o] + [z])


def tables(N, B, T, w):
    """for every gap between strikes: how long each step sounds in it, and which note is lowest"""
    n = len(T) - 1
    S = np.zeros((n, 12))
    H = np.zeros((n, 12))
    L = np.zeros((n, 12))
    D = np.diff(T)
    for s, e, m, v in N[:, :4]:
        i = max(0, np.searchsorted(T, s + 0.045) - 1)
        p = int(m) % 12
        k = i
        while k < n and T[k] < e - 0.03:
            o = min(e, T[k + 1]) - max(T[k], s - 0.05)
            if o > 0:
                if k == i:
                    S[k, p] = max(S[k, p], min(1, v))
                H[k, p] = max(H[k, p], min(1, o / D[k]) * min(1, v) * np.exp(-max(0, T[k] - s - 0.8) / 2.0))
            k += 1
    lowp = [[] for _ in range(n)]
    for s, e, m, v in N[:, :4]:
        if m <= 52:
            i = max(0, np.searchsorted(T, s + 0.045) - 1)
            k = i
            while k < n and T[k] < e - 0.05:
                lowp[k].append((m, min(e, T[k + 1]) - max(T[k], s - 0.05)))
                k += 1
    cur = None  # (note, last moment it sounded): a broken chord going up keeps its lowest note as the bass
    for k in range(n):
        c = [(m, o) for m, o in lowp[k] if o > 0.35 * D[k] or o > 0.09 and D[k] > 0.2]
        m = int(min(c)[0]) if c else None
        if cur and T[k] - cur[1] < 0.9 and (m is None or m > cur[0] + 3):
            L[k, cur[0] % 12] = 0.7
            if m is not None and T[k] - cur[1] > 0.45:
                L[k, m % 12] = 0.4
        elif m is not None:
            L[k, m % 12] = 0.8
            cur = (m, T[k + 1])
        if m is not None and cur and m == cur[0]:
            cur = (m, T[k + 1])
    for s, e, m, q, l in B:
        if q > 0.3 or l < -45 or m < 27.5:
            continue
        i = max(0, np.searchsorted(T, s + 0.045) - 1)
        k = i
        p = int(round(m)) % 12
        while k < n and T[k] < e - 0.05:
            if min(e, T[k + 1]) - max(T[k], s - 0.05) > 0.4 * D[k]:
                L[k] *= 0.5
                L[k, p] = max(L[k, p], 1.0)
            k += 1
    return S, H, L, D


def decode(N, B, a, z, w=W, maxseg=24):
    T = events(N, B, a, z)
    S, H, L, D = tables(N, B, T, w)
    n = len(D)
    if n < 1:
        return []
    # evidence adds up over a chord; each step counts by its share of the chord's time, struck notes count extra
    cH = np.r_[np.zeros((1, 12)), np.cumsum(H * D[:, None], 0)]
    cS = np.r_[np.zeros((1, 12)), np.cumsum(S, 0)]
    cL = np.r_[np.zeros((1, 12)), np.cumsum(L * D[:, None], 0)]
    # a change normally strikes two or more steps at once or moves the bass; one lone upper note is melody
    P = [set() for _ in range(n)]
    lo = np.zeros(n)
    for u in N:
        k = max(0, np.searchsorted(T, u[0] + 0.045) - 1)
        if k < n and abs(T[k] - u[0]) < 0.12:
            P[k].add(int(u[2]) % 12)
            lo[k] = max(lo[k], u[2] <= 52)
    for u in B:
        k = max(0, np.searchsorted(T, u[0] + 0.045) - 1)
        if 0 < k < n and abs(T[k] - u[0]) < 0.12 and u[3] < 0.3 and L[k].argmax() != L[k - 1].argmax():
            lo[k] = 1
    pen = np.array([0 if len(P[k]) > 1 or lo[k] else 1.0 for k in range(n)])

    def score(i, j):
        d = T[j] - T[i]
        sh = (cH[j] - cH[i]) / d[:, None]
        st = np.minimum(1, cS[j] - cS[i])
        lb = (cL[j] - cL[i]) / d[:, None]
        pr = np.minimum(1, np.maximum(sh / 0.45, st * 0.55 * np.minimum(1, 0.35 / np.maximum(0.05, d))[:, None] + sh))
        pr = np.where(sh < 0.06, 0, pr)
        e = (
            w["hit"] * pr @ MUST.T
            - w["miss"] * (1 - pr) @ MUST.T
            + w["bel"] * pr @ BEL.T
            - w["out"] * np.minimum(1, sh / 0.5) @ NOT.T
            - w["cost"] * COST
        )
        e = e + w["bass"] * lb[:, ROOT] + w["bin"] * lb @ MUST.T - w["bout"] * lb @ NOT.T
        e = e - w.get("noroot", 0) * (1 - np.maximum(np.minimum(1, pr / 0.6), np.minimum(1, lb / 0.5)))[:, ROOT]
        e = e - w.get("exo", 0) * EXO - w.get("n3", 0) * (1 - np.minimum(1, pr / 0.5)) @ TH.T
        e = e - 1.5 * (np.maximum(sh, lb)[:, ROOT] < 0.05)  # never a root nobody plays
        q = sh.sum(1) < 0.15
        e[q] = (
            -0.5 + 0.3 * lb[q][:, ROOT] - 0.01 * COST - 0.2 * (np.array([c[1] for c in CH]) != "5")
        )  # piano silent: the bass note alone
        return e, d

    best = np.full(n + 1, -1e9)
    best[0] = 0
    bk = [None] * (n + 1)
    for j in range(1, n + 1):
        i = np.arange(max(0, j - maxseg), j)
        e, d = score(i, j)
        f = (
            (np.minimum(d, 2.5) ** w["dur"] * 2.2)[:, None] * e
            - w["seg"] * 2.2
            - ((d < 0.22) * w["short"] * 2 + w["lin"] * d + w["one"] * pen[i])[:, None]
        )
        k = f.argmax(1)
        v = best[i] + f[np.arange(len(i)), k]
        m = v.argmax()
        best[j] = v[m]
        bk[j] = (int(i[m]), int(k[m]))
    o = []
    j = n
    while j > 0:
        i, k = bk[j]
        o.append((T[i], T[j], k, (cL[j] - cL[i]) / (T[j] - T[i])))
        j = i
    G = []
    for s, e, k, l in o[::-1]:
        r, q = CH[k]
        b = int(l.argmax()) if l.max() > 0.3 else r
        G.append([s, e, r, KD[q], b, q])
    M = []
    for g in G:  # the same chord with a color note coming or going is one chord
        if (
            M
            and M[-1][2] == g[2]
            and M[-1][4] == g[4]
            and (
                M[-1][3] == g[3]
                and (M[-1][5] == g[5] or min(g[1] - g[0], M[-1][1] - M[-1][0]) < w["mrg"])
                or "s" in (g[3], M[-1][3])
                and min(g[1] - g[0], M[-1][1] - M[-1][0]) < 0.35
            )
        ):
            m = M[-1]
            keep = m if (m[1] - m[0] >= g[1] - g[0]) else g
            if m[5] != g[5]:
                i, j = np.searchsorted(T, m[0] + 1e-4) - 1, np.searchsorted(T, g[1] - 1e-4)
                e = score(np.array([max(0, i)]), j)[0][0]
                c = [k for k in range(len(CH)) if CH[k][0] == g[2] and KD[CH[k][1]] == keep[3]]
                m[5] = CH[c[int(np.argmax(e[c]))]][1]
                m[3] = keep[3]
            m[1] = g[1]
        else:
            M.append(list(g))
    return [
        dict(s=float(s), e=float(e), r=r, q=q, b=b, k=k, walk=False, name=NM[r] + q + ("/" + NM[b] if b != r else ""))
        for s, e, r, k, b, q in M
    ]


JAZZ = ("7b5", "7#5", "7b9", "7#9", "13", "maj7#5", "dim7", "m7b5", "m6", "9")


def label(r, q, b):
    if q == "maj7#5":
        return NM[(r + 4) % 12] + "/" + NM[r]
    return NM[r] + q + ("/" + NM[b] if b != r else "")


def simple(O, N):
    """one name for a chord whose color notes come and go: same root, same bass, thirds that agree"""
    G = []
    for q in O:
        op = lambda x: x["q"] in ("5", "sus2") or x["k"] == "s" and x["e"] - x["s"] < 0.35
        if G:
            g = G[-1]
            same = g["r"] == q["r"] and g["b"] == q["b"] and abs(g["e"] - q["s"]) < 0.02
            if (
                same
                and (g["k"] == q["k"] or op(g) or op(q))
                and not (
                    {g["q"], q["q"]} & set(JAZZ) and g["q"] != q["q"] and min(g["e"] - g["s"], q["e"] - q["s"]) > 0.3
                )
            ):
                k = g if op(q) and not op(g) else q if op(g) and not op(q) else max(g, q, key=lambda x: x["e"] - x["s"])
                g["parts"].append((q["e"] - q["s"], q["q"], q["k"]))
                g.update(e=q["e"], k=k["k"], q=k["q"])
                continue
        G.append(dict(q, parts=[(q["e"] - q["s"], q["q"], q["k"])]))
    for g in G:
        if g["q"] == "7#9":  # both thirds have to be struck in this chord, not left over from the one before
            st = {int(u[2] - g["r"]) % 12 for u in N if g["s"] - 0.06 <= u[0] < g["e"] - 0.05}
            if 3 not in st or 4 not in st:
                g["q"], g["k"] = ("m7", "m") if 4 not in st else ("7", "M")
        if len(g["parts"]) > 1 and g["q"] not in JAZZ:
            w = np.zeros(12)
            for u in N[(N[:, 1] > g["s"]) & (N[:, 0] < g["e"])]:
                w[int(u[2]) % 12] += min(1, 1.1 * u[3]) * (min(g["e"], u[1]) - max(g["s"], u[0]))
            w = np.minimum(1, w / (g["e"] - g["s"]))
            f = lambda k: w[(g["r"] + k) % 12]
            th = 0.28
            if g["k"] in "Mm":
                a, b, n = (f(11) > th and g["k"] == "M"), f(10) > th, f(2) > th + 0.05
                g["q"] = {
                    "M": "maj9"
                    if a and n
                    else "maj7"
                    if a
                    else "9"
                    if b and n
                    else "7"
                    if b
                    else "add9"
                    if n
                    else "6"
                    if f(9) > 0.45
                    else "",
                    "m": "m9" if b and n else "m7" if b else "madd9" if n else "m",
                }[g["k"]]
        if g["k"] in "Mm":  # never write a third that nobody played
            w = np.zeros(12)
            for u in N[(N[:, 1] > g["s"] + 0.03) & (N[:, 0] < g["e"] - 0.05)]:
                w[int(u[2]) % 12] += min(1, 1.1 * u[3]) * (min(g["e"], u[1]) - max(g["s"], u[0]))
            f = lambda k: w[(g["r"] + k) % 12] / (g["e"] - g["s"])
            if f(4 if g["k"] == "M" else 3) < 0.04:
                if g["b"] == g["r"] and f(2) > 0.2 and f(7) > 0.2 and max(f(11), f(10)) > 0.2:  # C under D, G, B is G/C
                    g["q"], g["k"] = ("", "M") if f(11) >= f(10) else ("m", "m")
                    g["r"] = (g["r"] + 7) % 12
                else:
                    g["q"] = (
                        "7sus4"
                        if f(10) > 0.25 and f(5) > 0.2
                        else "7no3"
                        if f(10) > 0.25
                        else "maj7no3"
                        if f(11) > 0.25
                        else "sus4"
                        if f(5) > 0.3 and f(5) > f(2)
                        else "sus2"
                        if f(2) > 0.2
                        else "5"
                    )
                    g["k"] = "s"
            if g["q"] == "6" and g["b"] == g["r"] and f(7) < 0.1:  # C6 without its G is Am/C
                g["r"], g["q"], g["k"] = (g["r"] + 9) % 12, "m", "m"
        g["name"] = label(g["r"], g["q"], g["b"])
    return G


def pcs(o):
    m, b, _ = Q[o["q"]] if o["q"] in Q else (X3[o["q"]], (), 0)
    return {(o["r"] + x) % 12 for x in m + b} | {o["b"]}


def walks(O, N, B):
    """short steps that are one low note, not a chord, and low notes between chords that lead by step into the next low note"""
    st = lambda a, b, lowonly=False: {
        int(u[2]) % 12 for u in N if a - 0.05 <= u[0] < b - 0.05 and u[3] > 0.5 and (not lowonly or u[2] <= 56)
    }
    bs = lambda a, b: {int(round(u[2])) % 12 for u in B if a - 0.05 <= u[0] < b - 0.05 and u[3] < 0.3 and u[4] > -45}
    R = []
    for q in O:
        d = q["e"] - q["s"]
        if R and not R[-1]["walk"] and q["q"] == "5" and q["r"] == q["b"] == R[-1]["b"] and not st(q["s"], q["e"]):
            R[-1]["e"] = q["e"]
            continue  # the bass holds on, the piano rests
        up = st(q["s"], q["e"])
        al = up | bs(q["s"], q["e"])
        if R and d < 0.6 and len(al) <= 1:
            p = list(al)
            prev = next((x for x in R[::-1] if not x["walk"]), None)
            if not p or prev and p[0] == prev["b"]:
                R[-1]["e"] = q["e"]
                continue
            R.append(dict(q, walk=True, name=NM[p[0]], b=p[0]))
            continue
        prev = next((x for x in R[::-1] if not x["walk"]), None)
        if (
            prev
            and d < 0.75
            and q["b"] not in pcs(prev)
            and al - pcs(prev) == {q["b"]}
            and (q["b"] in st(q["s"], q["e"], True) | bs(q["s"], q["e"]))
        ):  # only the bottom note is new
            R.append(dict(q, walk=True, name=NM[q["b"]]))
            continue
        R.append(q)
    L = sorted(
        [(u[0], u[1], int(u[2])) for u in N if u[2] < 56 and u[3] > 0.55]
        + [(u[0], u[1], int(round(u[2]))) for u in B if u[3] < 0.3 and u[4] > -40 and u[1] - u[0] >= 0.15]
    )
    add = []
    for s, e, m in L:
        if e - s > 0.6:
            continue
        c = [q for q in R if q["s"] - 0.03 <= s < q["e"] - 0.03 and not q["walk"]]
        if not c or m % 12 in pcs(c[0]) or abs(s - c[0]["s"]) < 0.12:
            continue
        if not any((m - l[2]) % 12 in (1, 2, 10, 11) for l in L if s + 0.1 < l[0] < s + 0.75):
            continue
        if any(q["walk"] and abs(q["s"] - s) < 0.2 for q in R + add):
            continue
        if any(not q["walk"] and -0.05 <= q["s"] - s < 0.2 and m % 12 in pcs(q) for q in R):
            continue
        add.append(dict(c[0], s=s, e=e, walk=True, name=NM[m % 12], b=m % 12))
    o = []
    for q in sorted(R + add, key=lambda q: q["s"]):
        if q["walk"] and o and o[-1]["walk"] and o[-1]["b"] == q["b"] and q["s"] - o[-1]["s"] < 0.7:
            o[-1]["e"] = q["e"]
            continue
        o.append(q)
    return o


def read(N, B, a, z, w=W):
    """list of dicts: s start, e end, r root 0-11, q kind, b bass, walk (a single low note, not a chord), name"""
    return walks(simple(decode(N, B, a, z, w), N), N, B)
