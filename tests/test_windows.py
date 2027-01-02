"""What is different on Windows: files that are open elsewhere, paths and letters."""

import contextlib
import os
import subprocess
import sys

import numpy as np
import pytest
import soundfile as sf

import new_service
import trackcheck
from helpers import ROOT
from test_every_week import report, start, tracks  # noqa: F401
from test_site_care import voice
from trackcheck import intune, setup_file, takes, website


def test_a_file_that_is_open_elsewhere_is_named(tmp_path, monkeypatch):
    """it was an error of Python, and nobody knew which program to close"""
    part, file = tmp_path / "Ben.part", tmp_path / "Ben.wav"
    part.write_text("new"), file.write_text("old")

    def replace(a, b):
        raise PermissionError(13, "Access is denied", str(a), None, str(b))

    monkeypatch.setattr(os, "replace", replace)
    monkeypatch.setattr(trackcheck, "WINDOWS", True)
    want = r"Ben\.wav can't be opened or changed\. Most likely another program has it open\. Close it there and run the same command again\."
    with pytest.raises(SystemExit, match=want):
        trackcheck.run(lambda: os.replace(part, file))
    assert trackcheck.run(lambda: 3) == 3


@pytest.mark.parametrize("system", ("darwin", "linux"))
def test_nobody_looks_for_an_open_file_on_a_mac(monkeypatch, system):
    """an open file is no reason there, and what the system said was left out"""
    monkeypatch.setattr(trackcheck, "WINDOWS", False)
    monkeypatch.setattr(trackcheck.sys, "platform", system)
    said = trackcheck.busy(PermissionError(1, "Operation not permitted", "/Volumes/USB/Sunday"))
    assert said.startswith("/Volumes/USB/Sunday can't be opened or changed. This account has no right to do it (Operation not permitted). Allow it and run")
    assert "another program" not in said and ("Files & Folders" in said) == (system == "darwin")


def test_a_clip_that_is_open_in_a_player_does_not_stop_the_check(tmp_path, monkeypatch):
    """the folder is still there then, and the check stopped after it had read every song"""
    f, u = 220, dict(who="Anna", song=0, a=4.5, b=7.5, state=1, off=-55, target=60)
    found, song = dict(voice_notes=[u], tracks=["Anna"], tuning=0), dict(start=0, clean=[np.int16(voice(f) * 32767)])
    intune.clips(tmp_path, [song], found, 48000)
    first = u["clips"]
    clip = tmp_path / first[0]
    assert clip.stat().st_size > 5000
    clip.write_bytes(b"old")
    with clip.open("rb") if os.name == "nt" else contextlib.nullcontext():
        if os.name != "nt":
            monkeypatch.setattr(intune.shutil, "rmtree", lambda folder, ignore_errors: None)
        intune.clips(tmp_path, [song], found, 48000)
        assert clip.read_bytes() == b"old" and not {*u["clips"]} & {*first} and all((tmp_path / f).stat().st_size > 5000 for f in u["clips"])


def test_a_backslash_before_the_closing_quote():
    r"""Windows makes one word of "D:\" --site "C:\My site", and the program said that this was not found"""
    assert trackcheck.quoted(['D:"']) and trackcheck.quoted(['C:\\My site" --label Sunday,', "January", "13"])
    assert not trackcheck.quoted(["D:\\Sunday", "--label", 'The "big" one'])
    if os.name == "nt":
        r = subprocess.run(f'"{sys.executable}" "{ROOT / "analyze.py"}" "D:\\"', capture_output=True, text=True, encoding="utf-8")
        assert r.returncode == 1 and "Leave out the \\ right before a closing quote" in r.stderr


def test_a_name_in_another_alphabet_when_nobody_reads_it():
    """Windows calls NUL a terminal, and has the old letters of the computer for it"""
    code = (
        "import io, sys\n"
        "class Nul(io.TextIOWrapper):\n    isatty = lambda self: True\n"
        "sys.stdout = Nul(io.BytesIO(), encoding='cp1252')\n"
        "import trackcheck\n"
        "print('\\u0410\\u043d\\u044f')\nsys.stdout.flush()\n"
        "sys.exit(sys.stdout.buffer.getvalue().decode('utf-8').strip() != '\\u0410\\u043d\\u044f')"
    )
    r = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr


@pytest.mark.parametrize("old, names", ((True, {"AUX_Ch3", "nul_", "Anna"}), (False, {"AUX", "nul", "Anna"})))
def test_a_channel_called_aux(tmp_path, monkeypatch, old, names):
    """AUX.wav is a device before Windows 11, so the takes could never be put together"""
    monkeypatch.setattr(takes, "device", lambda folder, name: old and name in ("AUX", "nul"))
    for n in ("AUX_Ch3_Start_060130", "nul_Start_060130", "Anna_Ch1_Start_060130"):
        for at in ("1003", "1010"):
            sf.write(tmp_path / f"{n}_{at}.wav", np.zeros(480), 48000)
    assert set(takes.plan(tmp_path)) == names


@pytest.mark.parametrize("name", ("AUX", "nul", "com1", "Anna"))
def test_which_names_are_devices_here(tmp_path, name):
    try:
        (tmp_path / f"{name}.wav").write_bytes(b"x")
    except OSError:
        pass
    assert takes.device(tmp_path, name) == (f"{name}.wav" not in os.listdir(tmp_path))


def test_the_path_of_the_mix_in_quotes(tmp_path):
    """Windows copies a path with quotes around it"""
    (tmp_path / "tracks").mkdir()
    for f in (tmp_path / "tracks" / "Anna.wav", tmp_path / "the mix.wav"):
        sf.write(f, np.zeros(480), 48000)
    conf = tmp_path / "setup.txt"
    conf.write_text(f'[tracks]\nAnna.wav = voice, Anna\n[songs]\n0:00-0:12 One\n[stream]\n"{tmp_path / "the mix.wav"}"\n', encoding="utf-8")
    assert setup_file.load(conf, tmp_path / "tracks").stream == tmp_path / "the mix.wav"


def test_the_check_before_the_service_says_what_is_not_there(tmp_path):
    r = subprocess.run([sys.executable, str(ROOT / "check_recording.py"), str(tmp_path / "gone")], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 2 and "not found" in r.stderr and "Traceback" not in r.stderr


def test_the_vercel_program_gets_the_folder(tmp_path, monkeypatch, start):  # noqa: F811
    """on a network drive Windows starts it in its own folder, C:\\Windows. A & in any other path would end the command"""
    band = tmp_path / "band"
    start("make_site.py", report(band / "last week report"))
    week, ran = tracks(band / "next", CH1=440, CH2=660), []
    start("new_service.py", week)
    monkeypatch.setattr(new_service.shutil, "which", lambda _: "vercel")
    monkeypatch.setattr(new_service.subprocess, "run", lambda call, **k: ran.append((call, k["cwd"])) or subprocess.CompletedProcess(call, 0))
    start("new_service.py", week, "--yes", "--online")
    up = website.Site(band / "recordings site").up
    assert ran == [(["vercel", "deploy", "--prod", "--yes"], up)]
    assert new_service.there(r"\\nas\band\site\upload") == ["--cwd", r"\\nas\band\site\upload"]
