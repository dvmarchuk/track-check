"""Which notes get a mark: short made-up singing through the whole check, where every note is known."""

import json

import numpy as np
import pytest
import soundfile as sf

from helpers import run

RATE = 48000
EVEN = (0, -3, -8, -12, -16, -20, -24)  # dB of the harmonics
# who, start, what is sung: (MIDI number, cents beside it, seconds). None: a short break
SUNG = {
    "half step up": ("Anna", 3, [(64, 28, 1.1), (65, -28, 1.0)]),
    "half step down": ("Anna", 6, [(72, -28, 0.8), (71, 28, 1.0)]),
    "again after a break": ("Anna", 9, [(64, 0, 0.9), None, (64, -50, 0.9)]),
    "bends and settles": ("Anna", 12, [(67, -60, 0.6), (67, 0, 1.0)]),
    "off all the way": ("Anna", 15, [(67, -50, 1.5)]),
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
    X = {w: 0.0003 * rng.normal(size=20 * RATE) for w in ("Anna", "Hanna", "Piano")}
    for who, at, pieces in SUNG.values():
        x = sing(pieces)
        X[who][at * RATE : at * RATE + len(x)] += x
        for m in (48, 52, 55):
            t = np.arange(len(x)) / RATE
            X["Piano"][at * RATE : at * RATE + len(x)] += 0.03 * np.exp(-t) * sum(np.sin(2 * np.pi * h * 440 * 2 ** ((m - 69) / 12) * t) / h**2 for h in (1, 2, 3, 4))
    (d / "rec").mkdir()
    (d / "rec report").mkdir()
    for w, x in X.items():
        sf.write(d / "rec" / f"{w}.wav", x.astype(np.float32), RATE, subtype="PCM_24")
    tracks = "Anna.wav = voice, Anna\nHanna.wav = voice, Hanna\nPiano.wav = keys, Piano\n"
    (d / "rec report" / "setup.txt").write_text(f"[tracks]\n{tracks}\n[songs]\n0:02-0:19 Song\n\n[stream]\n", encoding="utf-8")
    r = run(d / "rec", "--workers", 1, "--no-piano-model")
    assert r.returncode == 0, r.stderr
    N = [u for u in json.loads((d / "rec report" / "results.json").read_text(encoding="utf-8"))["voice_notes"] if u["len"] >= 0.5]
    return {k: [u for u in N if u["who"] == who and at - 0.3 < u["a"] < at + 2.5] for k, (who, at, _) in SUNG.items()}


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


def test_planted_off_notes_are_marked_and_no_good_one(demo):
    _, truth, found = demo
    shared = lambda u, p: u["who"] == p["who"] and min(u["b"], p["b"]) - max(u["a"], p["a"]) > 0.4 * (p["b"] - p["a"])
    state = lambda p: next((u["state"] for u in found["voice_notes"] + found["melody_notes"] if shared(u, p)), None)
    off = [state(p) for p in truth["pitch"] if abs(p["off"]) >= 40]
    good = [state(p) for p in truth["pitch"] if abs(p["off"]) < 40]
    assert len(off) == 28 and off.count(1) >= 27
    assert len(good) == 245 and good.count(1) == 0
