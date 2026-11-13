"""The story desk and the character locks (app/storydesk.py)."""
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from .. import phases, projects, room, storydesk
from .common import not_found

router = APIRouter()


# ---- the story desk (app/storydesk.py) -----------------------------------------------------------

def _sd(fn, *args, **kw):
    try:
        return not_found(fn, *args, **kw)
    except storydesk.ConflictError as e:
        raise HTTPException(409, str(e))
    except RuntimeError as e:
        raise HTTPException(502, str(e))


class SectionBody(BaseModel):
    hash: str
    title: str = ""
    body: str = ""
    after: int = -1
    level: int = 3
    direction: int = 0


@router.get("/api/projects/{slug}/story-desk")
def story_desk(slug: str, desk: str | None = None, file: str = "story.md"):
    """The desk the book is on (intake: pre-production; after: production), and one working file
    as sections (the outline, by default)."""
    phase = phases.state(slug)["phase"]
    desk = desk or projects.desk_for(phase)
    run = room.active_run(slug)
    return {"phase": phase, "running": bool(run), **_sd(storydesk.outline, slug, desk, file)}


@router.put("/api/projects/{slug}/story-desk/sections/{i}")
def story_section_update(slug: str, i: int, body: SectionBody, desk: str = projects.PRE, file: str = "story.md"):
    return _sd(storydesk.update_section, slug, desk, body.hash, i, body.title, body.body, file)


@router.post("/api/projects/{slug}/story-desk/sections")
def story_section_add(slug: str, body: SectionBody, desk: str = projects.PRE, file: str = "story.md"):
    return _sd(storydesk.add_section, slug, desk, body.hash, body.after, body.level, body.title, body.body, file)


@router.delete("/api/projects/{slug}/story-desk/sections/{i}")
def story_section_delete(slug: str, i: int, hash: str, desk: str = projects.PRE, file: str = "story.md"):
    return _sd(storydesk.delete_section, slug, desk, hash, i, file)


@router.post("/api/projects/{slug}/story-desk/sections/{i}/move")
def story_section_move(slug: str, i: int, body: SectionBody, desk: str = projects.PRE, file: str = "story.md"):
    return _sd(storydesk.move_section, slug, desk, body.hash, i, body.direction, file)


@router.get("/api/projects/{slug}/story-desk/structure/{framework}")
def story_structure(slug: str, framework: str, desk: str = projects.PRE):
    return _sd(storydesk.structure, slug, desk, framework)


@router.post("/api/projects/{slug}/story-desk/structure/{framework}")
def story_structure_check(slug: str, framework: str, desk: str = projects.PRE):
    return _sd(storydesk.check_structure, slug, desk, framework)


class LookBody(BaseModel):
    name: str
    hash: str = ""
    text: str = ""
    folder: str = ""
    note: str = ""
    file: str = ""


@router.get("/api/projects/{slug}/story-desk/locks")
def story_locks(slug: str, desk: str = projects.PRE):
    return _sd(storydesk.locks, slug, desk)


@router.put("/api/projects/{slug}/story-desk/locks/look")
def story_look_save(slug: str, body: LookBody, desk: str = projects.PRE):
    return _sd(storydesk.save_look, slug, desk, body.name, body.hash, body.text)


@router.post("/api/projects/{slug}/story-desk/locks/compare")
def story_lock_compare(slug: str, body: LookBody, desk: str = projects.PRE):
    return _sd(storydesk.compare, slug, desk, body.name, body.folder)


@router.post("/api/projects/{slug}/story-desk/locks/redraw")
def story_lock_redraw(slug: str, body: LookBody, desk: str = projects.PRE):
    return _sd(storydesk.redraw, slug, desk, body.name, body.note)


@router.post("/api/projects/{slug}/story-desk/locks/keep")
def story_lock_keep(slug: str, body: LookBody):
    return _sd(storydesk.keep, slug, body.folder, body.file)


@router.post("/api/projects/{slug}/story-desk/locks/discard")
def story_lock_discard(slug: str, body: LookBody):
    return _sd(storydesk.discard, slug, body.folder, body.file)


@router.get("/api/projects/{slug}/story-desk/locks/{folder}/{name}")
def story_lock_image(slug: str, folder: str, name: str):
    return FileResponse(_sd(storydesk.lock_file, slug, folder, name), headers={"Cache-Control": "no-cache"})


