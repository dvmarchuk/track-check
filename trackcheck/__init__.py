"""Checks singers and instruments one by one from a multitrack recording."""

import os
import sys

VERSION = "1.2"
WINDOWS = os.name == "nt"
for _s in (sys.stdout, sys.stderr):  # on Windows a name in another alphabet stops the program when its output goes to a file or to Claude
    if hasattr(_s, "reconfigure") and not (_s.isatty() and (_s.encoding or "").lower() in ("utf-8", "utf8")):  # Windows calls NUL a terminal too
        _s.reconfigure(encoding="utf-8", errors="replace")
NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
FLAT_NAMES = {"A#": "Bb", "D#": "Eb", "G#": "Ab", "C#": "Db", "F#": "Gb"}
MAJOR = (0, 2, 4, 5, 7, 9, 11)


def busy(e, then="run the same command again"):
    """what to say for a PermissionError. Windows lets nobody write, rename or delete a file while another program
    has it open. Elsewhere that is never the reason"""
    f = next((f for f in (e.filename2, e.filename) if f and os.path.lexists(f)), e.filename or "A file")
    if WINDOWS:
        why = f"Most likely another program has it open. Close it there and {then}. If no program has it open, this account has no right to change it, or "
        return f"{f} can't be opened or changed. {why}the drive is locked against writing (Windows says: {e.strerror})."
    mac = " On a Mac, look in System Settings, Privacy & Security, Files & Folders." if sys.platform == "darwin" else ""
    return f"{f} can't be opened or changed. This account has no right to do it ({e.strerror}). Allow it and {then}.{mac}"


def quoted(args):
    """on Windows a backslash right before the closing quote takes the quote along, and everything up to the next one"""
    return any(a.count('"') % 2 for a in args)


def run(main):
    """every program starts here"""
    if WINDOWS and quoted(sys.argv[1:]):
        raise SystemExit('Leave out the \\ right before a closing quote: "D:\\Sunday", and D:\\ without quotes for a whole drive.')
    try:
        return main()
    except PermissionError as e:
        raise SystemExit(busy(e)) from None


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
