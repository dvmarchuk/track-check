"""Runs the whole check on the demo recording, where every planted mistake is known. Takes about a minute."""

import base64
import io
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from trackcheck import setup_file  # noqa: E402


def run(*args):
    return subprocess.run([sys.executable, str(ROOT / "analyze.py"), *map(str, args)], capture_output=True, text=True, encoding="utf-8")


@pytest.fixture(scope="session")
def demo(tmp_path_factory):
    d = tmp_path_factory.mktemp("demo")
    r = run("--demo", "--out", d, "--workers", 2, "--no-piano-model")
    assert r.returncode == 0, r.stderr
    truth = json.loads((d / "tracks" / "truth.json").read_text())
    return d, truth, json.loads((d / "report" / "results.json").read_text(encoding="utf-8"))


def overlap(u, p):
    return min(u["b"], p["b"]) - max(u["a"], p["a"]) > 0.4 * (p["b"] - p["a"])


def test_songs_are_found(demo):
    _, truth, found = demo
    assert len(found["songs"]) == 2
    for s, t in zip(found["songs"], truth["songs"]):
        assert abs(s["start"] - t["start"]) < 5 and abs(s["end"] - t["end"]) < 5
        assert s["keys"] == [t["key"]]


@pytest.mark.parametrize("who", ["Anna", "Ben", "Cara", "Violin"])
def test_off_notes(demo, who):
    _, truth, found = demo
    notes = [u for u in found["voice_notes"] + found["melody_notes"] if u["who"] == who]
    planted = missed = unclear = false = clean = 0
    for p in truth["pitch"]:
        if p["who"] != who:
            continue
        u = next((u for u in notes if overlap(u, p)), None)
        if abs(p["off"]) >= 40:
            planted += 1
            missed += u is None or u["state"] == 0
            unclear += u is not None and u["state"] == 2
        else:
            clean += 1
            false += u is not None and u["state"] == 1
    assert clean > 30
    assert (planted > 0) == (who != "Cara")
    assert missed <= max(1, 0.15 * planted) and unclear <= max(1, 0.15 * planted)
    assert false <= 0.03 * clean


def test_the_page_says_that_short_notes_were_not_checked(demo):
    page = (demo[0] / "report" / "instruments.html").read_text(encoding="utf-8")
    assert "Only notes held for half a second or longer were checked" in page.split("<h2>Violin</h2>")[1].split("</article>")[0]


@pytest.mark.parametrize("part,planted", [("bass", "bass"), ("keys", "piano")])
def test_wrong_notes(demo, part, planted):
    _, truth, found = demo
    S = [q for c in found[part] for q in c["suspects"]]
    for t, m in truth[planted]:
        assert any(abs(q["t"] - t) < 0.2 and q["note"] == m for q in S), (t, m)
    assert len(S) <= len(truth[planted]) + 2


def test_tempo_and_timing(demo):
    _, truth, found = demo
    for s, t in zip(found["songs"], truth["songs"]):
        assert abs(s["tempo"]["start"] - t["bpm"][0]) < 2 and abs(s["tempo"]["end"] - t["bpm"][1]) < 2
    late = [next(q["ms"] for q in s if q["part"] == "bass") for s in found["timing"]]
    assert abs(late[0]) < 8 and abs(late[1] - 30) < 8


def test_levels_in_the_stream(demo):
    _, truth, found = demo
    want = truth["stream_db"]
    for row in found["levels"]:
        got = dict(zip(found["tracks"], row))
        assert got["Anna"] - got["Ben"] == pytest.approx(want["Anna"] - want["Ben"], abs=1.5)
        assert got["Anna"] - got["Cara"] == pytest.approx(want["Anna"] - want["Cara"], abs=1.5)


def test_main_chords(demo):
    _, truth, found = demo
    L = [c for s in found["chords"] for c in s if not c["walk"]]
    ok = 0
    for a, b, root, _ in truth["chords"]:
        ok += sum(min(b, c["e"]) - max(a, c["s"]) for c in L if c["r"] == root and c["e"] > a and c["s"] < b) > 0.6 * (b - a)
    assert ok >= 0.9 * len(truth["chords"])


def test_pages(demo):
    d, _, _ = demo
    for name in ("singers", "instruments", "chords"):
        assert "How far to trust this" in (d / "report" / f"{name}.html").read_text(encoding="utf-8")
    page = (d / "report" / "singers.html").read_text(encoding="utf-8")
    assert "The order is the alphabet, not a ranking" in page and "weakest note" not in page


def test_every_note_in_the_chart_has_its_own_sound(demo):
    """cut single notes out of the page the way the browser does: right length, and the pitch that is written beside it"""
    d, _, found = demo
    page = (d / "report" / "singers.html").read_text(encoding="utf-8")
    strips = json.loads(re.search(r"S=(\[.*?\]);let", page)[1])
    checked = 0
    for chart in re.findall(r"<svg data-v.*?</svg>", page, re.S):
        strip = strips[int(re.search(r'data-v="(\d+)"', chart)[1])]
        who = re.search(r'aria-label="Held notes of (\w+)"', chart)[1]
        notes = [u for u in found["voice_notes"] if u["who"] == who and u["len"] >= 0.5]
        cut = sorted(re.findall(r'data-p="(\d+),(\d+)"', chart), key=lambda c: int(c[0]))  # in the strip they are in order
        assert len(cut) == chart.count("data-t=") == len(notes)
        for (a, n), u in list(zip(cut, notes))[::9]:
            x, rate = sf.read(io.BytesIO(base64.b64decode(strip[int(a) : int(a) + int(n)])))
            assert abs(len(x) / rate - u["len"] - 0.3) < 0.1
            f = np.fft.rfftfreq(1 << 17, 1 / rate)
            power = np.abs(np.fft.rfft(x * np.hanning(len(x)), 1 << 17))
            want = 440 * 2 ** ((u["target"] + u["off"] / 100 - 69) / 12)
            total = sum(power[np.abs(f - want * k) < want * 0.02].max() for k in (1, 2, 3))
            other = sum(power[np.abs(f - want * k * 2 ** (1 / 12)) < want * 0.02].max() for k in (1, 2, 3))
            assert total > 2 * other, (who, u["a"])
            checked += 1
    assert checked > 15


def test_look_at_a_moment(demo):
    d, truth, _ = demo
    r = run("--demo", "--out", d, "--at", str(truth["bass"][0][0]))
    assert r.returncode == 0 and "doesn't fit" in r.stdout


def test_one_file_with_many_channels_and_no_stream(demo, tmp_path):
    """singers and keys only, in one file, no drums, no bass, no stream"""
    d, _, _ = demo
    X = [sf.read(d / "tracks" / f"{n}.wav", stop=48000 * 70, dtype="float32")[0] for n in ("Ben", "Cara", "Piano")]
    f = tmp_path / "all.wav"
    sf.write(f, np.stack(X, 1), 48000, subtype="PCM_24")
    r = run(f)
    assert r.returncode == 0, r.stderr
    conf = tmp_path / "all report" / "setup.txt"
    text = conf.read_text(encoding="utf-8")
    text = text.replace("voice, Channel 1", "voice, Бен").replace("voice, Channel 2", "voice, Cara <C>")
    conf.write_text(text.replace("voice, Channel 3", "keys, Piano"), encoding="utf-8")
    r = run(f, "--no-piano-model")
    assert r.returncode == 0, r.stderr
    page = (tmp_path / "all report" / "singers.html").read_text(encoding="utf-8")
    assert "Бен" in page and "Cara &lt;C&gt;" in page and "<C>" not in page and "in the stream" not in page


def test_roles_from_names():
    want = {
        "01 Kick": "drums", "OH L": "drums", "Bass DI": "bass", "Violin": "melody", "ElectricPno": "keys", "Nord L": "keys",
        "Ac Gtr": "guitar", "Click": "skip", "Pastor": "skip", "Maria": "voice", "Скрипка": "melody", "Tom": "drums",
        "Tomas": "voice", "Grace": "voice", "Lead Vox": "voice",
        "Morgan": "voice", "Marcello": "voice", "Amber": "voice", "Mickey": "voice", "Percy": "voice", "Room L": "skip",
    }
    assert {k: setup_file.guess_role(k) for k in want} == want


def test_a_finished_mix_is_refused(tmp_path):
    sf.write(tmp_path / "mix.wav", np.zeros((48000, 2)), 48000)
    r = run(tmp_path / "mix.wav")
    assert r.returncode != 0 and "one track per" in r.stderr


@pytest.mark.parametrize("bad,say", [("Anna.wav = singer, Anna", "not a role"), ("Nobody.wav = voice, X", "no track called")])
def test_mistakes_in_setup_are_explained(tmp_path, bad, say):
    sf.write(tmp_path / "Anna.wav", np.zeros(48000), 48000)
    (tmp_path / "setup.txt").write_text(f"[tracks]\n{bad}\n[songs]\n0:00-1:00 A\n")
    with pytest.raises(SystemExit, match=say):
        setup_file.load(tmp_path / "setup.txt", tmp_path)


def site(d, *args):
    r = subprocess.run([sys.executable, str(ROOT / "make_site.py"), *map(str, args)], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    up = d / "recordings site" / "upload"
    pages = {}
    for f in (up / "p").glob("*/index.html"):
        v = json.loads(re.search(r'id="d">(.*?)</script>', f.read_text(encoding="utf-8"), re.S)[1])
        pages[v["names"][v["me"]]] = (f.parent.name, v)
    return up, pages


def test_the_site_shows_each_person_only_their_own(demo):
    from cryptography.exceptions import InvalidTag

    from trackcheck import website

    d, _, found = demo
    up, pages = site(d, d / "report", "--label", "Sunday, January 6")
    assert set(pages) == {"Anna", "Ben", "Cara", "Violin", "Piano", "Bass", "Drums"}
    files = {n: {t["file"] for s in v["data"] for g in s["songs"] for t in g["tracks"]} for n, (_, v) in pages.items()}
    for name, (_, v) in pages.items():
        assert {t["who"] for s in v["data"] for g in s["songs"] for t in g["tracks"]} == {v["me"]}
        assert set(v) == {"lead", "title", "me", "names", "base", "data"} and not v["lead"] and len(files[name]) == 2
        assert list(v["names"].values()) == [name]
        text = json.dumps(v, ensure_ascii=False)
        assert not any(f'"{n}"' in text or any(f in text for f in files[n]) for n in pages if n != name)
        assert all((up / f).stat().st_size > 50000 for f in files[name])
        assert all(set(s["fair"]) == {"people"} and set(s["fair"]["people"]) <= {v["me"]} for s in v["data"])
    marked = sum(len(t["marks"]) for s in pages["Ben"][1]["data"] for g in s["songs"] for t in g["tracks"])
    assert marked == sum(u["who"] == "Ben" and u["len"] >= 0.5 and u["state"] == 1 for u in found["voice_notes"])

    # the front page names nobody; the password opens it, another one doesn't
    front = (up / "index.html").read_text(encoding="utf-8")
    everything = [*pages, "Song 1", "Sunday", *(k for k, _ in pages.values()), *set().union(*files.values())]
    box = json.loads(re.search(r'id="l">(.*?)</script>', front, re.S)[1])
    assert not any(w in front.replace(box["text"], "") for w in everything)
    s = website.Site(up.parent)
    lead = json.loads(unlock(box, s.password))
    assert lead["lead"] and sorted(lead["names"].values()) == sorted(found["tracks"])
    ids = {n: i for i, n in lead["names"].items()}
    assert lead["pages"][ids["Ben"]].split("/")[1] == pages["Ben"][0]
    assert {t["who"] for t in lead["data"][0]["songs"][0]["tracks"]} == {*ids.values(), "everyone", "stream"}
    with pytest.raises(InvalidTag):
        unlock(box, "something-else")
    # the secrets stay out of the folder that goes online
    assert {p.name for p in up.iterdir()} == {"index.html", "robots.txt", "a", "c", "p", "r"}
    assert not any(s.password in p.read_text(encoding="utf-8") for p in up.rglob("*.html"))

    # a new link for Ben: page and sounds move, the old ones are gone, nobody else's change
    _, after = site(d, "--site", up.parent, "--new-link", "Ben")
    moved = {t["file"] for s in after["Ben"][1]["data"] for g in s["songs"] for t in g["tracks"]}
    assert after["Ben"][0] != pages["Ben"][0] and not moved & files["Ben"]
    assert not (up / "p" / pages["Ben"][0]).exists() and not any((up / f).exists() for f in files["Ben"])
    assert {n: k for n, (k, _) in after.items() if n != "Ben"} == {n: k for n, (k, _) in pages.items() if n != "Ben"}


def test_in_tune_clips_and_practice_pages_are_only_for_the_singer(demo, tmp_path):
    d, _, found = demo
    off = [u for u in found["voice_notes"] if u["state"] == 1]
    assert off and sum("clips" in u for u in off) >= 0.9 * len(off) and not any("clips" in u for u in found["voice_notes"] if u["state"] != 1)
    assert all((d / "report" / f).stat().st_size > 5000 for u in off for f in u.get("clips", []))

    # a stand-in for the speech model: one word a second, and one that isn't on the sheet
    (tmp_path / "faster_whisper.py").write_text("""class W:
    def __init__(s, w, t): s.word, s.start, s.end, s.probability = w, t, t + 0.9, 0.9
class WhisperModel:
    def __init__(s, *a, **k): pass
    def transcribe(s, x, **k):
        class G: words = [W(w, float(t)) for t, w in enumerate("shine on us now and morning comes with subtitles light".split() * 9) if t < len(x) / 16000 - 1]; no_speech_prob = 0; avg_logprob = 0; compression_ratio = 1; text = ""
        class I: language = "en"
        return [G], I""")
    sheet = tmp_path / "words"
    sheet.mkdir()
    (sheet / "1.txt").write_text("Shine on us now\nAnd morning comes with light\n", encoding="utf-8")
    call = [sys.executable, str(ROOT / "make_practice.py"), str(d / "report"), "--words", str(sheet)]
    subprocess.run(call, check=True, cwd=d, env={**os.environ, "PYTHONPATH": str(tmp_path)})
    up, pages = site(d, d / "report")
    spoken = lambda p: {n[5] for l in json.loads(re.search(r'id="data".*?>(.*?)</script>', p.read_text(encoding="utf-8"), re.S)[1])["lines"] for n in l["notes"]} - {""}
    for name, (key, v) in pages.items():
        tracks = [t for s in v["data"] for g in s["songs"] for t in g["tracks"]]
        mine = [f for t in tracks for pair in t.get("tune", {}).values() for f in pair]
        assert len(mine) == 2 * sum("clips" in u and u["len"] >= 0.5 for u in off if u["who"] == name)
        assert all((up / f).is_file() for f in mine)
        practice = [t["practice"] for t in tracks if "practice" in t]
        assert len(practice) == (2 if name in ("Anna", "Ben", "Cara") else 0)
        assert {p.name for p in (up / "p" / key).iterdir()} == {"index.html", *practice}
        if practice:
            first, second = (up / "p" / key / p for p in practice)
            assert spoken(first) and "subtitles" not in spoken(first) and not spoken(second)  # no words without a sheet
            assert not any(f"{n}, one line" in first.read_text(encoding="utf-8") for n in pages if n != name)
    from trackcheck import website

    here = (up.parent / "Open on this computer.html").read_text(encoding="utf-8")
    lead = unlock(json.loads(re.search(r'id="l">(.*?)</script>', (up / "index.html").read_text(encoding="utf-8"), re.S)[1]), website.Site(up.parent).password)
    assert not any(w in t for w in ('"tune"', '"practice"', ".mp3") for t in (here, lead))  # the leader's pages don't have them

    # after a new check the old practice pages are left out
    os.utime(d / "report" / "results.json")
    _, pages = site(d, d / "report")
    assert not any("practice" in t for _, v in pages.values() for s in v["data"] for g in s["songs"] for t in g["tracks"])


def test_notes_from_the_leader(demo):
    import http.client
    import threading

    from trackcheck import leader_notes, website

    d, _, _ = demo
    up, pages = site(d, d / "report", "--label", "Sunday, January 6")
    s = website.Site(up.parent)
    h = leader_notes.server(s, website.write)
    threading.Thread(target=h.serve_forever, daemon=True).start()

    def ask(how, path, body=None, **head):
        c = http.client.HTTPConnection("127.0.0.1", h.server_port)
        c.request(how, path, body and json.dumps(body), head)
        r = c.getresponse()
        return r.status, r.read().decode(errors="replace")

    def read():
        """the notes on every person's page, as they would go online"""
        out = {}
        for f in (up / "p").glob("*/index.html"):
            v = json.loads(re.search(r'id="d">(.*?)</script>', f.read_text(encoding="utf-8"), re.S)[1])
            assert "write" not in v
            out[v["names"][v["me"]]] = [(n["t"], n["text"]) for q in v["data"] for g in q["songs"] for t in g["tracks"] for n in t.get("notes", [])]
        return out

    page = json.loads(re.search(r'id="d">(.*?)</script>', ask("GET", "/")[1], re.S)[1])
    ids = {n: i for i, n in page["names"].items()}
    tracks = {t["who"]: t["id"] for t in page["data"][0]["songs"][0]["tracks"]}
    note = dict(do="add", track=tracks[ids["Ben"]], t=14.25, text="Breathe  before\nthis | line </script>")
    key = {"X-Key": page["write"]}
    assert ask("POST", "/notes", note)[0] == ask("POST", "/notes", note, **{"X-Key": "x"})[0] == ask("GET", "/", Host="elsewhere.example")[0] == 403
    for path in ("/site.txt", "/secret.txt", "/notes.txt", "/cache/state", "/upload/../secret.txt", "/upload/%2e%2e/secret.txt"):
        assert ask("GET", path)[0] == 404
    assert ask("POST", "/notes", note, **key)[0] == 200
    for bad in (dict(t=900), dict(t=None), dict(text=" "), dict(text="x" * 501), dict(track=tracks["everyone"]), dict(track="none")):
        assert ask("POST", "/notes", {**note, **bad}, **key)[0] == 400
    assert read() == {n: [(14.2, "Breathe before this | line </script>")] if n == "Ben" else [] for n in pages}

    # by hand: a good line, and lines that fit nothing are named
    f = up.parent / "notes.txt"
    f.write_text(f.read_text(encoding="utf-8") + "Sunday, January 6 | Song 2 | Anna | 0:30 | Lovely\nnonsense\nSunday, January 6 | Song 7 | Anna | 0:30 | x\n", encoding="utf-8")
    said = []
    lead = website.write(s, said.append)
    said = [q for q in said if "notes.txt" in q]
    assert len(said) == 2 and "left out" in said[0] and "Song 7" in said[1] and read()["Anna"] == [(30, "Lovely")]
    mine = next(n for g in lead["data"][0]["songs"] for t in g["tracks"] if t["who"] == ids["Ben"] for n in t.get("notes", []))
    assert ask("POST", "/notes", dict(do="delete", id=mine["id"]), **key)[0] == 200
    assert ask("POST", "/notes", dict(do="delete", id=mine["id"]), **key)[0] == 400
    assert read()["Ben"] == [] and read()["Anna"]
    h.shutdown()
    f.unlink()


def test_two_services_answers_and_the_deletion_date(demo, tmp_path):
    import datetime
    import shutil
    import threading
    import urllib.error
    import urllib.request

    from trackcheck import leader_notes, website

    d, _, _ = demo
    shutil.copytree(d / "report", tmp_path / "second report")
    home = tmp_path / "recordings site"
    site(tmp_path, d / "report", "--label", "Sunday, January 6", "--site", home)
    up, pages = site(tmp_path, tmp_path / "second report", "--label", "Sunday, January 13")
    lead = lambda: json.loads(unlock(json.loads(re.search(r'id="l">(.*?)</script>', (up / "index.html").read_text(encoding="utf-8"), re.S)[1]), website.Site(home).password))
    # the same songs, so every singer finds their own track of the other day, and nobody else's
    for n in ("Anna", "Ben", "Cara"):
        v = pages[n][1]
        assert [q["label"] for q in v["data"]] == ["Sunday, January 13", "Sunday, January 6"] and not any(q["until"] for q in v["data"])
        own = {t["id"] for q in v["data"] for g in q["songs"] for t in g["tracks"]}
        then = [u for q in v["data"] for g in q["songs"] for t in g["tracks"] for u in t.get("then", [])]
        assert len(own) == len(then) == 4 and {u["id"] for u in then} == own and all(u["same"][0] == u["same"][1] for u in then)
        assert not any({"parts", "split"} & set(g) for q in v["data"] for g in q["songs"])

    # Ben couldn't hear themselves and says that a mark is wrong: pasted in, then decided
    ben = pages["Ben"][1]
    g = next(g for g in ben["data"][0]["songs"] if g["tracks"][0]["marks"])
    t = g["tracks"][0]["marks"][0][0]
    was = len(g["tracks"][0]["marks"])
    line = f"Sunday, January 13 | Ben | {g['id'].split('/')[1]} {g['title']} | {int(t // 60)}:{t % 60:04.1f} | this mark is wrong"
    h = leader_notes.server(website.Site(home), website.write)
    threading.Thread(target=h.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{h.server_port}"
    key = json.loads(re.search(r'id="d">(.*?)</script>', urllib.request.urlopen(url).read().decode(), re.S)[1])["write"]

    def post(**body):
        try:
            return urllib.request.urlopen(urllib.request.Request(url + "/notes", json.dumps(body).encode(), {"X-Key": key})).status
        except urllib.error.HTTPError as e:
            return e.code

    assert post(do="answers", text="hello") == 400
    assert post(do="answers", text=f"Hi!\nSunday, January 13 | Ben | could hear themselves: no\n{line}") == 200
    now = lead()["data"][0]
    wrong = [w for q in now["songs"] for u in q["tracks"] for w in u.get("wrong", [])]
    assert list(now["heard"].values()) == ["no"] and [w["state"] for w in wrong] == ["open"]
    assert post(do="settle", id=wrong[0]["id"], keep=False) == 200 and post(do="settle", id="none", keep=False) == 400
    h.shutdown()
    page = lambda n: json.loads(re.search(r'id="d">(.*?)</script>', (up / "p" / pages[n][0] / "index.html").read_text(encoding="utf-8"), re.S)[1])
    after = next(q for q in page("Ben")["data"][0]["songs"] if q["id"] == g["id"])["tracks"][0]
    assert len(after["marks"]) == was - 1 and list(page("Ben")["data"][0]["heard"].values()) == ["no"]
    assert not page("Anna")["data"][0]["heard"] and "wrong" not in json.dumps(page("Anna")["data"])

    # a day to delete: said first, done only with a yes, and the report stays
    conf = home / "site.txt"
    old = datetime.date.today() - datetime.timedelta(91)
    text = conf.read_text(encoding="utf-8").replace("\n[site]\n", "\n[site]\ndelete after = 90 days\n")
    conf.write_text(re.sub(r"(?m)^(Sunday, January 6 = )\d{4}-.*$", rf"\g<1>{old}", text), encoding="utf-8")
    _, pages = site(tmp_path, "--site", home)
    assert [len(v["data"]) for _, v in pages.values()] == [2] * len(pages) and all(q["until"] for q in pages["Ben"][1]["data"])
    sounds = {u["file"] for q in pages["Ben"][1]["data"][1:] for g in q["songs"] for u in g["tracks"]}
    (up / "p" / ".DS_Store").write_bytes(b"")  # a Mac leaves this in every folder somebody opened
    _, pages = site(tmp_path, "--site", home, "--delete-old")
    assert [[q["label"] for q in v["data"]] for _, v in pages.values()] == [["Sunday, January 13"]] * len(pages)
    assert sounds and not any((up / f).exists() for f in sounds) and (d / "report" / "results.json").exists()


def unlock(box, password):
    """what the browser does with the password"""
    import hashlib

    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    salt, iv, text = (base64.b64decode(box[k]) for k in ("salt", "iv", "text"))
    return AESGCM(hashlib.pbkdf2_hmac("sha256", password.encode(), salt, box["rounds"], 32)).decrypt(iv, text, None).decode()


def test_a_short_password_is_refused(tmp_path):
    from trackcheck import website

    s = website.Site(tmp_path)
    s.password = "sunday"
    s.save()
    with pytest.raises(SystemExit, match="12 characters"):
        website.Site(tmp_path)


def test_russian_pages_are_a_choice(tmp_path):
    from trackcheck import website

    s = website.Site(tmp_path)
    assert s.more == ""
    s.languages = "English, Russian"
    s.save()
    assert "Служения" in website.Site(tmp_path).more
    s.languages = "Klingon"
    s.save()
    with pytest.raises(SystemExit, match="languages"):
        website.Site(tmp_path)
