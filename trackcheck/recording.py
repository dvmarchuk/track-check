"""Is the recording itself good? One minute of everyone singing and playing, checked before the service, while it can still be fixed."""

import re

import numpy as np
import soundfile as sf

from .setup_file import BROKEN, channels

NOTHING, FAINT, HOT = -65, -45, -3  # dB under the top of the file
SOUNDS = 4  # seconds of sound make a microphone that was on, also in a long recording. One thump of a cable is much shorter
CUT = 0.003  # a sound this strong that stops dead on exact zeros was cut off; a gate on the console fades out instead
ZEROS = 64
SAME = 0.995
LEFT, RIGHT = r"l|left|л|лев|лев(?:ый|ая|ое|ые)|слева", r"r|right|п|прав|прав(?:ый|ая|ое|ые)|справа"
SIDE = re.compile(rf"(.*\S)(?:[\s_\-]+|\s*[(\[]\s*)(?:({LEFT})|({RIGHT}))\s*[)\]]?", re.I)


def measure(track, every=8):
    """(facts about one track, its sound thinned out for comparing it with the others)"""
    peak, tops, cuts, loud, thin, at, empty = 0.0, [], [], [], [], 0, 0
    with sf.SoundFile(str(track.path)) as f:
        rate = f.samplerate
        step, tail = rate // 2, np.zeros(0, np.float32)
        for b in f.blocks(blocksize=step * 60, overlap=0, dtype="float32", always_2d=True):
            x = b[:, track.channel or 0] if track.channel is not None or b.shape[1] == 1 else b[np.arange(len(b)), np.abs(b).argmax(1)]
            y = np.abs(np.r_[tail, x])
            first = at - len(tail)
            peak = max(peak, float(y.max(initial=0)))
            full = y >= 0.9995
            k = np.nonzero(full[2:] & full[1:-1] & full[:-2])[0]
            tops += ((k + first) / rate).tolist()
            z = np.flatnonzero(np.diff(np.r_[0, y == 0, 0]))
            a, e = z[::2], z[1::2]
            empty += int((e - a)[e - a >= ZEROS].sum())
            ok = (e - a >= ZEROS) & (a > 0)
            cuts += [(i + first) / rate for i in a[ok] if y[i - 1] > CUT]
            n = len(x) // step * step
            loud += (10 * np.log10((x[:n].reshape(-1, step) ** 2).mean(1) + 1e-12)).tolist()
            thin.append(x[::every])
            at += len(x)
            tail = x[-ZEROS - 1 :]
    top, there = float(np.percentile(loud, 95)) if loud else -120.0, [v for v in loud if v >= NOTHING]
    if top < NOTHING and len(there) >= SOUNDS * 2:  # one song in a long service: how loud it is there counts, not the time around it
        top = float(np.percentile(there, 95))
    return dict(
        name=track.name,
        label=track.label,
        role=track.role,
        rate=rate,
        length=at / rate,
        peak=20 * np.log10(peak + 1e-7),
        loud=top,
        tops=_apart(tops),
        cuts=_apart(cuts),
        empty=empty / max(at, 1),
    ), np.concatenate(thin) if thin else np.zeros(0, np.float32)


def _apart(times):
    """moments at least a second apart"""
    out = []
    for t in sorted(times):
        if not out or t - out[-1] > 1:
            out.append(t)
    return out


def _clock(t):
    return f"{int(t // 60)}:{int(t % 60):02d}"


def _when(times):
    return ", ".join(map(_clock, times[:4])) + (f" and {len(times) - 4} more" if len(times) > 4 else "")


def nameless(name):
    return bool(re.fullmatch(r"(track|audio|channel|ch|input|in|tr)?[\s_\-]*\d*", name.strip(), flags=re.I))


def stereo(f, g):
    """are these the left and the right of one instrument, such as Drums L and Drums R? Guitar 1 and Guitar 2 are two players"""
    a, b = (SIDE.fullmatch(x["name"].strip()) for x in (f, g))
    return bool(a and b and "voice" not in (f["role"], g["role"]) and a[1].casefold() == b[1].casefold() and bool(a[2]) != bool(b[2]))


def check(tracks, last=()):
    """(facts about every track, what is wrong in plain words: [{name, bad, text, also}]). last: the names of the tracks in an earlier recording"""
    tracks = [t for t in tracks if t.role != "skip"]
    broken = [t for t in tracks if not channels(t.path)]
    tracks = [t for t in tracks if t not in broken]
    facts, sounds = zip(*(measure(t) for t in tracks)) if tracks else ((), ())
    out = []

    def say(name, bad, text, also=None):
        out.append(dict(name=name, bad=bad, text=text, also=also))

    for t in broken:
        say(t.name, True, f"{t.label} {BROKEN}")
    longest = max((f["length"] for f in facts), default=0)
    rates = [f["rate"] for f in facts]
    usual = max(set(rates), key=rates.count) if rates else 0
    for f in facts:
        n = f["name"]
        if f["loud"] < NOTHING:
            say(n, True, "nothing is coming in. Is the microphone on, and is this the right channel?")
            continue
        if f["tops"]:
            # only a 32-bit float file (or an mp3) can go over the top, and it may still hold every wave whole
            later = "It goes over the top of the scale: listen if it is distorted. In a 32-bit float file it may still be whole."
            later = later if f["peak"] > 0.01 else "This can't be repaired later."
            say(n, True, f"too loud, it hit the top at {_when(f['tops'])}. Turn the gain down about 6 dB. {later}")
        elif f["peak"] > HOT:
            say(n, False, f"close to the top, {max(0.0, -f['peak']):.0f} dB of room left. People sing and play louder in the service, so turn it down about 6 dB.")
        if f["loud"] < FAINT:
            say(n, False, "very faint. Was this person singing or playing? If so, turn the gain up.")
        if len(f["cuts"]) > 5 and f["empty"] > 0.2:
            say(n, False, "goes completely silent again and again. Normal for an electronic instrument. If this is a microphone, check the cable.")
        elif f["cuts"]:
            say(n, True, f"the sound cuts out at {_when(f['cuts'])}. Check the cable, the network and the disk.")
        if longest - f["length"] > 1:
            say(n, True, f"stops {longest - f['length']:.0f} seconds before the longest track.")
        if f["rate"] != usual:
            say(n, True, f"recorded at {f['rate']} Hz, the others at {usual} Hz.")
        if nameless(n):
            say(n, False, "has no name. Name it after the person, so the report can too.")
    for i in range(len(facts)):
        for j in range(i):
            a, b = sounds[i], sounds[j]
            if min(facts[i]["loud"], facts[j]["loud"]) < NOTHING or facts[i]["rate"] != facts[j]["rate"]:
                continue
            k = min(len(a), len(b))
            a, b = a[:k], b[:k]
            if k and abs(a @ b) / np.sqrt((a @ a) * (b @ b) + 1e-20) > SAME:
                n, m = facts[i]["name"], facts[j]["name"]
                if stereo(facts[i], facts[j]):  # drums and keys in stereo can be nearly the same on both sides
                    say(n, False, f"is the same sound as {m}. That is fine if the two are one instrument in stereo.", m)
                else:
                    say(n, True, f"is the same sound as {m}. One of the two is on the wrong channel.", m)
    names = {x.casefold() for x in [f["name"] for f in facts] + [t.name for t in broken]}
    for n in last:
        if n.casefold() not in names:
            say(n, False, "was there last time and is missing now.")
    return list(facts), out


def text(facts, notes):
    """what to read on the screen: what must be fixed, what to look at, and who is fine"""
    lines = []
    for bad, head in ((True, "Fix this now:"), (False, "Look at this:")):
        part = [f"  {n['name']}: {n['text']}" for n in notes if n["bad"] == bad]
        if part:
            lines += [head, *part, ""]
    told = {x for n in notes for x in (n["name"], n["also"])}
    fine = [f"{f['name']} ({-f['peak']:.0f} dB of room)" for f in facts if f["name"] not in told]
    if fine:
        lines.append("Fine: " + ", ".join(fine))
    return "\n".join(lines).strip()
