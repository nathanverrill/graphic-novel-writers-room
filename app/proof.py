"""The proof: each drawn page's version, its edits, and its approval.

A drawn page is a version - 1.00 when first drawn, then 1.01, 1.02 as it is saved; the major
number is the book version being worked on (studio.book_major). Nothing changes a drawn page -
the desk, the page chat, a layout run, a bring back, a redraw - unless it is being edited:
Edit opens it, every change saves as it is made, Save records the next version and closes it,
Discard puts back the version as saved. Approve, on a saved page only, covers its art and its
words. What the proof says is the script: every edit rewrites the candidate script (script.md).

Every drawing a page has had is kept, append-only, in renders/<tag>/history/pNN/ - each a folder
with art.png, the layout block it was lettered from, and meta.json. It is not shown; it is there
so no drawing is ever lost. Book versions (studio.save_version) never roll it back.

    production/proof.json   {"pages": {"37": {"version": [1, 2], "approved": true, "at": "...",
                                              "spec": {...as saved...}, "editing": null | {"since": t}}}}
"""
import filecmp
import json
import os
import re
import shutil
import threading
import time
from contextlib import contextmanager

from . import projects, thumbnails

_io = threading.RLock()
_system = threading.local()      # pages this thread may change while they are closed (drawing, discard)


def _file(slug):
    return projects.project_dir(slug) / "proof.json"


def _load(slug):
    f = _file(slug)
    try:
        return json.loads(f.read_text()) if f.is_file() else {"pages": {}}
    except ValueError:
        return {"pages": {}}


def _save(slug, data):
    _file(slug).write_text(json.dumps(data, ensure_ascii=False, indent=1))


def _spec(slug, n):
    specs, _ = thumbnails.parse_layouts(projects.read_artifact(slug, "layouts.md") or "")
    return next((s for s in specs if s.get("page") == n), None)


def _art(slug, n):
    from . import render, studio
    return render.folder(slug, studio.TAG, "art") / f"p{n:02d}.png"


def label(v):
    major, minor = v
    return f"{major}" if not minor else f"{major}.{minor:02d}"


def page(slug, n):
    """Page n's entry, or None for a page with no version yet (not drawn)."""
    return _load(slug)["pages"].get(str(int(n)))


def status(slug):
    """Every versioned page, for the desk: {"pages": {n: {...}}, "approved": [...], "editing": [...], "major": M}."""
    from . import studio
    pages = _load(slug)["pages"]
    out = {int(k): {"version": label(v["version"]), "approved": bool(v.get("approved")), "at": v.get("at"),
                    "editing": (v.get("editing") or {}).get("since")} for k, v in pages.items() if v.get("version")}
    return {"pages": out, "approved": sorted(k for k, v in out.items() if v["approved"]),
            "editing": sorted(k for k, v in out.items() if v["editing"]), "major": studio.book_major(slug)}


def page_status(slug, n):
    return status(slug)["pages"].get(int(n))


# ---- the gate ---------------------------------------------------------------------------------

@contextmanager
def system(slug, n):
    """Let this thread change page n while it is closed: the room drawing it, or a discard."""
    held = getattr(_system, "pages", set())
    _system.pages = held | {(slug, int(n))}
    try:
        yield
    finally:
        _system.pages = held


def is_open(slug, n):
    """True when page n may change: it is being edited, or it is not drawn yet (the room is still making it)."""
    if (slug, int(n)) in getattr(_system, "pages", set()):
        return True
    e = page(slug, n)
    if e:
        return bool(e.get("editing"))
    return not _art(slug, n).is_file()


def check_editing(slug, n):
    if not is_open(slug, n):
        e = page(slug, n)
        v = f"version {label(e['version'])}" if e else "drawn"
        raise ValueError(f"page {n} is {v} - choose Edit… to change it")


def closed(slug):
    """Drawn pages that are not being edited: a run never draws over them."""
    from . import render
    return {s["page"] for s in render.book(slug) if not is_open(slug, s["page"])}


def keep_saved(slug, markdown):
    """layouts.md about to be written whole (a layout run, a hand edit, the room): every page not
    being edited keeps its saved block."""
    from . import lettering
    for k, v in _load(slug)["pages"].items():
        if not v.get("editing") and v.get("spec"):
            try:
                markdown = lettering.replace_block(markdown, int(k), v["spec"])
            except ValueError:      # the new file dropped the page: leave that to the showrunner
                pass
    return markdown


# ---- the page's art history: append-only ------------------------------------------------------

def _history(slug, n):
    from . import render, studio
    return render.folder(slug, studio.TAG) / "history" / f"p{n:02d}"


def _entries(slug, n):
    d = _history(slug, n)
    return sorted(p for p in d.iterdir() if (p / "meta.json").is_file()) if d.is_dir() else []


def keep_drawing(slug, n, what, version=None):
    """Add page n's art and layout as they are now to its history. The art is a hard link to the
    previous entry's when it is the same drawing - nothing writes into the history after this."""
    art = _art(slug, n)
    if not art.is_file():
        return None
    with _io:
        last = _entries(slug, n)
        to = _history(slug, n) / (time.strftime("%Y%m%d-%H%M%S") + f"-{int(time.time() * 1000) % 1000:03d}-{what}")
        to.mkdir(parents=True, exist_ok=True)
        prev = last[-1] / "art.png" if last else None
        if prev and prev.is_file() and filecmp.cmp(art, prev, shallow=False):
            os.link(prev, to / "art.png")
        else:
            shutil.copy2(art, to / "art.png")
        spec = _spec(slug, n)
        if spec:
            (to / "layout.json").write_text(json.dumps(spec, ensure_ascii=False, indent=1))
        (to / "meta.json").write_text(json.dumps({"page": n, "what": what, "t": time.time(),
                                                  "version": version}, indent=1))
    return to


def _saved_drawing(slug, n):
    """The art of page n's last saved version (or first drawing), from its history."""
    for p in reversed(_entries(slug, n)):
        meta = json.loads((p / "meta.json").read_text())
        if meta.get("what") in ("saved", "first", "migrated"):
            return p / "art.png"
    return None


# ---- edit, save, discard, approve -------------------------------------------------------------

def first_version(slug, n, what="first"):
    """A page just drawn for the first time (or found drawn with no version): version M.00, not approved."""
    from . import studio
    with _io:
        data = _load(slug)
        if str(n) in data["pages"]:
            return data["pages"][str(n)]
        e = data["pages"][str(n)] = {"version": [studio.book_major(slug), 0], "approved": False,
                                     "at": None, "spec": _spec(slug, n), "editing": None}
        _save(slug, data)
    keep_drawing(slug, n, what, label(e["version"]))
    return e


def edit(slug, n):
    if not _art(slug, n).is_file():
        raise ValueError(f"page {n} isn't drawn yet")
    first_version(slug, n)
    with _io:
        data = _load(slug)
        e = data["pages"][str(n)]
        if not e.get("editing"):
            e["editing"] = {"since": time.time()}
            _save(slug, data)
    return page_status(slug, n)


def _busy(slug, n):
    from . import studio
    studio._check_free(slug, n)


def save(slug, n):
    """Close the edit and record the next version - or, when nothing changed, just close it."""
    from . import studio
    _busy(slug, n)
    with _io:
        data = _load(slug)
        e = data["pages"].get(str(n))
        if not e or not e.get("editing"):
            raise ValueError(f"page {n} isn't being edited")
        spec, kept = _spec(slug, n), _saved_drawing(slug, n)
        same = spec == e.get("spec") and kept is not None and filecmp.cmp(_art(slug, n), kept, shallow=False)
        if not same:
            major, minor = e["version"]
            m = studio.book_major(slug)
            e["version"] = [m, minor + 1 if major == m else 1]
            e.update(approved=False, at=None, spec=spec)
        e["editing"] = None
        _save(slug, data)
    if not same:
        keep_drawing(slug, n, "saved", label(e["version"]))
    write_candidate(slug)
    return {**page_status(slug, n), "changed": not same}


def discard(slug, n):
    """Put page n back as it was saved: its words and placement, and its art if it was redrawn."""
    from . import lettering, render, studio
    _busy(slug, n)
    e = page(slug, n)
    if not e or not e.get("editing"):
        raise ValueError(f"page {n} isn't being edited")
    kept = _saved_drawing(slug, n)
    art = _art(slug, n)
    if kept and not filecmp.cmp(art, kept, shallow=False):
        keep_drawing(slug, n, "discarded")          # the drawing being thrown away stays in the history
        tmp = art.with_name(f".discard-{art.name}")
        shutil.copyfile(kept, tmp)
        os.replace(tmp, art)
    with system(slug, n):
        if e.get("spec"):
            lettering.write_spec(slug, n, e["spec"])
        render.letter_pages(slug, studio.TAG, [n])
    with _io:
        data = _load(slug)
        data["pages"][str(n)]["editing"] = None
        _save(slug, data)
    write_candidate(slug)
    return page_status(slug, n)


def versions(slug, n):
    """Page n's saved versions, newest first: [{"id", "version", "t", "current"}]. "current" is the
    version the page stands at (while editing, the one it was opened from)."""
    e = page(slug, n)
    now = label(e["version"]) if e else None
    out = []
    for p in reversed(_entries(slug, n)):
        meta = json.loads((p / "meta.json").read_text())
        if meta.get("version") and meta.get("what") in ("saved", "first", "migrated") and (p / "art.png").is_file():
            out.append({"id": p.name, "version": meta["version"], "t": meta.get("t"), "what": meta["what"],
                        "current": meta["version"] == now and not any(v["version"] == now for v in out)})
    return out


def version_art(slug, n, vid):
    p = _history(slug, n) / vid
    if "/" in vid or vid.startswith(".") or not (p / "meta.json").is_file():
        raise FileNotFoundError(vid)
    return p / "art.png"


def use_version(slug, n, vid):
    """Put page n back to an earlier saved version - its art, words and placement - inside the edit.
    What the page has now is kept in the history first; Save records the result as the next version."""
    from . import lettering, render, studio
    _busy(slug, n)
    e = page(slug, n)
    if not e or not e.get("editing"):
        raise ValueError(f"page {n} isn't being edited - Edit it first")
    src = version_art(slug, n, vid).parent
    art = _art(slug, n)
    if not filecmp.cmp(art, src / "art.png", shallow=False):
        keep_drawing(slug, n, "replaced")
        tmp = art.with_name(f".use-{art.name}")
        shutil.copyfile(src / "art.png", tmp)
        os.replace(tmp, art)
    with system(slug, n):
        if (src / "layout.json").is_file():
            lettering.write_spec(slug, n, json.loads((src / "layout.json").read_text()))
        render.letter_pages(slug, studio.TAG, [n])
    return page_status(slug, n)


def approve(slug, n):
    with _io:
        data = _load(slug)
        e = data["pages"].get(str(n))
        if not e:
            raise ValueError(f"page {n} isn't drawn yet")
        if e.get("editing"):
            raise ValueError(f"page {n} is being edited - save it first, then approve it")
        e.update(approved=True, at=time.strftime("%Y-%m-%dT%H:%M:%S"))
        _save(slug, data)
    try:
        from . import evalset
        evalset.sync_approved(slug)
    except Exception:      # noqa: BLE001 - approving never fails on the eval set
        pass
    return page_status(slug, n)


def migrate(slug, approved):
    """One time: every drawn page becomes version M.00 (its history starts with its drawing now),
    approved when it is in `approved`; the old lock entries go."""
    from . import render, studio
    with _io:
        data = {"pages": {}}
        m = studio.book_major(slug)
        for s in render.book(slug):
            n = s["page"]
            if _art(slug, n).is_file():
                data["pages"][str(n)] = {"version": [m, 0], "approved": n in approved,
                                         "at": time.strftime("%Y-%m-%dT%H:%M:%S") if n in approved else None,
                                         "spec": s, "editing": None}
        _save(slug, data)
    for k in data["pages"]:
        keep_drawing(slug, int(k), "migrated", label(data["pages"][k]["version"]))
    return status(slug)


# ---- the candidate script: what the proof says, page by page -----------------------------------

def candidate(slug):
    """The script as the proof has it now: each page's panels and, under each, its words by speaker."""
    from . import render
    out = [f"```markdown\n# {slug} — Script (the proof: edited words are the script)\n"]
    for sp in render.book(slug):
        out.append(f"## Page {sp['page']} ({sp.get('side', '')})\n")
        words = [i for i in sp.get("items") or [] if i.get("type") != "figure" and i.get("text")]
        k = 0
        for t in sp.get("tiers") or []:
            for p in t.get("panels") or []:
                k += 1
                out.append(f"**{p.get('label') or f'Panel {k}'}.** {p.get('description') or ''}\n")
                said = [f"{(i.get('speaker') or i.get('type', '')).upper()}: {i['text']}" for i in words if i.get("panel") == k]
                if said:
                    out.append("\n".join(said) + "\n")
    out.append("```\n")
    return "\n".join(out)


def write_candidate(slug):
    projects.write_artifact(slug, "script.md", candidate(slug))


# ---- the showrunner's draft for a page ------------------------------------------------------------

_PAGE_HEAD = re.compile(r"^\W*page\s+\d+\b.*$", re.I | re.M)


def _norm(t):
    t = (t or "").replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"').lower()
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9' ]", " ", t)).strip()


def _chapter_file(slug, n):
    """The draft file holding page n's chapter: chapters.json gives the chapter, drafts/ its file in order."""
    f = projects.project_dir(slug) / "chapters.json"
    try:
        chapters = json.loads(f.read_text()) if f.is_file() else []
    except ValueError:
        chapters = []
    k = next((j for j, c in enumerate(chapters) if c.get("first", 0) <= n <= c.get("last", 0)), None)
    files = sorted(p for p in (projects.project_dir(slug).parent / "drafts").glob("*.md")) \
        if (projects.project_dir(slug).parent / "drafts").is_dir() else []
    if k is None or k >= len(files):
        return None
    return files[k]


def draft(slug, n):
    """The showrunner's draft of page n: the draft page (or two) whose lines the page's words
    come from, and for each item whether its words are the draft's, word for word."""
    from . import lettering
    items = [i for i in lettering.items(_spec(slug, n) or {}) if i.get("text")]
    f = _chapter_file(slug, n)
    if not f:
        return {"text": "", "file": None, "same": {}}
    text = f.read_text()
    heads = list(_PAGE_HEAD.finditer(text))
    sections = [text[h.start():(heads[j + 1].start() if j + 1 < len(heads) else len(text))].strip()
                for j, h in enumerate(heads)] or [text]
    norms = [_norm(s) for s in sections]
    scores = [sum(1 for i in items if _norm(i["text"]) and _norm(i["text"]) in s) for s in norms]
    best = sorted(range(len(sections)), key=lambda j: -scores[j])[:2]
    best = sorted(j for j in best if scores[j] > 0) or ([max(range(len(sections)), key=lambda j: scores[j])] if sections else [])
    joined = " ".join(norms[j] for j in best)
    rel = f.relative_to(projects.project_dir(slug).parent)
    return {"text": "\n\n".join(sections[j] for j in best), "file": str(rel),
            "same": {str(i["i"]): bool(_norm(i["text"]) and _norm(i["text"]) in joined) for i in items}}
