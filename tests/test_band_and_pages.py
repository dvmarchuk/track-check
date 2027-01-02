"""The band, the finished mix, and what the pages say about them."""

import json
import re
import shutil
import subprocess
import sys
from types import SimpleNamespace

import numpy as np
import pytest
import soundfile as sf

import analyze
import make_practice
from trackcheck import audio, check, chords, demo, levels, practice_page, parts, recording, report, rhythm, setup_file, website, website_page, words

RATE = 48000
GAINS = {"Anna": 0, "Ben": -9, "Cara": -3}  # dB in the made-up streams


def singing(seconds, seed):
    """one song: three singers on notes of a second or two, each alone on a track"""
    g, out = np.random.default_rng(seed), {}
    for who in GAINS:
        x, t = np.zeros(int(seconds * RATE)), float(g.uniform(0, 0.5))
        while t < seconds - 1:
            d = min(float(g.uniform(0.8, 2)), seconds - t)
            y = demo.sing(demo.SINGERS[who] + int(g.integers(-5, 6)), d, g, demo.VOWELS[int(g.integers(3))])
            demo.add(x, 0.08 * y / np.sqrt(np.mean(y**2)), t)
            t += d + float(g.uniform(0, 0.4))
        out[who] = x
    return out


def mixed(song):
    return sum(x * 10 ** (GAINS[who] / 20) for who, x in song.items())


def rest(seconds, seed=0):
    return np.random.default_rng(seed).normal(0, 1e-3, int(seconds * RATE))


def only_levels(args):
    """analyze_song() without the slow part"""
    src, song, _, _, stream, offset, _ = args
    a, b = song.start - check.PAD, song.end + check.PAD
    out = dict(bands=np.stack([levels.bands(x) for x in src.all(a, b)]))
    return dict(out, mix=levels.bands(audio.read(stream, a + offset, b + offset, check.R24))) if stream else out


def test_every_song_is_found_in_the_stream_on_its_own(tmp_path, monkeypatch):
    """three takes of a mixer with 5 seconds between them, and a stream that ran on all the time"""
    S = [singing(22, seed) for seed in range(3)]
    for who in GAINS:
        x = np.concatenate([np.r_[s[who], np.zeros(5 * RATE)] for s in S])
        sf.write(tmp_path / f"{who}.wav", x + rest(len(x) / RATE, len(who)), RATE, subtype="PCM_24")
    conf = tmp_path / "setup.txt"
    lines = [f"{who}.wav = voice, {who}" for who in GAINS]
    conf.write_text("\n".join(["[tracks]", *lines, "[songs]", "0:00-0:22 One", "0:27-0:49 Two", "0:54-1:16 Three"]), encoding="utf-8")
    setup = setup_file.load(conf, tmp_path)
    M = [mixed(s) for s in S]

    def look(name, *parts):
        setup.stream, said = tmp_path / name, []
        sf.write(setup.stream, np.concatenate(parts), RATE, subtype="PCM_16")
        src, songs, offs, stream = check.analyze(setup, tmp_path / "cache", 1, False, said.append)
        rows = check.mix_levels(src, songs)
        for o, row in zip(offs, rows):
            if o is not None:
                assert row[0] - row[1] == pytest.approx(9, abs=2) and row[0] - row[2] == pytest.approx(3, abs=2)
        return src, songs, offs, stream, rows, " ".join(said)

    whole = check._job
    monkeypatch.setattr(check, "_job", only_levels)
    # no two songs agree on one place
    *_, offs, _, _, said = look("long.wav", rest(7), M[0], rest(40), M[1], rest(25), M[2], rest(3))
    assert offs == pytest.approx([7, 42, 62], abs=0.1)
    assert "doesn't match" not in said and "Two: track time plus 42.0 seconds" in said
    # the same place for all: said once
    *_, offs, _, _, said = look("same.wav", rest(7), M[0], rest(5), M[1], rest(5), M[2], rest(3))
    assert offs == pytest.approx([7, 7, 7], abs=0.1) and "Track time plus 7.0 seconds is stream time." in said
    monkeypatch.setattr(check, "_job", whole)
    # the first song is not in the stream at all
    src, songs, offs, stream, rows, said = look("late.wav", rest(7), M[1], rest(5), M[2], rest(3))
    assert offs[0] is None and offs[1:] == pytest.approx([-20, -20], abs=0.1)
    assert np.isnan(rows[0]).all() and "One: not found in the stream" in said
    found = check.judge(setup, src, songs)
    found["levels"] = rows
    assert report.write_all(tmp_path, setup, src, songs, offs, stream, found) == ["singers.html"]
    page = report.Page(setup, src, songs, offs, stream, found)
    assert page.stream_button(0, 5, 9) == "" and "Play the stream" in page.stream_button(1, 30, 34)
    assert page.at(0, 12) == "0:12" and page.at(1, 32) == "0:12"
    assert page.lead().endswith("Not found in the stream: One. Times in that song are times in the recording.")
    assert "Not found" not in report.Page(setup, src, songs, [1, 1, 1], stream, found).lead()


def test_a_stream_that_holds_only_the_end_of_a_song_keeps_its_place(tmp_path):
    """the middle of the song is where its place is looked up first"""
    x, song = mixed(singing(60, 7)), setup_file.Song(0, 60, "One")
    sf.write(tmp_path / "all.wav", x, RATE, subtype="PCM_24")
    sf.write(tmp_path / "late.wav", np.r_[x[42 * RATE :], rest(5)], RATE, subtype="PCM_24")
    rough = lambda a, b: audio.read(tmp_path / "all.wav", a, b, audio.RATE)
    assert check._in_stream(rough, song, tmp_path / "late.wav", -42.0) == pytest.approx(-42, abs=0.01)


def test_a_short_song_or_half_a_song_is_found_in_the_stream(tmp_path):
    """two takes with 5 seconds between them, while the stream ran on for 30"""

    def places(one, two, cut=0, end=None):
        """where the two songs are found when the stream leaves out the first seconds and stops at a moment of the second song"""
        A, B = mixed(singing(one, 21)), mixed(singing(two, 22))
        sf.write(tmp_path / "all.wav", np.r_[A, rest(5), B, rest(5)], RATE, subtype="PCM_24")
        sf.write(tmp_path / "stream.wav", np.r_[A[cut * RATE :], rest(30), B[: end and end * RATE], rest(0 if end else 5)], RATE, subtype="PCM_24")
        rough = lambda a, b: audio.read(tmp_path / "all.wav", a, b, audio.RATE)
        songs = setup_file.Song(0, one, "One"), setup_file.Song(one + 5, one + 5 + two, "Two")
        return [check._in_stream(rough, s, tmp_path / "stream.wav", None) for s in songs]

    found = dict(only_the_end_of_one=places(45, 45, cut=24), only_the_start_of_two=places(45, 45, end=21), short=places(12, 14), last=places(14, 12, end=12))
    right = dict(only_the_end_of_one=[-24, 1], only_the_start_of_two=[0, 25], short=[0, 25], last=[0, 25])
    assert {k: [o is not None and round(o, 1) for o in v] for k, v in found.items()} == right


def test_a_song_that_is_only_partly_in_the_stream():
    song = singing(40, 11)
    tracks = [x + rest(40, k) for k, x in enumerate(song.values())]
    B, mix = np.stack([levels.bands(x[::2]) for x in tracks]), (mixed(song) + rest(40, 9))[::2]
    loud = np.percentile((B * levels.K).sum(2), 95, axis=1)

    def heard(a, b):
        t = np.arange(len(mix)) / levels.RATE
        return levels.levels(levels.bands(np.where((t >= a) & (t < b), mix, 0)), B, 3, loud)

    whole = heard(0, 40)
    assert whole[0] - whole[1:] == pytest.approx([9, 3], abs=1)
    for part in ((10, 40), (18, 40), (0, 22)):
        assert heard(*part) == pytest.approx(whole, abs=2), part
    for part in ((32, 40), (0, 5), (0, 0.5), (0, 0)):  # too little to tell
        assert np.isnan(heard(*part)).all(), part
    short = 12 * levels.RATE // levels.HOP  # a whole song can be short
    assert levels.levels(levels.bands(mix)[:short], B[:, :short], 3, loud) == pytest.approx(whole, abs=2)
    long = short + 4 * levels.RATE // levels.HOP  # with the 2 seconds before and after it, which the stream may not have
    for a, b, enough in ((2, 14, True), (2, 16, True), (0, 14, True), (8, 16, False)):
        t = np.arange(len(mix)) / levels.RATE
        got = levels.levels(levels.bands(np.where((t >= a) & (t < b), mix, 0))[:long], B[:, :long], 3, loud)
        assert got == pytest.approx(whole, abs=2) if enough else np.isnan(got).all(), (a, b)


def test_a_clipped_track_keeps_its_warning_when_a_name_is_corrected(tmp_path):
    song = singing(12, 5)
    top = lambda x, *at: np.where(np.any([np.abs(np.arange(len(x)) / RATE - t) < 0.001 for t in at], 0), 1, x)
    sounds = dict(one=song["Anna"], two=top(song["Ben"], 2), kick=top(rest(12), 3, 6), snare=top(rest(12, 1), 5))
    for n, x in sounds.items():
        sf.write(tmp_path / f"{n}.wav", x, RATE, subtype="FLOAT")
    kept = []

    def clipped(one, two):
        text = f"[tracks]\none.wav = voice, {one}\ntwo.wav = voice, {two}\nkick.wav = drums, Drums\nsnare.wav = drums, Drums\n[songs]\n0:00-0:12 One\n"
        (tmp_path / "setup.txt").write_text(text, encoding="utf-8")
        setup = setup_file.load(tmp_path / "setup.txt", tmp_path)
        src, songs, _, _ = check.analyze(setup, tmp_path / "cache", 1, False, lambda _: None)
        kept.append({f.name: f.stat().st_mtime_ns for f in (tmp_path / "cache").glob("song-*.pkl")})
        return {k: [round(t) for t in v] for k, v in check.judge(setup, src, songs)["songs"][0]["clipped"].items()}

    assert clipped("Anna", "Ben") == {"Ben": [2], "Drums": [3, 5, 6]}
    assert clipped("Ben", "Anna") == {"Anna": [2], "Drums": [3, 5, 6]}
    assert clipped("Anna", "Hanna") == {"Hanna": [2], "Drums": [3, 5, 6]}
    assert len(kept[0]) == 1 and kept[0] == kept[1] == kept[2]  # nothing was read again


TRIADS = {"C": (0, 4, 7), "Dm": (2, 5, 9), "D": (2, 6, 9), "Em": (4, 7, 11), "F": (5, 9, 0), "G": (7, 11, 2), "A": (9, 1, 4), "Am": (9, 0, 4)}
TRIADS.update({"Bb": (10, 2, 5), "Bm": (11, 2, 6), "C6": (0, 4, 7, 9)})


def given(bars, bpm=76):
    """exact notes instead of sound: (chord of the keys, note of the bass) for every bar of 4. Returns keys notes, bass notes, end"""
    K, B, t, beat = [], [], 1.0, 60 / bpm
    for name, low in bars:
        K += [(t, t + 4 * beat - 0.03, m, 0.8, 3) for m in demo.near(TRIADS[name], 62)]
        B += [(t + h * beat, t + (h + 1) * beat - 0.05, 28 + (low - 4) % 12, 0.03, -10) for h in range(4)]
        t += 4 * beat
    return np.array(K, float), np.array(B, float), t


def keys_of(K, B, end):
    """the key for every step, and a function that says it for a time"""
    path, step = check.find_keys([(*u[:3], 0.8) for u in K] + [(*u[:3], 1.0) for u in B], 1, end)
    return path, lambda t: int(path[min(len(path) - 1, int((t - 1) / step))])


def test_a_major_seventh_chord_that_leaves_its_root_to_the_bass():
    song = [("G", 7), ("D", 2), ("Em", 4), ("C", 0)] * 3

    def listed(*bars):
        K, B, end = given(song + [x for bar in bars for x in (bar, ("D", 2))] + song)
        return {(q["note"] % 12, q["out"], q["clash"]) for q in check._bass_check(B, K, chords.read(K, B, 1, end), keys_of(K, B, end)[1], 0)["suspects"]}

    assert listed(("Em", 0), ("Em", 0)) == set()  # Cmaj7
    assert listed(("C", 1)) == {(1, True, True)}
    assert listed(("Em", 5)) == {(5, True, True)}
    assert listed(("Em", 3)) == {(3, True, True)}


def test_a_song_without_drums_gets_no_timing():
    class src:
        bass, keys, guitar = [setup_file.Track("b.wav", None, "bass", "Bass", "b")], [], []

    def timing(hits, times):
        notes = np.c_[times, np.full(len(times), 0.5)]
        r = dict(drums=dict(hits=hits), bass=[dict(attacks=notes)], keys=[], guitar=[])
        return [(t["ms"], len(t["parts"])) for t in check._timing(src, r, 0, 45)]

    beats = np.arange(1, 44, 0.7)
    for seed in range(6):
        g = np.random.default_rng(seed)
        played = np.sort(beats + g.normal(0, 0.004, len(beats)))
        open_mic, _ = rhythm.drum_hits(g.normal(0, 2e-4, 45 * RATE), RATE)
        assert len(open_mic) > 100
        for n in (30, 45, 60):
            assert timing(open_mic, played[:n]) == [], (seed, n)
        real = np.c_[np.sort(np.r_[beats, beats + 0.35]) + g.normal(0, 0.003, 2 * len(beats)), np.ones(2 * len(beats))]
        (ms, parts), = timing(real, played + 0.03)
        assert ms == pytest.approx(30, abs=4) and parts == 3


def test_a_last_chorus_a_whole_step_up_is_a_new_key():
    main = [("C", 0), ("G", 7), ("Am", 9), ("F", 5)] * 10
    up = [("D", 2), ("A", 9), ("Bm", 11), ("G", 7)] * 4
    K, B, end = given(main + up, 72)
    path, key_at = keys_of(K, B, end)
    change = 1 + 40 * 4 * 60 / 72
    assert set(path) == {0, 2} and key_at(change - 12) == 0 and key_at(change + 12) == 2
    # an F natural in the new key is listed, and the F sharps of its chords are not
    t = change + 9 * 4 * 60 / 72 + 1  # on the A chord
    K = np.array(sorted([*K.tolist(), [t, t + 0.6, 77, 0.8, 3]]))
    out = check._keys_check(K, np.zeros(len(K)), chords.read(K, B, 1, end), key_at, 0)
    assert [(q["note"], q["key"]) for q in out["suspects"]] == [(77, 2)] and out["usual"] == []
    # borrowed chords at the end are no new key, and neither is a plain song
    for last in ([], [("Bb", 10), ("F", 5), ("C", 0), ("C", 0)] * 2):
        assert set(keys_of(*given(main + last, 72))[0]) == {0}


def test_a_minor_chord_over_its_third_is_no_sixth_chord():
    def names(*bars):
        K, B, end = given(bars * 2)
        return [c["name"] for c in chords.read(K, B, 1, end)]

    assert names(("F", 5), ("Am", 0), ("Dm", 2), ("G", 7)) == ["F", "Am/C", "Dm", "G"] * 2
    assert names(("F", 5), ("C6", 0), ("Dm", 2), ("G", 7)) == ["F", "C6", "Dm", "G"] * 2
    assert names(("C", 0), ("Em", 7), ("Am", 9), ("Dm", 5)) == ["C", "Em/G", "Am", "Dm/F"] * 2


def drums(bpm, seconds, hats=2, seed=1, kick=1, still=()):
    """kick on 1 and 3, snare on 2 and 4, a hi-hat that plays eighths, sixteenths or nothing (0), by uneven hands. Starts at 1 second.
    still: bars in which only the quiet room is heard"""
    g, x = np.random.default_rng(seed), rest(seconds + 2, seed) if still else np.zeros(int((seconds + 2) * RATE))
    for b in range(int(seconds * bpm / 60)):
        if b // 4 in still:
            continue
        t = 1 + b * 60 / bpm
        demo.add(x, demo.drum("snare" if b % 2 else "kick", g), t + g.normal(0, 0.004), g.uniform(0.8, 1.1) * (1 if b % 2 else kick))
        for h in range(hats):
            demo.add(x, demo.drum("hat", g), t + h * 60 / bpm / hats + g.normal(0, 0.004), g.uniform(0.7, 1.1) * (0.75 if h else 1))
    hits, curve = rhythm.drum_hits(0.4 * x, RATE)
    return rhythm.tempo(hits, curve, 0, len(curve) * rhythm.STEP)


@pytest.mark.parametrize("bpm,hats", [(66, 2), (76, 2), (88, 2), (72, 4), (104, 2), (128, 2), (140, 2), (124, 0), (140, 0)])
def test_a_slow_beat_is_not_read_at_double_speed(bpm, hats):
    beat = drums(bpm, 45, hats)
    assert beat["bpm"] == pytest.approx(bpm, rel=0.02)
    assert np.median(np.diff(beat["beats"])) == pytest.approx(60 / bpm, rel=0.02)
    assert beat["agree"] > 0.9 and beat["line"][:, 1] == pytest.approx(bpm, rel=0.02) and beat["jitter"] < 10


def test_a_slow_beat_stays_slow_when_the_drums_rest():
    """after 16 bars of nothing the count can be one beat off. A fast beat with a soft kick and a hi-hat stays fast.
    (Without the hi-hat it doesn't: kick and snare alone, with a soft kick or a rest, are read at half speed.)"""
    assert [drums(72, 145, seed=k, still=range(20, 36))["bpm"] for k in range(6)] == pytest.approx([72] * 6, rel=0.02)
    assert drums(134, 78, kick=0.5, still=range(20, 36))["bpm"] == pytest.approx(134, rel=0.02)


def test_one_chord_a_bar_in_a_slow_song_is_one_chord_a_bar_on_the_chord_page(tmp_path):
    K, B, end = given([("G", 7), ("D", 2), ("Em", 4), ("C", 0)] * 4, 72)
    song = dict(keys=[7], tempo=check._tempo_facts(drums(72, end - 1)), beats=4)

    class Page(report.Page):
        title, lead = (lambda self, i: "One"), (lambda self: "")

        def save(self, path, title, lead, todo, body):
            self.body = body

    page = Page(None, None, [], [0], None, dict(songs=[song], chords=[chords.read(K, B, 1, end)]))
    assert report.charts(page, tmp_path / "chords.html")
    bars = re.findall(r'<div class="one">(.*?)</div>', page.body)
    assert [re.sub("<.*?>", "", b) for b in bars] == ["G", "D", "Em", "C"] * 4


def test_a_bar_of_two_beats_moves_the_bar_lines_after_it_and_early_chords_do_not():
    def firsts(short=(), early=(), slip=None):
        """one chord a bar at 100 a minute: how many bar lines there are, and the chords that begin at none of them"""
        t, beats, L = 1.0, [], []
        for k in range(40):
            n = 2 if k in short else 4
            L.append(dict(s=t - 0.6 * (k in early), e=t + n * 0.6, name="C", walk=False))
            beats += [t + 0.6 * i for i in range(n)]
            t += n * 0.6
        if slip:
            beats.pop(slip)
        d, _ = report.bar_lines(dict(tempo=dict(beats=beats), beats=4), L)
        return len(d), [k for k, c in enumerate(L) if np.abs(d - c["s"]).min() > 0.1]

    assert firsts() == (40, [])
    assert firsts(short=[16]) == (40, [])
    assert firsts(short=[8, 24]) == (40, [])
    assert firsts(slip=82) == (40, [])
    assert firsts(early=[12, 13, 20, 31]) == (40, [12, 13, 20, 31])


def sung(*notes):
    """a voice at 24 kHz and its notes from (start, length, cents off)"""
    x, N = np.zeros(int((max(a + d for a, d, _ in notes) + 1) * check.R24), np.float32), []
    for k, (a, d, off) in enumerate(notes):
        m = (60, 64, 62, 67, 65)[k % 5]
        N.append(dict(who="Anna", song=0, a=a, b=a + d, len=d, target=m, off=float(off), state=int(abs(off) >= 35)))
        t = np.arange(int(d * check.R24)) / check.R24
        x[int(a * check.R24) :][: len(t)] = 0.2 * np.sin(2 * np.pi * 440 * 2 ** ((m + off / 100 - 69) / 12) * t)
    return x, N


def test_a_short_note_is_not_marked_on_a_practice_page():
    """nobody took the second look at it, because only notes of half a second or longer count"""
    x, N = sung((1, 0.45, 50), (1.6, 0.7, 50), (2.4, 0.7, 0), (5, 0.45, -50), (5.6, 0.7, 0), (6.4, 0.45, 5))
    bare = [{k: v for k, v in u.items() if k != "state"} for u in N]
    for notes in (N, bare):
        first, second = practice_page.song("One", "Anna", x, 0.0, notes)["lines"]
        assert [n[4] for n in first["notes"]] == [2, 1, 0] and [n[4] for n in second["notes"]] == [2, 0, 0]
        assert "good" in first and "good" not in second


def practice_lines(tmp_path, monkeypatch, x, notes, start, *args):
    """the lines on Anna's page that make_practice.py writes for a song at `start`. x: her voice from 2 seconds before it"""
    sf.write(tmp_path / "Anna.wav", x, check.R24)
    (tmp_path / "setup.txt").write_text(f"[tracks]\nAnna.wav = voice, Anna\n[songs]\n{start // 60}:{start % 60:02}-{start // 60 + 2}:00 One\n", encoding="utf-8")
    (tmp_path / "results.json").write_text(json.dumps(dict(source=str(tmp_path), tuning=0.0, voice_notes=notes)), encoding="utf-8")
    song = dict(clean=(x[None] * 32767).astype(np.int16), start=start - check.PAD)
    monkeypatch.setattr(check, "analyze", lambda *a, **k: (SimpleNamespace(voices=[SimpleNamespace(name="Anna")]), [song], None, None))
    monkeypatch.setattr(sys, "argv", ["make_practice.py", str(tmp_path), *args])
    make_practice.main()
    page = (tmp_path / "practice" / "1-1.html").read_text(encoding="utf-8")
    return json.loads(re.search(r'id="data".*?>(.*?)</script>', page, re.S)[1])["lines"]


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_a_line_without_words_says_where_it_is_in_the_song(tmp_path, monkeypatch):
    """also when the worst line, which stands first on the page, is not the first line of the song"""
    x, N = sung((1, 0.3, 0), (3, 0.7, 0), (3.8, 0.7, 0), (66.4, 0.7, 50), (67.2, 0.7, -50), (70, 0.7, 50), (70.8, 0.7, 0))
    notes = [dict(u, a=u["a"] + 98, b=u["b"] + 98) for u in N]
    data = dict(title="One", who="Anna", tuning=0, lines=practice_lines(tmp_path, monkeypatch, x, notes, 100))
    assert [l["at"] for l in data["lines"]] == [1.0, 64.4, 68.0]
    # the page's own script with a stand-in for the browser, then the page in Russian
    body = practice_page.HTML.split("</script><script>")[1].split("</script>")[0]
    russian = website_page.russian()[len("<script>") : -len("</script>")].replace("const ask=", "window.words=words;const ask=")
    (tmp_path / "run.cjs").write_text(f"""const said=[],E=()=>new Proxy(()=>0,{{get:(t,k)=>k===Symbol.iterator?[][k]:k==='length'?0:k===Symbol.toPrimitive?()=>'':E(),set:()=>true,apply:()=>E()}});
    const el=t=>{{const e={{style:{{}},classList:{{toggle(){{}},add(){{}}}},children:[],setAttribute(){{}},append(...x){{e.children.push(...x)}},after(){{}},addEventListener(k,f){{if(k==='toggle'){{e.open=true;f()}}}},
      set textContent(x){{if(t==='h3')said.push(x)}},get textContent(){{return {json.dumps(json.dumps(data))}}}}};return e}};
    const document={{getElementById:el,createElement:el,createElementNS:(n,t)=>el(t),querySelector:el}},addEventListener=()=>0,innerWidth=400;
    (()=>{{{body}}})();
    const window={{}};(()=>{{const navigator={{language:'ru'}},localStorage={{getItem:()=>null}},document={{documentElement:E(),readyState:'loading',addEventListener(){{}}}},
      MutationObserver=class{{observe(){{}}}};{russian}}})();
    console.log(JSON.stringify([said,said.map(window.words)]))""", encoding="utf-8")
    r = subprocess.run(["node", str(tmp_path / "run.cjs")], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    english, other = json.loads(r.stdout)
    assert english == ["At 1:04 in the song", "At 1:08 in the song", "At 0:01 in the song"]
    assert all(re.match(r"\d:\d\d ", o) and not re.search("[A-Za-z]", o) for o in other)


HALF_STEPS = {-11: 1, -10: 2, -9: -9, -7: -7, -6: -6, -2: -2, 5: 5, 6: 6, 7: 7, 9: 9, 10: -2}  # how far off somebody sang, what the page says


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_a_line_started_too_high_is_not_called_too_low(tmp_path):
    """a line sung k half steps away from its notes. An octave away is fine, so from 10 half steps on the other octave is meant"""
    x, N = sung((0.5, 0.8, 0), (1.4, 0.8, 0), (2.3, 0.8, 0), (3.2, 0.8, 0))
    (tmp_path / "voice").write_bytes(x.astype("<f4").tobytes())
    js = practice_page.HTML
    js = js[js.index("/* ---- hearing") : js.index("/* ---- the chart")]
    (tmp_path / "run.cjs").write_text(f"""const S={{tuning:0}},b=require('fs').readFileSync({json.dumps(str(tmp_path / "voice"))});{js}
    const N={json.dumps([[u["a"], u["b"], u["target"]] for u in N])},P=curve(new Float32Array(b.buffer.slice(b.byteOffset,b.byteOffset+b.length)),24000);
    console.log(JSON.stringify({{{",".join(f"'{k}':compare(N.map(n=>[n[0],n[1],n[2]-({k})]),P).wrongKey" for k in HALF_STEPS)}}}))""", encoding="utf-8")
    got = json.loads(subprocess.run(["node", str(tmp_path / "run.cjs")], capture_output=True, text=True, check=True).stdout)
    assert {int(k): v for k, v in got.items()} == HALF_STEPS


def test_what_is_not_on_the_song_sheet_stays_on_the_practice_page(tmp_path, monkeypatch):
    """a part that is not on the sheet, nobody's words in it, and a long last note that goes on after its word"""
    when = [(3 + 0.7 * k, 0.6) for k in range(4)] + [(8 + 0.7 * k, 0.6) for k in range(5)] + [(14, 0.6), (14.7, 0.6), (15.4, 0.6), (16.1, 3)]
    x, notes = sung(*[(a, d, 60 if k == 6 else 2 * k) for k, (a, d) in enumerate(when)])  # every note can be told by its cents
    text = "shine on us now and morning comes again".split()
    spoken = [SimpleNamespace(word=w, start=a, end=a + 0.6, probability=0.9) for w, (a, _) in zip(text, when[:4] + when[9:])]
    heard = SimpleNamespace(words=spoken, avg_logprob=0, text="")
    model = SimpleNamespace(transcribe=lambda *a, **k: ([heard], SimpleNamespace(language="en")))
    monkeypatch.setitem(sys.modules, "faster_whisper", SimpleNamespace(WhisperModel=lambda *a, **k: model))
    (tmp_path / "1.txt").write_text("Shine on us now\nAnd morning comes again\n", encoding="utf-8")
    plain = practice_lines(tmp_path, monkeypatch, x, notes, 2)
    lines = practice_lines(tmp_path, monkeypatch, x, notes, 2, "--words", str(tmp_path))
    assert [(l["text"], l["at"]) for l in lines] == [("Shine on us now", 1.0), ("", 6.0), ("And morning comes again", 12.0)]
    assert [n[3] for l in lines for n in l["notes"]] == [n[3] for l in plain for n in l["notes"]] == [round(u["off"]) for u in notes]
    assert [n[4] for n in lines[1]["notes"]] == [0, 0, 1, 0, 0]


def test_one_note_after_a_long_last_word_stays_on_the_practice_page():
    """the speech model ends the long word at 3.25, the singer at 3.8. The last note is on no sheet, and off"""
    _, notes = sung((1, 0.5, 0), (1.6, 0.5, 0), (2.2, 0.5, 0), (2.8, 1, 0), (4.4, 0.8, 60))
    heard = [dict(word=w, start=a, end=b, line=0, at=k) for k, (w, a, b) in
             enumerate([("Shine", 1, 1.5), ("on", 1.6, 2.1), ("us", 2.2, 2.7), ("now", 2.8, 3.25)])]
    assert practice_page.find_lines(notes) == [[1, 5.2, ""]] and practice_page.find_lines(notes, heard) == [[1, 5.2, "Shine on us now"]]


def test_a_line_sung_three_times_in_a_row_is_three_lines():
    sheet, said = "Shine on us now\nAnd morning comes again\n", []
    for k, line in enumerate(["Shine on us now"] * 3 + ["And morning comes again"]):
        said += [[w, 3 * k + 0.5 * i, 3 * k + 0.5 * i + 0.45, 0.9] for i, w in enumerate(line.split())]
    got = words.lines(words.fit(sheet, {"Anna": said, "Ben": said}))
    assert [(round(a), t) for a, _, t in got] == [(0, "Shine on us now"), (3, "Shine on us now"), (6, "Shine on us now"), (9, "And morning comes again")]


def test_left_and_right_of_one_instrument_may_be_the_same(tmp_path):
    """in the one minute check. Two singers or two players on one sound are still on the wrong channel"""
    def told(*files):
        for p in tmp_path.iterdir():
            p.unlink()
        for k, n in enumerate(files):
            g = np.random.default_rng(k)
            sf.write(tmp_path / f"{n}.wav", 0.3 * np.sin(np.arange(16000) * 0.17) + g.normal(0, 1e-3, 16000), 8000, subtype="PCM_24")
        return [(n["name"], n["bad"]) for n in recording.check(setup_file.find_tracks(tmp_path))[1]]

    for one, two in (("Drums L", "Drums R"), ("Keys_left", "Keys_right"), ("Piano (L)", "Piano (R)"), ("Барабаны левый", "Барабаны правый")):
        (_, bad), = told(one, two)
        assert not bad, one
    for one, two in (("Guitar 1", "Guitar 2"), ("Ann L", "Ann R"), ("Drums L", "Keys R"), ("Drums L", "Drums")):
        (_, bad), = told(one, two)
        assert bad, one


def test_a_float_file_over_the_top_is_not_called_beyond_repair(tmp_path):
    """in the one minute check. It may be whole or not, so it is still named with the advice to turn it down"""
    t = np.arange(5 * RATE) / RATE
    x = 1.4 * np.sin(2 * np.pi * 220 * t) * np.sin(np.pi * t / 5) ** 2
    sf.write(tmp_path / "Anna.wav", x, RATE, subtype="FLOAT")
    sf.write(tmp_path / "Ben.wav", np.clip(x, -1, 1), RATE, subtype="FLOAT")
    sf.write(tmp_path / "Cara.wav", np.clip(x, -1, 1), RATE, subtype="PCM_24")
    sf.write(tmp_path / "Dan.mp3", np.clip(x, -1, 1), RATE)
    said = {n["name"]: n["text"] for n in recording.check(setup_file.find_tracks(tmp_path))[1] if n["bad"] and "too loud" in n["text"]}
    assert sorted(said) == ["Anna", "Ben", "Cara", "Dan"] and all("Turn the gain down about 6 dB." in v for v in said.values())
    assert [n for n in "Anna Ben Cara".split() if "can't be repaired" in said[n]] == ["Ben", "Cara"]
    assert "32-bit float file it may still be whole" in said["Anna"]


def test_the_keys_play_in_time_with_a_note_at_the_start_of_a_song():
    """the sound of a song is kept from 10 seconds on, and the clip of its first note starts earlier"""
    x = np.zeros((2, 5 * check.R24), np.int16)
    x[1, 12000] = 32767  # at 10.5 seconds
    page = report.Page(None, SimpleNamespace(names=["Anna", "Ben"]), [dict(start=10.0, clean=x)], [0], None, None)
    for a, b in ((9.5, 12), (8, 11), (10, 12), (10.25, 11)):
        y = page.clean(0, "Ben", a, b)
        assert len(y) == (b - a) * check.R24 and y.dtype == np.float32
        assert np.flatnonzero(y).tolist() == [(10.5 - a) * check.R24]


def test_a_closer_look_says_what_was_not_clear(tmp_path, capsys):
    """analyze.py --at around a change of key: every line as the pages would have it"""
    def note(a, length, off, state):
        return dict(who="Anna", a=a, b=a + length, len=length, off=off, state=state, target=68, key=8)

    found = dict(songs=[dict(title="One", start=10, end=60, keys=[8, 10])], voice_notes=[note(20, 1.0, 59.0, 2), note(21.5, 0.3, 60.0, 1)],
                 melody_notes=[note(22.0, 0.9, -41.0, 1)], chords=[[dict(s=20.9956, e=22.5, name="Fm7", walk=False, key=8)]],
                 bass=[dict(suspects=[dict(t=23.999, len=0.5, note=42, key=1)])], keys=[dict(suspects=[])])  # fmt: skip
    (tmp_path / "results.json").write_text(json.dumps(found), encoding="utf-8")
    analyze.moment(tmp_path, 21)
    assert [" ".join(line.split()) for line in capsys.readouterr().out.splitlines()] == [
        "One, key of Ab then Bb",
        "0:20.00 1.0 s Anna Ab4 +59 cents, too unclear to call",
        "0:21.00 1.5 s chord Fm7",
        "0:21.50 0.3 s Anna Ab4 +60 cents, short, not checked",
        "0:22.00 0.9 s Anna Ab4 -41 cents",
        "0:24.00 0.5 s bass Gb2 doesn't fit",
    ]


def test_after_a_change_of_key_the_chords_are_named_for_the_new_key(tmp_path, capsys):
    """a song that goes from E up to F, where the black keys are Bb and Eb"""
    TRIADS.update({"E": (4, 8, 11), "B": (11, 3, 6), "C#m": (1, 4, 8)})
    K, B, end = given([("E", 4), ("B", 11), ("C#m", 1), ("A", 9)] * 6 + [("F", 5), ("Bb", 10), ("C", 0), ("Dm", 2)] * 6, 90)
    change = 1 + 24 * 4 * 60 / 90
    flat = [(change + 16 * 60 / 90 * k + 0.7, change + 16 * 60 / 90 * k + 1.2, 75, 0.8, 3) for k in (1, 3, 5)]  # meant: it comes back
    K = np.array(sorted([*map(tuple, K), *flat]))
    keys, bass = (SimpleNamespace(name=n, role=n.lower()) for n in ("Keys", "Bass"))
    src = SimpleNamespace(voices=[], melody=[], keys=[keys], guitar=[], bass=[bass], drums=[], single=[keys, bass])
    setup = SimpleNamespace(songs=[setup_file.Song(1, end, "One")])
    read = dict(voices=[], melody=[], guitar=[], drums=None, bands=[np.ones((9, 8))] * 2, clipped=[[], []], bass=[dict(notes=B)], keys=[dict(notes=K, over=np.zeros(len(K)), tuning=(0, 1))])
    found = check.judge(setup, src, [read])
    assert found["songs"][0]["keys"] == [4, 5]
    page = lambda: report.Page(setup, src, [], [0], None, found)
    assert report.charts(page(), tmp_path / "chords.html")
    text = (tmp_path / "chords.html").read_text(encoding="utf-8")
    assert ">C#m</span>" in text and ">Bb</span>" in text and "A#" not in text
    found["keys"][0]["suspects"] = []  # no clips to cut here
    assert "they are meant: One: Eb." in report.suspect_article(page(), [keys], found["keys"], "keys")[0]
    (tmp_path / "results.json").write_text(json.dumps(found, default=float), encoding="utf-8")
    analyze.moment(tmp_path, change + 4 * 60 / 90 + 1)
    assert re.search(r"chord +Bb\n", capsys.readouterr().out)
    (chart,) = found["chords"]
    assert {c["key"] for c in chart if c["s"] < change - 8} == {4} and {c["key"] for c in chart if c["s"] > change + 8} == {5}


def test_a_song_in_minor_is_called_minor(tmp_path, capsys):
    """on the chord page and by analyze.py --at. Only where the song ends on that chord and holds it much longer than the major one"""
    TRIADS["E"] = (4, 8, 11)

    def key(*bars):
        K, B, end = given(list(bars), 90)
        path, key_at = keys_of(K, B, end)
        L = [dict(c, key=key_at(c["s"])) for c in chords.read(K, B, 1, end)]
        keys = [int(k) for k in path[np.diff(path, prepend=-1) != 0]]
        found = dict(songs=[dict(title="One", start=1, end=end, keys=keys, tempo=None)], chords=[L], voice_notes=[], melody_notes=[])
        (tmp_path / "results.json").write_text(json.dumps(dict(found, bass=[dict(suspects=[])], keys=[dict(suspects=[])])), encoding="utf-8")
        analyze.moment(tmp_path, 9)
        said = report.Page(None, None, [], [0], None, found).key(0)
        assert capsys.readouterr().out.startswith(f"One, key of {said}\n")
        return said

    Am, C, G = ("Am", 9), ("C", 0), ("G", 7)
    assert key(*[Am, ("Dm", 2), ("E", 4), Am] * 4) == "Am"
    assert key(*[C, ("F", 5), G, Am, C] * 4) == "C"
    assert key(*[C, G, ("F", 5), C] * 4, Am) == "C"  # the last chord alone is not enough
    assert key(*[("F", 5), C, G, Am] * 8, Am) == "C"  # a round of four chords, and the last one rings
    assert key(*[Am, ("F", 5), C, G] * 8, Am) == "Am"  # it starts there too
    assert key(*[*[Am, ("Dm", 2), Am, ("E", 4)] * 2, *[C, G, ("F", 5), C] * 2] * 2, Am) == "Am"  # the chorus is in the major
    assert key(*[C, G, Am, ("F", 5)] * 10, *[("D", 2), ("A", 9), ("Bm", 11), ("G", 7)] * 4, *[("Bm", 11)] * 3) == "C then Bm"


def test_who_sang_what_is_named_as_the_key_has_it():
    """on the singers' page and on the site: in F, one singer on A while the others are on Bb"""
    tune = [60, 62, 64, 65, 67, 69, 70] * 6
    notes = [dict(who=w, song=0, part="voices", a=t + 10, b=t + 10.8, len=0.8, target=m, off=3.0, state=0, key=5)
             for w in ("Anna", "Ben", "Cara") for t, m in enumerate(tune)]  # fmt: skip
    notes[20]["target"] = 69
    setup = SimpleNamespace(songs=[setup_file.Song(10, 60, "One")])
    src = SimpleNamespace(names=["Anna", "Ben", "Cara"])
    found = dict(songs=[dict(start=10)], voice_notes=notes, melody_notes=[], places=[])
    page = report.Page(setup, src, [dict(start=8, clean=np.zeros((3, 60 * check.R24), np.int16))], [0], None, found)
    assert "Anna sang A, Ben and Cara sang Bb." in report.parts_part(page, src.names)
    assert website.split(notes, 10) == [[20.0, ["Anna"], "A", ["Ben", "Cara"], "Bb"]]
    assert [d[2] for d in website.dots(found, "Ben", 0)["dots"][:7]] == ["C", "D", "E", "F", "G", "A", "Bb"]


def test_who_moves_on_early_is_not_on_both_sides():
    """Ben leaves a note that the others still hold, for one that they never sing"""
    def note(who, a, b, m):
        return dict(who=who, a=a, b=b, target=m, off=0.0, key=0)

    def told(*others):
        tune = [59, 61, 63, 64, 63, 61, 59, 61, 63, 64]
        notes = [note(w, t + k, t + k + 0.95, m) for w in ("Ben", *others) for t in (0, 12) for k, m in enumerate(tune)]
        notes += [note("Ben", 9.96, 10.36, 59), note("Ben", 10.36, 11.9, 61), *(note(w, 10, 10.95, 59) for w in others)]
        return [(q["notes"], q["keys"], q["alone"]) for q in parts.strays(notes)]

    assert told("Anna") == []  # two are too few to say who left whom
    assert told("Anna", "Cara") == [([["Ben"], ["Anna", "Cara"]], [61, 59], "Ben")]


def test_pages_of_a_track_that_is_skipped_now_are_gone(tmp_path, monkeypatch):
    """from the report, from the leader's list and from the folder that goes online"""
    pages = ["singers.html", "instruments.html", "chords.html"]
    for name in ("singers", "instruments", "charts"):
        monkeypatch.setattr(report, name, lambda page, path: path.write_text("<head></head>", encoding="utf-8") > 0)
    home, source = tmp_path / "week report", tmp_path / "week"
    home.mkdir()
    source.mkdir()
    for n in ("Anna", "Piano"):
        sf.write(source / f"{n}.wav", 0.1 * np.sin(np.arange(12 * RATE) * 0.05), RATE)
    (home / "own.html").write_text("mine", encoding="utf-8")
    site = website.Site(tmp_path / "site")
    for d in ("upload/a", "upload/c", "cache"):
        (tmp_path / "site" / d).mkdir(parents=True)

    def again(role):
        conf = home / "setup.txt"
        conf.write_text(f"[tracks]\nAnna.wav = voice, Anna\nPiano.wav = {role}, Piano\n\n[songs]\n0:00-0:12 One\n", encoding="utf-8")
        setup = setup_file.load(conf, source)
        src = check.Sources(setup)
        found = dict(source=str(source), tracks=src.names, places=[], voice_notes=[], melody_notes=[], apart={}, songs=[dict(start=0, end=12, title="One")])
        done = report.write_all(home, setup, src, [], [None], None, found)
        listed = [r["file"] for r in website.read_service(site, "Sunday", home, lambda _: None)[0]["reports"]]
        online = sorted(f.name for f in (site.up / "r").glob("*/*"))
        assert sorted(f.name for f in home.glob("*.html")) == sorted([*done, "own.html"])
        assert [f.split("/")[-1] for f in listed] == done and online == sorted(done)
        return done

    assert again("keys") == pages
    assert again("skip") == pages[:1]


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_song_titles_stay_as_they_are_in_russian(tmp_path):
    """also a title that starts like a button ("Open ...") or is one of the words on the page ("Practice")"""
    def track(k, n, **more):
        dots = [[1.0, 50, "C", 0.9, 1, 60], [3.0, 2, "D", 0.9, 0, 62]]
        return dict(dict(id=f"s{k}/{n}/p1", who="p1", file="x.mp3", sec=20.0, wave="09z0", dots=dots, held=2, marks=[dots[0][:4]], practice="x.html"), **more)

    def songs(k):
        then = dict(then=[dict(id=f"s{1 - k}/0/p1", map=[[0, 0], [20, 20]], same=[2, 2], again=[])])
        return [dict(id=f"s{k}/{n}", title=t, clock="0:10", dur=20.0, tracks=[track(k, n, **(then if n == 0 else {}))]) for n, t in enumerate(("Practice", "Yes", "Drums"))]

    days = [dict(id=f"s{k}", label=x, songs=songs(k), fair=dict(apart={}, people=dict(p1=dict(n=6, k=3, lo=1, hi=90, sings=True)))) for k, x in enumerate(("Sunday, January 6", "Christmas"))]
    days[0]["songs"][1]["tracks"][0]["wrong"] = [dict(id="w", t=1.0, state="open")]
    site = dict(title="Our recordings", names=dict(p1="Anna"), base="", data=days, pages={})
    russian = website_page.russian()[len("<script>") : -len("</script>")].replace("const ask=", "window.words=words;const ask=")
    (tmp_path / "run.cjs").write_text(f"""const E=()=>new Proxy(()=>0,{{get:(t,k)=>k===Symbol.iterator?[][k]:k==='length'?0:k===Symbol.toPrimitive?()=>'':E(),set:()=>true,apply:()=>E()}});
    const drawn=[],heads=[];
    for(const[lead,hash]of[[false,''],[false,'#s0/0/p1'],[false,'#s1/0/p1'],[true,''],[true,'#s0/1/p1'],[true,'#people'],[true,'#person/p1/s0']]){{
      const app=new Proxy({{}},{{get:()=>E(),set:(t,k,v)=>{{if(k==='innerHTML')drawn.push(v);return true}}}});
      const document={{querySelector:s=>s==='.app'?app:E(),querySelectorAll:()=>[],addEventListener(){{}},set title(x){{heads.push(x)}}}},location={{hash,href:'http://x/',pathname:'/'}},history={{}},navigator={{}},addEventListener=()=>0,innerWidth=400,scrollY=0,scrollTo=()=>0,
        IntersectionObserver=class{{observe(){{}}disconnect(){{}}}},Audio=function(){{return E()}},localStorage={{getItem:()=>null}};
      {website_page.JS}
      show({{...{json.dumps(site)},lead,...(lead?{{}}:{{me:'p1'}})}})}}
    const window={{}};let h1=null;(()=>{{const navigator={{language:'ru'}},localStorage={{getItem:()=>null}},document={{documentElement:E(),readyState:'loading',addEventListener(){{}},querySelector:()=>h1}},
      MutationObserver=class{{observe(){{}}}};{russian}}})();
    const say=a=>a.map(x=>window.words(x)),out={{drawn,heads,
      titles:say(['Open the Eyes of My Heart','Open Up the Heavens','Notes for the King','Hallelujah! Open the Gates','Open the Gates | Our recordings']),
      labels:say(['Christmas','Open Youth night','Practice: Friday night','Youth and choir, May 5']),
      buttons:say(['Open {{0}}','Jan 6','Bass, Jan 6','{{0}}, Jan 6','Practice | Our recordings'])}};
    h1={{textContent:'Yes'}};out.tab=say(['Yes | Our recordings','People | Our recordings']);console.log(JSON.stringify(out))""", encoding="utf-8")
    r = subprocess.run(["node", str(tmp_path / "run.cjs")], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    got = json.loads(r.stdout)
    assert got["titles"] == [None, None, None, None, "Open the Gates | Наши записи"]
    assert got["labels"] == [None, None, None, "Youth and choir, 5 мая"]
    assert got["buttons"] == ["Открыть {0}", "6 янв", "Бас, 6 янв", "{0}, 6 янв", "Репетиция | Наши записи"]
    assert got["tab"] == ["Yes | Наши записи", "Люди | Наши записи"]
    assert len(got["drawn"]) == len(got["heads"]) == 7 and got["heads"][1] == "Practice | Our recordings"
    # every title stands alone in something that is marked, and russian.js leaves that alone
    found = [x for html in got["drawn"] for x in re.findall(r"<[^<>]*>(?=(?:Practice|Yes|Drums)<)", html) if x != "<h2>"]
    assert len(found) > 30 and all('translate="no"' in x or "data-hv=" in x for x in found), [x for x in found if 'translate="no"' not in x]
    assert "[translate=no]'" in russian and '<h1 translate="no">__TITLE__</h1>' in practice_page.HTML
    assert 'Open <span>Christmas</span>' in got["drawn"][1] and 'Open <span>Jan 6</span>' in got["drawn"][2]
