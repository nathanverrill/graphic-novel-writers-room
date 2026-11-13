"""The easy desk (app/easy.py)."""
from fastapi import APIRouter
from fastapi.responses import FileResponse
from pydantic import BaseModel

from .common import STATIC, not_found

router = APIRouter()


# ---- the easy desk: one campaign, what it can do next, in plain words (app/easy.py) ----------

from .. import easy  # noqa: E402 - kept with its routes, so the desk can be taken out in one piece


@router.get("/easy")
def easy_page():
    """The easy desk: pick a campaign, see where it stands, and do the next thing - draw it, fix
    a page, change a character's look and redraw their pages, edit the words, download."""
    return FileResponse(STATIC / "easy.html")


class EasyDraw(BaseModel):
    pages: list[int] | None = None      # none = every page
    again: bool = False                 # draw pages already drawn again (a copy is kept first)


@router.get("/api/easy/{slug}")
def easy_status(slug: str):
    return not_found(easy.status, slug)


@router.post("/api/easy/{slug}/draw")
def easy_draw(slug: str, body: EasyDraw):
    return not_found(easy.draw, slug, body.pages, body.again)


@router.post("/api/easy/{slug}/restore/{page}")
def easy_restore(slug: str, page: int):
    return not_found(easy.restore, slug, page)


