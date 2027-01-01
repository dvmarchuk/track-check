"""Where the songs are, the questions about them and who is on which track. Everything here is made up."""

import re

import numpy as np
import pytest
import soundfile as sf

from trackcheck import one_step, recording, setup_file, songs, takes

RATE = 24000
LATER = "An instrument plays on after this. Does the song end later?"
NOTES = dict(Piano=(0, 4, 7), Bass=(-24,), Violin=(12,), Ann=(7,), Ben=(-12,))
ALL = tuple(NOTES)
BETWEEN = ("Piano", "Violin")  # two instruments that play on: then the songs around them are one stretch of music


def find(folder, seconds, *parts, who=ALL):
    """
    the songs in a made-up recording. Every part is (start, end, half steps up, who plays), everywhere else there is only the noise of the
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
    for k, y in x.items():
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
