"""new_service.py, week after week: it finds the site, keeps the names, and says what to do when something on the drive changed."""

import json
import os
import shlex
import sys
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

import analyze
import make_site
import new_service
from test_site_care import leads, record, tool, voice
from trackcheck import check, one_step, website


def tracks(folder, **who):
    """one short file for each track: how high its tone is"""
    folder.mkdir(parents=True, exist_ok=True)
    for name, f in who.items():
        sf.write(folder / f"{name}.wav", 0.1 * np.sin(2 * np.pi * f * np.arange(12 * 8000) / 8000), 8000)
    return folder


def report(folder):
    """a finished report of last week, where somebody gave the tracks their names"""
    folder.mkdir(parents=True)
    (folder / "results.json").write_text("{}", encoding="utf-8")
    (folder / "setup.txt").write_text("[tracks]\nCH1.wav = voice, Anna\nCH2.wav = keys, Ben\n\n[songs]\n0:00-0:12 One\n", encoding="utf-8")
    return folder


@pytest.fixture
def start(tmp_path, monkeypatch, capsys):
    """runs new_service.py or make_site.py without a terminal and returns what it printed. The check finds start.found, and no sounds are made"""
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    monkeypatch.setattr(sys, "stdin", open(os.devnull))
    monkeypatch.setattr(website, "ready", lambda *_: None)
    monkeypatch.setattr(website, "build", lambda site: site.up.mkdir(exist_ok=True) or ["Anna", "Ben"])

    def call(main, *args):
        monkeypatch.setattr(sys, "argv", list(map(str, args)))
        main()

    def run(script, *args):
        if script == "analyze.py":
            (Path(args[args.index("--out") + 1]) / "results.json").write_text(json.dumps(go.found), encoding="utf-8")
        else:
            call(make_site.main, script, *args)

    monkeypatch.setattr(new_service, "run", run)

    def go(script, *args):
        capsys.readouterr()
        call(dict(make_site=make_site, new_service=new_service)[script.removesuffix(".py")].main, script, *args)
        return capsys.readouterr().out

    go.found = {}
    return go


def test_the_site_of_last_week_is_found(tmp_path, monkeypatch, start):
    """a second site has another password and other links, and knows nobody"""
    band, usb = tmp_path / "band", tracks(tmp_path / "usb" / "tracks", CH1=440, CH2=660)
    made = start("make_site.py", report(band / "last week report"))
    names = lambda folder: [line for line in (folder / "setup.txt").read_text(encoding="utf-8").splitlines() if line.startswith("CH")]
    known = ["CH1.wav = voice, Anna", "CH2.wav = keys, Ben"]

    # on this computer, next to last week's recording: that is where make_site.py put the site
    said = start("new_service.py", tracks(band / "next", CH1=440, CH2=660))
    assert "No site found" not in said and names(band / "next report") == known and not (tmp_path / "home").exists()

    # from a drive: nobody can know where the site is, so it is said before anything is copied
    monkeypatch.setattr(one_step, "_same_drive", lambda a, b: False)
    said = start("new_service.py", usb, "--label", "January 13")
    home = tmp_path / "home" / "Recordings"
    assert f"No site found in {home / 'recordings site'}" in said and "--site" in said and said.index("No site found") < said.index("Copying")
    assert names(home / "January 13 report") != known

    # the command that make_site.py printed has the place of the site
    line = next(line for line in made.splitlines() if "new_service.py" in line)
    command = shlex.split(line[line.index("new_service.py") :])
    said = start(command[0], usb, *command[2:])
    assert "No site found" not in said and names(band / "its day report") == known


def test_the_site_is_given_after_the_first_run(tmp_path, start):
    """setup.txt was written without the site by then, and --site alone didn't bring the names back"""
    start("make_site.py", report(tmp_path / "band" / "last week report"))
    site, week, conf = tmp_path / "band" / "recordings site", tracks(tmp_path / "desk" / "next", CH1=440, CH2=660), tmp_path / "desk" / "next report" / "setup.txt"
    known = lambda: "CH1.wav = voice, Anna\nCH2.wav = keys, Ben\n" in conf.read_text(encoding="utf-8")
    said = " ".join(start("new_service.py", week).split("2 of 5")[1].split())
    assert 'Delete this file, unless you have corrected it, and run the same command again with --site "its folder"' in said and str(conf) in said and not known()
    assert "Delete this file" not in start("new_service.py", week, "--site", site) and not known()  # somebody may have corrected it
    conf.unlink()  # what it says to do
    assert "Delete this file" not in start("new_service.py", week, "--site", site) and known()


def test_two_sites(tmp_path, start):
    """the one next to the tracks is taken. It may be a forgotten one, with another password and other links than the one that was shared"""
    for folder in (tmp_path / "band", tmp_path / "home" / "Recordings"):
        start("make_site.py", report(folder / "last week report"))
    week, here, other = tracks(tmp_path / "band" / "next", CH1=440), tmp_path / "band" / "recordings site", tmp_path / "home" / "Recordings" / "recordings site"
    first, second = start("new_service.py", week).split("2 of 5")
    assert f"Using the site in {here}." in first and f"There is another one in {other}." in first and f'--site "{other}"' in first
    assert "Delete this file" in second  # it has the names of the first site
    for more in (["--site", here], ["--site", other], ["--keep", other.parent]):
        said = start("new_service.py", week, *more)
        assert "another one" not in said and "Delete this file" not in said
    assert "another one" not in start("new_service.py", tracks(tmp_path / "home" / "Recordings" / "next", CH1=440))  # both are the same one


def test_a_service_keeps_its_name(tmp_path, start):
    """without --label nobody asked for another one: not after a name was written into site.txt, and not when a track was exported again"""
    week, conf = tracks(tmp_path / "week", CH1=440, CH2=660), tmp_path / "recordings site" / "site.txt"
    start("make_site.py", report(tmp_path / "before report"))
    labels = lambda: [label for label, _ in website.Site(conf.parent).services]
    for f in week.iterdir():
        os.utime(f, (1894900000, 1894900000))  # January 17, 2030
    start("new_service.py", week)  # the first run stops for the names
    start("new_service.py", week, "--yes")
    assert labels() == [one_step.day(week), "before"] and "2030" in labels()[0]
    conf.write_text(conf.read_text(encoding="utf-8").replace(labels()[0], "Easter morning"), encoding="utf-8")
    os.utime(week / "CH1.wav", (1895100000, 1895100000))
    start("new_service.py", week, "--yes")
    assert labels() == ["Easter morning", "before"]
    start("new_service.py", week, "--yes", "--label", "Easter")
    assert labels() == ["Easter", "before"]


def test_another_recording_in_the_folder_of_last_week(tmp_path, start):
    """without --label it came onto the site under last week's name, in the place of last week's service, and nothing was said"""
    week, home = tracks(tmp_path / "week", CH1=440, CH2=660), tmp_path / "recordings site"
    start("make_site.py", report(tmp_path / "week report"), "--label", "January 6")
    notes = lambda at: [dict(a=t + at, b=t + at + 0.6, len=0.6) for t in range(11)]
    i = website.Site(home).id(tmp_path / "week report")
    state = dict(data=[dict(id=i, label="January 6", songs=[dict(title="One", span=[0, 12])])], held={i: [["Anna", 0, u["a"], u["b"], 0, True] for u in notes(0)]})
    (home / "cache" / "state").write_text(json.dumps(state), encoding="utf-8")
    labels = lambda: [label for label, _ in website.Site(home).services]

    start.found.update(source=str(week), songs=[dict(start=0, end=12)], melody_notes=[], voice_notes=notes(0.3))
    with pytest.raises(SystemExit, match='The folder of "January 6" holds another recording now'):
        start("new_service.py", week, "--yes")
    assert labels() == ["January 6"]
    with pytest.raises(SystemExit, match='only cut or exported again, add --label "January 6"'):
        start("new_service.py", week, "--yes")
    start("new_service.py", week, "--yes", "--label", "January 6")
    start.found.update(voice_notes=notes(0))  # one track was exported again
    start("new_service.py", week, "--yes")
    assert labels() == ["January 6"]


def test_a_track_that_was_exported_again_onto_the_drive(tmp_path, monkeypatch):
    """it was called another recording, and with another label the same service came onto the site twice"""
    monkeypatch.setattr(one_step, "_same_drive", lambda a, b: False)
    usb, keep = tracks(tmp_path / "usb", Anna=440, Ben=550, Cara=660, Dan=880), tmp_path / "keep"
    bring = lambda: one_step.bring(usb, keep, "January 6", lambda _: None)
    home = bring()

    def stops():
        """what it says, and nothing in the folder was touched"""
        before = {f.name: f.read_bytes() for f in home.iterdir()}
        with pytest.raises(SystemExit) as e:
            bring()
        assert {f.name: f.read_bytes() for f in home.iterdir()} == before
        return str(e.value)

    tracks(usb, Ben=555)
    said = stops()
    assert f"Not the same on the drive as in {home}: Ben.wav. Nothing was written over." in said and "Another recording is in" not in said
    (home / "Ben.wav").write_bytes((usb / "Ben.wav").read_bytes())  # what it says to do
    assert bring() == home
    tracks(usb, Ben=560, Cara=670)  # one or two that are the same can be silent channels: nobody should write over last week's only copy
    assert "Another recording is in" in stops()
    tracks(usb, Anna=450)
    assert "Another recording is in" in stops()
    (usb / "Cara.wav").write_bytes((home / "Cara.wav").read_bytes())
    (usb / "Anna.wav").unlink(), (usb / "Ben.wav").unlink()  # the files in the folder count, not only the ones on the drive
    tracks(usb, Dan=890)
    assert "Another recording is in" in stops()


def test_the_finished_mix_is_gone(tmp_path, start):
    """it was on the USB drive. The whole site stopped, the services of other weeks too, and so did --stream with its new place"""
    week, out, usb, home = tmp_path / "week", tmp_path / "week report", tmp_path / "usb", tmp_path / "recordings site"
    record(week, Anna=220, Ben=330)
    out.mkdir(), usb.mkdir()
    sf.write(usb / "mix.wav", voice(220, 220) + voice(330, 330), 48000)
    rows = ["[tracks]", "Anna.wav = voice, Anna", "Ben.wav = voice, Ben", "[songs]", "0:00-0:16 One", "[stream]", str(usb / "mix.wav"), ""]
    (out / "setup.txt").write_text("\n".join(rows), encoding="utf-8")

    def works(*call):
        r = tool(*call)
        assert r.returncode == 0, r.stdout + r.stderr
        return r.stdout

    stream = lambda: "stream" in {t["who"] for t in leads(home)["data"][0]["songs"][0]["tracks"]}
    works("analyze.py", week, "--no-piano-model")
    assert "not there any more" not in works("make_site.py", out) and stream()
    (usb / "mix.wav").rename(tmp_path / "mix.wav")
    assert "week: the finished mix is not there any more" in works("make_site.py", "--site", home) and not stream()
    works("make_practice.py", out)
    assert len(list((out / "practice").glob("*.html"))) == 2

    r = tool("analyze.py", week, "--no-piano-model")  # the levels in the mix would disappear without a word
    assert r.returncode == 1 and "setup.txt line 7: the stream file is not there" in r.stderr
    works("analyze.py", week, "--no-piano-model", "--stream", tmp_path / "mix.wav")
    assert "not there any more" not in works("make_site.py", "--site", home) and stream()
    assert "Anna.wav  Anna" in start("new_service.py", week, "--yes", "--stream", tmp_path / "mix.wav")
    with pytest.raises(SystemExit):
        start("new_service.py", week, "--yes", "--stream", usb / "mix.wav")


def test_a_track_that_is_not_wav(tmp_path, monkeypatch, start):
    """an m4a from a phone was passed over without a word, and the singer was missing. A mix of that kind is right where it is"""
    usb, conf = tracks(tmp_path / "usb", Anna=440, Dan=550), tmp_path / "usb report" / "setup.txt"
    for name in ("Ben.m4a", "stream.m4a", "._Ben.m4a"):
        (usb / name).write_bytes(b"sound")
    conf.parent.mkdir()
    conf.write_text("[tracks]\nAnna.wav = voice, Anna\nDan.wav = voice, Dan\n\n[songs]\n0:00-0:12 One\n\n[stream]\nstream.m4a\n", encoding="utf-8")
    want = "Not read, because it is not wav, aif or flac: Ben.m4a. If it is one of the tracks, export it again."
    shown = one_step.show(conf, usb)
    assert f"\n  {want}\n" in shown and "left out" not in shown
    conf.write_text(conf.read_text(encoding="utf-8").replace("Dan.wav = voice, Dan\n", ""), encoding="utf-8")
    assert f"{want} In the folder but not in setup.txt, so it is left out: Dan.wav." in one_step.show(conf, usb)

    monkeypatch.setattr(one_step, "_same_drive", lambda a, b: False)  # after copying, the folder on the computer doesn't have it
    said = start("new_service.py", usb, "--label", "January 6", "--stream", usb / "stream.m4a").split("2 of 5")[0]
    assert said.count(want) == 1
    (usb / "Cara.AAC").write_bytes(b"sound")
    said = []
    one_step.bring(usb, tmp_path / "keep", "January 6", said.append, usb / "stream.m4a")
    assert said[-1] == "  Not read, because they are not wav, aif or flac: Ben.m4a, Cara.AAC. If a track is among them, export it again."


def test_a_track_that_is_not_wav_next_to_several_takes(tmp_path, monkeypatch, capsys, start):
    """the takes are joined in a folder of their own, and only that one was looked at"""
    week = tracks(tmp_path / "week", **{f"{who}_Ch{n}_Start_130130_{at}": 440 * n for n, who in ((1, "Anna"), (2, "Dan")) for at in (1003, 1020)})
    (week / "Ben.m4a").write_bytes(b"sound")
    want = "Not read, because it is not wav, aif or flac: Ben.m4a."
    said = start("new_service.py", week)
    assert said.count(want) == 1 and "Anna.wav" in said

    monkeypatch.setattr(sys, "argv", ["analyze.py", str(week), "--out", str(tmp_path / "out")])
    analyze.main()  # writes setup.txt
    assert capsys.readouterr().out.count(want) == 1
    monkeypatch.setattr(check, "analyze", lambda *_: sys.exit("far enough"))
    with pytest.raises(SystemExit, match="far enough"):
        analyze.main()
    assert capsys.readouterr().out.count(want) == 1
    asked = []
    one_step.ask(tmp_path / "out" / "setup.txt", tmp_path / "out" / "joined", lambda _: "", asked.append, folder=week)
    assert want in asked[-1]

    monkeypatch.setattr(one_step, "_same_drive", lambda a, b: False)  # said after copying, and not once more
    assert start("new_service.py", week, "--label", "January 13").count(want) == 1


def test_the_mix_is_given_later(tmp_path, monkeypatch, start):
    """setup.txt doesn't have it then, and the very file that was given as the mix was called one that can't be read"""
    week = tracks(tmp_path / "week", Anna=440, Ben=550)
    start("new_service.py", week)
    (week / "mix.m4a").write_bytes(b"sound")
    assert "Not read, because it is not wav, aif or flac: mix.m4a." in start("new_service.py", week)
    assert "Not read" not in start("new_service.py", week, "--stream", week / "mix.m4a")
    asked = []
    one_step.ask(tmp_path / "week report" / "setup.txt", week, lambda _: "", asked.append, week / "mix.m4a")
    assert "Anna.wav  Anna" in asked[-1] and "Not read" not in asked[-1]


def test_a_site_that_never_had_a_service(tmp_path, capsys, start):
    """asking people first made one in the wrong folder, without a word. Then it said that every service was deleted, and the old link still worked"""
    home = tmp_path / "recordings site"
    assert f"There was no site in {home}" in start("make_site.py", "--site", home, "--permission")
    assert "There was no site" not in start("make_site.py", "--site", home, "--permission")
    said = start("make_site.py", "--site", home)
    assert f"There is no service on this site: {home}" in said and "deleted" not in said and "--site" in said

    def no_link():
        with pytest.raises(SystemExit, match="No link was changed"):
            start("make_site.py", "--site", home, "--new-link", "Anna")
        return capsys.readouterr().out

    said = no_link()
    assert "There is no service on this site" in said and "deleted" not in said and website.Site(home).links == {}

    # all of them were deleted
    start("make_site.py", report(tmp_path / "week report"))
    (home / "upload" / "index.html").write_text("the site", encoding="utf-8")
    conf = home / "site.txt"
    conf.write_text("".join(line for line in conf.read_text(encoding="utf-8").splitlines(True) if "week report" not in line), encoding="utf-8")
    assert "Every service is deleted from the site" in no_link() and website.Site(home).links == {"Anna": 1, "Ben": 1}


def test_a_drummer_who_sings_the_next_week(tmp_path):
    """the name on last week's drum tracks made a drum track out of the voice, and nobody was asked: it wasn't checked, and the page of the drums played it"""
    def next_week(*before):
        """the lines of Jerry, Kick and Snare in setup.txt, and the new ones. before: the tracks of each earlier service, the last one at the end"""
        home = tmp_path / str(len(list(tmp_path.iterdir())))
        site = website.Site(home / "site")
        for n, rows in enumerate(before):
            last = report(home / f"{n} report")
            (last / "setup.txt").write_text("\n".join(["[tracks]", *rows, "[songs]", "0:00-0:12 One", ""]), encoding="utf-8")
            site.add(last)
        site.save()
        conf = home / "next report" / "setup.txt"
        new = one_step.write_setup(conf, tracks(home / "next", Jerry=440, Kick=110, Snare=220), last, None, one_step.everybody(site.folder))
        return [" ".join(line.split()) for line in conf.read_text(encoding="utf-8").splitlines() if line.startswith(("Jerry", "Kick", "Snare"))], new

    drums = ["Kick.wav = drums, Jerry", "Snare.wav = drums, Jerry"]
    assert next_week(["Jerry.wav = voice, Jerry", "Kick.wav = drums, Tom"], drums) == (["Jerry.wav = voice, Jerry", *drums], [])
    assert next_week(drums) == (["Jerry.wav = voice, Jerry", *drums], ["Jerry.wav"])
    # the mix of the drums can have the name of the drummer, and stays what it is after a week without it
    assert next_week(["Kicks.wav = drums, Jerry", drums[1]])[0][1] == "Kick.wav = drums, Kick"  # Jerry is on the drums already
    assert next_week(["Kicks.wav = drums, Jerry"]) == (["Jerry.wav = voice, Jerry", "Kick.wav = drums, Jerry?", "Snare.wav = drums, Snare"], ["Jerry.wav", "Snare.wav"])
    kit, others = "Jerry.wav = drums, Jerry", ["Kick.wav = drums, Kick", "Snare.wav = drums, Snare"]
    assert next_week([kit, *others], others) == ([kit, *others], [])
