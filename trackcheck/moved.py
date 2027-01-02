"""
The takes of a mixer were joined and setup.txt was written for them. Then files are added, taken away, repaired or renamed. takes.join() makes the
recording again, and this brings setup.txt to it: songs move with their take, and what can't be known is for a person to look at. Lines that go with
their files are kept in joined.json ("gone"), because files can be missing for one run only, such as a take that isn't copied yet.
"""

import copy
import itertools
import re
import shutil
from pathlib import Path

from . import one_step, setup_file, songs, takes
from .setup_file import ASK, NOTHING, clock, is_time, nfc, seconds

SONG = re.compile(r"(\s*)([\d:.]+)(\s*[-–]\s*)([\d:.]+)(.*)")


def follow(conf, last=None, known=None):
    """
    [what changed since setup.txt was written, in plain words], until seen() says that somebody was told. last: the report of the service before.
    known: {name: role} of everybody on the site
    """
    conf = Path(conf)
    to = conf.parent / "joined"
    kept = takes.read(to)
    if not kept:
        return []
    now = {k: kept[k] for k in ("rate", "takes", "people")}
    was, new = kept.get("setup", now), dict(kept, setup=now)
    if not conf.exists():
        new.update(news=[], gone={})  # it will be written for what is there now
    elif was != now:
        new["gone"] = {"tracks": {}, "songs": {}, **copy.deepcopy(kept.get("gone", {}))}
        new["news"] = kept.get("news", []) + _bring(conf, to, was, now, last, known or {}, new["gone"])
    if new != kept:
        takes.save(to, new)
    return new.get("news", [])


def seen(conf):
    to = Path(conf).parent / "joined"
    if takes.read(to):
        takes.save(to, dict(takes.read(to), news=[]))


def _bring(conf, to, was, now, last, known, away):
    """away: {"tracks": {file: (role, name)}, "songs": {take: (where it started, [(line, its question), ...])}} of files that were there before"""
    text = setup_file.typed(conf)
    lines, news = text.splitlines(), []
    roles = _tracks(lines, to, was, now, last, known, news, away["tracks"])
    _songs(lines, to, was, now, roles, news, away["songs"])
    if lines != text.splitlines():
        names = (f"setup.txt.before{f' {n}' if n > 1 else ''}" for n in itertools.count(1))
        before = next(f for f in map(conf.with_name, names) if not f.exists())  # an older one may hold the only copy of a title
        shutil.copyfile(conf, before)
        conf.write_text("\n".join(lines) + "\n", encoding="utf-8")
        news.append(f"The file as it was before is kept as {before.name}.")
    return news


def _tracks(lines, to, was, now, last, known, news, away):
    """a line for everybody who is new, none for who is gone. Returns {file: (role, name)}"""
    begin, until = one_step.section(lines, "tracks")
    label = lambda who: nfc(next(iter(was["people"][who].values()))[0] if was.get("single") else f"{who}.wav")
    of, out, roles, gone, doubt = {label(who): who for who in was["people"]}, [], {}, [], []
    for line in lines[begin:until]:
        if line.startswith(ASK):
            doubt = [line]
            continue
        left, _, right = line.rpartition(" = ")
        who, (role, _, name) = of.get(nfc(left.strip())), right.partition(",")
        if line.strip().startswith("#") and not who or not left:
            out += [*doubt, line]
        elif who and (who not in now["people"] or was.get("single") and doubt and doubt[0].startswith(ASK + NOTHING)):
            if who not in now["people"]:  # who was off in the single take and is on now gets a new line
                gone.append(name.strip().rstrip("?") or who)
                if not name.strip().endswith("?"):
                    away[nfc(f"{who}.wav")] = role.strip().lower(), name.strip() or who
        else:
            file = nfc(f"{who}.wav" if who else left.strip())
            roles[file] = role.strip().lower(), name.strip() or who
            out += [*doubt, f"{file:{len(left)}} = {right.strip()}" if who and was.get("single") else line]
        doubt = []
    new = [t for t in setup_file.find_tracks(to) if t.label not in roles and (t.path.stem not in was["people"] or was.get("single"))]
    here = {name.casefold() for _, name in roles.values()}
    old = one_step.remembered(last / "setup.txt", {t.label for t in new}) if last and (last / "setup.txt").is_file() else {}
    back = {t.label: away.pop(t.label) for t in new if t.label in away}
    old.update(back)
    free = {n: role for n, role in known.items() if n.casefold() not in here}
    one_step.carry(new, {k: v for k, v in old.items() if v[1].casefold() not in here}, free)
    end = next((i for i in range(len(out), 0, -1) if out[i - 1].strip()), 0)
    wide = max(map(len, [*roles, *(t.label for t in new)]), default=0)
    out[end:end] = [x for t in new for x in [*([ASK + t.ask] if t.ask else []), f"{t.label:{wide}} = {t.role}, {t.name}"]]
    lines[begin:until] = out
    if new:
        news.append(f"New, with a line of their own: {', '.join(t.label for t in new)}.")
    called = ", ".join(f"{t.label} is {t.name}" for t in new if t.label in back and t.name == back[t.label][1])
    if called:  # nobody compared the sound: two files may have traded their names while they were away
        news.append(f"They were there before, so they have the names from then: {called}. Is each name still right?")
    if gone:
        news.append(f"Not in the list any more, because there is no sound from them now: {', '.join(gone)}.")
    _sounds(was, now, roles, news)
    return {**roles, **{t.label: (t.role, t.name) for t in new}}


def _sounds(was, now, roles, news):
    """who has another sound in a take that was there before: was the file repaired, or did two people trade their names?"""
    both = {t[0] for t in was["takes"]} & {t[0] for t in now["takes"]}
    part = lambda files: {take: mark for take, mark in takes.sound(files).items() if take in both}
    before = {mark: who for who, files in was["people"].items() for mark in part(files).values() if mark}
    again, traded = [], []
    for who, files in now["people"].items():
        old, new = part(was["people"].get(who)), part(files)
        if nfc(f"{who}.wav") in roles and who in was["people"] and before and old != new:
            other = {before.get(mark, who) for take, mark in new.items() if old.get(take) != mark} - {who}
            (traded if other else again).append(who)
    if traded:
        called = ", ".join(f"{who}.wav is {roles[nfc(f'{who}.wav')][1]}" for who in traded)
        news.append(f"Files were renamed, so these have the sound of another microphone now. In setup.txt {called}. Is each name still right?")
    if again:
        news.append(f"Other files than before, so made again: {', '.join(f'{who}.wav' for who in again)}.")


def _songs(lines, to, was, now, roles, news, away):
    """every song goes where its take is now. Takes that are new, or much longer, are searched for songs. One that is back has its songs already"""
    old, new = ({t[0]: (t[1], t[2] / x["rate"], t[3] / x["rate"]) for t in x["takes"]} for x in (was, now))
    begin, until = one_step.section(lines, "songs")
    out, at, doubt, moved, dropped, stuck = [], [], [], False, [], []  # at: (start, end, place in out) of every song that stays
    for line in lines[begin:until]:
        if line.startswith(ASK):
            doubt = [line]
            continue
        song = SONG.fullmatch(line)
        if song and is_time(song[2], song[4]):  # else the line stays as it is, and load() says what is wrong with it
            middle = (seconds(song[2]) + seconds(song[4])) / 2
            take = max((t for t in old if old[t][1] <= middle), key=lambda t: old[t][1], default=min(old, key=lambda t: old[t][1]))
            if take not in new:
                dropped.append(f"{song[5].strip()} ({song[2]}-{song[4]})")
                away.setdefault(take, (old[take][1], []))[1].append((line, doubt))
                doubt = []
                continue
            by = new[take][1] - old[take][1]
            if abs(by) >= 0.5:
                (line, doubt), moved = _move(line, doubt, by), True
            at.append((seconds(SONG.fullmatch(line)[2]), seconds(SONG.fullmatch(line)[4]), len(out)))
        elif line.strip() and not line.strip().startswith("#"):
            stuck.append(line.strip())
        out += [*doubt, line]
        doubt = []
    added = [t for t in new if t not in old]
    back = {t: away.pop(t) for t in added if t in away}
    more = [_move(line, doubt, new[t][1] - start) for t, (start, kept) in back.items() for line, doubt in kept]
    other = [t for t in new if t in old and abs(new[t][2] - old[t][2]) >= songs.LEAST]
    fresh = [(new[t][1], sum(new[t][1:]), new[t][0]) for t in added if t not in back]
    fresh += [(new[t][1] + old[t][2], sum(new[t][1:]), new[t][0]) for t in other if new[t][2] > old[t][2]]
    found = []
    if fresh:
        T = setup_file.find_tracks(to)
        for t in T:
            t.role, t.name = roles.get(t.label, ("skip", t.name))
        for s in songs.find(T):
            take = next((name for a, b, name in fresh if a <= (s.start + s.end) / 2 < b), None)
            if take and not any(s.start < e and s.end > b for b, e, _ in at):
                found.append((s, f"{ASK}New, from the take of {take}. {s.ask}".rstrip()))
    more += [(f"{clock(s.start)}-{clock(s.end)} {s.title}", [q]) for s, q in found]
    end = next((i for i in range(len(out), 0, -1) if out[i - 1].strip()), 0)
    begins = lambda line: seconds(SONG.fullmatch(line)[2])
    for line, doubt in sorted(more, key=lambda m: begins(m[0]), reverse=True):
        place = next((i for start, _, i in sorted(at) if start > begins(line)), end)
        out[place:place] = [*doubt, line]
    lines[begin:until] = one_step.numbered(out) if more or dropped else out
    names = lambda some, x: ", ".join(x[t][0] for t in some)
    lost = [t for t in old if t not in new]
    if added:
        news.append(f"New takes: {names(added, new)}." + ("" if more else " No song was found in them."))
    if back:
        news.append(f"They were there before, so their songs have the titles from then: {names(back, new)}.")
    if lost:
        news.append(f"Takes that are gone: {names(lost, old)}." + (f" Their songs are out of the list: {', '.join(dropped)}." if dropped else ""))
    if other:
        news.append(f"Longer or shorter than before: {names(other, new)}. Look at the end of the last song in there.")
    if found:
        news.append(f"New in the list of songs: {', '.join(f'{clock(s.start)}-{clock(s.end)}' for s, _ in found)}.")
    stuck = stuck if lost or any(abs(new[t][1] - old[t][1]) >= 0.5 for t in old) else []
    if moved:
        news.append(f"The {'other ' if stuck else ''}songs moved with their takes, so each one is at its own music again.")
    if stuck:  # load() stops at the slip, but whoever corrects it has to know that the times are old
        news.append(f"Not moved, because the times can't be read: {', '.join(stuck)}. They are still the times from before, so look where the song is now.")


def _move(line, doubt, by):
    """the line of a song and its question, so many seconds later"""
    song = SONG.fullmatch(line)
    line = song[1] + _later(song[2], by) + song[3] + _later(song[4], by) + song[5]
    return line, [re.sub(r"\b(from|to|at) (\d+(?::\d\d)+)", lambda m: f"{m[1]} {_later(m[2], by)}", q) for q in doubt]


def _later(text, by):
    """a time as somebody wrote it, so many seconds later"""
    t = max(0, round(seconds(text) + by, 2 if "." in text else 0))
    return clock(t) + (f"{t % 1:.2f}"[1:] if "." in text else "")
