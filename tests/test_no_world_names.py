"""The app names no world: no campaign's name appears in the code, the agents or the scripts.

What one world needs that another doesn't goes in that world's settings (docs/plans/world-builder.md,
rule 1). The names come from the worlds in this checkout's data/worlds/, so a new
world is covered the day it is made. CI has no worlds, so this check runs where the worlds are.
The example world is not a name: "example" is an ordinary word.
Run: PYTHONPATH=. python3 tests/test_no_world_names.py
"""
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent
CODE = ["app", "agents", "scripts", "riff", "art", "sheets"]
SUFFIXES = {".py", ".js", ".html", ".css", ".json", ".md", ".yml", ".yaml"}
SKIP = {"__pycache__", "data", "fonts", "characters", "backup"}


def world_names():
    worlds = ROOT / "data" / "worlds"      # not WORLDS_DIR: other tests point that at an empty temp folder
    names = {p.name for p in worlds.iterdir() if p.is_dir() and not p.name.startswith("_")} if worlds.exists() else set()
    names.discard("example")
    # a name like prosperity-book is caught by its first word too
    return sorted(names | {n.split("-")[0] for n in names if len(n.split("-")[0]) > 3})


def files():
    for top in CODE:
        for p in (ROOT / top).rglob("*"):
            if p.is_file() and p.suffix in SUFFIXES and not SKIP & set(p.relative_to(ROOT).parts):
                yield p


def test_no_world_names():
    names = world_names()
    if not names:
        return
    pattern = re.compile(r"\b(" + "|".join(map(re.escape, names)) + r")\b", re.I)
    hits = []
    for p in files():
        for n, line in enumerate(p.read_text(errors="ignore").splitlines(), 1):
            m = pattern.search(line)
            if m:
                hits.append(f"{p.relative_to(ROOT)}:{n}: {m.group(0)}")
    assert not hits, "world names in the code:\n" + "\n".join(hits[:40])


if __name__ == "__main__":
    test_no_world_names()
    print("no world names in the code: ok")
