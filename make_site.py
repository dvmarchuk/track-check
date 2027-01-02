#!/usr/bin/env python3
"""Makes a private site from finished reports: the leader hears everyone, each person hears only themselves. See README.md."""

import argparse
import os
import sys
import traceback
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


def stopped(new_link, gone, moved):
    """the last words when the site can't be made again: what is done all the same, what isn't, and what to do"""
    say, sure = [], moved is not None
    if gone and sure:
        say.append(f"Deleted from the upload folder all the same: {', '.join(gone)}.")
    if moved:
        say.append(f"The old link is gone from the upload folder all the same, and a new one is there, for: {', '.join(moved)}.")
    if say:
        say.append("Put the upload folder online again, and delete the older deployments on your host: they still hold the old recordings.")
    if gone and not sure:
        say.append(f"Nothing was deleted yet. Still on the site: {', '.join(gone)}.")
    if new_link and not sure:
        say.append(f"No link was changed yet. The old link of {new_link} still works.")
    elif new_link and new_link not in moved:
        say.append(f"Nobody on the site is called {new_link}, so no link was changed.")
    if say:
        say.append("If tracks are away, put them back, or take the line of that service out of site.txt.")
        say.append("Then run make_site.py again." if sure else "Then run the same command again.")
    return "\n".join(say)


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
    from trackcheck import busy, leader_notes, permission, setup_file, website

    if not a.report and not a.site:
        p.error("give a report folder, or --site with the folder of a site you made before")
    folder = Path(a.site).expanduser().resolve() if a.site else Path(a.report).expanduser().resolve().parent / "recordings site"
    if not a.report and not a.permission and not (folder / "site.txt").is_file():
        p.error(f"there is no site in {folder}")
    if a.report and not (Path(a.report).expanduser() / "results.json").is_file():
        p.error(f"{a.report} is not a finished report. Run analyze.py first and give the folder it wrote")
    site = website.Site(folder)
    if a.report and not a.permission:
        website.Site(folder).add(a.report, a.label)  # only to see whether it stops, before anything is changed
    if website.follow(site):  # before anything asks for the day a service was added
        site.save()
    if a.permission:
        if not site.conf.is_file():
            print(f"There was no site in {folder}, so a new one starts there. If you have one already, give its folder with --site.\n")
        site.save()
        files = permission.write(folder, site.title, site.days)
        print("Send one of these to everyone you record, and wait for their yes. Change the words as you like:")
        for f in files:
            print(f"  {f}")
        return
    first, was, links = not site.services, [r for _, r in site.services], dict(site.links)
    if a.new_link:
        a.new_link = setup_file.nfc(a.new_link.strip())
        site.links[a.new_link] = site.number(a.new_link) + 1
    gone = take_off(site, a.delete_old)
    if gone or a.new_link:  # catch_up() looks too, but not when nothing is known from the last time
        website.free(website.files(site))
    halfway = "It stopped halfway, so put nothing online before this has run to its end."
    try:
        moved, off = website.catch_up(site) or (None, [])
        if gone and moved is not None:  # also a service that was in site.txt and never in the upload folder
            website.put_away(site)
            site.save()
    except PermissionError as e:  # opened in this very moment
        raise SystemExit(f"{busy(e)}\n{halfway}") from None
    gone += [label for label in off if label not in gone]  # by hand in site.txt, or by the last run, which stopped halfway
    wait = moved is None and not first and (gone or a.new_link)  # site.txt says it only when it is done, so that it isn't forgotten
    site.news = [[a.new_link] * bool(a.new_link) if moved is None else moved, gone]
    report, fresh = Path(a.report).expanduser().resolve() if a.report else None, None
    if report and (report not in was or report in [r for _, r in site.services]):  # not the one that was deleted just now
        fresh = site.add(report, a.label)
    before = website.from_before(site, fresh) if fresh else 0
    if not site.services:
        had = gone or (site.up / "index.html").is_file()  # a site that only has its folder never was online
        if moved is None:
            website.free(website.files(site))
        website.empty(site)
        site.links = links
        site.save()
        if had:
            print("Every service is deleted from the site, so there is nothing to put online. Take the old site off your host.")
        else:
            print(f"There is no service on this site: {folder}")
            print('Add one with make_site.py "folder report", or give the folder of your real site with --site.')
        if a.new_link:
            raise SystemExit("No link was changed.")
        return
    try:
        for service in site.services:  # all of them before anything is cut, so that a stop leaves the rest of the site as it was
            website.ready(*service)
        if not wait:
            site.save()
        people = website.build(site)
    except BaseException as e:  # a full disk and Ctrl+C too
        e = SystemExit(busy(e)) if isinstance(e, PermissionError) else e
        last = halfway if website.halfway(site) else stopped(a.new_link, gone, moved)
        if wait and last == halfway:  # then the next run goes on from here
            site.save()
        if not last:
            raise e
        if not isinstance(e, SystemExit):
            traceback.print_exc()
        raise SystemExit(f"{e}\n\n{last}".strip()) from None
    if wait:
        site.save()
    try:
        now = website.Site(folder)  # cutting the sound takes a while, and somebody may have changed site.txt since
        if set(people) - set(now.links):
            for n in people:
                now.links.setdefault(n, now.number(n))  # so that everyone has a number to raise
            now.save()
    except SystemExit:  # a line is only half written. The next run does it
        pass
    if a.new_link and a.new_link not in people:
        print(f"Nobody on the site is called {a.new_link}, so no link was changed. The names are: {', '.join(people)}")
    new = [n for n in people if n in (moved or []) or n == a.new_link]
    nobody = [n for n in site.links if n not in people and n != a.new_link]  # kept: their old link must not work again if they come back
    size = sum(f.stat().st_size for f in site.up.rglob("*") if f.is_file()) / 1e6
    print(f"\nThe site is ready: {len(site.services)} service(s), {len(people)} people, {size:.0f} MB")
    print(f"  Look at it here:       {folder / 'Open on this computer.html'}")
    print(f"  Put this online:       {site.up}")
    print(f"  The leader's password: {site.password}   (change it in site.txt)")
    python = "venv\\Scripts\\python" if os.name == "nt" else "venv/bin/python"
    if first:
        print(f'  Ask everyone first:    {python} make_site.py --site "{folder}" --permission   writes a text for that')
    print(f'  The next service:      {python} new_service.py "folder on the USB drive" --site "{folder}" --label "its day"')
    if fresh and len(site.services) > 1:
        print(f"  Latest service:        {fresh}. It is new and on top, and the pages compare it with the one under it.")
        print("                         If it is older, move its line down under [services] in site.txt and run make_site.py again.")
    if before:
        print(f"  Written before:        notes.txt and answers.txt hold {before} line(s) for {fresh} from before. They are shown again.")
        print("                         Put # in front of them if they are about another service.")
    if new:
        print(f"  New link for:          {', '.join(new)}. The old one stops working once the site is online again and the older")
        print("                         deployments on your host are deleted.")
    if nobody:
        print(f"  Not on the site now:   {', '.join(nobody)}. They are only in site.txt, under [links]. That is fine for somebody who left.")
        print("                         If you corrected how the name is written, the old link stopped working: send that person the new one")
        print("                         from the leader's page.")
    if gone:
        print(f"  Deleted from the site: {', '.join(gone)}. Put the site online again, and delete the older deployments on your host:")
        print("                         they still hold these recordings. The reports and the tracks on this computer are still there.")
    print("  Never put the folder around it online: it holds the password and the secret of the links.")
    if a.notes:
        print()
        leader_notes.serve(site, website.write)


if __name__ == "__main__":
    from trackcheck import run

    sys.exit(run(main))
