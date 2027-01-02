"""
A note far from its target: a miss, or another note that was meant? Far means 65 cents or more: closer to the note between two notes
of the key. It was meant if somebody else has that very note at that moment, on the keys, the bass or in another voice. If nobody
has it, while the others hold the notes of the key, it is a miss, and the biggest kind. Another singer who is off as well is no proof:
only a voice that is close to the note counts. When the only ones on a note outside the key are far from their own targets too, they can
all have missed or all have meant it, and the numbers don't tell which: that is too unclear to call.
"""

import numpy as np

from . import MAJOR

FAR = 65  # cents
NEXT = 80  # cents from which an instrument simply played the next note: a finger lands there, a voice slides there
NEAR = 0.1  # seconds the other note may start late or end early
SHARED = 0.15  # seconds both must sound
PART = 0.3  # of the held note: as long somebody must have the note really sung, all its repeats together. A bass that only passes is no proof
CLOSE = 0.35  # of a half step a voice may be away from the note it is said to have


def _has(other, a, b, pitch, close=0.5, part=0.0):
    N = other[np.abs((other[:, 2] - pitch + 6) % 12 - 6) <= close]
    both = np.minimum(N[:, 1], b + NEAR) - np.maximum(N[:, 0], a - NEAR)
    if not (both > SHARED).any():
        return False
    t, long = a, 0.0
    for s, e in sorted(N[:, :2].tolist()):  # two at the same time count once
        long += max(0.0, min(e, b) - max(s, t))
        t = max(t, e)
    return long >= part * (b - a)


def check(note, voices, played=()):
    """
    note: a held note, `off` cents from `target`. voices: every voice note of that song (its own singer is left out here).
    played: [[start, end, midi number], ...] from the keys and the bass.
    Returns "near" (under FAR, nothing to ask), "meant" (somebody else has the note really sung), "missed" (nobody has it, and somebody
    has the target), or "alone" (no way to tell: nobody has either, or the note really sung is outside the key and only voices that are
    far off themselves have it).
    """
    if abs(note["off"]) < FAR:
        return "near"
    V = np.array([[u["a"], u["b"], u["target"] + u["off"] / 100, u["off"]] for u in voices if u["who"] != note["who"]], float).reshape(-1, 4)
    P = np.array([p[:3] for p in played], float).reshape(-1, 3)
    a, b, sung = note["a"], note["b"], round(note["target"] + note["off"] / 100)
    if sung == note["target"]:
        sung += 1 if note["off"] > 0 else -1
    # voices that are far off themselves are proof only on a note of the key: there they may have sung another part together
    W = V if "key" not in note or (sung - note["key"]) % 12 in MAJOR else V[np.abs(V[:, 3]) < FAR]
    if _has(W, a, b, sung, CLOSE, PART) or _has(P, a, b, sung, part=PART):
        return "meant"
    if _has(V, a, b, sung, CLOSE, PART):
        return "alone"
    return "missed" if _has(V, a, b, note["target"], CLOSE) or _has(P, a, b, note["target"]) else "alone"
