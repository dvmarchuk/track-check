#!/usr/bin/env python3
"""Makes a private site from finished reports: the leader hears everyone, each person hears only themselves. See README.md."""

import argparse
import sys
from pathlib import Path


def take_off(site, sure):
    """says what is due to be deleted, and deletes it only after a clear yes. Returns the names of the services that are gone"""
    now, soon = site.due()
    day = lambda d: f"{d:%B} {d.day}, {d.year}"
    for label, d in soon:
        print(f"Due soon: {label} leaves the site on {day(d)}.")
    if not now:
        return []
    print(f"\nDue to be deleted from the site, {site.days} days after they were added:")
    for label, d in now:
        print(f"  {label}, since {day(d)}")
    print("This deletes their sounds and pages from the site's upload folder. The reports and the tracks on this computer stay.")
    if not sure:
        try:
            said = input("Type delete to do it now, or press Enter to keep them for now: ") if sys.stdin.isatty() else None
        except EOFError:  # Windows calls it a terminal even when nobody can type there
            said = None
        if said is None:
            print("Nothing was deleted. Run this again with --delete-old to do it.\n")
            return []
        if said.strip().lower() != "delete":
            print("Nothing was deleted.\n")
            return []
    site.take_off([label for label, _ in now])
    return [label for label, _ in now]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("report", nargs="?", help="a report folder that analyze.py wrote; leave it out to build the site again")
    p.add_argument("--label", help='what to call this service on the site, such as "Sunday, January 6"')
    p.add_argument("--site", help='the folder of the site (default: "recordings site" next to the report)')
    p.add_argument("--new-link", metavar="NAME", help="make this person's old link stop working and give them a new one")
    p.add_argument("--notes", action="store_true", help="open the site on this computer to write notes to people, pinned to a moment in a song")
    p.add_argument("--permission", action="store_true", help="write a text to ask people first, in English and Russian, and stop")
    p.add_argument("--delete-old", action="store_true", help="delete what is due without asking (only with \"delete after\" in site.txt)")
    a = p.parse_args()
    from trackcheck import leader_notes, permission, website

    if not a.report and not a.site:
        p.error("give a report folder, or --site with the folder of a site you made before")
    folder = Path(a.site).expanduser().resolve() if a.site else Path(a.report).expanduser().resolve().parent / "recordings site"
    if not a.report and not a.permission and not (folder / "site.txt").is_file():
        p.error(f"there is no site in {folder}")
    if a.report and not (Path(a.report).expanduser() / "results.json").is_file():
        p.error(f"{a.report} is not a finished report. Run analyze.py first and give the folder it wrote")
    site = website.Site(folder)
    if a.permission:
        site.save()
        print("Send one of these to everyone you record, and wait for their yes. Change the words as you like:")
        for f in permission.write(folder, site.title, site.days):
            print(f"  {f}")
        return
    first = not site.services
    if a.report:
        site.add(a.report, a.label)
    if a.new_link:
        site.links[a.new_link] = site.links.get(a.new_link, 1) + 1
    gone = take_off(site, a.delete_old)
    for service in site.services:  # all of them before anything is written, so that a stop leaves the site as it was
        website.ready(*service)
    site.save()
    if not site.services:
        website.empty(site)
        print("Every service is deleted from the site, so there is nothing to put online. Take the old site off your host.")
        return
    people = website.build(site)
    if a.new_link and a.new_link not in people:
        print(f"Nobody on the site is called {a.new_link}. The names are: {', '.join(people)}")
    size = sum(f.stat().st_size for f in site.up.rglob("*") if f.is_file()) / 1e6
    print(f"\nThe site is ready: {len(site.services)} service(s), {len(people)} people, {size:.0f} MB")
    print(f"  Look at it here:       {folder / 'Open on this computer.html'}")
    print(f"  Put this online:       {site.up}")
    print(f"  The leader's password: {site.password}   (change it in site.txt)")
    if first:
        print(f'  Ask everyone first:    make_site.py --site "{folder}" --permission   writes a text for that')
    if gone:
        print(f"  Deleted from the site: {', '.join(gone)}. Put the site online again, and delete the older deployments on your host:")
        print("                         they still hold these recordings. The reports and the tracks on this computer are still there.")
    print("  Never put the folder around it online: it holds the password and the secret of the links.")
    if a.notes:
        print()
        leader_notes.serve(site, website.write)


if __name__ == "__main__":
    sys.exit(main())
