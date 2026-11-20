"""The Studio, the proof, suggestions and composites (app/studio/, app/proof.py)."""
import io
import json
import re

from fastapi import APIRouter, HTTPException, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel

from .. import lettering, prompts, render
from .common import not_found
from .lettering import _lettering, _proof_changed

router = APIRouter()


# ---- the studio: every book on a shelf, and one book in create, run, pages or versions (app/studio/) ----

from .. import studio  # noqa: E402 - kept with its routes, so the studio can be taken out in one piece


def _st(fn, *args):
    try:
        return not_found(fn, *args)
    except RuntimeError as e:
        raise HTTPException(409, str(e))


# ---- the proof: each drawn page a version - Edit, Save, Discard, Approve (app/proof.py) ----

from .. import proof  # noqa: E402


@router.get("/api/projects/{slug}/proof")
def proof_book(slug: str):
    """Every page's version, approval and edit, the book version being worked on, the chapters,
    and the pages worked on in the page editor (newest first)."""
    d = studio._dir(slug) / "pages"
    worked = [int(f.stem[1:]) for f in sorted(d.glob("p*.json"), key=lambda f: -f.stat().st_mtime)] if d.is_dir() else []
    return {**not_found(proof.status, slug), "chapters": studio.chapters(slug), "worked": worked}


@router.get("/api/projects/{slug}/proof/{page}")
def proof_page(slug: str, page: int):
    """One page's state: its version, approved or not, being edited or not; the showrunner's draft of
    it; an art redraw running."""
    st = (render.status(slug)["models"].get(studio.TAG, {}).get("pages", {}).get(str(page)) or {})
    return {"page": page, "state": proof.page_status(slug, page), "open": proof.is_open(slug, page),
            "draft": not_found(proof.draft, slug, page),
            "fix": studio._fix_jobs.get((slug, page)) or {},
            "progress": {k: st.get(k) for k in ("state", "stage", "attempt", "started")},
            "check": st.get("check") or {}, "error": st.get("error")}


@router.post("/api/projects/{slug}/proof/{page}/edit")
def proof_edit(slug: str, page: int):
    return _st(proof.edit, slug, page)


@router.post("/api/projects/{slug}/proof/{page}/save")
def proof_save(slug: str, page: int):
    return _st(proof.save, slug, page)


@router.post("/api/projects/{slug}/proof/{page}/discard")
def proof_discard(slug: str, page: int):
    return _st(proof.discard, slug, page)


@router.get("/api/projects/{slug}/proof/{page}/versions")
def proof_versions(slug: str, page: int):
    return {"versions": not_found(proof.versions, slug, page)}


@router.get("/api/projects/{slug}/proof/{page}/versions/{vid}.png")
def proof_version_art(slug: str, page: int, vid: str, w: int = 0):
    """A saved version's drawing; w= gives a small copy for the list."""
    path = not_found(proof.version_art, slug, page, vid)
    if not w:
        return FileResponse(path)
    from PIL import Image
    im = Image.open(path)
    im.thumbnail((min(max(w, 60), 600), 10000))
    buf = io.BytesIO()
    im.convert("RGB").save(buf, "JPEG", quality=80)
    return Response(buf.getvalue(), media_type="image/jpeg", headers={"Cache-Control": "max-age=86400"})


@router.get("/api/projects/{slug}/proof/{page}/versions/{vid}.svg")
def proof_version_letters(slug: str, page: int, vid: str):
    """A saved version's lettering, as it was saved, to lay over its drawing."""
    art = not_found(proof.version_art, slug, page, vid)
    layout = art.parent / "layout.json"
    if not layout.is_file():
        raise HTTPException(404, "this version kept no lettering")
    spec = json.loads(layout.read_text())
    rects = lettering.detect_rects(spec, art.read_bytes()) or lettering.panel_rects(spec)
    svg = lettering.svg(spec, {**prompts.context(slug), "page_label": False}, rects)
    return Response(svg, media_type="image/svg+xml", headers={"Cache-Control": "max-age=86400"})


@router.post("/api/projects/{slug}/proof/{page}/versions/{vid}/use")
def proof_use_version(slug: str, page: int, vid: str):
    return _st(proof.use_version, slug, page, vid)


@router.post("/api/projects/{slug}/proof/{page}/approve")
def proof_approve(slug: str, page: int):
    return _st(proof.approve, slug, page)


class ProofArt(BaseModel):
    note: str


@router.post("/api/projects/{slug}/proof/{page}/art")
def proof_art(slug: str, page: int, body: ProofArt):
    """Redraw the art alone from a note - the bubbles are an overlay and stay where they are."""
    if not body.note.strip():
        raise HTTPException(400, "say what should change in the art")
    return _st(studio.fix_page, slug, page, body.note.strip())


@router.post("/api/projects/{slug}/proof/{page}/place")
def proof_place(slug: str, page: int, tails_only: bool = True):
    """One look at the drawn page aims every tail at its speaker - and, with tails_only=false, puts
    every balloon in calm space too (a few cents). A starting point to correct by hand."""
    _st(proof.check_editing, slug, page)
    result = render.place_lettering(slug, studio.TAG, [page], redo=True, tails_only=tails_only)
    _proof_changed(slug, page)
    return {"result": result, **_lettering(slug, page)}


@router.post("/api/projects/{slug}/proof/final")
def proof_final(slug: str):
    raise HTTPException(410, studio.SUNBURST_OFF)


@router.get("/api/projects/{slug}/suggest/{page}")
def suggest_get(slug: str, page: int):
    """The page's suggested words, when it has some for its words and art as they are now."""
    from .. import suggest
    return _st(suggest.view, slug, page)


class SuggestAsk(BaseModel):
    note: str = ""
    fresh: bool = False


@router.post("/api/projects/{slug}/suggest/{page}")
def suggest_make(slug: str, page: int, body: SuggestAsk | None = None):
    """Ask for the page's suggested words: one look at the drawn page (a few cents). A note revises
    the last suggestion with it and the page's earlier notes; fresh starts over without them."""
    from .. import suggest
    body = body or SuggestAsk()
    return _st(lambda: suggest.view(slug, page, suggest.make(slug, page, body.note, body.fresh)))


@router.post("/api/projects/{slug}/suggest/{page}/clear")
def suggest_clear(slug: str, page: int):
    """Forget the page's notes; the suggestion stays."""
    from .. import suggest
    return _st(lambda: suggest.view(slug, page, suggest.clear_notes(slug, page)))


@router.post("/api/projects/{slug}/suggest/{page}/apply")
def suggest_apply(slug: str, page: int):
    """Replace the page's words with its suggestion, saved as the next version, not approved."""
    from .. import suggest
    out = _st(suggest.apply, slug, page)
    return out


@router.get("/api/projects/{slug}/composite/{page}.png")
def composite_page(slug: str, page: int, w: int = 0):
    """The page as it stands: the art with the room's lettering over it (the art alone until it is
    lettered). With w, a JPEG that wide - the chapter reader, over the internet."""
    p = studio.composite(slug, page)
    if not p:
        raise HTTPException(404, "not drawn yet")
    if not w:
        return FileResponse(p, headers={"Cache-Control": "no-cache"})
    from PIL import Image
    im = Image.open(p).convert("RGB")
    im.thumbnail((min(max(w, 200), 2000), 10_000))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=85)
    return Response(buf.getvalue(), media_type="image/jpeg", headers={"Cache-Control": "no-cache"})


@router.get("/api/projects/{slug}/composite.pdf")
def composite_pdf(slug: str, first: int = 1, last: int = 999):
    """Pages first..last as they stand - composites, no AI calls - each marked with its version and
    whether it is approved or being edited, after a page that sums them up."""
    pdf, name = _st(studio.composite_pdf, slug, first, last)
    return Response(pdf, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{name}.pdf"'})




class StudioSay(BaseModel):
    text: str = ""
    texts: dict[str, str] = {}      # the page editor's word fields, by item number
    delete: list[int] = []


class StudioSave(BaseModel):
    kind: str                   # material, research or rule
    name: str = ""
    text: str | None = None
    data: str | None = None     # an image, base64 or a data: URL


class StudioLock(BaseModel):
    name: str
    look: str | None = None     # words Sunburst draws the character from
    data: str | None = None     # or an image that is the lock as it is
    draw: bool = True           # words: draw them now, or only save them


class StudioLockAct(BaseModel):
    note: str = ""
    file: str = ""


class StudioRun(BaseModel):
    budget: float
    fresh: bool = False         # rewrite from the plan, rather than going on from where it stopped


class StudioName(BaseModel):
    name: str = ""


class StudioPages(BaseModel):
    pages: int | None = None


@router.get("/api/studio/books")
def studio_books():
    return {"books": studio.books()}


@router.get("/api/studio/{slug}")
def studio_state(slug: str):
    return _st(studio.state, slug)


@router.get("/api/studio/{slug}/chat")
def studio_chat(slug: str):
    return {"messages": _st(studio.chat_history, slug)}


@router.post("/api/studio/{slug}/chat")
def studio_say(slug: str, body: StudioSay):
    return _st(studio.say, slug, body.text)


@router.delete("/api/studio/{slug}/chat")
def studio_clear(slug: str):
    return _st(studio.clear_chat, slug)


@router.post("/api/studio/{slug}/save")
def studio_save(slug: str, body: StudioSave):
    if body.data:
        return _st(studio.save_image, slug, body.kind, body.name, body.data)
    return _st(studio.save_text, slug, body.kind, body.name, body.text)


@router.post("/api/studio/{slug}/locks")
def studio_save_lock(slug: str, body: StudioLock):
    return _st(studio.save_lock, slug, body.name, body.look, body.data, body.draw)


@router.post("/api/studio/{slug}/locks/{folder}/redraw")
def studio_redraw_lock(slug: str, folder: str, body: StudioLockAct):
    return _st(studio.redraw_lock, slug, folder, body.note)


@router.post("/api/studio/{slug}/locks/{folder}/keep")
def studio_keep_lock(slug: str, folder: str, body: StudioLockAct):
    return _st(studio.keep_lock, slug, folder, body.file)


@router.post("/api/studio/{slug}/locks/{folder}/discard")
def studio_discard_lock(slug: str, folder: str, body: StudioLockAct):
    return _st(studio.discard_lock, slug, folder, body.file)


@router.get("/api/studio/{slug}/file")
def studio_file(slug: str, path: str):
    return FileResponse(_st(studio.read_file, slug, path))


@router.delete("/api/studio/{slug}/file")
def studio_remove(slug: str, path: str):
    return _st(studio.remove_file, slug, path)


@router.put("/api/studio/{slug}/pages")
def studio_set_pages(slug: str, body: StudioPages):
    return _st(studio.set_pages, slug, body.pages)


@router.post("/api/studio/{slug}/run")
def studio_run(slug: str, body: StudioRun):
    return _st(studio.start_run, slug, body.budget, body.fresh)


@router.post("/api/studio/{slug}/stop")
def studio_stop(slug: str):
    return _st(studio.stop_run, slug)


@router.get("/api/studio/{slug}/page/{name}")
def studio_page_image(slug: str, name: str, kind: str = "lettered"):
    if kind not in ("art", "lettered", "lettered-model") or not re.fullmatch(r"p\d{2,3}\.png", name):
        raise HTTPException(404)
    p = render.folder(slug, studio.TAG, kind) / name
    if not p.is_file():
        raise HTTPException(404)
    return FileResponse(p, headers={"Cache-Control": "no-cache"})


@router.get("/api/studio/{slug}/pages.zip")
def studio_pages_zip(slug: str, first: int = 1, last: int = 999, name: str = "pages"):
    """Pages first..last as shown in the studio, for download: a chapter, or the whole book."""
    try:
        data = studio.pages_zip(slug, first, last)
    except ValueError as e:
        raise HTTPException(404, str(e))
    fn = re.sub(r"[^a-z0-9]+", "-", f"{slug}-{name}".lower()).strip("-") + ".zip"
    return Response(data, media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="{fn}"'})


@router.post("/api/studio/{slug}/versions")
def studio_save_version(slug: str, body: StudioName):
    return _st(studio.save_version, slug, body.name)


@router.get("/api/studio/{slug}/versions/{vid}/page/{n}")
def studio_version_page(slug: str, vid: str, n: int):
    return FileResponse(_st(studio.version_page, slug, vid, n))


@router.post("/api/studio/{slug}/versions/{vid}/restore")
def studio_restore_version(slug: str, vid: str):
    return _st(studio.restore_version, slug, vid)


class StudioWords(BaseModel):
    texts: dict[str, str] = {}
    delete: list[int] = []


@router.get("/api/studio/{slug}/pages/{n}")
def studio_page_state(slug: str, n: int):
    """One page for the editor: its words, its chat, whether a fix is drawing."""
    return _st(studio.page_state, slug, n)


@router.post("/api/studio/{slug}/pages/{n}/chat")
def studio_page_chat(slug: str, n: int, body: StudioSay):
    return _st(studio.page_say, slug, n, body.text, body.texts, body.delete)


@router.post("/api/studio/{slug}/pages/{n}/layout")
def studio_page_layout(slug: str, n: int):
    """Lay out a page that has a script but no layout yet."""
    return _st(studio.lay_out_page, slug, n)


class StudioLayoutMany(BaseModel):
    pages: list[int] | None = None
    chapter: str | None = None      # a name from chapters.json, in place of pages


@router.post("/api/studio/{slug}/layout")
def studio_layout_many(slug: str, body: StudioLayoutMany):
    """Lay out a chapter (or the pages named) at once: every page with a script and no layout."""
    return _st(studio.lay_out_pages, slug, body.pages, body.chapter)


@router.get("/api/studio/{slug}/layout")
def studio_layout_jobs(slug: str, first: int, last: int):
    """Each page's layout job, first..last."""
    return _st(studio.layout_jobs, slug, list(range(first, last + 1)))


# ---- chapter review: the chapter read as a whole, its problems as fixes to tick (app/chapter_review.py) ----

from .. import chapter_review  # noqa: E402


class ReviewApply(BaseModel):
    ids: list[str]


@router.post("/api/studio/{slug}/chapters/{name}/review")
def chapter_review_start(slug: str, name: str):
    """Review the chapter's drawn pages in the background (about $0.10 a page)."""
    return _st(chapter_review.review, slug, name)


@router.get("/api/studio/{slug}/chapters/{name}/review")
def chapter_review_report(slug: str, name: str):
    """The chapter's last review - facts, problems by page, fixes - and the job running on it."""
    return _st(chapter_review.report, slug, name)


@router.post("/api/studio/{slug}/chapters/{name}/review/apply")
def chapter_review_apply(slug: str, name: str, body: ReviewApply):
    """Run the ticked fixes, then review the fixed pages again. Nothing is approved."""
    return _st(chapter_review.apply, slug, name, body.ids)


@router.post("/api/studio/{slug}/pages/{n}/draw")
def studio_page_draw(slug: str, n: int):
    """Draw one laid-out page that isn't drawn yet."""
    return _st(studio.draw_page, slug, n)


class StudioFix(BaseModel):
    note: str = ""          # what changes in the art; empty letters the page again only
    letter_note: str = ""   # what changes in the lettering


@router.post("/api/studio/{slug}/pages/{n}/fix")
def studio_page_fix(slug: str, n: int, body: StudioFix):
    """Redraw a page from its layout as it is now (the art with a note, then the lettering), or with
    no note letter it again - for layout edits made outside the page editor. A copy is kept first."""
    return _st(studio.fix_from_layout, slug, n, body.note, body.letter_note)


@router.put("/api/studio/{slug}/pages/{n}/words")
def studio_page_words(slug: str, n: int, body: StudioWords):
    return _st(studio.save_words, slug, n, body.texts, body.delete)


