"""The site and the practice pages are made only from what was checked."""

import http.client
import json
import os
import re
import shutil
import subprocess
import sys
import threading

import numpy as np
import pytest
import soundfile as sf

from helpers import ROOT, unlock
from trackcheck import leader_notes, unchanged, website

CHANGED = "names, roles or order in setup.txt"


def tool(script, *args):
    call = [sys.executable, str(ROOT / script), *map(str, args)]
    return subprocess.run(call, capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL)


def voice(f, seed=0, seconds=16):
    """a made-up voice with four long notes"""
    t = np.arange(48000 * seconds) / 48000
    f = np.repeat([f, f * 2 ** (2.45 / 12), f * 2 ** (4 / 12), f], len(t) // 4) * 2 ** (0.15 / 12 * np.sin(2 * np.pi * 5 * t))
    x = sum(np.sin(2 * np.pi * k * np.cumsum(f) / 48000) / k for k in range(1, 9)) * 0.05 * np.sin(np.pi * (t % 4) / 4) ** 0.3
    return x + np.random.default_rng(seed).normal(0, 1e-3, len(t))


def record(folder, **who):
    """one file for each person: the pitch they start on"""
    folder.mkdir(exist_ok=True)
    for n, f in who.items():
        sf.write(folder / f"{n}.wav", voice(f, int(f)), 48000)


@pytest.fixture(scope="module")
def finished(tmp_path_factory):
    """a checked recording of three singers, with practice pages and a site"""
    d = tmp_path_factory.mktemp("week")
    record(d / "week", Anna=220, Ben=330, Cara=440, Spare=262)
    (d / "week report").mkdir()
    lines = [f"{n}.wav = voice, {n}" for n in ("Anna", "Ben", "Cara")] + ["Spare.wav = skip, Spare"]
    (d / "week report" / "setup.txt").write_text("\n".join(["[tracks]", *lines, "[songs]", "0:00-0:16 One", ""]), encoding="utf-8")
    for call in (["analyze.py", d / "week", "--no-piano-model"], ["make_practice.py", d / "week report"], ["make_site.py", d / "week report"]):
        r = tool(*call)
        assert r.returncode == 0, r.stderr
    return d


@pytest.fixture
def week(finished, tmp_path):
    """a copy of it that a test may change"""
    shutil.copytree(finished, tmp_path / "w")
    f = tmp_path / "w" / "week report" / "results.json"
    found = json.loads(f.read_text(encoding="utf-8"))
    time = f.stat()
    f.write_text(json.dumps({**found, "source": str(tmp_path / "w" / "week")}), encoding="utf-8")
    os.utime(f, ns=(time.st_atime_ns, time.st_mtime_ns))  # the practice pages are newer than the check
    conf = tmp_path / "w" / "recordings site" / "site.txt"
    conf.write_text(conf.read_text(encoding="utf-8").replace(str(finished), str(tmp_path / "w")), encoding="utf-8")
    return tmp_path / "w"


def everything(folder):
    return {str(f.relative_to(folder)): (f.stat().st_mtime_ns, f.read_bytes()) for f in folder.rglob("*") if f.is_file()}


def stops(week, *say):
    """make_site.py and make_practice.py both stop, and nothing in the site or the report is touched"""
    before = everything(week)
    for call in (["make_site.py", week / "week report", "--label", "Another name"], ["make_practice.py", week / "week report"]):
        r = tool(*call)
        assert r.returncode == 1 and all(t in r.stderr for t in say), r.stdout + r.stderr
    assert everything(week) == before


def test_names_changed_after_the_check_stop_the_site(week):
    """somebody else's notes and voice would land on a page"""
    conf = week / "week report" / "setup.txt"
    text = conf.read_text(encoding="utf-8")
    rows = [line for line in text.splitlines() if ".wav" in line]
    a, b, c, spare = rows
    for new in (
        ["Anna.wav = voice, Ben", "Ben.wav = voice, Anna", c, spare],  # two names
        ["Ben.wav = voice, Anna", "Anna.wav = voice, Ben", c, spare],  # two files, with the names in the same order
        [c, a, b, spare],  # the order
        ["Anna.wav = melody, Anna", b, c, spare],  # a role
        ["Spare.wav = voice, Anna", b, c, "Anna.wav = skip, Spare"],  # one name on another microphone
    ):
        conf.write_text(text.replace("\n".join(rows), "\n".join(new)), encoding="utf-8")
        assert conf.read_text(encoding="utf-8") != text
        stops(week, CHANGED, "Run analyze.py again")
    conf.write_text(text, encoding="utf-8")
    for call in ("make_practice.py", "make_site.py"):
        r = tool(call, week / "week report")
        assert r.returncode == 0, r.stderr


def test_an_older_report_still_makes_a_site(week):
    """it knows only the names, in order"""
    f, conf = week / "week report" / "results.json", week / "week report" / "setup.txt"
    found = json.loads(f.read_text(encoding="utf-8"))
    found.pop("sources", None)
    f.write_text(json.dumps(found), encoding="utf-8")
    r = tool("make_site.py", week / "week report")
    assert r.returncode == 0, r.stderr
    conf.write_text(conf.read_text(encoding="utf-8").replace(", Anna", ", x").replace(", Ben", ", Anna").replace(", x", ", Ben"), encoding="utf-8")
    stops(week, CHANGED)


def test_another_recording_in_the_folder_of_an_older_service(week):
    """every week is recorded into the same folder, and each has a report of its own"""
    keep = everything(week / "week")
    for n in keep:  # copied back from a backup: the same sound at another time is fine
        os.utime(week / "week" / n, (1e9, 1e9))
    r = tool("make_site.py", week / "week report", "--label", "January 6")
    assert r.returncode == 0, r.stderr
    record(week / "week", Anna=349)
    stops(week, "Some tracks", "Run analyze.py again")
    record(week / "week", Ben=247, Cara=392)
    stops(week, "Another recording", "Put the old tracks back")
    r = tool("make_site.py", "--site", week / "recordings site")
    assert r.returncode == 1 and '"January 6"' in r.stderr and "delete its line" in r.stderr
    record(week / "week", Anna=330, Ben=220, Cara=440)  # two files that traded names are the same recording
    stops(week, "Some tracks")


def test_a_folder_that_is_used_again_every_week(week):
    """last week's names and song times are not taken for another recording, and last week's service stays on the site"""
    new = ["new_service.py", week / "week", "--site", week / "recordings site", "--label", "January 13", "--yes", "--no-piano-model"]
    record(week / "week", Anna=349, Ben=247, Cara=392)
    before = everything(week)
    for call, way in ((new, "a folder of its own."), (["analyze.py", week / "week"], "--out")):
        r = tool(*call)
        assert r.returncode == 1 and "Another recording" in r.stderr and way in r.stderr, r.stdout + r.stderr
        assert everything(week) == before
    r = tool("analyze.py", week / "week", "--out", week / "January 13 report")
    assert r.returncode == 0 and (week / "January 13 report" / "setup.txt").is_file(), r.stderr

    # one track that was exported again is a repair: it is read again. The others were only copied
    record(week / "week", Ben=330, Cara=440)
    r = tool(*new)
    assert r.returncode == 0, r.stdout + r.stderr
    found = json.loads((week / "week report" / "results.json").read_text(encoding="utf-8"))
    assert {u["target"] for u in found["voice_notes"] if u["who"] == "Anna"} & {65} and unchanged.sound(found, week / "week", week / "week report") == ""


def test_one_more_take_is_not_another_recording(tmp_path):
    """the takes of a mixer are put together in one folder, where a new take changes every file"""
    record(tmp_path / "joined", Anna=220, Ben=330)
    found = {"sources": [dict(label=f"{n}.wav", fingerprint="before") for n in ("Anna", "Ben")]}
    assert unchanged.sound(found, tmp_path / "joined", tmp_path) == "some"
    assert unchanged.sound(found, tmp_path / "joined", tmp_path / "report") == "all"
    assert unchanged.sound({}, tmp_path / "joined", tmp_path) == ""


def test_a_stop_in_an_older_service_leaves_the_site_alone(week):
    """the newer service is cut first, so the older one has to be looked at before that"""
    shutil.copytree(week / "week report", week / "second report")
    conf = week / "week report" / "setup.txt"
    conf.write_text(conf.read_text(encoding="utf-8").replace("voice, Anna", "melody, Anna"), encoding="utf-8")
    before = everything(week / "recordings site")
    r = tool("make_site.py", week / "second report", "--label", "January 13")
    assert r.returncode == 1 and CHANGED in r.stderr and '"week"' in r.stderr
    assert everything(week / "recordings site") == before


# ---- the page with the notes ----------------------------------------------------------------------------------------------


def pages(home):
    """{name: (folder of the page, what it shows)} of everybody in the upload folder"""
    out = {}
    for f in (home / "upload" / "p").glob("*/index.html"):
        v = json.loads(re.search(r'id="d">(.*?)</script>', f.read_text(encoding="utf-8"), re.S)[1])
        out[v["names"][v["me"]]] = (f.parent.name, v)
    return out


def sounds(v):
    """every sound file that a page names"""
    tracks = [t for s in v["data"] for g in s["songs"] for t in g["tracks"]]
    return {t["file"] for t in tracks} | {f for t in tracks for q in t.get("tune", {}).values() for f in q}


@pytest.fixture
def desk(week):
    """the page with the notes, open in a browser: ask() loads it, ask(body) sends something"""
    home = week / "recordings site"
    assert tool("make_site.py", "--site", home).returncode == 0  # the copied report has another address
    h = leader_notes.server(website.Site(home), website.write)
    threading.Thread(target=h.serve_forever, daemon=True).start()
    key = []

    def ask(body=None):
        c = http.client.HTTPConnection("127.0.0.1", h.server_port)
        c.request("POST" if body else "GET", "/notes" if body else "/", body and json.dumps(body), {"X-Key": key[0]} if key else {})
        r = c.getresponse()
        return r.status, r.read().decode()

    page = json.loads(re.search(r'id="d">(.*?)</script>', ask()[1], re.S)[1])
    key.append(page["write"])
    ids = {n: i for i, n in page["names"].items()}
    note = lambda name: dict(do="add", t=1, text="Lovely", track=next(t["id"] for t in page["data"][0]["songs"][0]["tracks"] if t["who"] == ids[name]))
    yield home, ask, note
    h.shutdown()


def test_what_changes_in_site_txt_while_the_notes_are_open_stays(desk):
    home, ask, note = desk
    before = pages(home)
    r = tool("make_site.py", "--site", home, "--new-link", "Anna")
    assert r.returncode == 0, r.stderr
    after = pages(home)
    assert after["Anna"][0] != before["Anna"][0]
    assert ask()[0] == ask(note("Cara"))[0] == 200
    assert {n: k for n, (k, _) in pages(home).items()} == {n: k for n, (k, _) in after.items()}
    assert all((home / "upload" / f).is_file() for _, v in pages(home).values() for f in sounds(v))

    # another password counts at once, and a line that somebody is still writing changes nothing
    conf = home / "site.txt"
    text, old = conf.read_text(encoding="utf-8"), website.Site(home).password
    conf.write_text(text.replace(old, "another long password"), encoding="utf-8")
    assert ask()[0] == 200
    box = json.loads(re.search(r'id="l">(.*?)</script>', (home / "upload" / "index.html").read_text(encoding="utf-8"), re.S)[1])
    assert "Lovely" in unlock(box, "another long password")
    conf.write_text(text + "half a li\n", encoding="utf-8")
    was = everything(home)
    for status, said in (ask(), ask(note("Ben"))):
        assert status == 400 and "site.txt line" in said
    assert everything(home) == was


def test_the_page_with_the_notes_leaves_sounds_that_are_being_cut(desk):
    """another make_site.py has cut them, and its pages are not written yet"""
    home, ask, note = desk
    new = [home / "upload" / "a" / "new.m4a", home / "upload" / "c" / "new.mp3", home / "cache" / "new.json"]
    for f in new:
        f.write_text("{}")
    assert ask()[0] == ask(note("Ben"))[0] == 200 and all(f.is_file() for f in new)
    r = tool("make_site.py", "--site", home)
    assert r.returncode == 0 and not any(f.exists() for f in new), r.stderr
