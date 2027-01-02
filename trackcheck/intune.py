"""
The same phrase again, in tune, in the singer's own voice. Only the off notes are moved, each by one fixed amount, so the vibrato, the
way into the note and the sound of the voice stay. People copy a recording of themselves better than anybody else's, and those who
miss most gain most (Pfordresher and Mantell 2014, Cognitive Psychology 70), so this is the example to listen to before trying again.

Works by moving the single waves of the voice closer together or further apart (PSOLA), on the cleaned voice of one singer.
"""

import shutil

import numpy as np

from . import audio
from .pitch import nsdf

HOP = 0.005
RAMP = 0.05  # seconds in which a move comes in and goes out
GOOD = 20  # cents; a phrase that still reads further off than this is not offered
BEFORE, AFTER = 1.3, 0.9  # seconds played around the note
MOST = 110  # cents; past a half step the voice starts to sound made


def _pitch(x, rate, near):
    """Hz for every step, held through the parts without a pitch, and where there is one"""
    n = int(len(x) / rate / HOP)
    f, q = nsdf(x, rate, HOP, 0.04, 0.0, n, max(60, near * 0.55), near * 1.9)
    ok = q > 0.6
    if not ok.any():
        return np.full(n, near), ok
    t = np.arange(n)
    f = np.interp(t, t[ok], f[ok])
    k = np.array([np.median(f[max(0, i - 3) : i + 4]) for i in t])
    return k, ok


def _marks(x, rate, f):
    """one place per wave, on its strongest point"""
    at, out = 0, []
    period = lambda i: rate / f[min(int(i / rate / HOP), len(f) - 1)]
    sign = 1 if np.abs(x.max(initial=0)) >= np.abs(x.min(initial=0)) else -1
    y = x * sign
    T = period(0)
    at = int(np.argmax(y[: max(2, int(T))]))
    while at < len(x):
        out.append(at)
        T = period(at)
        a, b = int(at + 0.8 * T), int(at + 1.2 * T) + 1
        if b >= len(x):
            break
        at = a + int(np.argmax(y[a:b] * np.hanning(b - a + 2)[1:-1] ** 0.3))
    return np.array(out)


def shift(x, rate, cents, near):
    """x with its pitch moved by cents[k] at step k (HOP seconds). near: about how high the voice is, in Hz. Same length, same timing."""
    f, _ = _pitch(x, rate, near)
    M = _marks(x, rate, f)
    if len(M) < 4:
        return x.copy()
    c = lambda i: cents[min(int(i / rate / HOP), len(cents) - 1)]
    y, w = np.zeros(len(x) + 1), np.zeros(len(x) + 1)
    at, T = float(M[0]), np.gradient(M.astype(float))
    while at < len(x):
        k = int(np.argmin(np.abs(M - at)))
        h = int(round(T[k]))
        g = np.hanning(2 * h + 1)
        i, j = M[k] - h, int(round(at)) - h
        a = max(0, -i, -j)
        b = min(2 * h + 1, len(x) - i, len(x) - j)
        if b > a:
            y[j + a : j + b] += x[i + a : i + b] * g[a:b]
            w[j + a : j + b] += g[a:b]
        at += T[k] / 2 ** (c(at) / 1200)
    return (y[: len(x)] / np.maximum(w[: len(x)], 0.4)).astype(np.float32)


def phrase(x, rate, start, notes, tuning=0.0):
    """
    x: the cleaned voice from `start` seconds on. notes: this singer's notes in it that should move (a, b, off, target). tuning: cents
    the whole group is above or below A440. Returns the phrase in tune; what lies outside the moved notes is the recording itself.
    """
    x = np.asarray(x, np.float32)
    n = int(len(x) / rate / HOP) + 1
    t = np.arange(n) * HOP + start
    out = x.copy()
    for u in notes:
        if abs(u["off"]) > MOST:
            continue
        up = np.clip((t - u["a"] + RAMP) / RAMP, 0, 1) * np.clip((u["b"] + RAMP - t) / RAMP, 0, 1)
        i, j = max(0, int((u["a"] - 0.25 - start) * rate)), min(len(x), int((u["b"] + 0.25 - start) * rate))
        k = int(i / rate / HOP)
        near = 440 * 2 ** (((u["target"] - 69) * 100 + u["off"] + tuning) / 1200)
        y = shift(out[i:j], rate, -u["off"] * up[k:], near)
        m = np.interp(np.arange(i, j) / rate + start, t, np.minimum(1, up * 4))  # the recording itself outside the note
        out[i:j] = out[i:j] * (1 - m) + y * m
    return out


def _reads(x, rate, near):
    """how many cents above `near` Hz the middle of a note lies"""
    f, q = nsdf(x, rate, HOP, 0.04, 0.0, int(len(x) / rate / HOP), near * 0.6, near * 1.7)
    return 1200 * np.log2(np.median(f[q > 0.6]) / near) if (q > 0.6).any() else np.inf


def clips(out, songs, found, rate):
    """
    Two short files for every sung note that is off for sure, as sung and in tune, both from the cleaned voice. Writes them into the
    folder `in tune` and puts their names into the note as u["clips"]. songs: what check.analyze gave, in the order of the voices.
    """
    shutil.rmtree(out / "in tune", ignore_errors=True)
    (out / "in tune").mkdir(parents=True, exist_ok=True)  # it is still there when a player has one of them open
    for u in found["voice_notes"]:
        u.pop("clips", None)
    who = found["tracks"]
    for u in found["voice_notes"]:
        if u["state"] != 1 or abs(u["off"]) > MOST:
            continue
        r, j = songs[u["song"]], who.index(u["who"])
        i, k = max(0, int((u["a"] - BEFORE - r["start"]) * rate)), int((u["b"] + AFTER - r["start"]) * rate)
        x = np.asarray(r["clean"][j][i:k], np.float32) / 32767
        a = r["start"] + i / rate
        near = [v for v in found["voice_notes"] if v["who"] == u["who"] and v["song"] == u["song"] and v["state"] == 1]
        y = phrase(x, rate, a, [v for v in near if v["b"] > a and v["a"] < a + len(x) / rate], found["tuning"])
        c = 0.15 * (u["b"] - u["a"])
        m = slice(int((u["a"] + c - a) * rate), int((u["b"] - c - a) * rate))
        if abs(_reads(y[m], rate, 440 * 2 ** (((u["target"] - 69) * 100 + found["tuning"]) / 1200))) > GOOD:
            continue
        name = f"in tune/{u['song'] + 1}-{j + 1}-{round(u['a'] * 100)}"
        while any((out / f"{name} {what}.mp3").exists() for what in ("sung", "in tune")):  # the one from the last check is open in a player
            name += "b"
        u["clips"] = [f"{name} sung.mp3", f"{name} in tune.mp3"]
        for f, z in zip(u["clips"], (x, y)):
            (out / f).write_bytes(audio.mp3(z, rate))
