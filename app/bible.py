"""A world's bible as one file per thing (docs/plans/world-builder.md, "A world"):

    bible/characters/<name>.md          one character, from characters.md
    bible/characters/<name>_lock.png    the lock the renderer draws them from, if there is one
    bible/places/<name>.md              one place, from world.md's geography or locations sections
    bible/props/<name>.md               one key prop, from world.md's "Key props"

Intake still writes characters.md and world.md, and every agent still reads them: these files
are made from them (refresh), so the prompts don't change. They are rebuilt after intake, after
an edit of either file, and at startup, and are never edited by hand: edit characters.md or
world.md. One name per character, the same in every file: the UX review's "B11" against "Bi11Bot".

A lock's own history (previous/, candidates/) stays where the Studio keeps it, under style/locks/.
"""
import re
import shutil

from . import projects

KINDS = ("characters", "places", "props")
SOURCES = ("characters.md", "world.md")
HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*$")
PLACE_SECTION = re.compile(r"geograph|location|places?\b|setting|map\b", re.I)
PROP_SECTION = re.compile(r"\bkey props?\b|\bprops\b", re.I)
NOTE = "<!-- made from {src} by app/bible.py: edit {src}, not this file -->\n"


def file_name(name):
    """'Gopal “Guddu” Godara' -> 'gopal_guddu_godara'."""
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or "unnamed"


def entries(text, section):
    """[(name, body)] for each '### Name' under a '## ...' heading matching `section`."""
    out, inside, cur = [], False, None
    for line in (text or "").splitlines():
        m = HEADING.match(line)
        depth = len(m.group(1)) if m else 0
        if m and depth <= 2:
            if cur:
                out.append(cur)
                cur = None
            inside = depth == 2 and bool(section.search(m.group(2)))
            continue
        if inside and m and depth == 3:
            if cur:
                out.append(cur)
            cur = (m.group(2).strip().strip("*").strip(), [])
            continue
        if cur:
            cur[1].append(line)
    if cur:
        out.append(cur)
    return [(name, "\n".join(body).strip()) for name, body in out if name]


def characters(text):
    """Every '### Name' under the '## Characters' section (the shape intake is told to write)."""
    return entries(text, re.compile(r"\bcharacters?\b|\bcast\b|\bensemble\b", re.I))


def refresh(slug):
    """Rebuild bible/characters/, places/ and props/ from intake's files. Returns the counts."""
    root = projects.project_dir(slug, projects.PRE)
    texts = {n: (root / n).read_text() if (root / n).is_file() else "" for n in SOURCES}
    made = {
        "characters": [(n, b, "characters.md") for n, b in characters(texts["characters.md"])],
        "places": [(n, b, "world.md") for n, b in entries(texts["world.md"], PLACE_SECTION)],
        "props": [(n, b, "world.md") for n, b in entries(texts["world.md"], PROP_SECTION)],
    }
    counts = {}
    for kind in KINDS:
        d = root / kind
        if d.is_dir():
            for old in d.iterdir():         # all of it is made here, so all of it is remade
                if old.is_file():
                    old.unlink()
        if not made[kind]:
            if d.is_dir() and not any(d.iterdir()):
                d.rmdir()
            counts[kind] = 0
            continue
        d.mkdir(exist_ok=True)
        seen = set()
        for name, body, src in made[kind]:
            stem = file_name(name)
            while stem in seen:
                stem += "_2"
            seen.add(stem)
            (d / f"{stem}.md").write_text(NOTE.format(src=src) + f"# {name}\n\n{body}\n")
            if kind == "characters":
                _copy_lock(slug, name, texts["characters.md"], d / stem)
        counts[kind] = len(made[kind])
    return counts


def _copy_lock(slug, name, bible, stem_path):
    from . import render
    from .studio import TAG
    try:
        lock = render.lock_for(slug, name, TAG, bible)
    except OSError:
        lock = None
    if lock:
        shutil.copyfile(lock, stem_path.with_name(f"{stem_path.name}_lock{lock.suffix.lower()}"))


def refresh_quietly(slug):
    """refresh(), for the places that call it on the way to something else: a bible that can't
    be rebuilt never stops intake or an edit."""
    try:
        return refresh(slug)
    except Exception as e:      # noqa: BLE001 - logged, never raised
        print(f"{slug}: bible files not rebuilt: {type(e).__name__}: {e}", flush=True)
        return None


def listing(slug):
    """What the bible holds, for the Bible screen: {kind: [{name, file, lock}]}."""
    root = projects.project_dir(slug, projects.PRE)
    out = {}
    for kind in KINDS:
        d = root / kind
        items = []
        for p in sorted(d.glob("*.md")) if d.is_dir() else []:
            first = next((line[2:].strip() for line in p.read_text().splitlines() if line.startswith("# ")), p.stem)
            lock = next(iter(sorted(d.glob(f"{p.stem}_lock.*"))), None)
            items.append({"name": first, "file": f"{kind}/{p.name}", "lock": f"{kind}/{lock.name}" if lock else None})
        out[kind] = items
    return out
