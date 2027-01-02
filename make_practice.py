#!/usr/bin/env python3
"""
Practice pages from a finished report: one page for every singer and song. Line by line: listen to yourself in tune, sing it alone into the
phone, see your own dots. The microphone only works when the page comes from a web address that starts with https.
"""

import argparse
import sys
from pathlib import Path

import numpy as np


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("report", help="the report folder that analyze.py wrote")
    p.add_argument("--who", action="append", help="only this singer (may be given more than once)")
    p.add_argument("--song", type=int, action="append", help="only this song, counted from 1")
    p.add_argument("--words", help="""a folder with the words as text files, "1.txt" for the first song, every verse
                   and chorus once. Without them no words are shown, because a computer alone gets too many wrong""")
    p.add_argument("--notes", help="""a JSON list of voice notes to use instead of the ones in results.json, for example after a second check
                   ("state": 0 fine, 1 off, 2 too unclear to call)""")
    p.add_argument("--with", dest="around", choices=["band", "everyone"], help="""add a button that plays the instruments ("band"), or the
                   instruments and the other singers ("everyone"). Left out, a page holds nothing but the singer's own voice""")
    p.add_argument("--language", help="the language of the songs, such as en or ru. Better given: close languages get mixed up")
    p.add_argument("--model", default="small", help="the faster-whisper model, its name or folder (default: small)")
    a = p.parse_args()
    from trackcheck import check, practice, practice_page, setup_file, takes, unchanged, words
    from trackcheck.check import R24

    report = Path(a.report).expanduser().resolve()
    if not (report / "results.json").is_file():
        p.error(f"{report} is not a finished report. Run analyze.py first and give the folder it wrote")
    if takes.unchecked(report):
        raise SystemExit("The files of this recording were changed after the check. Run analyze.py again, then this.")
    found = setup_file.finished(report)
    if a.notes:
        found["voice_notes"] = check.json.loads(Path(a.notes).read_text(encoding="utf-8"))
    setup = unchanged.load(found, report, Path(found["source"]), report.name)
    mix = Path(found["stream"]["file"]) if found.get("stream") else None  # as it was in the check, so that its cache fits
    setup.stream = mix if mix and mix.is_file() else None
    src, songs, _, _ = check.analyze(setup, report / "cache", 1, found.get("piano", True))
    singers = [t.name for t in src.voices]
    a.who = [setup_file.nfc(w) for w in a.who or []]
    for w in a.who:
        if w not in singers:
            p.error(f"nobody is called {w}. The singers are: {', '.join(singers)}")
    model = None
    if a.words:
        from faster_whisper import WhisperModel

        model = WhisperModel(a.model, compute_type="int8")
    out = report / "practice"
    out.mkdir(exist_ok=True)
    for i, (s, r) in enumerate(zip(setup.songs, songs)):
        if a.song and i + 1 not in a.song:
            continue
        C = np.asarray(r["clean"][: len(singers)], np.float32) / 32767
        N = [u for u in found["voice_notes"] if u["song"] == i]
        heard = None
        sheet = Path(a.words) / f"{i + 1}.txt" if a.words else None
        if sheet and sheet.is_file():
            H, lang = {}, a.language
            for w, x in zip(singers, C):
                print(f"{s.title}: reading the words of {w}")
                H[w], lang = words.transcribe(model, words.audio_16k(x), lang, r["start"])
            on = {w: words.active(x, r["start"], R24) for w, x in zip(singers, C)}
            heard = words.fit(setup_file.typed(sheet), H, on)
        T, g, end = list(C), None, r["start"] + C.shape[1] / R24
        if a.around:
            T += [src.one(t, r["start"], end, R24)[: C.shape[1]] for t in src.single[len(singers) :]]
            T += [src.drum_sum(r["start"], end, R24)[: C.shape[1]]] if src.drums else []
            g = practice.gains(T, src.roles, R24)
        for j, w in enumerate(singers):
            if a.who and w not in a.who:
                continue
            around = None
            if a.around:
                k = [q for q in range(len(T)) if q != j and (a.around == "everyone" or q >= len(singers))]
                around = practice.mix([T[q] for q in k], [src.roles[q] for q in k], R24, g=g[k]) if k else None
            d = practice_page.song(s.title, w, C[j], r["start"], N, found["tuning"], heard, around, s.start)
            if not d["lines"]:
                continue
            f = out / practice_page.name(i, j)
            f.write_text(practice_page.page(d), encoding="utf-8")
            print(f"  {s.title}, {w}: {f}  {f.stat().st_size / 1e6:.1f} MB")
    print("Run make_site.py again: every singer finds their own practice pages on their own page there.")


if __name__ == "__main__":
    from trackcheck import run

    sys.exit(run(main))
