# For Claude: checking a multitrack recording

The person usually wants one thing: point you at a folder of tracks and hear what each singer and player should work on. They may not
write code. Explain in plain words, not in cents and decibels alone.

## Steps

1. Set up once: `python3 -m venv venv && venv/bin/pip install -r requirements.txt` (Windows: `py -m venv venv`, `venv\Scripts\pip`).
   Ask before installing `requirements-piano.txt`: it is a multi-gigabyte download, and worth it only if they care about passing chords.
2. Check the input: one file per mic or instrument, all the same length, or one file with many channels. A stereo mix can't show who was
   off: say so and stop.
3. `venv/bin/python analyze.py "FOLDER"` (add `--stream FILE` if they have the finished mix). The first run writes `setup.txt` and stops.
4. Fix `setup.txt` with them. Ask who sings on which track if the file names don't say it. Never guess a person's name. Song times are a
   guess: a song that is very long is probably two, a stretch of talking with a pad under it isn't a song. A line that starts with `# ?` is a
   question about the line below it. A name that ends in `?` stops everything until they say who it is: ask, don't decide.
   When files of a mixer's takes were added, taken away or renamed later, it stops once more and says what changed: go through that with them too.
5. Run the same command again, in the background if the recording is long (about a third of the length of the songs on 4 cores). Finished
   songs are cached.
6. Read `results.json` and look closer before you report:
   - `--at TIME` (time in the recording, not in the stream) prints what everyone did around a moment.
   - A bass or keys moment that returns in the other verses at the same place is meant. Compare the verses.
   - A walk-up, a slide, a color note (flat five, sharp nine) or a borrowed chord is not a mistake. Say "worth a listen", not "wrong".
   - One singer off nearly all the time by the same amount: suspect the track (wrong speed, pitch effect) before the person.
   - Under about 15 held notes, don't judge a singer.
   - A computer picked the marks and nobody has listened. Say so, and have them play a note before anyone is told. Hollow dots are notes it
     couldn't call: they aren't counted, so don't report them as off.
   - Don't rank the singers. The page says who really stands apart, if anyone does.
   - Don't add a "worst note" or "worst song" of your own: picked from a few misses, it is nearly always luck. The pages say it when it is real.
   - Many misses of two singers at the same moments can mean one mic hears the other.
7. Give them the paths of the pages and a short summary: the one or two things to work on per page, and what you are not sure of.

From the second service on, `new_service.py "FOLDER ON THE DRIVE" --site "SITE FOLDER" --label "..."` does all of this in one step. When it says that no site
was found and they have one, stop it, delete the `setup.txt` it wrote (unless somebody corrected it) and give the right
`--site`: the names would be missing and everybody would get another link. Without a terminal it stops after
writing `setup.txt`: go through it with them, every song's start and end too, then run the same command with `--yes`.

## Before a service

`venv/bin/python check_recording.py "FOLDER"` on one minute of soundcheck names silent, clipping, cutting out, doubled and missing tracks. Offer it
when a recording turned out to have such a fault, and say which track it was.

## If they want a site for the team

`venv/bin/python make_site.py "REPORT FOLDER" --label "Sunday, January 6"` adds a finished report to `recordings site` (README: "A private site
for the whole team"). Ask who leads, and check the names first: each name is one person with one link, and the same person needs the same name
in every service. All drum tracks together are one person too, called Drums unless every one of them has the drummer's name: ask for it when drummers
take turns. A new service goes on top and counts as the latest: when it is an older one, move its line down in `site.txt`. Show them `Open on this computer.html` before anything goes online. Put it online only when they say so, only the `upload`
folder, and on their own account. Vercel Drop needs no tools; with the Vercel CLI, run `vercel deploy --prod` inside `upload`, in the same
project every time. Notes to people: `make_site.py --site "SITE FOLDER" --notes` opens the site on their computer with a button to write them, or add lines to `notes.txt`. Write only
what the leader says, in their words. Russian pages: `languages = English, Russian` in `site.txt`. Practice pages: `make_practice.py "REPORT FOLDER"`, then `make_site.py` again. Both stop when `setup.txt` or a track was changed after the check: run
`analyze.py` first. Add `--words` only with lyrics they give you, and `--with` only
when the leader asks for it: it puts other people's voices on a singer's page. What a person sends back (could they hear themselves, a wrong mark) is pasted in on the `--notes` page or added to `answers.txt`; whether
a mark goes is the leader's call, not yours. `--permission` writes a text to ask people first: offer it before the first upload, in any case. Turn on `delete after`
only when they ask, and never add `--delete-old` by yourself. Who sings which part is read from the recording: ask, don't tell. Never show or send the password or a personal link to anyone but the person you work for.

## Rules

- Recordings, reports, names and results stay on their computer. Don't commit, upload or publish them unless they ask. The singers' page
  names people: remind them to think about who sees it.
- Don't assume pronouns for the singers.
- After changing code, run `venv/bin/python -m pytest tests` (two to three minutes). The demo has planted mistakes with known answers.

## Code map

`analyze.py` command line. `trackcheck/setup_file.py` setup.txt. `unchanged.py` whether it and the tracks are still what was checked. `songs.py`
where the songs are. `takes.py` the files of a mixer that starts new ones at every press of record. `moved.py` brings setup.txt along when those
files change later. `audio.py` reading, clips, lining up the stream. `bleed.py` other
sources out of each mic. `pitch.py` held notes of one voice. `notes.py` notes of instruments and their exact start. `rhythm.py` tempo, beat,
early or late. `chords.py` chord names. `levels.py` loudness in the mix. `check.py` runs all of it per song with a cache, then judges.
`meant.py` whether a far note was another note that was meant. `second.py` the second look at every note
that seems off. `fair.py` what the numbers may say: who stands apart, the range of a percentage, what misses have in common, when it isn't luck. `spots.py`
the same spot off every time a part comes back. `together.py` starts and ends that singers share. `report.py` the pages. `make_site.py` and
`website.py` the private site, `website_page.py`, `site.css` and `site.js` what it looks like. `russian.js` puts the pages into Russian with the sentences of `russian.txt`: after changing a text on a page, add its line there. `leader_notes.py` notes pinned to a moment. `answers.py` what people send back. `overtime.py` the same song at two services.
`parts.py` who sings which part. `permission.py` the text to ask people. `one_step.py` what `new_service.py` needs: copying, names from last time. `intune.py` an off note again in tune. `practice_page.py`, `practice.py` and `words.py` the practice page, its mixes and the words on the notes (`make_practice.py`). `recording.py` the one minute check (`check_recording.py`). `demo.py` the made-up recording. Times inside are seconds in the
recording; pages show stream time when there is one.
