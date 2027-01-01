"""
Some mixers start a new set of files at every press of record: Anna_Ch8_Start_060130_1003.wav, Anna_Ch8_Start_060130_1010.wav. Without this
every take of Anna's would count as one more person. join() makes one file for each person, the takes one after the other.
"""

import json
import os
import re
import shutil
from datetime import datetime, timedelta
from pathlib import Path

GAP = 5  # seconds of silence between two takes
NAME = re.compile(r"(.+?)[\s_\-\[(]*(?:start[\s_\-]*)?(\d{4}-\d\d-\d\d|\d{8}|\d{6})[\s_\-]+(\d{6}|\d{4})[\])]*", re.I)
WRITTEN = {6: ("%d%m%y", "%y%m%d", "%m%d%y"), 8: ("%Y%m%d", "%d%m%Y", "%m%d%Y"), 10: ("%Y-%m-%d",)}


def _times(stamps, on=None):
    """{(day, time) as written: the moment}. Nobody says whether the day or the month comes first, so the days have to make sense together"""
    for form in WRITTEN[len(next(iter(stamps))[0])]:
        try:
            at = {s: datetime.strptime(" ".join(s), f"{form} %H%M%S"[: None if len(s[1]) == 6 else -2]) for s in stamps}
        except ValueError:
            continue
        if max(at.values()) - min(at.values()) < timedelta(hours=24) and on in (None, min(at.values()).date()):
            return at
    days = ", ".join(sorted({d for d, _ in stamps}))
    raise SystemExit(f"The names of these files say {days}. " + (f"That is not {on}." if on else "Give the files of one service at a time."))


def plan(source, on=None, one=False):
    """
    {person: {moment: file}}, or None when the names of the files don't carry the time of a take. on: the day it has to be. one: a single
    take is joined too, so two tracks with one name have to stop there as well
    """
    from . import audio

    files = [p for p in sorted(Path(source).iterdir()) if p.suffix.lower() in audio.READABLE and not p.name.startswith(".")]
    found = [(f, NAME.fullmatch(f.stem)) for f in files]
    if not files or not all(m for _, m in found) or len({len(m[2]) for _, m in found}) > 1:
        return None
    at, by, twice = _times({(m[2], m[3]) for _, m in found}, on), {}, []
    for f, m in found:
        who = re.sub(r"\s\d{4}$", "", m[1]) if "-" in m[2] else m[1]  # Ableton numbers the takes too
        other = by.setdefault(who, {}).setdefault(at[m[2], m[3]], f)
        twice += [(who, other.name, f.name)] if other != f else []
    if twice and (one or max(map(len, by.values())) > 1):  # which of the two goes on in the next take? Only a person knows
        who, a, b = twice[0]
        raise SystemExit(
            f"Two tracks are called {who}: {a} and {b}. They can't be told apart when the takes are put together. "
            "Give the files of one of them another name, in every take, and run this again."
        )
    short = lambda who: re.sub(r"[\s_\-]+ch\d+$", "", who, flags=re.I)
    names = [short(w) for w in by]
    return {short(w) if names.count(short(w)) == 1 else w: takes for w, takes in by.items()}


def look(source):
    """stops when this is not a recording with separate tracks, or has takes that can't be told apart by their names"""
    from . import setup_file

    tracks = setup_file.find_tracks(source)
    if not (Path(source).is_dir() and plan(source)):
        setup_file.one_take(tracks)


def join(source, to, say=print, on=None, one=False):
    """
    the folder with one file for each person, and takes.json: [[second where a take starts, "10:03"], ...]. None when there is nothing to
    join. Only reads the source. A channel where nothing came in is left out. one: also for a single take
    """
    import numpy as np
    import soundfile as sf

    from . import recording, setup_file

    by = plan(source, on, one) if Path(source).is_dir() else None
    times = sorted({t for takes in by.values() for t in takes}) if by else []
    if not times or (max(map(len, by.values())) < 2 if len(times) > 1 else not one):
        return None
    info = {f: sf.info(str(f)) for takes in by.values() for f in takes.values()}
    rates = {i.samplerate for i in info.values()}
    if len(rates) > 1:
        raise SystemExit(f"These files don't belong together: {' and '.join(f'{r} Hz' for r in sorted(rates))}.")
    rate, at, starts = rates.pop(), 0, []
    size = {t: max(info[takes[t]].frames for takes in by.values() if t in takes) for t in times}
    for t in times:
        starts.append([round(at / rate, 2), f"{t:%H:%M}"])
        at += size[t] + GAP * rate
    total, to, note = at - GAP * rate, Path(to), Path(to) / "takes.json"
    if note.exists() and json.loads(note.read_text(encoding="utf-8")) == starts:
        return to  # written last, so everything is there
    loud = lambda f: recording.measure(setup_file.Track(f, None, "voice", f.stem, f.name))[0]["loud"]
    use = {who: takes for who, takes in by.items() if any(loud(f) >= recording.NOTHING for f in takes.values())}
    say(f"  {len(times)} takes ({', '.join(w for _, w in starts)}) make one recording of {setup_file.clock(total / rate)}.")
    if len(use) < len(by):
        say(f"  Nothing came in from: {', '.join(sorted(set(by) - set(use)))}.")
    to.mkdir(parents=True, exist_ok=True)
    left = {}
    for who, takes in use.items():
        g, wide = to / f"{who}.wav", max(info[f].channels for f in takes.values())
        kinds = {info[f].subtype for f in takes.values()} & {"PCM_16", "PCM_24"}
        if not (g.exists() and (sf.info(str(g)).frames, sf.info(str(g)).channels) == (total, wide)):
            left[who] = g, wide, kinds.pop() if len(kinds) == 1 else "FLOAT"
    need = sum(total * wide * {"PCM_16": 2, "PCM_24": 3}.get(kind, 4) for _, wide, kind in left.values())
    if need * 1.05 > shutil.disk_usage(to).free:
        raise SystemExit(f"There is not enough room in {to}: this needs {need / 1e9:.1f} GB.")
    for who, (g, wide, kind) in left.items():
        part = g.with_suffix(".part")
        with sf.SoundFile(str(part), "w", rate, wide, kind, format="RF64" if total * wide * 4 > 4e9 else "WAV") as out:
            for t in times:
                rest = size[t] + (GAP * rate if t != times[-1] else 0)
                if t in use[who]:
                    end, pos = info[use[who][t]].frames, 0
                    fade = max(1, min(end, rate // 50))  # a hard end would look like a broken cable
                    with sf.SoundFile(str(use[who][t])) as f:
                        for b in f.blocks(blocksize=rate * 30, dtype="float32", always_2d=True):
                            b = b * np.clip((end - pos - np.arange(len(b))) / fade, 0, 1)[:, None].astype("float32")
                            pos += len(b)
                            rest -= len(b)
                            out.write(b if b.shape[1] == wide else np.repeat(b[:, :1], wide, 1))
                while rest > 0:
                    out.write(np.zeros((min(rest, rate * 30), wide), "float32"))
                    rest -= min(rest, rate * 30)
        os.replace(part, g)
    note.write_text(json.dumps(starts), encoding="utf-8")
    return to
