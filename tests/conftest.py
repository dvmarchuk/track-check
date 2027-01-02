import json
import sys
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).parent.parent), str(Path(__file__).parent)]

from helpers import run  # noqa: E402


@pytest.fixture(scope="session")
def demo(tmp_path_factory):
    d = tmp_path_factory.mktemp("demo")
    r = run("--demo", "--out", d, "--workers", 2, "--no-piano-model")
    assert r.returncode == 0, r.stderr
    truth = json.loads((d / "tracks" / "truth.json").read_text())
    return d, truth, json.loads((d / "report" / "results.json").read_text(encoding="utf-8"))
