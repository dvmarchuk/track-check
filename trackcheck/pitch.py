"""Pitch of one voice or one melody instrument. Two different readings have to agree before a note counts."""

import numpy as np
import soxr

HARMONICS = np.arange(1, 11)
WEIGHT = 0.85 ** (HARMONICS - 1)


class Comb:
    """First reading: the pitch whose harmonics stand out most in the spectrum."""

    def __init__(self, rate, size, fmin, fmax, harmonics=10):
        self.rate, self.size = rate, size
        self.fmin = fmin
        self.grid = fmin * 2 ** (np.arange(0, 1200 * np.log2(fmax / fmin), 5.0) / 1200)
        h = np.arange(1, harmonics + 1)
        self.w = 0.85 ** (h - 1)
        bins = size + 1  # zero padded to twice the size
        b = self.grid[:, None] * h * 2 * size / rate
        self.lo = np.floor(b).astype(int)
        self.fr = (b - self.lo).astype(np.float32)
        self.ok = self.lo + 1 < bins
        self.lo = np.minimum(self.lo, bins - 2)
        self.mid = np.clip(((h - 0.5) * self.grid[:, None] * 2 * size / rate).astype(int), 0, bins - 1)
        self.window = np.hanning(size).astype(np.float32)
        self.body = slice(int(fmin * 2 * size / rate), int(min(6000, rate / 2.2) * 2 * size / rate))

    def track(self, x, hop, first, count):
        """count readings, `hop` seconds apart, the first centered at `first` seconds: Hz, clearness, level in dB"""
        f, s, e = np.zeros(count), np.zeros(count), np.zeros(count)
        for a in range(0, count, 400):
            c = ((np.arange(a, min(a + 400, count)) * hop + first) * self.rate).astype(int)
            i = c[:, None] - self.size // 2 + np.arange(self.size)
            y = np.where((i >= 0) & (i < len(x)), x[np.clip(i, 0, len(x) - 1)], 0)
            S = np.abs(np.fft.rfft(y * self.window, 2 * self.size, axis=1)).astype(np.float32)
            R = np.sqrt(S)
            sal = np.zeros((len(S), len(self.grid)), np.float32)
            for k, w in enumerate(self.w):
                v = R[:, self.lo[:, k]] * (1 - self.fr[:, k]) + R[:, self.lo[:, k] + 1] * self.fr[:, k]
                sal += w * v * self.ok[:, k]
                sal -= w * R[:, self.mid[:, k]]
            j = sal.argmax(1).clip(1, len(self.grid) - 2)
            r = np.arange(len(S))
            A, B, D = sal[r, j - 1], sal[r, j], sal[r, j + 1]
            j = j + np.clip(0.5 * (A - D) / (A - 2 * B + D - 1e-9), -1, 1)
            z = slice(a, a + len(S))
            f[z] = self.fmin * 2 ** (j * 5 / 1200)
            s[z] = B / (R[:, self.body].mean(1) * self.w.sum() + 1e-9)
            e[z] = 10 * np.log10((S**2).sum(1) + 1e-12)
        return f, s, e


def nsdf(x, rate, hop, win, first, count, fmin, fmax):
    """Second reading: how well the wave repeats itself (McLeod and Wyvill 2005). Hz and clearness 0..1"""
    n = int(win * rate)
    L = 1 << int(np.ceil(np.log2(2 * n)))
    lo, hi = int(rate / fmax), int(rate / fmin) + 2
    F, Q = np.zeros(count), np.zeros(count)
    for a in range(0, count, 1000):
        c = (np.arange(a, min(a + 1000, count)) * hop + first) * rate
        i = (c[:, None] - n / 2 + np.arange(n)).astype(int)
        y = np.where((i >= 0) & (i < len(x)), x[np.clip(i, 0, len(x) - 1)], 0)
        y = y - y.mean(1, keepdims=True)
        r = np.fft.irfft(np.abs(np.fft.rfft(y, L)) ** 2, L)[:, : hi + 2]
        e = np.cumsum(np.pad(y**2, ((0, 0), (1, 0))), 1)
        k = np.arange(hi + 2)
        q = 2 * r / (e[:, n - k] + (e[:, [n]] - e[:, k]) + 1e-12)
        q[:, :lo] = -1
        peak = (q[:, 1:-1] > q[:, :-2]) & (q[:, 1:-1] >= q[:, 2:])
        v = np.where(peak, q[:, 1:-1], -1)
        j = (v > 0.9 * v.max(1, keepdims=True)).argmax(1) + 1
        R = np.arange(len(j))
        A, B, C = q[R, j - 1], q[R, j], q[R, j + 1]
        d = 0.5 * (A - C) / (A - 2 * B + C - 1e-12)
        F[a : a + len(j)] = rate / (j + np.clip(d, -1, 1))
        Q[a : a + len(j)] = B
    return F, Q


KINDS = {
    # rate for the comb, its window, pitch range, frame step, window of the second reading,
    # least clearness (comb, second), how far under the loud level a note may be, how many cents the readings may differ
    "voice": dict(rate=44100, size=8192, fmin=80, fmax=1000, hop=0.02, win=0.06, s=0.3, q=0.0, gate=22, apart=25),
    "melody": dict(rate=24000, size=4096, fmin=180, fmax=2600, hop=0.01, win=0.04, s=0.0, q=0.75, gate=24, apart=30),
}


def readings(x, rate, kind):
    """both readings of one track; x at `rate`"""
    k = KINDS[kind]
    first = 0.093
    count = max(0, int((len(x) / rate - 2 * first) / k["hop"]))
    y = soxr.resample(x, rate, k["rate"]) if rate != k["rate"] else x
    f1, s, e = Comb(k["rate"], k["size"], k["fmin"], k["fmax"], 10 if kind == "voice" else 8).track(y, k["hop"], first, count)
    f2, q = nsdf(x, rate, k["hop"], k["win"], first, count, k["fmin"] * 0.94, k["fmax"])
    return dict(f1=f1, s=s, e=e, f2=f2, q=q, kind=kind, first=first)


def cents(f):
    return 1200 * np.log2(np.maximum(f, 20) / 440)


def held_notes(r, ref, share=None):
    """
    Notes held steadily, from readings(). ref: the level of the track's loud moments (dB). share: how much of the sound
    in the microphone was its own, in dB, on the same frames; where it is mostly the neighbors, nothing is read.
    Each note: start, end, cents from A440, spread, level under ref.
    """
    k = KINDS[r["kind"]]
    hop, voice = k["hop"], r["kind"] == "voice"
    c1, c2 = cents(r["f1"]), cents(r["f2"])
    ok = (r["s"] > k["s"]) & (r["q"] > k["q"]) & (r["e"] > ref - k["gate"]) & (np.abs(c1 - c2) < k["apart"])
    if share is not None:
        ok &= share > -9
    m = (c1 + c2) / 2
    back, gap = (15, 4) if voice else (25, 5)
    out, i, n = [], 0, len(m)
    while i < n:
        if not ok[i]:
            i += 1
            continue
        j, miss = i + 1, 0
        while j < n and miss < gap:
            a = max(i, j - back)
            v = m[a:j][ok[a:j]]
            mid = np.median(v) if len(v) else m[i]
            miss = 0 if ok[j] and abs(m[j] - mid) < 65 else miss + 1
            j += 1
        j -= miss
        t = np.arange(i, j)[ok[i:j]]
        if j - i >= 20 and len(t) >= 0.7 * (j - i):
            # the settled part: the slide into the note and its end don't count
            cut = int(0.15 * (j - i)) if voice else min(int(0.2 * (j - i)), 12)
            u = m[t[(t >= i + cut) & (t < j - cut)]]
            if len(u) > 5:
                u = u[np.abs(u - np.median(u)) < 80]
                out.append(
                    dict(
                        a=i * hop + r["first"],
                        b=j * hop + r["first"],
                        cents=float(np.median(u)),
                        spread=float(np.percentile(u, 84) - np.percentile(u, 16)) / 2,
                        db=float(np.median(r["e"][t]) - ref),
                    )
                )
        i = max(j, i + 1)
    return out


def off_grid(c, tune=0.0):
    """cents to the nearest key of a piano that sits `tune` cents from A440"""
    return (c - tune + 50) % 100 - 50


def tuning(x, rate):
    """how many cents the instrument sits from A440, and how sure (0..1)"""
    size = 8192
    z, w = 0, 0
    for a in range(0, len(x) - size, size * 2):
        S = np.abs(np.fft.rfft(x[a : a + size] * np.hanning(size), 2 * size))
        lo, hi = int(110 * 2 * size / rate), int(1500 * 2 * size / rate)
        M = S[lo - 1 : hi + 1]
        k = np.nonzero((M[1:-1] > M[:-2]) & (M[1:-1] >= M[2:]) & (M[1:-1] > M.max() * 0.1))[0]
        if not len(k) or M.max() < 1e-4:
            continue
        g = np.log(M + 1e-12)
        A, B, D = g[k], g[k + 1], g[k + 2]
        f = (k + lo + 0.5 * (A - D) / (A - 2 * B + D - 1e-9)) * rate / 2 / size
        z += (M[k + 1] * np.exp(2j * np.pi * 1200 * np.log2(f / 440) / 100)).sum()
        w += M[k + 1].sum()
    return (float(np.angle(z) / 2 / np.pi * 100), float(abs(z) / w)) if w else (0.0, 0.0)
