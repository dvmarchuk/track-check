"""The private site: a leader hears everyone, everyone else hears only themselves. Plain files, so any web host can hold it.

upload/index.html            the leader's page, locked with a password (AES-GCM, key made from the password)
upload/p/KEY/index.html      one person's page, with the addresses of that person's own sound files and nothing else
upload/a/KEY.m4a             one track of one song
upload/r/KEY/singers.html    the reports, known only to the leader's page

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
from concurrent.futures import ThreadPoolExecutor
from html import escape
from pathlib import Path

import numpy as np

from . import audio, note_name, setup_file, website_page
from .check import HELD, OFF, R48, Sources

ROUNDS = 600_000  # of PBKDF2-SHA256, to make guessing the password slow
LETTERS = "abcdefghjkmnpqrstuvwxyz23456789"
ALL, STREAM = "everyone", "stream"
HEAD = """\
# Change what you like here, then run make_site.py again.
#
# [site]      title, and the leader's password (12 characters or more: anyone who finds the address can try passwords on it)
# [services]  what the service is called on the site = its report folder. The first one is shown first. Delete a line to take it off.
# [links]     a person = a number. Raise the number to make that person's old link stop working.
"""


# ---- the site's own files: site.txt and secret.txt ------------------------------------------------------------------------


class Site:
    def __init__(self, folder):
        self.folder, self.up = Path(folder), Path(folder) / "upload"
        self.title, self.password = "Our recordings", "-".join("".join(secrets.choice(LETTERS) for _ in range(4)) for _ in range(3))
        self.services, self.links = [], {}
        self.conf = self.folder / "site.txt"
        if self.conf.exists():
            self.load()
        f = self.folder / "secret.txt"
        if not f.exists():
            self.folder.mkdir(parents=True, exist_ok=True)
            f.write_text(secrets.token_hex(32), encoding="ascii")
            os.chmod(f, 0o600)
        self.secret = bytes.fromhex(f.read_text(encoding="ascii").strip())

    def load(self):
        part = None
        for n, raw in enumerate(self.conf.read_text(encoding="utf-8-sig").splitlines(), 1):
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            if re.fullmatch(r"\[\w+\]", line):
                part = line[1:-1].lower()
                continue
            left, eq, right = (q.strip() for q in (line.rpartition(" = ") if part != "site" else line.partition("=")))
            if not eq or not left or not right:
                raise SystemExit(f"site.txt line {n}: write it as: something = something")
            if part == "site" and left in ("title", "password"):
                setattr(self, left, right)
            elif part == "services":
                self.services.append((left, Path(right).expanduser()))
            elif part == "links" and right.isdigit():
                self.links[left] = int(right)
            else:
                raise SystemExit(f"site.txt line {n}: this line doesn't belong here: {line}")
        if len(self.password) < 12:
            raise SystemExit("site.txt: the password needs 12 characters or more. Anyone who finds the address can try passwords on it.")
        labels = [a for a, _ in self.services]
        if len(set(labels)) < len(labels):
            raise SystemExit("site.txt: two services have the same name. Give each its own.")

    def save(self):
        rows = [HEAD, "[site]", f"title = {self.title}", f"password = {self.password}", "", "[services]"]
        rows += [f"{a} = {b}" for a, b in self.services] + ["", "[links]"] + [f"{a} = {b}" for a, b in self.links.items()]
        self.conf.write_text("\n".join(rows) + "\n", encoding="utf-8")
        os.chmod(self.conf, 0o600)

    def key(self, *what):
        h = hmac.new(self.secret, json.dumps(what, ensure_ascii=False).encode(), hashlib.sha256).digest()
        return base64.b32encode(h).decode().lower()[:32]

    def person(self, name):
        return self.key("person", name, self.links.get(name, 1))

    def add(self, report, label=None):
        report = Path(report).expanduser().resolve()
        if not (report / "results.json").is_file():
            raise SystemExit(f"{report} is not a finished report. Run analyze.py first and give the folder it wrote.")
        at = next((i for i, (_, r) in enumerate(self.services) if r == report), None)
        label = re.sub(r"\s+", " ", label).strip() if label else None
        if at is not None:
            self.services[at] = (label or self.services[at][0], report)
            return
        label = label or re.sub(r"\s*report$", "", report.name) or "Recording"
        taken, name, n = {a for a, _ in self.services}, label, 2
        while name in taken:
            name, n = f"{label} ({n})", n + 1
        self.services.insert(0, (name, report))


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


def marks(found, who, a, b):
    """held notes counted, and [seconds into the song, cents off, note, length] of each one that is off"""
    Q = [u for u in found["voice_notes"] + found["melody_notes"] if u["who"] == who and u["len"] >= HELD and a <= u["a"] < b]
    off = [u for u in Q if abs(u["off"]) >= OFF]
    return len(Q), [[round(u["a"] - a, 1), round(u["off"]), note_name(u["target"], u["key"]), round(u["len"], 1)] for u in off]


def read_service(site, label, report, say):
    """cuts every track into its songs; returns what the leader's page needs to know"""
    if not (report / "results.json").is_file():
        raise SystemExit(f"site.txt: the report of \"{label}\" is not there: {report}")
    found = json.loads((report / "results.json").read_text(encoding="utf-8"))
    if "source" not in found:
        raise SystemExit(f"\"{label}\" was checked with an older version. Run analyze.py on its tracks again (it takes seconds), then this.")
    source = Path(found["source"])
    if not source.exists():
        raise SystemExit(f"The tracks of \"{label}\" are not where they were: {source}")
    setup = setup_file.load(report / "setup.txt", source)
    now = [(round(s.start, 1), round(s.end, 1), s.title) for s in setup.songs]
    if now != [(round(s["start"], 1), round(s["end"], 1), s["title"]) for s in found["songs"]]:
        raise SystemExit(f"setup.txt of \"{label}\" was changed after the check. Run analyze.py again, then this.")
    src = Sources(setup)
    names = src.names
    if {ALL, STREAM} & {n.lower() for n in names}:
        raise SystemExit(f"setup.txt of \"{label}\": call the track something other than \"Everyone\" or \"Stream\".")
    gone = {u["who"] for u in found["voice_notes"] + found["melody_notes"]} - set(names)
    if gone:
        raise SystemExit(f"The names in setup.txt of \"{label}\" were changed after the check. Run analyze.py again, then this.")
    files = [t.path for t in src.single + src.drums]
    stamp = [(str(p), p.stat().st_size, int(p.stat().st_mtime)) for p in files]

    def sound(k, s):
        return src.one(src.single[k], s.start, s.end, R48) if k < len(src.single) else src.drum_sum(s.start, s.end, R48)

    def measure(i):
        return [gate(sound(k, setup.songs[i]), R48)[1] for k in range(len(names))]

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
        place = lambda who: site.key("sound", str(report), stamp, names, i, s.start, s.end, who, site.links.get(who, 1))
        made = lambda f: (site.up / "a" / f"{f}.m4a").exists() and (site.folder / "cache" / f"{f}.json").exists()

        def track(who, x):
            f = place(who)
            side = site.folder / "cache" / f"{f}.json"
            if not made(f):
                x = x()
                encode(x, site.up / "a" / f"{f}.m4a")
                side.write_text(json.dumps(dict(wave=wave(x), sec=round(len(x) / R48, 1))), encoding="utf-8")
            return dict(who=who, file=f"a/{f}.m4a", **json.loads(side.read_text(encoding="utf-8")))

        even = lambda x: x * 10 ** ((-20 - gate(x, R48)[0]) / 20)
        st, need = found.get("stream"), not made(place(ALL))
        for k in own:
            x = None
            if need or not made(place(names[k])):
                x = sound(k, s) * 10 ** ((-20 - level[k]) / 20)
                mix = mix + x
            t = track(names[k], lambda: x)
            n, m = marks(found, names[k], s.start, s.end)
            if n:
                t["held"], t["marks"] = n, m
            tracks.append(t)
        if own:
            tracks.insert(0, track(ALL, lambda: even(mix)))
        if st and st["offsets"][i] is not None and Path(st["file"]).is_file():
            o = st["offsets"][i]
            tracks.insert(0, track(STREAM, lambda: even(audio.read(st["file"], s.start + o, s.end + o, R48))))
        return dict(title=s.title, clock=setup_file.clock(s.start), dur=round(s.end - s.start, 1), tracks=tracks)

    with ThreadPoolExecutor(min(4, os.cpu_count() or 1)) as pool:
        songs = list(pool.map(song, range(len(setup.songs))))
    reports, r = [], site.key("reports", str(report))
    for f, title in (("singers.html", "The singers"), ("instruments.html", "The instruments"), ("chords.html", "The chords")):
        if (report / f).is_file():
            (site.up / "r" / r).mkdir(parents=True, exist_ok=True)
            page = (report / f).read_text(encoding="utf-8").replace("<head>", "<head>" + website_page.PRIVATE, 1)
            (site.up / "r" / r / f).write_text(page, encoding="utf-8")
            reports.append(dict(title=title, file=f"r/{r}/{f}"))
    return dict(id=site.key("service", str(report))[:8], label=label, songs=songs, reports=reports), names


# ---- pages ----------------------------------------------------------------------------------------------------------------


def only(data, name):
    """what one person may see: their own tracks, and only the songs they are in"""
    out = []
    for s in data:
        songs = [dict(g, tracks=[t for t in g["tracks"] if t["who"] == name]) for g in s["songs"]]
        songs = [g for g in songs if g["tracks"]]
        if songs:
            out.append(dict(id=s["id"], label=s["label"], songs=songs))
    return out


def lock(site, text):
    """the leader's page, readable only with the password"""
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    salt, iv = hashlib.sha256(site.secret + b"salt").digest()[:16], secrets.token_bytes(12)
    key = hashlib.pbkdf2_hmac("sha256", site.password.encode(), salt, ROUNDS, 32)
    b64 = lambda b: base64.b64encode(b).decode()
    return dict(salt=b64(salt), iv=b64(iv), rounds=ROUNDS, text=b64(AESGCM(key).encrypt(iv, text.encode(), None)))


def build(site, say=print):
    """writes the whole upload folder; returns the people on it"""
    if not site.services:
        raise SystemExit("There is nothing on the site yet. Give it a finished report folder.")
    for d in ("a", "p", "r"):
        (site.up / d).mkdir(parents=True, exist_ok=True)
    (site.folder / "cache").mkdir(exist_ok=True)
    data, people = [], []
    for label, report in site.services:
        service, names = read_service(site, label, report, say)
        data.append(service)
        people += [n for n in names if n not in people]
    on = {t["who"] for s in data for g in s["songs"] for t in g["tracks"]}
    people = [n for n in people if n in on]
    pages = {n: f"p/{site.person(n)}/index.html" for n in people}
    for name, f in pages.items():
        (site.up / f).parent.mkdir(exist_ok=True)
        d = dict(lead=False, me=name, base="../../", data=only(data, name))
        (site.up / f).write_text(website_page.member(escape(name), d), encoding="utf-8")
    d = dict(lead=True, title=site.title, people=people, pages=pages, data=data, base="")
    (site.up / "index.html").write_text(
        website_page.locked(escape(site.title), lock(site, json.dumps(d, ensure_ascii=False))), encoding="utf-8"
    )
    (site.up / "robots.txt").write_text("User-agent: *\nDisallow: /\n", encoding="ascii")
    here = site.folder / "Open on this computer.html"
    here.write_text(website_page.leader(escape(site.title), dict(d, base="upload/", here=True)), encoding="utf-8")
    # nothing stays online that no page points to any more: old links, songs that were taken off
    keep = {t["file"] for s in data for g in s["songs"] for t in g["tracks"]}
    for p in (site.up / "a").iterdir():
        if f"a/{p.name}" not in keep:
            p.unlink()
    for p in (site.folder / "cache").glob("*.json"):
        if f"a/{p.stem}.m4a" not in keep:
            p.unlink()
    for d, used in (("p", {f.split("/")[1] for f in pages.values()}), ("r", {r["file"].split("/")[1] for s in data for r in s["reports"]})):
        for p in (site.up / d).iterdir():
            if p.name not in used:
                shutil.rmtree(p)
    return people
