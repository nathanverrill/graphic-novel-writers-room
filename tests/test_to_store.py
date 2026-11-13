"""scripts/to_store.py copies the plain files into the store, checked by SHA-256, and never
replaces a file that differs unless told to."""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run(*args):
    return subprocess.run([sys.executable, str(ROOT / "scripts" / "to_store.py"), *map(str, args)],
                          capture_output=True, text=True)


def test_copies_and_checks(tmp_path):
    src, store = tmp_path / "src", tmp_path / "store"
    (src / "data" / "worlds" / "w" / "bible").mkdir(parents=True)
    (src / "data" / "worlds" / "w" / "bible" / "story.md").write_text("Bob's words, as written.")
    (src / "data" / "state").mkdir()
    (src / "data" / "state" / "ai.sqlite").write_bytes(b"locked")
    (src / "tools" / "forge" / "data").mkdir(parents=True)
    (src / "tools" / "forge" / "data" / "roster.json").write_text("[]")
    store.mkdir()
    assert run(src, store).returncode == 1                          # not the store: no marker
    (store / ".seaweedfs").write_text("x")
    r = run(src, store)
    assert r.returncode == 0 and "2 copied" in r.stdout, r.stdout + r.stderr
    assert (store / "data" / "worlds" / "w" / "bible" / "story.md").read_text() == "Bob's words, as written."
    assert (store / "tools" / "forge" / "roster.json").read_text() == "[]"
    assert not (store / "data" / "state").exists()                  # SQLite stays local
    assert "2 already there" in run(src, store).stdout
    (store / "tools" / "forge" / "roster.json").write_text("[1]")
    r = run(src, store)
    assert r.returncode == 1 and "differs, left alone" in r.stdout
    assert (store / "tools" / "forge" / "roster.json").read_text() == "[1]"
