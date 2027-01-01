"""
Mixes to practice with: everyone but me, and everyone with me on top. One finished file each, because a phone can't keep several
players together. Voices come from check.analyze_song ("clean"), instruments straight from their tracks.

A singer never disappears completely from the other microphones, so whoever is left out can still be heard faintly.
"""

import numpy as np

UNDER = dict(voice=0, melody=-4, keys=-3, guitar=-4, bass=-3, drums=-4)  # dB next to one voice
TOP = 8  # dB the singer is louder in "me on top"


def loud(x, rate):
    """level of the parts where something sounds"""
    h = rate // 10
    if len(x) < h:
        return 0.0
    e = np.sqrt(np.mean(np.asarray(x[: len(x) // h * h], np.float64).reshape(-1, h) ** 2, 1))
    e = np.sort(e)
    s = e[e > max(e[-1] * 0.1, 1e-5)]  # the loud 20 dB
    return float(np.sqrt(np.mean(s**2))) if len(s) else 0.0


def gains(tracks, roles, rate):
    """what every track is multiplied with so that voices are equal and the band sits a little under them"""
    out = []
    for x, r in zip(tracks, roles):
        v = loud(x, rate)
        out.append(10 ** (UNDER[r] / 20) / v if v else 0.0)
    return np.array(out)


def mix(tracks, roles, rate, without=None, top=None, g=None, peak=0.89):
    """
    tracks: arrays of one length, or one array per row. without, top: the row to leave out, or to put on top. g: gains(), when several
    mixes of one song are made, so that they all sound alike. Returns float32, safe to write.
    """
    g = gains(tracks, roles, rate) if g is None else g
    y = np.zeros(len(tracks[0]), np.float32)
    for i, x in enumerate(tracks):
        if i != without:
            y += np.asarray(x, np.float32) * np.float32(g[i] * (10 ** (TOP / 20) if i == top else 1))
    v = loud(y, rate)
    y *= 0.12 / v if v else 1.0
    return np.where(np.abs(y) > 0.6, np.sign(y) * (0.6 + (peak - 0.6) * np.tanh((np.abs(y) - 0.6) / (peak - 0.6))), y).astype(np.float32)
