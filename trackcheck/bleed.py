"""
Takes the other singers and instruments out of each microphone.

Every microphone also hears its neighbors. The amount is measured per frequency band from moments when one source is
loud, then removed with a filter, in the style of Praetzlich et al. 2015 (kernel additive modelling for interference
reduction).
"""

import numpy as np

RATE = 24000
N = 2048
HOP = 512
WINDOW = np.sqrt(np.hanning(N + 1)[:N]).astype(np.float32)
EDGES = np.array([0, 150, 250, 400, 600, 850, 1200, 1700, 2400, 3400, 4800, 7000, 12001])
BAND = np.digitize(np.fft.rfftfreq(N, 1 / RATE), EDGES) - 1
BANDS = len(EDGES) - 1


def stft(X, a, b):
    """frames a..b of every track: tracks, frames, frequencies"""
    i = np.arange(a, b)[:, None] * HOP + np.arange(N)
    return np.fft.rfft(X[:, i] * WINDOW, axis=2).astype(np.complex64)


def measure(blocks):
    """
    blocks: list of (tracks, samples) pieces from all over the recording. Returns L[mic, source, band]: how much of the
    source's power, as its own mic hears it, shows up in the mic.
    """
    P = np.concatenate([np.abs(stft(X, 0, (X.shape[1] - N) // HOP)) ** 2 for X in blocks], 1)
    P = (P + np.roll(P, 1, 1) + np.roll(P, -1, 1)) / 3
    J = len(P)
    L = np.zeros((J, J, BANDS), np.float32)
    for j in range(J):
        for b in range(BANDS):
            k = np.nonzero(BAND == b)[0]
            own = P[j][:, k]
            loud = own > max(np.percentile(own, 85), 1e-9)
            if loud.sum() < 200:
                continue
            for i in range(J):
                L[i, j, b] = np.percentile(P[i][:, k][loud] / own[loud], 20)
    for b in range(BANDS):
        np.fill_diagonal(L[:, :, b], 1)
    return np.minimum(L, 1.0)


def _sources(power, L, rounds):
    """how much of every mic's power belongs to its own source"""
    S = power + 1e-12
    A = L[:, :, BAND]
    for _ in range(rounds):
        M = np.einsum("ijf,jtf->itf", A, S, optimize=True) + 1e-12
        up = np.einsum("ijf,itf->jtf", A, power / M**2, optimize=True)
        down = np.einsum("ijf,itf->jtf", A, 1 / M, optimize=True) + 1e-12
        S *= np.sqrt(up / down)
    return S, np.einsum("ijf,jtf->itf", A, S, optimize=True) + 1e-12


def clean(X, L, which, rounds=12):
    """X: all tracks of one song. which: the tracks wanted. Same length as X."""
    n = X.shape[1]
    X = np.pad(X, ((0, 0), (N, 2 * N)))
    frames = (X.shape[1] - N) // HOP
    out = np.zeros((len(which), X.shape[1]), np.float32)
    norm = np.zeros(X.shape[1], np.float32)
    for a in range(0, frames, 400):
        b = min(a + 400, frames)
        S = stft(X, a, b)
        p = np.abs(S) ** 2
        smooth = p.copy()
        smooth[:, 1:-1] = (p[:, :-2] + 2 * p[:, 1:-1] + p[:, 2:]) / 4
        own, total = _sources(smooth, L, rounds)
        for q, j in enumerate(which):
            y = np.fft.irfft(S[j] * (own[j] / total[j]), axis=1).astype(np.float32) * WINDOW
            for t in range(b - a):
                o = (a + t) * HOP
                out[q, o : o + N] += y[t]
        for t in range(a, b):
            norm[t * HOP : t * HOP + N] += WINDOW**2
    return (out / np.maximum(norm, 1e-3))[:, N : N + n]
