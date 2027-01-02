"""Who sings which part, read from the singing itself, and the notes where one singer left the others on the same part."""

NEAR = 12.0  # seconds to each side in which singers count as singing the same part right now
MATE = 0.85
OVER = 0.6


def _over(u, v):
    return min(u["b"], v["b"]) - max(u["a"], v["a"])


def _pitch(u):
    return u["target"] + u["off"] / 100


def _same(u, v):
    """the same note, in any octave"""
    d = (_pitch(u) - _pitch(v)) % 12
    return min(d, 12 - d) < 0.65


def _meet(notes):
    """{(one, other): [(note, the other's note at that time, same?)]}, both ways"""
    notes = sorted(notes, key=lambda u: u["a"])
    out, live = {}, []
    for u in notes:
        live = [v for v in live if v["b"] > u["a"]]
        for v in live:
            if v["who"] != u["who"] and _over(u, v) > 0.5 * min(u["b"] - u["a"], v["b"] - v["a"]):
                s = _same(u, v)
                out.setdefault((u["who"], v["who"]), []).append((u, v, s))
                out.setdefault((v["who"], u["who"]), []).append((v, u, s))
        live.append(u)
    return out


def groups(notes, least=12):
    """
    notes: all voice notes of one song. [[names], ...]: who sings the same notes together (octaves apart or not), biggest group first.
    The singers of one group have the same part. Anyone who changes part in the middle of the song ends up where they were longest.
    """
    meet = _meet(notes)
    names = sorted({u["who"] for u in notes})
    share = {k: sum(s for *_, s in v) / len(v) for k, v in meet.items() if len(v) >= least}
    out = []
    for n in names:
        best = max(out, key=lambda g: min(share.get((n, m), 0) for m in g), default=None)
        if best and min(share.get((n, m), 0) for m in best) >= 0.75:
            best.append(n)
        else:
            out.append([n])
    return sorted(out, key=lambda g: (-len(g), g))


def heights(notes, group):
    """the group's voices by height: {name: median key number}, to call them high and low"""
    out = {}
    for n in group:
        t = sorted(u["target"] for u in notes if u["who"] == n)
        out[n] = t[len(t) // 2]
    return out


def strays(notes):
    """
    Places where singers who were on the same part before and after sang notes a half or a whole step apart at the same moment:
    [{a, b, notes: [[name, ...], [name, ...]], keys: [note, note], key: the key of the song there, alone}]. alone: the one name that left at
    least two others, or None when the group split. Nothing else finds these, because each note can be in tune and in the key. Further apart
    than a whole step is taken for harmony. It may still be meant, so call it "worth a listen", not a mistake.
    """
    meet = _meet(notes)
    rows = {}
    for (w, v), r in meet.items():
        for u, x, s in r:
            rows.setdefault(id(u), (u, []))[1].append((v, x, s))

    def mates(u, v):
        """were the two together in the notes around this one?"""
        near = [(a["a"] - u["a"], s) for a, _, s in meet[u["who"], v] if a is not u and abs(a["a"] - u["a"]) < NEAR]
        before, after = [s for t, s in sorted(near) if t < 0][-2:], [s for t, s in sorted(near) if t > 0][:2]
        return len(near) >= 6 and sum(s for _, s in near) / len(near) >= MATE and len(before + after) == 4 and all(before + after)

    found = []
    for u, r in rows.values():
        n = u["b"] - u["a"]
        other = [(v, x) for v, x, s in r if not s and n >= 0.3 and _over(u, x) >= OVER * n and mates(u, v)]
        keys = {x["target"] % 12 for _, x in other}
        if len(keys) != 1:
            continue  # nobody, or they were apart themselves
        step = (keys.pop() - u["target"] + 6) % 12 - 6
        if abs(step) not in (1, 2):
            continue
        # who sang both notes during this one left the others, and doesn't stand on their side too
        sides = [(sorted({u["who"]} | {v for v, x, s in r if s and mates(u, v)} - {v for v, _ in other}), u["target"])]
        sides = sorted(sides + [(sorted({v for v, _ in other}), u["target"] + step)], key=lambda q: len(q[0]))  # the smaller side first
        there = sum((_pitch(x) - _pitch(u) + 6) % 12 - 6 for _, x in other) / len(other)
        if abs(there) < 0.8:
            continue  # out of tune, not another note: the other checks have that
        found.append(dict(a=u["a"], b=u["b"], notes=[q[0] for q in sides], keys=[q[1] for q in sides], key=u.get("key")))
    out = []
    for f in sorted(found, key=lambda f: (-len(f["notes"][0] + f["notes"][1]), f["a"])):  # the fullest view of one moment
        few, many = f["notes"]
        if len(few + many) < 3 or any(f["a"] < o["b"] and o["a"] < f["b"] for o in out):
            continue
        out.append(dict(f, alone=few[0] if len(few) == 1 else None))
    return sorted(out, key=lambda f: f["a"])
