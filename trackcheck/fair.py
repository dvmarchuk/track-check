"""
What a percentage may say. 150 to 250 notes sound like a lot, but notes of one phrase go wrong together, so two singers, or two
Sundays, can differ by several points through luck alone. Everything here works on whole phrases, never on single notes.
With a few misses there is always a "worst note". Picked on one half of a recording it is ordinary in the other half, so none is ever named.

All functions take notes as results.json has them (who, song, a, b, off, target), only the held ones: 0.5 seconds or longer.
A note may also carry "state", the word of a second check: 0 fine, 1 off, 2 too unclear to call. Then that counts, not the cents, and
the unclear ones are left out.
"""

from collections import defaultdict

import numpy as np
from scipy.stats import binomtest, fisher_exact

OFF = 35  # cents
LEAST = 50  # held notes under which a percentage says too little
BREATH = 1.0  # seconds without a note that end a phrase
SURE = 0.05  # the chance that is accepted of saying something that was only luck
PARTS = ("low", "middle", "high")


def is_off(u):
    return u["state"] == 1 if "state" in u else abs(u["off"]) >= OFF


def clear(notes):
    """the notes that could be called"""
    return [u for u in notes if u.get("state") != 2]


def phrases(notes):
    """lists of notes sung in one go"""
    out, last = [], None
    for u in sorted(notes, key=lambda u: (u["song"], u["a"])):
        if last is None or u["song"] != last["song"] or u["a"] - last["b"] > BREATH:
            out.append([])
        out[-1].append(u)
        last = u
    return out


def _counts(notes):
    P = phrases(clear(notes))
    return np.array([[len(p), sum(is_off(u) for u in p)] for p in P], float).reshape(-1, 2)


def share(notes):
    """how many were off, and the range the true share lies in 95 times out of 100: n, k, percent, low, high (percent: None if too few)"""
    C = _counts(notes)
    n, k = C.sum(0) if len(C) else (0.0, 0.0)
    if not n:
        return dict(n=0, k=0, percent=None, low=None, high=None)
    p = k / n
    wide = 1.0
    if 0 < p < 1 and len(C) > 5:  # how much phrases spread more than single notes would
        v = ((C[:, 1] - p * C[:, 0]) ** 2).sum() * len(C) / (len(C) - 1) / n**2
        wide = max(1.0, v / (p * (1 - p) / n))
    m, z = n / wide, 1.96
    mid = (p + z * z / 2 / m) / (1 + z * z / m)
    half = z * np.sqrt(p * (1 - p) / m + z * z / 4 / m**2) / (1 + z * z / m)
    lo, hi = max(0.0, mid - half), min(1.0, mid + half)
    r = lambda v: round(float(v) * 100, 1)
    return dict(n=int(n), k=int(k), percent=r(p) if n >= LEAST else None, low=r(lo), high=r(hi))


def _shuffle_p(A, B, rounds, seed):
    """how often chance alone makes two piles of phrases differ as much as A and B do"""
    rng = np.random.default_rng(seed)
    X, n = np.concatenate([A, B]), len(A)
    gap = lambda a, b: abs(a[..., 1].sum(-1) / np.maximum(a[..., 0].sum(-1), 1) - b[..., 1].sum(-1) / np.maximum(b[..., 0].sum(-1), 1))
    seen = gap(A, B)
    Y = X[rng.permuted(np.tile(np.arange(len(X)), (rounds, 1)), axis=1)]
    return (1 + (gap(Y[:, :n], Y[:, n:]) >= seen - 1e-12).sum()) / (rounds + 1)


def stand_apart(notes, rounds=4000):
    """who was off clearly more or clearly less often than the others: {name: "more" or "less"}. Empty: no real difference."""
    by = defaultdict(list)
    for u in notes:
        by[u["who"]].append(u)
    C = {w: _counts(q) for w, q in by.items() if len(clear(q)) >= LEAST}
    if len(C) < 2:
        return {}
    out, left = {}, dict(C)
    while len(left) > 1:  # the clearest one first, then again without them
        names = sorted(left)
        P = []
        for i, w in enumerate(names):
            rest = np.concatenate([left[v] for v in names if v != w])
            P.append((_shuffle_p(left[w], rest, rounds, 7 + i) * len(names), _share_of(left[w]) - _share_of(rest), w))
        sure = [(gap, w) for p, gap, w in P if p < SURE]
        if not sure:
            break
        if len(left) > 2:  # the biggest gap, not the smallest chance: one who is off a lot makes everybody differ from the rest
            gap, w = max(sure, key=lambda q: (round(abs(q[0]), 9), q[0]))
        else:  # both differ by the same: the one who was off more is named, or the other one when somebody is named for that already
            gap, w = (min if "more" in out.values() else max)((gap, w) for _, gap, w in P)
        left.pop(w)
        out[w] = "more" if gap > 0 else "less"
    return out


def _share_of(C):
    return C[:, 1].sum() / max(C[:, 0].sum(), 1)


def changes(before, now, rounds=20000):
    """
    two services, everyone who sang in both: {name: "more" or "less"}, only where the change is no luck. Six people are six chances
    for luck to look like news, so the limit is made stricter by that number (Holm). The list is for one pair of services: a later
    service never changes what an earlier page said. With unclear notes, the change must also point the same way when they count as off.
    """
    A, B, K = defaultdict(list), defaultdict(list), {}
    for u in before:
        A[u["who"]].append(u)
    for u in now:
        B[u["who"]].append(u)
    for w in sorted(set(A) & set(B)):
        a, b = _counts(A[w]), _counts(B[w])
        if len(a) and len(b) and min(a[:, 0].sum(), b[:, 0].sum()) >= LEAST:
            K[w] = (_shuffle_p(a, b, rounds, 3), np.sign(_share_of(b) - _share_of(a)))
    out = {}
    for i, (w, (p, way)) in enumerate(sorted(K.items(), key=lambda k: k[1][0])):
        if p * (len(K) - i) >= 0.05:
            break
        wide = [_share_of(_counts([dict(u, state=int(u.get("state", is_off(u)) > 0)) for u in q[w]])) for q in (A, B)]
        if way * (wide[1] - wide[0]) > 0:
            out[w] = "more" if way > 0 else "less"
    return out


def hard_songs(notes, rounds=4000, looks=None):
    """songs in which one person was clearly off more often than in their other songs. looks: how many such tests are made in all"""
    by = defaultdict(list)
    for u in notes:
        by[u["song"]].append(u)
    C = {s: _counts(q) for s, q in by.items() if len(clear(q)) >= 15}
    if len(C) < 2:
        return []
    looks = looks or len(C)
    out = []
    for s in sorted(C):
        rest = np.concatenate([C[v] for v in C if v != s])
        here = C[s][:, 1].sum() / C[s][:, 0].sum()
        if here > rest[:, 1].sum() / rest[:, 0].sum() and _shuffle_p(C[s], rest, max(rounds, 40 * looks), 11 + s) * looks < 0.05:
            out.append(s)
    return out


def low_and_high(services, rounds=4000):
    """
    Do low notes go off more often than high ones? services: a list of note lists, one per service, all there are: one service alone
    is nearly always too little. Lowest against highest quarter of everyone's own range that day.
    Returns low and high (percent off), worse (how often low was worse, high was worse), times (how much likelier a low note is off,
    with its range) and real.
    """
    Q, rng = [], np.random.default_rng(5)
    for notes in services:
        by = defaultdict(list)
        for u in clear(notes):
            by[u["who"]].append(u)
        for q in by.values():
            q.sort(key=lambda u: (u["song"], u["a"]))
            t = np.array([u["target"] for u in q], float)
            r = (np.searchsorted(np.sort(t), t, "left") + np.searchsorted(np.sort(t), t, "right") + 1) / 2 / len(t)
            lo, hi, o = r <= 0.25, r > 0.75, np.array([is_off(u) for u in q])
            if min(lo.sum(), hi.sum()) >= 8:
                Q.append((lo, hi, o))
    if not Q:
        return None
    n, m = sum(q[0].sum() for q in Q), sum(q[1].sum() for q in Q)
    k, j = sum((q[0] & q[2]).sum() for q in Q), sum((q[1] & q[2]).sum() for q in Q)
    gap = [(o[lo].mean() - o[hi].mean(), lo.sum() * hi.sum() / (lo.sum() + hi.sum())) for lo, hi, o in Q]

    def odds(Q):  # Mantel and Haenszel: every singer is compared only with their own day
        up = sum((lo & o).sum() * (hi & ~o).sum() / (lo.sum() + hi.sum()) for lo, hi, o in Q)
        dn = sum((lo & ~o).sum() * (hi & o).sum() / (lo.sum() + hi.sum()) for lo, hi, o in Q)
        return (up + 0.25) / (dn + 0.25)

    seen = np.log(odds(Q))
    luck = np.array([np.log(odds([(lo, hi, np.roll(o, rng.integers(len(o)))) for lo, hi, o in Q])) for _ in range(rounds)])
    p = (1 + (np.abs(luck) >= abs(seen)).sum()) / (rounds + 1)
    return dict(low=round(float(k / n) * 100, 1), high=round(float(j / m) * 100, 1), worse=[int(sum(g > 0 for g, _ in gap)), int(sum(g < 0 for g, _ in gap))],
                times=[round(float(np.exp(seen + z * luck.std())), 1) for z in (0, -1.96, 1.96)], real=bool(p < 0.01 and len(Q) >= 5), p=round(float(p), 4))


def differ(k, n, others, total):
    """chance that k misses in n notes against others in total is luck"""
    return fisher_exact([[k, n - k], [others, total - others]])[1]


def side(flat, sharp):
    """"flat" or "sharp" when the misses clearly go one way, else None"""
    if flat + sharp == 0 or binomtest(flat, flat + sharp).pvalue >= SURE:
        return None
    return "flat" if flat > sharp else "sharp"


def thirds(targets):
    """0, 1 or 2 for every note: the low, middle and high part of this singer's own range. A key is never split between two parts."""
    T = np.asarray(targets)
    keys = np.unique(T)
    if len(keys) < 3:
        return None
    upto = np.array([np.mean(T <= k) for k in keys])
    a = int(np.argmin(abs(upto[:-2] - 1 / 3)))
    b = a + 1 + int(np.argmin(abs(upto[a + 1 : -1] - 2 / 3)))
    return (T > keys[a]).astype(int) + (T > keys[b])


def range_parts(targets, off):
    """[(lowest key, highest key, notes, misses)] for low, middle, high, or None when there are too few notes to split"""
    p, T, off = thirds(targets), np.asarray(targets), np.asarray(off, bool)
    if p is None or min(np.bincount(p, minlength=3)) < 10:
        return None
    return [(int(T[p == i].min()), int(T[p == i].max()), int((p == i).sum()), int(off[p == i].sum())) for i in range(3)]


def weak_part(parts, looks=1):
    """"low" or "high" when that end of the range clearly slips more than the other. looks: how many singers are asked about"""
    if not parts:
        return None
    (_, _, n, k), (_, _, m, j) = parts[0], parts[2]
    if differ(k, n, j, m) * looks >= SURE:
        return None
    return "low" if k / n > j / m else "high"
