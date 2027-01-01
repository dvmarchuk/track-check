"""
A note far from its target: a miss, or another note that was meant? Far means 65 cents or more: closer to the note between two notes
of the key. It was meant if somebody else has that very note at that moment, on the keys, the bass or in another voice. If nobody
has it, while the others hold the notes of the key, it is a miss, and the biggest kind. Another singer who is off as well is no proof:
only a voice that is close to the note counts, and for a note outside the key only one that isn't far from its own target.
"""

import numpy as np

from . import MAJOR

FAR = 65  # cents
NEXT = 80  # cents from which an instrument simply played the next note: a finger lands there, a voice slides there
NEAR = 0.1  # seconds the other note may start late or end early
SHARED = 0.15  # seconds both must sound
CLOSE = 0.35  # of a half step a voice may be away from the note it is said to have


def _has(other, a, b, pitch, close=0.5):
    if not len(other):
        return False
    both = np.minimum(other[:, 1], b + NEAR) - np.maximum(other[:, 0], a - NEAR)
    q = other[both > SHARED, 2]
    return bool(len(q) and (np.abs((q - pitch + 6) % 12 - 6) <= close).any())


def check(note, voices, played=()):
    """
    note: a held note, `off` cents from `target`. voices: every voice note of that song (its own singer is left out here).
    played: [[start, end, midi number], ...] from the keys and the bass.
    Returns "near" (under FAR, nothing to ask), "meant" (somebody else has the note really sung), "missed" (nobody has it, and somebody
    has the target), or "alone" (nobody has either: no way to tell).
    """
    if abs(note["off"]) < FAR:
        return "near"
    V = np.array([[u["a"], u["b"], u["target"] + u["off"] / 100, u["off"]] for u in voices if u["who"] != note["who"]], float).reshape(-1, 4)
    P = np.array([p[:3] for p in played], float).reshape(-1, 3)
    a, b, sung = note["a"], note["b"], round(note["target"] + note["off"] / 100)
    if sung == note["target"]:
        sung += 1 if note["off"] > 0 else -1
    # two voices that are both far off vouch for each other only on a note of the key: there they may have sung another part together
    W = V if "key" not in note or (sung - note["key"]) % 12 in MAJOR else V[np.abs(V[:, 3]) < FAR]
    if _has(W, a, b, sung, CLOSE) or _has(P, a, b, sung):
        return "meant"
    return "missed" if _has(V, a, b, note["target"], CLOSE) or _has(P, a, b, note["target"]) else "alone"
