"""
Makes a small multitrack recording out of nothing, with mistakes put in on purpose, so you can see what the check finds
before you have a recording of your own. The names are made up and nobody is singing: every sound is computed.
"""

import json
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.ndimage import uniform_filter1d

RATE = 48000
SINGERS = {"Anna": 69, "Ben": 57, "Cara": 63}  # name and the middle of the voice
STREAM_DB = {"Anna": 0, "Ben": -9, "Cara": -3, "Violin": -8, "Piano": -6, "Bass": -8, "Drums": -7}


def hz(m):
    return 440 * 2 ** ((m - 69) / 12)


def ends(n, a, b):
    """soft start and end, in seconds"""
    e = np.ones(n)
    i, j = min(n // 2, int(a * RATE)), min(n // 2, int(b * RATE))
    e[:i] = 0.5 - 0.5 * np.cos(np.linspace(0, np.pi, i))
    e[n - j :] = 0.5 + 0.5 * np.cos(np.linspace(0, np.pi, j))
    return e


def sing(m, d, g, vowel):
    """a tone with a singer's overtones: a small slide into the note, vibrato, a little breath"""
    n = int(d * RATE)
    t = np.arange(n) / RATE
    slide = -60 * np.exp(-t / 0.04)
    vib = 18 * np.sin(2 * np.pi * (5.3 + g.normal(0, 0.2)) * t + g.uniform(0, 6)) * np.minimum(1, t / 0.5)
    f = hz(m) * 2 ** ((slide + vib) / 1200)
    ph = 2 * np.pi * np.cumsum(f) / RATE
    y = np.zeros(n)
    for h in range(1, int(5000 / hz(m)) + 1):
        fh = h * hz(m)
        body = sum(a * np.exp(-0.5 * ((fh - c) / w) ** 2) for c, w, a in vowel) + 0.03
        y += body / h**0.6 * np.sin(h * ph + h)
    y += 0.01 * g.normal(size=n)
    return y * ends(n, 0.05, 0.08)


VOWELS = [
    [(700, 130, 1), (1100, 160, 0.6), (2700, 300, 0.3)],
    [(450, 100, 1), (800, 130, 0.5), (2500, 300, 0.2)],
    [(500, 100, 1), (1800, 200, 0.5), (2600, 300, 0.3)],
]


def string(m, d, g):
    n = int(d * RATE)
    t = np.arange(n) / RATE
    f = hz(m) * 2 ** (14 * np.sin(2 * np.pi * 5.8 * t + g.uniform(0, 6)) * np.minimum(1, t / 0.4) / 1200)
    ph = 2 * np.pi * np.cumsum(f) / RATE
    y = sum(np.sin(h * ph + h) / h**1.1 for h in range(1, int(9000 / hz(m)) + 1))
    return y * ends(n, 0.06, 0.08)


def strike(m, d, g, bright=1.0):
    """piano or bass: many overtones, each dying away, the high ones first"""
    n = int((d + 0.12) * RATE)
    t = np.arange(n) / RATE
    y = np.zeros(n)
    for h in range(1, min(16, int(9000 / hz(m))) + 1):
        f = h * hz(m) * np.sqrt(1 + 0.0002 * h * h)
        y += bright ** (h - 1) / h**1.2 * np.exp(-t * (0.9 + 0.45 * h)) * np.sin(2 * np.pi * f * t + g.uniform(0, 6))
    y[: int(0.004 * RATE)] *= np.linspace(0, 1, int(0.004 * RATE))
    return y * ends(n, 0, 0.11)


def drum(kind, g):
    n = int(dict(kick=0.25, snare=0.2, hat=0.06)[kind] * RATE)
    t = np.arange(n) / RATE
    if kind == "kick":
        return np.sin(2 * np.pi * (50 * t + 25 * (1 - np.exp(-t * 30)) / 30 * 4)) * np.exp(-t * 18) + 0.3 * np.exp(-t * 900)
    x = g.normal(size=n)
    if kind == "hat":
        return np.diff(x, prepend=0) * np.exp(-t * 70) * 0.35
    return (0.6 * x + np.sin(2 * np.pi * 190 * t)) * np.exp(-t * 28) * 0.8


def add(track, y, t, gain=1.0):
    i = int(round(t * RATE))
    track[i : i + len(y)] += gain * y[: max(0, len(track) - i)]


def near(pcs, center):
    """the notes of a chord closest to a center"""
    return sorted((min((m for m in range(24, 100) if m % 12 == p), key=lambda m: abs(m - center)) for p in pcs))


# root above the key, kind, beats
SONG_A = [(0, "", 4), (7, "", 4), (9, "m7", 4), (5, "", 3), (4, "7", 1), (9, "m", 4), (5, "maj7", 4), (0, "", 4), (7, "sus4", 2), (7, "", 2)]
SONG_B = [(0, "", 4), (5, "", 4), (9, "m", 4), (7, "", 4), (2, "m7", 4), (5, "", 4), (0, "", 4), (7, "", 4)]
STEPS = {"": (0, 4, 7), "m": (0, 3, 7), "7": (0, 4, 7, 10), "m7": (0, 3, 7, 10), "maj7": (0, 4, 7, 11), "sus4": (0, 5, 7)}


def make(folder, seed=5):
    """writes the tracks, stream.wav and truth.json; returns the folder"""
    g = np.random.default_rng(seed)
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    names = [*SINGERS, "Violin", "Piano", "Bass", "Drums"]
    songs = [
        dict(title="Demo song in G", key=7, chords=SONG_A, times=3, bpm=(96, 103), late=0.0),
        dict(title="Demo song in E", key=4, chords=SONG_B, times=4, bpm=(112, 112), late=0.030),
    ]
    dry = {n: np.zeros(int(190 * RATE)) for n in names}
    truth = dict(pitch=[], bass=[], piano=[], songs=[], chords=[], stream_db=STREAM_DB, stream_offset=7.5)
    t0 = 3.0
    for k, s in enumerate(songs):
        prog = [(((r + s["key"]) % 12), q, b) for r, q, b in s["chords"]] * s["times"]
        beats = sum(b for _, _, b in prog)
        bpm = np.linspace(*s["bpm"], beats)
        T = t0 + np.r_[0, np.cumsum(60 / bpm)]
        at = lambda b: float(np.interp(b, np.arange(len(T)), T))
        for b in range(beats):
            add(dry["Drums"], drum("kick" if b % 2 == 0 else "snare", g), at(b) + g.normal(0, 0.003))
            for h in (0, 0.5):
                add(dry["Drums"], drum("hat", g), at(b + h) + g.normal(0, 0.003))
        b = 0
        for n, (r, q, l) in enumerate(prog):
            pcs = [(r + x) % 12 for x in STEPS[q]]
            truth["chords"].append((at(b), at(b + l), r, q))
            wrong_piano = (k, n) in ((0, 12), (1, 9), (1, 22))
            for h in range(0, l, 2):
                e = min(l, h + 2)
                for m in near(pcs, 62 + g.integers(-2, 3)):
                    add(dry["Piano"], strike(m, at(b + e) - at(b + h) - 0.03, g), at(b + h) + g.normal(0, 0.005), 0.5)
                if wrong_piano and h == 0:
                    m = near(pcs, 74)[0] + 1
                    while (m - s["key"]) % 12 in (0, 2, 4, 5, 7, 9, 11):
                        m += 1
                    add(dry["Piano"], strike(m, 0.6, g), at(b), 0.5)
                    truth["piano"].append((at(b), int(m)))
            low = 36 + (r - 0) % 12
            add(dry["Piano"], strike(low, at(b + l) - at(b) - 0.03, g), at(b) + g.normal(0, 0.005), 0.6)
            wrong_bass = (k, n) in ((0, 7), (0, 25), (1, 6), (1, 19))
            for h in range(l):
                m = 28 + (r - 4) % 12
                if wrong_bass and h == 1:
                    m += 1 if (m + 1 - s["key"]) % 12 not in (0, 2, 4, 5, 7, 9, 11) else -1
                    truth["bass"].append((at(b + h) + s["late"], int(m)))
                add(dry["Bass"], strike(m, at(b + h + 1) - at(b + h) - 0.05, g, 0.7), at(b + h) + s["late"] + g.normal(0, 0.004))
            b += l
        # singers and violin: chord notes, two to four beats each, with rests that fall in different places
        for j, who in enumerate([*SINGERS, "Violin"]):
            b, n = [0, 2, 1, 4][j], 0
            while b < beats - 1:
                q = next(i for i in range(len(prog)) if sum(c[2] for c in prog[: i + 1]) > b)
                left = sum(c[2] for c in prog[: q + 1]) - b
                l = min(left, int(g.choice([2, 2, 3, 4])) if who != "Violin" else 4)
                if n % 7 == 6:
                    b, n = b + l, n + 1
                    continue
                pcs = [(prog[q][0] + x) % 12 for x in STEPS[prog[q][1]][:3]]
                m = near(pcs, SINGERS.get(who, 79) + g.normal(0, 2))[int(g.integers(3))]
                a, z = at(b) + g.normal(0.0, 0.01), at(b + l) - 0.12
                off = float(g.normal(0, 7))
                if z - a > 0.9:
                    if who == "Ben" and n % 4 == 1:
                        off = float(g.uniform(-60, -45))
                    if who == "Anna" and n % 11 == 3:
                        off = float(g.uniform(45, 58))
                    if who == "Violin" and n % 9 == 4:
                        off = float(g.uniform(-58, -45))
                y = string(m + off / 100, z - a, g) if who == "Violin" else sing(m + off / 100, z - a, g, VOWELS[int(g.integers(3))])
                add(dry[who], y / (np.sqrt(np.mean(y**2)) + 1e-9) * 0.1, a)
                if z - a > 0.55:
                    truth["pitch"].append(dict(who=who, song=k, a=a, b=z, note=int(m), off=round(off, 1)))
                b, n = b + l, n + 1
        truth["songs"].append(dict(title=s["title"], start=t0, end=float(T[-1]) + 0.5, key=s["key"], bpm=s["bpm"], bass_late=s["late"]))
        t0 = float(T[-1]) + 12
    n = int((t0 - 6) * RATE)
    loud = {}
    for k in names:
        x = dry[k][:n]
        on = uniform_filter1d(x**2, 4800)
        loud[k] = np.sqrt(on[on > on.max() * 0.02].mean())
        dry[k] = x / loud[k] * 0.08
    for who in names:
        x = dry[who].copy()
        if who in (*SINGERS, "Violin"):  # a microphone also hears everyone else
            for j, o in enumerate(names):
                if o != who:
                    x += np.roll(dry[o], 150 + 90 * j) * 10 ** ((-26 if o in ("Piano", "Bass") else -20) / 20)
            x += g.normal(0, 0.0003, n)
        sf.write(folder / f"{who}.wav", np.clip(x, -1, 1).astype(np.float32), RATE, subtype="PCM_24")
    mix = sum(dry[k] * 10 ** (STREAM_DB[k] / 20) for k in names)
    mix = np.r_[np.zeros(int(truth["stream_offset"] * RATE)), mix, np.zeros(RATE * 5)]
    room = np.roll(mix, 1700) * 0.2 + np.roll(mix, 3100) * 0.12
    sf.write(folder / "stream.wav", ((mix + room) * 0.8).astype(np.float32), RATE, subtype="PCM_16")
    (folder / "truth.json").write_text(json.dumps(truth, indent=1))
    return folder
