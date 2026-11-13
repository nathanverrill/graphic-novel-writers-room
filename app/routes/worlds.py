"""Worlds and their files: the desks, images, key pages, packets, previews, the library."""
import base64
import io
import zipfile

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, PlainTextResponse, StreamingResponse
from pydantic import BaseModel

from .. import keypages, magic, phases, projects, prompts, review, room, thumbnails
from .common import not_found

router = APIRouter()


# ---- projects --------------------------------------------------------------

class NewProject(BaseModel):
    title: str
    pitch: str = ""
    pages: int | None = None
    draft: str | None = None


class ArtifactBody(BaseModel):
    content: str


class RunRequest(BaseModel):
    roles: list[str]
    note: str | None = None


@router.get("/api/projects")
def list_projects():
    return {"projects": projects.list_projects()}


@router.post("/api/projects")
def create_project(body: NewProject):
    try:
        if body.pages is not None and not 1 <= body.pages <= 200:
            raise HTTPException(400, "pages must be between 1 and 200")
        return {"slug": projects.create_project(body.title, body.pitch, body.pages, body.draft)}
    except FileExistsError:
        raise HTTPException(409, "a project with that name already exists")


def _desk(desk):
    if desk not in projects.DESKS:
        raise HTTPException(400, f"desk must be one of {', '.join(projects.DESKS)}")
    return desk


@router.get("/api/projects/{slug}")
def get_project(slug: str, desk: str = projects.PROD):
    """The project as one desk sees it: `desk=preproduction` for intake's files and rounds."""
    artifacts = not_found(projects.list_artifacts, slug, desk=_desk(desk))
    run = room.active_run(slug)
    return {"slug": slug, "desk": desk, "artifacts": artifacts, "images": projects.list_images(slug),
            "references": projects.list_references(slug),
            "versions": projects.list_versions(slug, desk),
            "active_run": run.id if run else None,
            "active_version": run.version.id if run else None,
            "settings": review.settings(slug),
            "magic": magic.state(slug),
            **phases.state(slug),
            "library": projects.library(slug),
            "world": projects.world(slug),
            "output": f"worlds/{slug}/{projects.DESK_DIRS[projects.PROD]}"}


@router.post("/api/projects/{slug}/export")
def export_project(slug: str):
    pages, book = prompts.build(slug)
    return {"folder": not_found(projects.export_output, slug, pages, book, "working-copy",
                                review.text_layers(slug))}


@router.get("/api/projects/{slug}/images/{name}")
def get_image(slug: str, name: str):
    return FileResponse(not_found(projects.image_path, slug, name))


@router.get("/api/projects/{slug}/artifacts/{name}", response_class=PlainTextResponse)
def get_artifact(slug: str, name: str, desk: str = projects.PROD):
    content = not_found(projects.read_artifact, slug, name, desk=_desk(desk))
    if content is None:
        raise HTTPException(404)
    return content


@router.put("/api/projects/{slug}/artifacts/{name}")
def put_artifact(slug: str, name: str, body: ArtifactBody, desk: str = projects.PROD):
    not_found(projects.write_artifact, slug, name, body.content, desk=_desk(desk))
    if name == "layouts.md":  # hand edits to layouts redraw the preview too
        md, _, feedback = thumbnails.render_layouts(body.content, projects.read_artifact(slug, "thumbnails.md"))
        projects.write_artifact(slug, "thumbnails.md", md)
        return {"ok": True, "thumbnail_issues": feedback}
    return {"ok": True}


PREVIEW_FILES = {"layout": "thumbnails.md"}     # the page sketch, drawn in code from layouts.md


@router.get("/api/projects/{slug}/prompts")
def page_prompts(slug: str, version: str | None = None):
    """The room's deliverable: one image-model prompt per page. Live from the working copy,
    or as a round saved them."""
    if version is None:
        pages, book = not_found(prompts.build, slug)
    else:
        book = not_found(projects.read_artifact, slug, "page-prompts.md", version) or ""
        pre = projects.prefix(slug, version)
        folder = not_found(projects._folder, slug, version)
        pages = {int(p.name[len(pre) + 1:].split("-")[0]): p.read_text()
                 for p in folder.glob(f"{pre}p*-prompt.md")}
    return {"pages": pages, "book": book}


@router.get("/api/projects/{slug}/keypages")
def keypages_list(slug: str):
    """The key pages: which book page each is, its locked words, whether it has art."""
    not_found(projects.project_dir, slug)
    return {"pages": [{"chapter": k["chapter"], "page": k["page"], "book": k["book"], "title": k["title"],
                       "lines": [f"{w + ': ' if w else ''}{t}" for w, t in k["lines"]],
                       "art": k["art"].name if k["art"] else None} for k in keypages.pages(slug)]}


@router.get("/api/projects/{slug}/keypages/{name}")
def keypage_file(slug: str, name: str):
    if not keypages.NAME_RE.match(name):
        raise HTTPException(404, "not a key page")
    path = keypages.folder(slug) / name
    if not path.is_file():
        raise HTTPException(404, "not found")
    return FileResponse(path)


@router.get("/api/projects/{slug}/packet.zip")
def packet_zip(slug: str, version: str | None = None):
    """Everything to take to the image model, in one download: the book packet, one file per
    page, each page's print-scale sketch, and the lettering layers for later."""
    not_found(projects.project_dir, slug)
    pages, book = not_found(prompts.build, slug, version)
    if not pages:
        raise HTTPException(404, "no pages yet - run production first")
    sketches = prompts.context(slug, version).get("sketches") or {}
    letters = review.text_layers(slug, version)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(f"{slug}/00-book.md", book)
        z.writestr(f"{slug}/00-read-me-first.md", prompts.book_packet(slug, version))
        for name in ("script.md", "layouts.md", "brief.md", "characters.md", "world.md"):   # the instructions behind the packets
            text = projects.read_artifact(slug, name, version)
            if text:
                z.writestr(f"{slug}/source/{name}", text)
        for k in keypages.pages(slug):      # the locked look: attach these as style references
            if k["art"]:
                z.write(k["art"], f"{slug}/keypages/{k['art'].name}")
        if keypages.notes(slug):
            z.writestr(f"{slug}/keypages/notes.md", keypages.notes(slug))
        for n in sorted(pages):
            z.writestr(f"{slug}/pages/p{n:02d}.md", pages[n])
            if n in sketches:
                z.writestr(f"{slug}/sketches/p{n:02d}.txt", sketches[n])
            if n in letters:
                z.writestr(f"{slug}/letters/p{n:02d}.svg", letters[n])
    buf.seek(0)
    name = f"{slug}-packets{'-' + version if version else ''}.zip"
    return StreamingResponse(buf, media_type="application/zip",
                             headers={"Content-Disposition": f'attachment; filename="{name}"'})


class LetteredPage(BaseModel):
    data_url: str


@router.post("/api/projects/{slug}/lettering/{page}/lettered")
def put_lettered_page(slug: str, page: int, body: LetteredPage):
    """The finished page: art with the lettering flattened onto it, as the browser drew it."""
    head, _, b64 = body.data_url.partition(",")
    if not b64 or "image/png" not in head:
        raise HTTPException(400, "expected a PNG data URL")
    path = not_found(projects.save_lettered_page, slug, page, base64.b64decode(b64))
    return {"lettered": path}


@router.get("/api/projects/{slug}/previews")
def previews(slug: str, version: str | None = None):
    """ASCII page previews from each method, keyed by method then page number."""
    out = {}
    for method, name in PREVIEW_FILES.items():
        md = not_found(projects.read_artifact, slug, name, version)
        out[method] = thumbnails.parse_thumbnails(md) if md else {}
    g = thumbnails.geometry()
    pages = sorted({p for m in out.values() for p in m})
    return {"methods": out, "pages": pages, "cols": g.cols, "rows": g.rows, "pt": g.pt}


class PreviewEdit(BaseModel):
    art: str
    invert: str | None = None


def _preview_file(slug, method):
    name = PREVIEW_FILES.get(method)
    if not name:
        raise HTTPException(404, f"no preview method {method!r}")
    md = not_found(projects.read_artifact, slug, name)
    if md is None:
        raise HTTPException(404, f"{name} doesn't exist yet")
    return name, md


FENCE = "`" * 3


@router.put("/api/projects/{slug}/previews/{method}/{page}")
def edit_preview(slug: str, method: str, page: int, body: PreviewEdit):
    """Save a hand-edited page. It is kept when previews are regenerated."""
    name, md = _preview_file(slug, method)
    grid, _ = thumbnails.text_to_grid(body.art.replace(FENCE, "'" * 3), thumbnails.geometry())
    art = "\n".join("".join(r) for r in grid)
    invert = None if body.invert is None else thumbnails.mask_text(thumbnails.text_to_mask(body.invert, thumbnails.geometry()))
    new = not_found(thumbnails.replace_page, md, page, art, True, invert)
    projects.write_artifact(slug, name, new)
    return {"ok": True}


@router.delete("/api/projects/{slug}/previews/{method}/{page}")
def revert_preview(slug: str, method: str, page: int):
    """Drop the hand-edited mark. The layout render redraws at once; the others on their next run."""
    name, md = _preview_file(slug, method)
    new = not_found(thumbnails.replace_page, md, page, None, False)
    if method == "layout":
        layouts = projects.read_artifact(slug, "layouts.md") or ""
        new, _, _ = thumbnails.render_layouts(layouts, new)
    projects.write_artifact(slug, name, new)
    return {"ok": True}


@router.get("/api/projects/{slug}/library/{name:path}", response_class=PlainTextResponse)
def get_reference(slug: str, name: str):
    content = not_found(projects.read_reference, slug, name)
    if content is None:
        raise HTTPException(404)
    return content


