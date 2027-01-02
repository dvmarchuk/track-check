"""
The heavy part, one song at a time, kept in a cache; then the light part, which judges the notes.

analyze_song() -> readings of every track in one song
judge()        -> what was off, for all songs together
"""

import hashlib
import json
import os
import pickle
from concurrent.futures import ProcessPoolExecutor
from itertools import permutations
from pathlib import Path

import numpy as np
from scipy.signal import butter, sosfilt

from . import MAJOR, VERSION, audio, bleed, chords, fair, levels, meant, notes, pitch, rhythm, second, spots, together
from .setup_file import loudness

R24 = 24000
R48 = 48000
PAD = 2.0  # seconds read before and after every song
OFF = 35  # cents from which a held note counts as off
HELD = 0.5  # seconds from which a note counts as held
PLAYED = 10  # notes or strums a track needs in a song before it says how the band is tuned
QUIET = 30  # dB under its loudest song a track only hums
# dB under a singer's own loud level from which a song holds only the others in that microphone. Songs that were sung are up to 8 dB under it
SILENT = 12
# the singers say how the group is tuned only together: how many of them, with how many held notes, and how well the notes of each agree
# (0 to 1). Real singers mostly reach 0.35 to 0.7. Under 10 cents it is no more than the usual leaning of voices
SINGERS, NOTES, AGREE, LEAST = 3, 100, 0.25, 10
SAME = 20  # cents within which singers are tuned alike


class Sources:
    """The tracks in a fixed order: singers, melody, keys, guitar, bass, then all drum tracks added together."""

    def __init__(self, setup):
        self.voices = setup.role("voice")
        self.melody = setup.role("melody")
        self.keys = setup.role("keys")
        self.guitar = setup.role("guitar")
        self.bass = setup.role("bass")
        self.drums = setup.role("drums")
        self.single = self.voices + self.melody + self.keys + self.guitar + self.bass
        self.names = [t.name for t in self.single] + (["Drums"] if self.drums else [])
        self.roles = [t.role for t in self.single] + (["drums"] if self.drums else [])

    def one(self, t, a, b, rate):
        return audio.read(t.path, a, b, rate, t.channel)

    def drum_sum(self, a, b, rate):
        return sum(self.one(t, a, b, rate) for t in self.drums)

    def all(self, a, b, rate=R24):
        X = [self.one(t, a, b, rate) for t in self.single]
        if self.drums:
            X.append(self.drum_sum(a, b, rate))
        return np.stack(X)


def file_id(t):
    return [*audio.identity(t.path), t.channel, t.kind]


def _key(*what):
    return hashlib.sha256(json.dumps([VERSION, *what], default=str).encode()).hexdigest()[:16]


def _saved(path, make):
    if path.exists():
        return pickle.loads(path.read_bytes())
    v = make()
    part = path.with_suffix(".part")
    part.write_bytes(pickle.dumps(v))
    part.replace(path)
    return v


def measure_bleed(src):
    """how much every microphone hears of the others, from up to 100 short pieces where something is playing"""
    if not src.single:  # only drums
        return np.zeros((0, 0, bleed.BANDS), np.float32)
    L = loudness(src.single)
    on = (L > np.percentile(L, 97, axis=1, keepdims=True) - 30).sum(0) >= 1
    step = 4.3
    starts = [t for t in np.arange(0, L.shape[1] / 2 - step, step) if on[int(t * 2) : int((t + step) * 2)].mean() > 0.7]
    pick = [starts[i] for i in np.unique(np.linspace(0, len(starts) - 1, 100).astype(int))] if starts else []
    if len(pick) < 3:
        return np.stack([np.eye(len(src.names), dtype=np.float32)] * bleed.BANDS, 2)
    return bleed.measure([src.all(t, t + step) for t in pick])


def _power(x, r, rate=R24):
    """dB of the voice range on the frames of a pitch reading"""
    y = sosfilt(butter(4, [120, 6000], "band", fs=rate, output="sos"), x) ** 2
    c = np.cumsum(np.r_[0, y])
    k = pitch.KINDS[r["kind"]]
    t = np.arange(len(r["f1"])) * k["hop"] + r["first"]
    a = np.clip(((t - 0.05) * rate).astype(int), 0, len(x))
    b = np.clip(((t + 0.05) * rate).astype(int), 0, len(x))
    return 10 * np.log10((c[b] - c[a]) / np.maximum(b - a, 1) + 1e-12)


def analyze_song(src, song, L, cache, stream, offset, piano):
    """everything that takes time, for one song. All times in the result are times in the recording."""
    a, b = song.start - PAD, song.end + PAD
    ids = [file_id(t) for t in src.single + src.drums]
    st = [*audio.identity(stream), round(offset, 3)] if stream else None
    path = cache / f"song-{_key(ids, song.start, song.end, st, piano and notes.has_piano_model(), L.round(4).tolist())}.pkl"

    def make():
        top = [audio.clipped(t.path, song.start, song.end, t.channel) for t in src.single + src.drums]  # no names: they can change later
        out = dict(start=a, clipped=top, voices=[], melody=[], keys=[], guitar=[], bass=[], drums=None)
        X = src.all(a, b)
        sung = len(src.voices) + len(src.melody)
        C = bleed.clean(X, L, range(sung)) if len(X) > 1 else X[:sung].copy()
        for j in range(sung):
            kind = src.single[j].kind
            r = pitch.readings(C[j], R24, kind)
            r["share"] = _power(C[j], r) - _power(X[j], r)
            r["first"] += a
            if kind == "voice":
                r["curve"] = rhythm.onset_curve(C[j])
            out["voices" if kind == "voice" else "melody"].append(r)
        out["clean"] = (C * 32767 / max(1.0, np.abs(C).max(initial=0))).astype(np.int16)
        B = np.stack([levels.bands(C[j] if j < sung else X[j]) for j in range(len(X))])
        out["bands"] = B.astype(np.float32)
        if stream:
            out["mix"] = levels.bands(audio.read(stream, a + offset, b + offset, R24)).astype(np.float32)
        del X, C
        for t in src.keys:
            x = src.one(t, a, b, R48)
            N = notes.keys_notes(x, R48, piano)
            A = notes.attacks(x, R48, N, "keys")
            seen = np.array([notes.key_level(x, R48, u[0] + 0.03, u[2])[0] for u in N]).reshape(-1)
            near = [max(notes.key_level(x, R48, u[0] + 0.03, u[2] + d)[0] for d in (-1, 1)) for u in N]
            N, A = _shift(N, a, 2), _shift(A, a, 1)
            out["keys"].append(dict(notes=N, attacks=A, over=seen - np.array(near), tuning=pitch.tuning(x, R48)))
        for t in src.guitar:
            x = src.one(t, a, b, R48)
            N = notes.note_list(*notes.basic_pitch(x, R48))
            out["guitar"].append(dict(attacks=_shift(notes.attacks(x, R48, N, "guitar"), a, 1), tuning=pitch.tuning(x, R48)))
        for t in src.bass:
            N, A = notes.bass_notes(src.one(t, a, b, R48), R48)
            out["bass"].append(dict(notes=_shift(N, a, 2), attacks=_shift(A, a, 1)))
        if src.drums:
            hits, curve = rhythm.drum_hits(src.drum_sum(a, b, R48), R48)
            beat = rhythm.tempo(hits, curve, 0, len(curve) * rhythm.STEP)
            if beat:
                beat["line"][:, 0] += a
                beat["beats"] = beat["beats"] + a
            out["drums"] = dict(hits=_shift(hits, a, 1), tempo=beat)
        return out

    return _saved(path, make)


def _shift(N, a, columns):
    N = np.array(N, float)
    if len(N):
        N[:, :columns] += a
    return N


def _job(args):
    return analyze_song(*args)


def _in_stream(rough, song, stream, off):
    """
    what to add to a time in this song to get the time in the stream: near off, or wherever the song is found on its own, because
    the recorder can have stopped between two songs while the stream ran on. None when the stream doesn't have this song
    """
    a, b = song.start, song.end
    places = [(a, b), (a, min(b, a + 20)), (max(a, b - 20), b)]  # the middle first: the stream may hold only one end of the song

    def near(off):
        found = (audio.refine(rough, *p, stream, off) for p in places) if off is not None else ()
        return next((o for o in found if o is not None), None)

    # one moment is enough, near() checks it: of a short song, or one that is only half in the stream, no two can be found
    tries = (near(audio.align(rough, [t], stream)) for t in ((a + b) / 2 - 10, a, b - 20))
    o = near(off)
    return next((o for o in tries if o is not None), None) if o is None else o


def analyze(setup, cache, workers, piano=True, say=print):
    """all songs. Returns (sources, list of song readings, list of stream offsets, the stream)"""
    src = Sources(setup)
    cache = Path(cache)
    cache.mkdir(parents=True, exist_ok=True)
    if not src.names:
        raise SystemExit("setup.txt has no tracks to check: every track is set to skip.")
    ids = [file_id(t) for t in src.single + src.drums]
    say("Measuring how much each microphone hears of the others")
    L = _saved(cache / f"bleed-{_key(ids)}.pkl", lambda: measure_bleed(src))
    stream, offs = None, [None] * len(setup.songs)
    if setup.stream:
        say("Finding where the tracks sit in the stream")
        stream = audio.as_wav(setup.stream, cache)
        rough = lambda a, b: src.all(a, b, audio.RATE).sum(0)
        long = sorted(setup.songs, key=lambda s: s.start - s.end)[:5]
        times = sorted((s.start + s.end) / 2 - 10 for s in long)
        times += [s.start + 5 for s in long[: max(0, 3 - len(long))]]
        o = audio.align(rough, times, stream)
        offs = [_in_stream(rough, s, stream, o) for s in setup.songs]
        found = [o for o in offs if o is not None]
        if not found:
            say("  The stream doesn't match these tracks, so the levels in the mix are left out.")
            stream = None
        elif len(found) == len(offs) and max(found) - min(found) < 1:
            say(f"  Track time plus {np.median(found):.1f} seconds is stream time.")
        else:
            for s, o in zip(setup.songs, offs):
                lost = "not found in the stream, so its levels in the mix are left out."
                say(f"  {s.title}: {lost if o is None else f'track time plus {o:.1f} seconds is stream time.'}")
    jobs = [(src, s, L, cache, None if o is None else stream, o, piano) for s, o in zip(setup.songs, offs)]
    out = [None] * len(jobs)
    if workers > 1 and len(jobs) > 1:
        with ProcessPoolExecutor(min(workers, len(jobs))) as ex:
            for n, r in enumerate(ex.map(_job, jobs)):
                out[n] = r
                say(f"  {n + 1} of {len(jobs)} songs read: {setup.songs[n].title}")
    else:
        for n, j in enumerate(jobs):
            out[n] = _job(j)
            say(f"  {n + 1} of {len(jobs)} songs read: {setup.songs[n].title}")
    return src, out, offs, stream


# ---- the key of the song --------------------------------------------------------------------------------------------------

IN_KEY = np.array([[(p - k) % 12 in MAJOR for p in range(12)] for k in range(12)])
PROFILE = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])


def find_keys(events, a, b, step=4.0):
    """events: start, end, step 0..11, weight. The key for every 4 seconds; it changes only when it clearly has to."""
    n = max(1, int(np.ceil((b - a) / step)))
    H = np.zeros((n, 12))
    for s, e, p, w in events:
        for k in range(max(0, int((s - a) / step)), min(n, int((e - a) / step) + 1)):
            ov = min(e, a + (k + 1) * step) - max(s, a + k * step)
            if ov > 0:
                H[k, int(p) % 12] += ov * w
    H = H / np.maximum(H.sum(1, keepdims=True), H.sum(1).mean() * 0.3 + 1e-9)
    whole = np.array([np.corrcoef(H.sum(0) + 1e-9 * np.arange(12), np.roll(PROFILE, k))[0, 1] for k in range(12)])
    E = H @ IN_KEY.T + 0.05 * whole
    D, back = E[0].copy(), []
    for t in range(1, n):
        stay, best = D, D.max() - 3.0
        back.append(np.where(stay >= best, np.arange(12), D.argmax()))
        D = np.maximum(stay, best) + E[t]
    k = int(D.argmax())
    path = [k]
    for bk in back[::-1]:
        k = int(bk[k])
        path.append(k)
    path = np.array(path[::-1])
    # a whole step up changes only two notes of the key, so one last change that lasts to the end of the song may be less clear
    last = int(np.nonzero(np.diff(path, prepend=-1))[0][-1]) + 1
    more = np.cumsum((E - E[np.arange(n), path][:, None])[::-1], 0)[::-1][last:-2]  # what each key wins from here to the end
    if len(more) and more.max() > 1.5:
        t, k = np.argwhere(more == more.max())[0]
        path[last + t :] = k
    return path, step


# ---- judging ------------------------------------------------------------------------------------------------------------


def judge(setup, src, songs, cache=None):
    """dict with voices, melody, bass, keys, guitar, drums, chords: only plain numbers and lists"""
    held = {}
    for part in ("voices", "melody"):  # for every track its notes in every song
        n = len(getattr(src, part))
        refs = [np.percentile(np.concatenate([s[part][j]["e"] for s in songs]), 95) for j in range(n)]
        held[part] = [[pitch.held_notes(pitch.same_note(s[part][j]), refs[j], s[part][j]["share"]) for s in songs] for j in range(n)]
    tune, by = _band_tuning(src, songs, held["voices"], held["melody"])
    played = []
    out = dict(tuning=tune, tuned_by=by, songs=[], voice_notes=[], melody_notes=[], bass=[], keys=[], timing=[], chords=[])
    for i, (song, r) in enumerate(zip(setup.songs, songs)):
        a, b = song.start, song.end
        inside = lambda N: N[(N[:, 0] >= a) & (N[:, 0] < b)] if len(N) else N
        V = []
        for part in ("voices", "melody"):
            for t, q in zip(getattr(src, part), held[part]):
                for u in q[i]:
                    if a <= u["a"] < b:
                        u.update(who=t.name, part=part, song=i, cents=u["cents"] - tune)
                        _two_fine(u, tune)
                        V.append(u)
        KN = inside(np.concatenate([k["notes"] for k in r["keys"]])) if r["keys"] else np.zeros((0, 5))
        over = np.concatenate([k["over"] for k in r["keys"]]) if r["keys"] else np.zeros(0)
        if len(KN):
            every = np.concatenate([k["notes"] for k in r["keys"]])
            over = over[(every[:, 0] >= a) & (every[:, 0] < b)]
            o = np.argsort(KN[:, 0], kind="stable")
            KN, over = KN[o], over[o]
        BN = inside(np.concatenate([k["notes"] for k in r["bass"]])) if r["bass"] else np.zeros((0, 5))
        BN = BN[np.argsort(BN[:, 0], kind="stable")] if len(BN) else BN
        ev = [(u[0], u[1], u[2], min(1, u[3])) for u in KN]
        ev += [(u[0], u[1], round(u[2]), 1.0) for u in BN if u[3] < 0.3]
        ev += [(u["a"], u["b"], round(u["cents"] / 100) + 69, 0.7) for u in V if abs(pitch.off_grid(u["cents"])) < 30]
        path, step = find_keys(ev, a, b)
        key_at = lambda t: int(path[min(len(path) - 1, max(0, int((t - a) / step)))])
        _targets(V, KN, BN, key_at)
        played.append([*KN, *BN])
        _states(V, played[i])
        for u in V:
            out["voice_notes" if u["part"] == "voices" else "melody_notes"].append(u)
        CH = chords.read(KN, BN, a, b) if len(KN) > 10 else []
        for c in CH:
            c["key"] = key_at(c["s"])
        keys = [int(path[0])] + [int(q) for p, q in zip(path, path[1:]) if p != q]
        beat = r["drums"]["tempo"] if r["drums"] else None
        top = {}
        for t, times in zip(src.single + src.drums, r["clipped"]):
            if times:  # two drum tracks can have one name
                top[t.name] = sorted({*top.get(t.name, []), *times})
        out["songs"].append(
            dict(title=song.title, start=a, end=b, keys=keys, beats=song.beats, tempo=_tempo_facts(beat), clipped=top)
        )
        out["chords"].append(CH)
        out["bass"].append(_bass_check(BN, KN, CH, key_at, i))
        out["keys"].append(_keys_check(KN, over, CH, key_at, i))
        out["timing"].append(_timing(src, r, a, b))
    _second_look(src, songs, out["voice_notes"] + out["melody_notes"], played, tune, cache)
    out["voice_timing"] = _voice_timing(src, songs)
    out["together"] = _together(src, songs)
    held = [u for u in out["voice_notes"] if u["len"] >= HELD]
    out["apart"] = fair.stand_apart(held)
    out["places"] = spots.find(out["voice_notes"] + out["melody_notes"])
    return out


def _band_tuning(src, songs, sung, melody=()):
    """
    (cents the group sits from A440, what says so: "keys", "guitar", "voices" or "" for nothing). Electric keys are at 0, a real piano may
    not be. Hum is at a clear pitch too, and where it sets in it reads as a note or two, so only songs count in which the keys or the guitar
    were really played. A dull pad reads as a few notes too. It counts when nothing was played more, it sounds for most of the song, which the
    chord that only gives the singers their note doesn't, and it is at standard pitch: hum never is.
    sung: the held notes of every singer in every song. They count only when nothing else does, and one singer as much as another: who sings
    most of the notes and is always flat would be excused, and the others marked. melody: the same of every melody instrument. One that isn't
    tuned like the singers shows that they may have moved away from it, so then they say nothing
    """
    first, little = len(src.voices) + len(src.melody), []
    for part, hits in (("keys", "notes"), ("guitar", "attacks")):
        T = []
        for j in range(len(getattr(src, part))):
            loud = [s["bands"][first + j].sum(1).mean() for s in songs]
            on = [(s["bands"][first + j].sum(1) > x / 100).mean() > 0.5 for s, x in zip(songs, loud)]
            T += [(*s[part][j]["tuning"], len(s[part][j][hits]), o) for s, x, o in zip(songs, loud, on) if x > max(loud) * 10 ** (-QUIET / 10)]
        first += len(getattr(src, part))
        little += [(c, part) for c, w, _, o in T if o and w > 0.3 and abs(c) < LEAST]
        T = [(c, w) for c, w, n, _ in T if w > 0.3 and n >= PLAYED]
        if T:
            return pitch.middle(*zip(*T))[0], part
    if little:
        return float(np.mean([c for c, _ in little])), little[0][1]
    each, apart = _usual(sung), lambda a, b: abs(pitch.off_grid(a, b))
    if each:
        center = min((m for m, _ in each), key=lambda m: (sum(apart(d, m) for d, _ in each), abs(m)))
        alike = [(m, n) for m, n in each if apart(m, center) < SAME]
        tune = pitch.middle([m for m, _ in alike])[0]
        enough = len(alike) >= SINGERS and 2 * len(alike) > len(each) and sum(n for _, n in alike) >= NOTES
        if enough and abs(tune) > LEAST and all(apart(m, tune) < SAME for m, _ in _usual(melody)):
            return tune, "voices"
    return 0.0, ""


def _usual(tracks):
    """[(cents from the nearest key, notes)] of every track with enough held notes that mostly sit at the same distance"""
    L = [[u["cents"] for q in of for u in q if u["b"] - u["a"] >= HELD] for of in tracks]
    return [(pitch.middle(c)[0], len(c)) for c in L if len(c) >= PLAYED and pitch.middle(c)[1] >= AGREE]


def _two_fine(u, tune):
    """
    fine notes on different keys, sung without a break, are read as one note between them: the longest of them stands for it. Which key it
    was meant for is asked as for any other note: far under a note and then closer to it looks the same
    """
    steps = [c - tune for c in u.pop("steps", [])]
    if len({round(c / 100) for c in steps}) > 1 and all(abs(pitch.off_grid(c)) < OFF for c in steps):
        u["cents"] = steps[0]


def _targets(V, KN, BN, key_at):
    """which note a singer meant: the nearest key, or the one next to it if the band and the others say so"""
    for u in V:
        m = u["cents"] / 100 + 69
        lo = int(np.floor(m))
        d = (m - lo) * 100
        P = np.zeros(12)
        for N, w in ((KN, 1.0), (BN, 0.6)):
            if len(N):
                k = N[(N[:, 1] > u["a"]) & (N[:, 0] < u["b"])]
                for q in k:
                    P[int(round(q[2])) % 12] += w * min(1, q[3] if w == 1 else 1) * (min(q[1], u["b"]) - max(q[0], u["a"]))
        P = P / (P.max() + 1e-9)

        def support(s):
            v = 0
            for o in V:
                ov = min(o["b"], u["b"]) - max(o["a"], u["a"])
                if o["who"] != u["who"] and ov > 0.15 and abs(pitch.off_grid(o["cents"])) < 30:
                    v += (round(o["cents"] / 100) + 69 - s) % 12 == 0 and ov / (u["b"] - u["a"])
            return min(v, 1.5) + 0.8 * P[s % 12] + (0.8 if IN_KEY[key_at(u["a"])][s % 12] else 0)

        c = [(support(lo) - d / 50, lo, d), (support(lo + 1) - (100 - d) / 50, lo + 1, d - 100)]
        _, s, off = max(c)
        u.update(target=int(s), off=float(off), key=key_at(u["a"]), len=u["b"] - u["a"])


def _states(V, played):
    """state: 0 fine, 1 off, 2 too unclear to call. A note far from its target is looked at again: was another note meant?"""
    new = []
    for u in V:
        u["state"] = int(abs(u["off"]) >= OFF)
        far = meant.check(u, V, played)
        if far == "meant" or u["part"] == "melody" and abs(u["off"]) >= meant.NEXT:
            new.append(u)
        elif far == "alone":
            u["state"] = 2
    for u in new:  # after all were looked at, so that the order doesn't matter
        way = 1 if u["off"] > 0 else -1
        u.update(target=u["target"] + way, off=u["off"] - 100 * way, state=0)


def _second_look(src, songs, every, played, tune, cache):
    """reads every held note that seems off again in other ways (second.py); what is known already comes from the cache"""
    tracks = {t.name: (j, t) for j, t in enumerate(src.voices + src.melody)}
    ids = {n: file_id(t) for n, (_, t) in tracks.items()}
    todo = [u for u in every if u["state"] == 1 and u["len"] >= HELD]
    name = lambda u: _key(second.VERSION, ids[u["who"]], u["a"], u["b"], u["target"], u["off"], tune)
    path = cache / "second.json" if cache else None
    try:
        known = json.loads(path.read_text(encoding="ascii")) if path and path.exists() else {}
    except ValueError:  # a run broke off while it was written
        known = {}

    def sound(u):
        j, t = tracks[u["who"]]
        s, a, b = songs[u["song"]], max(0, u["a"] - 0.1), u["b"] + 0.1
        i, n = int((a - s["start"]) * R24), int((u["len"] + 0.2) * R24)
        miss = np.zeros(int((0.1 - (u["a"] - a)) * R24), np.float32)  # a note right at the start of the recording
        return np.r_[miss, src.one(t, a, b, R24)], np.r_[miss, s["clean"][j][i : i + n].astype(np.float32) / 32767], R24, t.kind

    new = [u for u in todo if name(u) not in known]
    if new:
        keys = [name(u) for u in new]
        known.update(zip(keys, second.check(new, sound, tune, os.cpu_count() or 1)))
        if path:
            part = path.with_suffix(".part")
            part.write_text(json.dumps(known), encoding="ascii")
            part.replace(path)
    for u in todo:
        u["first"] = u["off"]
        u["state"], u["off"] = known[name(u)]
    for i in range(len(songs)):  # the second look may have moved a note so far that another one was meant after all
        V = [u for u in every if u["song"] == i]
        for u in V:
            if u["state"] != 1 or "first" not in u:
                continue
            if meant.check(u, V, played[i]) in ("meant", "alone") or u["part"] == "melody" and abs(u["off"]) >= meant.NEXT:
                u["state"] = 2


def _together(src, songs):
    """starts and ends the singers share, one entry per song. Who sits a song out is left out of it: that microphone follows the others"""
    if len(src.voices) < together.SINGERS:
        return []
    loud = lambda j, songs: np.percentile(np.concatenate([s["voices"][j]["e"] for s in songs]), 95)
    out = []
    for s in songs:
        sang = [j for j in range(len(src.voices)) if loud(j, [s]) > loud(j, songs) - SILENT]
        voices = [s["clean"][j].astype(np.float32) / 32767 for j in sang]
        out.append(together.check(voices, R24, [src.voices[j].name for j in sang], s["start"]))
    return out


def _tempo_facts(t):
    if not t:
        return None
    line = t["line"]
    n = max(3, len(line) // 10)
    start, end = float(np.median(line[:n, 1])), float(np.median(line[-n:, 1]))
    return dict(
        start=start,
        end=end,
        fastest=float(line[line[:, 1].argmax(), 1]),
        fastest_at=float(line[line[:, 1].argmax(), 0]),
        slowest=float(line[line[:, 1].argmin(), 1]),
        slowest_at=float(line[line[:, 1].argmin(), 0]),
        line=line.tolist(),
        beats=t["beats"].tolist(),
        jitter=t["jitter"],
        agree=t["agree"],
    )


def _chord_at(CH, t):
    return next((c for c in CH if not c["walk"] and c["s"] <= t < c["e"]), None)


PLAIN = {"", "m", "7", "maj7", "m7", "sus4", "7sus4", "sus2", "add9", "madd9", "9", "maj9", "m9", "6", "5"}


def _recurring(events, apart=4.0, times=3):
    """things (such as a step on a certain chord) that come back at least three times: played on purpose"""
    out = set()
    for p in {p for _, p in events}:
        last, n = -99.0, 0
        for t in sorted(t for t, q in events if q == p):
            if t - last > apart:
                n, last = n + 1, t
        if n >= times:
            out.add(p)
    return out


def _bass_check(BN, KN, CH, key_at, song):
    """bass notes that fit neither the key nor what the keys play, or rub a half step against them"""
    out = dict(count=len(BN), suspects=[], cents=None)
    if not len(BN):
        return out
    steady = BN[BN[:, 3] < 0.15]
    if len(steady) >= 10:
        out["cents"] = float(np.median((steady[:, 2] - np.round(steady[:, 2])) * 100))
    around = lambda t, d: (_chord_at(CH, t + d / 2) or _chord_at(CH, t - 0.1) or dict(r=-1))["r"]
    outside = [
        (u[0], (int(round(u[2])) % 12, around(u[0], u[1] - u[0])))
        for u in BN if u[3] < 0.6 and not IN_KEY[key_at(u[0])][int(round(u[2])) % 12]
    ]
    usual = _recurring(outside)
    found = []
    for n, (s, e, m, spread, db) in enumerate(BN):
        p, d = int(round(m)) % 12, e - s
        if d < 0.3 or spread > 0.6 or db < -41:
            continue
        P = np.zeros(12)
        for q in KN[(KN[:, 1] > s + 0.05) & (KN[:, 0] < e)] if len(KN) else []:
            P[int(q[2]) % 12] = max(P[int(q[2]) % 12], min(1, q[3]) * min(1, (min(e, q[1]) - max(s, q[0])) / d * 1.5))
        out_key = not IN_KEY[key_at(s)][p]
        rub = max(P[(p + 1) % 12], P[(p - 1) % 12])
        # the keys leave the root of a maj7 chord to the bass (Em over C): what they hold a half step below is its seventh
        seventh = P[(p + 1) % 12] <= 0.45 and min(P[(p + 4) % 12], P[(p + 7) % 12]) > 0.3
        clash = P[p] < 0.15 and rub > 0.45 and not seventh
        if P[p] >= 0.3 or not (out_key or clash) or (out_key and (p, around(s, d)) in usual and not clash):
            continue
        near = [round(BN[k, 2]) - round(m) for k in (n - 1, n + 1) if 0 <= k < len(BN) and abs(BN[k, 0] - s) < 1.5]
        walk = d < 0.45 and any(1 <= abs(x) <= 2 for x in near[-1:])
        if walk and not (out_key and clash):
            continue
        c = _chord_at(CH, s + d / 2)
        w = min(d, 1.5) * (0.6 + 0.8 * clash + 0.6 * out_key)
        found.append(
            dict(song=song, t=float(s), len=float(d), note=int(round(m)), out=bool(out_key), clash=bool(clash), weight=float(w),
                 chord=c["name"] if c else None, key=key_at(s))
        )
    # the same rub again and again belongs to the song; for a note outside the key only if it is on the same chord
    what = lambda q: (q["note"] % 12, around(q["t"], q["len"]) if q["out"] else None)
    meant = _recurring([(q["t"], what(q)) for q in found])
    out["suspects"] = [q for q in found if what(q) not in meant]
    out["suspects"].sort(key=lambda q: -q["weight"])
    return out


def _keys_check(KN, over, CH, key_at, song):
    """piano notes outside the key that happen once and aren't part of a plain chord"""
    out = dict(count=len(KN), suspects=[], usual=[])
    if not len(KN):
        return out
    outside = [
        (u, o) for u, o in zip(KN, over)
        if not IN_KEY[key_at(u[0])][int(u[2]) % 12] and u[3] > 0.55 and u[1] - u[0] > 0.07 and o > -8 and u[4] >= 1
    ]
    what = lambda u: (int(u[2]) % 12, (_chord_at(CH, u[0] + 0.05) or dict(r=-1))["r"])
    usual = _recurring([(u[0], what(u)) for u, _ in outside])
    out["usual"] = sorted({(int(u[2]) % 12, key_at(u[0])) for u, _ in outside if what(u) in usual})  # with the key, for the names
    group = []
    for u, o in outside:
        p = int(u[2]) % 12
        if what(u) in usual:
            continue
        c = _chord_at(CH, u[0] + 0.05)
        if c and c["q"] in PLAIN and p in chords.pcs(c) and c["e"] - c["s"] > 0.35:
            continue  # belongs to a borrowed chord such as E7 or Bb in the key of C
        struck = KN[(np.abs(KN[:, 0] - u[0]) < 0.08)]
        slip = bool((np.abs(struck[:, 2] - u[2]) == 1).any())
        if u[1] - u[0] < (0.2 if slip else 0.3):
            continue  # a quick step between two chords
        w = min(u[1] - u[0], 1.0) * min(1.4, u[3]) * (1.6 if slip else 1)
        q = dict(song=song, t=float(u[0]), len=float(u[1] - u[0]), note=int(u[2]), slip=slip, weight=float(w),
                 chord=c["name"] if c else None, key=key_at(u[0]))
        if group and q["t"] - group[-1]["t"] < 0.35:
            group[-1]["with"] = group[-1].get("with", []) + [q["note"]]
            group[-1]["weight"] = max(group[-1]["weight"], q["weight"])
        else:
            group.append(q)
    out["suspects"] = sorted(group, key=lambda q: -q["weight"])
    return out


def _timing(src, r, a, b):
    """bass, keys and guitar against the drums: the whole song, and every 20 seconds"""
    if not r["drums"] or len(r["drums"]["hits"]) < 30:
        return []
    hits, out = r["drums"]["hits"], []
    luck = lambda n: 1 + 9 / np.sqrt(n)  # how clear it gets by chance, with notes that have nothing to do with the drums
    for part in ("bass", "keys", "guitar"):
        for t, q in zip(getattr(src, part), r[part]):
            ms, clear, n = rhythm.against_drums(q["attacks"], hits, a, b)
            if n < 20 or clear < luck(n):
                continue
            parts = []
            for s in np.arange(a, b - 19, 10):
                x, c, k = rhythm.against_drums(q["attacks"], hits, s, s + 20)
                if k >= 15 and c > luck(k):
                    parts.append((float(s), x))
            out.append(dict(who=t.name, part=part, ms=ms, parts=parts))
    return out


def _voice_timing(src, songs):
    if len(src.voices) < 2:
        return {}
    pairs, n = {}, {t.name: 0 for t in src.voices}
    for i, j in permutations(range(len(src.voices)), 2):
        ms = sum((rhythm.lags(s["voices"][i]["curve"], s["voices"][j]["curve"]) for s in songs), [])
        if len(ms) >= 4:
            pairs[i, j] = float(np.median(ms))
            n[src.voices[i].name] += len(ms)
    times = rhythm.voices_timing(pairs, len(src.voices))
    return {t.name: dict(ms=float(v), n=n[t.name]) for t, v in zip(src.voices, times) if not np.isnan(v)}


def mix_levels(src, songs):
    """dB of every track in the stream against all voices together, per song (nan for a song that isn't in it); None without a stream"""
    if not any("mix" in s for s in songs):
        return None
    J = len(src.names)
    loud = np.array([np.percentile(np.concatenate([(s["bands"][j] * levels.K).sum(1) for s in songs]), 95) for j in range(J)])
    return [levels.levels(s["mix"], s["bands"], len(src.voices), loud).round(1).tolist() if "mix" in s else [np.nan] * J for s in songs]
