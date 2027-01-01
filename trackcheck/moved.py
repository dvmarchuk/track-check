"""
The takes of a mixer were joined and setup.txt was written for them. Then files are added, taken away, repaired or renamed. takes.join() makes the
recording again, and this brings setup.txt to it: songs move with their take, and what can't be known is for a person to look at.
"""

import re
import shutil
from pathlib import Path

from . import one_step, setup_file, songs, takes
from .setup_file import ASK, NOTHING, clock, nfc, seconds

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
        new["news"] = []  # it will be written for what is there now
    elif was != now:
        new["news"] = kept.get("news", []) + _bring(conf, to, was, now, last, known or {})
    if new != kept:
        takes.save(to, new)
    return new.get("news", [])


def seen(conf):
    to = Path(conf).parent / "joined"
    if takes.read(to):
        takes.save(to, dict(takes.read(to), news=[]))


def _bring(conf, to, was, now, last, known):
    text = conf.read_text(encoding="utf-8-sig")
    lines, news = text.splitlines(), []
    roles = _tracks(lines, to, was, now, last, known, news)
    _songs(lines, to, was, now, roles, news)
    if lines != text.splitlines():
        shutil.copyfile(conf, conf.with_name("setup.txt.before"))
        conf.write_text("\n".join(lines) + "\n", encoding="utf-8")
        news.append("The file as it was before is kept as setup.txt.before.")
    return news


def _tracks(lines, to, was, now, last, known, news):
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
            gone += [name.strip().rstrip("?") or who] if who not in now["people"] else []  # who was off in the single take and is on now gets a new line
        else:
            file = nfc(f"{who}.wav" if who else left.strip())
            roles[file] = role.strip().lower(), name.strip() or who
            out += [*doubt, f"{file:{len(left)}} = {right.strip()}" if who and was.get("single") else line]
        doubt = []
    new = [t for t in setup_file.find_tracks(to) if t.label not in roles and (t.path.stem not in was["people"] or was.get("single"))]
    here = {name.casefold() for _, name in roles.values()}
    old = one_step.remembered(last / "setup.txt", {t.label for t in new}) if last and (last / "setup.txt").is_file() else {}
    free = {n: role for n, role in known.items() if n.casefold() not in here}
    one_step.carry(new, {k: v for k, v in old.items() if v[1].casefold() not in here}, free)
    end = next((i for i in range(len(out), 0, -1) if out[i - 1].strip()), 0)
    wide = max(map(len, [*roles, *(t.label for t in new)]), default=0)
    out[end:end] = [x for t in new for x in [*([ASK + t.ask] if t.ask else []), f"{t.label:{wide}} = {t.role}, {t.name}"]]
    lines[begin:until] = out
    if new:
        news.append(f"New, with a line of their own: {', '.join(t.label for t in new)}.")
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


def _songs(lines, to, was, now, roles, news):
    """every song goes where its take is now. Takes that are new, or much longer, are searched for songs"""
    old, new = ({t[0]: (t[1], t[2] / x["rate"], t[3] / x["rate"]) for t in x["takes"]} for x in (was, now))
    begin, until = one_step.section(lines, "songs")
    out, at, doubt, moved, dropped = [], [], [], False, []  # at: (start, end, place in out) of every song that stays
    for line in lines[begin:until]:
        if line.startswith(ASK):
            doubt = [line]
            continue
        song = SONG.fullmatch(line)
        if song:
            middle = (seconds(song[2]) + seconds(song[4])) / 2
            take = max((t for t in old if old[t][1] <= middle), key=lambda t: old[t][1], default=min(old, key=lambda t: old[t][1]))
            if take not in new:
                dropped.append(f"{song[5].strip()} ({song[2]}-{song[4]})")
                doubt = []
                continue
            by = new[take][1] - old[take][1]
            if abs(by) >= 0.5:
                line, moved = song[1] + _later(song[2], by) + song[3] + _later(song[4], by) + song[5], True
                doubt = [re.sub(r"\b(from|to|at) (\d+(?::\d\d)+)", lambda m: f"{m[1]} {_later(m[2], by)}", q) for q in doubt]
            at.append((seconds(SONG.fullmatch(line)[2]), seconds(SONG.fullmatch(line)[4]), len(out)))
        out += [*doubt, line]
        doubt = []
    added = [t for t in new if t not in old]
    other = [t for t in new if t in old and abs(new[t][2] - old[t][2]) >= songs.LEAST]
    fresh = [(new[t][1], sum(new[t][1:]), new[t][0]) for t in added]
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
    end = next((i for i in range(len(out), 0, -1) if out[i - 1].strip()), 0)
    for s, q in reversed(found):
        place = next((i for start, _, i in sorted(at) if start > s.start), end)
        out[place:place] = [q, f"{clock(s.start)}-{clock(s.end)} {s.title}"]
    lines[begin:until] = one_step.numbered(out) if found or dropped else out
    names = lambda some, x: ", ".join(x[t][0] for t in some)
    lost = [t for t in old if t not in new]
    if added:
        news.append(f"New takes: {names(added, new)}." + ("" if found else " No song was found in them."))
    if lost:
        news.append(f"Takes that are gone: {names(lost, old)}." + (f" Their songs are out of the list: {', '.join(dropped)}." if dropped else ""))
    if other:
        news.append(f"Longer or shorter than before: {names(other, new)}. Look at the end of the last song in there.")
    if found:
        news.append(f"New in the list of songs: {', '.join(f'{clock(s.start)}-{clock(s.end)}' for s, _ in found)}.")
    if moved:
        news.append("The songs moved with their takes, so each one is at its own music again.")


def _later(text, by):
    """a time as somebody wrote it, so many seconds later"""
    t = max(0, round(seconds(text) + by, 2 if "." in text else 0))
    return clock(t) + (f"{t % 1:.2f}"[1:] if "." in text else "")
