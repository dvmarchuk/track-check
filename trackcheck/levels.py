"""How loud each track is in the finished mix: which gains, per frequency band, add up to what people heard."""

import numpy as np
from scipy.optimize import nnls
from scipy.signal import freqz

RATE = 24000
N, HOP = 8192, 4096
ENOUGH = 100  # pieces of a song, 17 seconds
E = np.unique(np.geomspace(10, 2700, 56).astype(int))
_f = (E[:-1] + E[1:]) / 2 * RATE / N


def _k_weight():
    h = lambda b, a: np.abs(freqz(b, a, 2 * np.pi * _f / 48000)[1]) ** 2
    shelf = h([1.53512485958697, -2.69169618940638, 1.19839281085285], [1, -1.69065929318241, 0.73248077421585])
    return shelf * h([1, -2, 1], [1, -1.99004745483398, 0.99007225036621])


K = _k_weight()


def bands(x):
    w, n, out = np.hanning(N), max(0, (len(x) - N) // HOP), []
    for a in range(0, n, 600):
        i = np.arange(a, min(a + 600, n))[:, None] * HOP + np.arange(N)
        Y = np.abs(np.fft.rfft(x[i] * w, axis=1)) ** 2
        out.append(np.stack([Y[:, p:q].sum(1) for p, q in zip(E[:-1], E[1:])], 1))
    return np.concatenate(out) if out else np.zeros((0, len(E) - 1))


def levels(mix, tracks, voices, loud):
    """
    dB of every track in the mix against all voices together. mix: bands; tracks: tracks x time x bands; voices: how
    many of the first tracks are singers; loud: the usual loud level of each track, over all songs. The mix may hold only a part
    of the song: the rest of it is left out, and when too little is left every track is nan.
    """
    T = min(len(mix), tracks.shape[1])
    there = mix[:T].sum(1) > np.percentile(mix[:T].sum(1), 95) * 1e-5
    if there.sum() < min(ENOUGH, 0.7 * T):  # a short song can be there as a whole: only the 2 s before and after it are missing then
        return np.full(len(tracks), np.nan)
    M, X = mix[:T][there], tracks[:, :T][:, there]
    gain = np.zeros((len(X), M.shape[1]))
    for k in range(M.shape[1]):
        w = 1 / (M[:, k] + np.median(M[:, k]) * 0.1 + 1e-9)
        gain[:, k] = nnls((X[:, :, k] * w).T, M[:, k] * w)[0]
    heard = (gain[:, None, :] * X * K).sum(2)
    own = (X * K).sum(2)
    on = own > loud[:, None] * 0.01
    db = np.array([10 * np.log10(heard[j][on[j]].mean() + 1e-12) if on[j].sum() > 12 else np.nan for j in range(len(X))])
    if voices:
        some = on[:voices].any(0)
        base = 10 * np.log10(heard[:voices].sum(0)[some].mean() + 1e-12) if some.sum() > 12 else np.nan
    else:
        base = 10 * np.log10(heard.sum(0).mean() + 1e-12)
    return db - base
