"""The private site: a leader hears everyone, everyone else hears only themselves. Plain files, so any web host can hold it.

upload/index.html            the leader's page, locked with a password (AES-GCM, key made from the password)
upload/p/KEY/index.html      one person's page, with the addresses of that person's own sound files and nothing else
upload/a/KEY.m4a             one track of one song
upload/p/KEY/KEY.html        a practice page of that person, if make_practice.py was run
upload/c/KEY.mp3             one off note, as sung or in tune
upload/r/KEY/singers.html    the reports, known only to the leader's page
upload/a/index.html          empty, as in c, p and r, so that no web server lists what is in these folders

There is no server to ask who someone is. What protects a page or a sound is its address: every KEY is 32 letters that nobody can
guess, made from the secret in secret.txt, and no page names an address that its reader isn't allowed to have.
"""

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import shutil
import subprocess
import time
import unicodedata
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

import numpy as np

from . import NOTE_NAMES, answers, audio, busy, fair, leader_notes, overtime, parts, practice_page, setup_file, spell, takes, unchanged, website_page
from .check import HELD, R48, Sources

ROUNDS = 600_000  # of PBKDF2-SHA256, to make guessing the password slow
LETTERS = "abcdefghjkmnpqrstuvwxyz23456789"
ALL, STREAM = "everyone", "stream"
MANY = 40  # sung notes a song needs before it is compared or split into parts
WARN = 14  # days before a service is due to be deleted from which it is said
HEAD = """\
# Change what you like here, then run make_site.py again.
#
# [site]      title, and the leader's password (12 characters or more: anyone who finds the address can try passwords on it)
#             languages = English, Russian   lets everyone read the pages in either one
# [services]  what the service is called on the site = its report folder. The first one is shown first. Delete a line to take it off.
#             The first one counts as the latest: pages say "more than the service before" from top to bottom. An older one belongs further down.
# [links]     a person = a number. Everyone starts at 1. Raise the number to make that person's old link stop working.
#             The number of a line that was deleted is not forgotten: that person's old link stays dead.
# [added]     the day a service was put on the site.
# A line that starts with # does nothing, and it stays here. A name that starts with # has a \\ in front of it here: \\#2 Youth night
#
# Nothing is ever deleted unless you ask for it. To have every service taken off the site some time after it was added, write under [site]:
#   delete after = 90 days
# make_site.py and the site tell you two weeks before, and make_site.py asks before it deletes anything.
"""


# ---- the site's own files: site.txt and secret.txt ------------------------------------------------------------------------


def patient(do):
    """on Windows nothing can be done to a file that another program has open, and a virus scanner has it only for a moment"""
    for wait in (0.1, 0.3, 0.6, 1, 0):
        try:
            return do()
        except PermissionError:
            if not wait:
                raise
            time.sleep(wait)


def replace(file, text):
    """writes a file in one go: the page with the notes may read it at the same moment, and half of site.txt has no password and no links"""
    part = file.with_name(file.name + ".part")
    part.write_text(text, encoding="utf-8")
    os.chmod(part, 0o600)
    try:
        patient(lambda: part.replace(file))
    except PermissionError:
        part.unlink(missing_ok=True)
        raise


def free(files):
    """stops before anything is changed when another program has one of these files open: Windows lets nobody rename or delete it then"""
    try:
        for f in filter(Path.is_file, files):
            patient(lambda f=f: os.rename(f, f))  # refused there, and does nothing elsewhere
    except PermissionError as e:
        raise SystemExit(f"{busy(e)}\nNothing was deleted yet, and no link was changed.") from None


def files(site):
    """everything that is written, renamed or deleted when a service leaves the site or a link changes"""
    own = ("site.txt", "notes.txt", "notes.txt.before", "answers.txt", "answers.txt.before", "Open on this computer.html")
    return [*(site.folder / f for f in own), *(site.folder / "cache").glob("*"), *site.up.rglob("*")]


hide = lambda name: "\\" + name if re.match(r"\\*#", name) else name  # a line in site.txt that starts with # is a comment


def halves(line, path):
    """a line of site.txt in two. " = " may be in a name, and in the path of a report too: that one begins at the top of the disk"""
    at = [m.start() for m in re.finditer("(?= = )", line)]
    top = [k for k in at if path and (line[k + 3 :].startswith(("~/", "~\\")) or Path(line[k + 3 :].lstrip('"')).is_absolute())]
    cut = (top[:1] or at[-1:] or [len(line)])[0]
    return re.sub(r"^\\(?=\\*#)", "", line[:cut].strip()), line[cut + 3 :].strip()


def origin(report, found):
    """what tells a recording apart besides its notes: the day and time of its takes, when a mixer named the files, and the fingerprints of the tracks"""
    used, source = found.get("sources", []), Path(found.get("source", ""))
    if source == report / "joined":
        return dict(joined=True, takes=[t[0] for t in takes.read(source).get("takes", [])], files=[])
    big = used and used[0].get("channel") is not None  # one file with many channels: its name is not in the labels
    names = [f.stem for f in (source, *source.glob("*")) if setup_file.is_track(f)] if big else [Path(q["label"]).stem for q in used]
    made = {"_".join(m.groups()[1:]) for m in map(takes.NAME.fullmatch, names) if m}
    return dict(joined=False, takes=[*made] * (len(made) == 1), files=[q["fingerprint"] for q in used])  # an export can go over a minute: no takes


def another(state, service, report):
    """Is the report in this place about another recording than at the last run? Not the files tell it, because all of them are new when every track
    was exported again, but the long notes: they stay at their times. Nearly, because the pitch is read every 0.02 seconds from the start of a song.
    A few notes are not enough to say it. A part that is no song now or wasn't one then says nothing, and when no song is at its time any more the
    files have to tell it. One more take moves all notes, but the takes of a mixer have a day and a time"""
    rows, f = state.get("held", {}).get(service), report / "results.json"
    found = setup_file.finished(report) if rows and f.is_file() else None
    if not found:
        return False
    old, new = state.get("origin", {}).get(service, dict(joined=False, takes=[], files=[])), origin(report, found)
    differ = lambda what: bool(old[what] and new[what]) and not {*old[what]} & {*new[what]}
    if new["joined"] or old["joined"] and new["takes"]:
        return differ("takes")
    spans = [g["span"] for s in state["data"] if s["id"] == service for g in s["songs"]], [(g["start"], g["end"]) for g in found["songs"]]
    both = lambda L: np.array([t for t in L if all(any(a <= t[0] < b for a, b in q) for q in spans)])
    was, now = [r[2:4] for r in rows], [(u["a"], u["b"]) for u in found["voice_notes"] + found["melody_notes"] if u["len"] >= HELD]
    a, b = both(was), both(now)
    near = lambda a, b: np.mean([np.abs(b - t).max(1).min() < 0.015 for t in a])
    if min(len(was), len(now)) < 10:
        return False
    return max(near(a, b), near(b, a)) < 0.1 if min(len(a), len(b)) >= 10 else differ("files")


class Site:
    def __init__(self, folder):
        self.folder, self.up = Path(folder), Path(folder) / "upload"
        self.title, self.password = "Our recordings", "-".join("".join(secrets.choice(LETTERS) for _ in range(4)) for _ in range(3))
        self.services, self.links, self.languages, self.added, self.days = [], {}, "English", {}, None
        self.gone = set()  # services that were deleted in this run, until put_away()
        self.news = [[], []]  # people with a new link and services that were deleted, until the pages say so: see catch_up()
        self.remarks = defaultdict(list)  # lines of site.txt with a # in front, by their part: somebody's own words, or a service that is switched off
        self.copied = set()  # notes.txt and answers.txt, once they were changed in this run: see rewrite()
        self.conf, self.kept = self.folder / "site.txt", self.folder / "cache" / "links"
        self.last = json.loads(self.kept.read_text(encoding="utf-8")) if self.kept.is_file() else {}  # numbers of lines that are gone from site.txt
        if self.conf.exists():
            self.load()
        elif self.up.exists() or any((self.folder / f).exists() for f in ("results.json", "setup.txt", "cache")):
            raise SystemExit(f"{self.folder} holds something else already. Give the site a folder of its own, because it deletes old pages in it.")
        f = self.folder / "secret.txt"
        if not f.exists():
            self.folder.mkdir(parents=True, exist_ok=True)
            f.write_text(secrets.token_hex(32), encoding="ascii")
            os.chmod(f, 0o600)
        self.secret = bytes.fromhex(f.read_text(encoding="ascii").strip())

    def load(self):
        part = None
        for n, raw in enumerate(setup_file.typed(self.conf).splitlines(), 1):
            line = raw.strip()
            person = part == "links" and re.fullmatch(r"#.* = \d+", line)  # somebody can be called "#4", and a link that was taken back stays dead
            if not line or line.startswith("#") and not person:
                if line and part:  # what stands above the first part is HEAD
                    self.remarks[part].append(line)
                continue
            if re.fullmatch(r"\[\w+\]", line):
                part = line[1:-1].lower()
                continue
            left, right = (q.strip() for q in line.partition("=")[::2]) if part == "site" else halves(line, part == "services")
            if not left or not right:
                raise SystemExit(f"site.txt line {n}: write it as: something = something")
            if part == "site" and left in ("title", "password", "languages"):
                setattr(self, left, right)
            elif part == "site" and left == "delete after":
                m = re.fullmatch(r"(\d+)( days?)?", right)
                if not m or int(m[1]) < 1:
                    raise SystemExit(f"site.txt line {n}: write it as: delete after = 90 days")
                self.days = int(m[1])
            elif part == "added":
                try:
                    self.added[left] = date.fromisoformat(right)
                except ValueError:
                    raise SystemExit(f"site.txt line {n}: write the day as 2030-01-06") from None
            elif part == "services":
                self.services.append((left, Path(setup_file.unquoted(right)).expanduser()))  # Windows puts quotes around a path that is copied
            elif part == "links" and right.isdigit():
                name = setup_file.nfc(left)
                self.links[name] = max(int(right), self.links.get(name, 0))  # two lines for one person: a link that was taken back stays dead
            else:
                raise SystemExit(f"site.txt line {n}: this line doesn't belong here: {line}")
        if len(self.password) < 12:
            raise SystemExit("site.txt: the password needs 12 characters or more. Anyone who finds the address can try passwords on it.")
        if self.languages not in ("English", "English, Russian"):
            raise SystemExit("site.txt: languages is either English or English, Russian")
        labels = [a for a, _ in self.services]
        if len(set(labels)) < len(labels):
            raise SystemExit("site.txt: two services have the same name. Give each its own.")

    def save(self):
        rows = [HEAD, "[site]", f"title = {self.title}", f"password = {self.password}", f"languages = {self.languages}"]
        rows += [f"delete after = {self.days} days"] * bool(self.days) + self.remarks["site"] + ["", "[services]"]
        rows += [f"{hide(a)} = {b}" for a, b in self.services] + self.remarks["services"]
        rows += ["", "[links]"] + [f"{hide(a)} = {b}" for a, b in self.links.items()] + self.remarks["links"]
        on = [a for a, _ in self.services]
        off = {halves(re.sub(r"^#+\s*", "", q), True)[0] for q in self.remarks["services"]} - {*on}  # switched off: its day counts when it comes back
        rows += ["", "[added]"] + [f"{hide(a)} = {self.added.setdefault(a, date.today())}" for a in [*on, *sorted(off & {*self.added})]]
        rows += self.remarks["added"]
        replace(self.conf, "\n".join(rows) + "\n")
        self.last = {**self.last, **self.links}
        self.kept.parent.mkdir(exist_ok=True)
        replace(self.kept, json.dumps(self.last, ensure_ascii=False))

    @property
    def more(self):
        return website_page.russian() if "Russian" in self.languages else ""

    def key(self, *what):
        h = hmac.new(self.secret, json.dumps(what, ensure_ascii=False).encode(), hashlib.sha256).digest()
        return base64.b32encode(h).decode().lower()[:32]

    def id(self, report):
        """the short name of a service in cache/state. It stays when the service gets another name"""
        return self.key("service", str(report))[:8]

    def short(self, name):
        """what the pages call a person. It doesn't depend on who else is on the site: a page that is still open, and answers that are still
        on a phone, know a track by it when the next service is there. It says nothing about the person's link"""
        return f"p{self.key('id', name)[:8]}"

    def number(self, name):
        """how many links a person has had. site.txt says it, also when somebody made it smaller there. Without a line it is the last one from there,
        because a link that was taken back must not open again"""
        return self.links.get(name, self.last.get(name, 1))

    def person(self, name):
        name = setup_file.nfc(name)
        return self.key("person", name, self.number(name))

    def replaced(self, report):
        """does this folder hold another recording than the one that is on the site?"""
        f = self.folder / "cache" / "state"
        return f.is_file() and another(json.loads(f.read_text(encoding="utf-8")), self.id(report), report)

    def add(self, report, label=None):
        """returns the name of a service that is new here"""
        report = Path(report).expanduser().resolve()
        if not (report / "results.json").is_file():
            raise SystemExit(f"{report} is not a finished report. Run analyze.py first and give the folder it wrote.")
        at = next((i for i, (_, r) in enumerate(self.services) if r == report), None)
        label = re.sub(r"\s+", " ", label).strip() if label else None
        was, report = self.services[at] if at is not None else (None, report)  # as it is written in site.txt: for Windows e:\week and E:\Week are one folder
        if was and (not label or re.fullmatch(re.escape(label) + r"( \(\d+\))?", was)):  # the same command again: the second of a day stays (2)
            return
        if was and self.replaced(report):
            raise SystemExit(
                f"The folder of \"{was}\" holds another recording now: {report}\n"
                f"If you moved its report, write the new folder in {self.conf}, and run analyze.py on its tracks if you moved them too. "
                f"If it is gone, delete its line there. Then run this again. If it is the same recording, only cut or exported again, add --label \"{was}\": "
                "what was written about it gets a # in front then, because its times are others now."
            )
        label = label or re.sub(r"\s*report$", "", report.name) or "Recording"
        taken, name, n = {a for a, _ in self.services}, label, 2
        while name in taken:
            name, n = f"{label} ({n})", n + 1
        if was:
            self.services[at] = (name, report)
            if was in self.added:
                self.added[name] = self.added[was]  # a new name doesn't start the days again
            return
        self.services.insert(0, (name, report))
        self.added[name] = date.today()
        return name

    def until(self, label):
        """the day a service is due to be deleted, None when nothing is"""
        return self.added.get(label, date.today()) + timedelta(self.days) if self.days else None

    def due(self, today=None):
        """[(label, day)] of what should be deleted by now, and of what comes up within two weeks"""
        today, rows = today or date.today(), [(a, self.until(a)) for a, _ in self.services] if self.days else []
        return [q for q in rows if q[1] <= today], [q for q in rows if today < q[1] <= today + timedelta(WARN)]

    def take_off(self, labels):
        """the next build deletes their sounds and pages from the upload folder. The reports and the tracks are not touched"""
        self.gone |= set(labels)
        self.services = [q for q in self.services if q[0] not in labels]
        self.added = {a: d for a, d in self.added.items() if a not in labels}


# ---- sound ----------------------------------------------------------------------------------------------------------------


def gate(x, rate):
    """how loud a track is while it is on (dB), and the loudness of every half second"""
    n = rate // 2
    L = 10 * np.log10((x[: len(x) // n * n].reshape(-1, n) ** 2).mean(1) + 1e-12) if len(x) >= n else np.full(1, -120.0)
    on = L[L > max(np.percentile(L, 95) - 20, -75)]
    return (10 * np.log10(np.mean(10 ** (on / 10))) if len(on) else -120.0), L


def encode(x, out):
    part = out.with_suffix(".part.m4a")
    cmd = [audio.ffmpeg(), "-v", "error", "-y", "-f", "f32le", "-ar", str(R48), "-ac", "1", "-i", "-"]
    cmd += ["-af", "alimiter=limit=0.89:level=disabled", "-c:a", "aac", "-b:a", "112k", "-movflags", "+faststart", str(part)]
    subprocess.run(cmd, input=x.astype(np.float32).tobytes(), check=True)
    part.replace(out)


def wave(x, n=240):
    """the drawn wave: 240 letters, 0 to z"""
    w = np.array([np.sqrt(np.mean(q**2)) if len(q) else 0 for q in np.array_split(x, n)])
    w = (w / max(w.max(), 1e-6)) ** 0.7
    return "".join("0123456789abcdefghijklmnopqrstuvwxyz"[min(35, int(v * 36))] for v in w)


# ---- one service ----------------------------------------------------------------------------------------------------------


def dots(found, who, song):
    """every held note of one person in one song, as the chart needs it, the times of places that go wrong every time, and how many
    notes count: [seconds into the song, cents off, note, length, state, key number]. The unclear ones don't count"""
    start = found["songs"][song]["start"]
    Q = [u for u in found["voice_notes"] + found["melody_notes"] if u["who"] == who and u["song"] == song and u["len"] >= HELD]
    at = lambda t: round(t - start, 1)
    D = [[at(u["a"]), round(u["off"]), spell(NOTE_NAMES[u["target"] % 12], u.get("key")), round(u["len"], 1), u["state"], u["target"]] for u in Q]
    again = [[at(t[0]) for t in q["times"]] for q in found["places"] if q["who"] == who and q["song"] == song]
    out = dict(dots=D, held=len(fair.clear(Q)), marks=[d[:4] for d in D if d[4] == 1])
    tune = {n: u["clips"] for n, u in enumerate(Q) if u.get("clips")}
    return dict(out, **({"again": again} if again else {}), **({"tune": tune} if tune else {}))


def split(sung, start):
    """two notes at once in one part: [seconds into the song, names, their note, other names, their note]"""
    note = lambda q, n: spell(NOTE_NAMES[q["keys"][n] % 12], q["key"])
    return [[round(q["a"] - start, 1), q["notes"][0], note(q, 0), q["notes"][1], note(q, 1)] for q in parts.strays(sung)]


def from_file(t):
    """Did nobody type this name? It is made from the name of the file, and in one big file from the number of the channel, such as Channel 9"""
    bare = lambda name: setup_file.pretty(name).casefold()  # an older version left the day and the time of the recording in the name
    return bare(Path(t.label).stem) in (t.name.casefold(), bare(t.name))


def persons(src):
    """whose page every track belongs to. All drum tracks are one person: "Drums", or the drummer, when setup.txt has the same name on all of them.
    A name that only came from the file, such as Drum OH or Channel 9, is nobody's, and a page with two kinds of tracks doesn't exist"""
    drums, own = {t.name for t in src.drums}, [t.name for t in src.single]
    named = any(not from_file(t) or t.channel is None and setup_file.guess_role(t.name) != "drums" for t in src.drums)  # Jerry.wav is a person
    if len(drums) == 1 and not drums & set(own) and named:
        return [*own, *drums]
    return src.names


def ready(label, report):
    """(what was found, setup.txt) of one service, or a stop when they don't belong together any more"""
    if not (report / "results.json").is_file():
        raise SystemExit(f"site.txt: the report of \"{label}\" is not there: {report}")
    found = setup_file.finished(report)
    if "places" not in found:
        raise SystemExit(f"\"{label}\" was checked with an older version. Run analyze.py on its tracks again (it takes seconds), then this.")
    if takes.unchecked(report):
        raise SystemExit(f"The files of \"{label}\" ({report}) were changed after the check. Run analyze.py again, then this.")
    source = Path(found["source"])
    if not source.exists():
        raise SystemExit(f"The tracks of \"{label}\" are not where they were: {source}")
    off = f" If \"{label}\" is on the site already, you can also take it off: delete its line under [services] in site.txt."
    setup = unchanged.load(found, report, source, label, off)
    now = [(round(s.start, 1), round(s.end, 1), s.title) for s in setup.songs]
    if now != [(round(s["start"], 1), round(s["end"], 1), s["title"]) for s in found["songs"]]:
        raise SystemExit(f"setup.txt of \"{label}\" was changed after the check. Run analyze.py again, then this.")
    if {ALL, STREAM} & {n.lower() for n in persons(Sources(setup))}:
        raise SystemExit(f"setup.txt of \"{label}\": call the track something other than \"Everyone\" or \"Stream\".")
    return found, setup


def read_service(site, label, report, say):
    """cuts every track into its songs; returns what the leader's page needs to know"""
    found, setup = ready(label, report)
    src = Sources(setup)
    names = persons(src)
    typed = [t.name for t in src.drums if names[-1] == "Drums" != t.name and not from_file(t)]
    for n in [n for n in typed if n in names or setup_file.guess_role(n) != "drums"][:1]:
        say(f"  {label}: the drums are on the page called Drums, because {n} is not on every drum track, or is another track's name too.")
        say(f'  When drummers take turns, give all drum tracks of a service one name of their own, such as "{n} drums". Else they hear each other.')
    stamp = [[*audio.identity(t.path), t.channel] for t in src.single + src.drums]

    stamp_of = lambda f: [f.stat().st_size, int(f.stat().st_mtime)]

    def sound(k, s):
        return src.one(src.single[k], s.start, s.end, R48) if k < len(src.single) else src.drum_sum(s.start, s.end, R48)

    def measure(i):
        return [gate(sound(k, setup.songs[i]), R48)[1] for k in range(len(names))]

    st = found.get("stream")
    if st and not Path(st["file"]).is_file():
        say(f"  {label}: the finished mix is not there any more ({st['file']}), so the site leaves the stream of this service out.")
        say("  Put it back there, or run analyze.py again with --stream and its new place.")
        st = None
    if st and st.get("fingerprint", now := audio.fingerprint(st["file"])) != now:  # older reports don't have it
        say(f"  {label}: {st['file']} is not the finished mix that was checked any more, so the site leaves the stream of this service out.")
        say("  Put the old mix back, or run analyze.py again if this is a better mix of the same service.")
        st = None

    with ThreadPoolExecutor(min(4, os.cpu_count() or 1)) as pool:
        L = list(pool.map(measure, range(len(setup.songs))))
    level = []
    for k in range(len(names)):
        v = np.concatenate([L[i][k] for i in range(len(L))])
        on = v[v > max(np.percentile(v, 95) - 20, -75)]
        level.append(10 * np.log10(np.mean(10 ** (on / 10))) if len(on) else None)

    def song(i):
        s, tracks, mix = setup.songs[i], [], 0
        say(f"  {label}: {s.title}")
        own = [k for k in range(len(names)) if level[k] is not None and (L[i][k] > level[k] - 25).sum() >= 4]
        place = lambda who, of=stamp: site.key("sound", str(report), of, names, i, s.start, s.end, who, site.number(who))
        made = lambda f: (site.up / "a" / f"{f}.m4a").exists() and (site.folder / "cache" / f"{f}.json").exists()

        def track(who, x, of=stamp):
            f = place(who, of)
            side = site.folder / "cache" / f"{f}.json"
            if not made(f):
                x = x()
                encode(x, site.up / "a" / f"{f}.m4a")
                side.write_text(json.dumps(dict(wave=wave(x), sec=round(len(x) / R48, 1))), encoding="utf-8")
            return dict(who=who, file=f"a/{f}.m4a", **json.loads(side.read_text(encoding="utf-8")))

        even = lambda x: x * 10 ** ((-20 - gate(x, R48)[0]) / 20)
        need = not made(place(ALL))
        for k in own:
            x = None
            if need or not made(place(names[k])):
                x = sound(k, s) * 10 ** ((-20 - level[k]) / 20)
                mix = mix + x
            t = track(names[k], lambda: x)
            d = dots(found, names[k], i)
            if d["dots"]:
                t.update(d)
            for n, pair in d.get("tune", {}).items():
                new = [f"c/{site.key('clip', place(names[k]), stamp_of(report / f), f)}.mp3" for f in pair]
                for f, g in zip(pair, new):
                    if not (site.up / g).exists():
                        shutil.copyfile(report / f, site.up / g)
                t["tune"][n] = new
            f = report / "practice" / practice_page.name(i, k)
            if f.is_file() and f.stat().st_mtime >= (report / "results.json").stat().st_mtime:
                t["practice"] = [str(f), f"{site.key('practice', place(names[k]))}.html"]
            tracks.append(t)
        if own:
            tracks.insert(0, track(ALL, lambda: even(mix)))
        if st and st["offsets"][i] is not None:
            o = st["offsets"][i]
            tracks.insert(0, track(STREAM, lambda: even(audio.read(st["file"], s.start + o, s.end + o, R48)), [*audio.identity(st["file"]), round(o, 2)]))
        sung = [u for u in found["voice_notes"] if u["song"] == i]
        g = dict(title=s.title, span=[s.start, s.end], clock=setup_file.clock(s.start), dur=round(s.end - s.start, 1), tracks=tracks)
        if len({u["who"] for u in sung}) > 1 and len(sung) >= MANY:  # for the leader: who sings which part, and two notes at once
            who = parts.groups(sung)
            if len(who[0]) > 1:  # everybody alone only means that the song was too short to tell
                g["parts"] = who
            g["split"] = split(sung, s.start)
        return g

    with ThreadPoolExecutor(min(4, os.cpu_count() or 1)) as pool:
        songs = list(pool.map(song, range(len(setup.songs))))
    for n, g in enumerate(songs, 1):
        if not g["tracks"]:
            say(f"  {label}: song {n}, {g['title']} at {g['clock']}, holds no sound, so the pages leave it out. Check its times in setup.txt.")
    held = {n: [u for u in found["voice_notes"] + found["melody_notes"] if u["who"] == n and u["len"] >= HELD] for n in names}
    sings, people = {t.name for t in src.voices}, {}
    for n in names:
        if held[n]:
            q = fair.share(held[n])
            people[n] = dict(n=q["n"], k=q["k"], lo=q["low"], hi=q["high"], sings=n in sings)
    reports, r = [], site.key("reports", str(report))
    for f, title, note in (
        ("singers.html", "The singers", "What to work on, starting and ending together, and who was heard in the mix"),
        ("instruments.html", "The instruments", "Tempo, timing and notes that don't fit"),
        ("chords.html", "The chords", "What was played, bar by bar"),
    ):
        if (report / f).is_file():
            (site.up / "r" / r).mkdir(parents=True, exist_ok=True)
            page = (report / f).read_text(encoding="utf-8").replace("<head>", "<head>" + website_page.PRIVATE, 1)
            (site.up / "r" / r / f).write_text(page, encoding="utf-8")
            reports.append(dict(title=title, note=note, file=f"r/{r}/{f}"))
        else:
            (site.up / "r" / r / f).unlink(missing_ok=True)  # the last check didn't write it any more
    notes = [u for n in names for u in held[n]]
    made = list((report / "practice").glob("*.html"))
    old = bool(made) and max(f.stat().st_mtime for f in made) < (report / "results.json").stat().st_mtime
    return dict(
        old=old, id=site.id(report), label=label, songs=songs, reports=reports, fair=dict(apart=found["apart"], people=people),
        drums=names[-1] if src.drums else None,
    ), names, notes, [dict(title=s.title, span=(s.start, s.end), notes=[u for u in found["voice_notes"] if u["song"] == i]) for i, s in enumerate(setup.songs)]


# ---- pages ----------------------------------------------------------------------------------------------------------------


def with_ids(service, ids):
    """the page calls people by their ids, and tracks by service, song and person"""
    who = lambda n: ids.get(n, n)  # everyone and stream stay as they are
    F = service["fair"]
    for k, g in enumerate(service["songs"], 1):
        g["id"] = f"{service['id']}/{k}"
        if "parts" in g:
            g["parts"] = [[who(n) for n in p] for p in g["parts"]]
        if "split" in g:
            g["split"] = [[t, [who(n) for n in a], x, [who(n) for n in b], y] for t, a, x, b, y in g["split"]]
        for t in g["tracks"]:
            t["who"] = who(t["who"])
            t["id"] = f"{g['id']}-{t['who']}"
    return dict(service, fair={k: {who(n): v for n, v in F[k].items()} for k in F})


def pair(folder, songs):
    """overtime.same_song for two songs, kept in the cache: with a year of services there are thousands of pairs"""
    a, b = songs
    notes = [[[u["who"], u["a"], u["b"], u["target"], round(u["off"], 1), u["len"], u["song"]] for u in s["notes"]] for s in songs]
    key = hashlib.sha256(json.dumps([overtime.VERSION, [(s["title"], s["span"]) for s in songs], notes]).encode()).hexdigest()[:24]
    f = folder / f"{key}.pair"
    if not f.exists():
        f.write_text(json.dumps(overtime.same_song(a["notes"], a["span"], a["title"], b["notes"], b["span"], b["title"])), encoding="utf-8")
    return json.loads(f.read_text(encoding="utf-8")), f


def then(data, sung, cache):
    """the same song at two services: track["then"] = [{id, map: [[second here, second there], ...], same: [of, notes], again}]"""
    flip, used = lambda rows: [[b, a] for a, b in rows], set()
    for i, one in enumerate(data):
        for j in range(i + 1, len(data)):
            for g, a in zip(one["songs"], sung[i]):
                for h, b in zip(data[j]["songs"], sung[j]):
                    if min(len(a["notes"]), len(b["notes"])) < MANY:
                        continue
                    f, kept = pair(cache, (a, b))
                    used.add(kept)
                    if not f:
                        continue
                    for t in g["tracks"]:
                        u = next((u for u in h["tracks"] if u["who"] == t["who"] != STREAM), None)
                        if not u:
                            continue
                        x, y = dict(id=u["id"], map=f["points"]), dict(id=t["id"], map=flip(f["points"]))
                        p, q = ([n for n in s["notes"] if s["ids"].get(n["who"]) == t["who"]] for s in (a, b))
                        if p and q:
                            m = overtime.both_times(p, a["span"][0], q, b["span"][0], f)
                            x.update(same=[m["same"], m["of"]], again=m["again"])
                            y.update(same=[m["same"], m["of"]], again=[r[2:] + r[:2] for r in m["again"]])
                        t.setdefault("then", []).append(x)
                        u.setdefault("then", []).append(y)
    for p in cache.glob("*.pair"):
        if p not in used:
            p.unlink()


def only(data, me):
    """what one person may see: their own tracks, and only the songs they are in"""
    out = []
    for s in data:
        songs = [dict(id=g["id"], title=g["title"], clock=g["clock"], dur=g["dur"], tracks=[t for t in g["tracks"] if t["who"] == me]) for g in s["songs"]]
        songs = [g for g in songs if g["tracks"]]
        if songs:
            own = {me: s["fair"]["people"][me]} if me in s["fair"]["people"] else {}
            said = {me: s["heard"][me]} if me in s.get("heard", {}) else {}
            out.append(dict(id=s["id"], label=s["label"], until=s.get("until"), songs=songs, fair=dict(people=own), heard=said))
    return out


def lock(site, text):
    """the leader's page, readable only with the password"""
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    salt, iv = hashlib.sha256(site.secret + b"salt").digest()[:16], secrets.token_bytes(12)
    key = hashlib.pbkdf2_hmac("sha256", site.password.encode(), salt, ROUNDS, 32)
    b64 = lambda b: base64.b64encode(b).decode()
    return dict(salt=b64(salt), iv=b64(iv), rounds=ROUNDS, text=b64(AESGCM(key).encrypt(iv, text.encode(), None)))


def build(site, say=print):
    """reads every report, cuts the sound and writes the whole upload folder; returns the people on it"""
    if not site.services:
        raise SystemExit("There is nothing on the site yet. Give it a finished report folder.")
    for d in ("a", "c", "p", "r"):
        (site.up / d).mkdir(parents=True, exist_ok=True)
    (site.folder / "cache").mkdir(exist_ok=True)
    data, people, notes, sung, drums = [], [], [], [], {}
    for label, report in site.services:  # the newest service comes first
        service, names, held, songs = read_service(site, label, report, say)
        drums[service["id"]] = service.pop("drums", None)
        data.append(service)
        sung.append(songs)
        notes.append(held)
        people += [n for n in names if n not in people]
    for s, now, before in zip(data, notes, notes[1:]):
        for n, way in fair.changes(before, now).items():
            s["fair"]["people"][n]["than"] = way
    low = fair.low_and_high([[u for u in q if u["part"] == "voices"] for q in notes]) if len(data) > 1 else None
    on = {t["who"] for s in data for g in s["songs"] for t in g["tracks"]}
    people = [n for n in people if n in on]
    ids = {n: site.short(n) for n in people}
    data = [with_ids(s, ids) for s in data]
    for s in (s for songs in sung for s in songs):
        s["ids"] = ids
    then(data, sung, site.folder / "cache")
    row = lambda u: [u["who"], u["song"], u["a"], u["b"], u["state"], u["part"] == "voices"]
    held = {s["id"]: [row(u) for u in q] for s, q in zip(data, notes)}  # for recount(). Never a part of data, because that goes into the pages
    state = dict(people=people, ids=ids, held=held, low=low, data=data, drums=drums, at={n: site.person(n) for n in people})
    state["origin"] = {site.id(r): origin(r, json.loads((r / "results.json").read_text(encoding="utf-8"))) for _, r in site.services}  # for another()
    state["begun"] = site.news  # until the pages are written and the old ones are gone: see catch_up()
    put_away(site)
    follow(site, state, say)
    for name, i in ids.items():
        home = site.up / "p" / site.person(name)
        home.mkdir(exist_ok=True)
        for made, f in (t["practice"] for s in data for g in s["songs"] for t in g["tracks"] if t["who"] == i and "practice" in t):
            page = Path(made).read_text(encoding="utf-8").replace("<head>", "<head>" + website_page.PRIVATE, 1).replace("</head>", site.more + "</head>", 1)
            page = page.replace("<!--BACK-->", '<a class="back" href="index.html">\u2039 My recordings</a>', 1)
            (home / f).write_text(page, encoding="utf-8")
    write(site, say)
    for n in people:  # catch_up() did this already, unless cache/state is missing. An older version kept a name as the Mac wrote it
        was = {site.key("person", form, k) for form in (n, unicodedata.normalize("NFD", n)) for k in range(1, site.number(n) + 1)}
        if any((site.up / "p" / k).is_dir() for k in was - {site.person(n)}):
            say(f"  An old link of {n} stopped working. Send them the one that is on the leader's page now.")
    clean(site)
    done(site)
    return people


def rewrite(site, change, say=print):
    """change(line, key, move) for every line of notes.txt and answers.txt, also those with a # in front. key() makes the name of a service as that file compares it, move()
    takes a line to where its moment is now. They are the leader's own words: the file as it was before stays next to it, as notes.txt.before"""
    exact = lambda s: setup_file.nfc(s).strip()
    loose = lambda s: re.sub(r"\s+", " ", exact(s)).casefold()
    for name, key, move in (("notes.txt", exact, leader_notes.move), ("answers.txt", loose, answers.move)):
        file = site.folder / name
        old = setup_file.typed(file).splitlines() if file.is_file() else []
        new = [change(line, key, move) if "|" in line else line for line in old]
        for n in (n for n, line in enumerate(new) if line is None):
            say(f"  {name} line {n + 1}: this moment is not in any song now, so the line has a # in front. It is shown again when a song holds it.")
            new[n] = f"# {old[n]}"  # left as it is, it would stand in the song that has this number or this start now
        if new != old:
            if name not in site.copied:
                shutil.copyfile(file, file.with_name(name + ".before"))
                site.copied.add(name)
            replace(file, "\n".join(new) + "\n")


def about(labels):
    """tells for a line of notes.txt or answers.txt whether it is about one of these services"""
    return lambda line, key: key(line.partition("|")[0]) in {key(leader_notes._service(a)) for a in labels}


def put_away(site):
    """what was written about a deleted service gets a # in front: the next one with its name is another recording. Called once it is deleted"""
    its = about(site.gone)
    rewrite(site, lambda line, key, move: f"# {line}" if its(line, key) else line)
    site.gone = set()


def from_before(site, label):
    """how many lines there are for a service that is new on the site. When its report was only moved to another folder, they are right"""
    its, found = about({label} - site.gone), []
    rewrite(site, lambda line, key, move: found.append(line) or line if its(line, key) else line)
    return len(found)


def follow(site, new=None, say=print):
    """Writes cache/state, and takes along what people wrote. A service that has another name now, from --label or by hand in site.txt, keeps
    its day, its notes and its answers. When songs were moved, renamed or deleted in setup.txt, a line stays with its moment in the recording.
    When its folder was used again for another recording, it has left, and the lines about it get a # in front.
    All in one go, because two services may trade their names, and only here, where the state is written: what was done is not done again.
    new: what build() found; without it only the names change, and the caller has to save site.txt when the answer is True"""
    f = site.folder / "cache" / "state"
    old = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else dict(data=[])
    now = {site.id(r): a for a, r in site.services}
    at, held = {site.id(r): r for _, r in site.services}, lambda state, i: state.get("held", {}).get(i)
    look = lambda i, a: i in now and (a != now[i] or new and held(new, i) != held(old, i))  # the others are as they were, and reading takes time
    left = {s["id"]: s["label"] for s in old["data"] if look(s["id"], s["label"]) and another(old, s["id"], at[s["id"]])}
    gone = {a for i, a in left.items() if new and all(b != a or j == i for j, b in now.items())}  # not when its report is in another folder now
    stay = [s for s in old["data"] if s["id"] not in left]
    names = {s["label"]: now[s["id"]] for s in stay if s["id"] in now}
    other = {a: b for a, b in names.items() if a != b}
    taken = set(other.values()) - set(names)  # lines with such a name are about a service that has left, now or long ago: this one had another name
    if not new and not other:
        return False
    if other:
        free([site.conf])  # the caller can't save it later, and the day a service was added would be lost
    days = {b: site.added.pop(a) for a, b in other.items() if a in site.added}
    site.added.update(days)

    found, same = {s["id"]: s["songs"] for s in (new or old)["data"]}, lambda songs: [(g["title"], g.get("span")) for g in songs]
    songs = {s["label"]: (s["songs"], found[s["id"]]) for s in stay if s["id"] in found and same(s["songs"]) != same(found[s["id"]])}
    songs = {a: q for a, q in songs.items() if all("span" in g for g in q[0])}  # sites from before don't know where a song was
    # who the drums of a service belong to: "Drums" on sites from before, and until setup.txt has the drummer's name
    before, today = (lambda i: old.get("drums", {}).get(i, "Drums")), (lambda i: (new or old).get("drums", {}).get(i))
    drums = {s["label"]: (before(s["id"]), today(s["id"])) for s in stay}
    drums = {a: (b, c) for a, (b, c) in drums.items() if b and c and b != c}
    for b, c in sorted(set(drums.values())):
        say(f"  The drums that were on the page of {b} are on the page of {c} now. Send {c} the link of that page: it is on the leader's page.")
    alien = Counter()
    ids, off = {s["label"]: s["id"] for s in stay}, []  # off: lines whose moment is in no song, with the songs they were written for

    def to_drummer(rest, key, move, was, name):
        """what was written to "Drums", for the drummer who has a name now. A line to a drummer by name was for nobody else, so it stays"""
        part, at = rest.split("|"), 0 if move is answers.move else 1
        if was == "Drums" and name and len(part) > at and key(part[at]) == key(was):
            part[at] = f" {leader_notes._plain(name)} "
        return "|".join(part)

    def change(line, key, move):
        label, _, rest = line.partition("|")
        if line.lstrip().startswith("#"):
            q = next((q for q in old.get("off", []) if line == f"# {q['line']}" and q["id"] in found and q["id"] not in left), None)
            back = q and move(q["line"], q["songs"], found[q["id"]])
            if q and not back:
                off.append(q)
            if not back:
                return line
            rest = to_drummer(back.partition("|")[2], key, move, q.get("drums", "Drums"), today(q["id"]))
            return f"{leader_notes._service(now[q['id']])} |{rest}"
        was = next((a for a in [*names, *taken, *gone] if key(leader_notes._service(a)) == key(label)), None)
        if was in taken | gone:
            alien[was] += 1
            return f"# {line}"
        rest = to_drummer(rest, key, move, *drums[was]) if was in drums else rest
        there = f"{leader_notes._service(other[was])} |{rest}" if was in other else f"{label}|{rest}"
        there = move(there, *songs[was]) if was in songs else there
        if there is None:
            off.append(dict(id=ids[was], line=line, drums=before(ids[was]), songs=[dict(title=g["title"], span=g["span"]) for g in songs[was][0]]))
        return there

    texts = {g: g.read_bytes() for g in (site.folder / n for n in ("notes.txt", "answers.txt")) if g.is_file()}
    try:
        rewrite(site, change, say)
        for s in stay:
            s["label"] = now.get(s["id"], s["label"])
        replace(f, json.dumps(dict(new or old, off=off), ensure_ascii=False))
    except BaseException:  # all or nothing: the next run would move the same lines once more
        for g, text in texts.items():
            if g.read_bytes() != text:
                g.write_bytes(text)
        raise
    for a in gone & set(alien):
        say(f"  The folder of {a} holds another recording now. {alien.pop(a)} line(s) about the one before have a # in front in notes.txt and answers.txt.")
    for a, n in alien.items():
        say(f"  notes.txt and answers.txt hold {n} line(s) from before about another service called {a}. They have a # in front now and are not shown.")
        say("  Take the # away if they are about this one.")
    return True


def halfway(site):
    """did the last change of the upload folder stop before its end?"""
    f = site.folder / "cache" / "state"
    return f.is_file() and "begun" in json.loads(f.read_text(encoding="utf-8"))


def done(site):
    """everything that cache/state says is in the upload folder now, and nothing else"""
    f = site.folder / "cache" / "state"
    state = json.loads(f.read_text(encoding="utf-8"))
    replace(f, json.dumps({k: v for k, v in state.items() if k != "begun"}, ensure_ascii=False))


def catch_up(site):
    """What site.txt asks for and needs no tracks. It comes before build(), which stops when the tracks of any service are away: services that
    were taken off leave the upload folder, and so do the old page and sounds of people with a new link. Returns these people and these
    services, or None when it can't be done, because nothing is known from the last time.
    site.txt is saved first: when this stops halfway, for a full disk or a file that is opened in this moment, the next run goes on from
    there, whatever it was started for. "begun" in cache/state says that the pages and sounds may still be the old ones, and whose they are"""
    f, home = site.folder / "cache" / "state", site.up / "p"
    if not (f.is_file() and all((site.up / d).is_dir() for d in ("a", "c", "p", "r"))):
        return None
    state = json.loads(f.read_text(encoding="utf-8"))
    begun = state.pop("begun", None)
    was, known = state["data"], {s["id"] for s in state["data"]}
    on = {site.id(r) if site.id(r) in known else a for a, r in site.services}  # by its name only when its report was moved to another folder
    data = [s for s in was if {s["label"], s["id"]} & on]
    tracks = [t for s in data for g in s["songs"] for t in g["tracks"]]
    if len(data) < len(was):
        left = {t["who"] for t in tracks}
        ids = {n: i for n, i in leader_notes.ids_of(state).items() if i in left}
        if "held" in state:
            state["held"] = {s["id"]: state["held"][s["id"]] for s in data}
        state.update(data=data, low=None, people=[*ids], ids=ids)  # what was counted over all services waits for build()
        for s, before in zip(was, was[1:]):
            if before not in data:
                for q in s["fair"]["people"].values():
                    q.pop("than", None)
        there = {t["id"] for t in tracks}
        for t in (t for t in tracks if "then" in t):
            t["then"] = [q for q in t["then"] if q["id"] in there]
            if not t["then"]:
                del t["then"]
    ids, at = leader_notes.ids_of(state), state.get("at", {})  # sites from before don't have it
    moved = [n for n in ids if (at[n] != site.person(n) if n in at else not (home / site.person(n)).is_dir())]
    off = [s["label"] for s in was if s not in data]
    if not moved and not off and begun is None:
        return [], []
    free(files(site))
    put_away(site)
    site.save()

    def move(file, name):
        """whoever had the old page knows the address of this file. build() cuts it once more, at the address that stays"""
        d, old = file.split("/")
        new = site.key("moved", file, site.person(name))
        for a, b in ((site.up / file, Path(old).suffix), (site.folder / "cache" / f"{Path(old).stem}.json", ".json")):
            if a.exists():
                patient(lambda a=a, b=b: a.replace(a.with_name(new + b)))
        return f"{d}/{new}{Path(old).suffix}"

    for n in moved:
        if n in at and (home / at[n]).is_dir():  # with the practice pages
            shutil.rmtree(home / site.person(n), ignore_errors=True)
            patient(lambda n=n: (home / at[n]).rename(home / site.person(n)))
        for t in (t for t in tracks if t["who"] == ids[n]):
            t["file"] = move(t["file"], n)
            if "tune" in t:
                t["tune"] = {k: [move(c, n) for c in pair] for k, pair in t["tune"].items()}
    state["at"] = {n: site.person(n) for n in ids}
    moved, off = ([*now, *(a for a in before if a not in now)] for now, before in zip((moved, off), begun or ([], [])))
    replace(f, json.dumps(dict(state, begun=[moved, off]), ensure_ascii=False))
    write(site, lambda *a: None)
    clean(site)
    done(site)
    return [n for n in moved if n in ids], off


def empty(site):
    """the last service is off the site: nothing of it may stay in the upload folder"""
    put_away(site)
    for d in ("a", "c", "p", "r"):
        shutil.rmtree(site.up / d, ignore_errors=True)
    for f in (site.folder / "Open on this computer.html", *(site.folder / "cache").glob("*"), site.up / "index.html"):  # the last one tells that it was online
        f.unlink(missing_ok=True)


_notes = lambda rows: [dict(zip(("who", "song", "a", "b", "state", "sings"), r)) for r in rows]


@lru_cache(500)
def _apart(rows):
    return fair.stand_apart([u for u in _notes(rows) if u["sings"]])


@lru_cache(500)
def _changes(before, now):
    return fair.changes(_notes(before), _notes(now))


def recount(state, data, ids, took):
    """What was said because of marks that the leader took away: notes that were off at both services, how far luck can move a percentage, who
    stands apart, and the change since the service before. Only where a mark is gone. This takes seconds, and the page with the notes
    asks at every save, so the answers are kept as long as the program runs"""
    away = defaultdict(list)
    for a in took:
        away[a["track"]["id"]].append(a["dot"][0])
    gone = lambda track, t: any(abs(t - q) < 0.06 for q in away.get(track, ()))
    for t in (t for s in data for g in s["songs"] for t in g["tracks"]) if took else ():
        for x in (x for x in t.get("then", []) if "again" in x):
            x["again"] = [r for r in x["again"] if not gone(t["id"], r[0]) and not gone(x["id"], r[2])]
    if not took or "held" not in state:  # sites from before don't have it
        return away
    unclear = {(a["service"]["id"], a["who"], a["song"], a["track"]["dots"].index(a["dot"])) for a in took}
    now, who = {}, lambda n: ids.get(n, n)
    for s in data:
        seen, rows = Counter(), []
        for n, song, a, b, off, sings in state["held"][s["id"]]:
            rows.append((n, song, a, b, 2 if (s["id"], who(n), song, seen[n, song]) in unclear else off, sings))  # in the order of the dots
            seen[n, song] += 1
        now[s["id"]] = tuple(rows)
    new, mine = {a["service"]["id"] for a in took}, {(a["service"]["id"], a["who"]) for a in took}
    for s in (s for s in data if s["id"] in new):
        for n in (n for n in ids if (s["id"], ids[n]) in mine):
            q = fair.share([u for u in _notes(now[s["id"]]) if u["who"] == n])
            s["fair"]["people"][ids[n]].update(lo=q["low"], hi=q["high"])
        s["fair"]["apart"] = {who(n): way for n, way in _apart(now[s["id"]]).items()}
    for s, before in zip(data, data[1:]):
        if new & {s["id"], before["id"]}:
            than = {who(n): way for n, way in _changes(now[before["id"]], now[s["id"]]).items()}
            for i, q in s["fair"]["people"].items():
                q.pop("than", None)
                q.update({"than": than[i]} if i in than else {})
    return away


def write(site, say=print):
    """writes the pages from what build() found, with the leader's notes as they are now. Quick. Returns what the leader's page shows"""
    state = json.loads((site.folder / "cache" / "state").read_text(encoding="utf-8"))
    low, data, ids = state["low"], state["data"], leader_notes.ids_of(state)
    leader_notes.put(site.folder, data, ids, say)
    away = recount(state, data, ids, answers.put(site.folder, data, ids, say))
    for s in data:
        day = site.until(s["label"])
        s["until"] = day.isoformat() if day else None
    at = state.get("at", {})  # a number raised in site.txt since then waits for make_site.py: only that takes the old page and sounds away
    pages = {n: f"p/{at.get(n) or site.person(n)}/index.html" for n in ids}
    old = [s["label"] for s in data if s.pop("old")]
    if old:
        say(f"  The practice pages of {', '.join(old)} are older than the report. Run make_practice.py again to have them on the site.")
    for name, f in pages.items():
        home = (site.up / f).parent
        home.mkdir(exist_ok=True)
        for g, t in ((g, t) for s in data for g in s["songs"] for t in g["tracks"] if t["who"] == ids[name] and "practice" in t):
            _, file = t.pop("practice")
            if (home / file).is_file():  # build() puts it there
                t["practice"] = file
                if "wrong" in t and "span" in g:  # also when a mark was put back
                    practice_page.take_away(home / file, [g["span"][0] + q for q in away.get(t["id"], [])])
        d = dict(lead=False, title=site.title, me=ids[name], names={ids[name]: name}, base="../../", data=only(data, ids[name]))
        (site.up / f).write_text(website_page.open_page(d, site.more), encoding="utf-8")
    for t in (t for s in data for g in s["songs"] for t in g["tracks"]):  # these two are only for the person who sang
        t.pop("tune", None)
        t.pop("practice", None)
    shown = sorted(ids, key=str.casefold)
    for d in ("a", "c", "p", "r"):  # some web servers list a folder that has no page, and these names are secret
        (site.up / d).mkdir(exist_ok=True)
        (site.up / d / "index.html").touch()
    lead = dict(lead=True, title=site.title, names={ids[n]: n for n in shown}, pages={ids[n]: pages[n] for n in shown}, data=data, base="")
    lead["low"] = low["times"][0] if low and low["real"] else None
    (site.up / "index.html").write_text(website_page.locked(site.title, lock(site, json.dumps(lead, ensure_ascii=False)), site.more), encoding="utf-8")
    here = site.folder / "Open on this computer.html"
    here.write_text(website_page.open_page(dict(lead, base="upload/", here=True), site.more), encoding="utf-8")
    (site.up / "robots.txt").write_text("User-agent: *\nDisallow: /\n", encoding="ascii")
    return lead


def clean(site):
    """nothing stays online that no page points to any more: old links, songs that were taken off. Not a part of write(), because the page
    with the notes calls that one too, and would take the sounds that another make_site.py is cutting right now for old ones"""
    state = json.loads((site.folder / "cache" / "state").read_text(encoding="utf-8"))
    tracks = [t for s in state["data"] for g in s["songs"] for t in g["tracks"]]
    keep, clips = {t["file"] for t in tracks}, {f for t in tracks for q in t.get("tune", {}).values() for f in q}
    pages, reports = {site.person(n) for n in state["people"]}, {r["file"].split("/")[1] for s in state["data"] for r in s["reports"]}
    practice = {t["practice"][1] for t in tracks if "practice" in t}
    for p in (site.up / "p").glob("*/*.html"):
        if p.name not in practice | {"index.html"}:
            patient(p.unlink)
    for p in [*(site.up / "a").iterdir(), *(site.up / "c").iterdir()]:
        if f"{p.parent.name}/{p.name}" not in keep | clips and p.name != "index.html":
            patient(p.unlink)
    for p in (site.folder / "cache").glob("*.json"):
        if f"a/{p.stem}.m4a" not in keep:
            patient(p.unlink)
    for d, used in (("p", pages), ("r", reports)):
        for p in (site.up / d).iterdir():
            if p.name not in used | {"index.html"}:
                patient(lambda p=p: shutil.rmtree(p) if p.is_dir() else p.unlink())  # a Mac leaves files of its own in folders
