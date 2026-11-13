"""Riff, inside the room (app/riff.py)."""
from fastapi import APIRouter
from pydantic import BaseModel

from .. import projects, riff
from .bible import _sd

router = APIRouter()


# ---- riff: brainstorm the draft, take ideas in section by section (app/riff.py) -----------------

class RiffChat(BaseModel):
    messages: list[dict]


class RiffEdit(BaseModel):
    file: str
    section: str = ""
    change: str = ""
    new: bool = False
    hash: str = ""
    i: int = -1
    title: str = ""
    body: str = ""
    level: int = 3
    why: str = ""


@router.post("/api/projects/{slug}/story-desk/riff")
def riff_chat(slug: str, body: RiffChat, desk: str = projects.PRE):
    return _sd(riff.chat, slug, desk, body.messages)


@router.post("/api/projects/{slug}/story-desk/riff/propose")
def riff_propose(slug: str, body: RiffEdit, desk: str = projects.PRE):
    return _sd(riff.propose, slug, desk, body.file, body.section, body.change, body.new)


@router.post("/api/projects/{slug}/story-desk/riff/accept")
def riff_accept(slug: str, body: RiffEdit, desk: str = projects.PRE):
    return _sd(riff.accept, slug, desk, body.file, body.hash, body.i, body.title, body.body, body.new, body.level, body.why)


