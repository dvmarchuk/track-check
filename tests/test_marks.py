"""Which notes get a mark: short made-up singing through the whole check, where every note is known."""

import itertools
import json
import re
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
import soundfile as sf

from helpers import run
from test_more import choir, singer
from trackcheck import check, demo, fair, meant, notes, pitch, report, second, setup_file, spots, together

RATE = 48000
EVEN = (0, -3, -8, -12, -16, -20, -24)  # dB of the harmonics
SECOND, THIRD = (-17, 0, -19, -21, -25), (-20, -19, 0, -21, -25)  # one of them much louder than the rest
# who, start, what is sung: (MIDI number, cents beside it, seconds), the voice. None: a short break
SUNG = {
    "half step up": ("Anna", 3, [(64, 28, 1.1), (65, -28, 1.0)]),
    "half step down": ("Anna", 6, [(72, -28, 0.8), (71, 28, 1.0)]),
    "again after a break": ("Anna", 9, [(64, 0, 0.9), None, (64, -50, 0.9)]),
    "bends and settles": ("Anna", 12, [(67, -60, 0.6), (67, 0, 1.0)]),
    "off all the way": ("Anna", 15, [(67, -50, 1.5)]),
    "off, then settles halfway": ("Anna", 27, [(64, -70, 1.6), (64, -28, 0.5)]),
    "second harmonic, fine": ("Hanna", 18, [(61, 0, 1.3)], SECOND),
    "second harmonic, off": ("Hanna", 21, [(64, -50, 1.3)], SECOND),
    "third harmonic, off": ("Hanna", 24, [(62, -50, 1.3)], THIRD),
}


def sing(pieces, loud=EVEN):
    """one voice that glides from piece to piece; None is 0.08 seconds of silence"""
    pieces = [p or (*pieces[0][:2], -0.08) for p in pieces]
    soft = lambda x, n: np.convolve(np.pad(x, n, "edge"), np.hanning(n) / np.hanning(n).sum(), "same")[n:-n]
    cents = soft(np.concatenate([np.full(int(abs(s) * RATE), (m - 69) * 100.0 + c) for m, c, s in pieces]), 3000)
    level = soft(np.concatenate([np.full(int(abs(s) * RATE), float(s > 0)) for _, _, s in pieces]), 1000)
    t = np.arange(len(cents)) / RATE
    turn = 2 * np.pi * np.cumsum(440 * 2 ** ((cents + 15 * np.sin(2 * np.pi * 5.5 * t)) / 1200)) / RATE
    x = sum(10 ** (d / 20) * np.sin(h * turn + h) for h, d in enumerate(loud, 1))
    return 0.1 * x / np.sqrt(np.mean(x**2)) * level * np.clip(np.minimum(t, t[-1] - t) / 0.05, 0, 1)


@pytest.fixture(scope="module")
def marks(tmp_path_factory):
    """{what was sung: its held notes in the report}"""
    d, rng = tmp_path_factory.mktemp("marks"), np.random.default_rng(1)
    X = {w: 0.0003 * rng.normal(size=32 * RATE) for w in ("Anna", "Hanna", "Piano")}
    for who, at, *what in SUNG.values():
        x = sing(*what)
        X[who][at * RATE : at * RATE + len(x)] += x
        for m in (48, 52, 55):
            t = 2 * np.pi * 440 * 2 ** ((m - 69) / 12) * np.arange(len(x)) / RATE
            X["Piano"][at * RATE : at * RATE + len(x)] += 0.03 * np.exp(-t / 1000) * sum(np.sin(h * t) / h**2 for h in (1, 2, 3, 4))
    (d / "rec").mkdir()
    (d / "rec report").mkdir()
    for w, x in X.items():
        sf.write(d / "rec" / f"{w}.wav", x.astype(np.float32), RATE, subtype="PCM_24")
    tracks = "Anna.wav = voice, Anna\nHanna.wav = voice, Hanna\nPiano.wav = keys, Piano\n"
    (d / "rec report" / "setup.txt").write_text(f"[tracks]\n{tracks}\n[songs]\n0:02-0:31 Song\n\n[stream]\n", encoding="utf-8")
    r = run(d / "rec", "--workers", 1, "--no-piano-model")
    assert r.returncode == 0, r.stderr
    N = [u for u in json.loads((d / "rec report" / "results.json").read_text(encoding="utf-8"))["voice_notes"] if u["len"] >= 0.5]
    return {k: [u for u in N if u["who"] == who and at - 0.3 < u["a"] < at + 2.5] for k, (who, at, *_) in SUNG.items()}


def test_two_fine_notes_a_half_step_apart_are_not_marked_as_one(marks):
    """without a breath between them they are read as one note, in the middle between two keys"""
    for k, key in (("half step up", 64), ("half step down", 71)):  # the key of the longer one
        assert [(u["target"], u["state"]) for u in marks[k]] == [(key, 0)] and abs(marks[k][0]["off"]) < 35, (k, marks[k])
        assert "steps" not in marks[k][0] and "fine" not in marks[k][0]


def test_an_off_note_right_after_a_good_one_is_found(marks):
    assert [(u["target"], u["state"]) for u in marks["again after a break"]] == [(64, 0), (64, 1)]
    assert marks["again after a break"][1]["off"] == pytest.approx(-50, abs=6)


def test_a_note_that_bends_and_settles_is_still_one_note(marks):
    assert [(u["target"], u["state"]) for u in marks["bends and settles"]] == [(67, 0)]
    assert [(u["target"], u["state"]) for u in marks["off all the way"]] == [(67, 1)]


def test_a_note_that_settles_halfway_is_still_off(marks):
    """each part is close to a key, the longer one to D sharp, but the piano holds E and nobody has D sharp"""
    assert [(u["target"], u["state"]) for u in marks["off, then settles halfway"]] == [(64, 1)]
    assert marks["off, then settles halfway"][0]["off"] == pytest.approx(-68, abs=6)


def test_a_strong_voice_is_read_when_one_harmonic_is_the_loudest(marks):
    for k, key, off in (("second harmonic, fine", 61, 0), ("second harmonic, off", 64, -50), ("third harmonic, off", 62, -50)):
        assert [u["target"] for u in marks[k]] == [key], (k, marks[k])
        # with the third one the second look may find the note too unclear to call, but it has to be there, and not 550 cents flat
        assert marks[k][0]["state"] in ((1, 2) if "third" in k else (int(off != 0),)) and marks[k][0]["off"] == pytest.approx(off, abs=6)


def test_a_harmonic_taken_for_the_note_is_no_proof_that_it_was_off():
    low, right = np.full(60, -548.0), np.full(60, -50.0)
    assert second.verdict(-50, [low, low, right]) == (second.UNCLEAR, -50)
    assert second.verdict(-50, [right, right, right]) == (second.IS_OFF, -50)
    # one that took it couldn't read the note, and the other two still can
    assert second.verdict(-50, [right, low, right]) == second.verdict(-50, [right, right, low]) == (second.IS_OFF, -50)
    assert second.verdict(-50, [low, right, right]) == (second.UNCLEAR, -50)


def test_planted_off_notes_are_marked_and_no_good_one(demo):
    _, truth, found = demo
    shared = lambda u, p: u["who"] == p["who"] and min(u["b"], p["b"]) - max(u["a"], p["a"]) > 0.4 * (p["b"] - p["a"])
    state = lambda p: next((u["state"] for u in found["voice_notes"] + found["melody_notes"] if shared(u, p)), None)
    off = [state(p) for p in truth["pitch"] if abs(p["off"]) >= 40]
    good = [state(p) for p in truth["pitch"] if abs(p["off"]) < 40]
    assert len(off) == 28 and off.count(1) >= 27
    assert len(good) == 245 and good.count(1) == 0


def keys_song(*tracks, guitar=()):
    """a song of one singer, some keys tracks and some guitars, each: cents, how sure, notes, dB"""
    bands = np.stack([np.full((9, 4), 10 ** (db / 10)) for db in (0, *(t[3] for t in (*tracks, *guitar)))])
    guitars = [dict(tuning=(c, w), attacks=np.zeros(n)) for c, w, n, _ in guitar]
    return dict(bands=bands, keys=[dict(tuning=(c, w), notes=np.zeros((n, 5))) for c, w, n, _ in tracks], guitar=guitars)


def test_a_keyboard_that_only_hums_does_not_say_how_the_band_is_tuned():
    def tuning(*songs):
        src = SimpleNamespace(voices=["Anna"], melody=[], keys=["Piano"] * len(songs[0]["keys"]), guitar=[])
        return check._band_tuning(src, songs, [])[0]

    t = np.arange(4 * RATE) / RATE
    hum = pitch.tuning(0.0003 * sum(np.sin(2 * np.pi * 60 * h * t + h) / h**0.7 for h in range(1, 13)), RATE)
    assert abs(hum[0]) > 40 and hum[1] > 0.5  # hum looks like a piano that is far out of tune

    played = (0.7, 0.97, 250, -20)
    assert tuning(keys_song(played), keys_song((*hum, 1, -20))) == pytest.approx(0.7)  # as loud, but nobody played
    assert tuning(keys_song(played), keys_song((*hum, 127, -70))) == pytest.approx(0.7)  # a whine that reads as notes
    assert tuning(keys_song(played, (*hum, 0, -60))) == pytest.approx(0.7)  # an organ nobody touched
    assert tuning(keys_song((12, 0.9, 6, -20))) == 0  # a few notes can be hum as well, so they say nothing
    assert tuning(keys_song((*hum, 0, -60))) == 0
    assert abs(tuning(keys_song((48, 0.9, 200, -20)), keys_song((-48, 0.9, 200, -20)))) == pytest.approx(50)  # neighbors, not 0


def test_a_dull_pad_says_how_the_band_is_tuned():
    """it reads as a few notes only. The singers sit a little under it, and that was taken for the tuning, so flat notes were not marked"""
    sung = [[[dict(a=k, b=k + 1, cents=-14.0) for k in range(40)]]] * 3

    def tuning(*songs):
        src = SimpleNamespace(voices=["Anna", "Ben", "Cara"], melody=[], keys=["Pad"] * len(songs[0]["keys"]), guitar=["Guitar"] * len(songs[0]["guitar"]))
        return check._band_tuning(src, [dict(s, bands=np.concatenate([s["bands"][:1]] * 2 + [s["bands"]])) for s in songs], sung)

    assert tuning(keys_song((48, 0.9, 6, -20))) == (pytest.approx(-14), "voices")
    for played in (6, 0):
        pad = (0.1, 0.99, played, -20)
        assert tuning(keys_song(pad)) == (pytest.approx(0.1), "keys")
        assert tuning(keys_song(pad, (16, 0.9, 900, -20))) == (pytest.approx(16), "keys")  # what was played more says it alone
        assert tuning(keys_song(pad, guitar=[(-25, 0.9, 240, -20)])) == (pytest.approx(-25), "guitar")
        chord = keys_song(pad)
        chord["bands"][1, 1:] *= 1e-6  # only the first chord, and then they sing alone
        assert tuning(chord) == (pytest.approx(-14), "voices")


@pytest.mark.parametrize("mains", [50, 60])
def test_a_channel_that_hums_and_was_never_played_sets_no_tuning(mains):
    t = np.arange(4 * RATE) / RATE
    hum = 0.003 * sum(np.sin(2 * np.pi * mains * h * t + h) / h**0.7 for h in range(1, 13))
    x = np.r_[np.zeros(2 * RATE), hum].astype(np.float32)  # a song at the very start of the recording: silence is put in front of it
    cents, clear = pitch.tuning(x, RATE)
    strums = len(notes.attacks(x, RATE, notes.note_list(*notes.basic_pitch(x, RATE)), "guitar"))
    assert abs(cents) > 25 and clear > 0.5 and 1 <= strums < 10 and 1 <= len(notes.keys_notes(x, RATE, False)) < 10

    def tuning(*songs):
        src = SimpleNamespace(voices=["Anna"], melody=[], keys=["Keys"] * len(songs[0]["keys"]), guitar=["Guitar"] * len(songs[0]["guitar"]))
        return check._band_tuning(src, songs, [])

    once, never = (cents, clear, strums, -20), (cents, clear, 0, -20)
    assert tuning(keys_song(guitar=[once]), keys_song(guitar=[never])) == (0.0, "")
    assert tuning(keys_song(once)) == tuning(keys_song(once), keys_song(never)) == (0.0, "")
    guitar = [(1.0, 0.9, 240, -20)]
    assert tuning(keys_song(once, guitar=guitar), keys_song(never, guitar=guitar)) == (pytest.approx(1.0), "guitar")  # it was played, so it says


def without_keys(demo, monkeypatch, moved, singers=3):
    """the finished readings of the demo judged without the piano, everybody `moved` cents from where they were: how many of its notes are marked"""
    d, truth, _ = demo
    setup = setup_file.load(d / "report" / "setup.txt", d / "tracks")
    setup.stream = d / "tracks" / "stream.wav"
    src, songs, *_ = check.analyze(setup, d / "report" / "cache", 1, False, lambda _: None)
    move = lambda q: dict(q, f1=q["f1"] * 2 ** (moved / 1200), f2=q["f2"] * 2 ** (moved / 1200))
    src.keys, src.melody, src.voices = [], [], src.voices[:singers]
    songs = [dict(r, keys=[], melody=[], voices=[move(q) for q in r["voices"][:singers]]) for r in songs]
    monkeypatch.setattr(second, "check", lambda notes, *_: [(1, u["off"]) for u in notes])  # the sound itself was not moved
    found = check.judge(setup, src, songs)
    of = lambda p: [u for u in found["voice_notes"] if u["who"] == p["who"] and min(u["b"], p["b"]) - max(u["a"], p["a"]) > 0.4 * (p["b"] - p["a"])]
    sung = [(abs(p["off"]) >= 40, of(p)[0]["state"] == 1) for p in truth["pitch"] if of(p)]
    return found, [m for off, m in sung if off], [m for off, m in sung if not off]


def test_singers_without_an_instrument_are_measured_against_each_other(demo, monkeypatch):
    found, off, good = without_keys(demo, monkeypatch, -35)
    assert len(off) >= 22 and off.count(False) <= 2 and len(good) > 180 and not any(good)
    assert found["tuned_by"] == "voices" and found["tuning"] == pytest.approx(-36, abs=3)
    found, _, good = without_keys(demo, monkeypatch, 0)
    assert (found["tuned_by"], found["tuning"]) == ("", 0) and not any(good)  # the usual leaning of voices is not a tuning
    found, _, good = without_keys(demo, monkeypatch, -40, singers=1)
    assert (found["tuned_by"], found["tuning"]) == ("", 0) and np.mean(good) > 0.5  # nobody is their own proof


@pytest.fixture(scope="module")
def with_guitar(tmp_path_factory):
    """a guitar 35 cents under A440, a singer who follows it, a bass 25 cents over it, and no keys"""
    d, rng = tmp_path_factory.mktemp("guitar"), np.random.default_rng(1)
    X = {w: 0.0003 * rng.normal(size=15 * RATE) for w in ("Anna", "Guitar", "Bass")}

    def add(who, at, x):
        X[who][int(at * RATE) : int(at * RATE) + len(x)] += x

    def string(m, seconds, fade):
        t = np.arange(int(seconds * RATE)) / RATE
        f = 440 * 2 ** ((m - 69) / 12)
        return 0.05 * sum(np.sin(2 * np.pi * f * h * t) / h for h in range(1, 7)) * np.exp(-t * fade) * np.minimum(1, (t[-1] - t) / 0.02)

    for k in range(20):
        for m in (48, 52, 55, 60):
            add("Guitar", 1.5 + 0.6 * k, string(m - 0.35, 0.58, 2))
        add("Bass", 1.5 + 0.6 * k, 3 * string((36, 43)[k % 2] - 0.1, 0.5, 1))
    for at, m, cents in ((2, 64, -35), (5, 67, -85), (8, 65, -35), (11, 60, -35)):
        add("Anna", at, sing([(m, cents, 1.5)]))
    (d / "rec").mkdir()
    (d / "rec report").mkdir()
    for w, x in X.items():
        sf.write(d / "rec" / f"{w}.wav", x.astype(np.float32), RATE, subtype="PCM_24")
    tracks = "Anna.wav = voice, Anna\nGuitar.wav = guitar, Guitar\nBass.wav = bass, Bass\n"
    (d / "rec report" / "setup.txt").write_text(f"[tracks]\n{tracks}\n[songs]\n0:01-0:14 Song\n\n[stream]\n", encoding="utf-8")
    r = run(d / "rec", "--workers", 1, "--no-piano-model")
    assert r.returncode == 0, r.stderr
    page = lambda n: (d / "rec report" / f"{n}.html").read_text(encoding="utf-8")
    return r.stdout, json.loads((d / "rec report" / "results.json").read_text(encoding="utf-8")), page("singers"), page("instruments")


def test_without_keys_the_guitar_says_how_the_band_is_tuned(with_guitar):
    said, found, singers, instruments = with_guitar
    assert [(u["target"], u["state"]) for u in found["voice_notes"] if u["len"] >= 0.5] == [(64, 0), (67, 1), (65, 0), (60, 0)]
    assert found["tuned_by"] == "guitar" and found["tuning"] == pytest.approx(-35, abs=3)
    for text in (said, singers, instruments):
        assert re.search(r"measured against the guitar, about 3[456] cents below standard tuning\.", text)
    assert re.search(r"The bass is tuned about 2[3-7] cents above the guitar\.", instruments)


def held(who, a, b, m):
    return dict(who=who, part="voices", a=a, b=b, cents=(m - 69) * 100.0)


def judged(V, *played):
    """[(target, cents, state)] of made-up held notes in the key of C. played: start, end, MIDI number on the keys"""
    K = np.array([[a, b, m, 1.0, 3] for a, b, m in played], float)
    check._targets(V, K, np.zeros((0, 5)), lambda t: 0)
    check._states(V, [*K])
    return [(u["target"], round(u["off"]), u["state"]) for u in V]


def test_two_voices_far_off_together_outside_the_key_are_too_unclear_to_call():
    chord = [(0, 4, m) for m in (48, 55, 60, 64, 67)]
    others = lambda: [held("Cara", 0, 4, 67), held("Dan", 0, 4, 55)]
    # both nearly on F sharp, which is not in the key, while two others and the piano hold G: both missed it or both meant it
    assert judged([held("Anna", 0.5, 3.5, 66.2), held("Ben", 0.5, 3.5, 66.22), *others()], *chord)[:2] == [(67, -80, 2), (67, -78, 2)]
    # Ben is somewhere else, or there only for a moment: he says nothing about Anna
    assert judged([held("Anna", 0.5, 3.5, 66.2), held("Ben", 0.5, 3.5, 66.4), *others()], *chord)[0] == (67, -80, 1)
    assert judged([held("Anna", 0.5, 3.5, 66.2), held("Ben", 0.5, 1.2, 66.22), *others()], *chord)[0] == (67, -80, 1)
    # the piano has the F sharp too: it was meant
    assert judged([held("Anna", 0.5, 3.5, 66.2), held("Ben", 0.5, 3.5, 66.22), *others()], *chord, (0, 4, 54))[0] == (66, 20, 0)
    # both a little low on F, which is in the key, while the others hold E: another part, not a miss
    assert judged([held("Anna", 0.5, 3.5, 64.72), held("Ben", 0.5, 3.5, 64.7), held("Cara", 0, 4, 64.02), held("Dan", 0, 4, 52)], *chord)[:2] == [
        (65, -28, 0), (65, -30, 0)]


def test_a_half_step_from_the_others_is_not_called_between_two_notes(with_guitar):
    chord = [(0, 4, m) for m in (48, 60, 64, 67)]
    V = [held("Anna", 0.5, 2.5, 59.05), held("Cara", 0, 4, 60), held("Dan", 0, 4, 72)]  # a clean B over two who hold C
    assert judged(V, *chord)[0] == (60, -95, 1)
    assert report.how_far(V[0]) == "95 cents flat, a half step from what the others held"
    assert report.how_far(dict(off=72.0, state=1)) == "72 cents sharp, landed between two notes"
    assert report.how_far(dict(off=-50.0, state=1)) == "50 cents flat" and report.how_far(dict(off=-95.0, state=2)) == "too unclear to call"
    assert "a half step from what the others held can be marked" in with_guitar[2] and "Only being between two keys" not in with_guitar[2]


def test_a_note_that_only_passes_by_is_no_proof():
    off, ben = dict(who="Anna", a=10.0, b=13.0, target=64, off=70.0), [dict(who="Ben", a=9.9, b=13.1, target=64, off=0.0)]
    for why, played in {
        "the bass walks through": [[11.0, 11.18, 65]],
        "the chord before still rings": [[8.0, 10.06, 65]],
        "two hands for a moment": [[11.0, 11.5, 53], [11.0, 11.5, 65]],
    }.items():
        assert meant.check(off, ben, played) == "missed", why
    for why, played in {"held": [[11.0, 12.5, 65]], "struck again and again": [[10.2 + 0.7 * k, 10.5 + 0.7 * k, 65] for k in range(4)]}.items():
        assert meant.check(off, ben, played) == "meant", why
    assert meant.check(off, [], [[11.0, 11.3, 64]]) == "missed"  # for the note that should have been sung, a moment is enough


CELLO = (-12, 0, -6, -5, -10, -12, -14, -16)
# C2 to A3, every third one 50 cents flat. B flat 2, C sharp 3 and F sharp 3 are in tune, but not in the key of C
LINE = (36, 43, 46, 48, 52, 55, 57, 53, 50, 45, 40, 49, 43, 47, 50, 52, 55, 57, 54, 48, 45, 41, 43, 52)


@pytest.fixture(scope="module")
def cello(tmp_path_factory):
    """a cello, a flute that plays D5 flat and then D3, and a sax that only plays under F sharp 3, over a piano that holds C"""
    d, rng = tmp_path_factory.mktemp("cello"), np.random.default_rng(1)
    X = {w: 0.0003 * rng.normal(size=34 * RATE) for w in ("Cello", "Flute", "Sax", "Piano")}

    def add(who, at, x):
        X[who][int(at * RATE) : int(at * RATE) + len(x)] += x

    for i, m in enumerate(LINE):
        add("Cello", 2 + 1.25 * i, sing([(m, -50 if i % 3 == 1 else 0, 1)], CELLO))
    add("Flute", 5, sing([(74, -50, 1)]))
    add("Flute", 8, sing([(50, 0, 1)]))
    add("Sax", 8, sing([(50, 0, 1)]))
    for at in range(2, 32, 2):
        t = np.arange(int(1.9 * RATE)) / RATE
        for m in (48, 52, 55, 60, 64, 67):
            f = 2 * np.pi * 440 * 2 ** ((m - 69) / 12)
            add("Piano", at, 0.03 * np.exp(-t) * np.minimum(1, (1.9 - t) / 0.05) * sum(np.sin(h * f * t) / h**2 for h in (1, 2, 3, 4)))
    (d / "rec").mkdir()
    (d / "rec report").mkdir()
    for w, x in X.items():
        sf.write(d / "rec" / f"{w}.wav", x.astype(np.float32), RATE, subtype="PCM_24")
    tracks = "Cello.wav = melody, Hanna\nFlute.wav = melody, Flute\nSax.wav = melody, Sax\nPiano.wav = keys, Piano\n"
    (d / "rec report" / "setup.txt").write_text(f"[tracks]\n{tracks}\n[songs]\n0:01-0:33 Song\n\n[stream]\n", encoding="utf-8")
    r = run(d / "rec", "--workers", 1, "--no-piano-model")
    assert r.returncode == 0, r.stderr
    page = (d / "rec report" / "instruments.html").read_text(encoding="utf-8")
    N = [u for u in json.loads((d / "rec report" / "results.json").read_text(encoding="utf-8"))["melody_notes"] if u["len"] >= 0.5]
    return N, lambda who: page.split(f"<h2>{who}</h2>")[1].split("</article>")[0]


def test_every_note_of_a_cello_is_read_and_the_flat_ones_are_marked(cello):
    notes, page = cello
    N = [u for u in notes if u["who"] == "Hanna"]
    assert len(N) == len(LINE) and all(abs(u["a"] - 2 - 1.25 * i) < 0.3 for i, u in enumerate(N))
    assert [u["state"] for u in N] == [int(i % 3 == 1) for i in range(len(LINE))]  # also nothing for the three outside the key
    assert all(abs(u["cents"] / 100 + 69 - m + 0.5 * (i % 3 == 1)) < 0.1 for i, (u, m) in enumerate(zip(N, LINE)))
    assert "<b>8 of 24</b> held notes off" in page("Hanna") and len(re.findall('class="(?:flat|sharp)" data-x', page("Hanna"))) == 8


def test_the_page_says_from_which_note_on_an_instrument_is_read(cello):
    notes, page = cello
    assert [(u["who"], u["state"], round(abs(u["off"]), -1)) for u in notes if u["who"] in ("Flute", "Sax")] == [("Flute", 1, 50)]
    assert "Notes under about B1, two octaves below middle C, were not read." in page("Hanna")
    for who in ("Flute", "Sax"):  # also when nothing at all could be read
        assert "Notes under F#3, the F sharp below middle C, were not read." in page(who)
    assert "Notes under F#3" in setup_file.HEAD and "about B1" in setup_file.HEAD


def test_the_name_of_a_melody_track_says_whether_it_plays_low():
    kind = lambda label, name="Anna", role="melody": setup_file.Track(Path(label), None, role, name, label).kind
    for n in ("02 Cello", "Viola_1", "Tenor Sax", "TenorSax", "Sax-Bari", "Baritone Sax", "Trombone", "Bassoon", "French Horn", "Bass Clarinet",
              "Виолончель", "Альт", "Саксофон тенор", "Саксофон-баритон", "Тромбон", "Фагот", "Валторна", "Бас-кларнет"):
        assert kind(f"{n}.wav") == kind("channel 3", n) == "low", n
        assert kind(f"{n}.wav", role="voice") == "voice"
    for n in ("Violin", "Flute", "Trumpet", "Alto Sax", "Sax", "Clarinet", "Oboe", "Скрипка", "Флейта", "Труба", "Альт-саксофон", "Кларнет"):
        assert kind(f"{n}.wav") == kind("channel 3", n) == "melody", n
    low, other = (check.file_id(setup_file.Track(Path(__file__), None, "melody", n, "channel 3")) for n in ("Cello", "Anna"))
    assert low != other  # what was read with the other settings isn't used again


def test_the_first_guess_knows_the_low_instruments():
    for n in ("02 Cello", "Viola_1", "TenorSax", "Sax-Bari", "Trombone", "Bass Trombone", "Bassoon", "French Horn", "Bass Clarinet", "Виолончель",
              "Тромбон", "Фагот", "Валторна", "Бас-кларнет"):
        assert setup_file.Track(Path(n), None, setup_file.guess_role(n), n, n).kind == "low", n
    for n, role in {"Bass": "bass", "SynthBass": "bass", "Бас": "bass", "Альт": "voice", "Marcello": "voice"}.items():
        assert setup_file.guess_role(n) == role, n


def test_the_one_who_was_off_most_is_named_and_the_alphabet_does_not_matter():
    def apart(shares, seed):
        rng = np.random.default_rng(seed)
        return fair.stand_apart([u for w, miss in shares.items() for u in singer(w, 200, miss, rng)], 1000)

    for seed in range(5):
        for off, *good in (("Zoe", "Anna", "Ben"), ("Anna", "Ben", "Zoe"), ("Zoe", "Anna"), ("Anna", "Zoe")):
            assert apart({off: 0.5, **dict.fromkeys(good, 0.05)}, seed) == {off: "more"}, (off, good)
    for seed in range(10):  # a smaller difference: if anybody is named, then the one who was off
        for off, good in (("Zoe", "Anna"), ("Anna", "Zoe")):
            assert apart({good: 0.02, off: 0.25}, seed) in ({}, {off: "more"})
    three = {"x": 0.02, "y": 0.06, "z": 0.3}
    rng = np.random.default_rng(4)
    notes = [u for w, miss in three.items() for u in singer(w, 200, miss, rng)]
    got = []
    for names in itertools.permutations(("Anna", "Ben", "Cara")):
        new = dict(zip("xyz", names))
        said = fair.stand_apart([dict(u, who=new[u["who"]]) for u in notes], 1000)
        got.append({k: said.get(n) for k, n in new.items()})
    assert got[0]["z"] == "more" and all(g == got[0] for g in got), got


def leaning(mean, spread, planted=()):
    """Anna sings 60 places, each five times, about `mean` cents beside the note; one more place has the cents of planted"""
    rng = np.random.default_rng(6)
    what = [(50 + k % 20, k // 20, c) for k in range(60) for c in rng.normal(mean, spread, 5)] + [(80, 0, c) for c in planted]
    return [dict(who="Anna", song=s, a=20.0 * i, b=20.0 * i + 1, len=1.0, off=float(c), target=m, key=0) for i, (m, s, c) in enumerate(what)]


def test_a_singer_who_is_a_little_low_everywhere_has_no_special_spot():
    assert spots.by_luck(leaning(-25, 15), 20) > 2  # so many places are flat every time, just by luck
    assert spots.find(leaning(-25, 15)) == []
    assert [(q["target"], q["usual"]) for q in spots.find(leaning(-8, 15, (-45, -41, -49, -44, -46)))] == [(80, -45)]


def test_a_note_too_unclear_to_call_is_not_part_of_a_spot():
    def listed(*states, cents=(-45, -41, -58, -44, -46)):
        q = leaning(0, 12, cents[: len(states)])
        for u, s in zip(q[-len(states) :], states):
            u["state"] = s
        return [[t[2] for t in p["times"]] for p in spots.find(q)]

    assert listed(1, 1, 1, 1, 1) == [[-45, -41, -58, -44, -46]]
    assert listed(1, 1, 2, 1, 1) == [[-45, -41, -44, -46]]
    assert listed(1, 1, 2, 1) == [] and listed(2, 2, 2, 2) == []


def test_who_sits_a_song_out_is_not_in_its_starts_and_ends(monkeypatch):
    """that microphone still hears the others, and starts and ends with them"""
    R, rng, names = check.R24, np.random.default_rng(3), ["Anna", "Ben", "Cara"]
    sung = [x[: 14 * R] for x in choir({(2, p): (0.1, 0.05) for p in range(10)}, R)[:3]]
    bleed = 0.1 * (sung[0] + sung[1]) + rng.normal(0, 1e-4, 14 * R)

    def song(*X):
        V = [dict(pitch.readings(x, R, "voice"), share=None, curve=np.zeros(9)) for x in X]
        return dict(start=0.0, clean=(np.stack(X) * 32767).astype(np.int16), voices=V, melody=[], keys=[], guitar=[], bass=[], drums=None, clipped=[])

    def judge(*songs):
        src = SimpleNamespace(voices=[SimpleNamespace(name=n) for n in names], melody=[], keys=[], guitar=[], bass=[], single=[], drums=[])
        setup = SimpleNamespace(songs=[SimpleNamespace(title="Song", start=0.0, end=14.0, beats=4) for _ in songs])
        return check.judge(setup, src, songs)["together"]

    monkeypatch.setattr(check, "file_id", lambda t: t.name)
    monkeypatch.setattr(second, "check", lambda notes, *_: [(1, u["off"]) for u in notes])
    songs = [song(*sung), song(*sung[:2], 0.4 * sung[2]), song(*sung[:2], bleed)]
    count = lambda q: [len(q[k]["moments"]) for k in ("starts", "ends")]
    alone = [together.check(s["clean"].astype(np.float32) / 32767, R, names) for s in songs]
    assert min(count(alone[0])) >= 3 and min(count(alone[2])) >= 2
    got = judge(*songs)
    assert got[:2] == alone[:2]  # 8 dB softer is still singing
    assert len(got) == 3 and count(got[2]) == [0, 0] and got[2]["starts"]["usual"] is None
    assert judge(songs[2]) == alone[2:]  # one song: nothing to compare with


def onsets(seed, seconds=60):
    """the onset curve of a singer who starts most notes with the others, and some alone"""
    alone = np.random.default_rng(seed)
    x = alone.exponential(0.05, seconds * 200)
    for k in range(1, seconds * 2 - 1):  # every half second or so, the same for everybody
        t = int(100 * k + 60 * np.sin(k * k))
        x[t : t + 9] += np.hanning(9) * alone.uniform(0.3, 1)
    for t in alone.integers(0, len(x) - 9, seconds // 2):
        x[t : t + 9] += np.hanning(9)
    return x


def test_one_late_singer_does_not_make_another_one_early():
    def told(*curves):
        src = SimpleNamespace(voices=[SimpleNamespace(name=n) for n in ("Anna", "Ben", "Cara", "Dan")[: len(curves)]])
        got = check._voice_timing(src, [dict(voices=[dict(curve=c) for c in curves])])
        return [round(got[t.name]["ms"]) if t.name in got else None for t in src.voices]

    late = lambda c: np.roll(c, 10)  # 50 ms
    A, B, C = (onsets(k) for k in range(3))
    for curves, ms in (((A, B, C), [0, 0, 0]), ((late(A), B, C), [50, 0, 0]), ((A, late(B), C), [0, 50, 0]), ((A, B, late(C)), [0, 0, 50])):
        assert told(*curves) == pytest.approx(ms, abs=10), ms
    assert told(late(A), B) == [50, -50]  # of two, nobody can say who is right: each against the other
    assert told(late(A), B, C, np.zeros(len(A))) == [50, 0, 0, None]  # who sang with nobody gets no number
    start = np.arange(len(A)) < len(A) / 2
    assert told(A * start, B * start, late(C) * ~start, A * ~start) == [0, 0, 50, -50]  # two pairs who never sang together


def sung_by(monkeypatch, melody=(), **who):
    """{name: how many of its notes are marked}, the tuning and what said so. who: cents beside the key and how many notes, all in C, no keys or guitar"""
    def readings(name, cents, notes):
        k = pitch.KINDS["melody" if name in melody else "voice"]
        on = np.arange(int(200 / k["hop"])) * k["hop"]
        f = 440 * 2 ** ((np.array([60, 64, 67, 72])[on.astype(int) % 4] - 69 + cents / 100) / 12)
        good = ((on % 1 > 0.1) & (on < notes)).astype(float)
        return dict(kind="melody" if name in melody else "voice", first=0.0, s=good, q=good, e=-60 + 40 * good, f1=f, f2=f, share=None, curve=np.zeros(9))

    R = {n: readings(n, *q) for n, q in who.items()}
    of = lambda m: [SimpleNamespace(name=n) for n in who if (n in melody) == m]
    song = dict(start=0.0, clean=np.zeros((len(R), 9), np.int16), voices=[R[t.name] for t in of(False)], melody=[R[t.name] for t in of(True)],
                keys=[], guitar=[], bass=[], drums=None, clipped=[])
    monkeypatch.setattr(check, "file_id", lambda t: t.name)
    monkeypatch.setattr(second, "check", lambda notes, *_: [(1, u["off"]) for u in notes])
    monkeypatch.setattr(together, "check", lambda *_: None)
    src = SimpleNamespace(voices=of(False), melody=of(True), keys=[], guitar=[], bass=[], single=[], drums=[])
    found = check.judge(SimpleNamespace(songs=[SimpleNamespace(title="Song", start=0.0, end=200.0, beats=4)]), src, [song])
    N = found["voice_notes"] + found["melody_notes"]
    assert all(sum(u["who"] == n for u in N) == q[1] for n, q in who.items())
    return {n: sum(u["who"] == n and u["state"] == 1 for u in N) for n in who}, round(found["tuning"]), found["tuned_by"]


def test_one_singer_does_not_set_the_tuning_for_the_others(monkeypatch):
    sung = lambda **who: sung_by(monkeypatch, **who)
    for notes in (40, 28):  # Anna leads and sings most of the notes, all of them flat
        assert sung(Anna=(-42, 192), Ben=(0, notes), Cara=(0, notes)) == (dict(Anna=192, Ben=0, Cara=0), 0, "")
    assert sung(Anna=(-40, 192), Ben=(-36, 40), Cara=(-44, 40)) == (dict(Anna=0, Ben=0, Cara=0), -40, "voices")
    assert sung(Anna=(0, 192), Ben=(-38, 40), Cara=(-40, 40), Dan=(-42, 40)) == (dict(Anna=192, Ben=0, Cara=0, Dan=0), -40, "voices")
    # two of five are flat: that is no reason to move the line towards them
    assert sung(Anna=(0, 40), Ben=(0, 40), Cara=(0, 40), Dan=(-42, 190), Hanna=(-42, 190)) == (
        dict(Anna=0, Ben=0, Cara=0, Dan=190, Hanna=190), 0, "")
    # half of them here, half there: nobody can say who is right
    assert sung(Anna=(-42, 40), Ben=(-42, 40), Cara=(-42, 40), Dan=(0, 40), Hanna=(0, 40), Zoe=(0, 40))[1:] == (0, "")


def test_singers_who_sink_away_from_a_violin_do_not_get_the_violin_marked(monkeypatch):
    sung = lambda **who: sung_by(monkeypatch, melody=("Violin",), **who)
    choir = dict(Anna=(-40, 48), Ben=(-40, 48), Cara=(-40, 48))
    assert sung(**choir, Violin=(0, 48)) == (dict(Anna=48, Ben=48, Cara=48, Violin=0), 0, "")
    assert sung(**choir, Violin=(-32, 48)) == (dict(Anna=0, Ben=0, Cara=0, Violin=0), -40, "voices")  # they went down together
    assert sung(**choir, Violin=(0, 5))[1:] == (-40, "voices")  # a few notes say nothing


def test_the_drums_can_be_checked_alone(tmp_path):
    g, x = np.random.default_rng(1), np.zeros(46 * RATE)
    for b in range(74):  # 100 beats a minute
        demo.add(x, demo.drum("snare" if b % 2 else "kick", g), 1 + 0.6 * b)
        demo.add(x, demo.drum("hat", g), 1.3 + 0.6 * b)
    for f in ("rec", "rec report"):
        (tmp_path / f).mkdir()
    sf.write(tmp_path / "rec" / "Drums.wav", (0.4 * x).astype(np.float32), RATE, subtype="PCM_24")
    (tmp_path / "rec report" / "setup.txt").write_text("[tracks]\nDrums.wav = drums, Drums\n\n[songs]\n0:01-0:45 Song\n\n[stream]\n", encoding="utf-8")
    r = run(tmp_path / "rec", "--workers", 1, "--no-piano-model")
    assert r.returncode == 0, r.stderr
    found = json.loads((tmp_path / "rec report" / "results.json").read_text(encoding="utf-8"))
    assert found["songs"][0]["tempo"]["start"] == pytest.approx(100, abs=1)
    page = (tmp_path / "rec report" / "instruments.html").read_text(encoding="utf-8")
    assert re.search(r"\b(99|100|101)\b[^<]{0,40}beats", page) and "measured against" not in r.stdout + page  # no note was measured
