"""Reading tracks in pieces, resampling, small play clips, and lining the stream up with the tracks."""

import base64
import functools
import hashlib
import io
import subprocess
from pathlib import Path

import numpy as np
import soundfile as sf
import soxr
from scipy.signal import butter, correlate, sosfiltfilt

READABLE = {".wav", ".aif", ".aiff", ".flac", ".caf", ".w64", ".rf64", ".ogg", ".mp3"}
CONVERT = {".m4a", ".mp4", ".mov", ".mkv", ".webm", ".aac", ".wma"}


def ffmpeg():
    import imageio_ffmpeg

    return imageio_ffmpeg.get_ffmpeg_exe()


def info(path):
    """(seconds, sample rate, channels)"""
    i = sf.info(str(path))
    return i.frames / i.samplerate, i.samplerate, i.channels


def read(path, start, stop, rate, channel=None):
    """Mono float32 from start to stop (seconds) at the wanted rate; silence where the file has nothing."""
    with sf.SoundFile(str(path)) as f:
        sr = f.samplerate
        i, j = int(round(start * sr)), int(round(stop * sr))
        a, b = max(0, i), min(f.frames, j)
        if b > a:
            f.seek(a)
            x = f.read(b - a, dtype="float32", always_2d=True)
            x = x.mean(1) if channel is None else x[:, channel]
        else:
            x = np.zeros(0, np.float32)
    left = np.zeros(max(0, min(a, j) - i), np.float32)
    x = np.concatenate([left, x])
    x = np.pad(x, (0, max(0, j - i - len(x))))
    y = soxr.resample(x, sr, rate) if sr != rate else x
    n = int(round((stop - start) * rate))
    return np.pad(y, (0, max(0, n - len(y))))[:n].astype(np.float32)


@functools.lru_cache(4096)
def _pieces(path, size, *changed):
    h = hashlib.sha256(str(size).encode())
    with open(path, "rb") as f:
        for k in range(16):
            f.seek(k * max(0, size - 65536) // 15)
            h.update(f.read(65536))
    return h.hexdigest()[:16]


def fingerprint(path):
    """Tells two recordings apart by their sound: 16 short pieces from start to end. Copying or renaming a file keeps it."""
    st = Path(path).stat()
    return _pieces(str(path), st.st_size, st.st_mtime_ns, st.st_ino)


def identity(path):
    """Changes when another sound is under the same name, also when size and time are the same (a mixer closes all its files at once)."""
    st = Path(path).stat()
    return [str(path), st.st_size, int(st.st_mtime), fingerprint(path)]


def clipped(path, start, stop, channel=None):
    """moments (seconds) where the file sits at its very top for three samples or more in a row"""
    with sf.SoundFile(str(path)) as f:
        f.seek(min(f.frames, max(0, int(start * f.samplerate))))
        x = f.read(int((stop - start) * f.samplerate), dtype="float32", always_2d=True)
        x, sr = np.abs(x if channel is None else x[:, [channel]]).max(1), f.samplerate
    top = x >= 0.9995
    k = np.nonzero(top[2:] & top[1:-1] & top[:-2])[0] / sr + max(0, start)
    return k[np.r_[True, np.diff(k) > 1]].tolist() if len(k) else []


def as_wav(path, folder):
    """A path soundfile can read: the file itself, or a wav made from it."""
    path = Path(path)
    if path.suffix.lower() in READABLE:
        return path
    st = path.stat()
    out = Path(folder) / f"{path.stem}-{st.st_size}-{int(st.st_mtime)}.wav"
    if not out.exists():
        part = out.with_suffix(".part.wav")
        cmd = [ffmpeg(), "-v", "error", "-y", "-i", str(path), "-vn", "-ar", "48000", "-rf64", "auto", str(part)]
        subprocess.run(cmd, check=True)
        part.rename(out)
    return out


def mp3(x, rate):
    """A short mp3: even level, soft ends."""
    x = np.tanh(level(x, 0.1))
    n = min(len(x) // 2, int(0.1 * rate))
    x[:n] *= np.linspace(0, 1, n)
    x[-n:] *= np.linspace(1, 0, n)
    buf = io.BytesIO()
    sf.write(buf, x.astype(np.float32), rate, format="MP3", subtype="MPEG_LAYER_III")
    return buf.getvalue()


def clip(x, rate):
    """the same as text for the page"""
    return base64.b64encode(mp3(x, rate)).decode()


FRAME, CHARS = 576, 128  # one mp3 frame at 24 kHz and 32 kbit/s: 96 bytes, which is 128 letters in the page


def strip(pieces, rate=24000):
    """Many short sounds in one mp3, as text, and where each one is: (first letter, number of letters).

    Every frame has the same size and stands on its own, so a page can cut one sound out of the text and play only that.
    """
    out, where, at = [np.zeros(2 * FRAME, np.float32)], [], 2
    for x in pieces:
        x = np.tanh(level(x, 0.1))
        n = min(len(x) // 2, int(0.03 * rate))
        x[:n] *= np.linspace(0, 1, n)
        x[len(x) - n :] *= np.linspace(1, 0, n)
        frames = -(-len(x) // FRAME)
        out.append(np.pad(x, (0, (frames + 3) * FRAME - len(x))).astype(np.float32))
        where.append(((at + 1) * CHARS, (frames + 2) * CHARS))  # the encoder runs about two frames late
        at += frames + 3
    cmd = [ffmpeg(), "-v", "error", "-f", "f32le", "-ar", str(rate), "-ac", "1", "-i", "-", "-c:a", "libmp3lame", "-b:a", "32k"]
    cmd += ["-reservoir", "0", "-write_xing", "0", "-id3v2_version", "0", "-f", "mp3", "-"]
    mp3 = subprocess.run(cmd, input=np.concatenate(out).tobytes(), capture_output=True, check=True).stdout
    return base64.b64encode(mp3).decode(), where


def level(x, rms):
    return np.array(x, np.float32) * (rms / (np.sqrt(np.mean(np.square(x))) + 1e-9))


# ---- where the tracks sit inside the stream -------------------------------------------------------------------------

RATE = 8000
SOS = butter(4, [300, 3000], "band", fs=RATE, output="sos")


def _match(big, y):
    """best position of y inside big, and how alike they are there (0 to 1)"""
    r = np.abs(correlate(big, y, "valid", method="fft"))
    c = np.cumsum(np.r_[0, big.astype(np.float64) ** 2])
    e = np.sqrt(np.maximum(c[len(y):] - c[: -len(y)], 1e-9))[: len(r)]
    r = r / (e * np.linalg.norm(y) + 1e-9)
    k = int(r.argmax())
    return k / RATE, float(r[k])


def align(rough, times, mix_path):
    """
    rough(a, b) gives the sum of all tracks. times: moments to try. Returns the seconds to add to a track time to get
    the stream time, or None if the stream doesn't match.
    """
    total = info(mix_path)[0]
    spots = []
    for t in times:
        y = sosfiltfilt(SOS, rough(t, t + 20)).astype(np.float32)
        best = (-1.0, 0.0)
        for a in np.arange(0, max(1, total - 20), 600.0):
            big = read(mix_path, a, min(total, a + 640), RATE)
            if len(big) > len(y) and np.abs(big).max() > 0:
                p, c = _match(sosfiltfilt(SOS, big).astype(np.float32), y)
                best = max(best, (c, a + p - t))
        spots.append(best)
    offs = np.array([o for _, o in spots])
    if len(offs) == 0:
        return None
    votes = [(np.abs(offs - o) < 0.3).sum() for o in offs]
    k = int(np.argmax(votes))
    if votes[k] < 2 and not (len(offs) == 1 and spots[0][0] > 0.3):
        return None
    return float(np.median(offs[np.abs(offs - offs[k]) < 0.3]))


def refine(rough, a, b, mix_path, off):
    """the same for one song, near a known offset: recorders with their own clock drift apart slowly. None when the song isn't there"""
    m = max(a, (a + b) / 2 - 10)
    e = min(b, m + 20)
    y = sosfiltfilt(SOS, rough(m, e)).astype(np.float32)
    big = sosfiltfilt(SOS, read(mix_path, m + off - 1, e + off + 1, RATE)).astype(np.float32)
    p, c = _match(big, y)
    return off - 1 + p if c > 0.1 else None  # 0.4 and more at the right place, under 0.05 anywhere else
