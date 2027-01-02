"""
What singers and players send back: whether they could hear themselves, and marks they think are wrong. The site has no server, so their
page writes the answer as a short text, they send it to the leader like any message, and the leader pastes it into answers.txt, next to
site.txt (or on the People page of "make_site.py --notes"). One answer per line:

    Sunday, January 6 | Maria | could hear themselves: a little
    Sunday, January 6 | Maria | 2 Second song | 1:02.3 | this mark is wrong

Only the leader takes a mark away: the same line with " | taken away" or " | kept" at the end.
"""

import hashlib
import re
from pathlib import Path

from .leader_notes import _plain, _seconds, _service, clock, now_at
from .setup_file import nfc, typed

HEARD, WRONG = {"yes": "yes", "a little": "some", "no": "no"}, "this mark is wrong"
STATES = {"": "open", "taken away": "agree", "kept": "keep"}
HEAD = """\
# What people sent back. Paste it below: one answer per line, other lines are ignored.
# Add " | taken away" or " | kept" to a mark that somebody says is wrong.
#
"""


def _read(folder):
    f = Path(folder) / "answers.txt"
    return typed(f).splitlines() if f.is_file() else []


_one = lambda s: re.sub(r"\s+", " ", s)  # a browser shows two spaces as one, so nobody sees them in a name


def _parts(line):
    return [_one(nfc(q)).strip() for q in line.split("|")]


def _id(part):
    return hashlib.sha256("|".join(part).encode()).hexdigest()[:16]


def _find(songs, name):
    """the place of a song by the number in front of its title"""
    n = re.match(r"\d+", name)
    return int(n[0]) - 1 if n and 0 < int(n[0]) <= len(songs) else None


def move(line, old, new):
    """the same line for the songs as they are now, and None when its moment is in no song"""
    part = [nfc(q).strip() for q in line.split("|")]
    k, sec = (_find(old, part[2]), _seconds(part[3])) if len(part) in (5, 6) else (None, None)
    if k is None or sec is None:
        return line
    at = now_at(old, k, sec, new)
    return at and " | ".join([*part[:2], f"{at[0] + 1} {_plain(new[at[0]]['title'])}", clock(at[1]), *part[4:]])


def parse(line, data, ids):
    """one line: None when it is no answer at all, or a dict, or a text that says what is wrong with it. data, ids: as in website.write"""
    part = _parts(line)
    if line.lstrip().startswith("#") or len(part) < 3:
        return None
    who = {f(_plain(n)).casefold(): i for f in (_one, str) for n, i in ids.items()}.get(part[1].casefold())  # the exact name wins
    s = next((s for f in (str, _one) for s in data if f(_service(s["label"])).casefold() == part[0].casefold()), None)
    if s is None:
        return f"no service on the site is called {part[0]}"
    if who is None:
        return f"nobody on the site is called {part[1]}"
    if len(part) == 3:
        if not any(t["who"] == who for g in s["songs"] for t in g["tracks"]):  # the name was corrected since, so no page would show it
            return f"{part[1]} has no recording in {part[0]}"
        m = re.fullmatch(r"could hear themselves: (yes|a little|no)", part[2].casefold())
        return dict(what="heard", service=s, who=who, value=HEARD[m[1]], key=part[:2]) if m else "it is not an answer this site knows"
    state = STATES.get(part[5].casefold()) if len(part) == 6 else "open"
    if len(part) not in (5, 6) or part[4].casefold() != WRONG or state is None:
        return "it is not an answer this site knows"
    k, sec = _find(s["songs"], part[2]), _seconds(part[3])
    g = None if k is None else s["songs"][k]
    t = next((t for t in g["tracks"] if t["who"] == who), None) if g else None
    d = next((d for d in (t or {}).get("dots", []) if sec is not None and abs(d[0] - sec) < 0.06 and d[4] == 1), None)
    if not d:
        return f"{part[1]} has no mark there"
    return dict(what="wrong", service=s, who=who, song=k, track=t, dot=d, state=state, id=_id(part[:5]), key=part[:5])


def put(folder, data, ids, say=print):
    """puts every answer where the pages read it. A mark the leader took away becomes an unclear note: shown, not counted.
    Returns the answers that took one away: website.recount() needs them"""
    found, took = [], []
    for n, raw in enumerate(_read(folder), 1):  # all lines first, because a mark that is gone can't be found again
        a = parse(raw, data, ids)
        if isinstance(a, str):
            say(f"  answers.txt line {n} is left out: {a}")
        elif a:
            found.append(a)
    wrong = {a["id"]: a for a in found if a["what"] == "wrong"}  # the last line about a mark counts
    for a in found:
        if a["what"] == "heard":
            a["service"].setdefault("heard", {})[a["who"]] = a["value"]
    for a in wrong.values():
        t, d = a["track"], a["dot"]
        t.setdefault("wrong", []).append(dict(id=a["id"], t=d[0], state=a["state"]))
        if a["state"] == "agree" and d[4] == 1:  # once, also when the song had another title in an earlier answer
            t["marks"] = [m for m in t["marks"] if m[0] != d[0]]
            t["held"] -= 1
            d[4] = 2
            t["again"] = [q for q in t.get("again", []) if d[0] not in q]
            person = a["service"]["fair"]["people"].get(a["who"])
            if person:
                person.update(n=person["n"] - 1, k=person["k"] - 1)
            took.append(a)
    return took


def _bare(line, data, ids):
    """the line without what a messenger puts in front of a message. The answer starts with the name of a service. After anything else that name
    is the end of another one, such as January 6 in Youth: January 6"""
    line = _one(nfc(line)).strip()
    who = "|".join(re.escape(_one(n)) for n in ids)
    front = "|".join((
        r"[\W_]*",  # a quote: "> "
        r"[^\[\]]*\[[^\[\]]*\d[:./]\d[^\[\]]*\](?:[^:]*:)?",  # "[9:14 PM, 1/6/2030] Ben: "
        r"\W*\d[^\[\]]*?\d[:.]\d\d(?: ?[ap]\.?m\.?)? - [^:]*:",  # "1/6/30, 9:14 PM - Ben: "
        rf"[\W_]*(?:{who}):",
    ))  # fmt: skip
    found = [re.match(rf"(?:{front}) ?({re.escape(_one(_service(s['label'])))}) ?\|", line, re.I) for s in data]
    return line[min((m.start(1) for m in found if m), default=0) :]


def paste(folder, data, ids, text, left=lambda line, why: None):
    """the leader pasted a message: writes the answers in it down. Returns how many; raises ValueError with what to tell the leader when there
    are none. left: is called with every line that looks like an answer and isn't understood, when others are"""
    good, bad = [], []
    old = {tuple(_parts(line)[:5]) for line in _read(folder)}
    said = [a for a in (parse(line, data, ids) for line in _read(folder)) if isinstance(a, dict) and a["what"] == "heard"]
    last = {(a["service"]["id"], a["who"]): a["value"] for a in said}  # the last one counts, so an earlier answer can be given again
    for raw in str(text)[:20000].splitlines():
        raw = _bare(raw, data, ids)
        a = parse(raw, data, ids)
        part = _parts(raw)[:5]  # a decision is never taken from a message
        if isinstance(a, str):
            bad.append((raw, a))
        elif a and a["what"] == "heard":
            me = a["service"]["id"], a["who"]
            good.append(" | ".join(part) if last.get(me) != a["value"] else None)
            last[me] = a["value"]
        elif a and tuple(part) not in old:
            old.add(tuple(part))
            good.append(" | ".join(part))
        elif a:
            good.append(None)
    if not good:
        raise ValueError(f"Nothing was added: {bad[0][1]}." if bad else "There is no answer in this text. Paste the whole message.")
    for line, why in bad:
        left(line, why)
    new = [g for g in good if g]
    if new:
        lines = _read(folder)
        (Path(folder) / "answers.txt").write_text((("\n".join(lines) + "\n") if lines else HEAD) + "\n".join(new) + "\n", encoding="utf-8")
    return len(new)


def settle(folder, answer, keep):
    """the leader decides about a mark. It can be changed again"""
    lines, hit = _read(folder), False
    for k, raw in enumerate(lines):
        part = _parts(raw)
        if len(part) in (5, 6) and not raw.lstrip().startswith("#") and _id(part[:5]) == answer:
            lines[k], hit = " | ".join([*part[:5], "kept" if keep else "taken away"]), True
    if not hit:
        raise ValueError("This answer is gone already. Load the page again.")
    (Path(folder) / "answers.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
