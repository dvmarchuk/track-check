"""
Some mixers start a new set of files at every press of record: Anna_Ch8_Start_060130_1003.wav, Anna_Ch8_Start_060130_1010.wav. Without this
every take of Anna's would count as one more person. join() makes one file for each person, the takes one after the other. What went into them
is kept beside the folder, in joined.json, so that a file that is added, repaired or renamed later is noticed. moved.py does the same for setup.txt.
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


def device(folder, name):
    """AUX.wav and a few others are no files before Windows 11, in any folder"""
    return os.path.abspath(Path(folder) / f"{name}.wav").startswith("\\\\.\\")


def plan(source, on=None, one=False):
    """
    {person: {moment: file}}, or None when the names of the files don't carry the time of a take. on: the day it has to be. one: a single
    take is joined too, so two tracks with one name have to stop there as well
    """
    from . import setup_file

    files = sorted(filter(setup_file.is_track, Path(source).iterdir()))
    found = [(f, NAME.fullmatch(f.stem)) for f in files]
    if not files or not all(m for _, m in found) or len({len(m[2]) for _, m in found}) > 1:
        return None
    at, by, twice = _times({(m[2], m[3]) for _, m in found}, on), {}, []
    for f, m in found:
        who = re.sub(r"\s\d{4}$", "", m[1]) if "-" in m[2] else m[1]  # Ableton numbers the takes too
        other = by.setdefault(who, {}).setdefault(at[m[2], m[3]], f)
        twice += [(who, other.name, f.name)] if other != f else []
    short = lambda who: re.sub(r"[\s_\-]+ch\d+$", "", who, flags=re.I)
    names = [short(w).casefold() for w in by]
    called, seen = {w: short(w) if names.count(short(w).casefold()) == 1 else w for w in by}, {}
    called = {w: name if not device(source, name) else w if w != name else f"{w}_" for w, name in called.items()}
    for w, name in called.items():  # Anna.wav and anna.wav are one file on a Mac and on Windows
        other = seen.setdefault(name.casefold(), w)
        twice += [(f"{called[other]} and {name}", *(min(by[x].values()).name for x in (other, w)))] if other != w else []
    if twice and (one or max(map(len, by.values())) > 1):  # which of the two goes on in the next take? Only a person knows
        who, a, b = twice[0]
        raise SystemExit(
            f"Two tracks are called {who}: {a} and {b}. They can't be told apart when the takes are put together. "
            "Give the files of one of them another name, in every take, and run this again."
        )
    return {called[w]: takes for w, takes in by.items()}


def look(source):
    """stops when this is not a recording with separate tracks, or has takes that can't be told apart by their names"""
    from . import setup_file

    by = plan(source) if Path(source).is_dir() else None
    if not by or max(map(len, by.values())) < 2:
        setup_file.one_take(setup_file.find_tracks(source))
    else:
        setup_file.stop_at_broken(f for takes in by.values() for f in takes.values())  # before anything is copied


def read(to):
    """joined.json: what the folder `to` was made from, what setup.txt was written for, and what nobody has looked at yet. {} without one"""
    f = Path(to).with_name(Path(to).name + ".json")
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}


def save(to, kept):
    f = Path(to).with_name(Path(to).name + ".json")
    part = f.with_suffix(".part")
    part.write_text(json.dumps(kept), encoding="utf-8")
    os.replace(part, f)


def unchecked(report):
    """were files joined again after the check? Then the names, the marks and the practice pages of this report may belong to another sound"""
    return read(Path(report) / "joined").get("unchecked", False)


def checked(report):
    to = Path(report) / "joined"
    if unchecked(report):
        save(to, dict(read(to), unchecked=False))


def sound(files):
    """{take: fingerprint} of one person, without the names of the files"""
    return {take: mark for take, (_, mark) in (files or {}).items()}


def _before(to, conf, now):
    """
    what can be known without a joined.json, in the same form: a folder that an older version joined, where only the lengths can be compared, or
    a single take that was not joined, when setup.txt has the names of its files
    """
    import soundfile as sf

    from . import one_step, setup_file

    if (to / "takes.json").exists():
        was, wavs = json.loads((to / "takes.json").read_text(encoding="utf-8")), {p.stem: sf.info(str(p)) for p in sorted(to.glob("*.wav"))}
        sizes = [(i.frames, i.samplerate) for i in wavs.values()]
        if not sizes:
            return {}
        total, rate = max(set(sizes), key=sizes.count)
        ours, free, takes = [w for w, size in zip(wavs, sizes) if size == (total, rate)], [t[:2] for t in now["takes"]], []
        at = [round(s * rate) for s, _ in was]
        for a, b, (_, clock) in zip(at, at[1:] + [total + GAP * rate], was):
            same = next((t for t in free if t[1] == clock), None)  # two takes in one minute: in the order they came
            takes.append([*(same or (clock, clock)), a, b - a - GAP * rate])
            free = [t for t in free if t is not same]
        if was == _starts(now) and (total, rate) == (_total(now), now["rate"]):  # nothing says that it isn't the same, so it stays
            return dict(now, people={w: now["people"][w] for w in ours if w in now["people"]}, wrote=ours, setup=dict(now, people={w: {} for w in ours}))
        return dict(wrote=ours, setup=dict(rate=rate, takes=takes, people={w: {} for w in ours}))
    who = {setup_file.nfc(file): w for w, files in now["people"].items() for file, _ in files.values()}
    labels = one_step.remembered(conf, who) if conf.exists() else {}
    if any(re.fullmatch(r"channel \d+", label) for label in labels):  # one file with many channels, and now there is another take
        raise SystemExit(
            f"There was one take when {conf} was written, and now there are {len(now['takes'])}. It doesn't say which take it was written for. "
            "Give setup.txt another name, run this again, and copy the names of the channels from the old file."
        )
    names = [NAME.fullmatch(Path(label).stem) for label in labels]
    if not labels or not all(names) or len({m.groups()[1:] for m in names}) > 1:
        return {}
    take = next((t for t in now["takes"] if t[0] == _stamp(next(iter(labels)))), [_stamp(next(iter(labels))), names[0][3], 0, 0])
    people = {who.get(label, label): {take[0]: [label, None]} for label in labels}
    return dict(setup=dict(rate=now["rate"], takes=[[*take[:2], 0, take[3]]], people=people, single=True))


def _stamp(name):
    """the day and time of a take, as the mixer wrote it"""
    return "_".join(NAME.fullmatch(Path(name).stem).groups()[1:])


def _starts(now):
    return [[round(at / now["rate"], 2), clock] for _, clock, at, _ in now["takes"]]


def _total(now):
    return now["takes"][-1][2] + now["takes"][-1][3]


def _another(was, now):
    """is nothing of it the same as before? Then the songs and names in setup.txt belong to another recording"""
    marks = lambda x: {m for files in x["people"].values() for m in sound(files).values() if m}
    return not {t[0] for t in was["takes"]} & {t[0] for t in now["takes"]} or bool(marks(was)) and not marks(was) & marks(now)


def join(source, to, say=print, on=None, one=False):
    """
    the folder with one file for each person, and takes.json: [[second where a take starts, "10:03"], ...]. None when there is nothing to
    join. Only reads the source. A channel where nothing came in is left out. one: also for a single take. Files that are there already and were
    made from the same takes stay as they are
    """
    import numpy as np
    import soundfile as sf

    from . import audio, recording, setup_file

    to = Path(to)
    conf, note, kept = to.parent / "setup.txt", to / "takes.json", read(to)
    one = one or bool(kept) or note.exists()  # all takes but one were taken away: setup.txt has the names of the joined files
    by = plan(source, on, one) if Path(source).is_dir() else None
    times = sorted({t for takes in by.values() for t in takes}) if by else []
    another = (
        f"Another recording is in {source} now, and {conf} was written for the one before. Nothing was changed. "
        f"Give the new recording a folder of its own.\nIf it is the same one and every file was exported again, delete {to} and {to.name}.json "
        "beside it, if they are there, then run this again."
    )
    if not times or (max(map(len, by.values())) < 2 if len(times) > 1 else not one):
        if kept and conf.exists() and Path(source).is_dir() and to != Path(source) and not any(NAME.fullmatch(p.stem) for p in Path(source).iterdir()):
            raise SystemExit(another)  # names without a time
        return None
    setup_file.stop_at_broken(f for takes in by.values() for f in takes.values())
    info = {f: sf.info(str(f)) for takes in by.values() for f in takes.values()}
    rates = {i.samplerate for i in info.values()}
    if len(rates) > 1:
        raise SystemExit(f"These files don't belong together: {' and '.join(f'{r} Hz' for r in sorted(rates))}.")
    rate, at, layout = rates.pop(), 0, []
    size = {t: max(info[takes[t]].frames for takes in by.values() if t in takes) for t in times}
    stamp = {t: _stamp(f.name) for takes in by.values() for t, f in takes.items()}
    for t in times:
        layout.append([stamp[t], f"{t:%H:%M}", at, size[t]])
        at += size[t] + GAP * rate
    people = {who: {stamp[t]: [f.name, audio.fingerprint(f)] for t, f in sorted(takes.items())} for who, takes in by.items()}
    now = dict(rate=rate, takes=layout, people=people)
    starts, total = _starts(now), _total(now)
    found = kept or _before(to, conf, now)
    if conf.exists() and "setup" in found and _another(found["setup"], now):
        raise SystemExit(another)
    made = found.get("people", {}) if (found.get("rate"), found.get("takes")) == (rate, layout) else {}
    whole = lambda g: g.exists() and (sf.info(str(g)).frames, sf.info(str(g)).samplerate) == (total, rate)
    done = {who for who in by if who in made and sound(made[who]) == sound(people[who]) and whole(to / f"{who}.wav")}
    heard = {m: v for m, v in found.get("heard", {}).items() if any(m in sound(p).values() for p in people.values())}

    def loud(f):
        mark = audio.fingerprint(f)
        if mark not in heard:
            heard[mark] = recording.measure(setup_file.Track(f, None, "voice", f.stem, f.name))[0]["loud"] >= recording.NOTHING
        return heard[mark]

    use = {who: takes for who, takes in by.items() if who in done or any(loud(f) for f in takes.values())}
    wrote = set(found.get("wrote", ()))  # only what this program made is ever deleted
    kept = {**found, **now, "people": {who: people[who] for who in use if who in done}, "heard": heard}
    if set(use) == done and not wrote - done and note.exists() and json.loads(note.read_text(encoding="utf-8")) == starts:
        kept["wrote"] = sorted(use)
        if kept != read(to):
            save(to, kept)
        return to
    if len(times) > 1:
        say(f"  {len(times)} takes ({', '.join(w for _, w in starts)}) make one recording of {setup_file.clock(total / rate)}.")
    if len(use) < len(by):
        say(f"  Nothing came in from: {', '.join(sorted(set(by) - set(use)))}.")
    to.mkdir(parents=True, exist_ok=True)
    left, need = {}, []
    for who in [w for w in use if w not in done]:
        wide = max(info[f].channels for f in use[who].values())
        kinds = {info[f].subtype for f in use[who].values()} & {"PCM_16", "PCM_24"}
        left[who] = to / f"{who}.wav", wide, kinds.pop() if len(kinds) == 1 else "FLOAT"
        need.append(total * wide * {"PCM_16": 2, "PCM_24": 3}.get(left[who][2], 4))
    old = sum(g.stat().st_size for g in (to / f"{who}.wav" for who in wrote - done) if g.exists())  # makes room, one file after the other
    if left and min(sum(need), sum(need) - old + max(need)) * 1.05 > shutil.disk_usage(to).free:
        raise SystemExit(f"There is not enough room in {to}: this needs {sum(need) / 1e9:.1f} GB.")
    kept["wrote"] = sorted(wrote | set(use))
    if (to.parent / "results.json").exists():
        kept["unchecked"] = True
    save(to, kept)  # before the first file changes, and after each one: a run that broke off goes on with the next
    for who in wrote - set(use):
        (to / f"{who}.wav").unlink(missing_ok=True)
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
        kept["people"][who] = people[who]
        save(to, kept)
    kept["wrote"] = sorted(use)
    save(to, kept)
    note.write_text(json.dumps(starts), encoding="utf-8")
    return to
