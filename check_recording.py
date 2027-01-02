#!/usr/bin/env python3
"""
Before the service: record one minute with everyone singing and playing, export it like the real one, and run this on the folder.
It says which microphone is silent, too loud, cutting out or on the wrong channel, while there is still time to fix it.
"""

import argparse
import sys
from pathlib import Path


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("recording", help="the folder with one file per microphone, or one file with many channels")
    p.add_argument("--last", help="the folder of an earlier recording, to see whether a track is missing now")
    a = p.parse_args()
    from trackcheck import recording, setup_file

    for f in filter(None, (a.recording, a.last)):
        if not Path(f).expanduser().exists():
            p.error(f"not found: {f}")
    last = [t.name for t in setup_file.find_tracks(Path(a.last).expanduser(), broken=True) if t.role != "skip"] if a.last else []
    facts, notes = recording.check(setup_file.one_take(setup_file.find_tracks(Path(a.recording).expanduser(), broken=True)), last)
    print(recording.text(facts, notes))
    return any(n["bad"] for n in notes)


if __name__ == "__main__":
    from trackcheck import run

    sys.exit(run(main))
