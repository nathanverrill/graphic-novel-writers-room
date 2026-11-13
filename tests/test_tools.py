"""Every sprint tool carries the same store.py as tools/store.py (scripts/sync_tools.sh)."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOLS = ["riff", "spine", "nemesis", "canon", "forge", "station", "easel", "persona"]


def test_store_copies_match():
    canon = (ROOT / "tools" / "store.py").read_bytes()
    differ = [t for t in TOOLS if (ROOT / "tools" / t / "store.py").read_bytes() != canon]
    assert not differ, f"store.py differs from tools/store.py in {differ}: run scripts/sync_tools.sh"
