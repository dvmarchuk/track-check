"""setup.txt: which track is what, where the songs are. Written on the first run, then corrected by a person."""

import codecs
import json
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import soundfile as sf

from . import audio

ROLES = ("voice", "keys", "guitar", "bass", "drums", "melody", "skip")
GUESS = [
    ("skip", r"\bclick|\bclk\b|\bguide|\bcue|talk|\btb\b|\bpastor|preach|\bspeech|\bspeaker|sermon|\broom|\bamb(ien\w+)?\b|"
             r"audience|crowd|playback|\bloops?\b|\bstream|\bmix\b|\bmaster|\bmain\b|\bfx\b|reverb|\bклик|\bзал\b|проповед"),
    ("drums", r"\bkick|snare|\bsn\b|\btoms?\b|\btom\d|\bhi.?hat|\bhats?\b|\bhh\b|\boh\b|overhead|cymbal|\bride\b|drum|"
              r"\bperc(ussion)?\b|\bcajon|\bshaker|\bkit\b|\bdjembe|\bbongos?\b|\bcongas?\b|барабан|кахон|джембе|бонго\b"),
    # before the bass: a bass clarinet is no bass. "альт" is not here, because it is a voice part too
    ("melody", r"violin|\bviola|\bflute|\bsax|sax\b|trumpet|\bhorn|clarinet|\boboe|\bcello|trombone|bassoon|"
               r"скрипк|флейт|саксофон|\bтруб|виолончел|тромбон|фагот|валторн|кларнет"),
    ("bass", r"\bbass|bass\b|\bбас\b"),
    ("keys", r"piano|\w*pno\b|\bkeys?\b|\bkeyb\w*|\bep\b|rhodes|\bnord\b|synth|\borgan|\bpads?\b|пиан|клавиш|синтез|\bорган"),
    ("guitar", r"guitar|gtr|\be?ac(oustic)?\b|\belec|гитар"),
]
# melody instruments that play far under F#3 are read with other settings (pitch.KINDS). The track has to say what it is
LOW = (r"cello|виолончел|\bviola|^(?!.*сакс).*\bальт\b|\btenor|\bbari(tone|sax|\b)|\bтенор|\bбаритон|trombone|тромбон|bassoon|фагот|"
       r"\bfr(ench)? ?horn|валторн|\bbass ?clarinet|\bбас кларнет")
OVERLAP = 10  # seconds that two songs may share
NOTHING = "Nothing came in here"
BROKEN = "can't be read, because it is empty or broken. Copy it again or take it out of the folder."
ASK = "# ? "  # a line above a track or a song: what to look at
HEAD = """\
# Fix this file, then run the same command again.
#
# [tracks]  file = role, name
#   voice    one singer's microphone (the name is shown in the report)
#   keys     piano, electric piano, organ, synth: used for tuning, chords and wrong notes
#   guitar   guitar: timing and level only, and for tuning when there are no keys
#   bass     bass guitar or synth bass
#   drums    any drum track; several are added together. For a private site, write the drummer's name on every one of them
#   melody   an instrument that plays one note at a time, such as violin, flute or sax. Notes under F#3, the F sharp below
#            middle C, are not read. Low instruments are read from about B1 up if the file or the name here says cello, viola, tenor sax,
#            baritone sax, trombone, bassoon, French horn or bass clarinet.
#   skip     leave it out: click, talkback, room mics, a preacher, spare tracks
#   A name with a question mark, such as "Anna?", is a guess. Take the question mark away if it is right, or write the right name.
#
# [songs]   start-end  title      (times in the recording; add {3} after the title for a song counted in 3)
#
# [stream]  optional: one file with the finished mix of the same service (what people heard online).
#           It adds how loud each singer and instrument was in the mix. It doesn't have to start at the same moment.
"""


@dataclass
class Track:
    path: Path
    channel: int | None
    role: str
    name: str
    label: str
    ask: str = ""

    @property
    def kind(self):
        """how its pitch is read: the role, or "low" for a melody instrument that plays low. The file or the name in setup.txt says so"""
        return "low" if self.role == "melody" and any(re.search(LOW, _words(n)) for n in (self.label, self.name)) else self.role


@dataclass
class Song:
    start: float
    end: float
    title: str
    beats: int = 4
    ask: str = ""  # what to look at, when it is a guess
    line: int = 0  # in setup.txt


@dataclass
class Setup:
    tracks: list = field(default_factory=list)
    songs: list = field(default_factory=list)
    stream: Path | None = None

    def role(self, *roles):
        return [t for t in self.tracks if t.role in roles]


def unquoted(path):
    return path[1:-1] if re.fullmatch('".+"', path) else path


def nfc(text):
    """names of files from a Mac often hold й or ë as two signs that look like one. With one way to write a name, one person stays one person"""
    return unicodedata.normalize("NFC", text)


def finished(report):
    """results.json of a report, with every name written in that one way, also when an older version wrote it. The paths stay as they are"""

    def same(x):
        if isinstance(x, dict):
            return {nfc(k): same(v) for k, v in x.items()}
        return nfc(x) if isinstance(x, str) else [same(v) for v in x] if isinstance(x, list) else x

    found = json.loads((Path(report) / "results.json").read_text(encoding="utf-8"))
    return {**same(found), **{k: found[k] for k in ("source", "stream") if k in found}}


def clock(t):
    t = max(0, t)
    h, m, s = int(t // 3600), int(t % 3600 // 60), int(t % 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def seconds(s):
    v = 0.0
    for p in s.strip().split(":"):
        v = v * 60 + float(p)
    return v


def is_time(*texts):
    """a slip such as 0::42, 1:18: or 1.02.30 is not a time, and it is never guessed what was meant"""
    try:
        return bool([seconds(s) for s in texts])
    except ValueError:
        return False


def typed(path):
    """the text of a file that somebody may have edited by hand. An old editor saves it in letters of its own: a guess which ones would spoil names"""
    path = Path(path)
    marks = (codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)
    try:
        return path.read_text(encoding="utf-16" if path.read_bytes()[:2] in marks else "utf-8-sig")
    except UnicodeDecodeError:
        raise SystemExit(f"The letters in {path} can't be read. Open it, choose Save as, set the encoding to UTF-8 and save it under the same name.") from None


def _words(name):
    return re.sub(r"[_\-.]+", " ", name.lower())


def guess_role(name):
    n = _words(name)
    return next((r for r, p in GUESS if re.search(p, n)), "voice")


def pretty(stem):
    stem = re.sub(r"([\s_\-]+ch\d+)?[\s_\-]+start[\s_\-]+\d{6}[\s_\-]+\d{4,6}$", "", stem, flags=re.I)  # a mixer's channel, day and time
    # a day and a time behind a name. Before the rule for one long number at the end, which would leave half of it
    stem = re.sub(r"(?<=[^\s_\-])[\s_\-]+(\d{8}|\d{6})[\s_\-]+(\d{6}|\d{4})$", "", stem)
    s = re.sub(r"^[\s#]*(track|ch|channel|audio)?[\s_\-#]*\d+[\s_\-.]*", "", stem, flags=re.I)
    s = re.sub(r"\s+\d{4}(?=\s*\[\d{4}-)", "", s)  # Ableton's take number
    s = re.sub(r"[\s_\-]*(\[?\d{4}[-_ ]\d\d[-_ ]\d\d.*|\d{5,})$", "", s)
    return re.sub(r"[_]+", " ", s).strip() or stem


def one_take(tracks):
    """
    Some mixers make a new set of files each time record is pressed, with the date and the time in the names:
    Anna_Ch8_Start_060130_1003.wav, Anna_Ch8_Start_060130_1021.wav. Read together, every take would be a singer of its own. takes.join()
    puts them together when it can read the names; this stops for the ones it can't.
    """
    stamp = re.compile(r"\d{6,}(?:[-_. :]+\d+)*|\d+(?:[-_. :]+\d{2,})+")
    takes = {}
    for t in tracks:
        found = [m for m in stamp.finditer(Path(t.label).stem) if sum(c.isdigit() for c in m[0]) >= 6]
        if found:
            takes.setdefault(stamp.sub("*", Path(t.label).stem), set()).add(found[-1][0])
    many = [v for v in takes.values() if len(v) > 1]
    if len(many) > 1:
        when = sorted(set().union(*many))
        raise SystemExit(
            f"These files are {len(when)} takes: the mixer made a new set of files each time record was pressed ({', '.join(when[:6])}). "
            "Only one take can be read at a time. Put the files of one take into a folder of their own and give that folder."
        )
    return tracks


def is_track(p):
    return p.suffix.lower() in audio.READABLE and not p.name.startswith(".")


def channels(path):
    """0 for a file that can't be read: it may be one that nobody uses, and a file that is used says so later"""
    try:
        return audio.info(path)[2]
    except sf.LibsndfileError:
        return 0


def stop_at_broken(files):
    bad = [nfc(Path(f).name).strip() for f in files if not channels(f)]
    if bad:
        raise SystemExit("\n".join(f"{name} {BROKEN}" for name in bad))


def find_tracks(source, broken=False):
    """
    a folder of one file per track, or one file with many channels. Stops at a file that can't be read, but not at a click or a room microphone:
    nobody opens those. broken: that one is a track like the others
    """
    source = Path(source)
    if source.is_file():
        if not is_track(source) and not channels(source):  # from a phone, a video or a zip: copying it again wouldn't help
            raise SystemExit(
                f"{source.name} is not wav, aif or flac. This check needs one track per microphone or instrument: a folder with one such file for "
                "each, or one file with many channels. A finished mix can't show who was off."
            )
        stop_at_broken([source])
        n = channels(source)
        if n < 3:
            raise SystemExit(
                f"{source.name} has {n} channel(s), so it is a finished mix. This check needs one track per "
                "microphone or instrument. A finished mix can't show who was off."
            )
        return [Track(source, c, "voice", f"Channel {c + 1}", f"channel {c + 1}") for c in range(n)]
    out = by_file(source)
    if not broken:
        stop_at_broken(t.path for t in out if t.role != "skip")
    many = [channels(t.path) for t in out]
    wide = [t.path.name for t, n in zip(out, many) if n > 2]
    if len(wide) > 1:
        raise SystemExit(
            f"{len(wide)} files in {source} have many channels each: {', '.join(wide[:4])}. Only one such file can be read at a time. "
            "If they are parts of one recording, put them together into one file first. Then give that file."
        )
    if len(out) == 1 and many[0] > 1:  # one file with many channels, or a finished mix
        return find_tracks(out[0].path)
    return out


def by_file(source):
    """every file of a folder as one track, whatever is in it"""
    files = sorted(filter(is_track, Path(source).iterdir()))
    if not files:
        raise SystemExit(f"No audio tracks in {source}. Export one file per microphone or instrument (wav, aif or flac).")
    names = [pretty(nfc(p.stem)) for p in files]
    return [Track(p, None, guess_role(name), name, nfc(p.name).strip()) for p, name in zip(files, names)]


def known_tracks(source):
    """
    what setup.txt may name. A file is always one of them: a report of an older version can have a mix or a file with many channels as one track,
    and it stays as it is. find_tracks() stops for those before a new setup.txt is written
    """
    if Path(source).is_file():
        return find_tracks(source)
    out = by_file(source)
    return out + (find_tracks(out[0].path) if len(out) == 1 and channels(out[0].path) > 2 else [])


def loudness(tracks, step=0.5):
    """dB of every track, every half second"""
    rows = []
    for t in tracks:
        r = []
        with sf.SoundFile(str(t.path)) as f:
            n = int(f.samplerate * step)
            for b in f.blocks(blocksize=n * 120, dtype="float32", always_2d=True, fill_value=0):
                x = b.mean(1) if t.channel is None else b[:, t.channel]
                x = x[: len(x) // n * n].reshape(-1, n)
                r.append(10 * np.log10((x**2).mean(1) + 1e-12))
        rows.append(np.concatenate(r) if r else np.zeros(0))
    m = max(map(len, rows))
    return np.stack([np.pad(r, (0, m - len(r)), constant_values=-120) for r in rows])


def write(path, setup, note=""):
    w = max((len(t.label) for t in setup.tracks), default=0)
    lines = [HEAD + (f"#\n# {note}\n" if note else ""), "[tracks]"]
    ask = lambda x: [f"{ASK}{x.ask}"] if x.ask else []
    for t in setup.tracks:
        lines += [*ask(t), f"{t.label:{w}} = {t.role}, {t.name}"]
    lines += ["", "[songs]"]
    for s in setup.songs:
        lines += [*ask(s), f"{clock(s.start)}-{clock(s.end)} {s.title}" + (f" {{{s.beats}}}" if s.beats != 4 else "")]
    lines += ["", "[stream]", str(setup.stream or ""), ""]
    Path(path).write_text("\n".join(lines), encoding="utf-8")


def load(path, source, guesses=False, mix=True):
    """guesses: read a file that nobody has looked at yet, with names that end in a question mark. mix=False: the finished mix in it isn't
    needed, so it doesn't matter when it is gone, as one on a USB drive is by the next week"""
    source = Path(source)
    known = {t.label: t for t in known_tracks(source)}
    s, part, ask, used = Setup(), None, "", {}
    for n, raw in enumerate(typed(path).splitlines(), 1):
        line = raw.strip()
        named = part == "tracks" and nfc(line.rpartition(" = ")[0].strip()) in known  # a file can be called "#1 Anna.wav"
        if not line or line.startswith("#") and not named:
            ask = line[len(ASK) :] if line.startswith(ASK) else ask
            continue
        if re.fullmatch(r"\[\w+\]", line):
            part = line[1:-1].lower()
        elif part == "tracks":
            left, _, right = line.rpartition(" = ")
            if not left:
                raise SystemExit(f"setup.txt line {n}: write it as: 01 Maria.wav = voice, Maria, with a space on both sides of the =.")
            role, _, name = right.partition(",")
            t, role = known.get(nfc(left.strip())), role.strip().lower()
            if t is None:
                raise SystemExit(f"setup.txt line {n}: there is no track called \"{left.strip()}\".")
            if role not in ROLES:
                raise SystemExit(f"setup.txt line {n}: \"{role}\" is not a role. Use one of: {', '.join(ROLES)}.")
            if role != "skip" and used.setdefault(t.label, n) != n:
                raise SystemExit(
                    f"setup.txt line {n}: {t.label} is on line {used[t.label]} already. If one of the two lines is about another file, write the name of "
                    'that file. If two people share this microphone, keep one line with one name for both, such as "Anna and Ben".'
                )
            name = nfc(name.strip()) or t.name
            if name.endswith("?") and not guesses:
                raise SystemExit(f"setup.txt line {n}: is {t.label} really {name} Take the question mark away if it is, or write the right name.")
            s.tracks.append(Track(t.path, t.channel, role, name, t.label, ask if name.endswith("?") or role == "skip" else ""))
        elif part == "songs":
            m = re.match(r"([\d:.]+)\s*[-–]\s*([\d:.]+)\s*(.*)", line)
            if not m or not is_time(m[1], m[2]):
                raise SystemExit(f"setup.txt line {n}: write a song like this: 2:40-6:10 Title")
            b = re.search(r"\s*\{(\d+)\}\s*$", m[3])
            title = nfc(m[3][: b.start()] if b else m[3])
            s.songs.append(Song(seconds(m[1]), seconds(m[2]), title.strip() or "Song", int(b[1]) if b else 4, ask, n))
            if s.songs[-1].end - s.songs[-1].start < 10:
                raise SystemExit(f"setup.txt line {n}: this song is shorter than 10 seconds. Check the times.")
        elif part == "stream":
            p = Path(unquoted(line)).expanduser()  # Windows puts quotes around a path that is copied
            p = p if p.is_absolute() else (source if source.is_dir() else source.parent) / p
            if mix and not p.is_file():
                raise SystemExit(f"setup.txt line {n}: the stream file is not there: {p}")
            s.stream = p if p.is_file() else None
        ask = ""
    names = [t.name for t in s.tracks if t.role not in ("drums", "skip")]
    twice = {n for n in names if names.count(n) > 1}
    if twice:
        raise SystemExit(f"setup.txt: two tracks have the same name: {', '.join(sorted(twice))}. Give each its own.")
    if not s.songs:
        raise SystemExit("setup.txt has no songs. Add at least one line under [songs], like 2:40-6:10 Title")
    return s


def in_time(setup):
    """
    stops at typing mistakes in the times: a song after the end of the recording would be checked as a silent one, and where two songs overlap
    every note would count twice. Only for a new check, so that one old service can't block the whole site
    """
    use = [t.path for t in setup.tracks if t.role != "skip"]  # a skipped file may be a broken one
    stop_at_broken(use)  # find_tracks() only guessed the roles
    end = max((audio.info(f)[0] for f in use), default=0)
    for s in setup.songs:
        if end and s.start >= end:
            raise SystemExit(f"setup.txt line {s.line}: this song starts at {clock(s.start)}, but the recording ends at {clock(end)}. Check the times.")
    last = None  # the song that ends last so far
    for s in sorted(setup.songs, key=lambda s: s.start):
        if last and last.end - s.start > OVERLAP:
            raise SystemExit(
                f"setup.txt line {s.line}: this song starts at {clock(s.start)}, but the one on line {last.line} ends at {clock(last.end)}. "
                "Check the times: where two songs overlap, every note would be counted twice."
            )
        last = s  # none is shorter than what two may share, so it ends after all before it
