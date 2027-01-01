"""Where are the songs? A guess from how loud every track is, what is sung and where the key changes. A person looks at it afterwards."""

import numpy as np

from . import audio, pitch
from .setup_file import NOTHING, Song, clock, loudness

STEP = 0.5
SILENT = -65  # dB, the loudest half second
DEAD = -110  # dB in every track at once: nobody was recording, so no song goes on here
SHORT, LEAST, LONG = 60, 12, 480  # seconds
BREATH = 12  # a singer may pause this long inside a song
SUNG = 0.2  # held notes are at least this share of the time a voice is on: singing has a third and more, talking has next to none


def _runs(on, gap=0.0):
    """[[first step, step after the last], ...] of the stretches that are on, across gaps shorter than `gap` seconds"""
    out = []
    edge = np.flatnonzero(np.diff(np.r_[0, np.asarray(on, int), 0]))
    for a, b in zip(edge[::2], edge[1::2]):
        if out and (a - out[-1][1]) * STEP < gap:
            out[-1][1] = b
        else:
            out.append([a, b])
    return [[int(a), int(b)] for a, b in out]


def _sung(track, L, on, a, b):
    """where one voice sings (not talks) between two steps. Reading takes about a second for a minute of singing"""
    notes = []
    for p, q in _runs(on[a:b], 6):
        for s in range(a + p, a + q, 240):
            e = min(a + q, s + 240)
            if e - s < 4:
                continue
            r = pitch.readings(audio.read(track.path, s * STEP, e * STEP, 16000, track.channel), 16000, "voice")
            k = np.minimum((np.arange(len(r["e"])) * pitch.KINDS["voice"]["hop"] / STEP).astype(int) + s, e - 1)
            if len(k):
                ref = np.percentile(L, 90) + np.median(r["e"] - L[k])
                notes += [(s * STEP + n["a"], s * STEP + n["b"]) for n in pitch.held_notes(r, ref)]
    out = []
    for s, e in notes:
        if out and s - out[-1][1] < BREATH:
            out[-1][1:] = [e, out[-1][2] + e - s]
        else:
            out.append([s, e, e - s])
    share = lambda s, e, held: held / max(on[int(s / STEP) : int(e / STEP) + 1].sum() * STEP, 1)
    return [(s, e) for s, e, held in out if e - s >= 4 and share(s, e, held) >= SUNG]


def _chroma(tracks, n):
    """how much of each of the twelve notes the instruments play, every second"""
    import soundfile as sf

    out = np.zeros((n, 12))
    for t in tracks:
        with sf.SoundFile(str(t.path)) as f:
            size = f.samplerate
            hz = np.fft.rfftfreq(size, 1 / size)
            ok = (hz > 60) & (hz < 1000)
            pc = np.round(12 * np.log2(hz[ok] / 440)).astype(int) % 12
            rows = []
            for b in f.blocks(blocksize=size, dtype="float32", always_2d=True, fill_value=0):
                x = b.mean(1) if t.channel is None else b[:, t.channel]
                rows.append(np.bincount(pc, np.abs(np.fft.rfft(x * np.hanning(size)))[ok], 12))
        c = np.array(rows)[:n]
        out[: len(c)] += c / (c.sum() + 1e-9) * len(c)
    return np.sqrt(out)


def _split(a, b, chroma, L, sing):
    """two songs without a pause: the notes that are played change for good where nobody sings. A last verse that goes up a step is sung on"""
    found = []
    for i in range(int(a * STEP) + 45, int(b * STEP) - 45):
        p, q = (v - v.mean() for v in (chroma[max(int(a * STEP), i - 60) : i].sum(0), chroma[i : min(int(b * STEP), i + 60)].sum(0)))
        found.append((1 - p @ q / np.sqrt((p @ p) * (q @ q) + 1e-12), i))
    for far, i in sorted(found, reverse=True):
        k = int(i / STEP)
        near = [(p + k - 20, q + k - 20) for p, q in _runs(~sing[k - 20 : k + 20]) if (q - p) * STEP >= 3]
        if far < 0.6:
            break
        if near:
            p, q = max(near, key=lambda r: r[1] - r[0])
            at = p + int(np.argmin((10 ** (L[:, p:q] / 10)).sum(0)))
            return _split(a, at, chroma, L, sing) + _split(at, b, chroma, L, sing)
    return [[a, b]]


def find(tracks):
    """
    [Song]. A song is where two instruments play, where most singers sing, or where one singer sings. In .ask is what the person who looks
    at setup.txt should look at first. A track where nothing came in is set to skip.
    """
    use = [t for t in tracks if t.role != "skip"]
    if not use:
        return []
    L = loudness(use, STEP)
    for t, top in zip(use, L.max(1)):
        if top < SILENT:
            t.ask, t.role = f"{NOTHING} ({t.role}).", "skip"
    L, use = L[[t.role != "skip" for t in use]], [t for t in use if t.role != "skip"]
    if not use:
        return []
    n = L.shape[1]
    raw = L > np.maximum(np.percentile(L, 97, axis=1) - 28, -65)[:, None]
    dead = np.zeros(n, bool)
    for a, b in _runs((L < DEAD).all(0)):
        dead[a:b] = (b - a) * STEP >= 3  # a shorter one is a stop in the music
    on = np.array([np.convolve(r, np.ones(int(4 / STEP)), "same") >= 1 for r in raw]) & ~dead
    voice, tuned = (np.array([t.role in r for t in use]) for r in (("voice",), ("keys", "guitar", "bass", "melody")))

    def joined(x):  # across short gaps, but never across a stop of the recorder
        cut = [0, *(k for r in _runs(dead) for k in r), n]
        return [[a + p, a + q] for a, b in zip(cut, cut[1:]) for p, q in _runs(x[a:b], 6)]

    music = np.zeros(n, bool)
    if not voice.all():
        music |= on[~voice].sum(0) >= min(2, (~voice).sum())
    if voice.any():
        music |= on[voice].sum(0) >= max(1 if voice.all() else 2, voice.sum() // 2)

    def singing(a, b):
        who = sorted(np.flatnonzero(voice), key=lambda i: -on[i, a:b].sum())[:3]
        return [r for i in who if on[i, a:b].sum() * STEP >= 5 for r in _sung(use[i], L[i], on[i], a, b)]

    # what is left: an intro with one singer and the piano, or a whole song like that
    left = ~music & ~dead
    for a, b in joined(music):
        left[a:b] = False
    for a, b in _runs(left):
        for s, e in singing(a, b):
            music[int(s / STEP) : int(e / STEP) + 1] = True

    runs, chords = joined(music), [t for t in use if t.role in ("keys", "guitar", "bass")]
    if chords and any((b - a) * STEP > 90 for a, b in runs):
        chroma = _chroma(chords, int(n * STEP) + 1)
        runs = [r for a, b in runs for r in _split(a, b, chroma, L, on[voice].any(0))]
    long = lambda r: (r[1] - r[0]) * STEP
    good = [r for r in runs if long(r) >= SHORT or long(r) >= LEAST and singing(*r)] or [r for r in runs if long(r) >= LEAST]

    out, plays = [], raw[tuned].any(0) if tuned.any() else np.zeros(n, bool)
    for k, (a, b) in enumerate(good):
        first, last = good[k - 1][1] if k else 0, good[k + 1][0] if k + 1 < len(good) else n
        alone = [r for r in _runs(plays[first:last], 3) if r[0] + first < a < r[1] + first + 6]
        ask = []
        if alone and a - first - alone[0][0] > 4:  # an instrument plays already
            if alone[0][0] * STEP >= 3 or not k or dead[first + alone[0][0] - 1]:
                a = first + alone[0][0]  # it began out of silence: that is the intro
            else:
                ask.append("An instrument plays before this. Does the song start earlier?")
        begin = max([q for _, q in _runs(dead) if q <= a], default=0)
        a = begin if (a - begin) * STEP < 3 else a  # record was pressed when the song started
        end = [r for r in _runs(plays[b - 2 : last], 3) if r[0] == 0]
        if end and end[0][1] * STEP < 20 and (b - 2 + end[0][1] < last or last == n):  # the last chord rings out
            b = max(b, b - 2 + end[0][1])
        if long((a, b)) < SHORT:
            ask.append(f"Only {long((a, b)):.0f} seconds long. Is it a song?")
        if long((a, b)) > LONG:
            ask.append(f"{clock(long((a, b)))} long. Are these two songs?")
        out.append(Song(a * STEP, min(n * STEP, b * STEP), f"Song {k + 1}", ask=" ".join(ask)))
    return out
