"""The same song at two services: which moment belongs to which, so that a singer can hear one line then and now."""

import re

import numpy as np

VERSION = 1  # raise it when same_song() finds something else than before: the site keeps what was found
RATE = 4  # steps a second
HELD = 0.5
STEADY = 12  # steps, 3 seconds


def same_title(a, b):
    """titles typed twice are rarely typed the same way: case, punctuation and "(first try)" don't count. "Song 1" is no title"""

    def bare(s):
        s = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", s.casefold().replace("ё", "е"))
        return " ".join(re.findall(r"\w+", s))

    return bool(bare(a)) and bare(a) == bare(b) and not re.fullmatch(r"(song|песня|track) ?\d*", bare(a))


def _picture(notes, start, end):
    C = np.zeros((int((end - start) * RATE) + 1, 12))
    for u in notes:
        C[max(0, int((u["a"] - start) * RATE)) : int((u["b"] - start) * RATE) + 1, u["target"] % 12] += 1
    return C / np.maximum(np.linalg.norm(C, axis=1, keepdims=True), 1e-9)


def _path(X, Y):
    S = X @ Y.T
    S[(X.sum(1) == 0)[:, None] & (Y.sum(1) == 0)[None]] = 0.5  # both silent
    n, m = S.shape
    G, P, skip = np.zeros((n + 1, m + 1)), np.zeros((n + 1, m + 1), np.int8), 0.05 * np.arange(m + 1)
    for i in range(1, n + 1):
        both, up = G[i - 1, :-1] + S[i - 1] - 0.3, G[i - 1, 1:] - 0.05
        best = np.r_[G[i - 1, 0], np.maximum(both, up)]
        run = np.maximum.accumulate(best + skip) - skip  # a step that only moves on in the second one costs 0.05
        P[i, 1:] = np.where(run[1:] > best[1:] + 1e-9, 2, np.where(both >= up, 0, 1))
        G[i] = run
    i, j, out = n, m, []
    while i and j:
        k = P[i, j]
        if k == 0:
            out.append((i - 1, j - 1))
        i, j = i - (k != 2), j - (k != 1)
    return G[n, m] / max(n, m), np.array(out[::-1]).reshape(-1, 2) / RATE


def line_up(one, span, two, span2):
    """
    one, two: the voice notes of the same song at two services; span: (start, end) of the song in each recording.
    dict(points=[[t, t2], ...] in seconds from the song's start, moved=half steps the second is higher, sure=0..1), or None when the
    two are not the same song. sure: the share of the song in which both run side by side.
    """
    X, Y = _picture(one, *span), _picture(two, *span2)
    x, y = X.sum(0), Y.sum(0)
    keys = sorted(range(12), key=lambda k: -float(x @ np.roll(y, -k)))[:3]
    tried = [(*_path(X, np.roll(Y, -k, 1)), k) for k in keys]
    score, p, k = max(tried, key=lambda r: r[0])
    step = np.diff(np.round(p * RATE), axis=0)
    if len(step) < STEADY:
        return None
    steady = np.convolve((step == 1).all(1), np.ones(STEADY), "valid") >= 0.8 * STEADY
    sure = float(steady.sum()) / min(len(X), len(Y))
    if sure < 0.4:
        return None  # two songs can always be bent into each other; only the same one runs side by side
    return dict(points=_few(p), moved=(k + 6) % 12 - 6, sure=round(sure, 2))


def _few(p, far=0.3):
    """the corners of the path: straight lines between them stay within `far` seconds of it"""
    keep, todo = {0, len(p) - 1}, [(0, len(p) - 1)]
    while todo:
        a, b = todo.pop()
        if b - a < 2:
            continue
        line = np.interp(p[a : b + 1, 0], p[[a, b], 0], p[[a, b], 1])
        d = np.abs(line - p[a : b + 1, 1])
        k = a + int(d.argmax())
        if d.max() > far and a < k < b:
            keep.add(k)
            todo += [(a, k), (k, b)]
    return [[round(float(t), 2), round(float(u), 2)] for t, u in p[sorted(keep)]]


def other_time(points, t):
    """the moment in the second recording for a moment in the first, None outside of what was matched"""
    q = np.asarray(points, float)
    return float(np.interp(t, q[:, 0], q[:, 1])) if q[0, 0] - 1 <= t <= q[-1, 0] + 1 else None


def same_song(one, span, title, two, span2, title2):
    """
    line_up() for two songs that may or may not be the same. Songs on the same chords can run side by side for a while too, so without
    the same title it takes more: the singers who were there both times must have had mostly the same notes at the same moments.
    """
    f = line_up(one, span, two, span2)
    if not f or same_title(title, title2):
        return f
    who = {u["who"] for u in one} & {u["who"] for u in two}
    m = [both_times([u for u in one if u["who"] == n], span[0], [u for u in two if u["who"] == n], span2[0], f) for n in who]
    alike, all_ = sum(q["same"] for q in m), sum(q["of"] for q in m)
    return f if f["sure"] >= 0.5 and all_ >= 20 and alike >= 0.6 * all_ else None


def both_times(one, start, two, start2, found):
    """
    The notes of one singer, matched: dict(same, of, again). same of `of`: held notes that were the same note both times (low when the
    singer had another part). again: [[t, off, t2, off2], ...], notes that were off to the same side both times. That is hardly ever luck.
    A note that was off once and fine the other time usually is, so nothing is said about those.
    """
    same, pairs = 0, []
    held = [v for v in two if v["len"] >= HELD]
    for u in one:
        if u["len"] < HELD:
            continue
        t = other_time(found["points"], (u["a"] + u["b"]) / 2 - start)
        near = [v for v in held if t is not None and v["a"] - 0.3 <= t + start2 <= v["b"] + 0.3]
        if near:
            v = min(near, key=lambda v: abs((v["a"] + v["b"]) / 2 - t - start2))
            ok = (v["target"] - u["target"] - found["moved"]) % 12 == 0
            same += ok
            pairs.append((u, v, ok))
    off = lambda u: u.get("state", int(abs(u["off"]) >= 35)) == 1  # noqa: E731
    again = [[round(u["a"] - start, 2), round(u["off"]), round(v["a"] - start2, 2), round(v["off"])]
             for u, v, ok in pairs if ok and off(u) and off(v) and u["off"] * v["off"] > 0]  # fmt: skip
    return dict(same=same, of=len(pairs), again=again)
