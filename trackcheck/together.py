"""
Do the singers start and end a phrase together? Works on the cleaned voices of a song (check.analyze_song, "clean").

A start or an end counts only when a stricter and a looser limit put it at the same place, so a voice that fades away is left out.
"""

import numpy as np
from scipy.signal import butter, sosfiltfilt

STEP = 0.01  # seconds
PAUSE = 0.35  # a shorter silence belongs to the phrase
SHORTEST = 0.3
WINDOW = 0.4  # how far apart two singers may be and still mean the same start or end
SINGERS = 3
LOOSE = 150  # ms from first to last that is worth a listen


def _level(x, rate):
    h = int(rate * STEP)
    y = sosfiltfilt(butter(2, [200, min(7000, rate * 0.45)], "band", fs=rate, output="sos"), x)
    n = len(y) // h
    return 10 * np.log10(np.convolve((y[: n * h].reshape(n, h) ** 2).mean(1), np.ones(3) / 3, "same") + 1e-12)


def _sung(e, on, off):
    act, s = np.zeros(len(e), bool), False
    for i, v in enumerate(e):
        s = v > off if s else v > on
        act[i] = s
    d = np.diff(np.r_[0, act.astype(int), 0])
    out = []
    for a, b in zip(np.nonzero(d == 1)[0], np.nonzero(d == -1)[0]):
        if out and a - out[-1][1] < PAUSE / STEP:
            out[-1][1] = b
        else:
            out.append([a, b])
    return [r for r in out if r[1] - r[0] >= SHORTEST / STEP]


def edges(x, rate):
    """seconds of the sure starts and the sure ends of one voice"""
    e = _level(x, rate)
    if not len(e):
        return [], []
    e = e - np.percentile(e, 95)
    A, B = _sung(e, -22, -26), _sung(e, -27, -32)
    S, E = [], []
    for a, b in A:
        m = [r for r in B if r[0] <= b and r[1] >= a]
        if m:
            if abs(a - m[0][0]) <= 6:
                S.append(a * STEP)
            if abs(b - m[-1][1]) <= 12:
                E.append(b * STEP)
    return S, E


def _meet(T):
    """T: one list of times per singer. Moments where enough of them do it: list of {singer: time}"""
    A = sorted((t, j) for j, ts in enumerate(T) for t in ts)
    out, used = [], set()
    for k, (t, j) in enumerate(A):
        if k in used:
            continue
        g, ids = {j: t}, [k]
        for m in range(k + 1, len(A)):
            if A[m][0] - t > WINDOW:
                break
            if A[m][1] not in g:
                g[A[m][1]] = A[m][0]
                ids.append(m)
        if len(g) >= SINGERS:
            out.append(g)
            used.update(ids)
    return out


def check(voices, rate, names, start=0.0):
    """
    voices: one cleaned voice per singer. start: the time of the first sample. Returns starts and ends, each a dict with
    moments (time, spread in ms, who in order), usual (ms, the middle spread), loose (share over LOOSE), people ({name: [ms, n]},
    the usual distance to the others, + is late)
    """
    out = {}
    E = [edges(np.asarray(v, float), rate) for v in voices]
    for part, name in ((0, "starts"), (1, "ends")):
        G = _meet([e[part] for e in E])
        M, D = [], {n: [] for n in names}
        for g in G:
            q = sorted(g.items(), key=lambda i: i[1])
            M.append(dict(t=round(float(start + q[0][1]), 2), spread=round((q[-1][1] - q[0][1]) * 1000),
                          who=[[names[j], round((t - q[0][1]) * 1000)] for j, t in q]))
            for j, t in g.items():
                D[names[j]].append((t - np.median([v for i, v in g.items() if i != j])) * 1000)
        s = [m["spread"] for m in M]
        out[name] = dict(moments=M, usual=round(float(np.median(s))) if s else None,
                         loose=round(float(np.mean(np.array(s) > LOOSE)), 2) if s else None,
                         people={n: [round(float(np.median(d))), len(d)] for n, d in D.items() if len(d) >= 10})
    return out
