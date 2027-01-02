"""
Notes from the leader, pinned to a moment in a song: "Breathe before this line". They are lines in notes.txt, next to site.txt. The
person a note is for sees it on their own page, the leader sees all of them, nobody else gets any.

serve() opens the leader's page on this computer with a button to write notes. It answers only this computer and only its own page.
"""

import hashlib
import http.server
import json
import os
import re
import secrets
import threading
from pathlib import Path

from . import busy, website_page
from .setup_file import nfc, typed

LONGEST = 500
OLD = "This page is not up to date any more. If you typed something, copy it first. Then load the page again."
HEAD = """\
# Notes from the leader, one per line:
# service | song | person | time in the song | the note
#
"""


def clock(t):
    return f"{int(t // 60)}:{t % 60:04.1f}"


def _seconds(s):
    m = re.fullmatch(r"(?:(\d+):)?(\d+):(\d{1,2}(?:\.\d+)?)", s)
    return int(m[1] or 0) * 3600 + int(m[2]) * 60 + float(m[3]) if m else None


def _id(line):
    return hashlib.sha256(line.strip().encode()).hexdigest()[:16]


def _lines(folder):
    f = Path(folder) / "notes.txt"
    return typed(f).splitlines() if f.is_file() else []


_plain = lambda s: nfc(s).replace("|", "/").strip()  # the bar stands between the parts of a line
_service = lambda s: _plain(s).lstrip("# ")  # the name of a service starts the line, and a line that starts with # is a comment


def ids_of(state):
    """{name: what the pages call this person}. Sites from before counted: p1, p2 and so on, and had a name as the Mac wrote it"""
    return state.get("ids") or {nfc(n): f"p{k}" for k, n in enumerate(state["people"], 1)}


def _song_name(songs, k):
    """a title, with the number of the song in front when two have the same title. Not the number alone: a title can be a number too"""
    same = [g["title"] for g in songs].count(songs[k]["title"]) > 1
    return f"{k + 1} " * same + _plain(songs[k]["title"])


def _find(songs, name):
    """the place of a song by its name, or by its number alone. None when there is no such song"""
    names = [_song_name(songs, k) for k in range(len(songs))]
    return next((k for k, n in enumerate(names) if n == name), next((k for k in range(len(songs)) if name == str(k + 1)), None))


def now_at(old, k, sec, new):
    """(song, time in it) of a moment, now that songs in setup.txt were moved, renamed or deleted. None when no song holds it any more"""
    a, b = old[k]["span"]
    here, every = [[round(a + sec - t, 1) for t in g["span"]] for g in new], [*reversed(range(len(new)))]
    within = lambda some, by: next(((j, abs(here[j][0])) for j in some if here[j][0] >= 0 and here[j][1] <= by), None)
    # songs may overlap, so the song it was about comes first: the one with the same times, then the one with the same title
    own = [j for j in every if new[j]["span"] == [a, b]] + sorted((j for j in every if new[j]["title"] == old[k]["title"]), key=lambda j: j != k)
    return within(own, int(sec > round(b - a, 1))) or within(every, 0) or within(every, 1)  # put() allows a second after the end too


def move(line, old, new):
    """the same line for the songs as they are now, and None when its moment is in no song"""
    part = [nfc(q).strip() for q in line.split("|", 4)]
    k, sec = (_find(old, part[1]), _seconds(part[3])) if len(part) == 5 else (None, None)
    if k is None or sec is None:
        return line
    at = now_at(old, k, sec, new)
    return at and " | ".join([part[0], _song_name(new, at[0]), part[2], clock(at[1]), part[4]])


def put(folder, data, ids, say=print):
    """puts every note of notes.txt on its track, as t["notes"] = [{id, t, text}]. A line that fits nothing is named and left out"""
    who = {_plain(n): i for n, i in ids.items()}
    for n, raw in enumerate(_lines(folder), 1):
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        part = [nfc(q).strip() for q in raw.split("|", 4)]
        wrong = lambda why: say(f"  notes.txt line {n} is left out: {why}")
        if len(part) < 5 or not part[4]:
            wrong("write it as: service | song | person | 1:02 | the note")
            continue
        label, title, name, at, text = part
        songs = next((s["songs"] for s in data if _service(s["label"]) == label), None)
        if songs is None:
            wrong(f"no service on the site is called {label}")
            continue
        k = _find(songs, title)
        g = None if k is None else songs[k]
        t = next((t for t in g["tracks"] if t["who"] == who.get(name)), None) if g else None
        sec = _seconds(at)
        if not t:
            wrong(f"{name} has no recording of {title}" if g else f"{label} has no song called {title}")
        elif sec is None or sec > t["sec"] + 1:
            wrong(f"{at} is not a time in this song, such as 1:02")
        else:
            t.setdefault("notes", []).append(dict(id=_id(raw), t=sec, text=text))


def add(folder, state, track, at, text):
    """writes one more line. Raises ValueError with what to tell the leader"""
    names = {i: n for n, i in ids_of(state).items()}
    here = [(s, k, t) for s in state["data"] for k, g in enumerate(s["songs"]) for t in g["tracks"] if t["id"] == track and t["who"] in names]
    if not here:
        raise ValueError("There is no such recording.")
    s, k, t = here[0]
    text = re.sub(r"\s+", " ", re.sub(r"[\x00-\x08\x0b-\x1f\x7f\u200e\u200f\u202a-\u202e\u2066-\u2069]", " ", str(text))).strip()
    if not text:
        raise ValueError("The note is empty.")
    if len(text) > LONGEST:
        raise ValueError(f"Keep it under {LONGEST} letters.")
    if isinstance(at, bool) or not isinstance(at, (int, float)) or not 0 <= at <= t["sec"] + 1:
        raise ValueError("That moment is not in the recording.")
    old = _lines(folder)
    line = " | ".join([_service(s["label"]), _song_name(s["songs"], k), _plain(names[t["who"]]), clock(at), text])
    (Path(folder) / "notes.txt").write_text((("\n".join(old) + "\n") if old else HEAD) + line + "\n", encoding="utf-8")


def remove(folder, note):
    old = _lines(folder)
    k = next((i for i, q in enumerate(old) if not q.lstrip().startswith("#") and _id(q) == note), None)
    if k is None:
        raise ValueError("This note is gone already. Load the page again.")
    (Path(folder) / "notes.txt").write_text("\n".join(old[:k] + old[k + 1 :]) + "\n", encoding="utf-8")


# ---- the page on this computer --------------------------------------------------------------------------------------------


def _made(data):
    """what a page was made from. It calls a track by the number of its song, and that can be another song after setup.txt was corrected"""
    return _id(json.dumps([[g["id"], g["title"], g.get("span")] for s in data for g in s["songs"]]))


def server(site, write, port=0):
    """site: website.Site. write: website.write, called after every change, so that the upload folder is always up to date"""
    key, lock, folder = secrets.token_hex(16), threading.Lock(), site.folder.resolve()
    quiet = lambda *a: None
    now = lambda: type(site)(folder)  # site.txt may have changed since: a new link must not be undone from here

    class Desk(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *a, **k):
            super().__init__(*a, directory=str(folder), **k)

        def log_message(self, *a):
            pass

        def ours(self):
            # a page elsewhere that points its own name at this computer is turned away here
            return self.headers.get("Host") in (f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}")

        def say(self, code, d):
            self.send(code, json.dumps(d, ensure_ascii=False).encode(), "application/json; charset=utf-8")

        def send(self, code, b, kind):
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(b)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(b)

        def do_GET(self):
            path = self.path.split("?")[0]
            if not self.ours():
                return self.send_error(403)
            if path == "/":
                try:
                    with lock:
                        site = now()
                        d = write(site, quiet)
                except (SystemExit, PermissionError) as e:  # a line in site.txt is wrong, or a page is open in another program
                    said = busy(e, "load this page again") if isinstance(e, PermissionError) else str(e)
                    return self.send(400, said.encode(), "text/plain; charset=utf-8")
                page = website_page.open_page(dict(d, base="upload/", here=True, write=key, made=_made(d["data"])), site.more)
                return self.send(200, page.encode(), "text/html; charset=utf-8")
            file = Path(self.translate_path(path)).resolve()
            if not file.is_file() or folder / "upload" not in file.parents:  # never site.txt or secret.txt
                return self.send_error(404)
            part = re.fullmatch(r"bytes=(\d+)-(\d*)", self.headers.get("Range") or "")
            size = file.stat().st_size
            part = part if part and int(part[1]) < size else None
            a, b = (int(part[1]), min(int(part[2] or size - 1), size - 1)) if part else (0, size - 1)
            with file.open("rb") as f:  # closed before it is sent: a player that is paused doesn't take it all, and Windows deletes no open file
                f.seek(a)
                sound = f.read(b - a + 1)
            self.send_response(206 if part else 200)
            self.send_header("Content-Type", self.guess_type(str(file)))
            if part:
                self.send_header("Content-Range", f"bytes {a}-{b}/{size}")
            self.send_header("Content-Length", str(len(sound)))
            self.end_headers()
            self.wfile.write(sound)

        def do_HEAD(self):
            self.send_error(405)

        def do_POST(self):
            size = self.headers.get("Content-Length", "")
            if not self.ours() or self.path != "/notes":
                return self.send_error(403)
            if not size.isdigit() or int(size) > 8000:
                return self.send_error(413)
            body = self.rfile.read(int(size))
            if not secrets.compare_digest(self.headers.get("X-Key", "").encode(), key.encode()):
                return self.say(403, dict(error=OLD))  # most likely a page from before this program was started again
            saved = False
            try:
                q = json.loads(body)
                with lock:
                    site, left = now(), []  # first, so that nothing is written when it stops
                    state = json.loads((folder / "cache" / "state").read_text(encoding="utf-8"))
                    if q.get("made") not in (None, _made(state["data"])):
                        raise ValueError(OLD)
                    if q.get("do") == "add":
                        add(folder, state, q.get("track"), q.get("t"), q.get("text", ""))
                    elif q.get("do") == "delete":
                        remove(folder, q.get("id"))
                    elif q.get("do") == "answers":
                        from . import answers  # it needs this module first

                        answers.paste(folder, state["data"], ids_of(state), q.get("text", ""), lambda *line: left.append(line))
                    elif q.get("do") == "settle":
                        from . import answers

                        answers.settle(folder, q.get("id"), bool(q.get("keep")))
                    else:
                        raise ValueError("Not understood.")
                    saved = True
                    d = write(site, quiet)
                every = [dict(n, track=t["id"]) for s in d["data"] for g in s["songs"] for t in g["tracks"] for n in t.get("notes", [])]
                self.say(200, dict(notes=every, left=left))
            except (ValueError, AttributeError) as e:
                self.say(400, dict(error=str(e) if type(e) is ValueError else "Not understood."))
            except SystemExit as e:  # a line in site.txt is wrong
                self.say(400, dict(error=str(e)))
            except PermissionError as e:
                but = f"It is saved, only the pages are not made again yet. {busy(e, 'load this page again')}"
                self.say(400, dict(error=but if saved else busy(e, "save again"), saved=saved))  # a second try would write the note twice

    class Server(http.server.ThreadingHTTPServer):
        allow_reuse_address = os.name != "nt"  # there it lets a second site share the address of the first one, and the browser shows the wrong one

    return Server(("127.0.0.1", port), Desk)


def serve(site, write):
    import webbrowser

    try:
        h = server(site, write, 8377)
    except OSError:
        h = server(site, write)
    address = f"http://127.0.0.1:{h.server_port}/"
    print(f"The site is open on this computer: {address}")
    print("Tap a dot, or open a song of one person, and choose Write a note. Close this with Ctrl+C when you are done.")
    webbrowser.open(address)
    try:
        h.serve_forever()
    except KeyboardInterrupt:
        pass
    print(f"\nYour notes are in {site.folder / 'notes.txt'}. Put the upload folder online again, so that people see them: {site.up}")
