"""Copy campaigns laid out the old way into worlds (docs/plans/world-builder.md, step 2).

    python scripts/to_worlds.py --from campaigns --to data/worlds my-book other-book
    python scripts/to_worlds.py --from campaigns --to /tmp/try my-book --dry-run
    python scripts/to_worlds.py --from campaigns --to data/worlds my-book --data-from .

It copies, never moves, and never edits a file: the showrunner's words arrive byte for byte.
Each campaign becomes data/worlds/<name>/ with

    preproduction/  -> bible/      intake's desk
    production/     -> comic/      the writers' room desk (output/, the oldest name, too)
    world.json                     written if missing: {"name": <the pitch's title or the slug>}

and everything else (rules/, input/, drafts/, references/, renders/, style/, ...) where it was.
Every file is checked against its source by SHA-256 after the copy. A world that already exists
is left alone. --data-from <old checkout> also copies its logs/, state/ and debug/ into the
data folder next to --to (data/logs, data/state, data/debug), if they are not there yet, and
gives each world copied in this run its own usage.jsonl: its lines from the old logs/usage.jsonl.
"""
import argparse
import hashlib
import json
import re
import shutil
import sys
from pathlib import Path

RENAMES = {"preproduction": "bible", "production": "comic", "output": "comic"}


def target(rel):
    """Where a file under a campaign goes under its world."""
    parts = rel.parts
    if parts and parts[0] in RENAMES:
        return Path(RENAMES[parts[0]], *parts[1:])
    return rel


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def plan(src):
    """[(source file, path in the world)], refusing a campaign with both production/ and output/."""
    if (src / "production").is_dir() and (src / "output").is_dir():
        raise SystemExit(f"{src.name}: has both production/ and output/; merge them by hand first")
    return [(p, target(p.relative_to(src))) for p in sorted(src.rglob("*")) if p.is_file() or p.is_symlink()]


def title(src, slug):
    pitch = src / "input" / "pitch.md"
    if pitch.exists():
        m = re.search(r"^#\s+(.+)$", pitch.read_text(errors="ignore"), re.M)
        if m:
            return m.group(1).strip()
    return slug.replace("-", " ").title()


def copy_world(src, dst, dry):
    files = plan(src)
    if dry:
        moved = sum(1 for p, t in files if Path(p.relative_to(src)) != t)
        print(f"{src.name}: {len(files)} files, {moved} into bible/ or comic/ -> {dst}")
        return True
    for p, t in files:
        out = dst / t
        out.parent.mkdir(parents=True, exist_ok=True)
        if p.is_symlink():
            out.symlink_to(p.readlink())
        else:
            shutil.copy2(p, out)
    for d in ("bible", "comic"):
        (dst / d).mkdir(exist_ok=True)
    made_json = not (dst / "world.json").exists()
    if made_json:
        (dst / "world.json").write_text(json.dumps({"name": title(src, src.name)}, indent=2) + "\n")
    bad = [str(t) for p, t in files if not p.is_symlink() and sha(p) != sha(dst / t)]
    print(f"{src.name}: {len(files)} files copied to {dst}"
          + (", world.json written" if made_json else "")
          + (f", {len(bad)} DIFFER: {bad[:5]}" if bad else ", all match their source"))
    return not bad


def copy_data(old, data, dry):
    for name in ("logs", "state", "debug"):
        src, dst = old / name, data / name
        if not src.is_dir():
            continue
        if dst.exists() and any(dst.iterdir()):
            print(f"{name}/: {dst} already has files, left alone")
            continue
        print(f"{name}/: {src} -> {dst}" + (" (dry run)" if dry else ""))
        if not dry:
            shutil.copytree(src, dst, symlinks=True, dirs_exist_ok=True)


def split_ledger(old, worlds, names, dry):
    """Each world's lines of the old logs/usage.jsonl, into data/worlds/<world>/usage.jsonl."""
    ledger = old / "logs" / "usage.jsonl"
    if not ledger.is_file():
        return
    rows = {n: [] for n in names}
    for line in ledger.read_text().splitlines():
        try:
            project = json.loads(line).get("project")
        except ValueError:
            continue
        if project in rows:
            rows[project].append(line + "\n")
    for name, lines in rows.items():
        dst = worlds / name / "usage.jsonl"
        if not lines or dst.exists():
            continue
        print(f"{name}: {len(lines)} lines of the old ledger -> {dst}" + (" (dry run)" if dry else ""))
        if not dry:
            dst.write_text("".join(lines))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--from", dest="src", required=True, type=Path, help="the old campaigns/ folder")
    ap.add_argument("--to", dest="dst", required=True, type=Path, help="the worlds folder, e.g. data/worlds")
    ap.add_argument("--data-from", type=Path, help="an old checkout: copy its logs/, state/, debug/ too")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("names", nargs="+", help="campaigns to copy")
    a = ap.parse_args(argv)
    ok, copied = True, []
    for name in a.names:
        src, dst = a.src / name, a.dst / name
        if not src.is_dir():
            print(f"{name}: no such campaign in {a.src}")
            ok = False
        elif dst.exists():
            print(f"{name}: {dst} already exists, left alone")
        else:
            ok = copy_world(src, dst, a.dry_run) and ok
            copied.append(name)
    if a.data_from:
        copy_data(a.data_from, a.dst.parent, a.dry_run)
        split_ledger(a.data_from, a.dst, copied, a.dry_run)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
