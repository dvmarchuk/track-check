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

sys.path.insert(0, str(Path(__file__).parent.parent))

from trackcheck import fair, intune, meant, practice, practice_page, recording, second, setup_file, spots, together, website_page, words  # noqa: E402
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
