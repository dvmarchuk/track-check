"""setup.txt: which track is what, where the songs are. Written on the first run, then corrected by a person."""

import re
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
              r"\bperc(ussion)?\b|\bcajon|\bshaker|барабан|кахон"),
    ("bass", r"\bbass|bass\b|\bбас\b"),
    ("melody", r"violin|\bviola|\bflute|\bsax|trumpet|\bhorn|clarinet|\boboe|\bcello|скрипк|флейт|саксофон|\bтруб"),
    ("keys", r"piano|\w*pno\b|\bkeys?\b|keyboard|\bep\b|rhodes|\bnord\b|synth|\borgan|\bpads?\b|пиан|клавиш|синтез|\bорган"),
    ("guitar", r"guitar|gtr|\be?ac(oustic)?\b|\belec|гитар"),
]
HEAD = """\
# Fix this file, then run the same command again.
#
# [tracks]  file = role, name
#   voice    one singer's microphone (the name is shown in the report)
#   keys     piano, electric piano, organ, synth: used for tuning, chords and wrong notes
#   guitar   guitar: timing and level only
#   bass     bass guitar or synth bass
#   drums    any drum track; several are added together
#   melody   an instrument that plays one note at a time, such as violin, flute or sax
#   skip     leave it out: click, talkback, room mics, a preacher, spare tracks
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


@dataclass
class Song:
    start: float
    end: float
    title: str
    beats: int = 4


@dataclass
class Setup:
    tracks: list = field(default_factory=list)
    songs: list = field(default_factory=list)
    stream: Path | None = None

    def role(self, *roles):
        return [t for t in self.tracks if t.role in roles]


def clock(t):
    t = max(0, t)
    h, m, s = int(t // 3600), int(t % 3600 // 60), int(t % 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def seconds(s):
    v = 0.0
    for p in s.strip().split(":"):
        v = v * 60 + float(p)
    return v


def guess_role(name):
    n = re.sub(r"[_\-.]+", " ", name.lower())
    return next((r for r, p in GUESS if re.search(p, n)), "voice")


def pretty(stem):
    s = re.sub(r"^\s*(track|ch|channel|audio)?[\s_\-]*\d+[\s_\-.]*", "", stem, flags=re.I)
    s = re.sub(r"\s+\d{4}(?=\s*\[\d{4}-)", "", s)  # Ableton's take number
    s = re.sub(r"[\s_\-]*(\[?\d{4}[-_ ]\d\d[-_ ]\d\d.*|\d{5,})$", "", s)
    return re.sub(r"[_]+", " ", s).strip() or stem


def one_take(tracks):
    """
    Some mixers make a new set of files each time record is pressed, with the date and the time in the names:
    Anna_Ch8_Start_060130_1003.wav, Anna_Ch8_Start_060130_1021.wav. Read together, every take would be a singer of its own.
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


def find_tracks(source):
    """a folder of one file per track, or one file with many channels"""
    source = Path(source)
    if source.is_file():
        n = audio.info(source)[2]
        if n < 3:
            raise SystemExit(
                f"{source.name} has {n} channel(s), so it is a finished mix. This check needs one track per "
                "microphone or instrument. A finished mix can't show who was off."
            )
        return [Track(source, c, "voice", f"Channel {c + 1}", f"channel {c + 1}") for c in range(n)]
    files = sorted(p for p in source.iterdir() if p.suffix.lower() in audio.READABLE and not p.name.startswith("."))
    if not files:
        raise SystemExit(f"No audio tracks in {source}. Export one file per microphone or instrument (wav, aif or flac).")
    out = []
    for p in files:
        name = pretty(p.stem)
        out.append(Track(p, None, guess_role(name), name, p.name))
    return out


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


def find_songs(tracks, step=0.5):
    """stretches of at least a minute where two or more instruments, or most of the singers, are on"""
    use = [t for t in tracks if t.role != "skip"]
    if not use:
        return []
    L = loudness(use, step)
    on = L > np.maximum(np.percentile(L, 97, axis=1) - 28, -65)[:, None]
    k = np.ones(int(4 / step))
    on = np.array([np.convolve(r, k, "same") >= 1 for r in on])
    band = np.array([t.role != "voice" for t in use])
    need = min(2, band.sum())
    music = on[band].sum(0) >= need if need else on.sum(0) >= max(1, len(use) // 2)
    runs, i = [], 0
    while i < len(music):
        if not music[i]:
            i += 1
            continue
        j = i
        while j < len(music) and music[j]:
            j += 1
        if runs and (i - runs[-1][1]) * step < 6:
            runs[-1][1] = j
        else:
            runs.append([i, j])
        i = j
    total = len(music) * step
    for shortest in (60, 15):
        good = [r for r in runs if (r[1] - r[0]) * step >= shortest]
        if good:
            break
    return [Song(max(0, a * step), min(total, b * step), f"Song {n + 1}") for n, (a, b) in enumerate(good)]


def write(path, setup, note=""):
    w = max((len(t.label) for t in setup.tracks), default=0)
    lines = [HEAD + (f"#\n# {note}\n" if note else ""), "[tracks]"]
    lines += [f"{t.label:{w}} = {t.role}, {t.name}" for t in setup.tracks]
    lines += ["", "[songs]"] + [
        f"{clock(s.start)}-{clock(s.end)} {s.title}" + (f" {{{s.beats}}}" if s.beats != 4 else "") for s in setup.songs
    ]
    lines += ["", "[stream]", str(setup.stream or ""), ""]
    Path(path).write_text("\n".join(lines), encoding="utf-8")


def load(path, source):
    source = Path(source)
    known = {t.label: t for t in find_tracks(source)}
    s, part = Setup(), None
    for n, raw in enumerate(Path(path).read_text(encoding="utf-8-sig").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if re.fullmatch(r"\[\w+\]", line):
            part = line[1:-1].lower()
        elif part == "tracks":
            left, _, right = line.rpartition(" = ")
            role, _, name = right.partition(",")
            t, role = known.get(left.strip()), role.strip().lower()
            if t is None:
                raise SystemExit(f"setup.txt line {n}: there is no track called \"{left.strip()}\".")
            if role not in ROLES:
                raise SystemExit(f"setup.txt line {n}: \"{role}\" is not a role. Use one of: {', '.join(ROLES)}.")
            s.tracks.append(Track(t.path, t.channel, role, name.strip() or t.name, t.label))
        elif part == "songs":
            m = re.match(r"([\d:.]+)\s*[-–]\s*([\d:.]+)\s*(.*)", line)
            if not m:
                raise SystemExit(f"setup.txt line {n}: write a song like this: 2:40-6:10 Title")
            b = re.search(r"\s*\{(\d+)\}\s*$", m[3])
            title = m[3][: b.start()] if b else m[3]
            s.songs.append(Song(seconds(m[1]), seconds(m[2]), title.strip() or "Song", int(b[1]) if b else 4))
            if s.songs[-1].end - s.songs[-1].start < 10:
                raise SystemExit(f"setup.txt line {n}: this song is shorter than 10 seconds. Check the times.")
        elif part == "stream":
            p = Path(line).expanduser()
            p = p if p.is_absolute() else (source if source.is_dir() else source.parent) / p
            if not p.is_file():
                raise SystemExit(f"setup.txt line {n}: the stream file is not there: {p}")
            s.stream = p
    names = [t.name for t in s.tracks if t.role not in ("drums", "skip")]
    twice = {n for n in names if names.count(n) > 1}
    if twice:
        raise SystemExit(f"setup.txt: two tracks have the same name: {', '.join(sorted(twice))}. Give each its own.")
    if not s.songs:
        raise SystemExit("setup.txt has no songs. Add at least one line under [songs], like 2:40-6:10 Title")
    return s
