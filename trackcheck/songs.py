"""Where are the songs? A guess from how loud every track is, what is sung and where the key changes. A person looks at it afterwards."""

import numpy as np

from . import audio, pitch
from .setup_file import NOTHING, Song, clock, loudness

STEP = 0.5
SILENT = -65  # dB, the loudest half second
DEAD = -110  # dB in every track at once: nobody was recording, so no song goes on here
SHORT, LEAST, LONG = 60, 12, 480  # seconds
STOP = 3  # every track is silent at once for this long. Singers alone do that between two lines
REST = 6  # bass, drums and singers are all quiet for this long, and 2 seconds more on both sides
ALONE = 20  # the same without bass and drums, where singers often pause while the piano plays
HUM = 15  # nobody holds a note this long: that is a cable
LATER = "An instrument plays on after this. Does the song end later?"
INTRO = 20  # a longer one from the moment the recorder starts is a question: it may be a prayer with soft music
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


def _held(track, L, on, a, b):
    """[(second, second)] of the notes one voice holds between two steps. Reading takes about a second for a minute of singing"""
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
                notes += [(s * STEP + n["a"], s * STEP + n["b"]) for n in pitch.held_notes(r, ref) if n["b"] - n["a"] < HUM]
    return notes


def _only_hears(track, others, a, b):
    """
    does this microphone only pick up an instrument from a to b (seconds)? Then the two move together in every frequency. Measured on a real
    recording: an instrument heard through a room shares 0.55 to 0.95 with its own track, a singer 0.1 and hardly ever more than 0.3
    """
    from scipy.signal import stft

    def heard(t):
        x = audio.read(t.path, max(0, a - 2), b + 2, 8000, t.channel)
        return stft(x, 8000, nperseg=2048, noverlap=1536)[2][20:640] if len(x) >= 2048 else None  # 80 to 2500 Hz

    X = heard(track)
    for t in others if X is not None else ():
        Y = heard(t)
        if Y is not None:
            k, power = min(X.shape[1], Y.shape[1]), (abs(X) ** 2).sum(1)
            both = abs((X[:, :k] * Y[:, :k].conj()).sum(1)) ** 2 / (power * (abs(Y) ** 2).sum(1) + 1e-20)
            if (both * power).sum() > 0.5 * power.sum():
                return True
    return False


def _sung(track, L, on, a, b):
    """where one voice sings (not talks) between two steps"""
    out = []
    for s, e in _held(track, L, on, a, b):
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


def _new_key(chroma, a, b, i):
    """do the instruments play other notes after second i than before it? 0 is the same, 1 and more is another key"""
    p, q = (v - v.mean() for v in (chroma[max(a, i - 60) : i].sum(0), chroma[i : min(b, i + 60)].sum(0)))
    return 1 - p @ q / np.sqrt((p @ p) * (q @ q) + 1e-12)


def _around(level, p, q):
    """the steps where the song before a rest ends and the next one starts: the middle of the way down and up again"""
    low = p + int(np.argmin(level[p:q]))
    half = lambda x, part: (level[low] + np.percentile(x, part)) / 2 if len(x) and np.percentile(x, part) - level[low] > 6 else None
    down, up = half(level[max(0, p - 30) : p], 50), half(level[low : q + 30], 80)  # the next one may start with the piano, inside the rest
    end = next((k for k in range(p, low) if level[k] < down), low) if down is not None else low
    start = next((k for k in range(low, q) if level[k : k + 4].min() > up), q) if up is not None else low
    return end, start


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

    # where bass, drums and singing all stop, a new song may start. Another key afterwards makes it sure, otherwise it is a question
    rhythm, chords = np.array([t.role in ("bass", "drums") for t in use]), [t for t in use if t.role in ("keys", "guitar", "bass")]
    played_along = [t for t in use if t.role in ("keys", "guitar", "melody")]
    runs, maybe, apart, chroma, known = [], [], {}, None, np.zeros(n, bool)
    played = np.array([np.convolve(r, np.ones(int(4 / STEP)), "same") >= 2 for r in raw[rhythm]]).any(0) if rhythm.any() else np.zeros(n, bool)
    level = 10 * np.log10(np.convolve((10 ** (L[tuned] / 10)).sum(0), np.ones(4) / 4, "same") + 1e-12)
    for a, b in joined(music):
        busy = played.copy()
        for i in sorted(np.flatnonzero(voice), key=lambda i: -on[i, a:b].sum()):  # a microphone that is on: is somebody singing?
            for p, q in _runs(on[i, a:b] & ~busy[a:b]):
                for s, e in _held(use[i], L[i], on[i], a + p, a + q):
                    if not busy[int(s / STEP) : int(e / STEP) + 1].all() and not _only_hears(use[i], played_along, s, e):
                        busy[max(a + p, int(s / STEP) - 4) : int(e / STEP) + 5] = True
        for p, q in [(a + p, a + q) for p, q in _runs(~busy[a:b])]:  # all of them before the loop: a moves on with every new song
            if (q - p) * STEP < 3 or (p - a) * STEP < 45 or (b - q) * STEP < 45 or not chords:
                continue
            chroma = _chroma(chords, int(n * STEP) + 1) if chroma is None else chroma
            end, start = _around(level, p, q)
            if max(_new_key(chroma, int(a * STEP), int(b * STEP), int(i * STEP)) for i in (end, start)) > 0.6:
                runs.append([a, end])
                a, apart[start], known[p:q] = start, end, True
            elif (q - p) * STEP >= (REST if rhythm.any() else ALONE):
                maybe.append((end, start))
                known[p:q] = True
        runs.append([a, b])
    # a stop of everything inside a song is often the end of one, but a song can have a full stop too: only ask
    for a, b in runs if not voice.all() else ():
        for p, q in [(a + p, a + q) for p, q in _runs(~raw[:, a:b].any(0))]:
            if (q - p) * STEP >= STOP and min(p - a, b - q) * STEP >= LEAST and not known[p:q].any():
                maybe.append((p, q))
    maybe.sort()
    long = lambda r: (r[1] - r[0]) * STEP
    good = [r for r in runs if long(r) >= SHORT or long(r) >= LEAST and singing(*r)] or [r for r in runs if long(r) >= LEAST]

    out, plays = [], raw[tuned].any(0) if tuned.any() else np.zeros(n, bool)
    for k, (a, b) in enumerate(good):
        first, last = good[k - 1][1] if k else 0, good[k + 1][0] if k + 1 < len(good) else n
        alone = [r for r in _runs(plays[first:last], 3) if r[0] + first < a < r[1] + first + 6]
        ask, what = [], "Bass, drums and singing stop" if rhythm.any() else "The singing stops"
        times = lambda p, q: (clock(p * STEP), clock(q * STEP))
        stop = lambda p, q: f"{what} at {times(p, q)[0]}" if len(set(times(p, q))) == 1 else "{} from {} to {}".format(what, *times(p, q))
        if a in apart:
            ask.append(f"{stop(apart[a], a)} and the key changes. Is this a new song?")
        elif k and alone and alone[0][0] < 4 and (a - first) * STEP < 30:  # an instrument carried on all the time
            ask.append(f"{stop(out[-1].end / STEP, a)}. Is this a new song?")
        elif alone and a - first - alone[0][0] > 4:  # an instrument plays already
            if alone[0][0] * STEP >= 3 or not k or dead[first + alone[0][0] - 1]:
                i = first + alone[0][0]
                if (a - i) * STEP > INTRO and (i < 2 or dead[i - 2 : i].any()):  # it was on already when the recorder started
                    ask.append(f"{what.replace('stop', 'start')} at {clock(a * STEP)}. Does the song start later?")
                a = i  # it began out of silence: that is the intro
            else:
                ask.append("An instrument plays before this. Does the song start earlier?")
        begin = max([q for _, q in _runs(dead) if q <= a], default=0)
        a = begin if (a - begin) * STEP < 3 else a  # record was pressed when the song started
        end = [r for r in _runs(plays[b - 2 : last], 3) if r[0] == 0]
        later = b - 2 + end[0][1] if end else b
        if end and end[0][1] * STEP < 20 and (later < last or last == n):  # the last chord rings out
            b = max(b, later)
        elif end and later < last:  # the piano ends the song alone, or it plays under a prayer
            ask.append(LATER)
        for end, start in (m for m in maybe if a < m[0] < b):
            ask.append(f"{stop(end, start)}. Are these two songs?")
        if long((a, b)) < SHORT:
            ask.append(f"Only {long((a, b)):.0f} seconds long. Is it a song?")
        if long((a, b)) > LONG:
            ask.append(f"{clock(long((a, b)))} long. Are these two songs?")
        out.append(Song(a * STEP, min(n * STEP, b * STEP), f"Song {k + 1}", ask=" ".join(ask)))
    return out
