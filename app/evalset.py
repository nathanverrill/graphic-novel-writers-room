"""The art check's eval set: the drawings it has to get right, kept with what it said about them.

Three sources, none of them asked for:
  flagged   every attempt the art check found a major problem on (redrawn or kept), with its claims.
            A person marks each major claim right or a false alarm; a claim nobody marked is not
            evidence either way, because the checker objecting proves only that it objected.
  fixed     a drawing you asked to have fixed, with your note. You say whether the note was a
            mistake a checker should catch or only a change of mind.
  approved  a page you approved, frozen as it was: known good (good enough to print, minors and all).

Each case keeps what the check needs to run again: the drawing, the script it was checked
against, the lettering mode, and its reference images (stored once each, by content).

    data/worlds/<slug>/_evals/art/cases.json   {"cases": {id: {...}}}
    data/worlds/<slug>/_evals/art/<id>.png
    data/worlds/<slug>/_evals/art/refs/<sha1>.png

The underscore keeps the folder out of every agent's reading (projects.never_read).
"""
import hashlib
import json
import threading
import time

from . import projects

_io = threading.RLock()
QUEUED = ("major",)      # what a person is asked about; minors are kept, never queued


def _dir(slug):
    return projects.campaign_dir(slug) / "_evals" / "art"


def _load(slug):
    f = _dir(slug) / "cases.json"
    return json.loads(f.read_text()) if f.exists() else {"cases": {}}


def _save(slug, data):
    d = _dir(slug)
    d.mkdir(parents=True, exist_ok=True)
    tmp = d / "cases.tmp"
    tmp.write_text(json.dumps(data, indent=1))
    tmp.replace(d / "cases.json")


def _sha(b):
    return hashlib.sha1(b).hexdigest()


def _refs(slug, refs):
    out = []
    d = _dir(slug) / "refs"
    for label, path in refs or []:
        try:
            b = path.read_bytes()
        except OSError:
            continue
        name = f"{_sha(b)}{path.suffix.lower() or '.png'}"
        d.mkdir(parents=True, exist_ok=True)
        if not (d / name).exists():
            (d / name).write_bytes(b)
        out.append([label, name])
    return out


def _queued(problem):
    return problem.get("severity") in QUEUED or problem.get("unconfirmed")


def _add(slug, kind, art, **case):
    with _io:
        data = _load(slug)
        sha = _sha(art)
        if any(c.get("sha") == sha and c["kind"] == kind for c in data["cases"].values()):
            return None
        cid = f"{time.strftime('%Y%m%d-%H%M%S')}-{kind}-{sha[:6]}"
        _dir(slug).mkdir(parents=True, exist_ok=True)
        (_dir(slug) / f"{cid}.png").write_bytes(art)
        data["cases"][cid] = {"id": cid, "kind": kind, "sha": sha, "at": time.strftime("%Y-%m-%dT%H:%M:%S"), **case}
        _save(slug, data)
        return cid


def keeper(slug, what, page=None, character=None):
    """A draw_checked keep callback: saves each attempt the check found a major problem on."""
    def keep(drawn, script, refs, lettered, model):
        stored = None
        for attempt, (art, report, kept) in enumerate(drawn, 1):
            problems = report.get("problems") or []
            if not any(_queued(p) for p in problems):
                continue
            stored = stored if stored is not None else _refs(slug, refs)
            _add(slug, "flagged", art, what=what, page=page, character=character, attempt=attempt, kept=kept,
                 script=script, lettered=lettered, refs=stored, model=model, problems=problems,
                 labels=[None] * len(problems))
    return keep


def fixed(slug, n, art_path, note, script, lettered, refs=()):
    """The drawing you asked to have fixed, before the fix: your note is the claim to be judged."""
    try:
        art = art_path.read_bytes()
    except OSError:
        return None
    return _add(slug, "fixed", art, page=n, note=note, script=script, lettered=lettered,
                refs=_refs(slug, refs), verdict=None)


def sync_approved(slug):
    """Every approved page's drawing as it stands now, once each: known good."""
    from . import proof, render, studio
    status = proof.status(slug)
    pages = render.status(slug)["models"].get(studio.TAG, {}).get("pages", {})
    specs = {s["page"]: s for s in render.book(slug)}
    added = 0
    for n in status["approved"]:
        art = proof._art(slug, n)
        if not art.is_file():
            continue
        spec = specs.get(n)
        sfx = ""
        if spec and pages.get(str(n), {}).get("sfx_art"):
            sfx = ", ".join(f'"{" ".join(str(i.get("text", "")).split()).upper()}"'
                            for i in spec.get("items") or [] if i.get("type") == "sfx" and i.get("text"))
        if _add(slug, "approved", art.read_bytes(), page=n, version=status["pages"][n]["version"],
                script=studio._script_of(slug, n), lettered=sfx or False, refs=[], expect="good"):
            added += 1
    return added


def queue(slug):
    """What a person still has to answer, oldest first, and the counts."""
    data = _load(slug)
    todo, counts = [], {"right": 0, "wrong": 0, "unsure": 0, "mistake": 0, "change": 0, "approved": 0}
    for c in sorted(data["cases"].values(), key=lambda c: c["id"]):
        if c["kind"] == "approved":
            counts["approved"] += 1
        elif c["kind"] == "fixed":
            if c.get("verdict"):
                counts[c["verdict"]] += 1
            else:
                todo.append({"id": c["id"], "kind": "fixed", "page": c.get("page"), "note": c.get("note")})
        else:
            for i, p in enumerate(c.get("problems") or []):
                if not _queued(p):
                    continue
                label = (c.get("labels") or [None] * (i + 1))[i]
                if label:
                    counts[label] += 1
                else:
                    todo.append({"id": c["id"], "kind": "flagged", "problem": i, "page": c.get("page"),
                                 "what": c.get("what"), "character": c.get("character"), "kept": c.get("kept"),
                                 "attempt": c.get("attempt"), "claim": p})
    return {"todo": todo, "counts": counts}


def label(slug, cid, answer, problem=None):
    """flagged: answer is right / wrong / unsure, for claim `problem`. fixed: mistake / change.
    None takes an answer back."""
    with _io:
        data = _load(slug)
        c = data["cases"].get(cid)
        if not c:
            raise FileNotFoundError(cid)
        if c["kind"] == "fixed":
            if answer not in ("mistake", "change", None):
                raise ValueError("a fix is a mistake or a change")
            c["verdict"] = answer
        elif c["kind"] == "flagged":
            if answer not in ("right", "wrong", "unsure", None):
                raise ValueError("a claim is right, wrong or unsure")
            if problem is None or not 0 <= problem < len(c["problems"]):
                raise ValueError("which claim?")
            c["labels"][problem] = answer
        else:
            raise ValueError("approved pages need no answer")
        _save(slug, data)
    return queue(slug)


def image(slug, cid):
    if cid not in _load(slug)["cases"]:
        raise FileNotFoundError(cid)
    return _dir(slug) / f"{cid}.png"

