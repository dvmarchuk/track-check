"""What is different on Windows: files that are open elsewhere, paths and letters."""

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
from trackcheck import intune, setup_file, takes, website


def test_a_file_that_is_open_elsewhere_is_named(tmp_path, monkeypatch):
    """it was an error of Python, and nobody knew which program to close"""
    part, file = tmp_path / "Ben.part", tmp_path / "Ben.wav"
    part.write_text("new"), file.write_text("old")

    def replace(a, b):
        raise PermissionError(13, "Access is denied", str(a), None, str(b))

    monkeypatch.setattr(os, "replace", replace)
    want = r"Ben\.wav can't be opened or changed\. Most likely another program has it open\. Close it there and run the same command again\."
    with pytest.raises(SystemExit, match=want):
        trackcheck.run(lambda: os.replace(part, file))
    assert trackcheck.run(lambda: 3) == 3


def test_a_clip_that_is_open_in_a_player_does_not_stop_the_check(tmp_path, monkeypatch):
    """the folder is still there then, and the check stopped after it had read every song"""
    clip = tmp_path / "in tune" / "1-1-100 sung.mp3"
    clip.parent.mkdir()
    clip.write_bytes(b"old")
    monkeypatch.setattr(intune.shutil, "rmtree", lambda folder, ignore_errors: None)
    intune.clips(tmp_path, [], dict(voice_notes=[], tracks=[], tuning=0), 48000)
    assert clip.exists()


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


@pytest.mark.parametrize("windows, names", ((True, {"AUX_Ch3", "nul_", "Anna"}), (False, {"AUX", "nul", "Anna"})))
def test_a_channel_called_aux(tmp_path, monkeypatch, windows, names):
    """AUX.wav is a device there, so the takes could never be put together"""
    monkeypatch.setattr(takes, "WINDOWS", windows)
    for n in ("AUX_Ch3_Start_060130", "nul_Start_060130", "Anna_Ch1_Start_060130"):
        for at in ("1003", "1010"):
            sf.write(tmp_path / f"{n}_{at}.wav", np.zeros(480), 48000)
    assert set(takes.plan(tmp_path)) == names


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
    """on a network drive Windows starts it in its own folder, C:\\Windows"""
    band = tmp_path / "band"
    start("make_site.py", report(band / "last week report"))
    week, ran = tracks(band / "next", CH1=440, CH2=660), []
    start("new_service.py", week)
    monkeypatch.setattr(new_service.shutil, "which", lambda _: "vercel")
    monkeypatch.setattr(new_service.subprocess, "run", lambda call, **k: ran.append(call) or subprocess.CompletedProcess(call, 0))
    start("new_service.py", week, "--yes", "--online")
    up = website.Site(band / "recordings site").up
    assert ran == [["vercel", "deploy", "--prod", "--yes", "--cwd", str(up)]]
