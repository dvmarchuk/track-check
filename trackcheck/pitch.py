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
    # a melody instrument that plays low (setup_file.LOW). Its waves are longer, so the second reading needs a longer window. With a higher
    # fmax the soft low tones of a horn are lost; what it plays above is read an octave lower, which changes nothing about how far off it is
    "low": dict(rate=24000, size=4096, fmin=60, fmax=1000, hop=0.01, win=0.06, s=0.0, q=0.75, gate=24, apart=30),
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


LEAST = 0.3  # seconds a voice stays on a pitch before that can be a note of its own
STEP = 40  # cents between two such pitches
DIP = 6  # dB the level drops between two notes. Without that it may be one note that bends or settles


def cents(f):
    return 1200 * np.log2(np.maximum(f, 20) / 440)


def _steps(m, ok, least):
    """[(first, after the last)]: the parts of a held stretch that each stay on a pitch of their own, at least `least` frames long"""
    far = lambda x: np.abs(x - np.median(x)).sum()
    best = (0.55 * far(m[ok]), 0)  # two pitches have to fit clearly better than one
    for c in range(least, len(m) - least + 1):
        p, q = m[:c][ok[:c]], m[c:][ok[c:]]
        if min(len(p), len(q)) >= least / 2:
            best = min(best, (far(p) + far(q), c))
    c = best[1]
    if not c or abs(np.median(m[:c][ok[:c]]) - np.median(m[c:][ok[c:]])) < STEP:
        return [(0, len(m))]
    return _steps(m[:c], ok[:c], least) + [(a + c, b + c) for a, b in _steps(m[c:], ok[c:], least)]


def same_note(r):
    """
    readings() for judging: where one harmonic is much louder than the rest, the second reading takes it for the note itself, an octave
    or more too high. songs.py does without this: it would hear singing in a microphone that only picks up the piano
    """
    c1, c2 = cents(r["f1"]), cents(r["f2"])
    f2 = r["f2"]
    for h in (2, 3):
        f2 = np.where(np.abs(c2 - c1 - 1200 * np.log2(h)) < 100, r["f2"] / h, f2)
    return dict(r, f2=f2)


def held_notes(r, ref, share=None):
    """
    Notes held steadily, from readings(). ref: the level of the track's loud moments (dB). share: how much of the sound
    in the microphone was its own, in dB, on the same frames; where it is mostly the neighbors, nothing is read.
    Each note: start, end, cents from A440, spread, level under ref. steps: the cents of every part, the longest first, where a
    note went over to another pitch without a break.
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

    def settled(a, b):
        """its readings without the slide into the note and its end"""
        cut = int(0.15 * (b - a)) if voice else min(int(0.2 * (b - a)), 12)
        u = m[a + cut : b - cut][ok[a + cut : b - cut]]
        return u[np.abs(u - np.median(u)) < 80] if len(u) > 5 else u[:0]

    def notes(i, j):
        """the notes of one held stretch, each as a list of its parts"""
        w, level = int(round(0.1 / hop)), lambda a, b: np.median(r["e"][a:b])
        out = []
        for a, b in _steps(m[i:j], ok[i:j], int(round(LEAST / hop))):
            a, b = a + i, b + i
            if out and min(level(out[-1][0][0], a), level(a, b)) - r["e"][a - w : a + w].min() < DIP:
                out[-1].append((a, b))
            else:
                out.append([(a, b)])
        return out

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
        if j - i >= 20 and ok[i:j].mean() >= 0.7:
            for parts in notes(i, j):
                a, b = parts[0][0], parts[-1][1]
                u = settled(a, b)
                if not len(u):
                    continue
                out.append(
                    dict(
                        a=a * hop + r["first"],
                        b=b * hop + r["first"],
                        cents=float(np.median(u)),
                        spread=float(np.percentile(u, 84) - np.percentile(u, 16)) / 2,
                        db=float(np.median(r["e"][a:b][ok[a:b]]) - ref),
                    )
                )
                each = [settled(*p) for p in sorted(parts, key=lambda p: p[0] - p[1])]
                if len(parts) > 1 and all(len(u) for u in each):
                    out[-1]["steps"] = [float(np.median(u)) for u in each]
        i = max(j, i + 1)
    return out


def off_grid(c, tune=0.0):
    """cents to the nearest key of a piano that sits `tune` cents from A440"""
    return (c - tune + 50) % 100 - 50


def middle(c, weights=None):
    """the usual distance to the nearest key, and how well all agree on it (0..1). On a circle, because 48 cents up and 48 down are neighbors"""
    z = np.average(np.exp(2j * np.pi * np.array(c) / 100), weights=weights)
    return float(np.angle(z) / 2 / np.pi * 100), float(abs(z))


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
