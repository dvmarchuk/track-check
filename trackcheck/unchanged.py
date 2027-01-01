"""Is setup.txt still what it was in the check? results.json keeps the tracks that were used under "sources"."""

from . import audio, setup_file
from .check import Sources


def sources(src):
    """for results.json: every track that is used, in order, and what tells its sound apart"""
    return [dict(name=t.name, label=t.label, role=t.role, channel=t.channel, fingerprint=audio.fingerprint(t.path)) for t in src.single + src.drums]


def load(found, report, source, label):
    """setup.txt as it was in the check, or a stop: the notes in results.json would land on another person's page"""
    setup = setup_file.load(report / "setup.txt", source)
    src, was = Sources(setup), found.get("sources")
    who = lambda S: [(s["name"], s["label"], s["role"], s["channel"]) for s in S]
    if who(was) != who(sources(src)) if was else found["tracks"] != src.names:  # older reports have only the names
        raise SystemExit(f"The names, roles or order in setup.txt of \"{label}\" were changed after the check. Run analyze.py again, then this.")
    return setup
