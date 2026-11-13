"""Run each script-style test in its own process (see conftest.py)."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import SCRIPTS

ROOT = Path(__file__).resolve().parent.parent
# failing on main before the containers work began (2026-11-09); strict, so a fix shows up
KNOWN_FAILING = {
    "test_production.py": "4h: render.page() no longer writes lettered/ pages the way the test expects",
    "test_prompts.py": "the desk's prior list is no longer delimited the way the test expects",
}


@pytest.mark.parametrize("script", SCRIPTS)
def test_script(script, tmp_path):
    r = subprocess.run([sys.executable, str(ROOT / "tests" / script)], cwd=ROOT,
                       env={**os.environ, "PYTHONPATH": str(ROOT), "DATA_DIR": str(tmp_path), "STATE_DIR": str(tmp_path / "state"),
                            "LOGS_DIR": str(tmp_path / "logs"), "DEBUG_DIR": str(tmp_path / "debug")},
                       capture_output=True, text=True, timeout=600)
    if script in KNOWN_FAILING and r.returncode != 0:
        pytest.xfail(KNOWN_FAILING[script])
    assert r.returncode == 0, (r.stdout[-3000:] + r.stderr[-3000:])
    assert script not in KNOWN_FAILING, f"{script} passes now: take it out of KNOWN_FAILING"
