"""Kept work is used again only for the same sound."""

import json
import os

import numpy as np
import soundfile as sf
import soxr
from scipy.signal import correlate

from helpers import run, site
from trackcheck import audio, check, levels, setup_file


def tone(f, seconds=14, seed=0):
    n = int(48000 * seconds)
    return 0.1 * np.sin(2 * np.pi * f * np.arange(n) / 48000) + np.random.default_rng(seed).normal(0, 1e-3, n)


def setup(folder, text):
    (folder / "setup.txt").write_text(text, encoding="utf-8")
    return setup_file.load(folder / "setup.txt", folder)


def test_two_files_that_trade_names_are_read_again(tmp_path):
    """a mixer closes all its files in the same second, and they all have the same size"""
    a, b, spare = (tmp_path / f"{n}.wav" for n in ("Anna", "Ben", "spare"))
    for f, x in ((a, 220), (b, 330)):
        sf.write(f, tone(x), 48000, subtype="PCM_24")
        os.utime(f, (1e9, 1e9))
    ids = lambda: [check.file_id(t) for t in setup(tmp_path, "[tracks]\nAnna.wav = voice, Anna\nBen.wav = voice, Ben\n[songs]\n0:00-0:12 One\n").tracks]
    before, prints = ids(), [audio.fingerprint(f) for f in (a, b)]
    assert ids() == before
    a.rename(spare), b.rename(a), spare.rename(b)
    assert a.stat().st_size == b.stat().st_size and a.stat().st_mtime == b.stat().st_mtime
    assert [audio.fingerprint(f) for f in (b, a)] == prints
    assert not any(x in before for x in ids())


def test_a_mix_that_was_exported_again_is_measured_again(tmp_path):
    x, y = tone(220), tone(330, seed=1)
    sf.write(tmp_path / "A.wav", x, 48000, subtype="PCM_24")
    sf.write(tmp_path / "B.wav", y, 48000, subtype="PCM_24")
    s = setup(tmp_path, "[tracks]\nA.wav = voice, A\nB.wav = voice, B\n[songs]\n0:00-0:12 One\n")
    src = check.Sources(s)
    L, mix, out = check.measure_bleed(src), tmp_path / "mix.wav", []
    for when, gain in ((1e9, 0.2), (1e9 + 60, 2.0)):
        sf.write(mix, x + gain * y, 48000, subtype="PCM_16")
        os.utime(mix, (when, when))
        out.append((mix.stat().st_size, check.analyze_song(src, s.songs[0], L, tmp_path, mix, 0.0, False)["mix"]))
    assert out[0][0] == out[1][0]
    assert np.allclose(out[1][1], levels.bands(audio.read(mix, -check.PAD, 12 + check.PAD, check.R24)))


def test_a_corrected_channel_is_cut_again_for_the_site(demo, tmp_path):
    """one file with four channels, everybody one channel too far to the left at first; then a better mix"""
    tracks = demo[0] / "tracks"
    X = [sf.read(tracks / f"{n}.wav", stop=48000 * 30, dtype="float32")[0] for n in ("Piano", "Anna", "Ben", "Cara")]
    sf.write(tmp_path / "all.wav", np.stack(X, 1), 48000, subtype="PCM_24")
    conf, sounds, heard = tmp_path / "all report" / "setup.txt", [], []
    conf.parent.mkdir()
    for first, mix in ((1, 1.0), (2, 1.0), (2, 0.5)):
        sf.write(tmp_path / "mix.wav", (X[0] * mix + X[1] + X[2] + X[3]) / 4, 48000)
        lines = [f"channel {c} = voice, {n}" for c, n in enumerate(("Anna", "Ben", "Cara"), first)]
        lines.append(f"channel {4 if first == 1 else 1} = skip, Rest")
        conf.write_text("\n".join(["[tracks]", *lines, "[songs]", "0:00-0:29 One", "[stream]", str(tmp_path / "mix.wav")]), encoding="utf-8")
        r = run(tmp_path / "all.wav", "--no-piano-model")
        assert r.returncode == 0, r.stderr
        up, pages = site(tmp_path, conf.parent)
        state = json.loads((up.parent / "cache" / "state").read_text(encoding="utf-8"))
        names = {i: n for n, i in state["ids"].items()}
        sounds.append({names.get(t["who"], t["who"]): t["file"] for t in state["data"][0]["songs"][0]["tracks"]})
        x = audio.read(audio.as_wav(up / sounds[-1]["Ben"], tmp_path), 5, 25, 24000)  # Ben's page
        like = [np.abs(correlate(x, soxr.resample(y[240000:1200000], 48000, 24000), method="fft"))[len(x) - 2400 : len(x) + 2400].max() for y in X]
        heard.append(int(np.argmax(like / np.array([np.linalg.norm(y[240000:1200000]) for y in X]))))
    assert heard == [1, 2, 2]
    wrong, right, mixed = sounds
    assert set(wrong) == {"Anna", "Ben", "Cara", "everyone", "stream"}
    assert not set(wrong.values()) & {f for k, f in right.items() if k != "stream"}
    assert {k for k in right if right[k] != mixed[k]} == {"stream"}
    assert {f.name for f in (up / "a").iterdir()} == {"index.html", *(f.split("/")[1] for f in mixed.values())}
