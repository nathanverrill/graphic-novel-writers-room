"""The lettering layer, page by page, and adopting rendered art."""
import base64
import re
import threading

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from .. import lettering, projects, prompts, render
from .common import not_found

router = APIRouter()


# ---- lettering: the text layer over art drawn without text -----------------------

class LetteringEdit(BaseModel):
    changes: dict[str, dict]


class PageArt(BaseModel):
    data_url: str


def _lettering(slug, page, version=None):
    spec = lettering.page_spec(slug, page, version)
    if not spec:
        raise HTTPException(404, f"no layout for page {page}")
    ctx = prompts.context(slug, version)
    rects = lettering.panel_rects(spec)
    art_rel = projects.page_art(slug, page)
    if art_rel:    # the drawn grid, measured from the page's art, wins over the math
        measured = lettering.detect_rects(spec, (projects.project_dir(slug) / art_rel).read_bytes())
        if measured:
            rects = measured
    placed = []
    for item in lettering.items(spec):
        rect = rects.get(item.get("panel"), (lettering.MARGIN, lettering.MARGIN,
                                             1 - 2 * lettering.MARGIN, 1 - 2 * lettering.MARGIN))
        cx, cy = lettering.spot(item, rect)
        placed.append({**item, "cx": round(cx, 4), "cy": round(cy, 4)})
    script = projects.read_artifact(slug, "script.md", version) or ""
    m = re.search(rf"^##\s*Page\s+{page}\b.*?(?=^##\s*Page\s+\d+|\Z)", script, re.M | re.S | re.I)
    svg, boxes, tails = lettering.layer(spec, ctx, rects)
    return {"page": page, "items": placed, "svg": svg, "boxes": boxes, "tails": tails,
            "spots": list(lettering.ANCHORS), "kinds": list(lettering.KINDS),
            "sfx_sizes": list(lettering.SFX_SIZES), "sfx_styles": list(lettering.SFX_STYLES),
            "panels": {n: [round(v, 4) for v in r] for n, r in rects.items()},
            "script": (m.group(0).strip() if m else ""),
            "art": projects.page_art(slug, page), "lettered": projects.lettered_page(slug, page), "mode": ctx.get("lettering", "layer"),
            "size": lettering.page_size()}


@router.get("/api/projects/{slug}/lettering/{page}")
def get_lettering(slug: str, page: int, version: str | None = None):
    return _lettering(slug, page, version)


def _proof_changed(slug, page):
    """A proof edit: the page's overlay and the candidate script follow it, off the request."""
    from .. import studio
    threading.Thread(target=lambda: _quiet(studio._proof_refresh, slug, page), daemon=True).start()


def _quiet(fn, *args):
    try:
        fn(*args)
    except Exception:      # noqa: BLE001 - the proof shows the edit already; the files catch up next time
        pass


@router.put("/api/projects/{slug}/lettering/{page}")
def put_lettering(slug: str, page: int, edit: LetteringEdit):
    try:
        lettering.set_items(slug, page, edit.changes)
    except ValueError as e:
        raise HTTPException(400, str(e))
    _proof_changed(slug, page)
    return _lettering(slug, page)


@router.delete("/api/projects/{slug}/lettering/{page}/items/{index}")
def delete_lettering_item(slug: str, page: int, index: int):
    """Drop one balloon, caption or sound effect from the page."""
    try:
        lettering.delete_item(slug, page, index)
    except ValueError as e:
        raise HTTPException(400, str(e))
    _proof_changed(slug, page)
    return _lettering(slug, page)


class NewLetteringItem(BaseModel):
    type: str
    text: str = ""
    panel: int | None = None
    x: float | None = None
    y: float | None = None
    speaker: str | None = None
    size: str | None = None
    style: str | None = None
    invert: bool = False


@router.post("/api/projects/{slug}/lettering/{page}/items")
def add_lettering_item(slug: str, page: int, item: NewLetteringItem):
    """A new balloon, caption, location header or sound effect, placed to be dragged."""
    try:
        index = lettering.add_item(slug, page, item.model_dump())
    except ValueError as e:
        raise HTTPException(400, str(e))
    _proof_changed(slug, page)
    return {**_lettering(slug, page), "added": index}


class LetterPages(BaseModel):
    pages: list[int] | None = None


@router.post("/api/projects/{slug}/render/{tag}/letter")
def letter_rendered(slug: str, tag: str, body: LetterPages):
    """The second step after rendering: composite the current text layer over the drawn art."""
    not_found(projects.project_dir, slug)
    if tag not in render.MODELS:
        raise HTTPException(404, "no such model")
    results = render.letter_pages(slug, tag, body.pages)
    ok = sorted(n for n, r in results.items() if r == "ok")
    return {"lettered": ok, "skipped": {n: r for n, r in results.items() if r != "ok"}}


@router.post("/api/projects/{slug}/render/{tag}/adopt")
def adopt_rendered_art(slug: str, tag: str):
    """Adopt the rendered art as the book's page art, so the Letterer judges against the
    real pages. Pages with art the showrunner uploaded by hand are left alone."""
    not_found(projects.project_dir, slug)
    if tag not in render.MODELS:
        raise HTTPException(404, "no such model")
    d = render.folder(slug, tag, "art")
    adopted, kept = [], []
    for f in sorted(d.glob("p*.png")) if d.is_dir() else []:
        n = int(f.stem[1:])
        if projects.page_art(slug, n):
            kept.append(n)
        else:
            projects.save_page_art(slug, n, f.read_bytes(), "png")
            adopted.append(n)
    return {"adopted": adopted, "already_uploaded": kept}


@router.post("/api/projects/{slug}/lettering/{page}/art")
def put_page_art(slug: str, page: int, art: PageArt):
    """The page's art with no lettering on it, as a data: URL from the file picker."""
    head, _, b64 = art.data_url.partition(",")
    if not b64 or "image/" not in head:
        raise HTTPException(400, "expected an image data URL")
    ext = head.split("image/")[1].split(";")[0].replace("jpeg", "jpg")
    if ext not in ("png", "jpg", "webp", "gif"):
        raise HTTPException(400, f"unsupported image type {ext!r}")
    path = projects.save_page_art(slug, page, base64.b64decode(b64), ext)
    return {"art": path}


