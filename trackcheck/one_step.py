"""What new_service.py needs: bringing the tracks to this computer, and the names and roles from the service before."""

import difflib
import os
import re
import shutil
from datetime import datetime
from pathlib import Path

from . import audio, recording, setup_file, songs
from .setup_file import nfc

SITE = "recordings site"
LOOK = 1 << 20  # bytes


def places(site, keep, source):
    """(report folder of the last service or None, the folder that keeps the recordings, the folder of the site)"""
    if not site and not keep and (source.parent / SITE / "site.txt").is_file():  # where make_site.py puts it
        site = source.parent / SITE
    keep = Path(keep).expanduser().resolve() if keep else None
    site = Path(site).expanduser().resolve() if site else (keep or Path.home() / "Recordings") / SITE
    last = None
    if (site / "site.txt").is_file():
        from . import website

        last = next((r for _, r in website.Site(site).services if (r / "results.json").is_file()), None)
    return last, keep or (last.parent if last else site.parent), site


def _files(source):
    return [source] if source.is_file() else sorted(filter(setup_file.is_track, source.iterdir()))


def _same(a, b):
    """is b a copy of a? The size, and a look at the middle and the end: two recordings of one length differ there"""
    size = a.stat().st_size
    if b.stat().st_size != size:
        return False
    with open(a, "rb") as f, open(b, "rb") as g:
        for at in (size // 2, max(0, size - LOOK)):
            f.seek(at), g.seek(at)
            if f.read(LOOK) != g.read(LOOK):
                return False
    return True


def _same_drive(a, b):
    return a.stat().st_dev == b.stat().st_dev


def day(source):
    """the day the recording was made, as the label on the site"""
    d = datetime.fromtimestamp(max(f.stat().st_mtime for f in _files(source)))
    return f"{d:%A, %B} {d.day}, {d.year}"


def bring(source, keep, label, say=print, stream=None):
    """
    copies the tracks from a drive that will be unplugged. Tracks that are on this computer already stay where they are. Never writes over
    a file: it may be the only copy of another recording. stream: the finished mix that was given with --stream
    """
    keep.mkdir(parents=True, exist_ok=True)
    if _same_drive(source, keep):
        say(f"  They are on this computer already: {source}")
        return source
    files, to = _files(source), keep / (re.sub(r'[<>:"/\\|?*]+', " ", label).strip(" .") or source.stem)
    home = to if source.is_dir() else keep
    todo = [(f, home / (f.name if source.is_dir() else to.name + f.suffix)) for f in files]
    there = {t.name for t in home.iterdir() if setup_file.is_track(t)} if source.is_dir() and home.is_dir() else set()
    other = there and not there & {f.name for f in files}  # a mixer with the time in its names: the evening next to the morning
    old = [(f, g) for f, g in todo if g.exists()]
    differ = [f.name for f, g in old if not _same(f, g)]
    if differ and 2 * (len(old) - len(differ)) > len(there):  # most are the same, not just one: a silent channel can be, in two recordings
        raise SystemExit(
            f"Not the same on the drive as in {home}: {', '.join(differ)}. Nothing was written over.\n"
            "If they were exported again, copy them from the drive into that folder yourself and run the same command again.\n"
            "If you repaired them in that folder, give that folder instead of the drive.\n"
            "If this is another recording, give it another name with --label."
        )
    if other or differ:
        raise SystemExit(f"Another recording is in {home} already, and nothing of it is written over. Give this one another name with --label.")
    left = [(f, g) for f, g in todo if not g.exists()]
    size = sum(f.stat().st_size for f, _ in left)
    if size * 1.05 > shutil.disk_usage(keep).free:
        raise SystemExit(f"There is not enough room in {keep}: the tracks need {size / 1e9:.1f} GB.")
    home.mkdir(exist_ok=True)
    for n, (f, g) in enumerate(left, 1):
        say(f"  Copying {n} of {len(left)}: {f.name}")
        part = g.with_name(g.name + ".part")
        shutil.copyfile(f, part)
        if part.stat().st_size != f.stat().st_size:
            raise SystemExit(f"{f.name} didn't arrive whole. Check the drive and run this again.")
        shutil.copystat(f, part)
        os.replace(part, g)
    say(f"  The tracks are in {home if source.is_dir() else todo[0][1]}. Nothing was deleted from the drive.")
    more = unread(source, stream)
    if more:
        say(f"  {more}")
    return home if source.is_dir() else todo[0][1]


def remembered(conf, labels=()):
    """
    {file name: (role, name)} of an earlier setup.txt, whose tracks may be gone by now. labels: the files of today. A line that begins with #
    was switched off by somebody, unless one of them is called that
    """
    out, part, was = {}, None, None
    for line in map(str.strip, setup_file.typed(conf).splitlines()):
        if re.fullmatch(r"\[\w+\]", line):
            part = line[1:-1].lower()
        elif line.startswith(setup_file.ASK + setup_file.NOTHING):
            was = line.rstrip(").").rpartition("(")[2]  # this microphone was off that day, but it is still theirs
        elif part == "tracks" and line and (not line.startswith("#") or nfc(line.rpartition(" = ")[0].strip()) in labels):
            left, _, right = line.rpartition(" = ")
            role, _, name = right.partition(",")
            role = was if was in setup_file.ROLES and role.strip().lower() == "skip" else role.strip().lower()
            if left and role in setup_file.ROLES:
                out[nfc(left.strip())] = (role, nfc(name.strip()))
            was = None
    return out


def lent(file, role, name):
    """a drummer's name on a track such as Kick.wav. It says nothing about a file that is called like the drummer, who may sing this time"""
    return role == "drums" and setup_file.pretty(Path(file).stem).casefold() != name.casefold()


def everybody(site, labels=()):
    """{name: role} of all who are on the site, for people who were not there last time. The newest service that has somebody says the role"""
    from . import website

    out, seen = {}, set()
    for _, r in website.Site(site).services if (site / "site.txt").is_file() else ():
        if (r / "results.json").is_file() and (r / "setup.txt").is_file():
            for file, (role, name) in remembered(r / "setup.txt", labels).items():
                if name and role != "skip" and not lent(file, role, name) and name.casefold() not in seen:  # skip: they were left out that day
                    seen.add(name.casefold())
                    out[name] = role
    return out


def near(name, names):
    """the one of `names` that is spelled nearly the same, such as Keyboard for Keybord. Vox 1 and Vox 2 are two people"""
    number = lambda n: re.findall(r"\d+", n)
    low = {n.casefold(): n for n in names if number(n) == number(name) and n.casefold() != name.casefold()}
    found = difflib.get_close_matches(name.casefold(), low, 1, 0.75)
    return low[found[0]] if found else None


def carry(tracks, old, known=()):
    """gives every track the role and name it had last time; returns the tracks that were not there then. A mixer names its files the
    same way every time, except for a number or a date in front or behind. A name that is only nearly the same gets a question mark, because
    Anna is not always Hanna. known: more names that are in use, or {name: role}"""
    bare = lambda label: setup_file.pretty(Path(label).stem).casefold()
    once = lambda names: {k for k in names if names.count(k) == 1}
    safe = once([bare(t.label) for t in tracks]) & once([bare(k) for k in old])
    by, left, new = {bare(k): v for k, v in old.items()}, [], []
    for t in tracks:
        was = old.get(t.label) or (by.get(bare(t.label)) if bare(t.label) in safe else None)
        if was:
            t.role, t.name = was[0], was[1] or t.name
        else:
            left.append(t)
    more = known if isinstance(known, dict) else dict.fromkeys(known)
    names = {name.casefold(): (role, name) for role, name in [(r, n) for n, r in more.items()] + [v for file, v in old.items() if not lent(file, *v)]}
    for t in [t for t in left if t.name.casefold() in names]:
        role, t.name = names[t.name.casefold()]
        t.role = role or t.role
        left.remove(t)
    here = {t.name.casefold() for t in tracks if t not in left}
    free = {spelled: v for v in names.values() for spelled in (v[1], *(bare(k) for k in old if old[k] == v)) if v[1].casefold() not in here}
    free.update({bare(k): v for k, v in old.items() if v[1] and lent(k, *v) and v[1].casefold() not in here})  # only by the name of the file
    for t in left:
        like = near(t.name, free)
        if like:
            role, name = free[like]
            t.role, t.name, t.ask = role or t.role, f"{name}?", f"Nearly the same as {name}, a name you have already. Is it the same?"
        else:
            new.append(t.label)
    return new


def write_setup(conf, tracks, last, stream=None, known=()):
    """setup.txt with what was known last time; returns the tracks nobody knows yet"""
    T = setup_file.find_tracks(tracks)
    old = remembered(last / "setup.txt", {t.label for t in T}) if last and (last / "setup.txt").is_file() else {}
    new = carry(T, old, known)
    setup_file.stop_at_broken(t.path for t in T if t.role != "skip")  # somebody may sing into a microphone that is called Room
    conf.parent.mkdir(parents=True, exist_ok=True)
    s = setup_file.Setup(T, songs.find(T), stream)
    setup_file.write(conf, s, "The names and roles come from the service before." if old else "")
    return new


def unread(source, *mix):
    """one sentence about the files of the folder that hold sound but can't be a track, such as one from a phone, "" without any. Not the mix"""
    files = sorted(source.iterdir()) if source.is_dir() else []
    some = [nfc(f.name) for f in files if f.suffix.lower() in audio.CONVERT and not f.name.startswith(".") and f.resolve() not in mix]
    if not some:
        return ""
    it, track = ("it is", "it is one of the tracks") if len(some) == 1 else ("they are", "a track is among them")
    return f"Not read, because {it} not wav, aif or flac: {', '.join(some)}. If {track}, export it again."


def left_out(setup, source, stream=None, folder=None):
    """what to say about the files of the folder that are in no line of setup.txt, broken ones too, "" without any. Nothing silent, and not the
    mix, the one in setup.txt or the one that was given with --stream. folder: where the files are, when source holds the joined takes"""
    used, mix = {t.path for t in setup.tracks}, [setup.stream and setup.stream.resolve(), stream]
    some = [t for t in setup_file.known_tracks(source) if t.path not in used and t.channel is None and t.path.resolve() not in mix]
    some = [t.label for t in some if not setup_file.channels(t.path) or recording.measure(t)[0]["loud"] >= recording.NOTHING]
    more = unread(Path(folder or source), *mix)
    if not some:
        return more
    it, more = "it is" if len(some) == 1 else "they are", more and f"{more} "
    return f"{more}In the folder but not in setup.txt, so {it} left out: {', '.join(some)}. Add a line for each, with the role skip if that is right."


def show(conf, tracks, new=(), guesses=True, stream=None, folder=None):
    """what is in setup.txt, with the questions. guesses=False: somebody has looked at it, so a name that is still a guess stops. stream: the
    finished mix that was given with --stream, so the one in the file may be gone. folder: as in left_out()"""
    s = setup_file.load(conf, tracks, guesses, mix=not stream)
    w, n = max(len(t.label) for t in s.tracks), max(len(t.name) for t in s.tracks)
    why = lambda x: f"   <- {x.ask}" if x.ask and guesses else ""
    rows = [f"  {t.label:{w}}  {t.name:{n}}  {t.role}" + ("   <- new, not in the service before" if t.label in new else why(t)) for t in s.tracks]
    more = left_out(s, tracks, stream, folder)
    return "\n".join(rows + [f"\n  {more}"] * bool(more) + [""] + [f"  {setup_file.clock(q.start)}-{setup_file.clock(q.end)}  {q.title}{why(q)}" for q in s.songs])


def answer(conf, track, yes):
    """writes down whether a track is the person it was taken for"""
    name = track.name.rstrip("?") if yes else setup_file.pretty(Path(track.label).stem)
    lines = setup_file.typed(conf).splitlines()
    for i, line in enumerate(lines):
        if nfc(line.rpartition(" = ")[0].strip()) == track.label:
            role = track.role if yes else setup_file.guess_role(name)
            lines[i] = f"{line.rpartition(' = ')[0]} = {role}, {name}"
            if lines[i - 1].startswith(setup_file.ASK):
                lines[i - 1] = "#"
    Path(conf).write_text("\n".join(lines) + "\n", encoding="utf-8")


def _yes(read, question):
    said = ""
    while said not in ("y", "n"):
        said = read(f"{question} y or n: ").strip().lower()[:1]
    return said == "y"


def section(lines, name):
    """(first line, line after the last) of one part of setup.txt"""
    begin = next((i for i, line in enumerate(lines) if line.strip().lower() == f"[{name}]"), len(lines)) + 1
    return begin, next((i for i in range(begin, len(lines)) if re.match(r"\s*\[\w+\]\s*$", lines[i])), len(lines))


def numbered(lines):
    """Song 1, Song 2, ... in order again; a title somebody wrote stays"""
    out, k = [], 0
    for line in lines:
        k += bool(re.match(r"\s*[\d:.]+\s*[-–]", line))
        out.append(re.sub(r"^(\s*[\d:.]+\s*[-–]\s*[\d:.]+\s+)Song \d+(?=\s*(\{\d+\})?\s*$)", lambda m: f"{m[1]}Song {k}", line))
    return out


def part_songs(conf, read):
    """asks at every rest whether a new song starts there, and writes the songs down that way. Returns how often it asked"""
    lines = setup_file.typed(conf).splitlines()
    begin, until = section(lines, "songs")
    out, doubt, asked = [], "", 0
    for line in lines[begin:until]:
        song = re.match(r"\s*([\d:.]+)\s*[-–]\s*([\d:.]+)(.*)", line)
        if line.startswith(setup_file.ASK):
            doubt = line[len(setup_file.ASK) :]
            continue
        if not song or not doubt:
            out.append(line)
            continue
        start, end, title = song.groups()
        rests = re.findall(r"stops? (?:from ([\d:]+) to|at) ([\d:]+)\. Are these two songs\?", doubt)
        new = re.search(r"[^.?]* stops? (?:from|at) [^.]*\. Is this a new song\?", doubt)
        rest = re.sub(r"\s*[^.?]* stops? (?:from|at) [^.]*\. (Are these two songs|Is this a new song)\?", "", doubt).strip()
        asked += len(rests) + bool(new)
        before = next((i for i in range(len(out) - 1, -1, -1) if re.match(r"\s*[\d:.]+\s*[-–]", out[i])), None)
        if new and before is not None and not _yes(read, f"{title.strip()} at {start}. {new[0].strip()}"):
            # one song with the line before, and the rests inside this line are still to be asked. It isn't a short one any more
            start, title = re.match(r"\s*([\d:.]+)\s*[-–]\s*[\d:.]+(.*)", out.pop(before)).groups()
            if before and out[before - 1].startswith(setup_file.ASK):
                rest = f"{out.pop(before - 1)[len(setup_file.ASK) :].replace(songs.LATER, '')} {rest}"
            rest = re.sub(r"Only \d+ seconds long\. Is it a song\?\s*", "", rest).strip()
        pieces = []
        for stop, go in rests:
            when = f"from {stop} to {go}" if stop else f"at {go}"
            if _yes(read, f"{title.strip()}: nobody sings, no bass and no drums {when}. Does a new song start at {go}?"):
                pieces.append(f"{start}-{stop or go}{title}")
                start = go
        if pieces and songs.LATER in rest:  # that is about the end of the last one
            rest = rest.replace(songs.LATER, "").strip()
            pieces.append(setup_file.ASK + songs.LATER)
        out += [setup_file.ASK + rest] if rest else []
        out += [*pieces, f"{start}-{end}{title}"]
        doubt = ""
    if asked:
        Path(conf).write_text("\n".join(lines[:begin] + numbered(out) + lines[until:]) + "\n", encoding="utf-8")
    return asked


def ask(conf, tracks, read=input, say=print, stream=None, folder=None):
    """the one question. A wrong name would show one person's voice to another, so somebody has to look"""
    say("\nEvery person sees only the track with their own name, so the names have to be right.")
    try:
        guesses = [t for t in setup_file.load(conf, tracks, True, mix=not stream).tracks if t.name.endswith("?")]
        for t in guesses:
            answer(conf, t, _yes(read, f"Is {t.label} the same as {t.name.rstrip('?')}?"))
        if part_songs(conf, read) or guesses:
            say("\n" + show(conf, tracks, stream=stream, folder=folder))
    except SystemExit:
        pass  # a line can't be read; that is said below
    say("The songs are a guess: look at the start and the end of each one.")
    say(f"Did somebody else sing this time, or is a song missing or without a title? Fix it in this file and save it:\n  {conf}")
    while True:
        read("Press Enter when everything above, or in the file, is right. ")
        try:
            say(show(conf, tracks, guesses=False, stream=stream, folder=folder))
            return
        except SystemExit as e:
            say(f"{e}\nFix that line and save the file.")
