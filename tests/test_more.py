"""The smaller checks on made-up notes, voices and words. Takes about half a minute."""

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf
import soxr
from scipy import signal

sys.path.insert(0, str(Path(__file__).parent.parent))

from trackcheck import answers, fair, intune, meant, one_step, overtime, parts, permission, practice, practice_page, recording, second, setup_file, spots, together, website_page, words  # noqa: E402
from trackcheck.demo import RATE, VOWELS, sing  # noqa: E402
from trackcheck.pitch import nsdf  # noqa: E402


def singer(who, n, miss, rng, song=0, low=None):
    """n held notes in phrases of four; each phrase has its own luck. low: another miss rate for the low notes"""
    out, t = [], 0.0
    for i in range(n):
        if i % 4 == 0:
            t += 2.0
            luck = rng.beta(2, 2 / max(miss, 0.01) - 2) if miss else 0
        target = int(rng.integers(50, 70))
        p = luck if low is None else (low if target < 55 else miss)
        off = float(rng.choice([-1, 1]) * rng.uniform(40, 60) if rng.random() < p else np.clip(rng.normal(0, 12), -34, 34))
        out.append(dict(who=who, song=song, a=t, b=t + 0.7, len=0.7, off=off, target=target, key=0))
        t += 0.8
    return out


def test_equal_singers_are_not_ranked():
    wrong = 0
    for seed in range(40):
        rng = np.random.default_rng(seed)
        wrong += bool(fair.stand_apart([u for w in "ABCDEF" for u in singer(w, 200, 0.1, rng)], 300))
    assert wrong <= 6  # 1 in 20 is what the limit allows


def test_a_singer_who_stands_out_is_found():
    found = 0
    for seed in range(10):
        rng = np.random.default_rng(seed)
        q = [u for w in "ABCDE" for u in singer(w, 200, 0.1, rng)] + singer("F", 200, 0.32, rng)
        found += fair.stand_apart(q, 600).get("F") == "more"
    assert found >= 9


def test_range_holds_the_true_share():
    held = 0
    for seed in range(200):
        s = fair.share(singer("A", 200, 0.1, np.random.default_rng(seed)))
        held += s["low"] <= 10 <= s["high"]
    assert held >= 184
    few = fair.share(singer("A", 30, 0.1, np.random.default_rng(1)))
    assert few["percent"] is None and few["n"] == 30
    none = fair.share(singer("A", 200, 0, np.random.default_rng(1)))
    assert none["percent"] == 0 and none["high"] > 0


def team(n, miss, rng, **other):
    return [u for w in "ABCDEF" for u in singer(w, n, other.get(w, miss), rng)]


def test_changes():
    wrong = 0
    for seed in range(40):
        rng = np.random.default_rng(seed)
        wrong += bool(fair.changes(team(200, 0.08, rng), team(200, 0.08, rng), 600))
    assert wrong <= 6  # a whole team of six, not each person, is wrong 1 time in 20
    rng = np.random.default_rng(2)
    assert fair.changes(team(250, 0.05, rng, B=0.3), team(250, 0.05, rng, E=0.3), 4000) == {"B": "less", "E": "more"}


def test_a_second_check_counts():
    rng = np.random.default_rng(6)
    q = [dict(u, state=0) for u in singer("A", 100, 0.5, rng)]
    assert fair.share(q)["k"] == 0
    q[3]["state"], q[7]["state"] = 1, 2
    assert fair.share(q)["k"] == 1 and fair.share(q)["n"] == 99


def test_far_notes():
    far = dict(who="A", a=10.0, b=10.8, target=60, off=78.0)
    other = lambda who, pitch, off=0: dict(who=who, a=9.9, b=10.9, target=pitch, off=off)
    assert meant.check(dict(far, off=50.0), []) == "near"
    assert meant.check(far, [other("B", 48), other("A", 61)]) == "missed"  # B has the target an octave lower
    assert meant.check(far, [other("B", 48), other("C", 73)]) == "meant"  # C sings the very note
    assert meant.check(far, [other("B", 48)], [[10.1, 11.0, 49]]) == "meant"  # the keys have it
    assert meant.check(far, [other("B", 48)], [[11.5, 12.0, 49]]) == "missed"  # too late to matter
    assert meant.check(far, [other("B", 55)]) == "alone"
    assert meant.check(far, [other("B", 48), other("C", 72, 52)]) == "missed"  # C is off as well, on the way to the same note


def test_low_notes():
    rng = np.random.default_rng(4)
    day = lambda low: [u for w in "ABCDEF" for u in singer(w, 120, 0.06, rng, low=low)]
    got = fair.low_and_high([day(0.25), day(0.25)])
    assert got["real"] and got["low"] > 2 * got["high"] and got["worse"][0] >= 10 and got["times"][1] > 1
    even = sum(fair.low_and_high([day(0.06), day(0.06)], 300)["real"] for _ in range(20))
    assert even <= 1


def test_hard_song():
    rng = np.random.default_rng(3)
    q = singer("A", 80, 0.06, rng) + singer("A", 80, 0.06, rng, 1) + singer("A", 80, 0.45, rng, 2)
    assert fair.hard_songs(q, looks=12) == [2]


def test_same_spot_every_time():
    rng = np.random.default_rng(5)
    q = singer("A", 200, 0.1, rng)
    for k, off in enumerate((-38, -31, -44, -29, -40)):  # the same step down into the same note, five times
        t = 1000 + 20 * k
        q.append(dict(who="A", song=0, a=t, b=t + 0.6, len=0.6, off=3.0, target=50, key=0))
        q.append(dict(who="A", song=0, a=t + 0.7, b=t + 1.5, len=0.8, off=float(off), target=45, key=0))
    got = spots.find(q)
    assert [(s["target"], s["step"], s["usual"], len(s["times"])) for s in got] == [(45, -5, -38, 5)]
    assert spots.by_luck(q, 50) < 0.5
    assert not spots.find(singer("B", 300, 0.1, rng))


def choir(shift, rate=RATE, seed=0):
    """four singers, ten phrases of three notes; shift[singer][phrase] = (start, end) moved by so many seconds"""
    rng = np.random.default_rng(seed)
    out = []
    for j, root in enumerate((48, 55, 60, 64)):
        x = rng.normal(0, 1e-4, int(44 * rate))
        for p in range(10):
            s, e = shift.get((j, p), (0, 0))
            a, b = 1 + 4.2 * p + s, 1 + 4.2 * p + 2.4 + e
            cut = np.linspace(a, b, 4)
            for m, u, v in zip((root, root + 2, root), cut, cut[1:]):
                y = sing(m, v - u, rng, VOWELS[j % 3])
                i = int(u * rate)
                x[i : i + len(y)] += y[: len(x) - i] * 0.3
        out.append(x)
    return out


def test_starts_and_ends():
    names = ["A", "B", "C", "D"]
    even = together.check(choir({}), RATE, names, start=100.0)
    assert len(even["starts"]["moments"]) == len(even["ends"]["moments"]) == 10
    assert even["starts"]["usual"] <= 40 and even["ends"]["usual"] <= 60 and even["ends"]["loose"] == 0
    assert 100.9 < even["starts"]["moments"][0]["t"] < 101.2
    got = together.check(choir({(1, 3): (0, -0.3), (2, 6): (0.25, 0), **{(3, p): (0.1, 0) for p in range(10)}}), RATE, names)
    m = got["ends"]["moments"][3]
    assert m["who"][0][0] == "B" and 230 <= m["spread"] <= 370
    m = got["starts"]["moments"][6]
    assert m["who"][-1][0] == "C" and 190 <= m["spread"] <= 310
    assert 70 <= got["starts"]["people"]["D"][0] <= 130 and abs(got["starts"]["people"]["A"][0]) <= 30


def plain(g, miss, n=200):
    """random notes of one singer; miss(note, song) is the chance of being off"""
    T, S = g.integers(55, 68, n), np.repeat(np.arange(4), n // 4)
    return T, S, g.random(n) < np.array([miss(t, s) for t, s in zip(T, S)])


def test_luck_is_rarely_called_a_pattern():
    g, said = np.random.default_rng(1), np.zeros(2)
    for _ in range(300):
        T, _, off = plain(g, lambda t, s: 0.1)
        parts = fair.range_parts(T, off)
        flat = g.binomial(off.sum(), 0.5)
        said += [fair.weak_part(parts) is not None, fair.side(flat, off.sum() - flat) is not None]
    assert (said / 300 < 0.08).all(), said / 300


def test_a_real_pattern_is_found():
    g, low = np.random.default_rng(2), 0
    for _ in range(100):
        T, _, off = plain(g, lambda t, s: 0.3 if t < 59 else 0.05)
        low += fair.weak_part(fair.range_parts(T, off)) == "low"
    assert low > 85
    assert fair.side(20, 4) == "flat" and fair.side(4, 20) == "sharp" and fair.side(2, 1) is None


def test_the_parts_of_a_range():
    T = [60] * 20 + [62] * 20 + [64] * 5 + [65] * 20
    parts = fair.range_parts(T, [True] * 20 + [False] * 45)
    assert [p[2] for p in parts] == [20, 20, 25] or [p[2] for p in parts] == [20, 25, 20]
    assert parts[0] == (60, 60, 20, 20) and sum(p[3] for p in parts) == 20
    assert fair.range_parts([60] * 40 + [62] * 40, [False] * 80) is None


def sung_at(cents, seconds=1.0, slide=0.0):
    """one note near C4 as second.look wants it: 0.1 seconds before and after. slide: cents it moves while it lasts"""
    t = np.arange(int((seconds + 0.2) * RATE)) / RATE
    c = cents + slide * (t / t[-1] - 0.5) + 15 * np.sin(2 * np.pi * 5.5 * t)
    p = 2 * np.pi * np.cumsum(440 * 2 ** ((60 - 69) / 12 + c / 1200)) / RATE
    return sum(np.sin(k * p) / k**1.3 for k in range(1, 9)) * 0.2 + np.random.default_rng(0).normal(0, 1e-3, len(t))


def test_second_look():
    def state(off, heard, slide=0.0, other=None):
        x = sung_at(heard, slide=slide)
        return second.verdict(off, second.look(x, x if other is None else other, RATE, 1.0, 60))[0]

    for off in (-80, -45, 45, 80):
        assert state(off, off) == second.IS_OFF
    assert state(40, 5) == second.FINE  # the first check was wrong
    assert state(45, 45, other=sung_at(-10)) == second.UNCLEAR  # the readings don't agree
    assert state(45, 45, slide=250) == second.UNCLEAR  # a slide
    assert state(36, 36) == second.UNCLEAR and state(39, 39) == second.IS_OFF  # right at the limit
    dip = lambda *v: np.repeat(np.array(v, float), 20)
    assert second.verdict(45, [dip(45, 45, 45)] * 3)[0] == second.IS_OFF and second.verdict(45, [dip(20, 45, 45)] * 3)[0] == second.UNCLEAR
    assert state(45, 45, other=np.zeros(len(sung_at(0)))) == second.IS_OFF  # one couldn't be read, two agree
    assert second.verdict(45, [None, None, None])[0] == second.UNCLEAR


SHEET = """Morning light is on the water
every river finds the sea
Sing it over sing it louder
all the world is glad with me
Evening comes and stars are burning
we will wait until the day"""
SUNG = (0, 1, 2, 3, 4, 5, 2, 3, 2, 3)  # the third line is where the chorus starts


def readings(rng, wrong):
    """what a machine writes down for three singers: some words misheard, some lost, one sentence made up"""
    rows, t, truth = [r.split() for r in SHEET.splitlines()], 5.0, []
    for r in SUNG:
        for w in rows[r]:
            truth.append((w, t))
            t += 0.5
        t += 1.5
    out = {}
    for w in "ABC":
        q = []
        for x, at in truth:
            z = rng.random()
            if z < wrong / 2:
                continue
            q.append([x[::-1] + "x" if z < wrong else x, at + rng.normal(0, 0.06), at + 0.45, 0.8])
        out[w] = q
    out["C"] += [["Subtitles", t + 20, t + 21, 0.5], ["by", t + 21, t + 21.5, 0.5]]
    return out, truth


def test_words_from_a_song_sheet():
    rng = np.random.default_rng(8)
    heard, truth = readings(rng, 0.2)
    singing = {w: (lambda a, b: a < truth[-1][1] + 1) for w in heard}
    got = words.fit(SHEET, heard, singing)
    assert [words.plain(w["word"]) for w in got] == [words.plain(w) for w, _ in truth]
    assert max(abs(g["start"] - t) for g, (_, t) in zip(got, truth)) < 0.6
    assert [x[2] for x in words.lines(got)] == [SHEET.splitlines()[r] for r in SUNG]
    alone = words.agree(heard, singing)  # without the sheet: most words, none of the made-up ones
    texts = [words.plain(w["word"]) for w in alone]
    assert sum(words.plain(w) in texts for w, _ in truth) >= 0.9 * len(truth) and "subtitles" not in texts
    note = words.on_notes(got, [dict(a=truth[4][1] + 0.05, b=truth[4][1] + 0.4)])
    assert note[0]["word"] == truth[4][0]


def test_active():
    x = np.zeros(4 * RATE)
    x[RATE : 2 * RATE] = np.sin(np.arange(RATE) * 0.05) * 0.3
    f = words.active(x + np.random.default_rng(0).normal(0, 1e-4, len(x)), 10.0, RATE)
    assert f(11.1, 11.8) and not f(12.5, 13.5)


def heard(x, rate, near):
    f, q = nsdf(x, rate, 0.01, 0.05, 0.05, int(len(x) / rate / 0.01) - 10, near * 0.6, near * 1.8)
    return 1200 * np.log2(np.median(f[q > 0.6]) / near)


def test_an_off_note_comes_back_in_tune():
    rng = np.random.default_rng(9)
    hz = lambda m: 440 * 2 ** ((m - 69) / 12)
    for off in (-60, 45, 90):
        x = np.concatenate([sing(57, 0.8, rng, VOWELS[0]), sing(60 + off / 100, 1.0, rng, VOWELS[0]), sing(57, 0.8, rng, VOWELS[0])]).astype(np.float32)
        y = intune.phrase(x, RATE, 50.0, [dict(a=50.85, b=51.75, off=off, target=60)])
        a, b = int(1.0 * RATE), int(1.6 * RATE)
        assert abs(heard(x[a:b], RATE, hz(60)) - off) < 12 and abs(heard(y[a:b], RATE, hz(60))) < 12
        assert len(x) == len(y) and np.array_equal(x[: int(0.55 * RATE)], y[: int(0.55 * RATE)])  # the notes around it stay as sung
        assert 0.7 < np.std(y[a:b]) / np.std(x[a:b]) < 1.4


def test_practice_mixes():
    T = [x.astype(np.float32) for x in choir({})[:3]]
    roles = ["voice", "voice", "keys"]
    g = practice.gains(T, roles, RATE)
    part = lambda y, x: np.dot(y, x) / np.dot(x, x) * np.std(x) / np.std(y)  # how much of x is in y
    full, off, top = (practice.mix(T, roles, RATE, g=g, **k) for k in ({}, dict(without=1), dict(top=1)))
    assert part(full, T[1]) > 0.4 and abs(part(off, T[1])) < 0.1 and part(top, T[1]) > part(full, T[1]) + 0.2
    assert max(np.abs(y).max() for y in (full, off, top)) <= 0.89
    silent = practice.mix([np.zeros_like(T[0]), T[1]], ["voice", "voice"], RATE)
    assert np.isfinite(silent).all()


def take(offs, seed=1):
    """two lines of four notes each, sung `offs` cents away, and the notes as track-check would list them"""
    rng, notes, x = np.random.default_rng(seed), [], [np.zeros(RATE // 2)]
    for i, (m, off) in enumerate(zip((57, 59, 60, 57, 60, 62, 64, 60), offs)):
        a = sum(len(q) for q in x) / RATE
        x.append(sing(m + off / 100, 0.8, rng, VOWELS[0]))
        notes.append(dict(who="A", song=0, a=a + 0.05, b=a + 0.75, len=0.7, target=m, off=float(off), key=0))
        x.append(np.zeros(int((1.6 if i == 3 else 0.1) * RATE)))
    x = np.concatenate(x + [np.zeros(RATE)])
    return soxr.resample(x + np.random.default_rng(0).normal(0, 1e-4, len(x)), RATE, 24000).astype(np.float32), notes


def test_practice_page():
    x, notes = take((0, 50, 0, 0, 0, 0, 0, 0))
    other = [dict(u, who="Somebody else") for u in notes]
    d = practice_page.song("Song </script> one", "A", x, 100.0, [dict(u, a=u["a"] + 100, b=u["b"] + 100) for u in notes + other])
    assert [len(l["notes"]) for l in d["lines"]] == [4, 4] and [n[4] for n in d["lines"][0]["notes"]] == [0, 1, 0, 0]
    assert "good" in d["lines"][0] and "good" not in d["lines"][1] and "others" not in d["lines"][0]
    unclear = practice_page.song("x", "A", x, 0.0, [dict(u, state=2 if abs(u["off"]) > 35 else 0) for u in notes])
    assert [n[4] for n in unclear["lines"][0]["notes"]] == [0, 2, 0, 0] and "good" not in unclear["lines"][0]
    html = practice_page.page(d)
    assert "Somebody else" not in html and "one</h1>" in html and "Song </script>" not in html


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_the_page_hears_like_track_check(tmp_path):
    js = practice_page.HTML
    js = js[js.index("/* ---- hearing") : js.index("/* ---- the chart")]
    x, notes = take((0, 45, -60, 10, 0, 0, 0, 0))
    line = [[u["a"], u["b"], u["target"], u["off"], 0, ""] for u in notes[:4]]
    x = x[: int(4.4 * 24000)]
    takes = dict(same=x, late=np.concatenate([np.zeros(12000, np.float32), x]), silence=x * 0, low=intune.shift(x, 24000, np.full(len(x) // 120 + 1, -200.0), 240))
    for k, v in takes.items():
        (tmp_path / k).write_bytes(v.astype("<f4").tobytes())
    run = f"""const S={{tuning:0}},fs=require('fs');{js}
    const N={json.dumps(line)},o={{}};for(const k of {json.dumps(list(takes))}){{const b=fs.readFileSync({json.dumps(str(tmp_path))}+'/'+k);
    o[k]=compare(N,curve(new Float32Array(b.buffer.slice(b.byteOffset,b.byteOffset+b.length)),24000))}}console.log(JSON.stringify(o))"""
    (tmp_path / "run.cjs").write_text(run, encoding="utf-8")
    got = json.loads(subprocess.run(["node", str(tmp_path / "run.cjs")], capture_output=True, text=True, check=True).stdout)
    for k in ("same", "late"):
        assert all(abs(a - b) < 15 for a, b in zip(got[k]["off"], (0, 45, -60, 10)))
    assert got["low"].get("wrongKey") == -2 and got["silence"]["heard"] is False


def test_russian():
    here = Path(practice_page.__file__).parent
    seen = set()
    for line in (here / "russian.txt").read_text(encoding="utf-8").strip().split("\n"):
        english, _, russian = line.partition(" = ")
        assert english not in seen and re.search("[А-Яа-я$]", russian), line
        seen.add(english)
        places = len(re.findall(r"#|\*|@[tcdwn]", english))
        assert all(0 < int(k) <= places for k in re.findall(r"\$(\d)", russian)), line
        assert sorted(re.findall(r"\{\d\}", english)) == sorted(re.findall(r"\{\d\}", russian)), line
    script = website_page.russian()
    assert script.count("</script>") == 1 and "LIST" not in script


def test_one_minute_before_the_service(tmp_path):
    rng = np.random.default_rng(3)
    t = np.arange(70 * 8000) / 8000  # longer than one block, so a fault can lie across the edge
    wave = {k: 0.3 * np.sin(2 * np.pi * f * t) * (0.6 + 0.4 * np.sin(t * f / 90)) + rng.normal(0, 1e-3, len(t)) for k, f in
            dict(Ann=220, Ben=147, Cleo=262, Dan=131, Eve=330, Piano=196).items()}  # fmt: skip

    def run(**new):
        for p in tmp_path.iterdir():
            p.unlink()
        for k, x in {**wave, **new}.items():
            if x is not None:
                sf.write(tmp_path / f"{k.replace('_', ' ')}.wav", x, 8000, subtype="PCM_24")
        facts, notes = recording.check(setup_file.find_tracks(tmp_path), list(wave))
        return {(n["name"], n["bad"]): n["text"] for n in notes}, recording.text(facts, notes)

    assert run()[0] == {} and "Fine: Ann (10 dB" in run()[1]
    cut = wave["Dan"].copy()
    cut[480002:480200] = 0  # starts two samples into the second block
    edge = wave["Eve"].copy()
    edge[479970:480100] = 0
    got, text = run(Ann=wave["Ann"] * 1e-4, Ben=np.clip(wave["Ben"] * 6, -1, 1), Cleo=wave["Piano"] * 0.5, Dan=cut, Eve=edge, Track_7=wave["Ann"])
    assert "nothing" in got["Ann", True] and "too loud" in got["Ben", True] and "same sound as Cleo" in got["Piano", True]
    assert "cuts out at 1:00" in got["Dan", True] and "cuts out at 0:59" in got["Eve", True] and len(got) == 6
    assert text.index("Fix this now") < text.index("Look at this") and "Fine" not in text
    pads = wave["Dan"] * (np.arange(len(t)) % 4000 < 1500)  # an electronic kit: nothing at all between the hits
    got, _ = run(Dan=pads)
    assert list(got) == [("Dan", False)] and "electronic" in got["Dan", False]
    got, _ = run(Ann=None, Ben=wave["Ben"][:-24000])
    assert "missing" in got["Ann", False] and "3 seconds" in got["Ben", True] and len(got) == 2


def part(who, tune, rng, shift=0, late=0.0, step=1.0, start=0.0):
    """one singer on a tune: [(note, seconds)], with a little honest spread"""
    t, out = start + late, []
    for k, sec in tune:
        out.append(dict(who=who, song=0, part="voices", a=t, b=t + 0.8 * sec * step, len=0.8 * sec * step, target=k + shift, off=float(rng.normal(0, 12)), state=0))
        t += sec * step
    return out


def melody(seed, n=90):
    rng = np.random.default_rng(seed)
    return [(int(k), float(s)) for k, s in zip(rng.choice([60, 62, 64, 65, 67, 69, 71], n), rng.choice([0.75, 1.0, 1.5], n))]


def test_parts_are_read_from_the_singing():
    rng = np.random.default_rng(5)
    tune = [(k, 1.0) for k, _ in melody(5, 60)]
    third = {60: 57, 62: 59, 64: 60, 65: 62, 67: 64, 69: 65, 71: 67}
    notes = part("Ann", tune, rng) + part("Ben", tune, rng, -12, 0.05) + part("Cleo", tune, rng, 0, 0.1)
    notes += part("Dan", [(third[k], s) for k, s in tune], rng)
    assert parts.groups(notes) == [["Ann", "Ben", "Cleo"], ["Dan"]] and parts.strays(notes) == []
    height = parts.heights(notes, ["Ann", "Ben"])
    assert height["Ann"] - height["Ben"] == 12
    notes[20]["target"] += 1  # Ann, in tune and alone on the wrong note
    notes[60 + 40]["off"] = -60.0  # Ben, out of tune: not this check's business
    notes[120 + 50]["target"] += 4  # Cleo takes a harmony note
    got = parts.strays(notes)
    assert [(g["alone"], g["notes"], g["a"]) for g in got] == [("Ann", [["Ann"], ["Ben", "Cleo"]], 20.0)]
    assert got[0]["keys"][0] - got[0]["keys"][1] == 1


def test_the_same_song_at_another_service():
    rng, tune = np.random.default_rng(3), melody(3)
    long = sum(s for _, s in tune)
    one, two = part("Ann", tune, rng), part("Ann", tune, rng, 2, step=1.15, start=500.0)  # a whole step higher and slower
    spans = (0, long), (495, 500 + 1.15 * long)
    one[10]["state"] = one[40]["state"] = two[10]["state"] = 1
    one[10]["off"], two[10]["off"], one[40]["off"] = -50, -44, 60
    f = overtime.same_song(one, spans[0], "First song", two, spans[1], "Another name")
    assert f and f["moved"] == 2
    for u, v in zip(one[5:-5], two[5:-5]):
        assert abs(overtime.other_time(f["points"], u["a"]) - (v["a"] - 495)) < 0.8
    m = overtime.both_times(one, 0, two, 495, f)
    assert m["same"] >= 0.95 * m["of"] >= 75 and [(r[1], r[3]) for r in m["again"]] == [(-50, -44)]
    for seed in range(20, 26):  # other songs, in the same key and with the same note lengths
        other = part("Ann", melody(seed), rng)
        assert overtime.same_song(one, spans[0], "Song 1", other, (0, other[-1]["b"]), "Song 1") is None
    assert overtime.same_title("O Come (first try)", "o  come!") and not overtime.same_title("Song 1", "Song 1")


def service():
    """a site with one service, two people and one song, as website.write has it"""
    dots = lambda *off: [[float(k), o, "C", 1.0, int(abs(o) >= 35), 60] for k, o in enumerate(off)]
    track = lambda who, d: dict(id=f"s/1-{who}", who=who, sec=60.0, dots=d, held=len(d), marks=[q[:4] for q in d if q[4] == 1], again=[[1.0, 3.0]])
    song = dict(id="s/1", title="First | song", tracks=[track("p1", dots(0, -50, 4, -60)), track("p2", dots(0, 3, 40, 2))])
    fair_ = dict(people=dict(p1=dict(n=4, k=2, lo=1, hi=90), p2=dict(n=4, k=1, lo=1, hi=90)))
    return [dict(id="s", label="Sunday, January 6", songs=[song], fair=fair_)], {"Ann": "p1", "Ben": "p2"}


def test_answers_that_people_send(tmp_path):
    data, ids = service()
    head, mark = "Sunday, January 6 | Ann | ", "Sunday, January 6 | Ann | 1 First / song | 0:01.0 | this mark is wrong"
    text = f"Hi! Here it is:\n{head}could hear themselves: a little\n{mark} | taken away\n"
    assert answers.paste(tmp_path, data, ids, text) == 2 and answers.paste(tmp_path, data, ids, text) == 0  # twice is once
    said = []
    answers.put(tmp_path, data, ids, said.append)
    t = data[0]["songs"][0]["tracks"][0]
    assert said == [] and data[0]["heard"] == {"p1": "some"}
    assert [w["state"] for w in t["wrong"]] == ["open"] and len(t["marks"]) == 2  # a message can't decide, only the leader
    answers.settle(tmp_path, t["wrong"][0]["id"], keep=False)
    data, _ = service()
    answers.put(tmp_path, data, ids, said.append)
    t = data[0]["songs"][0]["tracks"][0]
    assert said == [] and t["dots"][1][4] == 2 and t["held"] == 3 and [m[0] for m in t["marks"]] == [3.0] and t["again"] == []
    assert data[0]["fair"]["people"]["p1"]["k"] == 1 and data[0]["songs"][0]["tracks"][1]["held"] == 4
    answers.settle(tmp_path, t["wrong"][0]["id"], keep=True)
    data, _ = service()
    answers.put(tmp_path, data, ids, said.append)
    assert len(data[0]["songs"][0]["tracks"][0]["marks"]) == 2
    for bad in ("hello", mark.replace("Ann", "Zoe"), mark.replace("0:01.0", "0:02.0"), mark.replace("January 6", "May 1"), head + "was great"):
        with pytest.raises(ValueError):
            answers.paste(tmp_path, data, ids, bad)


def test_nothing_is_deleted_by_itself(tmp_path):
    from datetime import date, timedelta

    from trackcheck import website

    for n in (1, 2):
        (tmp_path / f"r{n}").mkdir()
        (tmp_path / f"r{n}" / "results.json").write_text("{}")
    s = website.Site(tmp_path / "site")
    s.add(tmp_path / "r1", "One")
    s.add(tmp_path / "r2", "Two")
    s.added["One"] = date.today() - timedelta(85)
    s.save()
    s = website.Site(s.folder)
    assert s.days is None and s.due(date.today() + timedelta(9999)) == ([], [])  # off unless asked for
    s.conf.write_text(s.conf.read_text().replace("\n[site]\n", "\n[site]\ndelete after = 90 days\n", 1))
    s = website.Site(s.folder)
    now, soon = s.due()
    assert s.days == 90 and now == [] and [a for a, _ in soon] == ["One"]
    assert [a for a, _ in s.due(date.today() + timedelta(5))[0]] == ["One"]
    s.add(tmp_path / "r1", "First")  # another name doesn't start the days again
    assert s.added["First"] == date.today() - timedelta(85)
    s.take_off(["First"])
    s.save()
    assert [a for a, _ in website.Site(s.folder).services] == ["Two"] and (tmp_path / "r1" / "results.json").exists()


def test_a_site_needs_a_folder_of_its_own(tmp_path):
    from trackcheck import website

    for name in ("results.json", "upload", "cache"):
        home = tmp_path / f"with {name}"
        (home / name).mkdir(parents=True)
        with pytest.raises(SystemExit, match="folder of its own"):
            website.Site(home)
        assert [p.name for p in home.iterdir()] == [name]


def test_the_text_to_ask_people(tmp_path):
    for days in (None, 90):
        files = permission.write(tmp_path, "Our {recordings}", days)
        assert len(files) == 2
        for f in files:
            text = f.read_text(encoding="utf-8")
            assert "Our {recordings}" in text and ("90" in text) == bool(days) and "{where}" not in text and "{until}" not in text


def test_names_come_from_the_service_before(tmp_path):
    T = lambda *names: [setup_file.Track(Path(n), None, setup_file.guess_role(setup_file.pretty(Path(n).stem)), setup_file.pretty(Path(n).stem), n) for n in names]
    (tmp_path / "setup.txt").write_text(
        setup_file.HEAD + "\n[tracks]\n01 Vox A_20300106.wav = voice, Ann\n02 Vox B_20300106.wav = voice, Ben\n03 Mic.wav = voice, Cleo\n"
        "04 Mic.wav = voice, Dan\n05 Key = Left.wav = keys, Piano\n\n[songs]\n0:10-3:00 Song = one\n", encoding="utf-8")
    old = one_step.remembered(tmp_path / "setup.txt")
    assert len(old) == 5 and old["05 Key = Left.wav"] == ("keys", "Piano")
    now = T("02 Vox A_20300113.wav", "03 Vox B_20300113.wav", "03 Mic.wav", "05 Mic.wav", "09 Flute.wav")
    new = one_step.carry(now, old)
    # two files called Mic can't be told apart by name, so only the one with the very same file name is known
    assert [t.name for t in now] == ["Ann", "Ben", "Cleo", "Mic", "Flute"] and new == ["05 Mic.wav", "09 Flute.wav"]


def test_several_takes_are_not_read_as_one_recording():
    T = lambda *names: [setup_file.Track(Path(n), None, "voice", n, n) for n in names]
    for name in ("{}_Ch{}_Start_060130_{}.wav", "{} 000{} [2030-01-06 {}00].aif"):
        two = [name.format(who, k, at) for k, who in enumerate(("Ann", "Ben", "Bass"), 1) for at in ("1003", "1021")]
        with pytest.raises(SystemExit, match="are 2 takes"):
            setup_file.one_take(T(*two))
        one = T(*two[::2])
        assert setup_file.one_take(one) == one
    for fine in (["Track0001.wav", "Track0002.wav", "Mic0001.wav", "Mic0002.wav"], ["01 Vox 1.wav", "02 Vox 2.wav", "03 Key 1.wav", "04 Key 2.wav"], ["Ann.wav", "Ben.wav"]):
        setup_file.one_take(T(*fine))


def test_tracks_come_from_another_drive(tmp_path, monkeypatch):
    usb, keep = tmp_path / "usb", tmp_path / "keep"
    usb.mkdir()
    for n in ("Ann.wav", "Ben.wav"):
        sf.write(usb / n, np.zeros(4800), 48000)
    (usb / "notes.docx").write_text("x")
    said = []
    assert one_step.bring(usb, keep, "Sunday, January 6", said.append) == usb and "already" in said[0]
    monkeypatch.setattr(one_step, "_same_drive", lambda a, b: False)
    to = one_step.bring(usb, keep, "Sunday: 1/6", said.append)
    assert sorted(p.name for p in to.iterdir()) == ["Ann.wav", "Ben.wav"] and to.parent == keep and sorted(p.name for p in usb.iterdir())[0] == "Ann.wav"
    (to / "Ben.wav").unlink()
    (to / "Ben.wav.part").write_bytes(b"half")  # a copy that broke off is made again, the other one isn't
    said.clear()
    one_step.bring(usb, keep, "Sunday: 1/6", said.append)
    assert [q for q in said if "Copying" in q] == ["  Copying 1 of 1: Ben.wav"] and one_step._same(usb / "Ben.wav", to / "Ben.wav")
    # the evening service has the same file names and the same length: the morning's tracks are not written over
    sf.write(usb / "Ben.wav", np.full(4800, 0.1), 48000)
    was = (to / "Ben.wav").read_bytes()
    with pytest.raises(SystemExit, match="Another recording"):
        one_step.bring(usb, keep, "Sunday: 1/6", said.append)
    assert (to / "Ben.wav").read_bytes() == was
    assert one_step.bring(usb, keep, "06.01.2030", said.append).name == "06.01.2030"


def test_parts_are_only_for_the_leader():
    from trackcheck import website

    data, _ = service()
    data[0]["songs"][0].update(clock="0:10", dur=60.0, parts=[["p1", "p2"]], split=[[5.0, ["p1"], "C", ["p2"], "D"]])
    data[0].update(heard=dict(p1="no", p2="yes"), until="2030-04-06")
    for me in ("p1", "p2"):
        got = website.only(data, me)
        other = "p2" if me == "p1" else "p1"
        assert got[0]["heard"] == {me: data[0]["heard"][me]} and got[0]["until"] and not {"parts", "split"} & set(got[0]["songs"][0])
        assert f'"{other}"' not in json.dumps(got)


def test_the_one_question(tmp_path):
    for n in ("Ann.wav", "Ben.wav"):
        sf.write(tmp_path / n, np.zeros(48000), 48000)
    conf = tmp_path / "setup.txt"
    conf.write_text("[tracks]\nAnn.wav = voice, Ann\nBen.wav = singer, Ben\n\n[songs]\n0:00-0:30 One\n", encoding="utf-8")
    said, asked = [], []

    def read(q):
        asked.append(q)
        assert len(asked) < 5
        if len(asked) == 2:
            conf.write_text(conf.read_text(encoding="utf-8").replace("singer", "voice"), encoding="utf-8")

    one_step.ask(conf, tmp_path, read, said.append)
    assert len(asked) == 2 and any("Fix that line" in q for q in said) and "Ben" in said[-1]


def test_an_instrument_that_played_the_next_note_is_not_out_of_tune():
    from trackcheck import check

    note = lambda part, off: dict(who="A", part=part, a=0.0, b=1.0, target=76, off=off)
    others = [dict(who="B", part="voices", a=0.0, b=1.0, target=76, off=0.0)]
    for part, off, want in (("melody", -92.0, (75, 8.0, 0)), ("melody", -50.0, (76, -50.0, 1)), ("voices", -92.0, (76, -92.0, 1))):
        u = note(part, off)
        check._states([u, *others], [])
        assert (u["target"], u["off"], u["state"]) == want


def test_a_name_that_is_nearly_the_same_is_a_question(tmp_path):
    T = lambda *names: [setup_file.Track(tmp_path / n, None, setup_file.guess_role(Path(n).stem), Path(n).stem, n) for n in names]
    old = {"Keyboard.wav": ("keys", "Piano"), "Vox 1.wav": ("voice", "Zoe"), "ch4.wav": ("voice", "Hanna"), "Ben.wav": ("voice", "Ben")}
    now = T("Keybord.wav", "Vox 2.wav", "Anna.wav", "Ben.wav", "hanna.wav")
    new = one_step.carry(now, old, ["Dora"])
    assert new == ["Vox 2.wav", "Anna.wav"]  # Hanna is there already
    assert [(t.role, t.name) for t in now] == [("keys", "Piano?"), ("voice", "Vox 2"), ("voice", "Anna"), ("voice", "Ben"), ("voice", "Hanna")]
    now = T("Anna.wav", "Dorra.wav")  # Hanna isn't there, so it may be the same person: ask
    assert one_step.carry(now, old, ["Dora"]) == [] and [t.name for t in now] == ["Hanna?", "Dora?"]

    for n in ("Anna.wav", "Dorra.wav", "Ben.wav"):
        sf.write(tmp_path / n, np.zeros(4800), 48000)
    conf = tmp_path / "setup.txt"
    quiet = setup_file.Track(tmp_path / "Ben.wav", None, "skip", "Ben", "Ben.wav", f"{setup_file.NOTHING} (voice).")
    setup_file.write(conf, setup_file.Setup([*now, quiet], [setup_file.Song(0, 30, "One", ask="Only 30 seconds long. Is it a song?")]))
    shown = one_step.show(conf, tmp_path)
    assert shown.count("<-") == 4 and "Is it a song?" in shown and one_step.remembered(conf)["Ben.wav"] == ("voice", "Ben")  # off today, still a voice
    with pytest.raises(SystemExit, match="Anna.wav really Hanna?"):  # nobody can go on past a guess
        setup_file.load(conf, tmp_path)
    said, answers_ = [], iter(["", "n", "y", ""])
    one_step.ask(conf, tmp_path, lambda q: next(answers_), said.append)
    assert [t.name for t in setup_file.load(conf, tmp_path).tracks] == ["Anna", "Dora", "Ben"] and "<-" not in said[-1]


def test_one_song_or_two(tmp_path):
    sf.write(tmp_path / "Ann.wav", np.zeros(48000), 48000)
    conf, stop = tmp_path / "setup.txt", "Bass, drums and singing stop from"
    ask = lambda text: f"{setup_file.ASK}{text}\n"
    head = "[tracks]\nAnn.wav = voice, Ann\n\n[songs]\n"
    first = (
        "0:00-1:19 Song 1\n"
        + ask("An instrument plays before this. Does the song start earlier? " + stop + " 2:50 to 3:06. Are these two songs? " + stop.replace("from", "at") + " 4:00. Are these two songs?")
        + "1:36-6:23 Song 2 {3}\n" + ask("Only 18 seconds long. Is it a song?") + "6:27-6:45 The short one\n"
        + ask(stop + " 7:00 to 7:20 and the key changes. Is this a new song?") + "7:20-9:00 Song 4\n\n"
    )
    conf.write_text(head + first + "[stream]\n\n", encoding="utf-8")
    asked, answers_, said = [], iter(["y", "n", "n", ""]), []
    one_step.ask(conf, tmp_path, lambda q: asked.append(q) or next(answers_), said.append)
    got = [(setup_file.clock(s.start), setup_file.clock(s.end), s.title, s.beats) for s in setup_file.load(conf, tmp_path).songs]
    assert got == [("0:00", "1:19", "Song 1", 4), ("1:36", "2:50", "Song 2", 3), ("3:06", "6:23", "Song 3", 3), ("6:27", "9:00", "The short one", 4)]
    assert "2:50 to 3:06" in asked[0] and "Song 4 at 7:20" in asked[2] and "[stream]" in conf.read_text(encoding="utf-8")
    assert "stop from" not in conf.read_text(encoding="utf-8") and one_step.part_songs(conf, None) == 0


def test_takes_become_one_recording(tmp_path):
    from trackcheck import takes

    src, rate = tmp_path / "usb", 8000
    src.mkdir()

    def put(who, channel, stamp, seconds, level=0.1):
        sf.write(src / f"{who}_Ch{channel}_Start_{stamp}.wav", level * np.sin(np.arange(int(seconds * rate)) / 5), rate, "PCM_24")

    for stamp, seconds in (("311229_2350", 3), ("311229_2355", 2), ("010130_0004", 4)):  # over midnight, and 01.01. sorts before 31.12.
        put("Ann", 1, stamp, seconds)
        put("Spare", 9, stamp, seconds, 0)
    put("Ben", 2, "311229_2355", 2)
    said = []
    takes.look(src)
    to = takes.join(src, tmp_path / "one", said.append)
    assert sorted(p.name for p in to.iterdir()) == ["Ann.wav", "Ben.wav", "takes.json"] and "Spare" in said[1]
    assert json.loads((to / "takes.json").read_text()) == [[0.0, "23:50"], [8.0, "23:55"], [15.0, "00:04"]]
    ann, ben = (sf.read(to / f"{n}.wav")[0] for n in ("Ann", "Ben"))
    assert len(ann) == len(ben) == 19 * rate and sf.info(str(to / "Ann.wav")).subtype == "PCM_24"
    loud = lambda x, a, b: np.abs(x[int(a * rate) : int(b * rate)]).max() > 0.05
    assert [loud(ann, *r) for r in ((0, 2.9), (3, 8), (8, 9.9), (10, 15), (15, 19))] == [True, False, True, False, True]
    assert [loud(ben, *r) for r in ((0, 8), (8, 9.9), (10, 19))] == [False, True, False]
    was = (to / "Ann.wav").stat().st_mtime_ns
    assert takes.join(src, to, said.append) == to and (to / "Ann.wav").stat().st_mtime_ns == was
    put("Ann", 1, "070130_1000", 2)  # another service on the same drive
    with pytest.raises(SystemExit, match="one service at a time"):
        takes.join(src, tmp_path / "two", said.append)
    once = tmp_path / "once"
    once.mkdir()
    for who in ("Ann", "Ben"):  # one take, or names without a time: nothing to join
        sf.write(once / f"{who}_Ch1_Start_060130_1003.wav", np.zeros(800), rate)
    assert takes.join(once, tmp_path / "three") is None and not (tmp_path / "three").exists()
    assert [t.name for t in setup_file.find_tracks(once)] == ["Ann", "Ben"]
    for stamp in ("99-99-99-10-03", "99-99-99-10-21"):  # takes, but no day anybody knows
        for who in ("Ann", "Ben"):
            sf.write(tmp_path / f"{who} {stamp}.wav", np.zeros(800), rate)
    with pytest.raises(SystemExit, match="are 2 takes"):
        takes.look(tmp_path)


@pytest.mark.parametrize("up", [0, 6])
@pytest.mark.parametrize("mics", ["quiet", "a hum", "three open", "the piano"])
def test_a_rest_between_two_songs(tmp_path, up, mics):
    """the piano plays on for 16 seconds. In another key a new song starts there, in the same key it is a question"""
    from trackcheck import songs

    rng, n, a, b = np.random.default_rng(1), 176, 80, 96
    time = np.arange(91200) / RATE
    chord = lambda root, notes: sum(np.sin(2 * np.pi * 440 * 2 ** ((root + k - 69) / 12) * time) for k in notes)
    parts = dict(Piano=(0, 4, 7), Bass=(-24,), Violin=(12,), Ann=(7,), Ben=(-12,), Cleo=(4,), Dora=(0,), Emma=(7,), Finn=(-5,))
    x = {k: 1e-5 * rng.normal(size=n * RATE) for k in parts}
    for t in range(0, n, 2):
        root, rest = 60 + 5 * (t // 2 % 2) + (up if t >= b else 0), a <= t < b
        for who, notes in parts.items():
            if who == "Piano" or not rest:
                x[who][t * RATE : t * RATE + len(time)] += (0.05 if rest else 0.15) * chord(root, notes)

    def noise(who, start, end, over):
        """a sound without notes, so many dB over the limit from which a track counts as on"""
        loud = 10 * np.log10((x[who][: a * RATE].reshape(-1, RATE // 2) ** 2).mean(1))
        x[who][int(start * RATE) : int(end * RATE)] += 10 ** ((np.percentile(loud, 97) - 28 + over) / 20) * rng.normal(size=int((end - start) * RATE))

    if mics == "a hum":
        noise("Ben", a, b, 14)
        noise("Violin", a, b, 14)
    if mics == "three open":  # as measured in a real gap: one clearly on, one hardly, one now and then, and the bass once
        noise("Ben", a, b, 14)
        noise("Cleo", a, b, 0.3)
        for t in (82, 86, 90, 94):
            noise("Dora", t, t + 1, 0.7)
        noise("Bass", 88, 88.5, 1)
    if mics == "the piano":  # a microphone that hears it a moment later, and the room
        late, k = int(0.01 * RATE), slice(a * RATE, b * RATE)
        room = np.r_[3, 0.5 * rng.normal(size=RATE // 3) * np.exp(-np.arange(RATE // 3) / (0.06 * RATE))]
        heard = signal.fftconvolve(x["Piano"][k], room)[: (b - a) * RATE - late]
        x["Ben"][a * RATE + late : b * RATE] += 0.02 * heard / heard.std()
    for who, y in x.items():
        sf.write(tmp_path / f"{who}.wav", y, RATE)
    got = songs.find(setup_file.find_tracks(tmp_path))
    where = [(s.start, s.end, s.ask) for s in got]
    if up or len(got) == 2:  # cut with a question, or left whole with a question
        assert len(got) == 2 and abs(got[0].end - a) <= 4 and abs(got[1].start - b) <= 3, where
        assert "Is this a new song?" in got[1].ask, where
    else:
        assert len(got) == 1 and "Are these two songs?" in got[0].ask, where


def test_songs_are_found(tmp_path):
    from trackcheck import songs

    rng, n = np.random.default_rng(1), 290
    tracks = {k: np.zeros(n * RATE, np.float32) for k in ("Ann", "Ben", "Cleo", "Piano", "Bass")}

    def put(who, a, b, note, level=0.2):
        t = np.arange(int((b - a) * RATE)) / RATE
        x = sum(np.sin(2 * np.pi * h * 440 * 2 ** ((note - 69) / 12) * t) / h for h in (1, 2, 3))
        tracks[who][int(a * RATE) : int(a * RATE) + len(t)] = level * x * np.minimum(1, 20 * np.minimum(t, t[-1] - t))

    def play(who, a, b, notes):
        for i, t in enumerate(np.arange(a, b - 1.99, 2)):
            put(who, t, t + 1.9, notes[i % len(notes)])

    def everyone(a, b, up=0):
        for who, notes in (("Ann", (69, 71)), ("Ben", (57, 59)), ("Cleo", (64, 62)), ("Piano", (60, 64, 67)), ("Bass", (36, 43))):
            play(who, a, b, [k + up for k in notes])

    everyone(0, 70)
    everyone(75, 91)  # record was pressed again for 16 seconds
    play("Piano", 96, 116, (60, 64, 67))  # an intro of the piano alone
    everyone(116, 176)
    play("Piano", 176, 212, (60, 64, 67))  # Ben talks while it plays on, then Ann starts alone
    for t in np.arange(178, 190, 0.4):  # talking slides all the time
        k = np.arange(int(0.35 * RATE)) / RATE
        tracks["Ben"][int(t * RATE) : int(t * RATE) + len(k)] = 0.3 * np.sin(2 * np.pi * (110 * k + 200 * k**2)) * np.hanning(len(k))
    play("Ann", 192, 212, (69, 71))
    everyone(212, 290)
    for who, x in tracks.items():
        x += (1e-5 * rng.normal(size=len(x))).astype(np.float32)
        for a, b in ((70, 75), (91, 96)):
            x[a * RATE : b * RATE] = 0
        sf.write(tmp_path / f"{who}.wav", x, RATE)
    sf.write(tmp_path / "Dan.wav", 1e-5 * rng.normal(size=n * RATE), RATE)
    found = setup_file.find_tracks(tmp_path)
    got = songs.find(found)
    want = [(0, 70), (75, 91), (96, 176), (192, 290)]
    assert len(got) == 4 and all(abs(s.start - a) < 3 and abs(s.end - b) < 4 for s, (a, b) in zip(got, want)), [(s.start, s.end) for s in got]
    assert ["song?" in s.ask for s in got] == [False, True, False, True] and "Is this a new song?" in got[3].ask
    assert [(t.name, t.role) for t in found if t.role == "skip"] == [("Dan", "skip")]
