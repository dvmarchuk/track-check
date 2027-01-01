"""Are the tracks and setup.txt still what they were in the check? results.json keeps the tracks that were used under "sources"."""

from pathlib import Path

from . import audio, setup_file
from .check import Sources


def sources(src):
    """for results.json: every track that is used, in order, and what tells its sound apart"""
    return [dict(name=t.name, label=t.label, role=t.role, channel=t.channel, fingerprint=audio.fingerprint(t.path)) for t in src.single + src.drums]


def sound(found, source, report):
    """Do the tracks that were checked sound different now? "" no, "some" a few were repaired, "all" it is another recording"""
    was = {s["label"]: s["fingerprint"] for s in found.get("sources", [])}  # older reports don't have it
    now = {t.label: audio.fingerprint(t.path) for t in setup_file.find_tracks(source)}
    if all(now.get(label) == f for label, f in was.items()):
        return ""
    joined = Path(source) == report / "joined"  # one more take changes every file in there, see takes.py
    return "some" if joined or set(was.values()) & set(now.values()) else "all"


def load(found, report, source, label, more=""):
    """setup.txt as it was in the check, or a stop: the notes in results.json would land on other sound or on another person's page"""
    other = sound(found, source, report)
    if other == "all":
        raise SystemExit(f"Another recording is in {source} now, not the one that was checked as \"{label}\". Put the old tracks back there.{more}")
    if other:
        raise SystemExit(f"Some tracks of \"{label}\" are not the ones that were checked any more. Run analyze.py again, then this.")
    setup = setup_file.load(report / "setup.txt", source)
    src, was = Sources(setup), found.get("sources")
    who = lambda S: [(s["name"], s["label"], s["role"], s["channel"]) for s in S]
    if who(was) != who(sources(src)) if was else found["tracks"] != src.names:  # older reports have only the names
        raise SystemExit(f"The names, roles or order in setup.txt of \"{label}\" were changed after the check. Run analyze.py again, then this.")
    return setup
