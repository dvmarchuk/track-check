#!/usr/bin/env python3
"""
One step for a new service: from the USB drive with the tracks to the finished pages. It copies the tracks to this computer, looks for broken
microphones, takes the names and roles from the service before, asks you once whether they are right, checks every note and puts the
service on your private site. Nothing goes online unless you add --online. See README.md.
"""

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("tracks", help="the folder with one file per microphone or instrument, on the USB drive or on this computer")
    p.add_argument("--label", help='what to call this service, such as "Sunday, January 6" (default: its name on the site, or the day the files were made)')
    p.add_argument("--site", help='the folder of your site (default: "recordings site" next to the tracks, or else in the folder that keeps the recordings)')
    p.add_argument("--keep", help='the folder on this computer that keeps the recordings (default: where the last one is, or "Recordings")')
    p.add_argument("--stream", help="the finished mix of the same service, to see how loud everyone was in it")
    p.add_argument("--practice", action="store_true", help="make practice pages too (done by itself when the last service had them)")
    p.add_argument("--yes", action="store_true", help="you looked at setup.txt and it is right, so don't ask. The first run always asks or stops")
    p.add_argument("--online", action="store_true", help="put the site online at the end with the vercel program, if it is installed")
    p.add_argument("--no-piano-model", action="store_true", help="skip the optional piano model even if it is installed")
    a = p.parse_args()
    from trackcheck import moved, one_step, recording, setup_file, takes, unchanged, website

    source = Path(a.tracks).expanduser().resolve()
    if not source.exists():
        p.error(f"not found: {source}")
    stream = Path(a.stream).expanduser().resolve() if a.stream else None
    if stream and not stream.is_file():
        p.error(f"not found: {a.stream}")
    takes.look(source)  # says right away when this is not a recording with separate tracks
    last, keep, site = one_step.places(a.site, a.keep, source)
    label = a.label or one_step.day(source)
    say = lambda n, what: print(f"\n{n} of 5  {what}", flush=True)

    say(1, "The tracks")
    other = (Path.home() / "Recordings" / one_step.SITE).resolve()
    two = not a.site and not a.keep and other != site.resolve() and (other / "site.txt").is_file()
    unsure = two or not (site / "site.txt").is_file()  # is it the right one?
    if two:
        print(f'  Using the site in {site}.\n  There is another one in {other}. If you mean that one, stop here and add --site "{other}".')
    elif unsure:
        print(f'  No site found in {site}, so this starts a new one, without the names from before.')
        print('  If you have a site already, stop here and add --site "its folder".')
    tracks = one_step.bring(source, keep, label, stream=stream)
    report = tracks.parent / f"{tracks.name if tracks.is_dir() else tracks.stem} report"
    copied = tracks != source
    folder, tracks = tracks, takes.join(tracks, report / "joined") or tracks
    unchanged.stop_at_another(report, tracks, ", or another name with --label" if copied else "")
    T = setup_file.find_tracks(tracks)
    for line in recording.text(*recording.check(T, [])).splitlines():
        print(f"  {line}")

    say(2, "Who is on which track, and where the songs are")
    conf = report / "setup.txt"
    known = one_step.everybody(site, {t.label for t in T})
    news, looked = moved.follow(conf, last, known), conf.exists()
    new = [] if looked else one_step.write_setup(conf, tracks, last, stream, known)
    if news:
        print("  The files in the folder changed since setup.txt was written.", *news, sep="\n  ", end="\n\n")
    print(one_step.show(conf, tracks, new if last else (), stream=stream, folder=folder))
    if news or not looked or not a.yes and not (report / "results.json").exists():
        if unsure:  # --site alone would come too late now: a setup.txt that is there stays as it is
            print('\n  If you have a site in another folder, stop here. Delete this file, unless you have corrected it, and run the same command again')
            print(f'  with --site "its folder": then the names and roles come from there.\n  {conf}')
        try:
            if not sys.stdin.isatty():
                raise EOFError
            one_step.ask(conf, tracks, stream=stream, folder=folder)
            moved.seen(conf)
        except EOFError:  # nobody can type here
            moved.seen(conf)
            print(f"\nLook at this file and fix what is wrong:\n  {conf}\nThen run the same command again with --yes.")
            return 1

    say(3, "Every note, every singer. This takes about a third of the length of the songs")
    more = (["--stream", stream] if stream else []) + ["--no-piano-model"] * a.no_piano_model
    run("analyze.py", tracks, "--out", report, *more)
    say(4, "The pages")
    if a.practice or last and any((last / "practice").glob("*.html")):
        run("make_practice.py", report)
    here, at = website.Site(site), report.resolve()
    named = a.label or at not in [r for _, r in here.services] or here.replaced(at)  # a name it has on the site already stays, for the same recording
    run("make_site.py", report, *["--label", label] * bool(named), "--site", site)
    say(5, "Online")
    up, vercel = website.Site(site).up, shutil.which("vercel")
    if a.online and vercel:
        return subprocess.run([vercel, "deploy", "--prod", "--yes", *there(up)], cwd=up).returncode
    if a.online:
        print("  The vercel program is not installed, so this last step is yours.")
    print(f"  Look at the pages first. Then drop this folder on your host (README, \"Put it online\"):\n  {up}")


def there(up):
    """vercel.cmd can't start in a folder of another computer: Windows starts it in C:\\Windows then. For the others cwd is enough, and without
    quotes a & in the name would end the command"""
    return ["--cwd", str(up)] if str(up).startswith("\\\\") else []


def run(script, *args):
    r = subprocess.run([sys.executable, str(HERE / script), *map(str, args)], stdin=sys.stdin)
    if r.returncode:
        raise SystemExit(f"\n{script} stopped. Fix what it says and run the same command again: what is done already is kept.")


if __name__ == "__main__":
    from trackcheck import run as start

    sys.exit(start(main))
