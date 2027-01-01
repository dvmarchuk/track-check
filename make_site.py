#!/usr/bin/env python3
"""Makes a private site from finished reports: the leader hears everyone, each person hears only themselves. See README.md."""

import argparse
import sys
from pathlib import Path


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("report", nargs="?", help="a report folder that analyze.py wrote; leave it out to build the site again")
    p.add_argument("--label", help='what to call this service on the site, such as "Sunday, January 6"')
    p.add_argument("--site", help='the folder of the site (default: "recordings site" next to the report)')
    p.add_argument("--new-link", metavar="NAME", help="make this person's old link stop working and give them a new one")
    p.add_argument("--notes", action="store_true", help="open the site on this computer to write notes to people, pinned to a moment in a song")
    a = p.parse_args()
    from trackcheck import leader_notes, website

    if not a.report and not a.site:
        p.error("give a report folder, or --site with the folder of a site you made before")
    folder = Path(a.site).expanduser().resolve() if a.site else Path(a.report).expanduser().resolve().parent / "recordings site"
    if not a.report and not (folder / "site.txt").is_file():
        p.error(f"there is no site in {folder}")
    if a.report and not (Path(a.report).expanduser() / "results.json").is_file():
        p.error(f"{a.report} is not a finished report. Run analyze.py first and give the folder it wrote")
    site = website.Site(folder)
    if a.report:
        site.add(a.report, a.label)
    if a.new_link:
        site.links[a.new_link] = site.links.get(a.new_link, 1) + 1
    site.save()
    people = website.build(site)
    if a.new_link and a.new_link not in people:
        print(f"Nobody on the site is called {a.new_link}. The names are: {', '.join(people)}")
    size = sum(f.stat().st_size for f in site.up.rglob("*") if f.is_file()) / 1e6
    print(f"\nThe site is ready: {len(site.services)} service(s), {len(people)} people, {size:.0f} MB")
    print(f"  Look at it here:       {folder / 'Open on this computer.html'}")
    print(f"  Put this online:       {site.up}")
    print(f"  The leader's password: {site.password}   (change it in site.txt)")
    print("  Never put the folder around it online: it holds the password and the secret of the links.")
    if a.notes:
        print()
        leader_notes.serve(site, website.write)


if __name__ == "__main__":
    sys.exit(main())
