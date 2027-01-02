# Track check

Give it a multitrack recording of a worship team or band, one track per microphone and instrument. It listens to every
singer and every player on their own and writes three pages you open in a browser, with short clips to play:

| Page | What it tells you |
|---|---|
| `singers.html` | How often each singer was off pitch, flat or sharp, on which notes, a dot for every held note, tap it to hear that note, spots that go off the same way every time the part comes back, the clearest spots to listen to, endings where the singers let go apart, how loud each voice was in the mix, and who was early or late |
| `instruments.html` | Drums: does the tempo hold. Bass and keys: moments that don't fit the song, early or late against the drums, tuning. Violin and other melody instruments: tuning, note by note. How loud each one was in the mix |
| `chords.html` | Every chord the keys and bass played, bar by bar, passing chords included |

Everything runs on your own computer. Nothing is uploaded. If you want, it also makes
a [private site](#a-private-site-for-the-whole-team) where the leader hears everyone and each person hears only themselves.

Each page is one file with its sounds inside. With many singers and songs `singers.html` gets big: about 16 MB for six singers and
17 minutes of music.

## What you need

- **A multitrack recording.** One file per microphone or instrument (wav, aif or flac), all starting at the same moment, or one
  file with many channels. Most digital mixers record this to a USB drive or a laptop. Record each channel before its effects and
  before its fader, with every singer on a separate track.
- A normal stereo recording won't work: all voices are mixed in it, so nobody can tell who was off.
- Python 3.10 to 3.13 ([python.org](https://www.python.org/downloads/)). Nothing else to install by hand.

## The easy way: let Claude run it

1. Download this page's files: the green **Code** button, **Download ZIP**, then unzip it.
2. Open that folder in [Claude Code](https://claude.com/claude-code).
3. Say: **check this recording: (the folder with your tracks)**

Claude sets it up, asks you who is on which track, runs the check, looks closer at the doubtful spots and sums it up.
`CLAUDE.md` tells it how.

## Run it yourself

Download and unzip it as above, and open a terminal in that folder.

Mac or Linux:

    python3 -m venv venv
    venv/bin/pip install -r requirements.txt
    venv/bin/python analyze.py --demo

Windows:

    py -m venv venv
    venv\Scripts\pip install -r requirements.txt
    venv\Scripts\python analyze.py --demo

On Windows, also type `venv\Scripts\python` wherever it says `venv/bin/python` below, and `venv\Scripts\pip` for `venv/bin/pip`.

`--demo` makes a small computer-made recording with mistakes put in on purpose and checks it, so you can see the pages before
you have a recording. They land in `demo/report`.

Then your own recording:

    venv/bin/python analyze.py "path/to/folder with tracks"

**The first run only writes `setup.txt`** (in a new folder next to your tracks) and stops. Open it and fix two things:

    [tracks]
    01 Maria.wav   = voice, Maria
    02 Track.wav   = voice, Daniel
    03 Bass DI.wav = bass, Bass
    04 Click.wav   = skip, Click

    [songs]
    2:40-6:55 First song
    7:10-11:32 Second song {3}

- **Tracks:** the role comes first, then the name for the report. Roles are `voice`, `keys`, `guitar`, `bass`, `drums`, `melody`
  (violin, flute, sax) and `skip`. Every file stands on one line. Two people who shared a microphone are one line with one name for both.
  A `melody` instrument is read from F#3 up, the F sharp below middle C. Low ones are read from about B1 up if the file or the name says
  what they are: cello, viola, tenor or baritone sax, trombone, bassoon, French horn or bass clarinet.
- **Songs:** start, end and title. The times it found are a first guess: look at every start and end, delete talking, and split two songs
  that came out as one. A line with `# ?` above a track or a song says what to look at. Add `{3}` for a song counted in three.

Some mixers start new files every time you press record. Give the folder as it is: files named like `Anna_Ch8_Start_060130_1003.wav` are put
together into one recording, and channels where nothing came in are left out. If you add, take away, repair or rename files there later, run the
same command again: the songs move with their take, new people and new takes get their lines in `setup.txt`, and it stops once and says what
changed, so that you can look at the names and the songs. Files that were only missing for a while get their names and titles back. The file as it was
before is kept as `setup.txt.before`, the next time as `setup.txt.before 2`, and so on.

**Run the same command again** and the three pages are written. Expect about a third of the length of the
songs, longer on an older computer. Fixing a name or a title and running again takes seconds, because finished work is kept.
Do that after every change in `setup.txt`: the site and the practice pages (further down) are only made from names that were checked.

### Every time after that: one step

Once you have a first report, and a site if you want one (further down), a new service takes one command. Give it the folder on the USB drive:

    venv/bin/python new_service.py "folder on the USB drive" --site "path/to/recordings site" --label "Sunday, January 13"

`make_site.py` prints this command with the real path of your site. Leave `--site` out if you have no site yet: then this starts one.

It copies the tracks to your computer, says which microphone was broken or too loud, takes the names and roles from the service before, finds the
songs, and stops **once** so you can look at the names and the songs. Then it checks every note and puts the service on your site. Press Enter
when the list is right, or open `setup.txt` and fix it first. A name spelled nearly like one from before (Keybord and Keyboard, Anna and Hanna) is
a question you answer with yes or no, because a wrong one would show one person's voice to another. Nothing is deleted from the drive, an older recording on your computer is never
written over, and nothing goes online by itself: add
`--online` if you have the `vercel` program, or drop the `upload` folder on your host as before.

If your computer always records into the same folder, give every recording a folder of its own first. The names and songs of a report belong to one
recording, so the check stops when it finds another one in that folder. If you move an older recording and its report away for that, write the new folder of
the report in `site.txt` and run `analyze.py` on the tracks where they are now. `make_site.py` stops when another recording is in the folder of a service.

### Two things that make it better

**Add the finished mix** (the recording of the stream) to see how loud everyone was in it. It doesn't have to start at the same moment,
and every song is found on its own when the recorder was stopped between two songs:

    venv/bin/python analyze.py "folder with tracks" --stream "stream.m4a"

Keep the mix on your computer, and give the one of every service a file name of its own. A mix that is gone or was written over since the check is
left out of the site, and the program says so.

**Install the piano model** if the chords matter to you. It is a big download, and passing chords come out much better:

    venv/bin/pip install -r requirements-piano.txt

### One minute before the service

A microphone that was off, too loud or on the wrong channel can't be repaired later. So record one minute with everyone singing and playing,
save it the way you save the real recording, and run:

    venv/bin/python check_recording.py "folder with that minute"

It takes seconds and says in plain words which microphone is silent, too loud, cutting out, recorded twice or has no name. Add
`--last "folder of an older recording"` to hear about a track that is missing this time.

### Look at one moment

    venv/bin/python analyze.py "folder with tracks" --at 12:40

prints every note and chord that was read around that time in the recording.

## A private site for the whole team

From finished reports it can make a small website:

- **The leader** signs in with a password and sees every service and every person: a dot for every held note that plays
  when tapped, each voice and instrument on its own or all together, who really stands apart, and the reports.
- **Everyone else** gets a personal link. It opens only their own recordings: their own dots, the spots that go off every time,
  three notes to start with, and every song. Singers can hear each of their off notes twice: as they sang it, and in tune, in their own
  voice. The corrected one is made by the computer and always labeled. Only the singer gets it, not the leader.

All drum tracks of a service are one person, called Drums. When drummers take turns, write the drummer's name on every drum track in `setup.txt`,
a name that no other track has. Then each of them gets a page and a link of their own.

Blue is sharp, red is flat, hollow is too unclear to call. With two or more services, a change since the last one is said only when it is
too big for luck.

Make it from a report, and run it again for every new service:

    venv/bin/python make_site.py "folder report" --label "Sunday, January 6"

The sound of every service is cut from its tracks, so keep them where they are and don't record over them.

It writes a folder called `recordings site` next to the report and prints where it is, and the leader's password. In the commands below, give
that whole path after `--site`. Open `Open on this computer.html` in it to look around.
Title, password and the order of the services are in `site.txt`. The one on top counts as the latest, and "more than the service before" is said from
top to bottom: if you add an older service later, move its line down. You can also give a service another name there. What was written about it
goes along, and `notes.txt.before` and `answers.txt.before` hold these files as they were before the last such change.
Lines about an earlier service that had this name, or about an earlier recording in the same folder, get a `#` in front, and the program says so.

**Practice pages, if you want them.** One page for each singer and song, line by line: hear yourself in tune, sing the line alone into the phone,
and see where your notes landed. What is sung into the phone stays there.

    venv/bin/python make_practice.py "folder report"
    venv/bin/python make_site.py "folder report"

Each singer then finds their own under **Practice** on their own page. The microphone only works once the site is online (or on the same
computer), because browsers ask for a secure address. Two choices are yours to make, and both are off unless you ask for them:

- **The song's words on the notes.** Put each song's words into a text file, `1.txt` for the first song, every verse and chorus once, and add
  `--words "folder with the words" --language en`. It needs `requirements-words.txt` and a download of about 480 MB. Without your text no words are
  shown, because a computer alone hears too many of them wrong.
- **Everyone but me.** `--with band` adds the instruments to sing along to, `--with everyone` the other singers too. Then a singer's page
  holds the voices of others, so ask them first.

**Notes from the leader.** A computer can say that a note was low. It can't say "breathe before this line" or "do that again". So the leader can
pin a few words to a moment:

    venv/bin/python make_site.py --site "recordings site" --notes

This opens the site on your own computer. Tap a dot, or open one person's song and stop where you want, and choose **Write a note**. Put the
site online again afterwards. The person sees it on their own page and can play that moment. Nobody else sees it but the leader. The notes are
plain lines in `notes.txt`, so you can also write them there. When you correct a song in `setup.txt` later, every note stays with its moment.
A line whose moment is in no song any more gets a `#` in front, and comes back when you correct the song again.

**In Russian too.** Write `languages = English, Russian` into `site.txt` and run `make_site.py --site "recordings site"`. Every page then follows the
language of the phone and has a button to switch. The reports of the leader stay in English.

**What people send back.** The site has no server, so nothing a person taps goes anywhere by itself. Two questions on each person's page make a short
text that they send you the way they always write to you:

- **Could you hear yourself?** Yes, a little, no. Somebody who couldn't hear themselves needs a better monitor mix, not a talk about pitch.
- **This mark is wrong**, under a note of theirs that was marked.

Copy the text, open the site with `--notes` as above, and paste it under **What people sent you**. You then see who couldn't hear themselves, and you
decide about each mark: take it away or keep it. A mark you take away is not counted any more, in the percentages, the
comparisons and on the practice page. It stays in the reports that only you see, and on practice pages made before version 1.2 until you run
`make_practice.py` again. Put the site online again and the person sees what you decided. It is all kept in `answers.txt`.

**The same song at two services.** When a song comes back, it is found by its title or by the notes themselves, also in another key or a little slower.
The singer can then play the same line from both days, one after the other, and sees which notes were off both times.

**Who sang which part.** The singers' report and the leader's pages say who sang the same notes together and who had a part of their own, and list the moments when
one singer of a group was alone on another note. That is read from the recording, so ask the singers before you trust it. Only the leader sees it.

**Ask people first.** This writes a text you can send, in English and in Russian. It says what is recorded, who hears it and how to say no:

    venv/bin/python make_site.py --site "recordings site" --permission

Change the words as you like. When you run it again and the text comes out different, your own is kept as `Ask first, English.txt.before`.

**A day when recordings are deleted, if you want one.** Nothing is ever deleted unless you turn it on. Write `delete after = 90 days` under
`[site]` in `site.txt`, and every service leaves the site that many days after it was added. The site shows the date, you are told two weeks before, and
`make_site.py` asks before it deletes. It deletes the sounds and pages of the site, never the tracks or the reports on your computer. What
was written about the service gets a `#` in front in `notes.txt` and `answers.txt`, so that it isn't shown on a later one with the same name. Because
there is no server, it happens when you run it, not by itself, and the older deployments on your host have to be deleted there.

**Put it online.** Any host for plain files works. One that needs no extra programs is [Vercel Drop](https://vercel.com/docs/drop):

1. Sign in or make a free account at [vercel.com](https://vercel.com), then go to [vercel.com/drop](https://vercel.com/drop).
2. Drag in the `upload` folder, **only that one**. The folder around it holds the password and the secret of the links.
3. Open the address you get, type the password, and copy each person's link under **Links to share**.

After a new service, drop the new `upload` folder onto the same project, so the address and everyone's links stay the same.

**How private is it?** The recordings are on your own account, and search engines are asked to stay away. A personal link works like a
key: nobody can guess it, but anyone it is passed on to can open it. To change one person's key, run this, drop the folder again, and
delete the older deployments of the project:

    venv/bin/python make_site.py --site "recordings site" --new-link "Maria"

When the tracks of some service are not on this computer, the old link (or a service that is due) still leaves the `upload` folder. Then the
program stops and says how to go on.

The password is the only lock on the leader's page, and there is no limit on tries, so keep it long. Ask people before you put their
voices online, even behind a link (**Ask people first**, above).

## Before you show it to the team

- **Play the clip first.** Slides and expressive singing can count as off, and an odd note may be on purpose. The pages point to
  places worth a listen. They don't hand out verdicts.
- **Singers get their own page for a reason.** It names people. Think about who should see it, and maybe show each singer only
  their own part.
- Compare a singer with their own last recording, not with the singer next to them. Parts are not equally hard.
- Recordings and reports are listed in `.gitignore`, so they don't end up on GitHub by accident. Keep it that way.

## How it works

| Step | How |
|---|---|
| Neighbors out of each mic | Every mic also hears the others. How much is measured per frequency band and filtered out (after Prätzlich and others, 2015) |
| Pitch | Two different readings, harmonics and wave repetition, have to agree. A note counts when held for half a second, without its slide in and its end. 35 cents or more from the piano's key is off. Without keys, a guitar says how the band is tuned (either one only if it played at least ten notes or strums in a song, or sounds at standard pitch for most of a song, like a soft pad: a channel that only hums doesn't count). Without both, three or more singers do, if they agree, are more than half of them, and no violin or other melody instrument is tuned differently. Otherwise it is standard tuning (A is 440 Hz), and the pages say so. Two fine notes a half step apart, sung without a break, can count as one fine note |
| Which note was meant | The nearest key, unless the band, the other singers and the song's key point to the one next to it. A note 65 cents or more off is a miss only when nobody else has the note that was really sung for at least 30 percent of its length. When only singers who are far off as well have it, and it is outside the key, nobody can tell whether they missed or meant it: it is too unclear to call. A violin or a horn 80 cents or more off played the next note, and is not called out of tune |
| Second look | Every held note that seems off is read three more times: CREPE, a small neural network made for pitch, on the microphone and on the cleaned voice, and YIN on the microphone. It is marked only when they agree, every third of it was off, and it isn't right at the limit. Otherwise its dot is hollow, and it isn't counted. The small CREPE is used: on real voices moved by known amounts it was as exact as the large one, which takes 20 times as long |
| In tune, in your own voice | The single waves of the cleaned voice are moved closer together or further apart (PSOLA), only inside the off note and by one fixed amount, so vibrato and sound stay. Each clip is read again and left out if it isn't in tune then. Notes more than about a half step off and unclear notes get none |
| What the misses have in common | Mostly flat, short notes, low notes or one song: said only when a test shows it is unlikely to be luck (under 5 in 100). With a few misses there is always a "worst note", so none is named |
| Who stands apart | Singers are listed by the alphabet, each with the range their true share most likely lies in. Someone is named only when whole phrases, shuffled between the singers, almost never differ that much (under 5 in 100 for the team). Under 50 held notes there is no percentage |
| The same spot every time | Places where the same tune comes back and the same note is off to the same side each time. Said only when that is unlikely to be luck |
| Starting and ending together | Starts and ends that at least three singers share, and how far apart the first and the last were |
| Who sang which part | Two singers are on one part when most of their notes that overlap are the same note, an octave apart counts too |
| The same song again | The notes of the singers who were there both times are lined up at every key and speed. Under another title, most notes have to agree |
| Notes of the instruments | basic-pitch by Spotify (included), and Transkun if you install it |
| Bass and keys | A moment is listed when a note fits neither the key nor the chord and doesn't come back. Notes that return again and again are taken as meant |
| Tempo | Read twice, from the drum hits alone and by following the beat. Only stretches where both agree are shown |
| Early or late | The most common distance to the drum hits, not the nearest hit, which would miss a player who is always late |
| Loudness in the mix | Which gain for each track, per frequency band, adds up to the finished mix |

The limits are at the top of `trackcheck/check.py`.

## How far it is tested

- **This tool, on the demo recording** (computer-made sound, 3 singers, a violin, 2 songs): 27 of 28 off notes found, the other one shown as
  too unclear, and none of 245 good notes marked. All 4 wrong bass notes, all 3 wrong piano notes, the speeding up song, and the bass
  player who was 30 ms late (read as 28).
- **Nobody has checked its marks on a real recording by ear.** Made-up mistakes are cleaner than real ones. A computer picked the notes:
  play one before you believe it.
- **The older scripts it was made from, on one real recording** (six singers, violin, bass, electric piano, drums, four songs, with notes
  detuned on purpose): 78 of 84 sung notes found, and 39 of 40 on violin. Of 517 notes left alone, 4 got a mark they
  didn't have before.
- **This tool on that same real recording, start to finish** (17 minutes of music, read in 5 and a half minutes on 4 processor cores):
  the singers came out as in the earlier check, with the same verdict on at least 98 percent of the notes both had read. Tempo and
  levels matched too.
- **Wrong notes on bass and piano are the weak side.** Half steps put into two of its songs on purpose, five per song at a time:
  a little over half of them found (without the optional piano model), and with nothing put in it still listed a few places. A wrong note that comes back three times is taken as meant, so a mistake someone makes every time can slip past.
- **The private site:** tested with the demo band in Chrome at phone size. Every recording played, the dots that were tapped played their own
  note, and no person's page held anything of someone else. Not tried: a real host, a real iPhone.
- **The practice page:** a made-up singer's own line, played into the microphone of the browser, came back with the same notes marked. Nobody has sung
  into it on a real phone yet, and nobody has judged the in tune clips by ear.
- **Questions, parts, the same song twice, one step, the deletion date:** tested with the demo band only, the pages in Chrome at phone size.
- **Finding the songs:** on that real recording, cut into takes like a mixer's, every song was found, also a very short one and ones that start with
  the piano alone or one singer, with starts within 3 seconds. Where the piano plays on between two songs, a new one starts if the key changes, and
  otherwise it asks. It asks too at a quiet break inside a song. Two songs in one key without any pause can come out as one: it says so when a song
  is very long.
- **The one minute check:** every planted fault in its test is named, and a clean recording gets no warning. Not tried in a real soundcheck.
- Not tried: a real recording with guitar, acoustic piano, horns, a click track, or loud stage monitors. Two singers on one mic can't
  be told apart.
- Windows, Mac and Linux: installing, the demo and the tests all ran through on each. The real recording was read on Linux.

Run the tests with `venv/bin/pip install pytest`, then `venv/bin/python -m pytest tests`. They take about ten minutes.

## Credits

- [basic-pitch](https://github.com/spotify/basic-pitch) by Spotify, Apache 2.0. The model file is in `trackcheck/models` with its license.
- [CREPE](https://github.com/marl/crepe) by Jong Wook Kim and others, MIT, in the small size, as
  [onnxcrepe](https://github.com/yqzhishen/onnxcrepe) converted it. The model file is in `trackcheck/models` with its license.
- [Transkun](https://github.com/Yujia-Yan/Transkun) by Yujia Yan, MIT, optional, installed separately.

## License

[MIT](LICENSE): use it, change it and share it. The two models in `trackcheck/models` keep their own licenses.
