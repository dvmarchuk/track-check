"""
Places that go wrong the same way every time a song comes back to them. They are rare, and worth more than any single off note:
practicing them pays, and a slip of the pitch reading is unlikely to repeat. Give it every voice note, the short ones too: they say
how the singer came into a note.
"""

from collections import defaultdict

import numpy as np

from .fair import SURE

TIMES = 4  # sung at least this often
EVERY = 15  # cents off, each time, to the same side
USUAL = 30  # cents off, the middle one
APART = 8.0  # seconds between two times
DRAWS = 20000


def _places(notes):
    """the same singer, song, note and step into the note, leaving out quick repeats and the notes that were too unclear to call"""
    by = defaultdict(list)
    for u in notes:
        by[u["who"], u["song"]].append(u)
    G = defaultdict(list)
    for (who, song), q in by.items():
        q.sort(key=lambda u: u["a"])
        for p, u in zip([None] + q, q):
            if u["len"] < 0.5 or abs(u["off"]) > 70 or u.get("state") == 2:
                continue
            step = p["target"] - u["target"] if p and u["a"] - p["b"] < 1 else None
            g = G[who, song, u["target"], step]
            if not g or u["a"] - g[-1]["a"] > APART:
                g.append(u)
    return G


def _same(off):
    o = np.asarray(off, float)
    s = np.sign(np.median(o))
    return len(o) >= TIMES and bool((s * o >= EVERY).all()) and s * np.median(o) >= USUAL


def _no_luck(g, own, looks):
    """
    would as many notes of this singer, picked at random, hardly ever be off like this? One who is a little low everywhere has many places
    that are flat every time, and none of them is special. own: the cents of all notes, looks: how many places could have come out like this
    """
    off = np.random.default_rng(0).choice(own, (DRAWS, len(g)))
    usual = np.median(g)
    off = off * np.sign(usual)
    as_far = (off >= EVERY).all(1) & (np.median(off, 1) >= abs(usual))
    return (1 + as_far.sum()) / (DRAWS + 1) * looks < SURE


def find(notes):
    """list of who, song, target, step (into the note, None after a breath), usual (cents), times [[start, end, off], ...]"""
    out, G, own, looks = [], _places(notes), defaultdict(list), defaultdict(int)
    for (who, *_), g in G.items():
        own[who] += [u["off"] for u in g]
        looks[who] += len(g) >= TIMES
    for (who, song, target, step), g in G.items():
        off = [u["off"] for u in g]
        if _same(off) and _no_luck(off, own[who], looks[who]):
            out.append(dict(who=who, song=song, target=target, key=g[0].get("key", 0), step=None if step is None else -step,
                            usual=round(float(np.median(off))), times=[[u["a"], u["b"], round(u["off"])] for u in g]))
    return sorted(out, key=lambda s: -abs(s["usual"]) * len(s["times"]))


def by_luck(notes, rounds=200, seed=0):
    """how many such places the same notes would give if no place were special"""
    G = list(_places(notes).items())
    by = defaultdict(list)
    for k, g in G:
        by[k[0]] += [u["off"] for u in g]
    rng, n = np.random.default_rng(seed), 0
    for _ in range(rounds):
        s = {w: list(rng.permutation(v)) for w, v in by.items()}
        n += sum(_same([s[k[0]].pop() for _ in g]) for k, g in G)
    return n / rounds
