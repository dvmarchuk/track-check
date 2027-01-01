"""
Which word was on which note. Optional: needs faster-whisper (requirements-words.txt).

Every singer's own microphone is written down by itself. One machine reading makes mistakes, but the singers sing the same words at
the same time, so they correct each other: the word most of them agree on is kept (agree).
Better: paste the song sheet, each verse and chorus once. Then the words are the sheet's own and the machine only says when each one
was sung, also when the group repeats a chorus or jumps back (fit).
"""

import re
from difflib import SequenceMatcher

import numpy as np

# what the model likes to write when nobody sings
EMPTY = re.compile(
    r"субтитр|корректор|редактор|продолжение следует|спасибо за (просмотр|внимание)|подпис|музыка|subtitle|caption|thanks for watching"
    r"|субтитри|дякую за перегляд|amara", re.I
)


def transcribe(model, x, language=None, start=0.0):
    """x: one voice at 16 kHz. [[word, start, end, sureness], ...] in seconds of the recording"""
    top = np.abs(x).max(initial=0)
    if top < 1e-4:
        return [], language
    seg, info = model.transcribe((x / top * 0.9).astype(np.float32), language=language, word_timestamps=True, beam_size=5,
                                 condition_on_previous_text=False)
    out = []
    for s in seg:
        if s.avg_logprob < -0.9 or EMPTY.search(s.text):
            continue
        out += [[w.word.strip(), w.start + start, w.end + start, w.probability] for w in s.words if w.word.strip()]
    return out, info.language


EDGE = ".,!?;:-–—«»\"… "


def audio_16k(x, rate=24000):
    """a voice as transcribe() wants it"""
    import soxr

    return soxr.resample(np.asarray(x, np.float32), rate, 16000)


def active(voice, start, rate, under=22):
    """f(a, b) -> True when this singer was singing then. voice: the cleaned voice from `start` on."""
    hop = rate // 20
    x = np.asarray(voice[: len(voice) // hop * hop], np.float32).reshape(-1, hop)
    e = 10 * np.log10(np.mean(x**2, 1) + 1e-9)
    on = e > np.percentile(e, 90) - under

    def f(a, b):
        k = on[max(0, int((a - start) * 20)) : int((b - start) * 20) + 1]
        return bool(len(k) and k.mean() >= 0.4)

    return f


def plain(w):
    return re.sub(r"[^\w]", "", w.lower().replace("ё", "е"))


def _like(a, b):
    a, b = plain(a), plain(b)
    return 1.0 if a == b else SequenceMatcher(None, a, b).ratio()


def _join(slots, words, who):
    """puts one singer's words into the slots, in order: same word or a similar one, near in time"""
    n, m = len(slots), len(words)
    mid = np.array([np.median([w[1] for _, w in s]) for s in slots])
    D = np.zeros((n + 1, m + 1))
    B = np.zeros((n + 1, m + 1), int)
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            far = abs(mid[i - 1] - words[j - 1][1])
            s = -9.0
            if far < 2.0:
                s = max(_like(w[0], words[j - 1][0]) for _, w in slots[i - 1]) - 0.25 - 0.35 * far
            c = (D[i - 1, j - 1] + s, D[i - 1, j], D[i, j - 1])
            B[i, j] = int(np.argmax(c))
            D[i, j] = c[B[i, j]]
    i, j, out = n, m, []
    while i or j:
        b = B[i, j] if i and j else (1 if i else 2)
        if b == 0:
            out.append(slots[i - 1] + [(who, words[j - 1])])
            i, j = i - 1, j - 1
        elif b == 1:
            out.append(slots[i - 1])
            i -= 1
        else:
            out.append([(who, words[j - 1])])
            j -= 1
    return out[::-1]


def agree(heard, singing=None, every=False):
    """
    heard: {singer: transcribe(...)}. singing: {singer: f(a, b) -> True when that singer was singing then}, to drop words that
    were made up. Returns the words of the song: [{word, start, end, sure, by}], where by is how many singers had it.
    """
    H = {}
    for w, q in heard.items():
        q = [x for x in q if not singing or w not in singing or singing[w](x[1], x[2])]
        if q:
            H[w] = q
    if not H:
        return []
    order = sorted(H, key=lambda w: -np.sum([x[3] for x in H[w]]))
    slots = [[(order[0], x)] for x in H[order[0]]]
    for w in order[1:]:
        slots = _join(slots, H[w], w)
    out = []
    for s in slots:
        votes = {}
        for _, x in s:
            v = votes.setdefault(plain(x[0]), [0.0, x[0], 0.0, 0])
            v[0] += x[3] + 0.3
            v[3] += 1
            if x[3] > v[2]:
                v[1], v[2] = x[0], x[3]
        k, (score, text, _, by) = max(votes.items(), key=lambda v: v[1][0])
        a, b = float(np.median([x[1] for _, x in s])), float(np.median([x[2] for _, x in s]))
        present = sum(q[0][1] - 1 <= a <= q[-1][2] + 1 for q in H.values())
        if len(s) == 1 and present >= 3 and not every:
            continue  # only one of many heard it
        out.append(dict(word=text.strip(EDGE), start=round(a, 2), end=round(max(b, a + 0.05), 2),
                        sure=round(score / sum(v[0] for v in votes.values()) * min(1, by / 2), 2), by=by))
        if every:
            out[-1]["all"] = [x[0] for _, x in s]
    return [w for w in sorted(out, key=lambda w: w["start"]) if w["word"]]


def fit(sheet, heard, singing=None):
    """
    sheet: the song's words as text, one line of the song per line, every part once. Returns the same list as agree(), with the
    sheet's words, in the order they were really sung, and with the line and the place (at) each one has on the sheet.
    """
    rows = [r.split() for r in sheet.splitlines() if r.strip()]
    W = [w for r in rows for w in r if plain(w)]
    first, k = np.zeros(len(W) + 1, bool), 0
    for r in rows:
        first[k] = True
        k += sum(bool(plain(w)) for w in r)
    first = first[: len(W)]
    slots = agree(heard, singing, every=True)
    if not W or not slots:
        return []
    n, m = len(slots), len(W)
    like = np.array([[max(_like(x, w) for x in s["all"]) for w in W] for s in slots])
    last = np.append(first[1:], True)
    J = np.arange(m)
    step = np.where(J[None] > J[:, None], -0.3 * (J[None] - J[:, None] - 1), -np.inf)  # from, to: go on, maybe past a few words
    for d in range(3):  # or jump to the start of any line, or just after it
        at = np.flatnonzero(first) + d
        at = at[at < m]
        step[:, at] = np.maximum(step[:, at], np.where(last[:, None], -0.8, -1.6) - 0.3 * d)
    D, back, hit = -0.3 * np.minimum(J, 3).astype(float) + 0.0, [], []
    D[~first & (J > 3)] = -2.0
    for i in range(n):
        go = D[:, None] + step if i else np.broadcast_to(D, (m, m))
        frm = np.argmax(go, 0)
        yes, no = go[frm, J] + 1.5 * like[i] - 0.8, D - 0.1
        hit.append(yes > no)
        back.append(np.where(hit[-1], frm, J))
        D = np.maximum(yes, no)
    j, path = int(np.argmax(D)), []
    for i in range(n - 1, -1, -1):
        if hit[i][j]:
            path.append((i, j))
        j = int(back[i][j])
    path, out = path[::-1], []
    line = np.cumsum(first) - 1

    def add(js, a, b):  # words nobody's reading had
        for q, z in enumerate(js):
            out.append(dict(word=W[z], start=round(a + (b - a) * q / len(js), 2), end=round(a + (b - a) * (q + 1) / len(js), 2),
                            sure=0.0, by=0, line=int(line[z]), at=int(z)))

    for k, (i, j) in enumerate(path):
        s, was = slots[i], path[k - 1][1] if k else -9
        if k and was < j <= was + 4:
            gap, b = list(range(was + 1, j)), s["start"]
            add(gap, min(slots[path[k - 1][0]]["end"], b - 0.1 * len(gap)), b)
        else:  # a new place: finish the line before and begin this one, if a word or two is missing
            rest = [z for z in range(was + 1, m) if line[z] == line[was]] if k else []
            head = [z for z in range(j) if line[z] == line[j]]
            if 0 < len(rest) <= 2:
                e = slots[path[k - 1][0]]["end"]
                add(rest, e, min(e + 0.5 * len(rest), s["start"]))
            if 0 < len(head) <= 2:
                add(head, s["start"] - 0.3 * len(head), s["start"])
        out.append(dict(word=W[j], start=s["start"], end=s["end"], sure=round(float(like[i, j]), 2), by=s["by"], line=int(line[j]), at=j))
    if path:
        rest = [z for z in range(path[-1][1] + 1, m) if line[z] == line[path[-1][1]]]
        e = slots[path[-1][0]]["end"]
        if len(rest) <= 2:
            add(rest, e, e + 0.5 * len(rest))
    for w in out:
        w["word"] = w["word"].strip(EDGE)
    return out


def on_notes(words, notes):
    """adds "word" to every note whose middle lies in a word, or right next to one"""
    S = np.array([w["start"] for w in words])
    for u in notes:
        if not len(S):
            break
        m = (u["a"] + u["b"]) / 2
        k = int(np.searchsorted(S, m, "right")) - 1
        if k >= 0 and m <= words[k]["end"] + 0.25:
            u["word"] = words[k]["word"]
    return notes


def lines(words, pause=0.7, most=9):
    """the words as lines: [[start, end, text], ...]. With a song sheet they are its lines, otherwise they break at pauses."""
    out, last = [], None
    for w in words:
        if "line" in w:
            # the same line may be sung again at once, then it starts over
            new = last is None or w["line"] != last["line"] or w["at"] <= last["at"] or w["start"] - last["end"] > 4
        else:
            new = not out or w["start"] - out[-1][1] > pause or len(out[-1][2].split()) >= most
        last = w
        if new:
            out.append([w["start"], w["end"], w["word"]])
        else:
            out[-1][1], out[-1][2] = w["end"], out[-1][2] + " " + w["word"]
    return out
