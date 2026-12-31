"""Which notes an instrument plays, and exactly when each one starts."""

import importlib.util
from pathlib import Path

import numpy as np
import soxr
from scipy.signal import butter, sosfiltfilt

MODEL = Path(__file__).parent / "models" / "basic_pitch.onnx"


# ---- basic-pitch: a small model that reads notes from any instrument --------------------------------------------------


def basic_pitch(x, rate):
    """onset and note strength for the 88 keys, and the time of each step"""
    import onnxruntime as ort

    o = ort.SessionOptions()
    o.intra_op_num_threads = 1
    s = ort.InferenceSession(str(MODEL), o, providers=["CPUExecutionProvider"])
    x = x / (np.percentile(np.abs(x), 99.9) + 1e-9) * 0.5
    y = soxr.resample(x, rate, 22050).astype(np.float32)
    y = np.r_[np.zeros(3840, np.float32), y]
    size, hop = 43844, 43844 - 7680
    W = np.stack([np.pad(y[i : i + size], (0, max(0, size - len(y[i : i + size])))) for i in range(0, len(y), hop)])
    names = [q.name for q in s.get_outputs()]
    R = [s.run(names, {s.get_inputs()[0].name: W[i : i + 8, :, None]}) for i in range(0, len(W), 8)]
    out = [np.concatenate([r[k] for r in R])[:, 15:-15] for k in range(len(names))]
    # three outputs: onsets and notes (88 keys each), and a finer pitch curve that isn't used here
    onset, note = [a.reshape(-1, 88) for a in out if a.shape[-1] == 88]
    f = np.arange(len(note))
    return onset, note, (f % 142) * 256 / 22050 + (f // 142) * hop / 22050


def note_list(onset, note, t, on=0.5, keep=0.3, gap=8, shortest=5):
    """rows of start, end, key number (60 = middle C), strength, onset strength"""
    peak = (onset[1:-1] >= on) & (onset[1:-1] > onset[:-2]) & (onset[1:-1] >= onset[2:])
    T, P = np.nonzero(peak)
    T = T + 1
    left, out, n = note.copy(), [], len(t)
    for q in np.argsort(-T):
        i, p = T[q], P[q]
        k, miss = i, 0
        while k < n - 1 and miss < gap:
            k += 1
            miss = miss + 1 if left[k, p] < keep else 0
        k -= miss
        if k - i <= shortest:
            continue
        out.append((t[i], t[k], p + 21, float(note[i:k, p].mean()), float(onset[i, p])))
        left[i:k, p] = 0
    return np.array(sorted(out)).reshape(-1, 5)


def drop_overtones(N):
    """a weak note 28, 34 or 38 half steps over a low note that started with it is an overtone, not a key"""
    keep = []
    for u in N:
        L = N[(np.abs(N[:, 0] - u[0]) < 0.07) & (N[:, 2] < u[2])]
        ghost = (np.isin(u[2] - L[:, 2], (28, 34, 38)) & (L[:, 3] > u[3] + 0.08)).any()
        if not ghost and u[3] >= 0.33:
            keep.append(u)
    return np.array(keep).reshape(-1, 5)


# ---- Transkun: a model made for piano, optional ------------------------------------------------------------------------


def has_piano_model():
    return importlib.util.find_spec("transkun") is not None


def piano_model(x, rate):
    """rows of start, end, key number, strength 0..1"""
    import importlib.resources as res

    import torch

    torch.jit.script = lambda f=None, *a, **k: f  # newer versions of torch can't compile parts of the model
    torch.set_num_threads(1)
    import moduleconf

    folder = res.files("transkun") / "pretrained"
    conf = moduleconf.parseFromFile(str(folder / "2.0.conf"))["Model"]
    state = torch.load(str(folder / "2.0.pt"), map_location="cpu")
    model = conf.module.TransKun(conf=conf.config)
    model.load_state_dict(state.get("best_state_dict", state.get("state_dict")), strict=False)
    model.eval()
    x = x / (np.percentile(np.abs(x), 99.9) + 1e-9) / 2
    y = soxr.resample(x, rate, model.fs) if rate != model.fs else x
    y = np.stack([y, y], 1).astype(np.float32)
    out, total = [], len(y) / model.fs
    for a in np.arange(0, total, 60.0):  # a minute at a time, with 3 seconds before and after
        s = max(0, a - 3)
        with torch.no_grad():
            N = model.transcribe(torch.from_numpy(y[int(s * model.fs) : int((a + 63) * model.fs)]), discardSecondHalf=False)
        out += [(u.start + s, u.end + s, u.pitch, u.velocity / 127) for u in N if u.pitch > 20 and a <= u.start + s < a + 60]
    return np.array(sorted(out)).reshape(-1, 4)


def join(K, P):
    """
    One list from two readers. K from the piano model, P from basic-pitch. Rows of start, end, key number, strength,
    who heard it (2 both, 1 only the piano model, 0 only basic-pitch).
    """
    out, used = [], np.zeros(len(P), bool)
    for s, e, m, v in K:
        c = np.where((P[:, 2] == m) & (np.abs(P[:, 0] - s) < 0.06) & ~used)[0]
        if len(c):
            used[c[0]] = True
            out.append((s, e, m, 0.45 + v, 2))
        else:
            held = ((P[:, 2] == m) & (P[:, 0] < s + 0.05) & (P[:, 1] > s + 0.1)).any()
            out.append((s, e, m, (0.45 + v) * (0.62 + 0.2 * held), 1))
    for q in P[~used]:
        if q[3] < 0.5:
            continue
        below = K[(np.abs(K[:, 0] - q[0]) < 0.08) & (K[:, 2] < q[2])]
        if np.isin(q[2] - below[:, 2], (12, 19, 24, 28, 31, 34, 36)).any():
            continue
        if ((K[:, 2] == q[2]) & (K[:, 0] < q[0] + 0.05) & (K[:, 1] > q[0] + 0.05)).any():
            continue
        out.append((q[0], q[1], q[2], (0.45 + q[3] * 0.5) * 0.5, 0))
    return np.array(sorted(out)).reshape(-1, 5)


def keys_notes(x, rate, piano=True):
    P = drop_overtones(note_list(*basic_pitch(x, rate)))
    if piano and has_piano_model():
        return join(piano_model(x, rate), P)
    P = P.copy()
    P[:, 3] += 0.3
    P[:, 4] = 2
    return P


# ---- when exactly ------------------------------------------------------------------------------------------------------


def flux(x, rate, lo, hi, win, hop=0.002, lag=5):
    """how much new sound arrives, in 2 ms steps, and the time of each step"""
    h, n = int(rate * hop), int(rate * win)
    count = max(0, (len(x) - n) // h)
    size = 1 << int(np.ceil(np.log2(n)))
    a, b = int(lo * size / rate), int(hi * size / rate) + 1
    ref = np.sqrt(np.mean(x**2)) * n**0.5 * 0.05 + 1e-9
    w = np.hanning(n).astype(np.float32)
    F, prev = np.zeros(count, np.float32), None
    for s in range(0, count, 4000):
        i = np.arange(s, min(s + 4000, count))[:, None] * h + np.arange(n)
        L = np.log1p(np.abs(np.fft.rfft(x[i] * w, size, axis=1))[:, a:b].astype(np.float32) / ref)
        Z = np.concatenate([L[:1].repeat(lag, 0) if prev is None else prev, L])
        F[s : s + len(L)] = np.maximum(Z[lag:] - Z[:-lag], 0).mean(1)
        prev = Z[-lag:]
    return F, (np.arange(count) * h + n / 2) / rate - lag * hop / 2


def locate(F, T, times, back=0.045, ahead=0.045, least=None):
    """the strongest arrival of new sound near each time"""
    least = np.percentile(F, 75) if least is None else least
    dt, out = T[1] - T[0], []
    for t in times:
        i, j = max(1, int((t - back - T[0]) / dt)), int((t + ahead - T[0]) / dt)
        s = F[i:j]
        if len(s) < 5 or s.max() < least:
            out.append(np.nan)
            continue
        k = i + int(s.argmax())
        u, v, w = F[k - 1], F[k], F[min(k + 1, len(F) - 1)]
        d = u - 2 * v + w
        out.append(T[k] + dt * 0.5 * (u - w) / d if d < 0 else T[k])
    return np.array(out)


# lowest and highest frequency to look at, and how close two notes must be to count as one strike
ATTACK = dict(
    bass=(60, 3000, 0.05), keys=(150, 6000, 0.04), guitar=(150, 6000, 0.05), melody=(300, 7000, 0.05)
)


def attacks(x, rate, N, kind):
    """rows of exact time, strength: notes struck together count once"""
    lo, hi, gap = ATTACK[kind]
    G = []
    for u in N:
        if G and u[0] - G[-1][0] < gap:
            G[-1][1] = max(G[-1][1], u[3])
        else:
            G.append([u[0], u[3]])
    if not G:
        return np.zeros((0, 2))
    G = np.array(G)
    F, T = flux(x, rate, lo, hi, 0.030)
    t = locate(F, T, G[:, 0])
    return np.c_[t, G[:, 1]][~np.isnan(t)]


def two_strings(x, rate, t, m, d):
    """
    Two bass strings at once can read as one lower note that nobody plays. It gives itself away: its own fundamental is
    missing, or its third and fourth overtone are while the fifth or sixth is loud.
    """
    n, i = int(d * rate), int(t * rate)
    y = x[i : i + n]
    if len(y) < n or n < 1000:
        return False
    w = np.arange(n) * -2j * np.pi * 440 * 2 ** ((m - 69) / 12) / rate
    y = y * np.hanning(n)
    h = np.array([max(abs(np.dot(y, np.exp(w * k * c))) for c in (0.985, 1, 1.015)) for k in range(1, 7)]) + 1e-9
    loud = h[4:].max() > h[:4].max() * 0.5
    return bool(h[0] < h.max() * 0.1 or loud and h[2:4].max() < h.max() * 0.03)


# ---- bass: the exact pitch of every note ---------------------------------------------------------------------------------


def bass_notes(x, rate):
    """
    Rows of start, end, key number with fraction, unsteadiness, level (dB, the usual loud note is -27); and the attacks.
    Unsteadiness 0.9 marks two strings at once: the pitch can't be trusted.
    """
    N = note_list(*basic_pitch(x, rate))
    N = N[N[:, 2] < 62]
    A = attacks(x, rate, N, "bass")
    r = 8000
    y = sosfiltfilt(butter(2, 30, "high", fs=r, output="sos"), soxr.resample(x, rate, r))
    lags = np.arange(int(r / 400), int(r / 28))
    n = int(0.12 * r)

    def pitch(a, b):
        out = []
        for t in np.arange(a, b - 0.12, 0.02):
            s = y[int(t * r) : int(t * r) + n + 300]
            if len(s) < n + 300:
                continue
            w, e = s[:n], np.cumsum(np.r_[0, s**2])
            both = np.correlate(s[lags[0] : lags[-1] + n], w, "valid")
            c = both / np.sqrt((w @ w) * (e[lags + n] - e[lags]) + 1e-12)
            k = c.max()
            p = [i for i in range(1, len(c) - 1) if c[i] > c[i - 1] and c[i] >= c[i + 1] and c[i] > 0.93 * k]
            if not p or k < 0.8:
                continue
            i = p[0]
            d = 0.5 * (c[i - 1] - c[i + 1]) / (c[i - 1] - 2 * c[i] + c[i + 1])
            out.append((69 + 12 * np.log2(r / (lags[i] + d) / 440), np.sqrt(np.mean(w**2))))
        return np.array(out).reshape(-1, 2)

    t, out = np.sort(A[:, 0]), []
    for i, a in enumerate(t):
        b = min(t[i + 1] if i + 1 < len(t) else a + 2, a + 3)
        if b - a < 0.17:
            continue
        q = pitch(a + 0.03, b - 0.01)
        if len(q) < 2:
            continue
        q = q[q[:, 1] > q[:, 1].max() * 0.18]
        if len(q) < 2:
            continue
        spread = np.percentile(q[:, 0], 75) - np.percentile(q[:, 0], 25)
        end = min(b, a + 0.03 + 0.02 * len(q) + 0.14)
        m = np.median(q[:, 0])
        if two_strings(x, rate, a + 0.04, m, min(0.25, b - a - 0.03)):
            spread = 0.9
        out.append((a, end, m, spread, 20 * np.log10(np.median(q[:, 1]) + 1e-9)))
    out = np.array(out, float).reshape(-1, 5)
    if len(out):
        out[:, 4] -= np.percentile(out[:, 4], 75) + 27
    return out, A


def key_level(x, rate, t, m, d=0.18):
    """dB of the first three harmonics of key m, just after time t"""
    n = int(d * rate)
    i = max(0, int(t * rate))
    y = x[i : i + n]
    if len(y) < n:
        return np.full(3, -180.0)
    f = 440 * 2 ** ((m - 69) / 12)
    w = np.hanning(n) * np.exp(-2j * np.pi * f * np.arange(n) / rate)
    z = np.exp(-2j * np.pi * f * np.arange(n) / rate)
    return np.array([20 * np.log10(abs(np.dot(y, w * z**h)) + 1e-9) for h in range(3)])
