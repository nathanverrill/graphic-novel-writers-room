"""One status per world: where it stands and what it cost (docs/plans/world-builder.md, "Core
modules"). Every screen reads cost and status from here, GET /api/worlds/<w>/status, so two
screens can't disagree (the UX review's $235.66 in Studio against $8.79 in Production; 62/62
done against 0/62 approved).

    spent     everything the world's usage.jsonl records, split three ways:
                writing   model calls made in a round (intake, development, the script...)
                drawing   drawn and lettered pages
                other     everything else: checks, the story desk, Riff, notes
    pages     counted once, with a name for each count:
                total     pages laid out
                drawn     pages with art
                lettered  pages lettered over their current art
                approved  pages approved in the proof
                flagged   pages the art check failed
"""
from . import aiconfig, phases, projects, proof, usage

# what a drawing costs: pages drawn, fixed and lettered by the art model, locks, images in a round
DRAW_KINDS = {"page", "page-fix", "page-letter", "lock", "lock-redraw", "image"}


def spent(slug):
    out = {"total": 0.0, "writing": 0.0, "drawing": 0.0, "other": 0.0}
    for r in usage.read_ledger(slug):
        cost = r.get("cost_usd")
        if not isinstance(cost, (int, float)):
            continue
        if r.get("kind") in DRAW_KINDS:
            part = "drawing"
        elif r.get("version") not in (None, "none"):
            part = "writing"
        else:
            part = "other"
        out[part] += cost
        out["total"] += cost
    return {k: round(v, 2) for k, v in out.items()}


def pages(slug):
    from . import easy
    c = easy.status(slug)["counts"]
    try:
        approved = len(proof.status(slug)["approved"])
    except (OSError, ValueError, KeyError):
        approved = 0
    return {"total": c["pages"], "drawn": c["drawn"], "lettered": c["lettered"] - c["needs_letters"],
            "approved": approved, "flagged": c["flagged"], "drawing": c["drawing"]}


def status(slug):
    """Everything a screen needs to say where the world stands. A missing world is a KeyError."""
    try:
        projects.campaign_dir(slug)
    except FileNotFoundError:
        raise KeyError(slug) from None
    from . import easy, studio
    ai = aiconfig.public(slug)
    st = easy.status(slug)
    return {"slug": slug, "name": projects.world(slug)["name"],
            "key": ai["status"], "phase": phases.state(slug)["phase"], "stage": st["stage"],
            "running": bool(st["running"]) or studio.running(slug),
            "next": [studio.TITLES[s] for s in studio.where(slug)],
            "pages": pages(slug), "spent": spent(slug)}


def cards():
    from . import studio
    books = {b["slug"]: b for b in studio.books()}
    out = []
    for slug in projects.list_projects():
        try:
            out.append({**status(slug), "cover": books.get(slug, {}).get("cover"),
                        "updated": books.get(slug, {}).get("updated", 0)})
        except Exception as e:      # noqa: BLE001 - one broken world never hides the others
            out.append({"slug": slug, "name": slug, "error": f"{type(e).__name__}: {e}"[:200]})
    return sorted(out, key=lambda w: -(w.get("updated") or 0))
