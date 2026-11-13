#!/usr/bin/env python3
"""Copy the plain-file work into the store (SeaweedFS, mounted at /store by compose.infra.yml).

    docker compose -f compose.infra.yml up -d          # the store is mounted
    docker compose run --rm --no-deps --entrypoint python \\
        -v "$PWD/data:/from/data:ro" -v "$PWD/tools:/from/tools:ro" \\
        app scripts/to_store.py /from /store

Run it in a container, as above: the mount is in Docker's view of the store folder, not
always your machine's (Docker Desktop). It copies, never moves or deletes:

    data/worlds, data/logs, data/debug          ->  /store/data/...
    tools/<tool>/data   (the sprint tools)      ->  /store/tools/<tool>/
    tools/sheets/characters                     ->  /store/tools/sheets/characters/
    tools/art/data                              ->  /store/tools/art/

data/state (SQLite) stays on local disk. Every file is read back from the store and checked
by SHA-256; a file already there with the same hash is skipped, one with a different hash is
reported and left alone (--overwrite to replace it). Back up first.
"""
import argparse
import hashlib
import shutil
import sys
from pathlib import Path

SPRINT = ["riff", "spine", "nemesis", "canon", "forge", "station", "easel", "persona"]


def pairs(src, dst):
    out = [(src / "data" / d, dst / "data" / d) for d in ("worlds", "logs", "debug")]
    out += [(src / "tools" / t / "data", dst / "tools" / t) for t in SPRINT]
    out += [(src / "tools" / "sheets" / "characters", dst / "tools" / "sheets" / "characters"),
            (src / "tools" / "art" / "data", dst / "tools" / "art")]
    return [(a, b) for a, b in out if a.is_dir()]


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("src", type=Path, help="the folder holding data/ and tools/")
    ap.add_argument("store", type=Path, help="the mounted store, /store in a container")
    ap.add_argument("--overwrite", action="store_true", help="replace files whose content differs")
    ap.add_argument("--dry", action="store_true", help="say what would be copied")
    a = ap.parse_args()
    if not (a.store / ".seaweedfs").is_file():
        sys.exit(f"{a.store} is not the store: no .seaweedfs marker (is compose.infra.yml up?)")
    copied = same = bad = 0
    for src, dst in pairs(a.src, a.store):
        for f in sorted(p for p in src.rglob("*") if p.is_file() and "__pycache__" not in p.parts):
            to = dst / f.relative_to(src)
            want = sha(f)
            if to.is_file():
                if sha(to) == want:
                    same += 1
                    continue
                if not a.overwrite:
                    print(f"differs, left alone: {to}")
                    bad += 1
                    continue
            if a.dry:
                print(f"would copy {f} -> {to}")
                copied += 1
                continue
            to.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, to)
            if sha(to) != want:
                print(f"CHECKSUM MISMATCH after copy: {to}")
                bad += 1
                continue
            copied += 1
    print(f"{copied} copied, {same} already there, {bad} {'differ or failed' if bad else 'problems'}")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
