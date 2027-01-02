"""Where the songs are, the questions about them and who is on which track. Everything here is made up."""

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
import soundfile as sf
from helpers import ROOT

from trackcheck import audio, moved, one_step, recording, setup_file, songs, takes

RATE = 24000
LATER = "An instrument plays on after this. Does the song end later?"
NOTES = dict(Piano=(0, 4, 7), Bass=(-24,), Violin=(12,), Ann=(7,), Ben=(-12,))
ALL = tuple(NOTES)
BETWEEN = ("Piano", "Violin")  # two instruments that play on: then the songs around them are one stretch of music


def play(seconds, *parts, who=ALL):
    """
    {name: sound} of a made-up recording. Every part is (start, end, half steps up, who plays), everywhere else there is only the noise of the
    room. Instruments without the singers are quieter
    """
    rng, time = np.random.default_rng(1), np.arange(int(1.9 * RATE)) / RATE
    x = {k: 1e-5 * rng.normal(size=seconds * RATE) for k in who}
    for start, end, up, here in parts:
        loud = 0.15 if "Ann" in here else 0.05
        for t in range(start, end, 2):
            for k in here:
                hz = [440 * 2 ** ((60 + 5 * (t // 2 % 2) + up + n - 69) / 12) for n in NOTES[k]]
                x[k][t * RATE : t * RATE + len(time)] += loud * sum(np.sin(2 * np.pi * f * time) for f in hz)
    return x


def find(folder, seconds, *parts, who=ALL):
    """the songs in it"""
    for k, y in play(seconds, *parts, who=who).items():
        sf.write(folder / f"{k}.wav", y, RATE)
    return songs.find(setup_file.find_tracks(folder))


def asked(song):
    """[(seconds, seconds)] of the rests that the question of a song names"""
    sec = lambda t: sum(60**i * int(v) for i, v in enumerate(reversed(t.split(":"))))
    return [(sec(a), sec(b)) for a, b in re.findall(r"from ([\d:]+) to ([\d:]+)\. Are these two songs\?", song.ask)]


def near(got, want, by):
    return len(got) == len(want) and all(abs(g - w) <= by for a, b in zip(got, want) for g, w in zip(a, b))


@pytest.mark.parametrize("last", [0, 6])
def test_three_songs_while_the_piano_plays_on(tmp_path, last):
    """every border is found at its own place, and a rest inside one key is asked about where it is"""
    got = find(tmp_path, 352, (0, 80, 0, ALL), (80, 96, 0, BETWEEN), (96, 216, 6, ALL), (216, 232, 6, BETWEEN), (232, 352, last, ALL))
    where = [(s.start, s.end) for s in got]
    if last == 0:
        assert near(where, [(0, 80), (96, 216), (232, 352)], 4), where
    else:
        assert near(where, [(0, 80), (96, 352)], 4) and near(asked(got[1]), [(216, 232)], 4), (where, got[1].ask)


def test_a_short_silence_between_two_songs(tmp_path):
    """when every track is silent for some seconds it may be the next song, also a short one. It is asked, never cut"""
    got = find(tmp_path, 252, (0, 120, 0, ALL), (126, 226, 0, ALL), (232, 252, 6, ALL))
    assert len(got) == 1 and near(asked(got[0]), [(120, 126), (226, 232)], 2), got
    got = find(tmp_path, 124, (0, 90, 0, ALL), (94, 124, 0, BETWEEN))  # a full stop, and the instruments end the song
    assert near([(s.start, s.end) for s in got], [(0, 124)], 2) and near(asked(got[0]), [(90, 94)], 2), got


def test_singers_alone_breathe_between_lines(tmp_path):
    got = find(tmp_path, 120, *((t, t + 16, 0, ["Ann", "Ben"]) for t in range(0, 120, 20)), who=["Ann", "Ben"])
    assert near([(s.start, s.end) for s in got], [(0, 120)], 5) and not got[0].ask, got


@pytest.mark.parametrize("rest", [12, 30])
def test_a_long_rest_without_bass_and_drums(tmp_path, rest):
    """only the piano plays on between two songs in one key: a long rest is a question, a short one belongs to the song"""
    who = ["Piano", "Ann", "Ben"]
    got = find(tmp_path, 160 + rest, (0, 80, 0, who), (80, 80 + rest, 0, ["Piano"]), (80 + rest, 160 + rest, 0, who), who=who)
    assert len(got) == 1 and near(asked(got[0]), [(80, 110)] if rest == 30 else [], 4), got
    assert ("The singing stops from" in got[0].ask) == (rest == 30)


@pytest.mark.parametrize("second", ["y", "n"])
def test_no_new_song_and_the_next_question(tmp_path, second):
    """a line can carry two questions. After a no to the first one the second is still asked"""
    conf, stop = tmp_path / "setup.txt", "Bass, drums and singing stop from"
    short = lambda s: f"{setup_file.ASK}Only {s} seconds long. Is it a song?"
    conf.write_text(
        f"[songs]\n{short(40)}\n2:20-3:00 First {{3}}\n{setup_file.ASK}{stop} 3:00 to 3:10 and the key changes. Is this a new song? "
        f"{stop} 7:00 to 7:12. Are these two songs? 12:00 long. Are these two songs?\n3:10-15:10 Song 2\n"
        f"{setup_file.ASK}{stop} 15:10 to 15:20 and the key changes. Is this a new song? Only 18 seconds long. Is it a song?\n15:20-15:38 Song 3\n",
        encoding="utf-8",
    )
    said, answers = [], iter(["n", second, "n"])
    assert one_step.part_songs(conf, lambda q: said.append(q) or next(answers)) == 3
    text = conf.read_text(encoding="utf-8")
    want = ["2:20-7:00 First {3}", "7:12-15:38 First {3}"] if second == "y" else ["2:20-15:38 First {3}"]
    assert [line for line in text.splitlines() if re.match(r"\d", line)] == want, text
    assert "3:00 to 3:10" in said[0] and "7:00 to 7:12" in said[1] and "15:10 to 15:20" in said[2]
    assert "Only" not in text and text.count("12:00 long") == 1, text


@pytest.mark.parametrize("alone, silent", [(30, 20), (10, 20), (30, 0)])
def test_the_piano_ends_a_song_alone(tmp_path, alone, silent):
    """a long end of one instrument is a question, a short one belongs to the song, and one that goes on until the next song is between them"""
    b = 70 + alone + silent
    got = find(tmp_path, b + 70, (0, 70, 0, ALL), (70, 70 + alone, 0, ["Piano"]), (b, b + 70, 6, ALL))
    assert len(got) == 2 and abs(got[0].end - (80 if alone == 10 else 70)) <= 4, got
    assert (LATER in got[0].ask) == (alone == 30 and silent > 0) and LATER not in got[1].ask, got


def test_the_question_about_the_end_stays_with_the_end(tmp_path):
    conf, ask = tmp_path / "setup.txt", f"{setup_file.ASK}{LATER}"
    first = f"[songs]\n{ask} The singing stops from 2:00 to 2:30. Are these two songs?\n0:00-5:00 Song 1\n"
    conf.write_text(f"{first}{setup_file.ASK}The singing stops at 5:30. Is this a new song?\n5:30-8:00 Song 2\n", encoding="utf-8")
    said = iter("yy")
    one_step.part_songs(conf, lambda q: next(said))
    assert conf.read_text(encoding="utf-8").splitlines() == ["[songs]", "0:00-2:00 Song 1", ask, "2:30-5:00 Song 2", "5:30-8:00 Song 3"]
    conf.write_text(f"{first}{setup_file.ASK}The singing stops at 5:30. Is this a new song?\n5:30-8:00 Song 2\n", encoding="utf-8")
    said = iter("nn")
    one_step.part_songs(conf, lambda q: next(said))
    assert conf.read_text(encoding="utf-8").splitlines() == ["[songs]", "0:00-8:00 Song 1"]


def test_one_song_in_a_long_take_is_somebody(tmp_path):
    """a microphone that is on for one minute of half an hour is kept, one that only got a thump from a cable is not"""
    rate, rng = 8000, np.random.default_rng(2)
    for stamp, seconds in (("1003", 1800), ("1040", 20)):
        x = {who: 1e-5 * rng.normal(size=seconds * rate) for who in ("Ann", "Zoe", "Spare")}
        x["Ann"] += 0.1 * np.sin(np.arange(seconds * rate) / 5)
        if seconds > 60:
            x["Zoe"][600 * rate : 660 * rate] += 0.1 * np.sin(np.arange(60 * rate) / 4)
            x["Spare"][900 * rate : 900 * rate + 2400] += 0.5
        for k, (who, y) in enumerate(x.items()):
            sf.write(tmp_path / f"{who}_Ch{k}_Start_060130_{stamp}.wav", y, rate)
    said = []
    to = takes.join(tmp_path, tmp_path / "joined", said.append)
    assert sorted(p.stem for p in to.glob("*.wav")) == ["Ann", "Zoe"] and "Nothing came in from: Spare." in said[1]
    long = [t for t in setup_file.find_tracks(tmp_path) if "1003" in t.label]
    assert [(n["name"], "nothing" in n["text"]) for n in recording.check(long)[1] if n["name"] != "Ann"] == [("Spare", True)]


def test_two_tracks_with_one_name(tmp_path):
    """Ableton numbers its files, so two tracks may have the same name. In several takes nobody could tell which one goes on"""

    def put(folder, *names):
        (tmp_path / folder).mkdir()
        for k, name in enumerate(names):
            sf.write(tmp_path / folder / f"{name}00].wav", 0.1 * np.sin(np.arange(16000) / (4 + k)), 8000)
        return tmp_path / folder

    first, second = ["Vox 0001 [2030-01-06 1003", "Vox 0002 [2030-01-06 1003"], ["Vox 0003 [2030-01-06 1021", "Vox 0004 [2030-01-06 1021"]
    two, one = put("two", *first, *second), put("one", *first)
    for stops in (lambda: takes.look(two), lambda: takes.join(two, tmp_path / "joined"), lambda: takes.join(one, tmp_path / "joined", one=True)):
        with pytest.raises(SystemExit, match=r"Vox 0001 \[.* and Vox 0002 \["):
            stops()
    assert not (tmp_path / "joined").exists()
    takes.look(one)  # in a single take each gets its own name in setup.txt
    assert takes.join(one, tmp_path / "joined") is None and len(setup_file.find_tracks(one)) == 2
    fine = put("fine", "Vox 0001 [2030-01-06 1003", "Bass 0002 [2030-01-06 1003", "Vox 0004 [2030-01-06 1021", "Bass 0003 [2030-01-06 1021")
    assert sorted(p.stem for p in takes.join(fine, tmp_path / "joined", lambda _: None).glob("*.wav")) == ["Bass", "Vox"]


def test_the_evening_is_not_copied_into_the_morning(tmp_path, monkeypatch):
    """two services on one day get the same name for their folder, and a mixer with the time in its names never has the same file twice"""
    monkeypatch.setattr(one_step, "_same_drive", lambda a, b: False)

    def usb(*names):
        folder = tmp_path / f"usb {names[0]}"
        folder.mkdir()
        for name in names:
            sf.write(folder / f"{name}.wav", np.zeros((800, 4 if "multi" in name else 1)), 8000)
        return folder

    bring = lambda source: one_step.bring(source, tmp_path / "keep", "January 6", lambda _: None)
    names = lambda folder: sorted(p.name for p in folder.iterdir())
    morning, evening = usb(*(f"{w}_Ch1_Start_060130_1003" for w in ("Ann", "Ben"))), usb("Ann_Ch1_Start_060130_1800")
    home = bring(morning)
    with pytest.raises(SystemExit, match="Another recording is in .* --label"):
        bring(evening)
    assert names(home) == names(morning)
    (home / "Ben_Ch1_Start_060130_1003.wav").unlink()  # a copy that broke off goes on
    assert names(bring(morning)) == names(morning)
    for week in (usb("multi 1") / "multi 1.wav", usb("multi 2") / "multi 2.wav"):  # the folder that keeps every recording
        one_step.bring(week, tmp_path / "keep", week.stem, lambda _: None)
    assert {"multi 1.wav", "multi 2.wav"} <= set(names(tmp_path / "keep"))


def take(folder, stamp, seconds, **who):
    """one take of a mixer: every file is written in the same second and has the same size. who: how high the tone on a track is"""
    folder.mkdir(exist_ok=True)
    for name, hz in who.items():
        f = folder / f"{name}_Ch1_Start_060130_{stamp}.wav"
        sf.write(f, 0.1 * np.sin(2 * np.pi * hz * np.arange(seconds * 8000) / 8000), 8000, "PCM_24")
        os.utime(f, (1.9e9, 1.9e9))
    audio._pieces.cache_clear()  # every run is a new program


def heard(folder, *seconds):
    """{name: the tones on the joined track at these moments}"""
    top = lambda x: int(np.abs(np.fft.rfft(x)).argmax()) if np.abs(x).max() > 0.01 else 0
    return {f.stem: [top(sf.read(f)[0][t * 8000 : (t + 1) * 8000]) for t in seconds] for f in sorted(folder.glob("*.wav")) if f.stem != "mine"}


def test_files_that_changed_are_joined_again(tmp_path):
    """only the ones that changed: everybody else, and a folder from an older version, stays as it is"""
    usb, to = tmp_path / "usb", tmp_path / "joined"
    written = lambda: {p.stem: p.stat().st_mtime_ns for p in to.glob("*.wav")}
    join = lambda: takes.join(usb, to, lambda _: None)
    for stamp in ("1003", "1021"):
        take(usb, stamp, 3, Ann=440, Ben=660, Dan=1100)
    join()
    (to / "mine.wav").write_bytes(b"x")  # not from this program, so it is left alone
    was = written()
    join()
    assert written() == was and heard(to, 1, 9) == dict(Ann=[440] * 2, Ben=[660] * 2, Dan=[1100] * 2)
    for stamp in ("1003", "1021"):  # two names trade places, and one person was forgotten
        take(usb, stamp, 3, Ann=660, Ben=440, Cara=880)
    join()
    assert heard(to, 1, 9) == dict(Ann=[660] * 2, Ben=[440] * 2, Cara=[880] * 2, Dan=[1100] * 2)
    assert {who for who, at in written().items() if at == was.get(who)} == {"Dan", "mine"}
    for f in usb.glob("Dan*"):
        f.unlink()
    take(usb, "1021", 5, Ann=660, Ben=440, Cara=880)  # the last take was cut off for everyone
    join()
    assert heard(to, 1, 12) == dict(Ann=[660] * 2, Ben=[440] * 2, Cara=[880] * 2) and (to / "mine.wav").exists()

    (tmp_path / "joined.json").unlink()  # an older version joined it, and then somebody was added
    (to / "mine.wav").unlink()
    was = written()
    take(usb, "1003", 3, Dan=1100)
    join()
    assert heard(to, 1, 12)["Dan"] == [1100, 0] and {k: v for k, v in written().items() if k != "Dan"} == was


def test_a_join_that_broke_off_goes_on(tmp_path, monkeypatch):
    usb, to, replace = tmp_path / "usb", tmp_path / "joined", os.replace
    for stamp in ("1003", "1021"):
        take(usb, stamp, 3, Ann=440, Ben=660)
    takes.join(usb, to, lambda _: None)
    take(usb, "1040", 3, Ann=440, Ben=660)

    def full(a, b):
        if str(b).endswith("Ben.wav"):
            raise OSError("no more room")
        replace(a, b)

    monkeypatch.setattr(os, "replace", full)
    with pytest.raises(OSError):
        takes.join(usb, to, lambda _: None)
    monkeypatch.undo()
    was = (to / "Ann.wav").stat().st_mtime_ns
    takes.join(usb, to, lambda _: None)
    assert heard(to, 1, 9, 17) == dict(Ann=[440] * 3, Ben=[660] * 3) and (to / "Ann.wav").stat().st_mtime_ns == was


def test_names_after_files_were_renamed(tmp_path):
    """a leader may have corrected a name in setup.txt first, so files that trade names are named, and new people get a line"""
    usb, to, conf = tmp_path / "usb", tmp_path / "joined", tmp_path / "setup.txt"
    for stamp in ("1003", "1021"):
        take(usb, stamp, 12, Ann=440, Ben=660, Dan=1100, Eve=770)
    takes.join(usb, to, lambda _: None)
    assert moved.follow(conf) == []
    text = "[tracks]\n# the two were swapped\nAnn.wav = voice, Ben\nBen.wav = voice, Ann\n{}Eve.wav = melody, Eve\n\n[songs]\n0:00-0:12 One\n"
    conf.write_text(text.format(f"{setup_file.ASK}Is it?\nDan.wav = voice, Dan?\n"), encoding="utf-8")
    assert moved.follow(conf) == []
    for f in usb.glob("Dan*"):
        f.unlink()
    for stamp in ("1003", "1021"):
        take(usb, stamp, 12, Ann=660, Ben=440, Anna=880)
    take(usb, "1021", 12, Eve=775)
    last = tmp_path / "last"
    last.mkdir()
    (last / "setup.txt").write_text("[tracks]\nHanna.wav = voice, Hanna\n", encoding="utf-8")
    takes.join(usb, to, lambda _: None)
    news = "\n".join(moved.follow(conf, last))
    got = conf.read_text(encoding="utf-8")
    assert "Ann.wav is Ben, Ben.wav is Ann. Is each name still right?" in news and "made again: Eve.wav." in news and ": Dan." in news
    want = text.format("").replace("\n\n[songs]", f"\n{setup_file.ASK}Nearly the same as Hanna, a name you have already. Is it the same?\nAnna.wav = voice, Hanna?\n\n[songs]")
    assert got == want and "Dan.wav" in (tmp_path / "setup.txt.before").read_text(encoding="utf-8")
    assert "\n".join(moved.follow(conf)) == news  # until somebody was told
    moved.seen(conf)
    assert moved.follow(conf) == [] and conf.read_text(encoding="utf-8") == got


@pytest.mark.parametrize("older", [False, True])
def test_songs_move_with_their_take(tmp_path, older):
    """an earlier take comes in, then the first ones are taken away: every title stays at its own music"""
    usb, to, conf = tmp_path / "usb", tmp_path / "joined", tmp_path / "setup.txt"
    usb.mkdir()

    def put(stamp, seconds, *parts):
        for who, x in play(seconds, *parts).items():
            sf.write(usb / f"{who}_Ch1_Start_060130_{stamp}.wav", x, RATE)

    def again():
        takes.join(usb, to, lambda _: None)
        news = "\n".join(moved.follow(conf))
        moved.seen(conf)
        return news, [line for line in conf.read_text(encoding="utf-8").split("[songs]\n")[1].split("\n\n")[0].splitlines()]

    put("1010", 72, (0, 70, 0, ALL))
    put("1021", 76, (2, 74, 6, ALL))
    takes.join(usb, to, lambda _: None)
    one_step.write_setup(conf, to, None)
    assert moved.follow(conf) == []
    text = conf.read_text(encoding="utf-8")
    stop = f"{setup_file.ASK}The singing stops from 1:40 to 1:42. Are these two songs? 9:00 long. Are these two songs?"
    lines = ["0:00-1:10 In C {3}", "# Ann starts late", stop, "1:19-2:31 In F sharp"]
    conf.write_text(text.split("\n[songs]\n")[0] + "\n".join(["", "[songs]", *lines, "", "[stream]", "", ""]), encoding="utf-8")
    put("1003", 73, (0, 71, 3, ALL))  # 78 seconds with the gap
    if older:  # the folder is from a version that kept only the starts of the takes
        (tmp_path / "joined.json").unlink()
    news, got = again()
    assert got[0].startswith(f"{setup_file.ASK}New, from the take of 10:03.") and re.match("0:00-1:1[0-3] Song 1$", got[1])
    assert got[2:] == ["1:18-2:28 In C {3}", "# Ann starts late", stop.replace("1:40 to 1:42", "2:58 to 3:00"), "2:37-3:49 In F sharp"]
    assert "New takes: 10:03" in news and "songs moved" in news and again() == ("", got)

    for f in usb.glob("*_10[01]*"):  # only the last one is left
        f.unlink()
    news, got = again()
    assert got == ["# Ann starts late", stop.replace("1:40 to 1:42", "0:23 to 0:25"), "0:02-1:14 In F sharp"] and sf.info(to / "Ann.wav").frames == 76 * RATE
    assert "Takes that are gone: 10:03, 10:10" in news and "In C {3} (1:18-2:28)" in news


def test_a_second_take_after_a_single_one(tmp_path):
    """a single take isn't joined, so setup.txt has the names of its files"""
    usb, conf = tmp_path / "usb", tmp_path / "setup.txt"
    take(usb, "1003", 12, Ann=440, Ben=660, Dan=0)
    conf.write_text(
        f"[tracks]\nAnn_Ch1_Start_060130_1003.wav = voice, Anna\nBen_Ch1_Start_060130_1003.wav = bass, Ben\n{setup_file.ASK}{setup_file.NOTHING} (voice).\n"
        "Dan_Ch1_Start_060130_1003.wav = skip, Dan\n\n[songs]\n0:00-0:12 One\n", encoding="utf-8",
    )  # fmt: skip
    assert takes.join(usb, tmp_path / "joined") is None and moved.follow(conf) == []
    take(usb, "0955", 3, Ann=440, Ben=660, Dan=1100)
    to = takes.join(usb, tmp_path / "joined", lambda _: None)
    assert moved.follow(conf)
    s = setup_file.load(conf, to)
    assert [(t.label, t.role, t.name) for t in s.tracks] == [("Ann.wav", "voice", "Anna"), ("Ben.wav", "bass", "Ben"), ("Dan.wav", "voice", "Dan")]
    assert [(q.start, q.end, q.title) for q in s.songs] == [(8, 20, "One")]
    moved.seen(conf)
    take(usb, "1003", 30, Ann=440, Ben=660, Dan=0)  # it was cut off
    takes.join(usb, to, lambda _: None)
    assert any("Longer or shorter than before: 10:03." in n for n in moved.follow(conf)) and "\n0:08-0:20 One\n" in conf.read_text(encoding="utf-8")


def test_another_recording_in_the_folder_of_the_first(tmp_path):
    """nothing is changed then, and the way out that it names works"""
    usb, to, conf = tmp_path / "usb", tmp_path / "joined", tmp_path / "setup.txt"
    for stamp in ("1003", "1021"):
        take(usb, stamp, 3, Ann=440, Ben=660)
    takes.join(usb, to, lambda _: None)
    conf.write_text("[tracks]\nAnn.wav = voice, Ann\n\n[songs]\n0:00-0:11 One\n", encoding="utf-8")
    moved.follow(conf)
    state = lambda: {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in tmp_path.rglob("*") if p.is_file() and usb not in p.parents}
    was = state()
    for stamps, up in ((("1800", "1821"), 0), (("1003", "1021"), 5), ((), 0)):  # other times, a mixer whose clock stands still, no times
        shutil.rmtree(usb)
        for stamp in stamps:
            take(usb, stamp, 3, Ann=440 + up, Ben=660 + up)
        if not stamps:
            usb.mkdir()
            sf.write(usb / "Ann.wav", np.zeros(8000), 8000)
        with pytest.raises(SystemExit, match="Another recording is in"):
            takes.join(usb, to)
        assert state() == was
    shutil.rmtree(usb)
    for stamp in ("1003", "1021"):
        take(usb, stamp, 3, Ann=445, Ben=665)
    shutil.rmtree(to), (tmp_path / "joined.json").unlink()
    assert heard(takes.join(usb, to, lambda _: None), 1) == dict(Ann=[445], Ben=[665]) and moved.follow(conf) == []


@pytest.mark.parametrize("program", ["analyze", "new_service"])
def test_it_stops_once_after_a_change(tmp_path, monkeypatch, capsys, program):
    """also when the service was finished already: the person looks at setup.txt, and the next run goes on"""
    import analyze
    import new_service

    from trackcheck import check

    usb, report, went_on = tmp_path / "usb", tmp_path / "usb report", []
    conf = report / "setup.txt"
    for stamp in ("1003", "1021"):
        take(usb, stamp, 12, Ann=440, Ben=660)
    report.mkdir()

    class Checked(Exception):
        pass

    def goes_on(*_):
        went_on.append(1)
        raise Checked

    monkeypatch.setattr(check, "analyze", goes_on)
    monkeypatch.setattr(new_service, "run", goes_on)
    monkeypatch.setattr(sys, "stdin", open(os.devnull))
    main = dict(analyze=analyze, new_service=new_service)[program].main

    def start(*more):
        """does it go on with the check?"""
        monkeypatch.setattr(sys, "argv", [program, str(usb), *(more if program == "new_service" else ())])
        before = len(went_on)
        try:
            main()
        except Checked:
            pass
        return len(went_on) > before

    assert not start("--yes") and conf.exists()
    assert start("--yes")
    (report / "results.json").write_text("{}", encoding="utf-8")
    assert start()
    for stamp in ("1003", "1021"):
        take(usb, stamp, 12, Cara=880)
    capsys.readouterr()
    assert not start("--yes")
    said = capsys.readouterr().out
    assert "changed since setup.txt was written" in said and "New, with a line of their own: Cara.wav." in said and str(conf) in said
    assert start("--yes") and "changed since" not in capsys.readouterr().out


def quiet_files(folder, *names, channels=1, loud=0.1):
    folder.mkdir(parents=True, exist_ok=True)
    for n in names:
        sf.write(folder / n, np.full((48000, channels), loud), 48000)
    return folder


def test_a_file_name_that_begins_with_a_number_sign(tmp_path):
    """it is a track, not a comment. A line that somebody switched off with # stays a comment"""
    usb, conf = quiet_files(tmp_path / "usb", "#1 Anna.wav", "#2 Ben.wav", "#4.wav", "Bass.wav"), tmp_path / "setup.txt"
    setup_file.write(conf, setup_file.Setup(setup_file.find_tracks(usb), [setup_file.Song(0, 30, "One")]))
    got = lambda: [(t.label, t.role, t.name) for t in setup_file.load(conf, usb).tracks]
    assert got() == [("#1 Anna.wav", "voice", "Anna"), ("#2 Ben.wav", "voice", "Ben"), ("#4.wav", "voice", "#4"), ("Bass.wav", "bass", "Bass")]
    text = conf.read_text(encoding="utf-8").replace("Bass.wav ", "#Bass.wav ").replace("voice, Anna", "melody, Hanna")
    conf.write_text(text, encoding="utf-8")
    assert got() == [("#1 Anna.wav", "melody", "Hanna"), ("#2 Ben.wav", "voice", "Ben"), ("#4.wav", "voice", "#4")]
    T = setup_file.find_tracks(usb)
    assert one_step.carry(T, one_step.remembered(conf, {t.label for t in T})) == ["Bass.wav"] and (T[0].role, T[0].name) == ("melody", "Hanna")


def test_the_new_link_of_somebody_whose_name_begins_with_a_number_sign(tmp_path):
    from trackcheck import website

    site = website.Site(tmp_path / "site")
    site.links = {"#4": 2, "Anna": 3}
    site.save()
    assert website.Site(tmp_path / "site").links == {"#4": 2, "Anna": 3}  # else the old link would work again


def test_a_number_sign_in_the_takes_of_a_mixer(tmp_path):
    """the line of such a file goes when its person is gone"""
    usb, to, conf = tmp_path / "usb", tmp_path / "joined", tmp_path / "setup.txt"
    for stamp in ("1003", "1021"):
        take(usb, stamp, 12, **{"#1 Anna": 440, "#2 Ben": 660})
    takes.join(usb, to, lambda _: None)
    conf.write_text("[tracks]\n#1 Anna.wav = voice, Anna\n#2 Ben.wav = voice, Ben\n\n[songs]\n0:00-0:12 One\n", encoding="utf-8")
    assert moved.follow(conf) == []
    for f in usb.glob("#1*"):
        f.unlink()
    takes.join(usb, to, lambda _: None)
    assert any("no sound from them now: Anna." in n for n in moved.follow(conf)) and "Anna.wav" not in conf.read_text(encoding="utf-8")


def channels(path, *tones, seconds=12):
    """one file with many channels, every one a tone of its own"""
    path.parent.mkdir(exist_ok=True)
    sf.write(path, 0.1 * np.sin(2 * np.pi * np.array(tones) * np.arange(seconds * 8000)[:, None] / 8000), 8000, "PCM_24")
    audio._pieces.cache_clear()
    return path


def test_a_folder_with_one_file_of_many_channels(tmp_path, monkeypatch):
    f = channels(tmp_path / "usb" / "Live_20300106_1003.wav", 440, 550, 660, 770)
    got = lambda source: [(t.path, t.channel, t.label, t.name) for t in setup_file.find_tracks(source)]
    assert got(f.parent) == got(f) and len(got(f)) == 4
    takes.look(f.parent)
    monkeypatch.setattr(one_step, "_same_drive", lambda a, b: False)
    said = []
    home = one_step.bring(f.parent, tmp_path / "keep", "January 6", said.append)
    assert [p.name for p in home.iterdir()] == [f.name] and sum("Copying" in s for s in said) == 1
    last, now = tmp_path / "last", channels(tmp_path / "next" / "Live_20300113_1003.wav", 440, 550, 660, 770).parent
    last.mkdir()
    (last / "setup.txt").write_text("".join(["[tracks]\n", *(f"channel {k} = voice, {n}\n" for k, n in enumerate(("Anna", "Ben", "Cara", "Dan"), 1))]))
    T = setup_file.find_tracks(now)
    assert one_step.carry(T, one_step.remembered(last / "setup.txt")) == [] and [t.name for t in T] == ["Anna", "Ben", "Cara", "Dan"]


def test_takes_of_a_file_with_many_channels(tmp_path):
    usb, to, conf = tmp_path / "usb", tmp_path / "joined", tmp_path / "setup.txt"
    channels(usb / "Live_20300106_1003.wav", 440, 550, 660)
    conf.write_text("[tracks]\nchannel 1 = voice, Anna\n\n[songs]\n0:00-0:12 One\n", encoding="utf-8")
    assert takes.join(usb, to) is None and moved.follow(conf) == []
    channels(usb / "Live_20300106_1021.wav", 440, 550, 660)
    takes.look(usb)
    with pytest.raises(SystemExit, match="Give setup.txt another name"):  # its songs may be from either one
        takes.join(usb, to)
    conf.rename(tmp_path / "setup old.txt")
    T = setup_file.find_tracks(takes.join(usb, to, lambda _: None))
    assert [(t.path.name, t.channel, t.label) for t in T] == [("Live.wav", k, f"channel {k + 1}") for k in range(3)]
    setup_file.write(conf, setup_file.Setup(T, [setup_file.Song(0, 12, "One"), setup_file.Song(17, 29, "Two")]))
    assert moved.follow(conf) == []
    was = conf.read_text(encoding="utf-8")
    channels(usb / "Live_20300106_1040.wav", 440, 550, 660)
    takes.join(usb, to, lambda _: None)
    assert any("New takes: 10:40" in n for n in moved.follow(conf))
    assert conf.read_text(encoding="utf-8").split("[songs]")[0] == was.split("[songs]")[0]  # every channel keeps its line


def test_folders_that_are_no_recording_with_separate_tracks(tmp_path):
    with pytest.raises(SystemExit, match="finished mix"):
        takes.look(quiet_files(tmp_path / "mix", "Mix_20300106_1003.wav", channels=2))
    assert [t.channel for t in setup_file.find_tracks(quiet_files(tmp_path / "one", "Anna.wav"))] == [None]
    assert len(setup_file.find_tracks(quiet_files(tmp_path / "stereo", "Anna.wav", "Piano.wav", channels=2))) == 2
    with pytest.raises(SystemExit, match="Only one such file can be read"):  # else the second hour would be more singers in the first one
        takes.look(quiet_files(tmp_path / "parts", "00000001.wav", "00000002.wav", channels=4))


def test_the_note_about_channels_without_names(tmp_path, monkeypatch, capsys):
    import analyze

    f = channels(tmp_path / "usb" / "00000001.wav", 440, 550, 660)
    monkeypatch.setattr(sys, "argv", ["analyze", str(f.parent)])
    analyze.main()
    assert "doesn't name its channels" in (tmp_path / "usb report" / "setup.txt").read_text(encoding="utf-8") and "3 tracks found" in capsys.readouterr().out


def test_one_file_on_two_lines(tmp_path):
    """else two people get the same voice, and each of them hears the other one"""
    from trackcheck import website

    usb, report = quiet_files(tmp_path / "usb", "Anna.wav", "Ben.wav"), tmp_path / "report"
    report.mkdir()
    conf, end = report / "setup.txt", "\n[songs]\n0:00-0:30 One\n"
    conf.write_text(f"[tracks]\nAnna.wav = voice, Anna\nAnna.wav = voice, Ben\n{end}", encoding="utf-8")
    with pytest.raises(SystemExit, match="line 3: Anna.wav is on line 2 already.*Anna and Ben"):
        setup_file.load(conf, usb)
    (report / "results.json").write_text(json.dumps(dict(places=[], source=str(usb))), encoding="utf-8")
    with pytest.raises(SystemExit, match="January 6.*report.*Anna.wav is on line 2"):  # the site has many services
        website.read_service(None, "January 6", report, None)
    conf.write_text(f"[tracks]\nAnna.wav = voice, Anna\nAnna.wav = skip, Ben\n{end}", encoding="utf-8")
    assert len(setup_file.load(conf, usb).tracks) == 2


def test_a_file_that_is_on_no_line(tmp_path, monkeypatch, capsys):
    import analyze

    from trackcheck import check

    usb, conf = quiet_files(tmp_path / "usb", "Anna.wav", "Ben.wav", "Cara.wav", "stream.wav"), tmp_path / "usb report" / "setup.txt"
    quiet_files(usb, "Spare.wav", loud=0.0)
    conf.parent.mkdir()
    conf.write_text("[tracks]\nAnna.wav = voice, Anna\n\n[songs]\n0:00-0:30 One\n\n[stream]\nstream.wav\n", encoding="utf-8")
    want = "not in setup.txt, so they are left out: Ben.wav, Cara.wav. "
    shown = one_step.show(conf, usb)
    assert want in shown and "stream" not in shown and "Spare" not in shown

    def stop(*_):
        raise KeyboardInterrupt

    monkeypatch.setattr(check, "analyze", stop)
    monkeypatch.setattr(sys, "argv", ["analyze", str(usb)])
    with pytest.raises(KeyboardInterrupt):
        analyze.main()
    assert want in capsys.readouterr().out
    conf.write_text(conf.read_text(encoding="utf-8").replace("\n\n[songs]", "\nBen.wav = skip, Ben\nCara.wav = voice, Cara\n\n[songs]"), encoding="utf-8")
    assert "left out" not in one_step.show(conf, usb)


@pytest.mark.parametrize("later", [False, True])
def test_somebody_who_was_not_there_last_time(tmp_path, monkeypatch, capsys, later):
    """the names of every service on the site count, and the role that was set by hand. later: their files come into the folder afterwards"""
    import new_service

    from trackcheck import website

    site = website.Site(tmp_path / "site")
    for day, lines in (("older", "Cara.wav = skip, Cara\nDan.wav = voice, Dan"), ("old", "a.wav = voice, Hanna\nb.wav = voice, Cara\nc.wav = guitar, Dan"), ("last", "Ben.wav = voice, Ben")):
        report = tmp_path / day
        report.mkdir()
        (report / "results.json").write_text("{}", encoding="utf-8")
        (report / "setup.txt").write_text(f"[tracks]\n{lines}\n\n[songs]\n0:00-0:30 One\n", encoding="utf-8")
        site.add(report)
    site.save()
    usb = tmp_path / "usb"
    monkeypatch.setattr(sys, "stdin", open(os.devnull))
    monkeypatch.setattr(sys, "argv", ["new_service", str(usb), "--site", str(site.folder), "--yes"])
    who = dict(Ben=440, Hana=660, CARA=880, Dan=550, Eve=330)
    for now in (dict(Ben=440), who) if later else (who,):
        for stamp in ("1003", "1021"):
            take(usb, stamp, 12, **now)
        assert new_service.main() == 1
    shown = capsys.readouterr().out.split("2 of 5")[-1]
    T = setup_file.load(tmp_path / "usb report" / "setup.txt", tmp_path / "usb report" / "joined", guesses=True).tracks
    assert {t.label: (t.role, t.name) for t in T} == {
        "Ben.wav": ("voice", "Ben"), "Hana.wav": ("voice", "Hanna?"), "CARA.wav": ("voice", "Cara"), "Dan.wav": ("guitar", "Dan"), "Eve.wav": ("voice", "Eve"),
    }  # fmt: skip
    assert "Nearly the same as Hanna" in shown and shown.count("new, not in the service before") == (0 if later else 1)


ONE, MAC = "Zo\u00eb", "Zoe\u0308"  # the same name, as the keyboard writes it and as the files of a Mac often have it


def test_a_name_written_in_two_ways_is_one_person(tmp_path, monkeypatch, capsys):
    import make_site

    from trackcheck import website

    def report(day, name, written):
        """a finished report; written: how results.json has the name"""
        usb, out = quiet_files(tmp_path / f"{day} tracks", f"{name}.wav", "Ben.wav"), tmp_path / day
        sf.write(usb / f"{name}.wav", 0.1 * np.sin(np.arange(30 * 8000) / 5), 8000)
        out.mkdir()
        (out / "setup.txt").write_text(f"[tracks]\n{name}.wav = voice, {written}\nBen.wav = voice, Ben\n\n[songs]\n0:00-0:30 {written}'s song\n", encoding="utf-8")
        note = dict(who=written, part="voices", song=0, a=1.0, b=2.0, len=1.0, off=0.0, target=60, state=0)
        found = dict(source=str(usb), places=[], voice_notes=[note], melody_notes=[], apart={}, songs=[dict(start=0, end=30, title=f"{written}'s song")])
        (out / "results.json").write_text(json.dumps(found), encoding="utf-8")
        return out

    def make(*args):
        """{name: (the folder of the page, the services on it)}"""
        monkeypatch.setattr(sys, "argv", ["make_site", *map(str, args), "--site", str(tmp_path / "site")])
        make_site.main()
        got = {}
        for f in (tmp_path / "site" / "upload" / "p").glob("*/index.html"):
            d = json.loads(re.search(r'id="d">(.*?)</script>', f.read_text(encoding="utf-8"), re.S)[1])
            assert d["names"][d["me"]] not in got
            got[d["names"][d["me"]]] = f.parent.name, sorted(s["label"] for s in d["data"])
        return got

    first = make(report("January", ONE, ONE), "--label", "January")
    was = first[ONE][0]
    old = website.Site(tmp_path / "site").key("person", MAC, 1)
    (tmp_path / "site" / "upload" / "p" / old).mkdir()  # an older version made a second page for the same person
    capsys.readouterr()
    got = make(report("February", MAC, MAC), "--label", "February")  # finished by the older version
    assert got == {ONE: (was, ["February", "January"])} and not (tmp_path / "site" / "upload" / "p" / old).exists()
    assert f"An old link of {ONE} stopped working" in capsys.readouterr().out
    (tmp_path / "site" / "notes.txt").write_text(f"January | {ONE}'s song | {MAC} | 0:01 | Breathe\n", encoding="utf-8")
    links = {was}
    for name in (MAC, ONE):
        got = make("--new-link", name)
        assert list(got) == [ONE] and got[ONE][0] not in links
        links.add(got[ONE][0])
    said = capsys.readouterr().out
    assert "Nobody on the site" not in said and "left out" not in said
    conf = tmp_path / "site" / "site.txt"
    conf.write_text(conf.read_text(encoding="utf-8").replace(f"{ONE} = 3", f"{MAC} = 3\n{ONE} = 2"), encoding="utf-8")
    assert website.Site(tmp_path / "site").links == {ONE: 3}


def test_a_file_name_written_in_two_ways(tmp_path):
    """setup.txt was typed, the files are from a Mac. Their path is never changed"""
    usb, conf = quiet_files(tmp_path / "usb", f"{MAC}.wav", " Ben.wav"), tmp_path / "setup.txt"
    conf.write_text(f"[tracks]\n{ONE}.wav = melody, {MAC}\n Ben.wav = voice, Ben\n\n[songs]\n0:00-0:30 One\n", encoding="utf-8")
    assert [(t.path.name, t.name) for t in setup_file.load(conf, usb).tracks] == [(f"{MAC}.wav", ONE), (" Ben.wav", "Ben")]
    for name in (ONE, MAC):
        T = setup_file.find_tracks(quiet_files(tmp_path / name, f"{name}.wav"))
        assert one_step.carry(T, one_step.remembered(conf)) == [] and [(t.role, t.name) for t in T] == [("melody", ONE)]
    takes_, to = tmp_path / "takes", tmp_path / "joined"
    for stamp in ("1003", "1021"):
        take(takes_, stamp, 12, **{MAC: 440, "Ben": 660})
    takes.join(takes_, to, lambda _: None)
    conf.write_text(conf.read_text(encoding="utf-8").replace(" Ben.wav", "Ben.wav"), encoding="utf-8")
    assert moved.follow(conf) == []
    for stamp in ("1003", "1021"):
        take(takes_, stamp, 12, Cara=880)
    takes.join(takes_, to, lambda _: None)
    assert "New, with a line of their own: Cara.wav." in moved.follow(conf)
    assert [(t.role, t.name) for t in setup_file.load(conf, to).tracks] == [("melody", ONE), ("voice", "Ben"), ("voice", "Cara")]


def test_an_answer_with_a_name_written_in_two_ways(tmp_path):
    from trackcheck import answers

    def service():
        track = dict(who="p1", sec=30, dots=[[1.0, -50, "C", 1.0, 1, 60]], held=1, marks=[[1.0, -50, "C", 1.0]])
        return [dict(label="January", songs=[dict(title="One", tracks=[track])], fair=dict(people={}))], track

    (data, track), said = service(), []
    text = "January | {} | 1 One | 0:01.0 | this mark is wrong"
    (tmp_path / "answers.txt").write_text(text.format(MAC) + "\n", encoding="utf-8")
    assert answers.paste(tmp_path, data, {ONE: "p1"}, text.format(ONE)) == 0  # it is there already
    answers.put(tmp_path, data, {ONE: "p1"}, said.append)
    answers.settle(tmp_path, track["wrong"][0]["id"], keep=False)
    data, track = service()
    answers.put(tmp_path, data, {ONE: "p1"}, said.append)
    assert said == [] and [w["state"] for w in track["wrong"]] == ["agree"]


def finished(report, source, tracks, lines, **more):
    """a finished report of one song without any notes. tracks: the people who were checked"""
    report.mkdir(exist_ok=True)
    (report / "setup.txt").write_text("\n".join(["[tracks]", *lines, "", "[songs]", "0:00-0:12 One", ""]), encoding="utf-8")
    found = dict(source=str(source), tracks=tracks, places=[], voice_notes=[], melody_notes=[], apart={}, songs=[dict(start=0, end=12, title="One")])
    (report / "results.json").write_text(json.dumps(dict(found, **more)), encoding="utf-8")
    return report


def site_of(folder, *reports):
    """builds the site: {service: {who: their track in its one song}}"""
    from trackcheck import website

    site = website.Site(folder)
    site.services = [(r.name, r) for r in reports]
    site.save()
    for d in ("upload/a", "upload/c", "cache"):
        (folder / d).mkdir(parents=True, exist_ok=True)
    return {r.name: {t["who"]: t for t in website.read_service(site, r.name, r, lambda _: None)[0]["songs"][0]["tracks"]} for r in reports}


def tones(folder, *names):
    for k, name in enumerate(names):
        channels(folder / name, 440 + 110 * k)
    return folder


def test_a_report_with_other_people_than_the_ones_who_were_checked(tmp_path):
    """practice pages go by the place in the list of people, so nobody may come into it, leave it or trade places after the check"""
    usb = tones(tmp_path / "usb", "#1 Anna.wav", "Cara.wav", "Piano.wav")
    both = ["Cara.wav = voice, Cara", "Piano.wav = keys, Piano"]
    report = finished(tmp_path / "January", usb, ["Cara", "Piano"], ["#1 Anna.wav = voice, #1 Anna", *both])  # an older version took #1 for a comment
    (report / "practice").mkdir()
    (report / "practice" / "1-1.html").write_text("Cara sings", encoding="utf-8")
    with pytest.raises(SystemExit, match='setup.txt of "January" are not the ones that were checked'):
        site_of(tmp_path / "site", report)
    finished(report, usb, ["Cara", "Piano"], ["Cara.wav = voice, Piano", "Piano.wav = voice, Cara"])
    with pytest.raises(SystemExit, match="not the ones that were checked"):
        site_of(tmp_path / "site", report)
    finished(report, usb, ["Cara", "Piano"], both)
    os.utime(report / "practice" / "1-1.html")
    got = site_of(tmp_path / "site", report)["January"]
    assert sorted(got) == ["Cara", "Piano", "everyone"] and "practice" in got["Cara"] and "practice" not in got["Piano"]


def test_files_that_were_joined_again_and_not_checked_yet(tmp_path, monkeypatch):
    """until analyze.py is through, the site would cut the new sound under the old names and marks"""
    import analyze
    import make_practice

    from trackcheck import check, intune
    from trackcheck import report as pages

    usb, report = tmp_path / "usb", tmp_path / "usb report"
    for stamp in ("1003", "1021"):
        take(usb, stamp, 12, Ann=440, Ben=660)
    to = takes.join(usb, report / "joined", lambda _: None)
    finished(report, to, ["Ben", "Ann"], ["Ann.wav = voice, Ben", "Ben.wav = voice, Ann"])  # somebody corrected the names first
    moved.follow(report / "setup.txt")
    takes.join(usb, to)
    got = lambda: sorted(site_of(tmp_path / "site", report)["usb report"])
    assert got() == ["Ann", "Ben", "everyone"]
    for stamp in ("1003", "1021"):  # and then the files
        take(usb, stamp, 12, Ann=660, Ben=440)

    def analyzed(works=True):
        monkeypatch.setattr(sys, "argv", ["analyze", str(usb)])
        monkeypatch.setattr(check, "analyze", (lambda setup, *_: (check.Sources(setup), [], [], None)) if works else (lambda *_: 1 / 0))
        analyze.main()

    monkeypatch.setattr(check, "judge", lambda *_: dict(tuning=0.0, tuned_by="keys"))
    monkeypatch.setattr(check, "mix_levels", lambda *_: [])
    monkeypatch.setattr(intune, "clips", lambda *_: None)
    monkeypatch.setattr(pages, "write_all", lambda *_: [])
    for step in (lambda: takes.join(usb, to, lambda _: None), analyzed, lambda: analyzed(works=False)):
        try:
            step()  # it is joined, it asks about the names, and the check breaks off
        except ZeroDivisionError:
            pass
        with pytest.raises(SystemExit, match='"usb report" .* were changed after the check. Run analyze.py again'):
            got()
        monkeypatch.setattr(sys, "argv", ["make_practice", str(report)])
        with pytest.raises(SystemExit, match="changed after the check"):
            make_practice.main()
    analyzed()
    assert got() == ["Ann", "Ben", "everyone"]


def test_a_broken_file_that_nobody_uses(tmp_path):
    """it stops neither the site nor the next check. On no line at all it is named like every other file"""
    usb = tones(tmp_path / "usb", "Anna.wav", "Ben.wav")
    (usb / "Click.wav").write_bytes(b"")
    both = ["Anna.wav = voice, Anna", "Ben.wav = voice, Ben"]
    report = finished(tmp_path / "January", usb, ["Anna", "Ben"], [*both, "Click.wav = skip, Click"])
    assert sorted(site_of(tmp_path / "site", report)["January"]) == ["Anna", "Ben", "everyone"]
    assert "left out" not in one_step.show(report / "setup.txt", usb)
    finished(report, usb, ["Anna", "Ben"], both)
    assert "so it is left out: Click.wav." in one_step.show(report / "setup.txt", usb)


def test_an_old_report_of_a_folder_that_stops_today(tmp_path):
    """one old service can't block the whole site. A new recording of that kind still stops"""
    mix, many, rooms = tmp_path / "mix", tmp_path / "many", tones(tmp_path / "rooms", "Anna.wav")
    channels(mix / "Anna.wav", 440, 550)
    channels(many / "00000001.wav", 440, 550, 660)
    for name in ("Room.wav", "Surround mix.wav"):
        channels(rooms / name, 440, 550, 660)
    skipped = ["Anna.wav = voice, Anna", "Room.wav = skip, Room", "Surround mix.wav = skip, Surround mix"]
    reports = [
        finished(tmp_path / "January", mix, ["Anna"], ["Anna.wav = voice, Anna"]),
        finished(tmp_path / "February", many, ["Band"], ["00000001.wav = voice, Band"]),
        finished(tmp_path / "March", rooms, ["Anna"], skipped),
        finished(tmp_path / "April", many, ["Anna"], ["channel 2 = voice, Anna"]),
    ]
    got = site_of(tmp_path / "site", *reports)
    assert {k: sorted(v) for k, v in got.items()} == dict(
        January=["Anna", "everyone"], February=["Band", "everyone"], March=["Anna", "everyone"], April=["Anna", "everyone"]
    )
    for report, source in zip(reports, (mix, many, rooms, many)):  # analyze.py can run on it again too
        assert "left out" not in one_step.show(report / "setup.txt", source)
    for source, why in ((mix, "finished mix"), (rooms, "Only one such file can be read")):
        with pytest.raises(SystemExit, match=why):
            takes.look(source)
        with pytest.raises(SystemExit, match=why):
            one_step.write_setup(tmp_path / "new" / "setup.txt", source, None)
    assert [t.label for t in setup_file.find_tracks(many)] == ["channel 1", "channel 2", "channel 3"]


def test_files_that_were_missing_for_one_run(tmp_path):
    """the titles and names that somebody wrote come back with them, and no older copy of setup.txt is ever written over"""
    usb, to, conf = tmp_path / "usb", tmp_path / "joined", tmp_path / "setup.txt"
    for stamp in ("1003", "1021"):
        take(usb, stamp, 12, Ann=440, Ben=660)
    takes.join(usb, to, lambda _: None)
    ask = f"{setup_file.ASK}The singing stops from {{}} to {{}}. Are these two songs?"
    lines = ["[tracks]", "Ann.wav = melody, Anna M", "Ben.wav = voice, Ben", "", "[songs]", "0:00-0:12 One"]
    conf.write_text("\n".join([*lines, ask.format("0:20", "0:22"), "0:17-0:29 Second title {3}", ""]), encoding="utf-8")
    assert moved.follow(conf) == []
    copies = {}

    def again(*away, **more):
        """one run without some files. Returns what it says and the lines of setup.txt"""
        for name in away:
            for f in usb.glob(name):
                f.rename(tmp_path / f.name)
        for stamp, seconds in more.items():
            take(usb, stamp[1:], seconds, Ann=440, Ben=660)
        takes.join(usb, to, lambda _: None)
        news = "\n".join(moved.follow(conf))
        moved.seen(conf)
        for f, text in copies.items():
            assert f.read_text(encoding="utf-8") == text
        copies.update({f: f.read_text(encoding="utf-8") for f in tmp_path.glob("setup.txt.before*")})
        return news, conf.read_text(encoding="utf-8").strip().splitlines()

    news, got = again("*_1021*")
    assert got == lines and "kept as setup.txt.before." in news
    for f in tmp_path.glob("*_1021.wav"):
        f.rename(usb / f.name)
    news, got = again(_0955=3)  # and one that is earlier, so that everything is 8 seconds later
    assert [x for x in got if "0955" not in x and "09:55" not in x][5:] == ["0:08-0:20 One", ask.format("0:28", "0:30"), "0:25-0:37 Second title {3}"], got
    assert "titles from then: 10:21." in news and "kept as setup.txt.before 2." in news
    news, got = again("Ann*")
    assert "Anna M" not in "\n".join(got) and "kept as setup.txt.before 3." in news
    for f in tmp_path.glob("Ann*.wav"):
        f.rename(usb / f.name)
    news, got = again()
    assert "Ann.wav = melody, Anna M" in got and "kept as setup.txt.before 4." in news and len(copies) == 4


def analyzed(usb, tracks, songs, monkeypatch):
    """runs analyze.py with this setup.txt until the notes would be read. Returns what it was going to check"""
    import analyze

    from trackcheck import check

    conf, got = usb.with_name(f"{usb.name} report") / "setup.txt", []
    conf.parent.mkdir(exist_ok=True)
    conf.write_text("\n".join(["[tracks]", *tracks, "", "[songs]", *songs, ""]), encoding="utf-8")

    def stop(setup, *_):
        got.append(setup)
        raise KeyboardInterrupt

    with monkeypatch.context() as m:
        m.setattr(check, "analyze", stop)
        m.setattr(sys, "argv", ["analyze", str(usb)])
        with pytest.raises(KeyboardInterrupt):
            analyze.main()
    return got[0]


def test_a_skipped_track_is_never_opened(tmp_path, monkeypatch):
    """analyze.py itself says to give a broken file the role skip. And a longer one that is skipped doesn't make the recording longer"""
    import analyze

    usb = tones(tmp_path / "usb", "Anna.wav")
    (usb / "Spare.wav").write_bytes(b"")
    channels(usb / "Click.wav", 440, seconds=40)
    tracks = ["Anna.wav = voice, Anna", "Spare.wav = skip, Spare", "Click.wav = skip, Click"]
    assert [t.role for t in analyzed(usb, tracks, ["0:00-0:12 One"], monkeypatch).tracks] == ["voice", "skip", "skip"]
    with pytest.raises(SystemExit, match="line 7: this song starts at 0:20, but the recording ends at 0:12"):
        analyzed(usb, tracks, ["0:20-0:40 One"], monkeypatch)
    conf = tmp_path / "usb report" / "setup.txt"
    conf.write_text(conf.read_text(encoding="utf-8").replace("voice", "skip"), encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["analyze", str(usb)])
    with pytest.raises(SystemExit, match="every track is set to skip"):
        analyze.main()


def test_a_broken_file_in_a_new_recording(tmp_path, monkeypatch, capsys):
    """it is named in one sentence. The one minute check still looks at the others"""
    import analyze

    usb, want = tones(tmp_path / "usb", "Anna.wav", "Ben.wav"), "Cara.wav can't be read, because it is empty or broken. Copy it again"
    (usb / "Cara.wav").write_bytes(b"")
    (usb / "Dan.wav").write_bytes(b"\0" * 5000)
    monkeypatch.setattr(sys, "argv", ["analyze", str(usb)])
    for start in (analyze.main, lambda: takes.look(usb), lambda: setup_file.find_tracks(usb / "Cara.wav")):
        with pytest.raises(SystemExit, match=want):
            start()
    assert not (tmp_path / "usb report" / "setup.txt").exists()
    (usb / "Ben.wav").write_bytes((usb / "Anna.wav").read_bytes())
    old = tones(tmp_path / "old", "Ben.wav", "Cara.wav", "Eve.wav")
    (old / "Eve.wav").write_bytes(b"")
    r = subprocess.run([sys.executable, str(ROOT / "check_recording.py"), str(usb), "--last", str(old)], capture_output=True, text=True, encoding="utf-8")
    now = r.stdout.partition("Look at this:")[::2]
    assert r.returncode == 1 and f"Cara: {want}" in now[0] and "Dan: Dan.wav can't" in now[0] and "Ben: is the same sound as Anna" in now[0], r
    assert "Eve: was there last time" in now[1] and "Cara" not in now[1]


def test_a_broken_file_in_one_of_several_takes(tmp_path):
    """a recorder that lost its power leaves one. It is named before anything is copied or joined"""
    usb, to = tmp_path / "usb", tmp_path / "report" / "joined"
    for stamp in ("1003", "1021"):
        take(usb, stamp, 12, Anna=440, Ben=660)
    bad = usb / "Ben_Ch1_Start_060130_1021.wav"
    bad.write_bytes(b"")
    for start in (lambda: takes.look(usb), lambda: takes.join(usb, to, lambda _: None)):
        with pytest.raises(SystemExit, match=f"^{bad.name} can't be read, because it is empty or broken. Copy it again"):
            start()
    assert not to.exists()
    bad.unlink()
    assert takes.join(usb, to, lambda _: None) == to


def test_a_file_from_a_phone_is_not_called_broken(tmp_path):
    """the advice was to copy it again"""
    for name, want in (("service.m4a", "service.m4a is not wav, aif or flac. This check needs one track per"), ("tracks.zip", "not wav"), ("band.wav", "empty or broken")):
        (tmp_path / name).write_bytes(b"some bytes" * 100)
        with pytest.raises(SystemExit, match=want):
            setup_file.find_tracks(tmp_path / name)


def test_a_broken_click_in_a_new_recording(tmp_path, monkeypatch, capsys):
    """nobody opens it, so it stops nothing, until somebody gives it a role"""
    import analyze

    usb, conf = tones(tmp_path / "usb", "Anna.wav", "Ben.wav"), tmp_path / "usb report" / "setup.txt"
    (usb / "Click.wav").write_bytes(b"")
    monkeypatch.setattr(sys, "argv", ["analyze", str(usb)])
    takes.look(usb)
    analyze.main()
    assert "Click.wav = skip, Click" in conf.read_text(encoding="utf-8") and "can't be read" not in capsys.readouterr().out
    conf.write_text(conf.read_text(encoding="utf-8").replace("= skip", "= voice"), encoding="utf-8")
    for start in (analyze.main, lambda: one_step.write_setup(tmp_path / "next" / "setup.txt", usb, conf.parent)):
        with pytest.raises(SystemExit, match="^Click.wav can't be read"):
            start()


def test_two_songs_that_overlap(tmp_path, monkeypatch):
    """a forgotten or wrong end would count every note in between twice. A few seconds are fine, and so is any order in the file"""
    usb, anna = tmp_path / "usb", ["Anna.wav = voice, Anna"]
    channels(usb / "Anna.wav", 440, seconds=150)
    for good in (["0:00-1:15 One", "1:11-2:23 Two"], ["1:11-2:23 Two", "0:00-1:21 One"]):
        assert [s.title for s in analyzed(usb, anna, good, monkeypatch).songs] == [line.split()[1] for line in good]  # the order of the file stays
    for bad, want in (
        (["0:00-2:23 One", "1:11-2:23 Two"], "line 6: this song starts at 1:11, but the one on line 5 ends at 2:23"),
        (["1:11-2:23 Two", "0:00-1:22 One"], "line 5: this song starts at 1:11, but the one on line 6 ends at 1:22"),
        (["0:05-0:20 One", "1:11-2:23 Two", "0:00-2:23 All"], "line 5: this song starts at 0:05, but the one on line 7 ends at 2:23"),
        (["0:00-1:40 One", "1:31-1:45 Two", "1:34-2:20 Three"], "line 7: this song starts at 1:34, but the one on line 6 ends at 1:45"),
    ):
        with pytest.raises(SystemExit, match=want):
            analyzed(usb, anna, bad, monkeypatch)


def test_a_slip_in_a_line_of_setup_txt(tmp_path, monkeypatch, capsys):
    """the line is named, and new_service.py asks again. Nothing is guessed"""
    import analyze

    usb, conf = quiet_files(tmp_path / "usb", "Anna.wav"), tmp_path / "setup.txt"
    good = ["Anna.wav = voice, Anna", "0:02-1:12 Grace"]
    song = "line 5: write a song like this: 2:40-6:10 Title"
    for track, line, want in (
        *((good[0], f"{times} Grace", song) for times in ("0:02-1:12:", "0::02-1:12", "1.02.30-1.05.10")),
        *((t, good[1], "line 2: write it as: 01 Maria.wav = voice, Maria, with a space on both") for t in ("Anna.wav=voice, Anna", "Anna.wav: voice, Anna")),
    ):
        conf.write_text(f"[tracks]\n{track}\n\n[songs]\n{line}\n", encoding="utf-8")
        with pytest.raises(SystemExit, match=want):
            setup_file.load(conf, usb)
        said, enter = [], iter([lambda: None, lambda: conf.write_text("\n".join(["[tracks]", good[0], "[songs]", good[1]]), encoding="utf-8")])
        one_step.ask(conf, usb, lambda _: next(enter)(), said.append)
        assert sum("Fix that line" in s for s in said) == 1 and "0:02-1:12  Grace" in said[-1]
    monkeypatch.setattr(sys, "argv", ["analyze", str(usb), "--at", "50s"])
    with pytest.raises(SystemExit):
        analyze.main()
    assert "--at needs a time in the recording, such as 12:40" in capsys.readouterr().err


def test_a_slip_in_a_time_when_a_take_goes(tmp_path):
    usb, to, conf = tmp_path / "usb", tmp_path / "joined", tmp_path / "setup.txt"
    for stamp in ("1003", "1021"):
        take(usb, stamp, 12, Ann=440, Ben=660)
    takes.join(usb, to, lambda _: None)
    conf.write_text("[tracks]\nAnn.wav = voice, Ann\nBen.wav = voice, Ben\n\n[songs]\n0:00-0:12: One\n0:17-0:29 Two\n", encoding="utf-8")
    assert moved.follow(conf) == []
    for f in usb.glob("*_1021*"):
        f.unlink()
    takes.join(usb, to, lambda _: None)
    assert any("out of the list: Two" in n for n in moved.follow(conf))
    assert conf.read_text(encoding="utf-8").splitlines()[4:] == ["[songs]", "0:00-0:12: One"]


def test_a_song_with_a_slip_is_not_said_to_have_moved(tmp_path):
    usb, to, conf = tmp_path / "usb", tmp_path / "joined", tmp_path / "setup.txt"
    for stamp, seconds in (("1003", 12), ("1021", 30)):
        take(usb, stamp, seconds, Ann=440, Ben=660)
    takes.join(usb, to, lambda _: None)
    lines = ["# Ann starts late", "0:00-0:12 One", "0:17-0:30: Two", "0:32-0:47 Three"]
    conf.write_text("\n".join(["[tracks]", "Ann.wav = voice, Ann", "Ben.wav = voice, Ben", "", "[songs]", *lines, ""]), encoding="utf-8")
    assert moved.follow(conf) == []

    def again():
        takes.join(usb, to, lambda _: None)
        news = "\n".join(moved.follow(conf))
        moved.seen(conf)
        return news

    take(usb, "1040", 12, Ann=440, Ben=660)  # behind the others, so every time is still right
    assert "New takes: 10:40" in (news := again()) and "ot moved" not in news
    for f in usb.glob("*_1003*"):
        f.unlink()
    news = again()
    assert "The other songs moved" in news and "Not moved, because the times can't be read: 0:17-0:30: Two. They are still the times from before" in news
    assert conf.read_text(encoding="utf-8").split("[songs]\n")[1].splitlines()[:3] == [lines[0], lines[2], "0:15-0:30 Three"]


CYRILLIC = "\u0410\u043d\u043d\u0430"


def test_a_file_from_an_old_editor(tmp_path):
    """UTF-16 says what it is and is read. Everything else is named, never guessed, and new_service.py asks again"""
    usb, conf = quiet_files(tmp_path / "usb", "1.wav"), tmp_path / "setup.txt"
    text = f"[tracks]\r\n1.wav = voice, {CYRILLIC}\r\n\r\n[songs]\r\n0:00-0:30 One\r\n"
    for kind in ("utf-16", "utf-16-be", "utf-8", "utf-8-sig"):
        conf.write_bytes(b"\xfe\xff" * (kind == "utf-16-be") + text.encode(kind))
        assert setup_file.load(conf, usb).tracks[0].name == CYRILLIC and one_step.remembered(conf) == {"1.wav": ("voice", CYRILLIC)}
    conf.write_bytes(text.encode("cp1251"))
    said, enter = [], iter([lambda: None, lambda: conf.write_bytes(text.encode("utf-16"))])
    one_step.ask(conf, usb, lambda _: next(enter)(), said.append)
    assert [s for s in said if "encoding to UTF-8" in s and str(conf) in s] and CYRILLIC in said[-1]


@pytest.mark.parametrize("kind", ["utf-16", "cp1251"])
def test_every_file_that_is_written_by_hand(tmp_path, monkeypatch, kind):
    """none of them ends in an error of Python"""
    from trackcheck import answers, leader_notes, website

    site, line = website.Site(tmp_path / "site"), f"January | {CYRILLIC} | One"
    site.save()
    (site.folder / "notes.txt").write_bytes(line.encode(kind))
    (site.folder / "answers.txt").write_bytes(line.encode(kind))
    usb, to, conf = tmp_path / "usb", tmp_path / "joined", tmp_path / "setup.txt"
    for stamp in ("1003", "1021"):
        take(usb, stamp, 12, Ann=440, Ben=660)
    takes.join(usb, to, lambda _: None)
    conf.write_text("[tracks]\nAnn.wav = voice, Ann\nBen.wav = voice, Ben\n\n[songs]\n0:00-0:12 One\n", encoding="utf-8")
    moved.follow(conf)
    for f in usb.glob("*_1021*"):
        f.unlink()
    takes.join(usb, to, lambda _: None)
    conf.write_bytes(conf.read_text(encoding="utf-8").replace("One", CYRILLIC).encode(kind))
    site.conf.write_bytes(site.conf.read_text(encoding="utf-8").replace("Our recordings", CYRILLIC).encode(kind))
    track = setup_file.Track(to / "Ann.wav", None, "voice", "Ann?", "Ann.wav")
    jobs = dict(
        notes=lambda: leader_notes._lines(site.folder),
        answers=lambda: answers._read(site.folder),
        rewrite=lambda: website.rewrite(site, lambda line, key, move: line),
        site=lambda: website.Site(site.folder),
        parts=lambda: one_step.part_songs(conf, None),
        moved=lambda: moved.follow(conf),
        answer=lambda: one_step.answer(conf, track, True),
    )

    def end(job):
        try:
            job()
            return "read"
        except (SystemExit, UnicodeDecodeError) as e:
            return "named" if "encoding to UTF-8" in str(e) else "error"

    assert {name: end(job) for name, job in jobs.items()} == dict.fromkeys(jobs, "read" if kind == "utf-16" else "named")
    if kind == "utf-16":
        assert leader_notes._lines(site.folder) == [line] and website.Site(site.folder).title == CYRILLIC and CYRILLIC in conf.read_text(encoding="utf-8")


def test_the_day_and_time_in_a_file_name(tmp_path):
    """they are not part of anybody's name, so the names from last week are found again"""
    same = {"Anna_Ch8_Start_060130_1003": "Anna", "1-Anna 0001 [2024-01-07 100312]": "Anna", "Vox 1": "Vox 1", "240107_1003": "1003", "-240107_1003": "1003"}
    new = {"01-Anna-240107_1003": "Anna", "Anna_240107_100312": "Anna", "Anna-20240107-1003": "Anna", "02-Vox 2-240107_1003": "Vox 2", "01-240107_1003": "01"}
    assert {stem: setup_file.pretty(stem) for stem in {**same, **new}} == {**same, **new}
    week = lambda stamp: quiet_files(tmp_path / stamp, *(f"{i:02d}-{who}-{stamp}.wav" for i, who in enumerate(("Anna", "Vox 2", "Bass"), 1)))
    conf = tmp_path / "setup.txt"
    conf.write_text("[tracks]\n01-Anna-240107_1003.wav = voice, Hanna\n02-Vox 2-240107_1003.wav = voice, Ben\n03-Bass-240107_1003.wav = bass, Dan\n", encoding="utf-8")
    T = setup_file.find_tracks(week("240114_1031"))
    assert one_step.carry(T, one_step.remembered(conf)) == []
    assert [(t.role, t.name, t.ask) for t in T] == [("voice", "Hanna", ""), ("voice", "Ben", ""), ("bass", "Dan", "")]


def test_two_names_that_differ_only_in_capitals(tmp_path):
    """on a Mac and on Windows the second file would be written over the first"""
    usb = tmp_path / "usb"
    for stamp in ("1003", "1021"):
        quiet_files(usb, *(f"{who}_Start_060130_{stamp}.wav" for who in ("Bass_Ch6", "bass_Ch2", "Anna_Ch3")))
    assert sorted(takes.plan(usb)) == ["Anna", "Bass_Ch6", "bass_Ch2"]
    live = quiet_files(tmp_path / "live", "Anna 0008 [2024-01-07 100312].wav", "anna 0003 [2024-01-07 100312].wav")
    assert set(takes.plan(live)) == {"Anna", "anna"}  # one take is not joined, so nothing is written over
    for one in (True, False):
        a, b = r"Anna 0008 .*\.wav", r"anna 0003 .*\.wav"  # Windows lists files in another order
        with pytest.raises(SystemExit, match=rf"Two tracks are called (Anna and anna: {a} and {b}|anna and Anna: {b} and {a})\. They can't be told apart"):
            takes.plan(live, one=one)
        quiet_files(live, "Anna 0009 [2024-01-07 102112].wav")


def test_files_that_come_back_with_their_names_traded(tmp_path):
    """the names from before come back with them, and somebody has to look whether they are still right"""
    usb, to, conf = tmp_path / "usb", tmp_path / "joined", tmp_path / "setup.txt"

    def news(**who):
        shutil.rmtree(usb, ignore_errors=True)
        for stamp in ("1003", "1021"):
            take(usb, stamp, 3, Dan=550, **who)
        takes.join(usb, to, lambda _: None)
        told = moved.follow(conf)
        moved.seen(conf)
        return told

    news(Anna=440, Ben=660)
    conf.write_text("[tracks]\nAnna.wav = voice, Ben\nBen.wav = voice, Anna\nDan.wav = voice, Dan\n\n[songs]\n0:00-0:11 One\n", encoding="utf-8")
    news(Anna=440, Ben=660)
    assert not any("there before" in n for n in news())
    want = "They were there before, so they have the names from then: Anna.wav is Ben, Ben.wav is Anna. Is each name still right?"
    assert want in news(Anna=660, Ben=440)
    assert not any("there before" in n for n in news(Anna=660, Ben=440, Cara=330))  # she is new


def test_an_instrument_that_plays_when_the_recorder_starts(tmp_path):
    """a long intro, or soft music under a prayer? The sound can't say it, so the start stays and it is a question. An ordinary intro is none"""
    late = lambda song: re.findall(r"singing start at ([\d:]+)\. Does the song start later\?", song.ask)
    for seconds, want in ((40, ["0:38"]), (20, [])):
        got = find(tmp_path, seconds + 70, (0, seconds, 0, ["Piano"]), (seconds, seconds + 70, 0, ALL))
        assert near([(s.start, s.end) for s in got], [(0, seconds + 70)], 2) and late(got[0]) == want, got
    sound = play(190, (0, 70, 0, ALL), (76, 116, 0, ["Piano"]), (116, 190, 6, ALL))
    for k, y in sound.items():
        y[70 * RATE : 76 * RATE] = 0  # the recorder was stopped
        sf.write(tmp_path / f"{k}.wav", y, RATE)
    got = songs.find(setup_file.find_tracks(tmp_path))
    assert near([(s.start, s.end) for s in got], [(0, 70), (76, 190)], 2) and [late(s) for s in got] == [[], ["1:54"]], got
    got = find(tmp_path, 120, (6, 46, 0, ["Piano"]), (46, 120, 0, ALL))  # it began while the recorder was on: that is an intro
    assert near([(s.start, s.end) for s in got], [(6, 120)], 2) and not got[0].ask, got


def test_a_drive_that_cannot_be_written(tmp_path, monkeypatch):
    """the sentence names both ways out, and --out works"""
    import analyze

    usb = tones(tmp_path / "usb", "Anna.wav")
    (tmp_path / "usb report").write_text("in the way", encoding="utf-8")  # a locked folder would not stop the tests of an administrator
    monkeypatch.setattr(sys, "argv", ["analyze", str(usb)])
    with pytest.raises(SystemExit, match='(?s)usb report\nCopy the tracks to this computer.* --out "FOLDER", every time'):
        analyze.main()
    monkeypatch.setattr(sys, "argv", ["analyze", str(usb), "--out", str(tmp_path / "here")])
    analyze.main()
    assert (tmp_path / "here" / "setup.txt").is_file()


def test_a_half_written_file_of_a_run_that_broke_off(tmp_path, monkeypatch):
    """running the same command again makes it again. A whole one still says that this is another recording"""
    from trackcheck import check

    usb, line = tones(tmp_path / "usb", "Anna.wav"), ["Anna.wav = voice, Anna"]
    report = finished(tmp_path / "usb report", usb, ["Anna"], line, sources=[dict(label="Anna.wav", fingerprint="another")])
    with pytest.raises(SystemExit, match="Another recording is in"):
        analyzed(usb, line, ["0:00-0:12 One"], monkeypatch)
    whole = (report / "results.json").read_bytes()
    for half in (b"", whole[: len(whole) // 2]):
        (report / "results.json").write_bytes(half)
        assert len(analyzed(usb, line, ["0:00-0:12 One"], monkeypatch).tracks) == 1
        (tmp_path / "second.json").write_bytes(half)
        check._second_look(SimpleNamespace(voices=[], melody=[]), [], [], [], 0, tmp_path)


def test_a_disk_that_is_full_at_the_end(tmp_path, monkeypatch):
    """what was there before stays whole, and a half file never gets the name of a finished one"""
    from trackcheck import check, second
    from trackcheck import report as pages

    nobody = SimpleNamespace(voices=[], melody=[], drums=[], bass=[], keys=[], guitar=[])
    usb = tones(tmp_path / "usb", "Anna.wav")
    somebody = SimpleNamespace(voices=[setup_file.Track(usb / "Anna.wav", None, "voice", "Anna", "Anna.wav")], melody=[])
    note = lambda: dict(who="Anna", song=0, state=1, len=1.0, a=1.0, b=2.0, target=69, off=40.0, part="voice")
    results = lambda: pages.write_all(tmp_path, None, nobody, [], [], None, dict(one=1))
    look = lambda: check._second_look(somebody, [{}], [note()], [[]], 0.0, tmp_path)
    monkeypatch.setattr(second, "check", lambda new, *_: [(0, 0.0) for _ in new])
    write = Path.write_text

    def full(self, text, **more):
        write(self, text[: len(text) // 2], **more)
        raise OSError("No space left on device")

    for name, job in (("results.json", results), ("second.json", look)):
        for old in (None, "{}"):
            if old:
                (tmp_path / name).write_text(old, encoding="utf-8")
            with monkeypatch.context() as m, pytest.raises(OSError, match="No space"):
                m.setattr(Path, "write_text", full)
                job()
            assert not (tmp_path / name).exists() if old is None else (tmp_path / name).read_text(encoding="utf-8") == old
        job()
        assert len(json.loads((tmp_path / name).read_text(encoding="utf-8"))) == 1
