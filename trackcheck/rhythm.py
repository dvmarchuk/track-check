"""Drum hits, tempo over the song, the beat, and how far the other players sit from the drums."""

import numpy as np
from scipy.optimize import linprog
from scipy.signal import find_peaks
from scipy.sparse.csgraph import connected_components

from .notes import flux, locate

STEP = 0.005


def drum_hits(x, rate):
    """rows of time, strength; and the two curves the beat is read from"""
    F, T = flux(x, rate, 40, min(14000, rate / 2 - 100), 0.010, lag=3)
    p90 = np.percentile(F, 90)
    p, _ = find_peaks(F, height=p90, distance=22, prominence=p90 * 0.6)
    hits = np.c_[locate(F, T, T[p], 0.01, 0.01, 1e-9), F[p]]
    hits = hits[~np.isnan(hits[:, 0])]
    K, TK = flux(x, rate, 35, 110, 0.03)
    g = np.arange(0, len(x) / rate, STEP)
    e, k = np.interp(g, T, F), np.interp(g, TK, K)
    c = e / (np.percentile(e, 99) + 1e-9) + 0.7 * k / (np.percentile(k, 99) + 1e-9)
    return hits, np.convolve(c, np.hanning(7) / 3, "same")


def _comb(hits, a, z, grid, win=8):
    """beats a minute from the hits alone, 8 s windows: rows of time, tempo, how clear"""
    w = np.minimum(hits[:, 1], np.percentile(hits[:, 1], 80))
    out = []
    for s in np.arange(a, z - win + 1, 4):
        k = (hits[:, 0] >= s) & (hits[:, 0] < s + win)
        if k.sum() < 10:
            continue
        ph = 2j * np.pi * (hits[k, 0] - s)[:, None] * grid / 60
        h = (abs((w[k, None] * np.exp(ph)).sum(0)) + abs((w[k, None] * np.exp(2 * ph)).sum(0))) / w[k].sum()
        out.append((s + win / 2, h))
    return out


def tempo(hits, curve, a, z):
    """None without a steady beat, else a dict: bpm, line (time, tempo; only where two readings agree), beats"""
    inside = hits[(hits[:, 0] >= a) & (hits[:, 0] < z)]
    if len(inside) < 30:
        return None
    grid = np.arange(60, 181, 0.25)
    W = _comb(inside, a, z, grid)
    if len(W) < 3:
        return None
    # the song's tempo: clear in most windows, near the usual counting speed
    total = np.mean([h for _, h in W], 0) * np.exp(-0.5 * (np.log2(grid / 105) / 0.9) ** 2)
    x = curve[int(a / STEP) : int(z / STEP)]
    # the beat itself is louder than the points between the beats: this settles half and double speed
    best, bpm = -1, None
    peaks, _ = find_peaks(np.r_[0, total, 0], height=total.max() * 0.7)
    for i in peaks - 1:
        b = _beats(x, grid[i])
        if len(b) < 8:
            continue
        s = total[i] * (0.5 + x[b].mean() / (x.mean() * 4 + 1e-9))
        if s > best:
            best, bpm = s, float(grid[i])
    if bpm is None:
        return None
    near = (grid > bpm * 0.87) & (grid < bpm * 1.15)
    loc = np.array([(t, grid[near][h[near].argmax()]) for t, h in W])
    if bpm >= 120:
        # eighths on the hi-hat make a slow beat look twice as fast: then every second "beat" is only half as strong (0.35 to 0.55).
        # In a fast beat of nothing but kick and snare the kick is the weaker one, but mostly not by that much (0.6).
        # A soft kick without any hi-hat can't be told from the slow beat here (0.4 to 0.55) and comes out at half speed.
        # Compared 16 beats at a time: when the drums rest, the count can slip by one, and then the strong beats are the other ones
        top = np.array([x[max(0, i - 8) : i + 8].max() for i in _beats(x, bpm)])
        two = np.sort(top[: len(top) // 16 * 16].reshape(-1, 8, 2).mean(1), 1).sum(0)
        if two[0] < 0.57 * two[1]:
            bpm, loc[:, 1] = bpm / 2, loc[:, 1] / 2
    b = a + _beats(x, bpm) * STEP
    d = np.abs(b[:, None] - inside[:, 0])
    snap = np.where(d.min(1) < 0.045, inside[d.argmin(1), 0], b)
    on = d.min(1) < 0.045
    keep = (b > inside[0, 0] - 0.5) & (b < inside[-1, 0] + 0.5)
    b, snap, on = b[keep], snap[keep], on[keep]
    if len(b) < 20:
        return None
    n = 8
    rate = 60 * n / (snap[n:] - snap[:-n])
    mid = (snap[n:] + snap[:-n]) / 2
    t = np.arange(snap[0] + 4, snap[-1] - 4, 2.0)
    line = np.array([np.median(rate[abs(mid - u) < 5]) if (abs(mid - u) < 5).any() else np.nan for u in t])
    smooth = [np.median(loc[max(0, i - 1) : i + 2, 1]) for i in range(len(loc))]
    agree = np.abs(line - np.interp(t, loc[:, 0], smooth)) < 1.5
    steady = []
    for i in range(4, len(b) - 4):
        w = np.r_[i - 4 : i, i + 1 : i + 5]
        w = w[on[w]]
        if on[i] and len(w) >= 5:
            steady.append((snap[i] - np.polyval(np.polyfit(w - i, snap[w], 1), 0)) * 1000)
    if agree.sum() < 5 or np.mean(agree) < 0.4:
        return None
    return dict(
        bpm=bpm,
        line=np.c_[t, line][agree],
        agree=float(np.mean(agree)),
        beats=snap,
        jitter=float(np.median(np.abs(steady))) if steady else None,
    )


def _beats(x, bpm, tight=350):
    """best path of beats through the curve (dynamic programming, after Ellis 2007); returns step numbers"""
    per = 60 / bpm / STEP
    n = len(x)
    lo, hi = int(per * 0.8), int(per * 1.25)
    if n < hi * 4:
        return np.zeros(0, int)
    score, back = x.astype(float).copy(), np.full(n, -1)
    g = np.arange(-hi, -lo + 1)
    cost = -tight * np.log(-g / per) ** 2 / 100
    for i in range(hi, n):
        s = score[i + g] + cost
        j = int(s.argmax())
        score[i] = x[i] + s[j]
        back[i] = i + g[j]
    i = n - int(per) + int(score[n - int(per) :].argmax())
    out = []
    while i >= 0:
        out.append(i)
        i = back[i]
    return np.array(out[::-1])


G = np.arange(-90, 91, 1.0)


def against_drums(att, hits, a, b):
    """
    The most common distance to the drum hits in ms (+ is late), how clear it is, how many notes. Not the nearest hit:
    that way misses a player who is late all the time.
    """
    q = att[(att[:, 0] >= a) & (att[:, 0] < b)]
    if len(q) < 10 or len(hits) < 10:
        return np.nan, 0.0, len(q)
    w = np.minimum(q[:, 1], np.percentile(att[:, 1], 80))
    cap = np.percentile(hits[:, 1], 80)
    h = np.zeros(len(G))
    for t, u in zip(q[:, 0], w):
        d = (t - hits[:, 0]) * 1000
        for j in np.nonzero(abs(d) < 130)[0]:
            h += min(hits[j, 1], cap) * u * np.exp(-0.5 * ((G - d[j]) / 11) ** 2)
    k = int(h.argmax())
    return float(G[k]), float(h[k] / (h.mean() + 1e-9)), len(q)


# ---- singers against each other -------------------------------------------------------------------------------------------

VOICE_RATE = 200  # steps a second


def onset_curve(x, rate=24000):
    """how much new sound a singer brings, 5 ms steps"""
    h, n = rate // VOICE_RATE, 1024
    count = max(0, (len(x) - n) // h)
    ref = np.sqrt(np.mean(x**2)) * 20 + 1e-9
    w, out, prev = np.hanning(n), np.zeros(count), None
    for a in range(0, count, 8000):
        i = np.arange(a, min(a + 8000, count))[:, None] * h + np.arange(n)
        Y = np.abs(np.fft.rfft(x[i] * w, axis=1))[:, 8:332]
        Y = np.log1p(Y.reshape(len(Y), -1, 12).sum(2) / ref)
        out[a : a + len(Y)] = np.maximum(np.diff(Y, axis=0, prepend=Y[:1] if prev is None else prev), 0).sum(1)
        prev = Y[-1:]
    k = np.hanning(9)
    return np.convolve(out, k / k.sum(), "same") if count > 9 else out


def lags(x, y):
    """ms of one singer against another every 5 seconds, from their onset curves, + is late. Left out where it can't be told"""
    n = min(len(x), len(y))
    W, m, out = 10 * VOICE_RATE, int(0.3 * VOICE_RATE), []
    for s in range(0, n - W, W // 2):
        a, b = x[s : s + W], y[s : s + W]
        a, b = a - a.mean(), b - b.mean()
        c = np.correlate(a, b[m:-m], "valid") / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-9)
        j = int(c.argmax())
        if c[j] > 0.25:
            out.append((j - m) / VOICE_RATE * 1000)
    return out


def voices_timing(pairs, n):
    """
    pairs: {(singer, other): ms}, for every two of n singers who could be compared. Returns ms for each singer, + is late, NaN where it
    can't be told: the times that fit all pairs best, with the middle singer at 0. Not each one against the sum of the others: a late
    singer is in that sum too, and then somebody who was on time seems to be early. Only two singers: each against the other
    """
    out = np.full(n, np.nan)
    if not pairs:
        return out
    P, ms = np.array(list(pairs)), np.array(list(pairs.values()))
    D, I = np.eye(n)[P[:, 0]] - np.eye(n)[P[:, 1]], np.eye(len(P))
    # the smallest sum of distances, so that one pair that was read wrong doesn't move the others
    free = [(None, None)] * n + [(0, None)] * len(P)
    t = linprog(np.r_[np.zeros(n), np.ones(len(P))], np.block([[D, -I], [-D, -I]]), np.r_[ms, -ms], bounds=free).x
    met = connected_components(np.abs(D.T @ D))[1]  # singers who never sang together have no time between them
    for g in set(met):
        who = np.nonzero(met == g)[0]
        if len(who) > 2:
            out[who] = t[who] - np.median(t[who])
        elif len(who) == 2:
            out[who] = [pairs.get((i, j), np.nan) for i, j in (who, who[::-1])]
    return out
