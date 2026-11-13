"""Character art locks."""
import base64
import re
import threading
import time
from .. import artcheck, llm, evalset, jobs, projects, render, storydesk, usage
from . import core, create

# ---- character art locks -------------------------------------------------------------------

LOCKS_DIR = "style/locks"
_lock_jobs = jobs.JobTable("studio.lock")     # kept across restarts (app/jobs.py)


def _lock_dir(slug, name):
    stem = projects.slugify(name)
    if not stem:
        raise ValueError("give the character a name")
    return projects.campaign_dir(slug) / LOCKS_DIR / f"{stem}-{core.TAG}"


def locks(slug):
    """Every character drawn with Sunburst: the lock, the newest candidate waiting, the words."""
    out = []
    for d in storydesk._lock_dirs(slug):
        if not d.name.endswith(f"-{core.TAG}"):
            continue
        img = storydesk._img(d)
        cands = sorted((d / "candidates").glob("cand-*.png"), key=lambda p: p.stat().st_mtime) if (d / "candidates").is_dir() else []
        look = (d / "look.md").read_text().strip() if (d / "look.md").is_file() else ""
        if not img and not cands and not look:
            continue
        name = (d / "name.txt").read_text().strip() if (d / "name.txt").is_file() else d.name[:-len(core.TAG) - 1].replace("-", " ").title()
        out.append({"folder": d.name, "name": name, "look": look,
                    "image": img.name if img else None, "version": int(img.stat().st_mtime) if img else 0,
                    "candidate": cands[-1].name if cands else None,
                    "job": _lock_jobs.get((slug, d.name))})
    return out


def save_lock(slug, name, look=None, data=None, draw=True):
    """A character's lock: an image as it is, or words that Sunburst draws from. The words are
    also saved as material (input/<name>-look.md), so the room writes the character to match."""
    name = (name or "").strip()[:60]
    if draw and not data and (look or "").strip() and not render.api_key(slug):
        raise ValueError(llm.NO_KEY + ", or save the words without drawing")
    d = _lock_dir(slug, name)
    d.mkdir(parents=True, exist_ok=True)
    (d / "name.txt").write_text(name + "\n")
    if data:
        raw = base64.b64decode(data.split(",", 1)[-1])
        if len(raw) > 15_000_000:
            raise ValueError("that image is over 15 MB")
        old = storydesk._img(d)
        if old:
            (d / "previous").mkdir(exist_ok=True)
            old.rename(d / "previous" / f"lock-{time.strftime('%Y%m%d-%H%M%S')}{old.suffix}")
        (d / "lock.png").write_bytes(raw)
    if (look or "").strip():
        (d / "look.md").write_text(look.strip() + "\n")
        mat = projects.campaign_dir(slug) / projects.INPUT
        mat.mkdir(exist_ok=True)
        (mat / f"{d.name[:-len(core.TAG) - 1]}-look.md").write_text(f"# {name}: look\n\n{look.strip()}\n")
        if draw and not data:
            redraw_lock(slug, d.name)
    return {"locks": locks(slug), "files": create.files(slug)}


@jobs.in_worker
def redraw_lock(slug, folder, note=""):
    """Sunburst draws the character from their words, art-checked. The first drawing becomes the
    lock; after that each one waits as a candidate to keep or discard."""
    key = render.api_key(slug)
    if not key:
        raise ValueError(llm.NO_KEY)
    d = projects.campaign_dir(slug) / LOCKS_DIR / storydesk._safe(folder)
    look = (d / "look.md").read_text().strip() if (d / "look.md").is_file() else ""
    if not look:
        raise ValueError("this character has no words to draw from: save a look for them first")
    jk = (slug, d.name)
    if (_lock_jobs.get(jk) or {}).get("state") == "running":
        return _lock_jobs[jk]
    name = (d / "name.txt").read_text().strip() if (d / "name.txt").is_file() else folder
    refs = []
    plate = render.plate(slug)
    if plate:
        refs.append(("the style plate - draw in exactly this style", plate))
    old = storydesk._img(d)
    if old:
        refs.append((f"{name}'s current lock - keep everything the words do not change", old))
    prompt = storydesk.REDRAW_PROMPT.format(
        name=name, look=re.sub(r"\*\*", "", look),
        old="The second attached image is the current lock: keep the same person, and change only what the "
            "description above says differently.\n" if old and plate else "",
        note=f"Note for this drawing: {note.strip()}\n" if (note or "").strip() else "")
    if refs:
        prompt += "\nThe attached images, in order: " + "; ".join(f"{i}. {w}" for i, (w, _) in enumerate(refs, 1))
    _lock_jobs[jk] = {"state": "running", "started": time.time()}

    def work():
        try:
            t0 = time.time()
            art, report, cost = artcheck.draw_checked(
                lambda text, r: render.generate(render.art_model(slug), text, r, key), prompt, refs, key,
                script=f"A character lock: one full-body figure of {name}, no text.\n\nLook: {look}", lettered=False,
                keep=evalset.keeper(slug, "lock", character=name))
            usage.ledger(slug, "studio", "lock", render.art_model(slug), cost, time.time() - t0,
                         character=name, tries=len(report["attempts"]), check_pass=report["pass"])
            if storydesk._img(d):
                (d / "candidates").mkdir(parents=True, exist_ok=True)
                (d / "candidates" / f"cand-{time.strftime('%Y%m%d-%H%M%S')}.png").write_bytes(art)
            else:
                (d / "lock.png").write_bytes(art)
            _lock_jobs[jk] = {"state": "done", "cost": cost}
        except Exception as e:      # noqa: BLE001 - shown beside the lock
            _lock_jobs[jk] = {"state": "failed", "error": str(e)[:300]}
    threading.Thread(target=work, daemon=True).start()
    return _lock_jobs[jk]


def keep_lock(slug, folder, file):
    storydesk.keep(slug, folder, file)
    return {"locks": locks(slug)}


def discard_lock(slug, folder, file):
    storydesk.discard(slug, folder, file)
    return {"locks": locks(slug)}


