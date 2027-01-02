#!/usr/bin/env python3
"""Checks every singer and instrument in a multitrack recording. See README.md."""

import os

for _v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "VECLIB_MAXIMUM_THREADS"):
    os.environ.setdefault(_v, "1")  # songs run side by side instead

import argparse
import json
import sys
import time
from pathlib import Path


def moment(out, t):
    """prints everything that was heard within 4 seconds of a moment"""
    from trackcheck import check, note_name, report, setup_file, spell

    f = out / "results.json"
    if not f.exists():
        raise SystemExit("Run the check first.")
    r = json.loads(f.read_text(encoding="utf-8"))
    near = [i for i, s in enumerate(r["songs"]) if s["start"] - 4 <= t <= s["end"] + 4]
    if not near:
        raise SystemExit("No song at that time. Use the time in the recording, not in the stream.")
    lines = []
    for u in r["voice_notes"] + r["melody_notes"]:
        sure = ", short, not checked" if u["len"] < check.HELD else ", too unclear to call" if u["state"] == 2 else ""
        lines.append((u["a"], u["b"], u["who"], f"{note_name(u['target'], u['key'])} {u['off']:+.0f} cents{sure}"))
    for i in near:
        lines += [(c["s"], c["e"], "chord", spell(c["name"], c.get("key"))) for c in r["chords"][i]]
        for part in ("bass", "keys"):
            for q in r[part][i]["suspects"]:
                lines.append((q["t"], q["t"] + q["len"], part, f"{note_name(q['note'], q['key'])} doesn't fit"))
        print(f"{r['songs'][i]['title']}, key of {report.keys_named(r['songs'][i]['keys'], r['chords'][i])}")
    for a, b, who, what in sorted(lines):
        if b > t - 4 and a < t + 4:
            at = round(a, 2)
            print(f"  {setup_file.clock(at)}{f'{at % 1:.2f}'[1:]}  {b - a:4.1f} s  {who:14} {what}")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("tracks", nargs="?", help="folder with one file per microphone or instrument, or one many-channel wav")
    p.add_argument("--out", help="where the report goes (default: a folder next to the tracks)")
    p.add_argument("--demo", action="store_true", help="make a small recording with planted mistakes and check it")
    p.add_argument("--stream", help="the finished mix of the same service, to see how loud everyone was in it")
    p.add_argument("--no-piano-model", action="store_true", help="skip the optional piano model even if it is installed")
    p.add_argument("--workers", type=int, default=max(1, min(4, (os.cpu_count() or 2) - 1)), help="songs read side by side")
    p.add_argument("--at", metavar="TIME", help="after a run: print what was heard around a time, such as 12:40")
    a = p.parse_args()
    from trackcheck import audio, check, demo, intune, moved, one_step, report, setup_file, songs, takes, unchanged

    if a.demo:
        source = Path(a.out or "demo").resolve() / "tracks"
        out = source.parent / "report"
        if not (source / "truth.json").exists():
            print("Making the demo recording")
            demo.make(source)
        a.stream = a.stream or str(source / "stream.wav")
    elif not a.tracks:
        p.error("give the folder with the tracks, or --demo")
    else:
        source = Path(a.tracks).expanduser().resolve()
        if not source.exists():
            p.error(f"not found: {source}")
        out = Path(a.out).expanduser().resolve() if a.out else source.parent / f"{source.name if source.is_dir() else source.stem} report"
    if a.at:
        if not setup_file.is_time(a.at):
            p.error(f"--at needs a time in the recording, such as 12:40 or 1:02:40, not {a.at}")
        return moment(out, setup_file.seconds(a.at))
    try:
        out.mkdir(parents=True, exist_ok=True)
    except OSError:  # a drive that is locked, or the top of one, where a folder beside the tracks is not allowed
        raise SystemExit(
            f"The folder for the report can't be made here: {out}\nCopy the tracks to this computer and give that folder. Or name a folder for the "
            'report with --out "FOLDER", every time you run this.'
        ) from None
    conf = out / "setup.txt"
    stream_file = Path(a.stream).expanduser().resolve() if a.stream else None
    folder, source = source, takes.join(source, out / "joined") or source
    unchanged.stop_at_another(out, source, ", or name another folder for its report with --out")
    news = moved.follow(conf)
    if not conf.exists():
        tracks = setup_file.one_take(setup_file.find_tracks(source))
        print(f"{len(tracks)} tracks found. Looking for the songs.")
        many = "This file doesn't name its channels, so every channel is set to voice: fix the roles and names."
        s = setup_file.Setup(tracks, songs.find(tracks), stream_file)
        setup_file.write(conf, s, many if tracks[0].channel is not None else "")
        if not a.demo:
            print(f"\nOpen this file, check who is who and where the songs are, then run the same command again:\n  {conf}\n")
            print(one_step.show(conf, source, folder=folder))
            return
    elif news:
        print("\nThe files in the folder changed since setup.txt was written.", *news, sep="\n  ")
        print(f"\nLook at this file, then run the same command again:\n  {conf}\n")
        moved.seen(conf)
        print(one_step.show(conf, source, stream=stream_file, folder=folder))
        return
    setup = setup_file.load(conf, source, mix=not stream_file)
    setup_file.in_time(setup)
    if stream_file:
        setup.stream = stream_file
        if not setup.stream.is_file():
            p.error(f"not found: {setup.stream}")
    more = one_step.left_out(setup, source, folder=folder)
    if more:
        print(more)
    t = time.time()
    src, songs, offsets, stream = check.analyze(setup, out / "cache", a.workers, not a.no_piano_model)
    print("Judging the notes and writing the report")
    found = check.judge(setup, src, songs, out / "cache")
    if report.tuned_by(found):
        print(report.tuned_by(found))
    found["levels"], found["tracks"] = check.mix_levels(src, songs), src.names
    found["sources"] = unchanged.sources(src)
    found["source"], found["stream"] = str(source), {"file": str(stream), "offsets": offsets, "fingerprint": audio.fingerprint(stream)} if stream else None
    intune.clips(out, songs, found, check.R24)
    pages = report.write_all(out, setup, src, songs, offsets, stream, found)
    takes.checked(out)
    print(f"Done in {time.time() - t:.0f} seconds:")
    for f in pages:
        print(f"  {out / f}")


if __name__ == "__main__":
    from trackcheck import run

    sys.exit(run(main))
