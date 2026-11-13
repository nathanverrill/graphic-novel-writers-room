"""The renderer (app/render.py)."""
import io
import re
import zipfile

from fastapi import APIRouter, HTTPException, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel

from .. import projects, render
from .common import not_found

router = APIRouter()


# ---- the renderer: the book drawn by each image model, lettered by the room (app/render.py) --------

class RenderStart(BaseModel):
    models: list[str] | None = None     # sunburst; none = sunburst
    pages: list[int] | None = None      # none = every page in layouts.md
    redo: bool = False                  # draw pages that are already drawn again


@router.get("/api/projects/{slug}/render")
def render_state(slug: str):
    not_found(projects.project_dir, slug)
    return {**render.status(slug), "pages": [s["page"] for s in render.book(slug)], "models": render.MODELS,
            "state": render.status(slug)["models"]}


@router.get("/api/projects/{slug}/needs")
def render_needs(slug: str, props: str = ""):
    """What the book draws - characters, places, the props asked about - and on which pages:
    what the Art Department has to have a reference for before rendering."""
    not_found(projects.project_dir, slug)
    return render.needs(slug, [p for p in props.split("|") if p.strip()])


@router.post("/api/projects/{slug}/render")
def render_start(slug: str, body: RenderStart):
    not_found(projects.project_dir, slug)
    try:
        return render.start(slug, body.models, body.pages, body.redo)
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.get("/api/projects/{slug}/render/{tag}/{kind}/{name}")
def render_file(slug: str, tag: str, kind: str, name: str):
    if tag not in render.MODELS or kind not in ("art", "lettered") or not re.fullmatch(r"p\d{2,3}\.png", name):
        raise HTTPException(404, "not a render")
    path = render.folder(slug, tag, kind) / name
    if not path.is_file():
        raise HTTPException(404, "not drawn yet")
    return FileResponse(path)


@router.get("/api/projects/{slug}/render/{tag}/{kind}.zip")
def render_zip(slug: str, tag: str, kind: str):
    if tag not in render.MODELS or kind not in ("art", "lettered"):
        raise HTTPException(404, "not a render")
    d = render.folder(slug, tag, kind)
    files = sorted(d.glob("p*.png")) if d.is_dir() else []
    if not files:
        raise HTTPException(404, "nothing drawn yet")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as z:
        for f in files:
            z.write(f, f"{slug}-{tag}-{kind}/{f.name}")
    return Response(buf.getvalue(), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{slug}-{tag}-{kind}.zip"'})


@router.get("/api/projects/{slug}/render/{tag}/{kind}.pdf")
def render_pdf(slug: str, tag: str, kind: str):
    """The drawn book as one PDF, a page per PNG, in page order."""
    if tag not in render.MODELS or kind not in ("art", "lettered"):
        raise HTTPException(404, "not a render")
    d = render.folder(slug, tag, kind)
    files = sorted(d.glob("p*.png")) if d.is_dir() else []
    if not files:
        raise HTTPException(404, "nothing drawn yet")
    from PIL import Image
    pages = []
    for f in files:
        im = Image.open(f).convert("RGB")
        im.thumbnail((1400, 2100))
        pages.append(im)
    buf = io.BytesIO()
    pages[0].save(buf, format="PDF", save_all=True, append_images=pages[1:], resolution=150)
    return Response(buf.getvalue(), media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{slug}-{tag}-{kind}.pdf"'})


