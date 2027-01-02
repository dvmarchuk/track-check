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
    now = {t.label: audio.fingerprint(t.path) for t in setup_file.known_tracks(source)}
    if all(now.get(label) == f for label, f in was.items()):
        return ""
    joined = Path(source) == report / "joined"  # one more take changes every file in there, see takes.py
    return "some" if joined or set(was.values()) & set(now.values()) else "all"


def stop_at_another(report, source, way=""):
    """before a check: last week's names and song times must not be used for another recording in the same folder"""
    try:
        found = setup_file.finished(report)
    except (OSError, ValueError):  # none yet, or a run broke off while it was written: this run makes it again
        return
    if sound(found, source, report) == "all":
        raise SystemExit(
            f"Another recording is in {source} now, and the report in {report} belongs to the one before. "
            f"Give the new recording a folder of its own{way}.\n"
            "If it is the same recording and every track was exported again, delete results.json in the folder of the report and run this again."
        )


def load(found, report, source, label, more=""):
    """setup.txt as it was in the check, or a stop: the notes in results.json would land on other sound or on another person's page"""
    try:
        other = sound(found, source, report)
        setup = None if other else setup_file.load(report / "setup.txt", source, mix=False)
    except SystemExit as e:
        raise SystemExit(f"\"{label}\" ({report}): {e}") from None
    if other == "all":
        raise SystemExit(f"Another recording is in {source} now, not the one that was checked as \"{label}\". Put the old tracks back there.{more}")
    if other:
        raise SystemExit(f"Some tracks of \"{label}\" are not the ones that were checked any more. Run analyze.py again, then this.")
    src, was = Sources(setup), found.get("sources")
    who = lambda S: [(s["name"], s["label"], s["role"], s["channel"]) for s in S]
    if who(was) != who(sources(src)) if was else found.get("tracks", src.names) != src.names:  # older reports have only the names
        raise SystemExit(f"The names, roles or order in setup.txt of \"{label}\" are not the ones that were checked. Run analyze.py again, then this.")
    return setup
