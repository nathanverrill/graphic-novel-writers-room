"""The shelf: every book, where it stands, what it cost."""
import re
from .. import magic, projects, render, room, usage
from . import core

# ---- the shelf -------------------------------------------------------------------------------

def title(slug):
    head = (projects.pitch(slug) or "").splitlines()[:1]
    t = re.sub(r"^#\s*", "", head[0]).strip() if head else ""
    return t or slug.replace("-", " ").title()


def _art(slug, kind, n):
    return render.folder(slug, core.TAG, kind) / f"p{n:02d}.png"


def _shown(slug, n):
    """The page as a reader sees it: the room's composite (lettered/: the art with the text layer
    over it) when it is as new as the art, else None. Sunburst's lettered-model/ pages are not shown."""
    a, l = _art(slug, "art", n), _art(slug, "lettered", n)
    return l if a.is_file() and l.is_file() and l.stat().st_mtime >= a.stat().st_mtime else None


def running(slug):
    t = core._threads.get(slug)
    return bool(t and t.is_alive()) or magic.state(slug)["active"] or bool(room.active_run(slug)) \
        or bool(render._threads.get((slug, core.TAG)) and render._threads[(slug, core.TAG)].is_alive())


def mode(slug):
    """Which view a book opens in: run while anything works on it, pages once there is a
    script or art, create before that."""
    if running(slug):
        return "run"
    if (projects.read_artifact(slug, "script.md") or "").strip() or any(render.folder(slug, core.TAG, "art").glob("p*.png")):
        return "pages"
    return "create"


def _spent_by_project():
    out = {}
    for r in usage.read_ledger():
        if isinstance(r.get("cost_usd"), (int, float)):
            out[r["project"]] = out.get(r["project"], 0) + r["cost_usd"]
    return out


def books():
    spent = _spent_by_project()
    out = []
    for slug in projects.list_projects():
        let, art = render.folder(slug, core.TAG, "lettered"), render.folder(slug, core.TAG, "art")
        drawn = sorted(art.glob("p*.png"))
        cover = next((p for p in (let / "p01.png", art / "p01.png") if p.is_file()), None) \
            or (drawn[0] if drawn else None)
        d = projects.campaign_dir(slug)
        out.append({"slug": slug, "title": title(slug), "mode": mode(slug),
                    "drawn": len(drawn), "pages": len(render.book(slug)),
                    "cover": cover and f"/api/studio/{slug}/page/{cover.name}?kind={cover.parent.name}",
                    "spent": round(spent.get(slug, 0), 2),
                    "updated": max((p.stat().st_mtime for p in d.glob("*/*") if p.is_file()), default=0)})
    return sorted(out, key=lambda b: -b["updated"])


