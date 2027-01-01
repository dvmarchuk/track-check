"""What several test files use."""

import base64
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent


def run(*args):
    return subprocess.run([sys.executable, str(ROOT / "analyze.py"), *map(str, args)], capture_output=True, text=True, encoding="utf-8")


def site(d, *args):
    r = subprocess.run([sys.executable, str(ROOT / "make_site.py"), *map(str, args)], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    up = d / "recordings site" / "upload"
    pages = {}
    for f in (up / "p").glob("*/index.html"):
        v = json.loads(re.search(r'id="d">(.*?)</script>', f.read_text(encoding="utf-8"), re.S)[1])
        pages[v["names"][v["me"]]] = (f.parent.name, v)
    return up, pages


def unlock(box, password):
    """what the browser does with the password"""
    import hashlib

    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    salt, iv, text = (base64.b64decode(box[k]) for k in ("salt", "iv", "text"))
    return AESGCM(hashlib.pbkdf2_hmac("sha256", password.encode(), salt, box["rounds"], 32)).decrypt(iv, text, None).decode()
