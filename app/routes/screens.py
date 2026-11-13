"""The screens (docs/plans/world-builder.md, "Navigation"), the one status call, and the old
front doors, which now lead to them.

    /                        Worlds: a card per world, and New world
    /worlds/<w>              Overview: where it stands and the next thing to do (the easy desk)
    /worlds/<w>/bible        Bible: characters with their locks, places, props, world, story
    /worlds/<w>/comic        Comic: create, run, pages, versions (the Studio)
    /worlds/<w>/backstage    Backstage: the room's own desks, logs and checks
    /worlds/<w>/ai           AI Config
    /agents                  Agents: the pool, by tag and team
    /tools                   the installed tools (pages.py)

A world's page is served with window.WORLD set, so it knows its world from the path.
"""
import json
import mimetypes
import re

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse, RedirectResponse

from .. import bible, projects, worlds
from .common import STATIC, not_found

router = APIRouter()

SCREENS = {"": "easy.html", "bible": "bible.html", "comic": "studio.html", "backstage": "backstage.html", "ai": "ai.html"}


def _world_page(w, page):
    try:
        projects.campaign_dir(w)
    except FileNotFoundError:
        raise HTTPException(404, f"no world {w!r}") from None
    html = (STATIC / page).read_text()
    head = f"<script>window.WORLD = {json.dumps(w)};</script>"
    return HTMLResponse(html.replace("<head>", "<head>\n" + head, 1), headers={"Cache-Control": "no-cache"})


def _first_world():
    found = projects.list_projects()
    return found[0] if found else None


@router.get("/")
def worlds_page():
    return FileResponse(STATIC / "worlds.html")


@router.get("/worlds/{w}")
def world_overview(w: str):
    return _world_page(w, SCREENS[""])


@router.get("/worlds/{w}/{screen}")
def world_screen(w: str, screen: str):
    if screen not in SCREENS or not screen:
        raise HTTPException(404)
    return _world_page(w, SCREENS[screen])


@router.get("/agents")
def agents_page():
    return FileResponse(STATIC / "agents.html")


# ---- the old front doors: one way in now ---------------------------------------------------

def _to(w, screen=""):
    if not w:
        return RedirectResponse("/", 307)
    return RedirectResponse(f"/worlds/{w}" + (f"/{screen}" if screen else ""), 307)


@router.get("/quick")
def old_quick(p: str = ""):
    return _to(p or _first_world())


@router.get("/showrunner")
def old_showrunner(p: str = ""):
    return _to(p or _first_world())


@router.get("/easy")
def old_easy(p: str = ""):
    return _to(p)


@router.get("/studio")
def old_studio(b: str = "", m: str = ""):
    if not b:
        return RedirectResponse("/", 307)
    return RedirectResponse(f"/worlds/{b}/comic" + (f"?m={m}" if m else ""), 307)


@router.get("/ai")
def old_ai(p: str = ""):
    return _to(p, "ai")


# ---- the one status, and the bible ---------------------------------------------------------

@router.get("/api/worlds")
def worlds_list():
    return {"worlds": worlds.cards()}


@router.get("/api/worlds/{w}/status")
def world_status(w: str):
    """Where the world stands and what it cost: the numbers every screen shows."""
    return not_found(worlds.status, w)


@router.get("/api/worlds/{w}/bible")
def world_bible(w: str):
    not_found(projects.campaign_dir, w)
    return {"bible": bible.listing(w), "files": [n for n in ("world.md", "story.md", "facts.md", "characters.md")
                                                  if (projects.project_dir(w, projects.PRE) / n).is_file()]}


@router.get("/api/worlds/{w}/bible/{kind}/{name}")
def world_bible_file(w: str, kind: str, name: str):
    if kind not in bible.KINDS or not re.fullmatch(r"[a-z0-9_]+(_lock)?\.(md|png|jpg|jpeg|webp)", name):
        raise HTTPException(404)
    path = not_found(projects.project_dir, w, projects.PRE) / kind / name
    if not path.is_file():
        raise HTTPException(404)
    if path.suffix == ".md":
        return PlainTextResponse(path.read_text())
    return FileResponse(path, media_type=mimetypes.guess_type(path.name)[0])
