"""What new_service.py needs: bringing the tracks to this computer, and the names and roles from the service before."""

import os
import re
import shutil
from datetime import datetime
from pathlib import Path

from . import setup_file

SITE = "recordings site"
LOOK = 1 << 20  # bytes


def places(site, keep):
    """(report folder of the last service or None, the folder that keeps the recordings, the folder of the site)"""
    keep = Path(keep).expanduser().resolve() if keep else None
    site = Path(site).expanduser().resolve() if site else (keep or Path.home() / "Recordings") / SITE
    last = None
    if (site / "site.txt").is_file():
        from . import website

        last = next((r for _, r in website.Site(site).services if (r / "results.json").is_file()), None)
    return last, keep or (last.parent if last else site.parent), site


def _files(source):
    return [source] if source.is_file() else [t.path for t in setup_file.find_tracks(source)]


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


def bring(source, keep, label, say=print):
    """
    copies the tracks from a drive that will be unplugged. Tracks that are on this computer already stay where they are. Never writes over
    a file: it may be the only copy of another recording
    """
    keep.mkdir(parents=True, exist_ok=True)
    if _same_drive(source, keep):
        say(f"  They are on this computer already: {source}")
        return source
    files, to = _files(source), keep / (re.sub(r'[<>:"/\\|?*]+', " ", label).strip(" .") or source.stem)
    home = to if source.is_dir() else keep
    todo = [(f, home / (f.name if source.is_dir() else to.name + f.suffix)) for f in files]
    for f, g in todo:
        if g.exists() and not _same(f, g):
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
    return home if source.is_dir() else todo[0][1]


def remembered(conf):
    """{file name: (role, name)} of an earlier setup.txt, whose tracks may be gone by now"""
    out, part = {}, None
    for line in map(str.strip, Path(conf).read_text(encoding="utf-8-sig").splitlines()):
        if re.fullmatch(r"\[\w+\]", line):
            part = line[1:-1].lower()
        elif part == "tracks" and line and not line.startswith("#"):
            left, _, right = line.rpartition(" = ")
            role, _, name = right.partition(",")
            if left and role.strip().lower() in setup_file.ROLES:
                out[left.strip()] = (role.strip().lower(), name.strip())
    return out


def carry(tracks, old):
    """gives every track the role and name it had last time; returns the tracks that were not there then. A mixer names its files the
    same way every time, except for a number or a date in front or behind"""
    bare = lambda label: setup_file.pretty(Path(label).stem).casefold()
    once = lambda names: {k for k in names if names.count(k) == 1}
    safe = once([bare(t.label) for t in tracks]) & once([bare(k) for k in old])
    by, new = {bare(k): v for k, v in old.items()}, []
    for t in tracks:
        was = old.get(t.label) or (by.get(bare(t.label)) if bare(t.label) in safe else None)
        if was:
            t.role, t.name = was[0], was[1] or t.name
        else:
            new.append(t.label)
    return new


def write_setup(conf, tracks, last, stream=None):
    """setup.txt with what was known last time; returns the tracks nobody knows yet"""
    T = setup_file.find_tracks(tracks)
    old = remembered(last / "setup.txt") if last and (last / "setup.txt").is_file() else {}
    new = carry(T, old)
    conf.parent.mkdir(parents=True, exist_ok=True)
    s = setup_file.Setup(T, setup_file.find_songs(T), Path(stream).expanduser().resolve() if stream else None)
    setup_file.write(conf, s, "The names and roles come from the service before." if old else "")
    return new


def show(conf, tracks, new=()):
    s = setup_file.load(conf, tracks)
    w, n = max(len(t.label) for t in s.tracks), max(len(t.name) for t in s.tracks)
    rows = [f"  {t.label:{w}}  {t.name:{n}}  {t.role}" + ("   <- new, not in the service before" if t.label in new else "") for t in s.tracks]
    return "\n".join(rows + [""] + [f"  {setup_file.clock(q.start)}-{setup_file.clock(q.end)}  {q.title}" for q in s.songs])


def ask(conf, tracks, read=input, say=print):
    """the one question. A wrong name would show one person's voice to another, so somebody has to look"""
    say("\nEvery person sees only the track with their own name, so the names have to be right.")
    say(f"Did somebody else sing this time, or is a song missing or without a title? Fix it in this file and save it:\n  {conf}")
    while True:
        read("Press Enter when everything above, or in the file, is right. ")
        try:
            say(show(conf, tracks))
            return
        except SystemExit as e:
            say(f"{e}\nFix that line and save the file.")
