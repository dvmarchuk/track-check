"""The site and the practice pages are made only from what was checked."""

import http.client
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

import make_site
import trackcheck
from helpers import ROOT, unlock
from trackcheck import answers, leader_notes, permission, practice_page, setup_file, takes, unchanged, website, website_page
from trackcheck.check import Sources

CHANGED = "names, roles or order in setup.txt"
FOLDER = r"(?=/|[A-Za-z]:\\)"  # where a path starts in site.txt, on Windows too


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


def copy(finished, new):
    shutil.copytree(finished, new)
    for f in new.glob("* report/results.json"):
        found = json.loads(f.read_text(encoding="utf-8"))
        time = f.stat()
        f.write_text(json.dumps({**found, "source": str(new / Path(found["source"]).name)}), encoding="utf-8")
        os.utime(f, ns=(time.st_atime_ns, time.st_mtime_ns))  # the practice pages are newer than the check
    conf = new / "recordings site" / "site.txt"
    conf.write_text(conf.read_text(encoding="utf-8").replace(str(finished), str(new)), encoding="utf-8")
    return new


@pytest.fixture
def week(finished, tmp_path):
    """a copy of it that a test may change"""
    return copy(finished, tmp_path / "w")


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


def test_another_mix_under_the_name_of_an_older_one(week):
    """every week's mix is saved as stream.wav: the older service was cut from the new one, without a word"""
    home, mix, f = week / "recordings site", week / "stream.wav", week / "week report" / "results.json"
    sf.write(mix, sum(voice(f, f) for f in (220, 330, 440)) / 3, 48000)
    r = tool("analyze.py", week / "week", "--stream", mix, "--no-piano-model")
    assert r.returncode == 0, r.stderr

    def stream():
        r = tool("make_site.py", "--site", home)
        assert r.returncode == 0, r.stderr
        return {t["who"] for t in leads(home)["data"][0]["songs"][0]["tracks"]} >= {"stream"}, "not the finished mix that was checked" in r.stdout

    assert stream() == (True, False)
    os.utime(mix, (1e9, 1e9))  # only copied
    assert stream() == (True, False)
    sf.write(mix, voice(277, 1), 48000)
    assert stream() == (False, True)
    found = json.loads(f.read_text(encoding="utf-8"))
    del found["stream"]["fingerprint"]  # an older report can't tell
    f.write_text(json.dumps(found), encoding="utf-8")
    assert stream() == (True, False)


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


@contextmanager
def opened(home):
    """the page with the notes, open in a browser: ask() loads it, ask(body) sends something, with the key of another page if given"""
    h = leader_notes.server(website.Site(home), website.write)
    threading.Thread(target=h.serve_forever, daemon=True).start()
    key = []

    def ask(body=None, write=None):
        c = http.client.HTTPConnection("127.0.0.1", h.server_port)
        c.request("POST" if body else "GET", "/notes" if body else "/", body and json.dumps(body), {"X-Key": write or key[0]} if key else {})
        r = c.getresponse()
        return r.status, r.read().decode()

    page = json.loads(re.search(r'id="d">(.*?)</script>', ask()[1], re.S)[1])
    key.append(page["write"])
    ids = {n: i for i, n in page["names"].items()}
    note = lambda name: dict(do="add", t=1, text="Lovely", track=next(t["id"] for t in page["data"][0]["songs"][0]["tracks"] if t["who"] == ids[name]))
    yield home, ask, note
    h.shutdown()


@pytest.fixture
def desk(week):
    home = week / "recordings site"
    assert tool("make_site.py", "--site", home).returncode == 0  # the copied report has another address
    with opened(home) as d:
        yield d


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


def test_a_number_raised_by_hand_while_the_notes_are_open_waits_for_make_site(desk):
    """the page showed a new link while the old one still opened everything"""
    home, ask, note = desk
    conf, before = home / "site.txt", pages(home)
    conf.write_text(re.sub(r"(?m)^Ben = 1$", "Ben = 2", conf.read_text(encoding="utf-8")), encoding="utf-8")
    assert ask()[0] == ask(note("Cara"))[0] == 200 and website.Site(home).links["Ben"] == 2
    lead = leads(home)
    assert before["Ben"][0] in json.dumps(lead["pages"]) and {n: k for n, (k, _) in pages(home).items()} == {n: k for n, (k, _) in before.items()}
    assert len(practices(pages(home)["Ben"][1])) == len(practices(before["Ben"][1])) == 1
    r = tool("make_site.py", "--site", home)
    assert r.returncode == 0 and "New link for:          Ben." in r.stdout, r.stderr
    after = pages(home)
    assert ask()[0] == 200 and after["Ben"][0] != before["Ben"][0] and pages(home)["Ben"][0] == after["Ben"][0] and len(after) == 3


def test_the_page_with_the_notes_leaves_sounds_that_are_being_cut(desk):
    """another make_site.py has cut them, and its pages are not written yet"""
    home, ask, note = desk
    new = [home / "upload" / "a" / "new.m4a", home / "upload" / "c" / "new.mp3", home / "cache" / "new.json"]
    for f in new:
        f.write_text("{}")
    assert ask()[0] == ask(note("Ben"))[0] == 200 and all(f.is_file() for f in new)
    r = tool("make_site.py", "--site", home)
    assert r.returncode == 0 and not any(f.exists() for f in new), r.stderr


# ---- the tracks of a service are on a drive that isn't plugged in -----------------------------------------------------------


@pytest.fixture(scope="module")
def finished_twice(finished, tmp_path_factory):
    """the same site with a newer service, "next": Ben again, and Dan"""
    d = copy(finished, tmp_path_factory.mktemp("two") / "w")
    record(d / "next", Ben=330, Dan=262)
    (d / "next report").mkdir()
    (d / "next report" / "setup.txt").write_text("[tracks]\nBen.wav = voice, Ben\nDan.wav = voice, Dan\n[songs]\n0:00-0:16 One\n", encoding="utf-8")
    for call in (["analyze.py", d / "next", "--no-piano-model"], ["make_practice.py", d / "next report"], ["make_site.py", d / "next report"]):
        r = tool(*call)
        assert r.returncode == 0, r.stderr
    return d


@pytest.fixture
def two(finished_twice, tmp_path):
    d = copy(finished_twice, tmp_path / "w")
    assert tool("make_site.py", "--site", d / "recordings site").returncode == 0
    return d


def due(home, label):
    """the day to delete this service has come"""
    conf = home / "site.txt"
    text = conf.read_text(encoding="utf-8").replace("\n[site]\n", "\n[site]\ndelete after = 90 days\n")
    conf.write_text(re.sub(rf"(?m)^{label} = \d{{4}}-.*$", f"{label} = {date.today() - timedelta(91)}", text), encoding="utf-8")


def leads(home):
    box = json.loads(re.search(r'id="l">(.*?)</script>', (home / "upload" / "index.html").read_text(encoding="utf-8"), re.S)[1])
    return json.loads(unlock(box, website.Site(home).password))


def on_disk(home):
    return {f.relative_to(home / "upload").as_posix() for f in (home / "upload").rglob("*") if f.is_file()}


def practices(v):
    return [t["practice"] for s in v["data"] for g in s["songs"] for t in g["tracks"] if "practice" in t]


@pytest.mark.parametrize("by_hand", (False, True))
def test_an_old_link_goes_when_the_tracks_of_another_service_are_away(two, by_hand):
    home = two / "recordings site"
    before, files = pages(home), on_disk(home)
    (two / "week").rename(two / "away")
    (two / "week report").rename(two / "away report")
    for f in (two / "next report" / "practice").glob("*.html"):  # a report that isn't looked at yet gives nothing to a page
        f.write_text("somebody else", encoding="utf-8")
    old = {f"p/{before['Ben'][0]}/index.html", *(f"p/{before['Ben'][0]}/{p}" for p in practices(before["Ben"][1])), *sounds(before["Ben"][1])}
    assert len(practices(before["Ben"][1])) == 2 and old <= files and any(f.startswith("c/") for f in old)
    if by_hand:
        conf, state = home / "site.txt", home / "cache" / "state"
        conf.write_text(conf.read_text(encoding="utf-8").replace("\n[links]\n", "\n[links]\nBen = 2\n"), encoding="utf-8")
        state.write_text(json.dumps({k: v for k, v in json.loads(state.read_text(encoding="utf-8")).items() if k != "at"}), encoding="utf-8")  # an older site
    r = tool("make_site.py", "--site", home, *[] if by_hand else ["--new-link", "Ben"])
    assert r.returncode == 1 and "is not there" in r.stderr
    assert "The old link is gone" in r.stderr and "older deployments" in r.stderr and r.stderr.strip().endswith("Then run make_site.py again.")
    after = pages(home)
    assert not old & on_disk(home) and website.Site(home).links["Ben"] == 2
    assert sounds(after["Ben"][1]) | {f"p/{after['Ben'][0]}/{p}" for p in practices(after["Ben"][1])} <= on_disk(home)
    assert len(practices(after["Ben"][1])) == (0 if by_hand else 2)  # an older site doesn't know where they were
    assert len(after["Ben"][1]["data"]) == 2 and {n: v for n, v in after.items() if n != "Ben"} == {n: v for n, v in before.items() if n != "Ben"}
    assert not any("somebody else" in f.read_text(encoding="utf-8") for f in (home / "upload" / "p").glob("*/*.html"))
    (two / "away").rename(two / "week")
    (two / "away report").rename(two / "week report")
    r = tool("make_site.py", "--site", home)
    assert r.returncode == 0 and {n: k for n, (k, _) in pages(home).items()} == {n: k for n, (k, _) in after.items()}, r.stderr
    assert len(on_disk(home)) == len(files)


def test_a_due_service_is_deleted_when_the_tracks_of_another_one_are_away(two):
    home = two / "recordings site"
    f = home / "cache" / "state"
    state = json.loads(f.read_text(encoding="utf-8"))
    new, old = state["data"]
    ben = next(t for t in new["songs"][0]["tracks"] if t["who"] == state["ids"]["Ben"])
    ben["then"] = [dict(id=f"{old['id']}/1-{ben['who']}", map=[[0, 0], [9, 9]])]
    new["fair"]["people"][ben["who"]]["than"] = "more"  # than in the service before
    f.write_text(json.dumps(state), encoding="utf-8")
    before = pages(home)
    gone = {t["file"] for s in leads(home)["data"] if s["label"] == "week" for g in s["songs"] for t in g["tracks"]}
    gone |= {r["file"] for s in leads(home)["data"] if s["label"] == "week" for r in s["reports"]}
    assert len(gone) > 4 and gone <= on_disk(home)
    due(home, "week")
    (two / "next").rename(two / "away")
    r = tool("make_site.py", "--site", home, "--delete-old")
    assert r.returncode == 1 and "not where they were" in r.stderr
    assert "Deleted from the upload folder all the same: week." in r.stderr and "older deployments" in r.stderr
    after, lead = pages(home), leads(home)
    assert not gone & on_disk(home) and [a for a, _ in website.Site(home).services] == ["next"]
    assert {n: k for n, (k, _) in after.items()} == {n: before[n][0] for n in ("Ben", "Dan")} and sorted(lead["names"].values()) == ["Ben", "Dan"]
    for v in (lead, *(v for _, v in after.values())):
        assert [s["label"] for s in v["data"]] == ["next"] and '"then"' not in json.dumps(v) and '"than"' not in json.dumps(v)
        assert sounds(v) <= on_disk(home)
    (two / "away").rename(two / "next")
    r = tool("make_site.py", "--site", home)
    assert r.returncode == 0 and {n: k for n, (k, _) in pages(home).items()} == {n: k for n, (k, _) in after.items()}, r.stderr


def test_what_could_not_be_done_yet_is_said_and_asked_again(two):
    """without cache/state nothing can be deleted before the site is made again"""
    home = two / "recordings site"
    due(home, "week")
    (home / "cache" / "state").unlink()
    (two / "next").rename(two / "away")
    before = everything(home)
    r = tool("make_site.py", "--site", home, "--delete-old", "--new-link", "Ben")
    assert r.returncode == 1 and "Nothing was deleted yet. Still on the site: week." in r.stderr and "The old link of Ben still works." in r.stderr
    assert everything(home) == before
    (two / "away").rename(two / "next")
    was = pages(home)["Ben"][0]
    r = tool("make_site.py", "--site", home, "--delete-old", "--new-link", "Ben")
    assert r.returncode == 0 and "Deleted from the site: week" in r.stdout and "older deployments" in r.stdout, r.stderr
    s = website.Site(home)
    assert pages(home)["Ben"][0] != was and s.links["Ben"] == 2 and [a for a, _ in s.services] == ["next"]


def test_the_report_that_is_due_is_not_put_on_the_site_again(two):
    home = two / "recordings site"
    due(home, "week")
    r = tool("make_site.py", two / "week report", "--delete-old")
    assert r.returncode == 0 and [a for a, _ in website.Site(home).services] == ["next"], r.stderr
    due(home, "next")
    r = tool("make_site.py", "--site", home, "--delete-old")
    assert r.returncode == 0 and "Every service is deleted" in r.stdout and website.Site(home).services == [] and on_disk(home) == {"robots.txt"}


def test_a_number_in_site_txt_changes_a_link_or_the_program_says_so(week):
    home = week / "recordings site"
    conf = home / "site.txt"
    conf.write_text(re.sub(r"(?m)^(Anna|Ben|Cara) = 1\n", "", conf.read_text(encoding="utf-8")), encoding="utf-8")  # a site from before

    def make(*lines):
        text = conf.read_text(encoding="utf-8")
        conf.write_text(text.replace("\n[links]\n", "\n[links]\n" + "".join(f"{q}\n" for q in lines)), encoding="utf-8")
        r = tool("make_site.py", "--site", home)
        assert r.returncode == 0, r.stderr
        return r.stdout, {n: k for n, (k, _) in pages(home).items()}, website.Site(home).links

    first = {n: k for n, (k, _) in pages(home).items()}
    said, now, links = make()
    assert now == first and links == dict(Anna=1, Ben=1, Cara=1) and "New link for" not in said and "Not on the site now" not in said
    said, now, links = make("Anna = 1", "anna = 2", "Ana = 2", "Dan = 3")
    assert now == first and "New link for" not in said and "Not on the site now:   anna, Ana, Dan." in said
    old = sounds(pages(home)["Anna"][1])
    said, now, links = make("Anna = 2")  # above the line that is there already
    assert now["Anna"] != first["Anna"] and {**now, "Anna": 0} == {**first, "Anna": 0} and "New link for:          Anna." in said
    assert not (home / "upload" / "p" / first["Anna"]).exists() and old and not old & on_disk(home)
    assert links == {"Anna": 2, "anna": 2, "Ana": 2, "Dan": 3, "Ben": 1, "Cara": 1}  # Dan's old link stays dead if Dan comes back
    said, again, _ = make()
    assert again == now and "New link for" not in said
    said = tool("make_site.py", "--site", home, "--new-link", "Ben").stdout
    assert "New link for:          Ben." in said


def test_a_corrected_name_has_a_new_link_and_the_program_says_so(week):
    """it said that nobody's link was changed, and the link that was sent opened nothing"""
    home, conf = week / "recordings site", week / "week report" / "setup.txt"
    dead = links(home)["Cara"][0]
    conf.write_text(conf.read_text(encoding="utf-8").replace("voice, Cara", "voice, Kara"), encoding="utf-8")
    for call in (["analyze.py", week / "week", "--no-piano-model"], ["make_site.py", "--site", home]):
        r = tool(*call)
        assert r.returncode == 0, r.stderr
    said = re.sub(r"\s+", " ", r.stdout)
    assert not (home / "upload" / "p" / dead).exists() and "Kara" in links(home) and "Not on the site now: Cara." in said
    assert "link was changed" not in said and "the old link stopped working: send that person the new one from the leader's page." in said


def building(monkeypatch, *args, meanwhile=lambda: None, people=("Ben", "Cara")):
    """make_site.py with a stand-in for the work with the sound: meanwhile is what somebody does on the computer in this time"""
    monkeypatch.setattr(website, "ready", lambda *service: None)
    monkeypatch.setattr(website, "build", lambda site: (meanwhile(), [*people])[1])
    monkeypatch.setattr(sys, "argv", ["make_site.py", *map(str, args)])
    make_site.main()


def test_what_changes_in_site_txt_while_the_sound_is_cut_stays(tmp_path, monkeypatch):
    """it was written over at the end: a link that was taken back was alive again, and the old password was back"""
    home = tmp_path / "recordings site"
    s = website.Site(home)
    for n in ("Easter", "Sunday"):
        s.add(empty_report(tmp_path / n), n)
    s.links["Ben"] = 1
    s.save()
    easter, sunday = (f"{n} = {tmp_path / n}\n" for n in ("Easter", "Sunday"))

    def edit():
        text = s.conf.read_text(encoding="utf-8").replace("Ben = 1", "Ben = 2").replace(s.password, "a new password")
        s.conf.write_text(text.replace(sunday + easter, easter + sunday), encoding="utf-8")

    building(monkeypatch, "--site", home, meanwhile=edit)
    now = website.Site(home)
    assert now.links == {"Ben": 2, "Cara": 1} and now.password == "a new password" and [a for a, _ in now.services] == ["Easter", "Sunday"]

    half = s.conf.read_text(encoding="utf-8") + "\n[services]\nChristm"
    building(monkeypatch, "--site", home, meanwhile=lambda: s.conf.write_text(half, encoding="utf-8"), people=("Ben", "Dan"))
    assert s.conf.read_text(encoding="utf-8") == half


def test_a_new_link_is_written_down_when_nothing_is_known_from_the_last_time(tmp_path, monkeypatch):
    """without cache/state the number is saved only once the new link is there"""
    s = website.Site(tmp_path / "recordings site")
    s.add(empty_report(tmp_path / "Sunday"), "Sunday")
    s.links["Ben"] = 1
    s.save()
    building(monkeypatch, "--site", s.folder, "--new-link", "Ben")
    assert website.Site(s.folder).links == {"Ben": 2, "Cara": 1}


# ---- services by their names -----------------------------------------------------------------------------------------------


def test_a_dead_link_of_a_name_from_a_mac_stays_dead(week):
    """an older version made the address from the name as the Mac wrote it. Its links were counted under that name too"""
    home, one, mac = week / "recordings site", "Zo\u00eb", "Zoe\u0308"
    site, f = website.Site(home), home / "cache" / "state"
    state = json.loads(f.read_text(encoding="utf-8"))
    for new in ("ids", "at", "held"):
        del state[new]
    f.write_text(json.dumps(dict(state, people=[mac, "Ben", "Cara"])), encoding="utf-8")
    dead, was = (site.key("person", mac, n) for n in (1, 2))
    (site.up / "p" / site.person("Anna")).rename(site.up / "p" / was)
    site.conf.write_text(site.conf.read_text(encoding="utf-8").replace("Anna = 1", f"{mac} = 2"), encoding="utf-8")
    site = website.Site(home)
    assert website.catch_up(site) == ([one], [])
    assert {p.name for p in (site.up / "p").iterdir()} == {"index.html", site.key("person", one, 2), *map(site.person, ("Ben", "Cara"))}
    assert not {dead, was} & {p.name for p in (site.up / "p").iterdir()}


def empty_report(folder):
    folder.mkdir(parents=True)
    (folder / "results.json").write_text("{}")
    return folder


def test_odd_names_and_folders_survive_in_site_txt(tmp_path):
    """a service called "#2 Youth night" was a comment at the next run, so it left the site without a word"""
    s = website.Site(tmp_path / "site")
    names = ["#2 Youth night", "# 3", "\\#4", "\\", "A = B", "ends =", "x #5", "Plain", "A = ~b"]
    for k, n in enumerate(names):
        s.add(empty_report(tmp_path / (f"{k} day = night" if k % 2 else f"{k}")), n)
        s.links[n] = k
        s.added[n] = date(2030, 1, 6) + timedelta(k)
    for _ in range(2):
        s.save()
        t = website.Site(s.folder)
        assert [a for a, _ in t.services] == names[::-1] and (t.services, t.links, t.added) == (s.services, s.links, s.added)
        s = t
    s.conf.write_text(re.sub(rf"(?m)^(?=Plain = {FOLDER})", "#", s.conf.read_text(encoding="utf-8")), encoding="utf-8")  # somebody switched it off
    assert "Plain" not in [a for a, _ in website.Site(s.folder).services]


def one_service(label):
    """what the pages know about one song of Ben, with one mark"""
    track = dict(id="s/1-p1", who="p1", sec=60.0, dots=[[2.0, -50, "C", 1.0, 1, 60]], held=1, marks=[[2.0, -50, "C", 1.0]])
    return dict(people=["Ben"], data=[dict(id="s", label=label, songs=[dict(id="s/1", title="One", tracks=[track])], fair=dict(people={}))])


def test_notes_and_answers_of_a_service_whose_name_starts_with_a_hash(tmp_path):
    state, ids, said = one_service("#2 Youth night"), {"Ben": "p1"}, []
    leader_notes.add(tmp_path, state, "s/1-p1", 3, "Lovely")
    assert answers.paste(tmp_path, state["data"], ids, "2 Youth night | Ben | could hear themselves: no") == 1
    leader_notes.put(tmp_path, state["data"], ids, said.append)
    answers.put(tmp_path, state["data"], ids, said.append)
    s = state["data"][0]
    assert [n["text"] for n in s["songs"][0]["tracks"][0]["notes"]] == ["Lovely"] and s["heard"] == {"p1": "no"} and said == []
    js = (ROOT / "trackcheck" / "site.js").read_text(encoding="utf-8")
    assert "day1=s=>bar1(s).replace(/^[# ]+/,'')" in js and js.count("day1(S.label)") == 2  # the page writes the name in the same way


def test_the_same_command_again_for_the_second_service_of_a_day(tmp_path):
    """it took the name of the first one, with its notes and its day, and the next run stopped"""
    a, b = empty_report(tmp_path / "morning"), empty_report(tmp_path / "evening")
    s = website.Site(tmp_path / "site")
    s.add(a, "January 6")
    s.added["January 6"] = date(2030, 1, 6)
    s.add(b, "January 6")
    s.added["January 6 (2)"] = date(2030, 1, 8)
    for label in ("January 6", None, "January 6 (2)"):
        s.add(b, label)
        s.save()
        s = website.Site(s.folder)
        assert s.services == [("January 6 (2)", b), ("January 6", a)]
        assert s.added == {"January 6": date(2030, 1, 6), "January 6 (2)": date(2030, 1, 8)}
    s.add(a, "January 6 (2)")  # the name of the other one is taken in this case too
    assert [n for n, _ in s.services] == ["January 6 (2)", "January 6 (2) (2)"]
    s.take_off(["January 6 (2) (2)"])
    s.add(b, "January 6")  # it keeps its (2) when the first one is gone, and so its notes
    assert s.services == [("January 6 (2)", b)]
    s.add(b, "Evening")
    assert s.services == [("Evening", b)] and s.added["Evening"] == date(2030, 1, 8)


def by_service(home, name="Ben"):
    """{service: how many marks, the notes, could they hear themselves, the day it leaves} on the page of one person"""
    v, out = pages(home)[name][1], {}
    for s in v["data"]:
        tracks = [t for g in s["songs"] for t in g["tracks"]]
        out[s["label"]] = (sum(len(t["marks"]) for t in tracks), [(n["t"], n["text"]) for t in tracks for n in t.get("notes", [])], [*s["heard"].values()], s["until"])
    return out


def write_to_ben(home):
    """notes, answers and a mark that was taken away, other ones for each service. Returns how it was before"""
    due(home, "week")
    conf = home / "site.txt"
    conf.write_text(conf.read_text(encoding="utf-8").replace("= 90 days", "= 100 days"), encoding="utf-8")  # both stay, "week" for 9 days
    before, notes, sent = pages(home)["Ben"][1], [], []
    for s, heard in zip(before["data"], ("no", "a little")):
        mark = s["songs"][0]["tracks"][0]["marks"][0][0]
        notes.append(f"{s['label']} | One | Ben | 0:02.0 | For {s['label']} | and more")
        sent += [f"{s['label']} | Ben | could hear themselves: {heard}", f"{s['label']} | Ben | 1 One | 0:{mark:04.1f} | this mark is wrong | taken away"]
    (home / "notes.txt").write_text("\n".join(["# mine", *notes, ""]), encoding="utf-8")
    (home / "answers.txt").write_text("\n".join([*sent, ""]), encoding="utf-8")
    return {s["label"]: len(s["songs"][0]["tracks"][0]["marks"]) for s in before["data"]}


def by_hand(home, **names):
    """gives services other names in site.txt, all at once"""
    conf = home / "site.txt"
    new = lambda m: f"{names.get(m[1], m[1])} = "
    conf.write_text(re.sub(rf"(?m)^(.+) = {FOLDER}", new, conf.read_text(encoding="utf-8")), encoding="utf-8")


def test_notes_answers_and_the_day_go_along_with_a_new_name(two):
    home = two / "recordings site"
    conf, marks = home / "site.txt", write_to_ben(home)
    soon, later = str(date.today() + timedelta(9)), str(date.today() + timedelta(100))

    def make(*args, **names):
        by_hand(home, **names)
        r = tool("make_site.py", *args, "--site", home)
        assert r.returncode == 0 and "left out" not in r.stdout, r.stdout + r.stderr
        return by_service(home), r.stdout

    week, next_ = (marks["week"] - 1, [(2, "For week | and more")], ["some"], soon), (marks["next"] - 1, [(2, "For next | and more")], ["no"], later)
    assert make()[0] == {"week": week, "next": next_}
    words = (home / "notes.txt").read_bytes()
    now, said = make(two / "week report", "--label", "#1 | Morning")
    assert now == {"#1 | Morning": week, "next": next_} and "Due soon: week" in said
    assert (home / "notes.txt.before").read_bytes() == words and "# mine\n" in (home / "notes.txt").read_text(encoding="utf-8")
    now, said = make(**{"\\#1 | Morning": "January 6"})  # by hand
    assert now == {"January 6": week, "next": next_} and "Due soon: January 6" in said
    now, said = make(**{"January 6": "next", "next": "January 6"})  # two trade their names
    assert now == {"next": week, "January 6": next_} and "Due soon: next" in said
    assert make()[0] == now

    # the older one is taken off by hand, and the newer one gets its name: not its day, and not what was written about it
    text = "".join(q for q in conf.read_text(encoding="utf-8").splitlines(True) if not q.startswith(f"next = {two}"))
    conf.write_text(text.replace(f"\nJanuary 6 = {two}", f"\nnext = {two}"), encoding="utf-8")
    now, said = make()
    assert now == {"next": next_} and "Due" not in said
    assert "# next | One | Ben | 0:02.0 | For week | and more" in (home / "notes.txt").read_text(encoding="utf-8")


def test_a_service_that_gets_the_name_of_one_that_left(two):
    """it got the old one's private notes, answers and decisions, when the old one had left before"""
    home = two / "recordings site"
    conf, marks = home / "site.txt", write_to_ben(home)
    conf.write_text(re.sub(rf"(?m)^week = {FOLDER}.*\n", "", conf.read_text(encoding="utf-8")), encoding="utf-8")
    mine = (marks["next"] - 1, [(2, "For next | and more")], ["no"])

    r = tool("make_site.py", two / "next report", "--label", "week", "--site", home)  # both in one run
    now = by_service(home)
    assert r.returncode == 0 and [*now] == ["week"] and now["week"][:3] == mine, r.stdout + r.stderr
    assert "hold 3 line(s) from before about another service called week" in r.stdout

    for name in ("notes.txt", "answers.txt"):  # a service that left long ago: nothing but its lines is known
        text = (home / name).read_text(encoding="utf-8")
        (home / name).write_text(text.replace("# week |", "Easter |"), encoding="utf-8")
    assert by_service(home) == now
    by_hand(home, week="Easter")
    r = tool("make_site.py", "--site", home)
    now = by_service(home)
    assert r.returncode == 0 and [*now] == ["Easter"] and now["Easter"][:3] == mine and "another service called Easter" in r.stdout, r.stdout + r.stderr
    assert "# Easter | One | Ben | 0:02.0 | For week | and more\n" in (home / "notes.txt").read_text(encoding="utf-8")
    r = tool("make_site.py", "--site", home)
    assert "another service" not in r.stdout and by_service(home) == now


def test_a_new_name_is_kept_when_the_site_stops(two):
    """the names were traded, and the tracks of one service are away: nothing may be traded back at the next run"""
    home = two / "recordings site"
    write_to_ben(home)
    assert tool("make_site.py", "--site", home).returncode == 0
    was = by_service(home)
    by_hand(home, week="next", next="week")
    (two / "next").rename(two / "away")
    for _ in range(2):
        assert tool("make_site.py", "--site", home).returncode == 1
    (two / "away").rename(two / "next")
    assert tool("make_site.py", "--site", home).returncode == 0 and by_service(home) == {"week": was["next"], "next": was["week"]}


SONGS = [("Talk", 0, 20), ("Grace", 30, 60), ("Hosanna", 70, 100), ("Grace", 110, 140)]


def with_songs(rows):
    """what the pages know about Ben in these songs: 12.6 s into every song of SONGS that was sung there is a mark"""
    songs = []
    for k, (title, a, b) in enumerate(rows, 1):
        dots = [[round(t + 12.6 - a, 1), -50, "C", 1.0, 1, 60] for _, t, _ in SONGS if a <= t + 12.6 < b]
        songs.append(dict(id=f"s/{k}", title=title, span=[a, b], tracks=[dict(id=f"s/{k}-p1", who="p1", sec=b - a, dots=dots, held=1, marks=[d[:4] for d in dots])]))
    return dict(people=["Ben"], data=[dict(id="", label="Sunday", songs=songs, fair=dict(people={}))])


def test_notes_and_decisions_stay_with_their_moment(tmp_path):
    """songs in setup.txt were moved, deleted, renamed or swapped: a line belongs to a moment in the recording, not to the number of a song"""
    for n, (new, lost) in enumerate((
        ([SONGS[0], ("Grace", 27, 60), *SONGS[2:]], 0),
        ([SONGS[0], ("Grace", 30.4, 60), *SONGS[2:]], 0),
        (SONGS[1:], 1),
        ([SONGS[0], ("Amazing", 30, 60), *SONGS[2:]], 0),
        ([SONGS[0], ("Hosanna", 30, 60), ("Grace", 70, 100), SONGS[3]], 0),
        ([("3", 0, 20), ("305", 30, 60), ("305", 70, 100), ("4", 110, 140)], 0),  # hymns by their numbers
        ([("All", 0, 60), ("Rest", 60, 82.6), ("End", 82.6, 140)], 0),
    )):
        s = website.Site(tmp_path / str(n))
        s.add(empty_report(tmp_path / f"{n} report"), "Sunday")
        (s.folder / "cache").mkdir()
        said, old, ids = [], with_songs(SONGS), {"Ben": "p1"}
        leader_notes.add(s.folder, old, "s/4-p1", 30.9, "at 140.9 | and more")  # a second after the end is allowed
        for k, g in enumerate(old["data"][0]["songs"]):
            leader_notes.add(s.folder, old, f"s/{k + 1}-p1", 12.6, f"at {g['span'][0] + 12.6:.1f} | and more")
        mark = "Sunday | Ben | {} {} | 0:12.6 | this mark is wrong | taken away\n"
        (s.folder / "answers.txt").write_text("".join(mark.format(k, a) for k, (a, _, _) in enumerate(SONGS, 1)), encoding="utf-8")
        old["data"][0]["id"] = s.id(s.services[0][1])
        assert website.follow(s, old, said.append) and not (s.folder / "notes.txt.before").exists()
        for _ in range(2):  # the second time there is nothing to move
            state = with_songs(new)
            state["data"][0]["id"] = old["data"][0]["id"]
            website.follow(s, state, said.append)
        assert len(said) == 2 * lost and all("line" in q and "not in any song" in q for q in said), said
        said.clear()
        leader_notes.put(s.folder, state["data"], ids, said.append)
        answers.put(s.folder, state["data"], ids, said.append)
        songs = state["data"][0]["songs"]
        notes = [(round(g["span"][0] + q["t"], 1), q["text"]) for g in songs for q in g["tracks"][0].get("notes", [])]
        assert not said and len(notes) == 5 - lost and all(text == f"at {t} | and more" for t, text in notes), (notes, said)
        assert not any(g["tracks"][0]["marks"] for g in songs) and sum(len(g["tracks"][0].get("wrong", [])) for g in songs) == 4 - lost
        assert "0:12.6 | at 12.6" in (s.folder / "notes.txt.before").read_text(encoding="utf-8")


def test_songs_that_overlap_keep_their_own_notes():
    """a title was corrected in the third song, and a mark at the end of the first one went to the second"""
    songs = lambda *rows: [dict(title=t, span=[a, b]) for t, a, b in rows]
    old = songs(("One", 0, 100), ("Two", 95, 200), ("Thre", 210, 300), ("Four", 300.5, 400))
    note, mark = "Sunday | {} | Ben | {} | Breathe", "Sunday | Ben | {} | {} | this mark is wrong | taken away"
    at = lambda new, n, time: (leader_notes.move(note.format(old[n - 1]["title"], time), old, new), answers.move(mark.format(f"{n} {old[n - 1]['title']}", time), old, new))
    there = lambda title, n, time: (note.format(title, time), mark.format(f"{n} {title}", time))

    new = songs(("One", 0, 100), ("Two", 95, 200), ("Three", 210, 300), ("Four", 300.5, 400))
    for n, time in ((1, "1:37.0"), (1, "1:40.8"), (2, "0:02.0"), (4, "0:03.0")):
        assert at(new, n, time) == there(old[n - 1]["title"], n, time)
    assert at(new, 3, "1:30.8") == there("Three", 3, "1:30.8")  # a second after its end, where the next one has begun
    assert at(new[1:], 2, "0:02.0") == there("Two", 1, "0:02.0") and at(new[1:], 1, "1:37.0") == there("Two", 1, "0:02.0")
    assert at(songs(("One", 3, 100), ("Two", 95, 200)), 1, "1:37.0") == there("One", 1, "1:34.0")  # it starts later
    assert at(songs(("One", 0, 96), ("Two", 95, 200)), 1, "1:36.5") == there("Two", 2, "0:01.5")  # it ends before that now
    assert at(songs(("Two", 0, 100), ("One", 95, 200)), 1, "1:37.0") == there("Two", 1, "1:37.0")  # the two titles were swapped


def test_a_song_that_starts_later_after_all(week):
    """the same with the real programs"""
    home, conf = week / "recordings site", week / "week report" / "setup.txt"
    assert tool("make_site.py", "--site", home).returncode == 0
    marks = [m[0] for m in pages(home)["Ben"][1]["data"][0]["songs"][0]["tracks"][0]["marks"]]
    (home / "notes.txt").write_text("week | One | Ben | 0:09.5 | Breathe\n", encoding="utf-8")
    (home / "answers.txt").write_text(f"week | Ben | 1 One | 0:{marks[-1]:04.1f} | this mark is wrong | taken away\n", encoding="utf-8")
    conf.write_text(conf.read_text(encoding="utf-8").replace("0:00-0:16 One", "0:02-0:16 First"), encoding="utf-8")
    for call in (["analyze.py", week / "week", "--no-piano-model"], ["make_site.py", "--site", home]):
        r = tool(*call)
        assert r.returncode == 0 and ".txt line" not in r.stdout, r.stdout + r.stderr
    song = pages(home)["Ben"][1]["data"][0]["songs"][0]
    assert song["title"] == "First" and "span" not in song and [n["t"] for n in song["tracks"][0]["notes"]] == [7.5]
    assert marks[-1] >= 2 and [w["state"] for w in song["tracks"][0]["wrong"]] == ["agree"] and round(marks[-1] - 2, 1) not in [m[0] for m in song["tracks"][0]["marks"]]


def test_a_wrong_time_that_is_corrected_again_brings_the_lines_back(tmp_path):
    """a typing mistake in setup.txt switched notes and decisions off for good"""
    s = website.Site(tmp_path / "site")
    s.add(empty_report(tmp_path / "report"), "Sunday")
    (s.folder / "cache").mkdir()
    notes, sent = s.folder / "notes.txt", s.folder / "answers.txt"
    notes.write_text("# mine | One\nSunday | Talk | Ben | 0:12.6 | Lovely\nSunday | Grace | Ben | 0:12.6 | Breathe | and more\n", encoding="utf-8")
    sent.write_text("Sunday | Ben | could hear themselves: no\nSunday | Ben | 2 Grace | 0:12.6 | this mark is wrong | taken away\n", encoding="utf-8")
    words = lambda: (notes.read_text(encoding="utf-8"), sent.read_text(encoding="utf-8"))
    before, said, ids = words(), [], {"Ben": "p1"}

    def check(*rows, label="Sunday"):
        said.clear()
        s.services = [(label, s.services[0][1])]
        state = with_songs(rows)
        state["data"][0].update(id=s.id(s.services[0][1]), label=label)
        website.follow(s, None, said.append)  # as make_site.py does at the start
        website.follow(s, state, said.append)
        leader_notes.put(s.folder, state["data"], ids, said.append)
        answers.put(s.folder, state["data"], ids, said.append)
        songs = state["data"][0]["songs"]
        shown = [(round(g["span"][0] + q["t"], 1), q["text"]) for g in songs for q in g["tracks"][0].get("notes", [])]
        return shown, sum(len(g["tracks"][0]["marks"]) for g in songs)

    talk, lovely = SONGS[0], (12.6, "Lovely")
    whole = ([lovely, (42.6, "Breathe | and more")], 1)  # the mark in Talk
    assert check(talk, ("Grace", 30, 60)) == whole and words() == before and not said
    assert check(talk, ("Grace", 50, 60)) == ([lovely], 1) and len(said) == 2 and all("not in any song" in q for q in said)
    assert check(talk, ("Grace", 49, 60)) == ([lovely], 1) and not said  # still wrong
    assert check(talk, ("Grace", 30, 60)) == whole and words() == before and not said

    # back at another place, in a service that has another name by now
    check(talk, ("Grace", 50, 60))
    assert check(talk, ("Grace", 50, 60), label="January 6") == ([lovely], 1)
    assert check(talk, ("Amazing", 32, 60), label="January 6") == whole and not said
    assert "\nJanuary 6 | Amazing | Ben | 0:10.6 | Breathe | and more\n" in words()[0]

    # the leader wrote the line in another way, or deleted it: it stays as it is
    check(talk, ("Grace", 50, 60), label="January 6")
    notes.write_text(words()[0].replace("Breathe", "Breathe here"), encoding="utf-8")
    sent.write_text("", encoding="utf-8")
    assert check(talk, ("Grace", 30, 60), label="January 6") == ([lovely], 2) and "# January 6 | Amazing | Ben | 0:10.6 | Breathe here" in words()[0]
    assert json.loads((s.folder / "cache" / "state").read_text(encoding="utf-8"))["off"] == []


def test_a_name_that_is_used_again(two):
    """notes about last year's Easter were shown on the new one"""
    home = two / "recordings site"
    write_to_ben(home)
    old = (home / "notes.txt").read_text(encoding="utf-8").splitlines()
    conf = home / "site.txt"
    due(home, "week")
    conf.write_text(conf.read_text(encoding="utf-8").replace("\ndelete after = 100 days\n", "\n", 1), encoding="utf-8")
    shutil.copytree(two / "week report", two / "new report")
    (two / "next").rename(two / "away")
    (home / "cache" / "state").rename(home / "state")
    assert tool("make_site.py", "--site", home, "--delete-old").returncode == 1  # nothing is deleted yet
    assert (home / "notes.txt").read_text(encoding="utf-8").splitlines() == old
    (home / "state").rename(home / "cache" / "state")
    (two / "away").rename(two / "next")
    r = tool("make_site.py", two / "new report", "--label", "week", "--delete-old", "--site", home)
    assert r.returncode == 0 and "left out" not in r.stdout and "from before" not in r.stdout, r.stdout + r.stderr
    now = by_service(home)
    assert now["week"][0] == 1 and now["week"][1:3] == ([], []) and now["next"][1:3] == ([(2, "For next | and more")], ["no"])
    lines = (home / "notes.txt").read_text(encoding="utf-8").splitlines()
    assert lines == [f"# {q}" if q.startswith("week") else q for q in old]

    # a report that was only moved: its line is deleted by hand and it is added again. The notes come back, and the program says so
    (two / "next report").rename(two / "moved report")
    conf.write_text(re.sub(r"(?m)^next = .*\n", "", conf.read_text(encoding="utf-8")), encoding="utf-8")
    r = tool("make_site.py", two / "moved report", "--label", "next", "--site", home)
    assert r.returncode == 0 and "hold 3 line(s) for next from before" in r.stdout and by_service(home)["next"][:3] == now["next"][:3], r.stdout + r.stderr


def test_what_was_written_about_the_last_service(week):
    home = week / "recordings site"
    (home / "notes.txt").write_text("week | One | Ben | 0:02 | Breathe\n", encoding="utf-8")
    due(home, "week")
    assert tool("make_site.py", "--site", home, "--delete-old").returncode == 0
    assert (home / "notes.txt").read_text(encoding="utf-8") == "# week | One | Ben | 0:02 | Breathe\n"


def test_an_older_service_that_is_added_later(two):
    """the new one goes on top and counts as the latest, so a page said that it got worse when it got better"""
    home = two / "recordings site"
    conf = home / "site.txt"
    for name, state in (("week", 1), ("next", 0)):  # Ben: a bad day, then a good one
        f = two / f"{name} report" / "results.json"
        found = json.loads(f.read_text(encoding="utf-8"))
        note = next(u for u in found["voice_notes"] if u["who"] == "Ben")
        found["voice_notes"] += [dict(note, a=3 * k, b=3 * k + 1, len=1.0, state=state, off=-60 * state) for k in range(60)]
        f.write_text(json.dumps(found), encoding="utf-8")
    conf.write_text(re.sub(r"(?m)^week = .*\n", "", conf.read_text(encoding="utf-8")), encoding="utf-8")

    def make(*args):
        r = tool("make_site.py", *args, "--site", home)
        assert r.returncode == 0, r.stderr
        v = pages(home)["Ben"][1]
        return {s["label"]: s["fair"]["people"][v["me"]].get("than") for s in v["data"]}, "Latest service:" in r.stdout, r.stdout

    than, hint, said = make(two / "week report")
    assert than == {"week": "more", "next": None} and hint and "Latest service:        week." in said and "move its line down under [services]" in said
    text = conf.read_text(encoding="utf-8")
    line = re.search(rf"(?m)^week = {FOLDER}.*\n", text)[0]
    conf.write_text(text.replace(line, "").replace("\n\n[links]", f"\n{line}\n[links]"), encoding="utf-8")
    assert make(two / "week report")[:2] == ({"next": "less", "week": None}, False)  # and it stays there
    assert "counts as the latest" in conf.read_text(encoding="utf-8")
    assert "Latest service" not in tool("make_site.py", two / "week report", "--site", two / "a new site").stdout


# ---- what the pages show, drawn without a browser --------------------------------------------------------------------------

BROWSER = r"""
const any=new Proxy(function(){},{get:(t,k)=>k===Symbol.toPrimitive?()=>'':any,set:()=>true,apply:()=>any,construct:()=>any});
const {js,data,hash,stored,taps}=JSON.parse(require('fs').readFileSync(0,'utf8')),on={},app={insertAdjacentHTML(){}},sent=[];
const document={querySelector:s=>s==='.app'?app:any,querySelectorAll:()=>[],addEventListener:(k,f)=>on[k]=f};
const localStorage={getItem:()=>stored,setItem:(k,v)=>out.stored=v},out={stored,sent},location={hash,pathname:'/',href:'http://here/'};
new Function('document','localStorage','location','Audio','IntersectionObserver','history','addEventListener','scrollTo','scrollY','innerWidth','navigator',js+';return show')(
 document,localStorage,location,any,any,{},()=>{},()=>{},0,1000,{share:async d=>{sent.push(d.text)}})(data);
(async()=>{for(const dataset of taps){const b={tagName:'BUTTON',dataset};on.click({target:{closest:s=>s==='a,button'?b:null}});await 0}
console.log(JSON.stringify({...out,html:app.innerHTML}))})()
"""
drawing = pytest.mark.skipif(not shutil.which("node"), reason="needs node")


def drawn(data, hash="", stored=None, taps=()):
    """what site.js writes into a page: dict(html, stored, sent). stored: what the phone keeps. taps: the data of buttons, one after the other"""
    js = (ROOT / "trackcheck" / "site.js").read_text(encoding="utf-8")
    ask = json.dumps(dict(js=js, data=data, hash=hash, stored=stored, taps=taps))
    r = subprocess.run(["node", "-e", BROWSER], input=ask, capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


@pytest.fixture
def later(two):
    """a site with the older service alone. The function adds the next one, where Anna and Cara are missing and Dan is new"""
    home = two / "recordings site"
    conf = home / "site.txt"
    conf.write_text(re.sub(r"(?m)^next = .*\n", "", conf.read_text(encoding="utf-8")), encoding="utf-8")
    assert tool("make_site.py", "--site", home).returncode == 0

    def add():
        r = tool("make_site.py", two / "next report", "--label", "next", "--site", home)
        assert r.returncode == 0, r.stderr

    return home, add


def test_a_page_that_is_open_still_knows_who_is_who_after_the_next_service(later):
    """a note for Anna was saved for Ben, because he was the first person now"""
    home, add = later
    mine = lambda: {n: [t["id"] for s in v["data"] if s["label"] == "week" for g in s["songs"] for t in g["tracks"]] for n, (_, v) in pages(home).items()}
    before = mine()
    with opened(home) as (_, ask, note):
        add()
        assert ask(note("Anna"))[0] == 200
    assert {n: i for n, i in mine().items() if n != "Dan"} == before and len(pages(home)) == 4
    assert {n: [q[1] for q in by_service(home, n).values() if q[1]] for n in pages(home)} == dict(Anna=[[(1, "Lovely")]], Ben=[], Cara=[], Dan=[])


@drawing
def test_answers_wait_on_the_phone_until_they_are_sent(later):
    home, add = later
    v = pages(home)["Ben"][1]
    t = v["data"][0]["songs"][0]["tracks"][0]
    at = [m[0] for m in t["marks"]]
    tap = dict(wm=t["id"], at=str(at[0]))
    page = drawn(v, stored="{}", taps=[tap])
    line = f"week | Ben | 1 One | 0:{at[0]:04.1f} | this mark is wrong"
    add()
    v, here = pages(home)["Ben"][1], t["id"].rpartition("-")[0]
    old = json.dumps(dict(wrong=[[f"{here}-p2", at[0]], [f"{here}-p3", at[0]]], sent=[]))  # tapped before people had ids that stay
    for stored in (page["stored"], old):
        assert "1 answer not sent yet" in drawn(v, stored=stored)["html"]
        now = drawn(v, stored=stored, taps=[dict(out="")])
        assert now["sent"] == [line] and "Sent to your leader" in drawn(v, stored=now["stored"])["html"]
        assert json.loads(drawn(v, stored=stored, taps=[tap])["stored"])["wrong"] == []  # Undo
    old = json.dumps(dict(wrong=[[f"{here}-p2", at[0]]], sent=[f"{here}-p2 {at[0]:g}"]))
    assert "Sent to your leader" in drawn(v, stored=old)["html"]


@drawing
def test_a_song_without_any_sound(week):
    """a wrong time in setup.txt made the whole page of the leader blank"""
    home, conf = week / "recordings site", week / "week report" / "setup.txt"
    for n, f in dict(Anna=220, Ben=330, Cara=440).items():  # only a hiss at the start
        x = voice(f, int(f))
        sf.write(week / "week" / f"{n}.wav", np.concatenate([x[: 48000 * 12] * 1e-3, x]), 48000)
    text = conf.read_text(encoding="utf-8")
    conf.write_text(text.replace("0:00-0:16 One", "0:00-0:11 Talk\n0:12-0:28 One\n0:40-0:55 Two"), encoding="utf-8")
    (week / "week report" / "results.json").unlink()  # another recording
    r = tool("analyze.py", week / "week", "--no-piano-model")
    line = next(n for n, q in enumerate(conf.read_text(encoding="utf-8").splitlines(), 1) if "Two" in q)
    assert r.returncode == 1 and f"setup.txt line {line}: this song starts at 0:40, but the recording ends at 0:28." in r.stderr, r.stdout + r.stderr
    conf.write_text(conf.read_text(encoding="utf-8").replace("0:40-0:55 Two\n", ""), encoding="utf-8")
    for call in (["analyze.py", week / "week", "--no-piano-model"], ["make_site.py", "--site", home]):
        r = tool(*call)
        assert r.returncode == 0, r.stderr
    assert "week: song 1, Talk at 0:00, holds no sound" in r.stdout and "song 2" not in r.stdout
    lead = leads(home)
    songs = lead["data"][0]["songs"]
    assert [len(g["tracks"]) for g in songs] == [0, 4]
    for hash in ("", "#people", f"#{songs[1]['id']}/everyone"):
        html = drawn(lead, hash)["html"]
        assert "Talk" not in html and ("People" in html if "people" in hash else f'href="#{songs[1]["id"]}/' in html)


def test_what_a_messenger_puts_in_front_and_a_change_of_mind(tmp_path):
    state, ids = one_service("Sunday, January 6"), {"Ben": "p1"}
    data = [dict(one_service("January 6")["data"][0], id="t"), *state["data"]]  # one name ends like the other
    heard, mark = "Sunday, January 6 | Ben | could hear themselves: ", "Sunday, January 6 | Ben | 1 One | 0:02.0 | this mark is wrong"
    said, file = [], tmp_path / "answers.txt"
    lines = lambda: [q for q in file.read_text(encoding="utf-8").splitlines() if not q.startswith("#")]
    paste = lambda text: answers.paste(tmp_path, data, ids, text, lambda *q: said.append(q))
    assert paste(f"[9:14 PM, 1/6/2030] Ben | sound: {heard}a little\n> {mark}") == 2 and lines() == [f"{heard}a little", mark] and not said
    assert paste(f"{heard}a little\n[9:15 PM] Ben: {mark}") == 0
    assert [paste(heard + q) for q in ("no", "no", "a little")] == [1, 0, 1]
    assert paste("Ben: january 6 | Ben | could hear themselves: no") == 1
    for name in ("Youth - January 6", "Youth: January 6"):
        with pytest.raises(ValueError, match=f"no service on the site is called {name}"):
            paste(f"{name} | Ben | could hear themselves: yes")
    fronts = ["", "> ", "\u200e[06.01.30, 21:14:05] B. Smith: ", "> [9:14 PM] Ben: ", "1/6/30, 9:14\u202fPM - Ben S: ", "06.01.2030, 21:14 - Ben: ", "Ben, [1/6/2030 9:14 PM]: "]
    bare = lambda name: [answers._bare(f"{q}{name} | Ben | x", data, ids) for q in fronts]
    assert answers._bare("[9:14 PM] January 6 | Ben | x", data, ids) == "January 6 | Ben | x"
    assert set(bare("January 6")) == {"January 6 | Ben | x"} and set(bare("Sunday, January 6")) == {"Sunday, January 6 | Ben | x"}
    for name in ("Youth - January 6", "Youth: January 6", "Youth, January 6", "Youth (January 6", "Youth > January 6", "Youth 2: January 6"):
        assert not any(q.startswith("January 6") for q in bare(name)), name  # another service, that is renamed or not here any more

    answers.settle(tmp_path, answers.parse(mark, data, ids)["id"], keep=False)
    now = json.loads(json.dumps(data))
    answers.put(tmp_path, now, ids, said.append)
    assert [s.get("heard") for s in now] == [{"p1": "no"}, {"p1": "some"}] and not said
    assert [len(s["songs"][0]["tracks"][0]["marks"]) for s in now] == [1, 0]

    # a service that is not here any more is not taken for one that is, and the good line is kept
    was = lines()
    assert paste(f"Hi!\nFriday, {heard[8:]}yes\n{heard}yes") == 1 and lines() == [*was, f"{heard}yes"]
    assert said == [("Friday, January 6 | Ben | could hear themselves: yes", "no service on the site is called Friday, January 6")]


def test_lines_that_were_not_understood_are_shown(desk):
    home, ask, _ = desk
    status, said = ask(dict(do="answers", text="week | Ben | could hear themselves: no\nweek | Dan | could hear themselves: no"))
    assert status == 200 and json.loads(said)["left"] == [["week | Dan | could hear themselves: no", "nobody on the site is called Dan"]]
    assert by_service(home)["week"][2] == ["no"]
    js = (ROOT / "trackcheck" / "site.js").read_text(encoding="utf-8")
    assert "if(!b.left.length)return location.reload()" in js and "'Not understood: '+x[1]" in js


@drawing
def test_what_is_wrong_in_site_txt_is_said_in_russian_too(tmp_path, monkeypatch):
    """the page with the notes shows it. What has to be typed stays as it is"""
    s, said = website.Site(tmp_path / "site"), []
    s.save()
    text = s.conf.read_text(encoding="utf-8")
    top, count = lambda q: text.replace("\n[site]\n", f"\n[site]\n{q}\n"), len(text.splitlines())
    for new in (
        top("delete after = soon"), top("colour = blue"), text.replace("= English\n\n", "= German\n\n"), text.replace(s.password, "short"), text + "half a li\n",
        text + "January 6 = today\n", text.replace("\n[services]\n", "\n[services]\nA = /a\nA = /b\n"),
    ):  # fmt: skip
        s.conf.write_text(new, encoding="utf-8")
        with pytest.raises(SystemExit) as e:
            website.Site(s.folder)
        said.append(str(e.value))
    for system, windows in (("win32", True), ("darwin", False), ("linux", False)):
        monkeypatch.setattr(trackcheck, "WINDOWS", windows)
        monkeypatch.setattr(trackcheck.sys, "platform", system)
        no = PermissionError(13, "нет доступа", "/Анна/site.txt")
        said += [trackcheck.busy(no, "save again"), "It is saved, only the pages are not made again yet. " + trackcheck.busy(no, "load this page again")]
    monkeypatch.undo()
    assert len(set(said)) == 13 and f"site.txt line {count + 1}: write it as: something = something" in said
    js = re.fullmatch(r"<script>(.*)</script>", website_page.russian(), re.S)[1]
    run = r"""const any=new Proxy(function(){},{get:(t,k)=>k===Symbol.toPrimitive?()=>'':k===Symbol.iterator?()=>[][Symbol.iterator]():any,set:()=>true,apply:()=>any,construct:()=>any});
const {js,said}=JSON.parse(require('fs').readFileSync(0,'utf8')),window={prompt:m=>m};
new Function('window','document','localStorage','navigator','MutationObserver',js)(window,any,{getItem:()=>'ru'},{},any);
console.log(JSON.stringify(said.map(s=>window.prompt(s))))"""
    r = subprocess.run(["node", "-e", run], input=json.dumps(dict(js=js, said=said)), capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    now = json.loads(r.stdout)
    assert f"site.txt, строка {count + 1}: напишите так: something = something" in now, now
    for a, b in zip(said, now):
        english = re.sub(r"site\.txt|Windows|Mac|something = something|delete after = 90 days|colour = blue|languages|English|Russian", "", b)
        assert a != b and not re.search("[A-Za-z]", english), b


start = lambda k: 100.004321 + k * 1.25 + 1.5 * (k // 4) + 30 * (k // 32)  # four notes in a breath


def sung(bad):
    """64 notes of each of four singers in two songs, off where bad says so: {name: numbers of notes}"""
    return [dict(who=w, part="voices", song=k // 32, a=start(k), b=start(k) + 1, len=1.0, key=0,
                 target=57 + 3 * i + (0, 2, 4, 5, 7, 4, 2, 9)[(k * k // 3 + 5 * k * (k // 32)) % 8], off=-60.0 if k in bad.get(w, ()) else 3.0, state=int(k in bad.get(w, ())))
            for i, w in enumerate(("Anna", "Ben", "Cara", "Dan")) for k in range(64)]  # fmt: skip


def test_a_mark_that_was_taken_away_counts_nowhere(tmp_path, monkeypatch):
    """as if the note had been unclear from the start: the ranges, who stands apart, both services and the practice page"""
    off = {k for k in range(64) if k % 4 == 1}
    days = {"late": sung(dict(Ben=off, Anna={2, 20}, Cara={10, 60}, Dan={40})), "early": sung(dict(Ben={1, 5}, Cara={9})), "first": sung(dict(Dan={3}))}
    songs, looks = [("One", 99, 152), ("Two", 181, 234)], []
    s = website.Site(tmp_path / "site")
    for day in reversed(days):
        s.add(empty_report(tmp_path / day), day)
    x = np.random.default_rng(1).normal(0, 0.1, 24000 * 54).astype(np.float32)
    made = tmp_path / "made.html"
    made.write_text(practice_page.page(practice_page.song("One", "Ben", x, 99, [u for u in days["late"] if u["song"] == 0])), encoding="utf-8")

    def read(site, label, report, say):
        N, names = days[label], ["Anna", "Ben", "Cara", "Dan"]
        found = dict(voice_notes=N, melody_notes=[], places=[], songs=[dict(start=a) for _, a, _ in songs])
        tracks = lambda i: [dict(who=w, file=f"a/{label}{i}{w}.m4a", wave="0", sec=53.0, **website.dots(found, w, i)) for w in names]
        data = [dict(title=t, span=[a, b], clock="1:39", dur=53.0, tracks=tracks(i)) for i, (t, a, b) in enumerate(songs)]
        if label == "late":
            data[0]["tracks"][1]["practice"] = [str(made), "page.html"]
        share = {w: website.fair.share([u for u in N if u["who"] == w]) for w in names}
        people = {w: dict(n=q["n"], k=q["k"], lo=q["low"], hi=q["high"], sings=True) for w, q in share.items()}
        service = dict(old=False, id=site.id(report), label=label, songs=data, reports=[], fair=dict(apart=website.fair.stand_apart(N), people=people))
        return service, names, N, [dict(title=t, span=(a, b), notes=[u for u in N if u["song"] == i]) for i, (t, a, b) in enumerate(songs)]

    monkeypatch.setattr(website, "read_service", read)
    real = website.fair.stand_apart
    monkeypatch.setattr(website.fair, "stand_apart", lambda *a: looks.append(1) or real(*a))

    def shown():
        """everything on the pages apart from the answers themselves"""
        lead = json.loads(json.dumps(website.write(s)))
        all_ = [lead, *(v for _, v in sorted(pages(s.folder).values()))]
        assert not any("held" in d or "4321" in json.dumps(d) for v in all_ for d in (v, *v["data"]))  # what is kept to count again is only in cache/state
        for t in (t for v in all_ for d in v["data"] for g in d["songs"] for t in g["tracks"]):
            t.pop("wrong", None)
            assert not t.pop("again", None)  # the places that go wrong every time: none here
        return [v["data"] for v in all_]

    def lines():
        html = next((s.up / "p").glob("*/page.html")).read_text(encoding="utf-8")
        return [n[4] for q in json.loads(re.search(r'id="data" type="application/json">(.*?)</script>', html, re.S)[1])["lines"] for n in q["notes"]]

    website.build(s, lambda *a: None)
    before, late = shown(), lambda v: v[0][0]
    ben = s.short("Ben")
    both = lambda v: [len(x["again"]) for d in v[0] for g in d["songs"] for t in g["tracks"] if t["who"] == ben for x in t["then"]]
    assert late(before)["fair"]["apart"] == {ben: "more"} and late(before)["fair"]["people"][ben]["than"] == "more" and sum(both(before)) == 4
    assert lines() == [int(k in off) for k in range(32)]

    for gone in ({5}, off - {1, 33}):
        row = lambda k: f"late | Ben | {k // 32 + 1} {songs[k // 32][0]} | 0:{start(k) - songs[k // 32][1]:04.1f} | this mark is wrong | taken away"
        (s.folder / "answers.txt").write_text("\n".join(map(row, sorted(gone))) + "\n", encoding="utf-8")
        now = shown()
        count = len(looks)
        assert shown() == now and len(looks) == count  # counted once, not at every save
        assert lines() == [2 if k in gone else int(k in off) for k in range(32)]
        q, page = late(now)["fair"]["people"][ben], made.read_text(encoding="utf-8")
        assert (q["n"], q["k"]) == (64 - len(gone), 16 - len(gone)) and q["lo"] <= 100 * q["k"] / q["n"] <= q["hi"] and '"away"' not in page
        assert sum(both(now)) == 2
        if len(gone) > 1:
            assert late(now)["fair"]["apart"] == {} and "than" not in q
        kept, days["late"] = days["late"], [dict(u, state=2) if u["who"] == "Ben" and k - 64 in gone else u for k, u in enumerate(days["late"])]
        (s.folder / "answers.txt").replace(s.folder / "sent")
        website.build(s, lambda *a: None)
        assert shown() == now
        days["late"] = kept
        website.build(s, lambda *a: None)
        assert shown() == before

    (s.folder / "answers.txt").write_text((s.folder / "sent").read_text(encoding="utf-8"), encoding="utf-8")
    assert shown() == now and 2 in lines()
    (s.folder / "answers.txt").write_text((s.folder / "sent").read_text(encoding="utf-8").replace("taken away", "kept"), encoding="utf-8")
    assert shown() == before and lines() == [int(k in off) for k in range(32)]  # the leader put them back

    old = tmp_path / "old.html"
    old.write_text(re.sub(r'"begin": [\d.]+, ', "", made.read_text(encoding="utf-8")), encoding="utf-8")
    was = old.read_bytes()
    practice_page.take_away(old, [100.0 + k for k in range(54)])
    assert old.read_bytes() == was and b'"begin"' not in was

    # services that leave before the site is made again, also on a site from before, which has nothing to count with
    (s.folder / "sent").replace(s.folder / "answers.txt")
    f = s.folder / "cache" / "state"
    for day, kept in (("first", 2), ("early", 0)):
        state = json.loads(f.read_text(encoding="utf-8"))
        if not kept:
            del state["held"]
            f.write_text(json.dumps(state), encoding="utf-8")
        s.take_off([day])
        assert website.catch_up(s) == ([], [day]) and len(json.loads(f.read_text(encoding="utf-8")).get("held", {})) == kept
        assert late(shown())["fair"]["people"][ben]["k"] == 2


# ---- drummers --------------------------------------------------------------------------------------------------------------


def drummed(folder, *tracks, song="0:00-0:12 One", channels=0, long=12):
    """a report of made-up hits, and of a voice that holds nothing, as analyze.py leaves it. tracks: lines of setup.txt. channels: one file with so many"""
    (folder / "tracks").mkdir(parents=True, exist_ok=True)
    t = np.arange(48000 * long) / 48000
    hits = lambda k: np.sin(2 * np.pi * (100 + 50 * k) * t) * np.exp(-(t % 0.5) * 20) * 0.5
    for name, x in [("band.wav", np.stack([hits(k) for k in range(channels)], 1))] if channels else [(q.split(" = ")[0], hits(k)) for k, q in enumerate(tracks)]:
        sf.write(folder / "tracks" / name, x, 48000)
    report = folder / "report"
    report.mkdir(exist_ok=True)
    (report / "setup.txt").write_text("\n".join(["[tracks]", *tracks, "[songs]", song, ""]), encoding="utf-8")
    s = setup_file.load(report / "setup.txt", folder / "tracks")
    songs = [dict(start=g.start, end=g.end, title=g.title) for g in s.songs]
    found = dict(source=str(folder / "tracks"), sources=unchanged.sources(Sources(s)), songs=songs)
    (report / "results.json").write_text(json.dumps(dict(found, voice_notes=[], melody_notes=[], places=[], apart={})), encoding="utf-8")
    return report


def links(home):
    """{name: (address of the page, the services on it)}"""
    return {n: (k, [s["label"] for s in v["data"]]) for n, (k, v) in pages(home).items()}


def test_drummers_who_take_turns_have_pages_of_their_own(tmp_path):
    """everybody on the drums was one person called Drums, so they heard each other"""
    s, said = website.Site(tmp_path / "site"), []
    for day, name in (("first", "Tom"), ("second", "Jerry")):
        s.add(drummed(tmp_path / day, "Mic.wav = voice, Anna", f"Kick.wav = drums, {name}", f"Snare.wav = drums, {name}"), day)
    assert website.build(s, said.append) == ["Anna", "Jerry", "Tom"] and not [q for q in said if "drum" in q]
    now = links(s.folder)
    assert {n: days for n, (_, days) in now.items()} == {"Anna": ["second", "first"], "Jerry": ["second"], "Tom": ["first"]}
    tom, jerry = (sounds(pages(s.folder)[n][1]) for n in ("Tom", "Jerry"))
    assert tom and jerry and not tom & jerry

    s.add(drummed(tmp_path / "third", "Mic.wav = voice, Anna", "Kick.wav = drums, Stream"), "third")
    with pytest.raises(SystemExit, match="something other than"):
        website.ready(*s.services[0])


def test_drums_without_a_drummers_name_keep_their_link(tmp_path):
    """a name that came from the file is no person: the link must not change with the files, and a name of another track is not taken"""
    s = website.Site(tmp_path / "site")
    for n, (tracks, hint) in enumerate((
        (["Drum OH.wav = drums, Drum OH"], False),
        (["Drum OH.wav = drums, Drum OH", "Kick.wav = drums, Kick"], False),
        (["kick.wav = drums, Kick"], False),
        (["Kit.wav = drums, Kit"], False),
        (["Djembe.wav = drums, Djembe"], False),
        (["Bongos.wav = drums, Bongos"], False),
        (["04-Drums-240107_1003.wav = drums, Drums-240107 1003"], False),  # what older versions made of such a file
        (["04-Drums-240107_100312.wav = drums, Drums-240107"], False),
        (["13-14 Drums.wav = drums, 14 Drums"], False),
        (["Kick.wav = drums, Dan", "Snare.wav = drums, Snare"], True),
        (["Mic.wav = voice, Dan", "Kick.wav = drums, Dan"], True),  # the drummer sings too
    )):  # fmt: skip
        said, was = [], s.services[:]
        s.services = []
        s.add(drummed(tmp_path / f"{n}", *tracks), "day")
        website.build(s, said.append)
        assert links(s.folder)["Drums"][0] == s.person("Drums") and any('"Dan drums"' in q for q in said) == hint, (tracks, said, was)


def test_the_number_of_a_channel_is_no_drummer(tmp_path):
    """one file with many channels: a drum track without a name became a person called Channel 9, with another link than Drums"""
    s = website.Site(tmp_path / "site")
    for n, (rows, who, hint) in enumerate((
        (["channel 9 = drums"], "Drums", False),
        (["channel 9 = drums, channel 9"], "Drums", False),
        (["channel 9 = drums, Channel 9", "channel 10 = drums, Channel 10"], "Drums", False),
        (["channel 9 = drums, Jerry", "channel 10 = drums"], "Drums", True),
        (["channel 9 = drums, Jerry", "channel 10 = drums, Jerry"], "Jerry", False),
    )):  # fmt: skip
        said, s.services = [], []
        s.add(drummed(tmp_path / f"{n}", "channel 1 = voice, Anna", *rows, channels=10), "day")
        assert website.build(s, said.append) == ["Anna", who] and any("the drums are on the page" in q for q in said) == hint, (rows, said)


def test_what_was_written_to_the_drums_goes_along_to_the_drummer(tmp_path):
    """the drummer's name came into setup.txt later. Only for that service: nobody knows who played at the other one"""
    s, tracks, said = website.Site(tmp_path / "site"), "Mic.wav = voice, Anna", []
    for day in ("first", "second"):
        s.add(drummed(tmp_path / day, tracks, "Kick.wav = drums, Kick"), day)
    website.build(s, said.append)
    state = json.loads((s.folder / "cache" / "state").read_text(encoding="utf-8"))
    state.pop("drums", None)  # a site from before
    (s.folder / "cache" / "state").write_text(json.dumps(state), encoding="utf-8")
    rows = [f"{day} | One | {who} | 0:02.0 | for Drums | and more" for day in ("first", "second") for who in ("Drums", "Anna")]
    (s.folder / "notes.txt").write_text("\n".join(rows) + "\n", encoding="utf-8")
    (s.folder / "answers.txt").write_text("".join(f"{day} | drums | could hear themselves: no\n" for day in ("first", "second")), encoding="utf-8")
    name, plain = "Tom | T", "Tom / T"
    drummed(tmp_path / "first", tracks, f"Kick.wav = drums, {name}")
    said.clear()
    website.build(s, said.append)
    assert (s.folder / "notes.txt").read_text(encoding="utf-8").splitlines() == [rows[0].replace("| Drums |", f"| {plain} |"), *rows[1:]]
    assert (s.folder / "answers.txt").read_text(encoding="utf-8") == (
        f"first | {plain} | could hear themselves: no\nsecond | drums | could hear themselves: no\n")  # fmt: skip
    assert not any("left out" in q for q in said) and sum(f"are on the page of {name} now" in q for q in said) == 1
    mine = pages(s.folder)[name][1]["data"]
    assert [n["text"] for d in mine for g in d["songs"] for t in g["tracks"] for n in t["notes"]] == ["for Drums | and more"] and mine[0]["heard"]
    words, s.services = (s.folder / "notes.txt").read_bytes(), s.services[:1]  # the service with the drummer's name leaves
    for _ in range(2):
        said.clear()
        website.build(s, said.append)
        assert not any("drums" in q for q in said) and (s.folder / "notes.txt").read_bytes() == words


def test_a_note_to_the_drums_that_comes_back_finds_the_drummer(tmp_path):
    """its moment was in no song for a while, and the drummer got a name meanwhile, or at the same time"""
    for n, names in enumerate((("Kick", "Tom", "Tom"), ("Tom", "Tom", "Tom"), ("Kick", "Kick", "Tom"), ("Kick", "Kick", "Kick"))):
        s, said = website.Site(tmp_path / f"{n}"), []
        report = lambda name, song: drummed(tmp_path / f"{n} day", "Mic.wav = voice, Anna", f"Kick.wav = drums, {name}", song=song)
        s.add(report("Kick", "0:00-0:12 One"), "day")
        website.build(s, said.append)
        rows = "day | One | Drums | 0:00.5 | early\n", "day | Drums | 1 One | 0:00.5 | this mark is wrong\n"
        for f, row in zip(("notes.txt", "answers.txt"), rows):
            (s.folder / f).write_text(row, encoding="utf-8")
        words = lambda: tuple((s.folder / f).read_text(encoding="utf-8") for f in ("notes.txt", "answers.txt"))
        for name, song in zip(names, ("0:02-0:12 One", "0:02-0:12 One", "0:00-0:12 One")):
            said.clear()
            report(name, song)
            website.build(s, said.append)
            assert song[3] == "0" or words() == tuple(f"# {q}" for q in rows)
        who = "Drums" if names[2] == "Kick" else "Tom"
        assert words() == tuple(q.replace("Drums", who) for q in rows) and not any("notes.txt" in q for q in said), (names, said)
        assert "early" in json.dumps(pages(s.folder)[who][1])


def test_what_was_written_to_one_drummer_is_shown_to_nobody_else(tmp_path):
    """a private note to Tom stood on the page of Jerry, or on the page called Drums, whose link other drummers have"""
    s, said = website.Site(tmp_path / "site"), []
    s.add(drummed(tmp_path / "first", "Mic.wav = voice, Anna", "Kick.wav = drums, Kick"), "first")
    tom = ["Mic.wav = voice, Anna", "Kick.wav = drums, Tom"]
    s.add(drummed(tmp_path / "second", *tom), "second")
    website.build(s, said.append)
    (s.folder / "notes.txt").write_text("second | One | Tom | 0:02.0 | only for Tom\n", encoding="utf-8")
    (s.folder / "answers.txt").write_text("second | Tom | could hear themselves: no\n", encoding="utf-8")
    words = lambda: [(s.folder / f).read_bytes() for f in ("notes.txt", "answers.txt")]
    who = lambda: [n for n, (_, v) in pages(s.folder).items() if "only for Tom" in json.dumps(v)]
    before = words()
    for name, tracks in (("Drums", [*tom, "Hat.wav = drums, Hat"]), ("Jerry", ["Mic.wav = voice, Anna", "Kick.wav = drums, Jerry"])):
        shutil.rmtree(tmp_path / "second" / "tracks")
        drummed(tmp_path / "second", *tracks)
        said.clear()
        website.build(s, said.append)
        assert words() == before and who() == [] and "second" in links(s.folder)[name][1]
        assert any("notes.txt line 1 is left out: Tom has no recording" in q for q in said) and any("answers.txt line 1 is left out" in q for q in said)
        assert not any(d.get("heard") for _, v in pages(s.folder).values() for d in v["data"])
    shutil.rmtree(tmp_path / "second" / "tracks")
    drummed(tmp_path / "second", *tom)
    website.build(s, said.append)
    assert words() == before and who() == ["Tom"]


def test_no_folder_of_the_site_can_be_listed(week):
    """a web server that lists folders without a page showed the address of everybody's page to anyone who cut off the end of a link"""
    home = week / "recordings site"
    site, before = website.Site(home), links(home)
    for make in (lambda: website.build(site, lambda *a: None), lambda: website.catch_up(site)):  # also when only a link changes, and the tracks are away
        for f in site.up.glob("?/index.html"):
            f.unlink()
        make()
        assert {f.parent.name: f.read_bytes() for f in site.up.glob("?/index.html")} == dict.fromkeys("acpr", b"")
        site.links["Anna"] = 2
    now = links(home)
    assert set(now) == set(before) == {"Anna", "Ben", "Cara"} and now["Ben"] == before["Ben"] and now["Anna"] != before["Anna"]
    assert sounds(pages(home)["Anna"][1]) <= on_disk(home)


def test_a_link_that_was_taken_back_stays_dead_when_its_line_is_deleted(week):
    """without a line everybody started at 1 again, and that was the link that had got into the wrong hands"""
    home = week / "recordings site"
    conf, first = home / "site.txt", links(home)["Anna"][0]
    edit = lambda old, new: conf.write_text(conf.read_text(encoding="utf-8").replace(old, new), encoding="utf-8")

    def make(*args):
        r = tool("make_site.py", "--site", home, *args)
        assert r.returncode == 0, r.stderr
        return links(home)["Anna"][0], r.stdout

    second, _ = make("--new-link", "Anna")
    assert second != first
    edit("Anna = 2\n", "")
    now, said = make()
    assert now == second and "New link" not in said and website.Site(home).links["Anna"] == 2

    site = website.Site(home)  # she leaves, her line goes, and she comes back later
    service = site.services.pop()
    del site.links["Anna"]
    website.empty(site)
    site.save()
    site = website.Site(home)
    site.add(service[1], service[0])
    website.build(site, lambda *a: None)
    assert links(home)["Anna"][0] == second and "Anna" not in site.links

    site.links["Anna"] = 2
    site.save()
    edit("Anna = 2\n", "Anna = 1\n")  # the leader had raised the number of the wrong person, and the link that was sent has to work again
    assert make()[0] == first
    edit("Anna = 1\n", "")
    assert make()[0] == first and make("--new-link", "Anna")[0] == second


def test_lines_that_are_switched_off_in_site_txt_stay(tmp_path):
    """a service with a # in front was gone from the file after the next run, with the path of its report"""
    s = website.Site(tmp_path / "site")
    for n in ("Easter", "Sunday"):
        s.add(empty_report(tmp_path / n), n)
    s.links["Ben"] = 2
    s.save()
    text, easter = s.conf.read_text(encoding="utf-8"), f"Easter = {tmp_path / 'Easter'}"
    text = text.replace("[site]\ntitle", "[site]\n# title = Youth\ntitle").replace(easter, f"# {easter}")
    s.conf.write_text(text.replace("\nBen = 2", "\n# Ben left in May\nBen = 2\n# Ben = 3") + "# days\n", encoding="utf-8")
    for _ in range(3):
        t = website.Site(s.folder)
        assert [a for a, _ in t.services] == ["Sunday"] and t.links == {"Ben": 2, "# Ben": 3}  # somebody can be called "# Ben"
        t.save()
    text = t.conf.read_text(encoding="utf-8")
    parts = dict(re.findall(r"(?ms)^\[(\w+)\]\n(.*?)(?=^\[|\Z)", text))
    for part, line in (("site", "# title = Youth"), ("services", f"# {easter}"), ("links", "# Ben left in May"), ("added", "# days")):
        assert text.count(f"\n{line}\n") == 1 and line in parts[part]
    assert text.startswith(website.HEAD + "\n[site]") and text.count(website.HEAD) == 1
    t.conf.write_text(text.replace(f"# {easter}", easter), encoding="utf-8")
    assert [a for a, _ in website.Site(s.folder).services] == ["Sunday", "Easter"]


def test_a_service_that_is_switched_off_for_a_while_keeps_its_day(tmp_path):
    """it counted as added today when it came back, so it stayed online longer than the people were told"""
    s, day = website.Site(tmp_path / "site"), date.today() - timedelta(30)
    names = ["Easter", "#2 Youth = night", "Sunday"]
    for n in names:
        s.add(empty_report(tmp_path / n.strip("#")), n)
        s.added[n] = day
    s.save()
    whole = s.conf.read_text(encoding="utf-8")
    lines = [f"{q} = {r}" for q, r in zip(("\\#2 Youth = night", "Easter"), [r for _, r in s.services[1:]])]
    assert all(f"\n{q}\n" in whole for q in lines)
    s.conf.write_text(whole.replace(lines[0], f"# {lines[0]}\n# not yet").replace(lines[1], f"#{lines[1]}"), encoding="utf-8")
    for _ in range(2):
        t = website.Site(s.folder)
        t.days = 30
        assert [a for a, _ in t.services] == ["Sunday"] and [a for a, _ in t.due()[0]] == ["Sunday"]
        t.save()
    text = t.conf.read_text(encoding="utf-8")
    for q in lines:
        text = text.replace(f"# {q}", q).replace(f"#{q}", q)
    t.conf.write_text(text, encoding="utf-8")
    t = website.Site(s.folder)
    t.save()
    assert t.added == dict.fromkeys(names, day)

    # a line that is gone takes its day along
    s.conf.write_text(whole.replace(f"{lines[1]}\n", ""), encoding="utf-8")
    website.Site(s.folder).save()
    assert "Easter" not in website.Site(s.folder).added


# ---- a folder that is used again -------------------------------------------------------------------------------------------


def noted(folder, times, song="0:00-0:12 One", long=12, **more):
    """a finished report of Anna, with a long note at each of these times. The first one is marked"""
    report = drummed(folder, "Mic.wav = voice, Anna", song=song, long=long)
    f = report / "results.json"
    N = [dict(who="Anna", part="voices", song=0, a=t, b=t + 0.5, len=0.5, key=0, target=60, off=0.0 if k else -60.0, state=int(not k)) for k, t in enumerate(times)]
    f.write_text(json.dumps(dict(json.loads(f.read_text(encoding="utf-8")), voice_notes=N, **more)), encoding="utf-8")
    return report


ONE, TWO = [0.5 * k + 1 for k in range(20)], [0.5 * k + 1.25 for k in range(20)]


def written(home, label="January 6"):
    """a note, an answer and a mark that was taken away. Returns both files"""
    (home / "notes.txt").write_text(f"{label} | One | Anna | 0:01.5 | You were late here\n", encoding="utf-8")
    (home / "answers.txt").write_text(f"{label} | Anna | could hear themselves: no\n{label} | Anna | 1 One | 0:01.0 | this mark is wrong | taken away\n", encoding="utf-8")
    return both(home)


def both(home):
    return [q for f in ("notes.txt", "answers.txt") for q in (home / f).read_text(encoding="utf-8").splitlines()]


def first_week(folder, times=ONE, **more):
    s = website.Site(folder / "site")
    s.days = 90
    s.add(noted(folder / "band", times, **more), "January 6")
    website.build(s, lambda *a: None)
    s.added["January 6"] = date.today() - timedelta(30)
    s.save()
    rows = written(s.folder)
    website.build(s, lambda *a: None)
    assert by_service(s.folder, "Anna")["January 6"][:3] == (0, [(1.5, "You were late here")], ["no"])
    return website.Site(s.folder), rows


def test_another_recording_does_not_get_what_was_written_about_the_one_before(tmp_path):
    """the folder was used again: the private note of last week stood in another song of the new recording"""
    hashed = lambda rows: [f"# {q}" for q in rows]
    for n, label in enumerate(("January 6", "January 13")):  # the same name, and another one by hand in site.txt
        s, rows = first_week(tmp_path / f"{n}")
        report, said = noted(tmp_path / f"{n}" / "band", TWO), []
        by_hand(s.folder, **{"January 6": label})
        s = website.Site(s.folder)
        assert not website.follow(s) and both(s.folder) == rows
        for _ in range(2):
            website.build(s, said.append)
        assert both(s.folder) == hashed(rows) and by_service(s.folder, "Anna")[label][:3] == (1, [], [])
        assert [q for q in said if "another recording" in q] == [
            "  The folder of January 6 holds another recording now. 3 line(s) about the one before have a # in front in notes.txt and answers.txt."]  # fmt: skip

    s, rows = first_week(tmp_path / "off")  # the moments were in no song when the next recording came
    noted(tmp_path / "off" / "band", ONE, "0:02-0:12 One")
    website.build(s, lambda *a: None)
    assert both(s.folder) == [hashed(rows)[0], rows[1], hashed(rows)[2]]
    noted(tmp_path / "off" / "band", TWO)
    website.build(s, lambda *a: None)
    assert both(s.folder) == hashed(rows) and by_service(s.folder, "Anna")["January 6"][:3] == (1, [], [])


def test_corrected_song_times_are_not_another_recording(tmp_path):
    """the mark that the leader had taken away counted again, and the lines stayed off"""
    said = []
    for n, shift in enumerate((0.01, 0.007)):  # a start such as 0:02.35 moves every note a little
        s, rows = first_week(tmp_path / f"{n}")
        noted(tmp_path / f"{n}" / "band", [t + shift for t in ONE])
        s.add(tmp_path / f"{n}" / "band" / "report", "Sunday morning")  # without a stop
        website.build(s, lambda *a: None)
        assert by_service(s.folder, "Anna")["Sunday morning"][:3] == (0, [(1.5, "You were late here")], ["no"])

    s, rows = first_week(tmp_path / "part", long=24)
    for times, song in (([t + 12 for t in TWO], "0:12-0:24 One"), (ONE, "0:00-0:12 One")):  # a wrong part of the rehearsal, and corrected
        noted(tmp_path / "part" / "band", times, song, long=24)
        website.build(s, said.append)
    assert both(s.folder) == rows and by_service(s.folder, "Anna")["January 6"][:3] == (0, [(1.5, "You were late here")], ["no"])
    assert not any("another recording" in q for q in said)

    f = noted(tmp_path / "part" / "band", [t + 12 for t in TWO], "0:12-0:24 One", long=24) / "results.json"  # no song is at its time any more
    found = json.loads(f.read_text(encoding="utf-8"))
    f.write_text(json.dumps(dict(found, sources=[dict(q, fingerprint="other") for q in found["sources"]])), encoding="utf-8")
    with pytest.raises(SystemExit, match="holds another recording now"):  # and the files are others
        s.add(f.parent, "January 13")


def test_the_takes_of_another_day_are_another_recording(tmp_path):
    """last week's notes went on to the next service, and took its place on the site. One more take is no other recording, though it moves every note"""
    s, _ = first_week(tmp_path)
    report, tracks, i = tmp_path / "band" / "report", tmp_path / "band" / "tracks", s.id(tmp_path / "band" / "report")
    f, kept = report / "results.json", s.folder / "cache" / "state"
    found, state = (json.loads(q.read_text(encoding="utf-8")) for q in (f, kept))

    def now(kind, *names):
        """the report is about these takes that were put together, or these files, or one file with many channels"""
        source, more = tracks, [dict(label=f"{n}.wav", channel=None, fingerprint=n) for n in names]
        if kind == "joined":
            source, more = report / "joined", []
            takes.save(source, dict(takes=[[t, "10:03", 0, 1] for t in names]))
        elif kind == "big":
            source, more = tracks / f"{names[0]}.wav", [dict(label=f"channel {k}", channel=k - 1, fingerprint=names[0]) for k in (1, 2)]
        f.write_text(json.dumps(dict(found, source=str(source), sources=more)), encoding="utf-8")
        return website.origin(report, json.loads(f.read_text(encoding="utf-8")))

    one, two, soon = "060130_1003", "060130_1021", ("130130_1005", "130130_1024")
    single, export = (lambda t: ("files", f"Anna_Ch1_Start_{t}", f"Ben_Ch2_Start_{t}")), (lambda a, b: ("files", f"01. Anna_20300106_{a}", f"02. Ben_20300106_{b}"))
    big, both, plain = (lambda t: ("big", f"Band_{t}")), ("joined", one, two), ("files", "Anna", "Ben")
    for was, then, moved, other in (
        (both, ("joined", "060130_0955", one, two), True, False),  # one more take in front
        (both, ("joined", *soon), False, True),
        (both, single(two), True, False),
        (both, single(soon[0]), True, True),
        (both, big(two), True, False),
        (both, big(soon[0]), True, True),
        (both, plain, True, True),  # nothing but the notes can say it
        (single(two), both, True, False),
        (single(one), ("joined", *soon), True, True),
        (big(two), both, True, False),
        (big(one), ("joined", *soon), True, True),
        (plain, ("joined", *soon), True, False),  # nobody can know
        (export(1430, 1431), export(1509, 1510), False, False),  # the time of the export is in the names, and it went over a minute
        (export(1430, 1430), export(1510, 1510), False, False),
        (export(1430, 1430), export(1510, 1510), True, True),
    ):  # fmt: skip
        state["origin"][i] = now(*was)
        now(*then)
        old = dict(state, held={i: [[*r[:2], r[2] + 0.25 * moved, r[3] + 0.25 * moved, *r[4:]] for r in state["held"][i]]})
        assert website.another(old, i, report) == other, (was, then, moved)
    now("joined", *soon)
    assert not website.another(dict(state, origin={}), i, report)  # a site from before doesn't know it yet

    state["origin"][i] = now(*both)
    kept.write_text(json.dumps(state), encoding="utf-8")
    now("joined", *soon)
    with pytest.raises(SystemExit, match='folder of "January 6" holds another recording now'):
        s.add(report, "January 13")


def test_the_next_recording_in_the_folder_of_a_report_that_was_moved(tmp_path):
    """the leader had written the new folder in site.txt, and the next service took the notes, the answers and the day of the one before"""
    s, rows = first_week(tmp_path)
    (tmp_path / "band").rename(tmp_path / "old")
    f = tmp_path / "old" / "report" / "results.json"
    f.write_text(json.dumps(dict(json.loads(f.read_text(encoding="utf-8")), source=str(tmp_path / "old" / "tracks"))), encoding="utf-8")
    noted(tmp_path / "band", TWO)

    before = everything(s.folder)
    r = tool("make_site.py", tmp_path / "band" / "report", "--site", s.folder, "--label", "January 13", "--new-link", "Anna")
    assert r.returncode == 1 and 'folder of "January 6" holds another recording now' in r.stderr and everything(s.folder) == before, r.stdout + r.stderr
    s.add(tmp_path / "band" / "report")  # without a name nothing is asked for

    s.services = [("January 6", tmp_path / "old" / "report")]
    assert s.add(tmp_path / "band" / "report", "January 13") == "January 13"
    said, day = [], lambda n: str(date.today() + timedelta(n))
    website.build(s, said.append)
    assert by_service(s.folder, "Anna") == {"January 13": (1, [], [], day(90)), "January 6": (0, [(1.5, "You were late here")], ["no"], day(60))}
    assert both(s.folder) == rows and not any("line" in q for q in said)


def test_a_new_name_for_the_same_recording_takes_everything_along(tmp_path):
    """also when notes of a repaired track are new, when nobody can tell, and when one more take has moved every note"""
    for n, (old, new) in enumerate((
        (ONE, ONE[:3] + TWO[3:]),
        ([0.05 * k + 1 for k in range(200)], [0.05 * k + 1 for k in range(12)]),  # most singers are skipped now
        (ONE[:9], TWO),  # too few to tell
        (ONE, None),
    )):  # fmt: skip
        home = tmp_path / f"{n}"
        s, rows = first_week(home, old)
        if new:
            report = noted(home / "band", new)
        else:
            report = noted(home / "band", TWO)
            (home / "band" / "tracks").rename(report / "joined")
            f = report / "results.json"
            f.write_text(json.dumps(dict(json.loads(f.read_text(encoding="utf-8")), source=str(report / "joined"))), encoding="utf-8")
        s.add(report, "Sunday")
        website.build(s, lambda *a: None)
        assert both(s.folder) == [q.replace("January 6", "Sunday") for q in rows], n


def test_the_same_folder_every_week_with_the_real_programs(week):
    """every track exported again is the same recording, and the way out that the program names works. Another recording stops before anything is changed"""
    home, results = week / "recordings site", week / "week report" / "results.json"
    weekly = lambda label: tool("new_service.py", week / "week", "--site", home, "--label", label, "--yes", "--no-piano-model")

    def sing(seconds, **who):  # twice the four notes of voice(), because nine long notes are not enough to tell two recordings apart
        for n, f in who.items():
            sf.write(week / "week" / f"{n}.wav", np.concatenate([voice(f, k, seconds) for k in range(2)]), 48000)
        results.unlink()

    sing(8, Anna=220, Ben=330, Cara=440, Spare=262)
    assert weekly("week").returncode == 0
    mark = pages(home)["Ben"][1]["data"][0]["songs"][0]["tracks"][0]["marks"][0][0]
    (home / "notes.txt").write_text("week | One | Ben | 0:09.5 | Breathe\n", encoding="utf-8")
    (home / "answers.txt").write_text(f"week | Ben | 1 One | 0:{mark:04.1f} | this mark is wrong | taken away\n", encoding="utf-8")
    assert tool("make_site.py", "--site", home).returncode == 0
    was = by_service(home)["week"]
    assert was[1] == [(9.5, "Breathe")]

    for k, n in enumerate(("Anna", "Ben", "Cara", "Spare")):
        x, _ = sf.read(week / "week" / f"{n}.wav")
        sf.write(week / "week" / f"{n}.wav", x * 0.7 + np.random.default_rng(k).normal(0, 1e-4, len(x)), 48000)
    r = weekly("January 6")
    assert r.returncode == 1 and "delete results.json" in r.stderr
    results.unlink()
    r = weekly("January 6")
    assert r.returncode == 0 and by_service(home) == {"January 6": was}, r.stdout + r.stderr

    sing(6.5, Anna=349, Ben=247, Cara=392, Spare=262)
    conf = week / "week report" / "setup.txt"
    conf.write_text(conf.read_text(encoding="utf-8").replace("0:00-0:16 One", "0:00-0:13 Two"), encoding="utf-8")
    before = everything(home)
    r = weekly("January 13")
    assert r.returncode == 1 and 'The folder of "January 6" holds another recording now' in r.stderr and everything(home) == before, r.stdout + r.stderr
    text = (home / "site.txt").read_text(encoding="utf-8")
    (home / "site.txt").write_text(re.sub(rf"(?m)^January 6 = {FOLDER}.*\n", "", text), encoding="utf-8")
    r = weekly("January 13")
    now = by_service(home)
    assert r.returncode == 0 and [*now] == ["January 13"] and now["January 13"][1:3] == ([], []), r.stdout + r.stderr


def test_a_page_that_stayed_open_while_songs_were_corrected_writes_nothing(desk):
    """its note went to the song that has this number now, or the page failed after every Save"""
    home, ask, note = desk
    old = json.loads(re.search(r'id="d">(.*?)</script>', ask()[1], re.S)[1])
    assert "made" not in (home / "Open on this computer.html").read_text(encoding="utf-8").partition('id="d">')[2].partition("</script>")[0]
    assert ask({**note("Ben"), "made": old.get("made")})[0] == 200
    r = tool("make_site.py", "--site", home)  # nothing was corrected, so the page that is open can still be used
    assert r.returncode == 0 and ask({**note("Ben"), "made": old.get("made")})[0] == 200, r.stderr

    f = home / "cache" / "state"
    state = json.loads(f.read_text(encoding="utf-8"))
    state["data"][0]["songs"][0].update(title="Two", span=[2.0, 16.0])
    f.write_text(json.dumps(state), encoding="utf-8")
    was = (home / "notes.txt").read_text(encoding="utf-8")
    mine = leader_notes._id(was.splitlines()[-1])
    for body in (note("Ben"), dict(do="delete", id=mine), dict(do="answers", text="week | Ben | could hear themselves: no"), dict(do="settle", id="x")):
        status, said = ask({**body, "made": old.get("made")})
        assert status == 400 and json.loads(said)["error"] == leader_notes.OLD
    assert (home / "notes.txt").read_text(encoding="utf-8") == was and not (home / "answers.txt").exists()
    new = json.loads(re.search(r'id="d">(.*?)</script>', ask()[1], re.S)[1])["made"]
    assert ask({**note("Ben"), "made": new})[0] == 200 and "week | Two | Ben | 0:01.0 | Lovely" in (home / "notes.txt").read_text(encoding="utf-8")

    # the program was closed and started again: the page that is open has the key from before
    with opened(home) as (_, ask, note):
        status, said = ask(note("Ben"), write=old["write"])
        assert status == 403 and json.loads(said)["error"] == leader_notes.OLD
    js = (ROOT / "trackcheck" / "site.js").read_text(encoding="utf-8")
    assert "JSON.stringify({...q,made:D.made})" in js and "if(!r.ok)throw Object.assign(Error(b.error),{saved:b.saved})" in js
    russian = (ROOT / "trackcheck" / "russian.txt").read_text(encoding="utf-8")
    assert all(f"\n{q.rstrip('.')}. = " in russian for q in re.split(r"(?<=\.) ", leader_notes.OLD))


def test_two_spaces_in_a_name(tmp_path):
    """a browser shows one, so the message named exactly the name that stands on the page"""
    state, ids, said = one_service("Good  Friday"), {"Ben  Smith": "p1"}, []
    heard, mark = "Good Friday | Ben Smith | could hear themselves: no", "Good Friday | Ben Smith | 1 One | 0:02.0 | this mark is wrong"
    assert answers.paste(tmp_path, state["data"], ids, f"Ben Smith: {heard}\n{mark.replace('n S', 'n  S').replace('d F', 'd  F')}") == 2
    assert [q for q in (tmp_path / "answers.txt").read_text(encoding="utf-8").splitlines() if q[0] != "#"] == [heard, mark]
    answers.settle(tmp_path, answers.parse(mark, state["data"], ids)["id"], keep=False)
    answers.put(tmp_path, state["data"], ids, said.append)
    s = state["data"][0]
    assert not said and s["heard"] == {"p1": "no"} and s["songs"][0]["tracks"][0]["marks"] == []  # what was taken away stays away

    # with both on the site, the exact name wins
    data = [*state["data"], dict(one_service("Good Friday")["data"][0], id="t")]
    for s in data:
        s["songs"][0]["tracks"] += [dict(s["songs"][0]["tracks"][0], who="p2")]
    for both in ({"Ben  Smith": "p1", "Ben Smith": "p2"}, {"Ben Smith": "p2", "Ben  Smith": "p1"}):
        for services in (data, data[::-1]):
            a = answers.parse(heard, services, both)
            assert (a["who"], a["service"]["id"]) == ("p2", "t")


def test_an_answer_of_somebody_who_has_another_name_by_now(tmp_path):
    """the drummer sent it from the page Drums. Then the name came into setup.txt, and the answer was taken and shown to nobody, without a word"""
    data, ids, said = [one_service("January 6")["data"][0], dict(one_service("January 13")["data"][0], id="t")], {"Ben": "p1", "Drums": "p2"}, []
    for s, who in zip(data, ("p1", "p2")):
        s["songs"][0]["tracks"][0]["who"] = who  # the drums are at January 13 only
    line = "January 6 | Drums | could hear themselves: no"
    with pytest.raises(ValueError, match="Drums has no recording in January 6"):
        answers.paste(tmp_path, data, ids, line)
    (tmp_path / "answers.txt").write_text(f"{line}\n{line.replace('6', '13')}\n", encoding="utf-8")
    answers.put(tmp_path, data, ids, said.append)
    assert [s.get("heard", {}) for s in data] == [{}, {"p2": "no"}] and len(said) == 1 and "line 1 is left out: Drums has no recording in January 6" in said[0]


def test_the_leaders_own_words_in_the_text_to_ask_people_stay(tmp_path, capsys):
    write = lambda days=None: permission.write(tmp_path, "Youth", days)
    english, russian = write()
    write()
    assert capsys.readouterr().out == "" and len([*tmp_path.iterdir()]) == 2  # nothing changed, so there is nothing to keep

    mine = "Dear choir,\n" + english.read_text(encoding="utf-8")
    english.write_text(mine, encoding="utf-8")
    write()
    assert capsys.readouterr().out == "What you had before, with any words you changed, is kept as Ask first, English.txt.before.\n"
    write(90)
    write(30)
    write(30)
    assert (tmp_path / "Ask first, English.txt.before").read_text(encoding="utf-8") == mine
    said = capsys.readouterr().out.splitlines()
    assert len(said) == 2 and "Ask first, English.txt.before 3 and Ask first, Russian.txt.before 2." in said[1]
    assert all("30" in f.read_text(encoding="utf-8") for f in (english, russian)) and len([*tmp_path.iterdir()]) == 7


# ---- files that another program has open -----------------------------------------------------------------------------------


@pytest.fixture
def hold(monkeypatch):
    """hold(file): another program has it open, and this is what Windows says to who wants to rename, write over or delete it. hold(None): closed again"""
    at, real = [None], {n: getattr(os, n) for n in ("rename", "replace", "unlink")}

    def refuse(n):
        def do(*a, **k):
            if at[0] in [Path(f).name for f in a]:
                raise PermissionError(13, "The process cannot access the file because it is being used by another process", str(a[0]), None, *map(str, a[1:]))
            return real[n](*a, **k)

        return do

    for n in real:
        monkeypatch.setattr(os, n, refuse(n))
    monkeypatch.setattr(website.time, "sleep", lambda _: None)
    monkeypatch.setattr(trackcheck, "WINDOWS", True)
    return lambda file: at.__setitem__(0, file and Path(file).name)


@pytest.fixture
def make(monkeypatch, capsys):
    """make_site.py in this process, because hold() doesn't reach another one. Returns what it printed"""

    def run(*args):
        monkeypatch.setattr(sys, "argv", ["make_site.py", *map(str, args)])
        capsys.readouterr()
        trackcheck.run(make_site.main)
        return capsys.readouterr().out

    return run


def test_notes_move_once_when_the_answers_were_open_in_another_program(tmp_path, hold):
    """notes.txt was written already, and the next run moved every note once more, to a wrong moment"""
    s, rows = first_week(tmp_path)
    noted(tmp_path / "band", ONE, "0:01-0:12 One")
    for busy in ("answers.txt", "state"):
        hold(busy)
        with pytest.raises(PermissionError):
            website.build(s, lambda *a: None)
        assert both(s.folder) == rows
    hold(None)
    s = website.Site(s.folder)
    for _ in range(2):
        website.build(s, lambda *a: None)
        assert "January 6 | One | Anna | 0:00.5 | You were late here" in both(s.folder)
    assert (s.folder / "notes.txt.before").read_text(encoding="utf-8").splitlines() == rows[:1]
    assert by_service(s.folder, "Anna")["January 6"][:3] == (0, [(0.5, "You were late here")], ["no"])


def test_a_new_name_waits_for_the_program_that_has_site_txt_open(two, hold, make):
    """the day a service was added was lost, so it stayed online for longer than the people were told"""
    home = two / "recordings site"
    write_to_ben(home)
    make("--site", home)
    was = by_service(home)
    by_hand(home, week="January 6")
    before = everything(home)
    hold("site.txt")
    with pytest.raises(SystemExit, match=r"site\.txt can't be opened or changed\. Most likely another program has it open\. Close it there and run the same command again"):
        make("--site", home)
    assert everything(home) == before
    hold(None)
    make("--site", home)
    assert by_service(home) == {"January 6": was["week"], "next": was["next"]}


def test_no_link_is_half_changed_while_a_file_is_open(two, hold, make, monkeypatch):
    """the old link was back after the next ordinary run, and nobody had said so"""
    home = two / "recordings site"
    (home / "notes.txt").write_text("week | One | Ben | 0:02.0 | Lovely\n", encoding="utf-8")
    make("--site", home)
    old, text = pages(home), (home / "site.txt").read_text(encoding="utf-8")
    for file in (sorted(sounds(old["Ben"][1]))[-1], "site.txt", "notes.txt", "Open on this computer.html"):
        for more in (["--new-link", "Ben"], ["--delete-old"]):
            hold(None)
            (home / "site.txt").write_text(text, encoding="utf-8")
            if "--delete-old" in more:
                due(home, "week")
            before = everything(home)
            hold(file)
            with pytest.raises(SystemExit, match=r"(?s)Close it there and run the same command again\..*\nNothing was deleted yet, and no link was changed"):
                make("--site", home, *more)
            assert everything(home) == before
    (home / "site.txt").write_text(text, encoding="utf-8")
    monkeypatch.setattr(website.time, "sleep", lambda _: hold(None))  # a virus scanner lets go of it after a moment
    said = make("--site", home, "--new-link", "Ben")
    assert pages(home)["Ben"][0] != old["Ben"][0] and not sounds(old["Ben"][1]) & on_disk(home)
    assert ("venv\\Scripts\\python" if os.name == "nt" else "venv/bin/python") + " new_service.py" in said


def test_nothing_is_deleted_while_a_sound_is_open_and_the_last_time_is_not_known(two, hold, make):
    """it said that nothing was deleted, and the service was off the pages and some of its sounds were gone"""
    home = two / "recordings site"
    due(home, "week")
    (home / "cache" / "state").unlink()
    before = everything(home)
    hold(next((home / "upload" / "a").glob("*.m4a")))
    with pytest.raises(SystemExit, match="Nothing was deleted yet"):
        make("--site", home, "--delete-old", "--new-link", "Ben")
    assert everything(home) == before


def test_a_file_that_is_opened_halfway(two, make, monkeypatch):
    """the message named site.txt, and not that the link was another one already"""
    home = two / "recordings site"
    old, save = pages(home)["Ben"], website.Site.save

    def refuse(site):
        raise PermissionError(13, "Access is denied", str(site.conf))

    monkeypatch.setattr(website.Site, "save", refuse)
    with pytest.raises(SystemExit, match=r"(?s)site\.txt can't be opened.*It stopped halfway, so put nothing online before this has run"):
        make("--site", home, "--new-link", "Ben")
    monkeypatch.setattr(website.Site, "save", save)
    make("--site", home, "--new-link", "Ben")
    for _ in range(2):
        now = pages(home)["Ben"]
        assert now[0] != old[0] and not sounds(old[1]) & on_disk(home) and website.Site(home).links["Ben"] == 2
        make("--site", home)


def once(monkeypatch, name):
    """a file is opened in the moment when website.py comes to this step, and closed again after the program has stopped"""
    real = getattr(website, name)

    def refuse(*a, **k):
        monkeypatch.setattr(website, name, real)
        raise PermissionError(13, "Access is denied", "index.html")

    monkeypatch.setattr(website, name, refuse)


@pytest.mark.parametrize("step", ("write", "clean", "done"))
@pytest.mark.parametrize("again", (True, False))
def test_what_stopped_halfway_is_done_by_the_next_run(two, make, monkeypatch, step, again):
    """also when the tracks are away by then. It said that the sounds were deleted, and all of them were there; the old link came back"""
    home = two / "recordings site"
    old = pages(home)["Ben"]
    gone = sounds(old[1]) | sounds(dict(data=[s for s in leads(home)["data"] if s["label"] == "next"]))
    due(home, "next")
    (two / "week").rename(two / "away")
    more = ["--delete-old", "--new-link", "Ben"]
    once(monkeypatch, step)
    with pytest.raises(SystemExit, match="(?s)index.html can't be opened.*It stopped halfway, so put nothing online before this has run to its end"):
        make("--site", home, *more)
    with pytest.raises(SystemExit, match=r"(?s)Deleted from the upload folder all the same: next\..*a new one is there, for: Ben\."):
        make("--site", home, *more * again)
    (two / "away").rename(two / "week")
    for _ in range(2):
        assert not gone & on_disk(home) and [s["label"] for s in leads(home)["data"]] == ["week"]
        assert pages(home)["Ben"][0] != old[0] and not (home / "upload" / "p" / old[0]).exists()
        make("--site", home)
    assert "begun" not in json.loads((home / "cache" / "state").read_text(encoding="utf-8"))


@pytest.mark.parametrize("step", ("write", "clean"))
def test_halfway_when_the_last_time_is_not_known(two, make, monkeypatch, step):
    """it said that nothing was deleted yet and that the old link still works"""
    home = two / "recordings site"
    old = pages(home)["Ben"]
    due(home, "week")
    (home / "cache" / "state").unlink()
    once(monkeypatch, step)
    with pytest.raises(SystemExit) as e:
        make("--site", home, "--delete-old", "--new-link", "Ben")
    assert "It stopped halfway" in str(e.value) and "yet" not in str(e.value) and "still" not in str(e.value)
    said = make("--site", home)
    assert "New link for:          Ben." in said and "Deleted from the site: week." in said
    assert pages(home)["Ben"][0] != old[0] and not sounds(old[1]) & on_disk(home) and [s["label"] for s in leads(home)["data"]] == ["next"]


def test_the_last_service_was_deleted_before_a_file_was_opened(week, hold, make, monkeypatch):
    """it said that nothing was deleted yet"""
    home, real = week / "recordings site", website.empty
    due(home, "week")
    monkeypatch.setattr(website, "empty", lambda site: hold("Open on this computer.html") or real(site))
    with pytest.raises(SystemExit) as e:
        make("--site", home, "--delete-old")
    assert "Open on this computer.html can't be opened" in str(e.value) and "Nothing was deleted" not in str(e.value)
    monkeypatch.setattr(website, "empty", real)
    hold(None)
    assert "Every service is deleted" in make("--site", home) and on_disk(home) == {"robots.txt"}


def test_the_last_service_is_not_called_deleted_while_a_sound_of_it_is_open(week, hold, make):
    home = week / "recordings site"
    conf, sound = home / "site.txt", next((home / "upload" / "a").glob("*.m4a"))
    conf.write_text(re.sub(rf"(?m)^week = {FOLDER}.*\n", "", conf.read_text(encoding="utf-8")), encoding="utf-8")
    hold(sound)
    with pytest.raises(SystemExit, match="Nothing was deleted yet"):
        make("--site", home)
    (home / "cache" / "state").unlink()
    with pytest.raises(SystemExit, match=f"{sound.stem}.* another program has it open"):
        make("--site", home)
    hold(None)
    assert "Every service is deleted" in make("--site", home) and on_disk(home) == {"robots.txt"}


def test_a_folder_that_was_typed_with_other_capitals(tmp_path):
    """for Windows it is the same folder, and the notes stayed with the old name"""

    class Typed(type(Path())):
        __eq__ = lambda a, b: str(a).lower() == str(b).lower()
        __hash__ = lambda a: hash(str(a).lower())

    s = website.Site(tmp_path / "site")
    report = empty_report(tmp_path / "week report").resolve()
    s.services = [("week", Typed(report.parent / "WEEK report"))]
    was = s.id(s.services[0][1])
    s.add(report, "January 6")
    assert [a for a, _ in s.services] == ["January 6"] and s.id(s.services[0][1]) == was


def test_a_folder_in_quotes_in_site_txt(tmp_path):
    """Windows copies a path with quotes around it"""
    s = website.Site(tmp_path / "site")
    report = empty_report(tmp_path / "a = b report").resolve()
    s.add(report, "January 6")
    s.save()
    s.conf.write_text(s.conf.read_text(encoding="utf-8").replace(f"{report}", f'"{report}"'), encoding="utf-8")
    assert f'= "{report}"\n' in s.conf.read_text(encoding="utf-8")
    assert website.Site(s.folder).services == [("January 6", report)]
    for name in ('The "Fire"', '"Fire" mix.wav'):  # a Mac has such names
        assert setup_file.unquoted(f"/band/{name}") == f"/band/{name}" and setup_file.unquoted(name) == name
    s.services = [("January 6", Path('/band/The "Fire"'))]
    s.save()
    assert website.Site(s.folder).services == s.services


def test_a_note_while_the_file_is_open_in_another_program(desk, monkeypatch):
    """the page asked whether the program was still running"""
    home, ask, note = desk

    def add(*_):
        raise PermissionError(13, "Permission denied", str(home / "notes.txt"))

    monkeypatch.setattr(trackcheck, "WINDOWS", True)
    with monkeypatch.context() as m:
        m.setattr(leader_notes, "add", add)
        status, said = ask(note("Ben"))
    assert status == 400 and "notes.txt can't be opened" in json.loads(said)["error"] and "Close it there and save again." in said and json.loads(said)["saved"] is False

    def locked(*_):
        raise PermissionError(13, "Permission denied", str(home / "upload" / "index.html"))

    with monkeypatch.context() as m:  # the note was there twice after the second try
        m.setattr(website_page, "locked", locked)
        status, said = ask(note("Ben"))
        assert status == 400 and json.loads(said)["saved"] is True and "It is saved, only the pages are not made again yet. " in said and "index.html can't be opened" in said
        assert "save again" not in said and "Close it there and load this page again." in said
        status, said = ask()
        assert status == 400 and "index.html can't be opened" in said and "Close it there and load this page again." in said
    assert ask()[0] == 200 and (home / "notes.txt").read_text(encoding="utf-8").count("Lovely") == 1


@pytest.fixture
def served(week):
    """the page with the notes, as the browser sees it: (the folder of the site, the server, get)"""
    home = week / "recordings site"
    h = leader_notes.server(website.Site(home), website.write)
    threading.Thread(target=h.serve_forever, daemon=True).start()

    def get(path, **more):
        s = socket.create_connection(("127.0.0.1", h.server_port), timeout=20)
        head = {"Host": f"127.0.0.1:{h.server_port}", "Connection": "close", **more}
        s.sendall("\r\n".join([f"GET {path} HTTP/1.1", *(f"{k}: {v}" for k, v in head.items()), "", ""]).encode())
        return s

    yield home, h, get
    h.shutdown()
    h.server_close()


def in_use(file):
    """does this program have it open? A Mac doesn't say"""
    if os.name != "nt":
        return any(os.path.realpath(f"/proc/self/fd/{n}") == str(file) for n in (os.listdir("/proc/self/fd") if Path("/proc/self/fd").is_dir() else ()))
    try:
        os.rename(file, file)
    except PermissionError:
        return True


@pytest.mark.parametrize("more", ({}, {"Range": "bytes=5-"}))
def test_a_sound_is_closed_before_it_is_sent(served, more):
    """a player that is paused doesn't take all of it, and Windows deletes no file that is open"""
    home, _, get = served
    sound, x = (home / "upload" / "a" / "long.m4a").resolve(), np.random.default_rng(1).bytes(40_000_000)
    sound.write_bytes(x)
    with get("/upload/a/long.m4a", **more) as s:
        got = s.recv(1000)
        time.sleep(0.5)
        assert got and not in_use(sound)
        while b := s.recv(1 << 20):
            got += b
    head, _, body = got.partition(b"\r\n\r\n")
    assert body == x[5 if more else 0 :] and (b" 206 " if more else b" 200 ") in head and b"Content-Type: audio/mp4" in head
    assert (b"Content-Range: bytes 5-39999999/40000000" in head) == bool(more)


def test_two_sites_are_not_open_at_one_address(served):
    """Windows lets a second program have the same one, and the browser showed the first site"""
    home, h, _ = served
    with pytest.raises(OSError):
        leader_notes.server(website.Site(home), website.write, h.server_port)
