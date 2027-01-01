"""fair.py, spots.py and together.py on made-up notes and voices. Takes a few seconds."""

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent.parent))

from trackcheck import fair, meant, second, spots, together  # noqa: E402
from trackcheck.demo import RATE, VOWELS, sing  # noqa: E402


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
