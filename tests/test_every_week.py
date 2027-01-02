"""new_service.py, week after week: it finds the site, keeps the names, and says what to do when something on the drive changed."""

import os
import shlex
import sys
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

import make_site
import new_service
from trackcheck import one_step, website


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
    """runs new_service.py or make_site.py without a terminal and returns what it printed. The check and the sounds of the site are left out"""
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    monkeypatch.setattr(sys, "stdin", open(os.devnull))
    monkeypatch.setattr(website, "ready", lambda *_: None)
    monkeypatch.setattr(website, "build", lambda site: site.up.mkdir(exist_ok=True) or ["Anna", "Ben"])

    def call(main, *args):
        monkeypatch.setattr(sys, "argv", list(map(str, args)))
        main()

    def run(script, *args):
        if script == "analyze.py":
            (Path(args[args.index("--out") + 1]) / "results.json").write_text("{}", encoding="utf-8")
        else:
            call(make_site.main, script, *args)

    monkeypatch.setattr(new_service, "run", run)

    def go(script, *args):
        capsys.readouterr()
        call(dict(make_site=make_site, new_service=new_service)[script.removesuffix(".py")].main, script, *args)
        return capsys.readouterr().out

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
