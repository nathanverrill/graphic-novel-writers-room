"""The pages, the tool links and the proxies to Sheets and Art."""
import urllib.error
import urllib.request

import anyio
from fastapi import APIRouter, Request, Response
from fastapi.responses import FileResponse

from .. import objectstore
from ..config import AgentConfig, env
from .common import STATIC

router = APIRouter()


@router.get("/")
def landing():
    """The doors: pre-production, production, voices, sheets."""
    return FileResponse(STATIC / "landing.html")


@router.get("/quick")
def home():
    """One button, on a phone: start the book, watch it, see the lettered pages."""
    return FileResponse(STATIC / "home.html")


@router.get("/showrunner")
def showrunner():
    """The simplest desk: jot notes, run the whole book again, see the lettered pages.

    For a showrunner who never takes a gate - magic takes them all (?p= picks the
    campaign; without it, the first one)."""
    return FileResponse(STATIC / "showrunner.html")


@router.get("/api/tools")
def tool_urls():
    """Where the sprint tools are: TOOL_URLS="riff=https://...,easel=https://..." from the
    deployment; the page falls back to the local ports for any not named."""
    return dict(p.strip().split("=", 1) for p in env("TOOL_URLS").split(",") if "=" in p)


@router.get("/tools")
def tools():
    """The sprint tools: the eight standalone team apps whose exports feed a campaign's input/."""
    return FileResponse(STATIC / "tools.html")


# ---- sheets: its own container, reached through this port --------------------------------

SHEETS_URL = (env("SHEETS_URL") or "http://sheets:8001").rstrip("/")
ART_URL = (env("ART_URL") or "http://art:8002").rstrip("/")


@router.api_route("/sheets", methods=["GET"])
@router.api_route("/sheets/{path:path}", methods=["GET", "POST", "PUT", "DELETE"])
async def sheets_proxy(request: Request, path: str = ""):
    """Hand the request to the sheets container and hand its answer back, as is. The sheets
    page is told its prefix (PREFIX=/sheets in docker-compose.yml), so its links come back
    pointing here."""
    return await _proxy(request, SHEETS_URL, path, "sheets")


@router.api_route("/art", methods=["GET"])
@router.api_route("/art/{path:path}", methods=["GET", "POST", "PUT", "DELETE"])
async def art_proxy(request: Request, path: str = ""):
    """The Art Department's container (art/server.py): the style plate and reference sheets."""
    return await _proxy(request, ART_URL, path, "the art department")


async def _proxy(request, base, path, name):
    url = f"{base}/{path}" + (f"?{request.url.query}" if request.url.query else "")
    body = await request.body()
    headers = {k: v for k, v in request.headers.items() if k.lower() in ("content-type", "accept")}
    req = urllib.request.Request(url, data=body if body else None, headers=headers, method=request.method)

    def call():
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return r.status, dict(r.headers), r.read()
        except urllib.error.HTTPError as e:
            return e.code, dict(e.headers), e.read()
        except (urllib.error.URLError, OSError) as e:
            return 502, {"Content-Type": "text/plain"}, f"{name} is not running: {e}".encode()
    status, hdrs, data = await anyio.to_thread.run_sync(call)
    keep = {k: v for k, v in hdrs.items() if k.lower() in ("content-type", "content-disposition", "cache-control")}
    return Response(content=data, status_code=status, headers=keep)


@router.get("/preproduction")
def preproduction():
    """The pre-production desk: the material, the three working documents, and the gate.

    Intake stops for the showrunner between pass 3 and pass 4, and this is where that waiting
    happens - the open items, their options and where each one came from, what you answer,
    defer or say about the book. The one-button screen and the full room are untouched."""
    return FileResponse(STATIC / "preproduction.html")


@router.get("/story")
def story_page():
    """The story desk: the outline as cards, the outline against the hero's journey or the
    seven-point structure, and each character's visual lock beside its drawing - the book at a
    high level, before you press run."""
    return FileResponse(STATIC / "story.html")


@router.get("/voices")
def voices_page():
    """The dialog simulator: talk with a character in the world, and tune how they talk."""
    return FileResponse(STATIC / "voices.html")


@router.get("/evals")
def evals_page():
    """Check the checker: mark the art check's claims right or false alarms, one at a time."""
    return FileResponse(STATIC / "evals.html")


@router.get("/renders")
def renders_page():
    """The rendered book, page by page: each model's art and the art lettered, side by side."""
    return FileResponse(STATIC / "renders.html")


@router.get("/letter")
def letter_page():
    """The lettering desk: the page on the left, its text on the right. Move, add and edit
    balloons, captions, location headers and sound effects, then letter the rendered art."""
    return FileResponse(STATIC / "letter.html")


@router.get("/production")
def production():
    """The production room: what will happen, one button, the log, then the finished work.

    The room takes every gate itself (app/magic.py) and stops twice: at page 1, and at the
    end. The showrunner's part is notes, and stepping back if a note reaches further."""
    return FileResponse(STATIC / "production.html")


@router.get("/ai")
def ai_page():
    """A world's AI Config: endpoint, key, balance, default models (?p= picks the world)."""
    return FileResponse(STATIC / "ai.html")


@router.get("/room")
def index():
    """The whole room: every writer, every file, every round."""
    return FileResponse(STATIC / "index.html")


@router.get("/api/config")
def config():
    """The defaults, as an agent with no settings of its own would see them. No host or key: those are each
    world's (its AI Config)."""
    d = AgentConfig().resolve().public()
    d["storage"] = objectstore.describe()
    return d


