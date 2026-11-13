"""Pages: the book as pages."""
import re
from .. import artcheck, projects, render, review
from . import bookrun, core, create, drawing, locking, shelf, versioning

# ---- pages ---------------------------------------------------------------------------------

def pages(slug):
    """The book page by page: art, lettering, the script text, and the art check."""
    checks = render.status(slug)["models"].get(core.TAG, {}).get("pages", {})
    took = [v["seconds"] for v in checks.values() if v.get("state") == "done" and v.get("seconds")]
    est = round(sum(took) / len(took)) if took else drawing.DRAW_SECONDS
    laid = {s["page"] for s in render.book(slug)}
    script = projects.read_artifact(slug, "script.md") or ""
    texts = {}
    for m in re.finditer(r"^##\s+Page\s+(\d+)\b[^\n]*\n(.*?)(?=^##\s+Page\s+\d+|\Z)", script, re.M | re.S):
        texts[int(m.group(1))] = m.group(0).strip()
    nums = sorted(set(texts) | {s["page"] for s in render.book(slug)})
    out = []
    for n in nums:
        a, l, m = shelf._art(slug, "art", n), shelf._art(slug, "lettered", n), shelf._art(slug, "lettered-model", n)
        st = checks.get(str(n), {})
        out.append({"page": n, "script": texts.get(n, ""),
                    "art": int(a.stat().st_mtime) if a.is_file() else 0,
                    "lettered": int(l.stat().st_mtime) if l.is_file() else 0,
                    "model": 0,      # Sunburst lettering is off: the composite is the page
                    "state": st.get("state") or "", "problems": [p.get("what", "") for p in (st.get("check") or {}).get("problems") or []][:6],
                    "laid_out": n in laid,
                    **({"stage": st.get("stage") or "drawing", "attempt": st.get("attempt") or 1, "tries": artcheck.TRIES,
                        "job": st.get("job") or "", "started": st.get("started") or 0,
                        "est": est * (2 if st.get("job") in ("fix", "fix-letter") else 1)} if st.get("state") == "drawing" else {})})
    return out


def state(slug):
    projects.project_dir(slug)
    return {"slug": slug, "title": shelf.title(slug), "mode": shelf.mode(slug), "running": shelf.running(slug),
            "files": create.files(slug), "locks": locking.locks(slug), "run": bookrun.run_state(slug), "next": [bookrun.TITLES[s] for s in bookrun.where(slug)],
            "pages": pages(slug), "settings": {"pages": review.settings(slug).get("pages")},
            "versions": versioning.versions(slug), "chapters": versioning.chapters(slug), "cost_page": core.COST_PAGE,
            "has_key": bool(render.api_key(slug))}


def set_pages(slug, n):
    if n is not None and not 1 <= n <= 200:
        raise ValueError("pages must be 1-200")
    review.save_settings(slug, pages=n)
    return {"pages": n}


