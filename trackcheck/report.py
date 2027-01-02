"""The three pages: singers.html, instruments.html and chords.html. Each is one file with its sound clips inside."""

import json
import re
from html import escape
from pathlib import Path

import numpy as np

from . import NOTE_NAMES, audio, fair, meant, note_name, parts, pitch, spell
from .check import HELD, OFF, R24
from .notes import has_piano_model
from .setup_file import clock
from .together import LOOSE

HALF = 85  # cents from which an off note sits on the next key, not between two

CSS = """
:root{color-scheme:light dark;--bg:light-dark(#fff,#0f0f0e);--ink:light-dark(#111,#f3f2ee);--soft:light-dark(#5b5a56,#aeaca4);
--line:light-dark(#d9d8d3,#34332f);--zone:light-dark(#f3f2ee,#1b1b19);--up:light-dark(#257de0,#338ced);--down:light-dark(#ec4647,#eb6263)}
*{box-sizing:border-box;min-width:0}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.55 "Helvetica Neue",Arial,sans-serif;overflow-x:clip}
main,header,footer{max-width:1160px;margin:auto;padding:0 max(4vw,16px)}
header{padding-top:36px;display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,20em),1fr));gap:24px 48px}
h1{font-size:clamp(32px,5vw,48px);line-height:1.05;margin:0 0 12px;max-width:18ch;text-wrap:balance}
h2{font-size:28px;line-height:1.15;margin:0 0 6px}h3{font-size:18px;line-height:1.3;margin:0}
p{margin:6px 0;max-width:68ch}.soft{color:var(--soft)}a{color:inherit;text-underline-offset:4px}
section{border-top:4px solid var(--ink);margin-top:44px;padding-top:18px}
.todo{border-top:4px solid var(--ink);padding-top:14px}.todo ol{margin:10px 0 0;padding-left:1.3em}li{margin:8px 0;max-width:72ch}
.row{display:grid;grid-template-columns:8em minmax(0,1fr) 3.4em;gap:14px;align-items:center;padding:9px 0;
border-bottom:1px solid var(--line)}.row.two{grid-template-columns:minmax(0,1fr) auto}
.bar{display:flex;gap:2px;position:relative;height:26px;align-items:center}.bar b{display:block;height:14px;position:relative}
.bar i{position:absolute;top:0;bottom:0;background:var(--line);border-radius:3px}.f{background:var(--down)}.s{background:var(--up)}
.num{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
.key{display:flex;flex-wrap:wrap;gap:6px 24px;margin:12px 0 4px}.key i.f,.key i.s{display:inline-block;width:12px;height:12px;margin-right:7px}
article{border-top:1px solid var(--line);padding:26px 0 18px}article:first-of-type{border-top:0}article h2{font-size:32px}
.big{font-size:19px}.big b{font-size:26px}.spot{padding:14px 0;border-top:1px solid var(--line)}
button{font:600 15px/1.2 inherit;font-family:inherit;min-height:44px;padding:8px 16px;margin:8px 8px 0 0;background:transparent;
color:var(--ink);border:2px solid var(--ink);cursor:pointer}button[aria-pressed=true]{background:var(--ink);color:var(--bg)}
button:focus-visible,a:focus-visible{outline:3px solid var(--up);outline-offset:2px}
svg{display:block;width:100%;height:132px;margin:12px 0 2px;overflow:visible}
svg path{stroke-linecap:round;stroke-linejoin:round;vector-effect:non-scaling-stroke;fill:none}
.z{fill:var(--zone)}.m{stroke:var(--line);stroke-width:1;vector-effect:non-scaling-stroke}
path.open{stroke:var(--soft);stroke-width:8}path.hole{stroke:var(--bg);stroke-width:4}path.ok{stroke:var(--soft);stroke-width:5.5;opacity:.55}path.sharp{stroke:var(--up);stroke-width:9}
path.flat{stroke:var(--down);stroke-width:9}svg[data-v]{cursor:pointer;touch-action:manipulation}path.ring{stroke:var(--ink);stroke-width:17}button[data-step]{margin-bottom:14px}path.tempo{stroke:var(--up);stroke-width:2.5}path.hit{stroke:transparent;stroke-width:12}
.tip{min-height:1.6em;font-size:14px;color:var(--soft);font-variant-numeric:tabular-nums}
.names{display:flex;gap:1.4%;font-size:13px;color:var(--soft)}
.names span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.cols{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,22em),1fr));gap:0 56px}
.scroll{overflow-x:auto}table{border-collapse:collapse;font-variant-numeric:tabular-nums}
td,th{text-align:right;padding:8px 14px 8px 0;border-bottom:1px solid var(--line);font-weight:400}
td:first-child,th:first-child{text-align:left}th{color:var(--soft);font-size:14px}
footer{margin:40px auto 60px;color:var(--soft);font-size:14px}
.bars{display:grid;grid-template-columns:4em minmax(0,1fr);align-items:baseline;border-bottom:1px solid var(--line);padding:9px 0}
.bars>span{font-size:14px;color:var(--soft);font-variant-numeric:tabular-nums}
.four{display:grid;grid-template-columns:repeat(4,minmax(0,1fr))}.one{border-left:2px solid currentColor;padding:2px 8px 2px 10px}
.free{padding-left:12px}.c{font-weight:700;font-size:17px;margin-right:9px;white-space:nowrap}.c.pass{color:var(--up)}
.w,.hold{font-size:14px;color:var(--soft);margin-right:9px}
@media(max-width:700px){.row{grid-template-columns:6em minmax(0,1fr) 3em}.four{grid-template-columns:repeat(2,minmax(0,1fr));row-gap:6px}
.bars{grid-template-columns:3.2em minmax(0,1fr)}.c{font-size:15px}}
"""

JS = """
const D=__CLIPS__,S=__STRIPS__;let au=null,on=null;
const off=()=>{if(au){au.pause();au=null}if(on){on.setAttribute('aria-pressed','false');on=null}};
document.querySelectorAll('button[data-c]').forEach(b=>b.addEventListener('click',()=>{
  const same=on===b;off();if(same)return;on=b;b.setAttribute('aria-pressed','true');
  au=new Audio('data:audio/mpeg;base64,'+D[b.dataset.c]);au.onended=off;au.play().catch(off)}));
document.querySelectorAll('svg').forEach(s=>{const box=s.parentNode,tip=box.querySelector('.tip'),sound=S[s.dataset.v];
  const dots=[...s.querySelectorAll('[data-t]')].sort((a,b)=>a.dataset.x-b.dataset.x);let now=-1,ring=null;
  const big=c=>!/^(k|ok)$/.test(c.getAttribute('class')); // an off note wins over a gray one beside it
  const near=e=>{const r=s.getBoundingClientRect();let best=-1,d=900;
    dots.forEach((c,i)=>{const x=r.left+c.dataset.x/1000*r.width-e.clientX,y=r.top+c.dataset.y/132*r.height-e.clientY,q=(x*x+y*y*(sound?1:.3))*(big(c)?.6:1);
      if(q<d){d=q;best=i}});return best};
  s.addEventListener('pointermove',e=>{if(e.pointerType==='touch')return;const i=near(e);if(i>=0)tip.textContent=dots[i].dataset.t});
  if(!sound){s.addEventListener('click',e=>{const i=near(e);if(i>=0)tip.textContent=dots[i].dataset.t});return}
  const play=i=>{off();now=i;const c=dots[i],[a,n]=c.dataset.p.split(',').map(Number);
    if(!ring){ring=c.cloneNode();ring.removeAttribute('data-t');ring.setAttribute('class','ring')}
    ring.setAttribute('d',c.getAttribute('d'));s.append(ring,c);tip.textContent=c.dataset.t;
    au=new Audio('data:audio/mpeg;base64,'+sound.substr(a,n));au.onended=off;au.play().catch(off)};
  s.addEventListener('click',e=>{const i=near(e);if(i>=0)play(i)});
  s.addEventListener('pointerleave',()=>{if(now>=0)tip.textContent=dots[now].dataset.t});
  box.querySelectorAll('button[data-step]').forEach(b=>b.addEventListener('click',()=>{
    play(Math.max(0,Math.min(dots.length-1,now<0?0:now+Number(b.dataset.step))))}))});
"""


def anchor(s):
    return re.sub(r"\W+", "-", s).strip("-").lower() or "x"


def plural(n, one, many=None):
    return f"{n} {one if n == 1 else many or one + 's'}"


def keys_named(keys, L):
    """
    The keys of a song in words: "C then D". A key here is a set of notes, which C and Am share. The last one is called minor when the song
    ends on that chord and it is held much longer there than the major one, or only longer when the song starts on it too: in a round of four
    chords both are held for as long. L: the chords of the song
    """
    names = [spell(NOTE_NAMES[k], k) for k in keys]
    k = keys[-1]
    there = [(c.get("r"), c.get("k"), c["e"] - c["s"]) for c in L if not c["walk"] and c.get("key", k) == k]
    held = lambda r, kind: sum(n for *q, n in there if q == [r % 12, kind])
    if there and there[-1][:2] == ((k + 9) % 12, "m") and held(k + 9, "m") > (1 if there[0][:2] == there[-1][:2] else 1.5) * held(k, "M"):
        names[-1] = spell(NOTE_NAMES[(k + 9) % 12] + "m", k)
    return " then ".join(names)


class Page:
    def __init__(self, setup, src, songs, offsets, stream, found):
        self.setup, self.src, self.songs, self.offsets, self.stream, self.found = setup, src, songs, offsets, stream, found
        self.clips, self.strips, self._keys = [], [], {}

    # ---- times and names

    def at(self, song, t):
        """what the page calls this moment: stream time when the song is in the stream"""
        return clock(t + (self.offsets[song] or 0 if self.stream else 0))

    def title(self, i):
        return escape(self.setup.songs[i].title)

    def key(self, i):
        return keys_named(self.found["songs"][i]["keys"], self.found["chords"][i])

    # ---- sound

    def clean(self, song, name, a, b):
        """a singer or melody instrument with the neighbors taken out. Silence before the first sound, so that it fits what else is played"""
        s, j = self.songs[song], self.src.names.index(name)
        i = int((a - s["start"]) * R24)
        x = s["clean"][j][max(0, i) : int((b - s["start"]) * R24)].astype(np.float32) / 32767
        return np.r_[np.zeros(max(0, -i), np.float32), x]

    def band(self, tracks, a, b):
        return sum(audio.level(self.src.one(t, a, b, R24), 0.1) for t in tracks)

    def note_sounds(self, name, notes):
        """every held note on its own, with the keys softly under it; where each one is in the strip"""
        def one(u):
            s, a, b = self.songs[u["song"]], max(0, u["a"] - 0.15), u["b"] + 0.15
            x = audio.level(self.clean(u["song"], name, a, b), 0.1)
            if not self.src.keys:
                return x
            if u["song"] not in self._keys:
                self._keys[u["song"]] = self.src.one(self.src.keys[0], s["start"], s["start"] + len(s["clean"][0]) / R24, R24)
            i = int((a - s["start"]) * R24)
            y = self._keys[u["song"]][max(0, i) :][: len(x)]
            x[: len(y)] += 0.4 * audio.level(y, 0.1) if len(y) else 0
            return x

        text, where = audio.strip([one(u) for u in notes], R24)
        self.strips.append(text)
        return len(self.strips) - 1, where

    def button(self, x, text):
        if x is None or not len(x) or np.abs(x).max() < 1e-5:
            return ""
        self.clips.append(audio.clip(x, R24))
        return f'<button data-c="{len(self.clips) - 1}" aria-pressed="false">{escape(text)}</button>'

    def stream_button(self, song, a, b):
        o = self.offsets[song]
        if not self.stream or o is None:
            return ""
        return self.button(audio.read(self.stream, a + o, b + o, R24), "Play the stream")

    # ---- the file

    def save(self, path, title, lead, todo, body):
        js = JS.replace("__CLIPS__", json.dumps(self.clips)).replace("__STRIPS__", json.dumps(self.strips))
        head = f"<div><h1>{title}</h1><p class='soft'>{lead}</p></div>"
        if todo:
            head += f"<div class='todo'><h2>What to work on</h2><ol>{''.join(f'<li>{t}</li>' for t in todo)}</ol></div>"
        Path(path).write_text(
            f"<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'><title>{title}</title>"
            f"<meta name='viewport' content='width=device-width,initial-scale=1'><style>{CSS}</style></head><body>"
            f"<header>{head}</header><main>{body}</main>"
            f"<footer>Made from a multitrack recording. A computer read it: play the clip before you act on anything.</footer>"
            f"<script>{js}</script></body></html>",
            encoding="utf-8",
        )

    def lead(self):
        n = len(self.setup.songs)
        s = "Times are times in the stream." if self.stream else "Times are times in the recording."
        lost = [self.title(i) for i in range(n) if self.stream and self.offsets[i] is None]
        if lost:
            s += f" Not found in the stream: {', '.join(lost)}. Times in {'that song' if len(lost) == 1 else 'those songs'} are times in the recording."
        return f"{plural(n, 'song')}: {', '.join(self.title(i) for i in range(n))}. {s}"


# ---- singers and melody instruments: held notes --------------------------------------------------------------------------


def stats(notes, looks=None):
    every = [u for u in notes if u["len"] >= HELD]
    L = fair.clear(every)
    off = [u for u in L if fair.is_off(u)]
    pct = lambda Q: 100 * np.mean([fair.is_off(u) for u in Q]) if Q else 0.0
    return dict(
        every=every,
        held=L,
        n=len(L),
        unclear=len(every) - len(L),
        off=len(off),
        flat=sum(u["off"] < 0 for u in off),
        sharp=sum(u["off"] > 0 for u in off),
        pct=pct(L),
        long=pct([u for u in L if u["len"] > 1.2]),
        short=pct([u for u in L if u["len"] < 0.8]),
        shorts=sum(u["len"] < 0.8 for u in L),
        longs=sum(u["len"] > 1.2 for u in L),
        misses=off,
        parts=fair.range_parts([u["target"] for u in L], [fair.is_off(u) for u in L]),
        songs=fair.hard_songs(L, looks=looks),
        share=fair.share(L),
    )


def range_line(s):
    """the low, middle and high part of a singer's own range"""
    if not s["parts"]:
        return ""
    k = s["held"][0]["key"]
    cell = lambda name, p: f"<b>{name}</b> ({note_name(p[0], k)} to {note_name(p[1], k)}): {p[3]} of {p[2]} off"
    return f"<p class='soft'>{'. '.join(cell(n.capitalize(), p) for n, p in zip(fair.PARTS, s['parts']))}.</p>"


def sentences(s, title, people=1):
    """what the numbers say about one of so many people, in words; title(i) is the name of a song"""
    if s["n"] < 15:
        return f"Only {plural(s['n'], 'held note')} could be read, too few to say much."
    if s["off"] <= 2 or s["pct"] < 4:
        return "Nearly every held note was in tune."
    way = fair.side(s["flat"], s["sharp"])
    out = [f"The misses are mostly {way}."] if way else []
    if not way and max(s["flat"], s["sharp"]) < 2 * min(s["flat"], s["sharp"]):
        out.append("The misses go both ways.")
    if s["shorts"] >= 10 and s["longs"] >= 10 and s["short"] > s["long"]:
        k, j = round(s["short"] * s["shorts"] / 100), round(s["long"] * s["longs"] / 100)
        if fair.differ(k, s["shorts"], j, s["longs"]) * people < fair.SURE:
            out.append(
                f"Short notes are the weak spot: {s['short']:.0f} percent of those were off, against {s['long']:.0f} percent of "
                "the long ones."
            )
    if weak := fair.weak_part(s["parts"], people):
        k, n = (s["parts"][i] for i in ((0, 2) if weak == "low" else (2, 0)))
        out.append(
            f"The {weak} notes slip more: {100 * k[3] / k[2]:.0f} percent of them were off, against {100 * n[3] / n[2]:.0f} percent "
            f"of the {'high' if weak == 'low' else 'low'} ones."
        )
    for i in s["songs"]:
        k, n = sum(u["song"] == i for u in s["misses"]), sum(u["song"] == i for u in s["held"])
        out.append(f"\"{title(i)}\" went worse than the other songs: {k} of {n} notes off, against {s['off'] - k} of {s['n'] - n}.")
    return " ".join(out) or "No pattern in the misses: nothing that is more than chance."


def spots(notes, most=4):
    """the clearest misses, spread over the recording"""
    c = [
        u for u in notes
        if u["len"] >= 0.55 and fair.is_off(u) and abs(u["off"]) <= 68 and u["spread"] <= 24 and u["db"] > -14
    ]
    c.sort(key=lambda u: -min(u["len"], 2.5) * (abs(u["off"]) - 15) * 10 ** (u["db"] / 40))
    out = []
    for u in c:
        if all(abs(u["a"] - o["a"]) > 15 for o in out) and sum(o["song"] == u["song"] for o in out) < 2:
            out.append(u)
    return sorted(out[:most], key=lambda u: u["a"])


def how_far(u):
    """a dot in words, for its tip"""
    if u["state"] == 2:
        return "too unclear to call"
    what = f"{abs(u['off']):.0f} cents {'sharp' if u['off'] > 0 else 'flat'}"
    if u["state"] and abs(u["off"]) >= HALF:
        return what + ", a half step from what the others held"
    return what + ", landed between two notes" if u["state"] and abs(u["off"]) >= meant.FAR else what


def note_chart(page, notes, name):
    """every held note as a dash: time across, cents up and down"""
    songs, gap = page.setup.songs, 14
    k = (1000 - gap * (len(songs) - 1)) / sum(s.end - s.start for s in songs)
    y = lambda c: 66 - max(-65, min(65, c)) * 0.98
    x0, out, names = 0, [], ""
    strip, where = page.note_sounds(name, notes)
    where = {id(u): w for u, w in zip(notes, where)}
    for i, s in enumerate(songs):
        w = (s.end - s.start) * k
        out.append(f'<rect x="{x0:.1f}" y="{y(OFF):.0f}" width="{w:.1f}" height="{y(-OFF) - y(OFF):.0f}" class="z"/>')
        out.append(f'<line x1="{x0:.1f}" x2="{x0 + w:.1f}" y1="66" y2="66" class="m"/>')
        marked = [], []
        for u in notes:
            if u["song"] != i:
                continue
            a, b = x0 + (u["a"] - s.start) * k, x0 + (u["b"] - s.start) * k
            kind = "open" if u["state"] == 2 else "ok" if not u["state"] else "sharp" if u["off"] > 0 else "flat"
            tip = f"{page.at(i, u['a'])}: {note_name(u['target'], u['key'])}, {how_far(u)}, {u['len']:.1f} seconds"
            at = f'd="M{(a + b) / 2:.1f} {y(u["off"]):.1f}h.01"'
            if kind == "open":
                out.append(f'<path {at} class="open"/>')
            marked[kind in ("sharp", "flat")].append(
                f'<path {at} class="{"hole" if kind == "open" else kind}" data-x="{(a + b) / 2:.1f}" '
                f'data-y="{y(u["off"]):.1f}" data-p="{where[id(u)][0]},{where[id(u)][1]}" data-t="{tip}"/>'
            )
        out += marked[0] + marked[1]  # the marked ones on top
        names += f'<span style="flex:{s.end - s.start:.0f}">{page.title(i)}</span>'
        x0 += w + gap
    return (
        f'<div><svg data-v="{strip}" viewBox="0 0 1000 132" preserveAspectRatio="none" role="img" aria-label="Held notes of {escape(name)}">'
        f'{"".join(out)}</svg><div class="names">{names}</div><p class="tip" aria-live="polite">Each dot is a held note, '
        "sharp above the middle, flat below. The gray band counts as in tune. A hollow dot is too unclear to call and not counted. "
        "Tap a dot to hear that note.</p>"
        '<button data-step="-1">Previous</button><button data-step="0">Play again</button><button data-step="1">Next</button></div>'
    )


def place_block(page, name):
    """places in a song that were off the same way every time they came back: the best thing to practice"""
    h = ""
    for q in page.found["places"]:
        if q["who"] != name:
            continue
        i, way = q["song"], "sharp" if q["usual"] > 0 else "flat"
        n = len(q["times"])
        note = note_name(q["target"], q["key"])
        into = "after a breath" if q["step"] is None else (
            "sung again" if q["step"] == 0 else f"coming {'up' if q['step'] > 0 else 'down'} from {note_name(q['target'] - q['step'], q['key'])}"
        )
        h += (
            f'<div class="spot"><h3>The same spot, {way} all {n} times</h3><p>{page.title(i)}: the {note}, {into}. Usually about '
            f"{round(abs(q['usual']) / 5) * 5} cents {way}. Practice this one first.</p>"
        )
        for a, b, off in q["times"]:
            h += page.button(page.clean(i, name, max(0, a - 1.5), b + 0.5), f"{page.at(i, a)}, {abs(off)} {way}")
        h += "</div>"
    return h


def held_article(page, name, notes, looks=None, people=1):
    s = stats(notes, looks)
    h = f'<article id="{anchor(name)}"><h2>{escape(name)}</h2>'
    h += f'<p class="big"><b>{s["off"]} of {s["n"]}</b> held notes off'
    h += f' <span class="soft">({s["sharp"]} sharp, {s["flat"]} flat)</span>' if s["off"] else ""
    h += f' <span class="soft">{s["unclear"]} more were too unclear to call.</span></p>' if s["unclear"] else "</p>"
    kind = next((t.kind for t in page.src.melody if t.name == name), None)
    if kind:  # an instrument plays many short notes, and "0 off" must not read as "never off"
        short = sum(u["len"] < HELD for u in notes)
        h += "<p>Only notes held for half a second or longer were checked."
        h += f" {plural(short, 'shorter note')} {'was' if short == 1 else 'were'} not, and some of those can be off." if short else ""
        h += f" Notes under {'about B1, two octaves' if kind == 'low' else 'F#3, the F sharp'} below middle C, were not read.</p>"
    h += f"<p>{sentences(s, page.title, people)}</p>" + range_line(s) + place_block(page, name) + (note_chart(page, s["every"], name) if s["every"] else "")
    keys = page.src.keys or page.src.guitar
    for u in spots(s["held"]):
        a, b = max(0, u["a"] - 2.5), u["b"] + 1.5
        x = audio.level(page.clean(u["song"], name, a, b), 0.1)
        with_band = ""
        if keys:
            y = page.band(keys[:1], a, b)
            n = min(len(x), len(y))
            x, with_band = x[:n] + 0.4 * y[:n], f" with the {'keys' if page.src.keys else 'guitar'}"
        h += (
            f'<div class="spot"><h3>{page.at(u["song"], u["a"])}, {page.title(u["song"])}</h3><p>About '
            f"{round(abs(u['off']) / 5) * 5} cents {'sharp' if u['off'] > 0 else 'flat'} on {note_name(u['target'], u['key'])}, "
            f"held for {u['len']:.1f} seconds.</p>"
            + page.button(x, f"Play {name}{with_band}")
            + page.stream_button(u["song"], a, b)
            + "</div>"
        )
    return h + "</article>", s


CENTS = (
    f"Off means at least {OFF} cents, on a note held for half a second or longer. A cent is one hundredth of the step from one "
    f"piano key to the next, so {OFF} is about a third of the way to the next key."
)


def clip_list(page, tracks):
    """tracks that ran out of room while recording"""
    names = {t.name for t in tracks}
    out = {}
    for i, s in enumerate(page.found["songs"]):
        for name, times in s["clipped"].items():
            if name in names:
                out.setdefault(name, []).extend(page.at(i, t) for t in times)
    return out


def clip_text(top):
    return [
        f"<b>{escape(n)}</b>: the channel hit its top and clipped at {', '.join(t[:4])}"
        + (f" and {len(t) - 4} more times" if len(t) > 4 else "") + ". Turn its input gain down a little."
        for n, t in top.items()
    ]


def level_table(page, names):
    lv = page.found.get("levels")
    if not lv:
        return None
    j = [page.src.names.index(n) for n in names]
    return np.array([[row[k] for k in j] for row in lv], float)


RANGE = (
    "The light band is the range the true share most likely lies in: a few unlucky phrases can move a singer that far. When two bands "
    "overlap a lot, the two singers did about the same. The order is the alphabet, not a ranking."
)


def apart_line(apart, shares):
    """one sentence on whether the differences between singers mean anything"""
    if sum(s["percent"] is not None for s in shares) < 2:
        return "There are too few notes to compare singers."
    if not apart:
        return "No real difference between singers: what you see here can be luck."
    line = lambda way, many: " and ".join(escape(n) for n in sorted(apart) if apart[n] == way) + f" {many} off clearly {way} often than the others."
    out = []
    for way in ("more", "less"):
        if k := sum(v == way for v in apart.values()):
            out.append(line(way, "was" if k == 1 else "were"))
    rest = sum(s["percent"] is not None for s in shares) - len(apart)
    return " ".join(out) + (" Between the rest there is no real difference." if rest > 1 else "")


def together_part(page, names):
    """do the singers start and end a phrase together: the loosest endings of every song, with all voices to play"""
    h, todo, ends = "", [], []
    for i, q in enumerate(page.found["together"]):
        E, S = q["ends"], q["starts"]
        if len(E["moments"]) < 5:
            continue
        ends += E["moments"]
        start = f"Starts were usually {S['usual']} ms apart from the first to the last singer, endings " if len(S["moments"]) >= 5 else "Endings were usually "
        h += f'<div class="spot"><h3>{page.title(i)}</h3><p>{start}{E["usual"]} ms{"" if len(S["moments"]) >= 5 else " apart from the first to the last singer"}.</p>'
        loose = sorted([m for m in E["moments"] if m["spread"] > LOOSE and m["t"] > page.setup.songs[i].start], key=lambda m: -m["spread"])[:3]
        for m in sorted(loose, key=lambda m: m["t"]):
            first, last = m["who"][0][0], m["who"][-1][0]
            a, b = max(0, m["t"] - 2.5), m["t"] + 2
            x = sum(page.clean(i, n, a, b) for n in names)
            h += (
                f"<div class='row two'><div>{page.at(i, m['t'])}: {escape(first)} let go first, {escape(last)} last, "
                f"{m['spread'] / 1000:.1f} seconds later.</div>{page.button(x, 'Play')}</div>"
            )
        h += "</div>"
    if not h:
        return "", []
    late = sum(m["spread"] > LOOSE for m in ends)
    if len(ends) >= 10 and late >= 0.3 * len(ends):
        todo.append(f'<a href="#together">Ending together</a>: {late} of {len(ends)} endings were more than {LOOSE} ms apart.')
    return (
        "<section id='together'><h2>Starting and ending together</h2><p class='soft'>Only starts and ends that at least three singers "
        f"share. 1,000 ms is one second. In a listening test, people noticed it when starts were about 40 ms looser. "
        f"Endings more than {LOOSE} ms apart are listed, each with all voices to play. A harmony that holds on while the others stop can be meant.</p>" + h + "</section>", todo
    )


def parts_part(page, names):
    """who sings which part, and the moments where singers of one part had two notes at once, with their voices to play"""
    h = ""
    for i in range(len(page.setup.songs)):
        N = [u for u in page.found["voice_notes"] if u["song"] == i]
        if len({u["who"] for u in N}) < 2 or len(N) < 40:
            continue
        who, moments = parts.groups(N), parts.strays(N)
        if len(who[0]) < 2:
            continue  # everybody alone only means that the song was too short to tell
        many = lambda who: escape(" and ".join(filter(None, [", ".join(who[:-1]), who[-1]])))
        h += f'<div class="spot"><h3>{page.title(i)}</h3><p>' + "<br>".join(
            (f"The same notes: {many(p)}" if len(p) > 1 else f"A part alone: {many(p)}") for p in who
        ) + "</p>"
        for q in moments:
            a, b = max(0, q["a"] - 2.5), q["b"] + 1.5
            x = sum(page.clean(i, n, a, b) for n in q["notes"][0] + q["notes"][1])
            one, two = (f"{many(w)} sang {spell(NOTE_NAMES[k % 12], q['key'])}" for w, k in zip(q["notes"], q["keys"]))
            h += f"<div class='row two'><div>{page.at(i, q['a'])}: {one}, {two}.</div>{page.button(x, 'Play')}</div>"
        h += "</div>"
    return h and (
        "<section id='parts'><h2>Who sang which part</h2><p class='soft'>Read from the notes: singers who have the same note most of the time, "
        "in any octave, are on one part. Moments where one of them had another note for once are listed. It was in tune, so no "
        "other check finds it. It can be meant, so listen first.</p>" + h + "</section>"
    )


def tuned_by(found):
    """a sentence about what the notes were measured against, when it wasn't the keys"""
    if found["tuned_by"] == "keys" or not found["voice_notes"] + found["melody_notes"]:
        return ""
    d = found["tuning"]
    where = f", about {abs(d):.0f} cents {'above' if d > 0 else 'below'} standard tuning" if abs(d) >= 2 else ""
    return {
        "guitar": f"There were no keys to compare with, so notes were measured against the guitar{where}.",
        "voices": f"There were no keys or guitar to compare with, so notes were measured against what most singers held{where}.",
        "": "There were no keys or guitar to compare with, so notes were measured against standard tuning (A is 440 Hz). If the whole group "
        "was tuned higher or lower, good notes can be marked.",
    }[found["tuned_by"]]


def singers(page, path):
    names = [t.name for t in page.src.voices]
    articles, st, looks = [], {}, len(names) * len(page.setup.songs)
    for n in names:
        h, st[n] = held_article(page, n, [u for u in page.found["voice_notes"] if u["who"] == n], looks, len(names))
        articles.append(h)
    shown = sorted([n for n in names if st[n]["n"]], key=str.casefold)
    top = max([st[n]["share"]["high"] for n in shown if st[n]["share"]["percent"] is not None] + [1])

    def row(n):
        s = st[n]
        q, w = s["share"], lambda v: f"{100 * v / top:.1f}%"
        bar, num = "", f"{s['off']} of {s['n']}"
        if q["percent"] is not None:
            bar = (
                f'<i style="left:{w(q["low"])};width:{w(q["high"] - q["low"])}"></i><b class="f" style="width:{w(100 * s["flat"] / s["n"])}">'
                f'</b><b class="s" style="width:{w(100 * s["sharp"] / s["n"])}"></b>'
            )
            num = f"{s['pct']:.0f}%"
        return f'<div class="row"><div><a href="#{anchor(n)}">{escape(n)}</a></div><div class="bar">{bar}</div><div class="num">{num}</div></div>'

    rows = "".join(row(n) for n in shown)
    todo = []
    for q in page.found["places"]:
        if q["who"] in names:
            way = "sharp" if q["usual"] > 0 else "flat"
            todo.append(
                f'<a href="#{anchor(q["who"])}">{escape(q["who"])}</a>: one spot in {page.title(q["song"])} was {way} all '
                f"{len(q['times'])} times."
            )
    for n in shown:
        if page.found["apart"].get(n) == "more":
            s = st[n]
            todo.append(f'<a href="#{anchor(n)}">{escape(n)}</a>: {s["off"]} of {s["n"]} held notes were off. {sentences(s, page.title, len(names))}')
    body = (
        f"<section><h2>How often each singer was off</h2><p><b>{apart_line(page.found['apart'], [st[n]['share'] for n in shown])}</b></p>"
        f"<p class='soft'>{CENTS}</p><p class='soft'>{RANGE}</p>"
        "<p class='key'><span><i class='f'></i>Flat</span><span><i class='s'></i>Sharp</span></p>" + rows + "</section>"
        "<section><h2>Singer by singer</h2><p class='soft'>In each clip the note comes about 2.5 seconds in.</p>"
        + "".join(articles) + "</section>"
    )
    h, t = together_part(page, names)
    body, todo = body + h + parts_part(page, names), todo + t
    cols, lv = "", level_table(page, names)
    if lv is not None and len(names) > 1:
        ok = ~np.isnan(lv)
        mean = {n: float(lv[ok[:, k], k].mean()) for k, n in enumerate(names) if ok[:, k].any()}
        if mean:
            best = max(mean, key=mean.get)
            low = min(mean, key=mean.get)
            word = lambda n: "loudest" if n == best else f"{mean[best] - mean[n]:.0f} dB under {escape(best)}"
            cols += (
                "<section id='level'><h2>How loud each voice was in the stream</h2><p class='soft'>Average over the songs, only "
                "while that singer sings. If the quietest one leads, bring that microphone up.</p>"
                + "".join(
                    f'<div class="row two"><div>{escape(n)}</div><div class="num">{word(n)}</div></div>'
                    for n in sorted(mean, key=lambda n: -mean[n])
                )
                + "</section>"
            )
            if mean[best] - mean[low] >= 6:
                todo.append(
                    f'<a href="#level">The mix</a>: {escape(low)} was the quietest voice, about {mean[best] - mean[low]:.0f} dB '
                    f"under {escape(best)}. Fine for a backing singer, not for the lead."
                )
    vt = page.found["voice_timing"]
    if vt:
        def word(ms):
            return "with the group" if abs(ms) <= 10 else f"{abs(ms):.0f} ms {'late' if ms > 0 else 'early'}"

        cols += (
            "<section><h2>Who was early or late</h2><p class='soft'>Each singer against all the others. Under about 30 ms is very "
            "hard to hear.</p>"
            + "".join(
                f'<div class="row two"><div>{escape(n)}</div><div class="num">{word(v["ms"])}</div></div>'
                for n, v in sorted(vt.items(), key=lambda q: q[1]["ms"])
            )
            + "</section>"
        )
        for n, v in vt.items():
            if abs(v["ms"]) >= 40:
                todo.append(f"{escape(n)}: usually about {abs(v['ms']):.0f} ms {'behind' if v['ms'] > 0 else 'ahead of'} the others.")
    todo += clip_text(clip_list(page, page.src.voices))
    body += f"<div class='cols'>{cols}</div>" if cols else ""
    by = tuned_by(page.found)
    body += f"<section><h2>How far to trust this</h2><ul>{by and f'<li>{by}</li>'}" + """
<li>Every note that seemed off was read three more times in other ways. Where those didn't agree, or the note wasn't off all the way
through, its dot is hollow and it isn't counted.</li>
<li>In the demo recording with planted mistakes, 27 of 28 were found, the other one was called unclear, and none of 245 good notes was marked.
Real voices are harder, and nobody checked these notes by ear: play a note before you bring it up with anyone.</li>
<li>Slides and expressive singing can count as off.</li>
<li>A steady note that belongs to another chord is usually not counted as wrong. But one a half step from what the others held can be marked
when nobody else had it. If it was meant, leave it.</li>
<li>Two singers on one microphone can't be told apart.</li>
<li>Compare a singer with their own last recording rather than with the singer next to them: parts are not equally hard.</li>
</ul></section>"""
    page.save(path, "Singers, one by one", page.lead(), todo or ["Nothing stands out."], body)


# ---- instruments ------------------------------------------------------------------------------------------------------------


def tempo_chart(page):
    S = page.found["songs"]
    songs, gap = page.setup.songs, 14
    k = (1000 - gap * (len(songs) - 1)) / sum(s.end - s.start for s in songs)
    x0, out, names = 0, [], ""
    y = lambda p: max(3, min(129, 88 - p * 6.4))
    for i, s in enumerate(songs):
        w, t = (s.end - s.start) * k, S[i]["tempo"]
        out.append(f'<rect x="{x0:.1f}" y="0" width="{w:.1f}" height="132" class="z"/>')
        for p in (-5, 0, 5, 10):
            out.append(f'<line x1="{x0:.1f}" x2="{x0 + w:.1f}" y1="{y(p):.1f}" y2="{y(p):.1f}" class="m"/>')
        label = "no steady beat found"
        if t:
            pts = [(x0 + (u - s.start) * k, y(100 * (v / t["start"] - 1)), u, v) for u, v in t["line"]]
            d, last = "", None
            for px, py, u, _ in pts:
                d += f"{'L' if last is not None and u - last < 7 else 'M'}{px:.1f} {py:.1f}"
                last = u
            out.append(f'<path d="{d}" class="tempo"/>')
            for px, py, u, v in pts:
                p = 100 * (v / t["start"] - 1)
                tip = f"{page.at(i, u)}: {v:.0f} beats a minute"
                tip += f", {abs(p):.0f} percent {'faster' if p > 0 else 'slower'} than the start" if abs(p) >= 0.5 else ""
                out.append(f'<path d="M{px:.1f} {py:.1f}h.01" class="hit" data-x="{px:.1f}" data-y="{py:.1f}" data-t="{tip}"/>')
            label = f"{t['start']:.0f} to {t['end']:.0f}"
        names += f'<span style="flex:{s.end - s.start:.0f}">{page.title(i)}<br>{label}</span>'
        x0 += w + gap
    return (
        '<div><svg viewBox="0 0 1000 132" preserveAspectRatio="none" role="img" aria-label="Tempo over each song, compared with '
        f'its own start">{"".join(out)}</svg><div class="names">{names}</div><p class="tip" aria-live="polite">The thin lines are '
        "5 percent slower, the starting tempo, 5 and 10 percent faster. Point at or tap the line for the number.</p></div>"
    )


def drums_part(page):
    todo, spots_, S = [], "", page.found["songs"]
    jit = [s["tempo"]["jitter"] for s in S if s["tempo"] and s["tempo"]["jitter"] is not None]
    if not any(s["tempo"] for s in S):
        return "<p>No steady beat could be read from the drum tracks.</p>", todo, "No steady beat found"
    for i, s in enumerate(S):
        t = s["tempo"]
        if not t:
            continue
        change = 100 * (t["end"] / t["start"] - 1)
        far = max(("fastest", "slowest"), key=lambda q: abs(t[q] / t["start"] - 1))
        most = 100 * (t[far] / t["start"] - 1)
        if abs(most) < 4:
            continue
        a, b = t["line"][0][0], t[far + "_at"]
        text = f"About {t['start']:.0f} beats a minute at the start, {t[far]:.0f} at {page.at(i, b)}, {t['end']:.0f} at the end."
        spots_ += (
            f'<div class="spot"><h3>{page.title(i)}</h3><p>{text}</p>'
            + page.button(page.src.drum_sum(max(0, a - 4), a + 6, R24), f"Play the drums at {page.at(i, a)}")
            + page.button(page.src.drum_sum(b - 5, b + 5, R24), f"Play the drums at {page.at(i, b)}") + "</div>"
        )
        if abs(change) >= 4:
            todo.append(
                f'<a href="#drums">Tempo</a>: {page.title(i)} {"speeds up" if change > 0 else "slows down"} from about '
                f"{t['start']:.0f} to {t['end']:.0f} beats a minute."
            )
    h = "<p>A song that gets faster or slower on purpose shows up here too.</p>" + tempo_chart(page) + spots_
    if jit:
        h = f"<p>Half of the beats land within {np.median(jit):.0f} thousandths of a second of a steady pulse.</p>" + h
    return h, todo, "Tempo changes in " + plural(len(todo), "song") if todo else "Tempo holds"


def together(page, name):
    """how a player sits against the drums"""
    T = [(i, q) for i, s in enumerate(page.found["timing"]) for q in s if q["who"] == name]
    if not T:
        return "", []
    ms = [q["ms"] for _, q in T]
    todo, m = [], float(np.median(ms))
    where = "with the drums" if abs(m) < 12 else f"about {abs(m):.0f} ms {'behind' if m > 0 else 'ahead of'} the drums"
    h = f"<p>Usually {where}."
    for i, q in T:
        if abs(q["ms"]) >= 20:
            side = "behind" if q["ms"] > 0 else "ahead of"
            todo.append(f"{escape(name)}: about {abs(q['ms']):.0f} ms {side} the drums in {page.title(i)}.")
            h += f" In {page.title(i)}: {abs(q['ms']):.0f} ms {side} the drums."
    return h + "</p>", todo


def suspect_article(page, tracks, checks, kind):
    names = " and ".join(t.name for t in tracks)
    count, S = sum(c["count"] for c in checks), [q for c in checks for q in c["suspects"]]
    S = sorted(sorted(S, key=lambda q: -q["weight"])[:6], key=lambda q: q["t"])
    big = f"{plural(len(S), 'moment')} to check by ear" if S else "No clear wrong notes"
    h = f'<article id="{kind}"><h2>{escape(names)}</h2><p class="big"><b>{big}</b></p><p>The check read about {count:,} notes.</p>'
    todo = []
    for t in tracks:
        x, y = together(page, t.name)
        h, todo = h + (x if len(tracks) == 1 else x.replace("<p>", f"<p><b>{escape(t.name)}</b>: ", 1)), todo + y
    if kind == "bass":
        c = [c["cents"] for c in checks if c["cents"] is not None]
        d = pitch.off_grid(np.median(c), page.found["tuning"]) if c else 0
        if abs(d) >= 12:
            than = {"keys": "the keys", "guitar": "the guitar", "voices": "the singers", "": "standard tuning"}[page.found["tuned_by"]]
            say = f"tuned about {abs(d):.0f} cents {'above' if d > 0 else 'below'} {than}. Check it with a tuner."
            h += f"<p>The bass is {say}</p>"
            todo.append(f"The bass is {say}")
    else:
        usual = {i: dict.fromkeys(spell(NOTE_NAMES[p], k) for p, k in c["usual"]) for i, c in enumerate(checks) if c["usual"]}
        if usual:
            w = "; ".join(f"{page.title(i)}: {', '.join(names)}" for i, names in usual.items())
            h += f"<p class='soft'>Notes outside the key that come back again and again are left out, they are meant: {w}.</p>"
    for q in S:
        i, n = q["song"], note_name(q["note"], q["key"])
        why = []
        if kind == "bass":
            why.append(f"{n} for {q['len']:.1f} seconds")
            if q["out"]:
                why.append(f"outside the key of {spell(NOTE_NAMES[q['key']], q['key'])}")
            if q["clash"]:
                why.append("a half step from what the keys hold")
        else:
            why.append(f"{n}, outside the key of {spell(NOTE_NAMES[q['key']], q['key'])}")
            if q["slip"]:
                why.append("struck together with the key next to it")
        text = ", ".join(why) + "."
        if q["chord"]:
            text += f" The chord there reads as {spell(q['chord'], q['key'])}."
        a, b = q["t"] - 3, q["t"] + q["len"] + 2.5
        both = [*page.src.bass, *page.src.keys]
        h += (
            f'<div class="spot"><h3>{page.at(i, q["t"])}, {page.title(i)}</h3><p>{text}</p>'
            + page.button(page.band(tracks, a, b), f"Play {names}")
            + (page.button(page.band(both, a, b), "Play bass and keys") if page.src.bass and page.src.keys else "")
            + page.stream_button(i, a, b) + "</div>"
        )
    if S:
        todo.append(f'<a href="#{kind}">{escape(names)}</a>: {big}.')
    return h + "</article>", todo


def instruments(page, path):
    src, todo, arts = page.src, [], ""
    if src.drums:
        h, t, big = drums_part(page)
        todo += t
        arts += f'<article id="drums"><h2>Drums</h2><p class="big"><b>{big}</b></p>{h}</article>'
    if src.bass:
        h, t = suspect_article(page, src.bass, page.found["bass"], "bass")
        arts, todo = arts + h, todo + t
    if src.keys:
        h, t = suspect_article(page, src.keys, page.found["keys"], "keys")
        arts, todo = arts + h, todo + t
    for g in src.guitar:
        x, t = together(page, g.name)
        arts += f"<article id='{anchor(g.name)}'><h2>{escape(g.name)}</h2>{x or '<p>Too few clear strums to time.</p>'}"
        arts += "<p class='soft'>For guitar only timing and level are checked, not the notes.</p></article>"
        todo += t
    for m in src.melody:
        h, s = held_article(page, m.name, [u for u in page.found["melody_notes"] if u["who"] == m.name])
        arts += h
        if s["n"] >= 15 and s["pct"] >= 8:
            todo.append(f'<a href="#{anchor(m.name)}">{escape(m.name)}</a>: {s["off"]} of {s["n"]} held notes were off.')
    players = src.melody + src.keys + src.guitar + src.bass
    todo += clip_text(clip_list(page, players + src.drums))
    names = [t.name for t in players] + (["Drums"] if src.drums else [])
    lv, table = level_table(page, names), ""
    if lv is not None and names:
        base = "all voices together" if src.voices else "the whole mix"
        head = "".join(f"<th>{page.title(i)}</th>" for i in range(len(page.setup.songs)))
        cell = lambda v: "" if np.isnan(v) else f"{v:+.0f}"
        rows = "".join(f"<tr><td>{escape(n)}</td>{''.join(f'<td>{cell(v)}</td>' for v in lv[:, k])}</tr>" for k, n in enumerate(names))
        table = (
            f"<section><h2>How loud each instrument was in the stream</h2><p class='soft'>dB against {base}, only while it plays. "
            f"Minus 10 is about half as loud.</p><div class='scroll'><table><thead><tr><th></th>{head}</tr></thead>"
            f"<tbody>{rows}</tbody></table></div></section>"
        )
    model = "" if has_piano_model() else " The optional piano model was not installed, so more small notes were missed."
    by = tuned_by(page.found)
    trust = f"""<section><h2>How far to trust this</h2><ul>{by and f"<li>{by}</li>"}
<li>A note outside the key is not a mistake by itself. Color notes, walk-ups and borrowed chords are often played on purpose, so
this page only points to moments that happen once and don't fit. Ask the player.</li>
<li>A wrong piano note that is still in the key can slip past.{model}</li>
<li>Wrong notes put into a real recording on purpose: 19 of 30 were found on bass and 16 of 30 on piano. So a clean page doesn't
prove that every note was right. A wrong note that comes back three times is taken as meant.</li>
<li>Tuning is surer: 39 of 40 detuned violin notes were found, in a test of the older scripts this tool was made from.</li>
<li>Instrument levels were about 1.5 dB off in the same kind of test for bass and drums.</li></ul></section>"""
    page.save(path, "The instruments", page.lead(), todo or ["Nothing stands out."], f"<section>{arts}</section>{table}{trust}")


# ---- chord charts -------------------------------------------------------------------------------------------------------------


def bar_lines(song, L):
    """
    The first beat of every bar: the place in the count where most chords change. It may move in the song, after a bar of two beats or when
    the count slipped by one, but a move has to win as much as four chords that last a bar: a few early or late chords are no new count.
    """
    if not song["tempo"]:
        return None, 0.6
    b = np.array(song["tempo"]["beats"])
    beat, n = float(np.median(np.diff(b))), song["beats"]
    score, moves = np.zeros(n), []
    for c in L:
        i = int(np.abs(b - c["s"]).argmin())
        if c["walk"] or abs(b[i] - c["s"]) >= 0.3 * beat:
            continue
        stay, best = score, score.max() - 4
        moves.append((i, np.where(stay >= best, np.arange(n), score.argmax())))
        score = np.maximum(stay, best)
        score[i % n] += min((c["e"] - c["s"]) / beat, 4) / 4
    place = np.full(len(b), score.argmax())
    for i, before in moves[::-1]:
        place[:i] = before[place[0]]
    return b[np.arange(len(b)) % n == place], beat


def charts(page, path):
    body = ""
    for i, song in enumerate(page.found["songs"]):
        L = page.found["chords"][i]
        if not L:
            continue
        d, beat = bar_lines(song, L)

        def word(c):
            n = escape(spell(c["name"], c.get("key")))
            if c["walk"]:
                return f'<span class="w">{n}</span>'
            return f'<span class="c{" pass" if c["e"] - c["s"] < 1.25 * beat else ""}">{n}</span>'

        def free(cs):
            rows, r = "", []
            for c in [*cs, None]:
                if r and (c is None or c["s"] - r[0]["s"] > 8 and not c["walk"]):
                    rows += f'<div class="bars"><span>{page.at(i, r[0]["s"])}</span><div class="free">{" ".join(map(word, r))}</div></div>'
                    r = []
                if c:
                    r.append(c)
            return rows

        if d is None or len(d) < 4:
            rows = free(L)
        else:
            early = 0.35 * beat
            rows, bars = "", []
            for k, x in enumerate(d):
                y = d[k + 1] if k + 1 < len(d) else x + song["beats"] * beat
                m = [c for c in L if x - early <= c["s"] < y - early]
                hold = "" if m and m[0]["s"] <= x + 0.45 * beat else '<span class="hold" title="the chord before keeps going">%</span>'
                bars.append((x, f'<div class="one">{hold}{" ".join(map(word, m))}</div>'))
            while bars and 'class="c' not in bars[-1][1]:
                bars.pop()
            for k in range(0, len(bars), 4):
                four = "".join(b for _, b in bars[k : k + 4])
                rows += f'<div class="bars"><span>{page.at(i, bars[k][0])}</span><div class="four">{four}</div></div>'
            before = free([c for c in L if c["s"] < d[0] - early])
            after = free([c for c in L if c["s"] >= d[-1] + song["beats"] * beat - early])
            rows = (f"<h3>Before the drums</h3>{before}<h3>With the drums</h3>" if before else "") + rows
            rows += f"<h3>Ending</h3>{after}" if after else ""
        body += f"<section><h2>{page.title(i)}</h2><p class='soft'>Key of {page.key(i)}.</p>{rows}</section>"
    if not body:
        return False
    lead = page.lead() + " Read from the keys and the bass."
    how = (
        '<section><h2>How to read it</h2><p class="key"><span><span class="c">F#m7</span>a chord</span><span><span class="c pass">'
        'G#7sus4</span>a passing chord, about a beat or less</span><span><span class="w">F#</span>a single walking note</span><span>'
        '<span class="hold">%</span>the chord before keeps going</span></p><p>Each row is four bars.</p></section>'
    )
    short = (
        "On made-up songs where every chord is known, 95 percent of the short chords it wrote down were real, and 90 percent of the "
        "passing chords had the right root and third."
        if has_piano_model()
        else "The optional piano model was not installed. Main chords are fine without it, passing chords are clearly less sure."
    )
    trust = f"""<section><h2>How far to trust this</h2><ul><li>{short}</li>
<li>The root and the bass note are the safest part. Colors such as add9, sus and 6 are less sure. One chord can have two right
names: C6 and Am7/C are the same notes.</li>
<li>It hears only the keys and the bass. A chord that only the voices or a guitar finish is missing its color here.</li>
<li>A 5, as in F5, or no3 means no clear third was heard.</li>
<li>The first beat of the bar is a guess from where the chords change.</li></ul></section>"""
    page.save(path, "Every chord", lead, [], how + body + trust)
    return True


def write_all(out, setup, src, songs, offsets, stream, found):
    """returns the pages written"""
    out = Path(out)
    new = lambda: Page(setup, src, songs, offsets, stream, found)
    done = []
    if src.voices:
        singers(new(), out / "singers.html")
        done.append("singers.html")
    if src.drums or src.bass or src.keys or src.guitar or src.melody:
        instruments(new(), out / "instruments.html")
        done.append("instruments.html")
    if src.keys and charts(new(), out / "chords.html"):
        done.append("chords.html")
    for f in {"singers.html", "instruments.html", "chords.html"} - set(done):
        (out / f).unlink(missing_ok=True)  # from an earlier check, of a track that is skipped now
    part = out / "results.part"  # a run that breaks off here leaves no half file behind
    part.write_text(json.dumps(found, ensure_ascii=False, default=float, indent=1), encoding="utf-8")
    part.replace(out / "results.json")
    return done
