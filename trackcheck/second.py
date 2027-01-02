"""
A second look at every note that seems off, before anyone is told. Three more readings of the settled part of the note: CREPE, a small
neural network made for pitch (Kim and others 2018), on the microphone as it was recorded and on the voice with the neighbors taken
out, and the lag at which the wave differs least from itself (YIN, de Cheveigné and Kawahara 2002) on the microphone as it was
recorded. The note stays marked only when all that could read it agree, and when it was off all the way through. Otherwise it is too
unclear to call.
"""

from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

import numpy as np
import soxr

from .fair import OFF

RATE = 16000
SIZE = 1024
HOP = 160
VERSION = 3  # raise it when a verdict can come out differently: what was found before is kept in the cache
AGREE = 30  # cents every reading has to be off, all to the same side
EDGE = 2  # cents the readings are usually wrong by: this close to the limit it is too unclear to call
THROUGH = 25  # cents every third of the note has to be off
SURE = 0.5  # how sure CREPE has to be of a moment
CLEAR = 0.6  # the same for YIN
RANGE = {"voice": (70, 1000), "melody": (170, 1900), "low": (55, 1900)}  # Hz, for every kind of pitch.KINDS

FINE, IS_OFF, UNCLEAR = 0, 1, 2
CENTS = 20 * np.arange(360) + 1997.3794084376191  # what the 360 outputs of CREPE stand for, above 10 Hz


@lru_cache(1)
def _model():
    import onnxruntime as ort

    o = ort.SessionOptions()
    o.intra_op_num_threads = o.inter_op_num_threads = 1
    return ort.InferenceSession(str(Path(__file__).parent / "models" / "crepe_tiny.onnx"), o, providers=["CPUExecutionProvider"])


def _frames(x, size, first, count):
    """count pieces of x, HOP apart, the first centered on sample `first`"""
    i = (first + np.arange(count) * HOP)[:, None] - size // 2 + np.arange(size)
    return np.where((i >= 0) & (i < len(x)), x[np.clip(i, 0, len(x) - 1)], 0).astype(np.float32)


def crepe(x, first, count, kind):
    """Hz at every moment, nan where it isn't sure"""
    y = _frames(x, SIZE, first, count)
    y = (y - y.mean(1, keepdims=True)) / np.maximum(y.std(1, keepdims=True), 1e-8)
    P = _model().run(None, {"frames": y})[0].reshape(count, 360)
    hz = 10 * 2 ** (CENTS / 1200)
    j = np.where((hz >= RANGE[kind][0]) & (hz <= RANGE[kind][1]), P, -1).argmax(1)
    k = np.clip(j[:, None] + np.arange(-4, 5), 0, 359)
    w = np.take_along_axis(P, k, 1)
    c = (w * CENTS[k]).sum(1) / np.maximum(w.sum(1), 1e-9)
    return np.where(P[np.arange(count), j] >= SURE, 10 * 2 ** (c / 1200), np.nan)


def yin(x, first, count, kind):
    """the same from how the wave repeats"""
    up = 2 if kind == "voice" else 4
    rate = RATE * up
    x = soxr.resample(x, RATE, rate)
    n, lo, hi = int((0.03 if kind == "melody" else 0.05) * rate), int(rate / RANGE[kind][1]), int(rate / RANGE[kind][0])
    x = np.r_[np.zeros(n + hi), x, np.zeros(n + hi + 2)].astype(float)
    out = np.full(count, np.nan)
    for f in range(count):
        a = n + hi + (first + f * HOP) * up - (n + hi) // 2
        w = x[a : a + n + hi + 1]
        if len(w) < n + hi + 1:
            break
        e = np.cumsum(np.r_[0, w**2])
        d = e[n] + (e[n : n + hi + 2] - e[: hi + 2]) - 2 * np.correlate(w, w[:n], "valid")
        d[0] = 0
        c = np.r_[1, d[1:] * np.arange(1, len(d)) / (np.cumsum(d[1:]) + 1e-12)]
        m = c[lo:hi]
        g = lo + int(np.nonzero(m <= max(0.15, m.min() * 1.3))[0][0])
        while g + 1 < hi and c[g + 1] < c[g]:
            g += 1
        A, B, C = c[g - 1], c[g], c[g + 1]
        q = A - 2 * B + C
        if 1 - B > CLEAR:
            out[f] = rate / (g + (0.5 * (A - C) / q if q > 0 else 0))
    return out


def look(raw, clean, rate, length, target, kind="voice", tune=0.0):
    """
    raw, clean: the same piece of sound, from 0.1 seconds before the note to 0.1 after. length in seconds, target a MIDI number. Three
    times the cents from the target at every moment of the settled part, whatever the octave, or None where too little could be read
    """
    raw, clean = (soxr.resample(np.asarray(x, np.float32), rate, RATE) for x in (raw, clean))
    first, count = int((0.1 + 0.15 * length) * RATE), max(6, int(0.7 * length * RATE / HOP))
    out = []
    for f, x in ((crepe, raw), (crepe, clean), (yin, raw)):
        hz = f(x, first, count, kind)
        hz = hz[np.isfinite(hz)]
        c = 1200 * np.log2(hz / 440) - tune - (target - 69) * 100
        out.append((c + 600) % 1200 - 600 if len(hz) >= max(5, count / 2) else None)
    return out


def verdict(off, readings):
    """off: cents of the first check. Returns the state (FINE, IS_OFF, UNCLEAR) and the cents all readings together give"""
    readings = [r if r is not None and abs(np.median(r) - off) <= 300 else None for r in readings]  # further: a loud harmonic taken for the note
    R = [r for r in readings if r is not None]
    if readings[0] is None or len(R) < 2:
        return UNCLEAR, off
    side, v = np.sign(off), [float(np.median(r)) for r in R]
    mid = float(np.median([off, *v]))
    if max(side * x for x in v) < AGREE:  # nobody else hears it off
        return FINE, float(np.clip(mid, 1 - OFF, OFF - 1))
    if min(side * x for x in v) < AGREE:
        return UNCLEAR, off
    if abs(mid) < OFF:
        return FINE, mid
    if abs(mid) < OFF + EDGE:
        return UNCLEAR, mid
    for r in (r for r in readings[:2] if r is not None):  # all the way through, not a slide or a short dip
        q = [side * float(np.median(p)) for p in np.array_split(r, 3)]
        if np.mean(side * r >= 25) < 0.65 or min(q) < THROUGH or q[1] < 28 or max(q) - min(q) > 60:
            return UNCLEAR, off
    return IS_OFF, mid


def check(notes, sound, tune=0.0, workers=4):
    """notes: the ones that seem off. sound(u): raw, clean, their rate and the kind for look(). [(state, cents)], one for each note"""
    def one(u):
        raw, clean, rate, kind = sound(u)
        return verdict(u["off"], look(raw, clean, rate, u["len"], u["target"], kind, tune))

    _model()
    with ThreadPoolExecutor(workers) as pool:
        return list(pool.map(one, notes))
