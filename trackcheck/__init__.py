"""Checks singers and instruments one by one from a multitrack recording."""

import sys

VERSION = "1.2"
for _s in (sys.stdout, sys.stderr):  # on Windows a name in another alphabet stops the program when its output goes to a file or to Claude
    if hasattr(_s, "reconfigure") and not _s.isatty():
        _s.reconfigure(encoding="utf-8", errors="replace")
NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
FLAT_NAMES = {"A#": "Bb", "D#": "Eb", "G#": "Ab", "C#": "Db", "F#": "Gb"}
MAJOR = (0, 2, 4, 5, 7, 9, 11)


def note_name(midi, key=None):
    """60 -> C4. In a flat key the black keys are written as flats."""
    m = int(round(midi))
    return spell(NOTE_NAMES[m % 12], key) + str(m // 12 - 1)


def spell(name, key):
    """F#m7/C# or A#: use flats when the key has flats (F, Bb, Eb, Ab, Db), and for the usual borrowed notes in C and G."""
    use = FLAT_NAMES if key in (5, 10, 3, 8, 1) else {0: ("A#", "D#", "G#"), 7: ("A#",)}.get(key, ())
    for sharp in use:
        name = name.replace(sharp, FLAT_NAMES[sharp])
    return name
