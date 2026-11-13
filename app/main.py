import base64
import dataclasses
import io
import json
import mimetypes
import re
import threading
import time
import zipfile
from contextlib import asynccontextmanager
from pathlib import Path

import urllib.error
import urllib.request

import anyio
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, PlainTextResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import aiconfig, intake, lettering, llm, magic, mcp, notes, objectstore, openitems, phases, projects, prompts, review, room, rules, search, thumbnails, usage, voices, keypages, render, storydesk, riff
from .config import AGENTS_DIR, AgentConfig, env
from .agents import IMAGE_TYPES, SHARED, assets, get_role, load_roles, load_tools

room_mcp = mcp.build()          # the same tools the agents call, for clients outside the room


def index_in_background(slug=None):
    """Keep the search index current without making anyone wait for it."""
    def work():
        try:
            search.index(slug)
        except Exception as e:      # search is optional; the room works without it
            print(f"search index skipped: {type(e).__name__}: {str(e)[:200]}")
    threading.Thread(target=work, daemon=True).start()


@asynccontextmanager
async def lifespan(_app):
    from . import health
    health.log_startup()     # the commit, every setting (keys masked), and any misconfiguration
    objectstore.start()      # no-op unless S3_ENDPOINT is set
    if projects.seed_example():               # an empty instance starts with the example world
        print("worlds: none yet, so the example world was copied in", flush=True)
    for slug in projects.list_projects():
        for rid in projects.close_stale_rounds(slug):
            print(f"{slug}: round {rid} was running when the app last stopped; marked interrupted", flush=True)
        if magic.close_stale(slug):
            print(f"{slug}: production was running when the app last stopped; marked failed, resumable", flush=True)
    from . import jobs, studio  # noqa: F401 - studio's job tables load on import
    for job in jobs.close_interrupted():
        print(f"{job}: was running when the app last stopped; marked failed", flush=True)
    index_in_background()
    threading.Thread(target=search.watch, args=(0.5, lambda msg: print(f"search: {msg}")),
                     daemon=True).start()   # a file changes, its passages are reindexed
    async with room_mcp.session_manager.run():
        yield
    objectstore.shutdown()


app = FastAPI(title="Graphic Novel Writers' Room", lifespan=lifespan)
STATIC = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.middleware("http")
async def revalidate_pages(request: Request, call_next):
    """Pages and their scripts are checked with the server on every load (a 304 when unchanged),
    so a deploy shows up without a hard refresh. Images and downloads keep their own caching."""
    response = await call_next(request)
    path = request.url.path
    if "cache-control" not in response.headers and (
            path.endswith((".js", ".css", ".html")) or "text/html" in response.headers.get("content-type", "")):
        response.headers["Cache-Control"] = "no-cache"
    return response
app.mount("/mcp", room_mcp.streamable_http_app(streamable_http_path="/"))   # POST http://host/mcp


@app.get("/healthz")
def healthz():
    """For the container healthcheck: the process answers. 200 always; the body says what's wrong."""
    from . import health
    return health.report()


def not_found(fn, *args, **kw):
    try:
        return fn(*args, **kw)
    except (FileNotFoundError, KeyError) as e:
        raise HTTPException(404, f"not found: {e}")
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/")
def landing():
    """The doors: pre-production, production, voices, sheets."""
    return FileResponse(STATIC / "landing.html")


@app.get("/quick")
def home():
    """One button, on a phone: start the book, watch it, see the lettered pages."""
    return FileResponse(STATIC / "home.html")


@app.get("/showrunner")
def showrunner():
    """The simplest desk: jot notes, run the whole book again, see the lettered pages.

    For a showrunner who never takes a gate - magic takes them all (?p= picks the
    campaign; without it, the first one)."""
    return FileResponse(STATIC / "showrunner.html")


@app.get("/api/tools")
def tool_urls():
    """Where the sprint tools are: TOOL_URLS="riff=https://...,easel=https://..." from the
    deployment; the page falls back to the local ports for any not named."""
    return dict(p.strip().split("=", 1) for p in env("TOOL_URLS").split(",") if "=" in p)


@app.get("/tools")
def tools():
    """The sprint tools: the eight standalone team apps whose exports feed a campaign's input/."""
    return FileResponse(STATIC / "tools.html")


# ---- sheets: its own container, reached through this port --------------------------------

SHEETS_URL = (env("SHEETS_URL") or "http://sheets:8001").rstrip("/")
ART_URL = (env("ART_URL") or "http://art:8002").rstrip("/")


@app.api_route("/sheets", methods=["GET"])
@app.api_route("/sheets/{path:path}", methods=["GET", "POST", "PUT", "DELETE"])
async def sheets_proxy(request: Request, path: str = ""):
    """Hand the request to the sheets container and hand its answer back, as is. The sheets
    page is told its prefix (PREFIX=/sheets in docker-compose.yml), so its links come back
    pointing here."""
    return await _proxy(request, SHEETS_URL, path, "sheets")


@app.api_route("/art", methods=["GET"])
@app.api_route("/art/{path:path}", methods=["GET", "POST", "PUT", "DELETE"])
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


@app.get("/preproduction")
def preproduction():
    """The pre-production desk: the material, the three working documents, and the gate.

    Intake stops for the showrunner between pass 3 and pass 4, and this is where that waiting
    happens - the open items, their options and where each one came from, what you answer,
    defer or say about the book. The one-button screen and the full room are untouched."""
    return FileResponse(STATIC / "preproduction.html")


@app.get("/story")
def story_page():
    """The story desk: the outline as cards, the outline against the hero's journey or the
    seven-point structure, and each character's visual lock beside its drawing - the book at a
    high level, before you press run."""
    return FileResponse(STATIC / "story.html")


@app.get("/voices")
def voices_page():
    """The dialog simulator: talk with a character in the world, and tune how they talk."""
    return FileResponse(STATIC / "voices.html")


@app.get("/evals")
def evals_page():
    """Check the checker: mark the art check's claims right or false alarms, one at a time."""
    return FileResponse(STATIC / "evals.html")


@app.get("/renders")
def renders_page():
    """The rendered book, page by page: each model's art and the art lettered, side by side."""
    return FileResponse(STATIC / "renders.html")


@app.get("/letter")
def letter_page():
    """The lettering desk: the page on the left, its text on the right. Move, add and edit
    balloons, captions, location headers and sound effects, then letter the rendered art."""
    return FileResponse(STATIC / "letter.html")


@app.get("/production")
def production():
    """The production room: what will happen, one button, the log, then the finished work.

    The room takes every gate itself (app/magic.py) and stops twice: at page 1, and at the
    end. The showrunner's part is notes, and stepping back if a note reaches further."""
    return FileResponse(STATIC / "production.html")


@app.get("/ai")
def ai_page():
    """A world's AI Config: endpoint, key, balance, default models (?p= picks the world)."""
    return FileResponse(STATIC / "ai.html")


@app.get("/room")
def index():
    """The whole room: every writer, every file, every round."""
    return FileResponse(STATIC / "index.html")


@app.get("/api/config")
def config():
    """The defaults, as a role with no agent.json would see them. No host or key: those are each
    world's (its AI Config)."""
    d = AgentConfig().resolve().public()
    d["storage"] = objectstore.describe()
    return d


# ---- each world's AI Config (app/aiconfig.py) -------------------------------------------------

class AIConfigChange(BaseModel):
    endpoint: str | None = None
    key: str | None = None
    models: dict | None = None


def _world(slug):
    not_found(projects.project_dir, slug)
    return slug


def _ai(slug):
    d = aiconfig.public(_world(slug))
    d["spent"] = round(usage.report(usage.read_ledger(slug))["total"].get("cost_usd") or 0, 2)
    return d


@app.get("/api/projects/{slug}/ai")
def ai_config(slug: str):
    """The world's endpoint, key status (its last 4 characters only), default models and spend."""
    return _ai(slug)


@app.put("/api/projects/{slug}/ai")
def save_ai_config(slug: str, body: AIConfigChange):
    """A new endpoint clears the key; a new key is tested before it is kept."""
    try:
        aiconfig.save(_world(slug), body.endpoint, body.key, body.models)
    except aiconfig.AIConfigError as e:
        raise HTTPException(400, str(e))
    return _ai(slug)


@app.post("/api/projects/{slug}/ai/test")
def test_ai_config(slug: str):
    aiconfig.test(_world(slug))
    return _ai(slug)


@app.delete("/api/projects/{slug}/ai/key")
def clear_ai_key(slug: str):
    aiconfig.clear_key(_world(slug))
    return _ai(slug)


@app.get("/api/projects/{slug}/ai/balance")
def ai_balance(slug: str):
    """What's left on the key, where the endpoint reports it (OpenRouter); null elsewhere."""
    return {"balance": aiconfig.balance(_world(slug))}


@app.get("/api/projects/{slug}/ai/models")
def ai_models(slug: str):
    """The models the world's endpoint offers, for the pickers."""
    a = aiconfig.access(_world(slug))
    if not a:
        raise HTTPException(400, llm.NO_KEY)
    cfg = AgentConfig().resolve()
    cfg = dataclasses.replace(cfg, base_url=a.base, api_key=a.key)
    try:
        return {"models": llm.list_models(cfg), "base_url": a.base}
    except llm.LLMError as e:
        aiconfig.noticed(a, e.status)
        raise HTTPException(400, f"couldn't list models from {a.base}: {str(e)[:300]}")


# ---- agents -----------------------------------------------------------------

@app.get("/api/agents")
def roles():
    return {"roles": [r.to_dict() for r in load_roles()], "shared": assets(SHARED),
            "phases": phases.load(), "tools": sorted(load_tools())}


def _role_folder(role_id):
    if role_id != SHARED and role_id not in {r.shares for r in load_roles()}:
        not_found(get_role, role_id)
    return AGENTS_DIR / role_id


@app.get("/api/agents/{role_id}/guides/{name}", response_class=PlainTextResponse)
def role_guide(role_id: str, name: str):
    if name not in assets(role_id)["guides"]:
        raise HTTPException(404)
    return (_role_folder(role_id) / name).read_text()


@app.get("/api/agents/{role_id}/images/{name}")
def role_image(role_id: str, name: str):
    if name not in assets(role_id)["images"]:
        raise HTTPException(404)
    path = _role_folder(role_id) / "images" / name
    return FileResponse(path, media_type=IMAGE_TYPES.get(path.suffix.lower()) or mimetypes.guess_type(path)[0])


class SettingsChange(BaseModel):
    changes: dict


class ApplyProvider(BaseModel):
    roles: list[str]


@app.put("/api/agents/{role_id}/settings")
def save_role_settings(role_id: str, body: SettingsChange):
    role = not_found(get_role, role_id)
    return not_found(role.save_settings, body.changes)


@app.get("/api/agents/{role_id}/models")
def role_models(role_id: str, p: str, image: bool = False):
    """The models this role could use in world p: its endpoint's list."""
    role = not_found(get_role, role_id)
    cfg = not_found(role.config, _world(p))
    if not cfg.api_key:
        raise HTTPException(400, llm.NO_KEY)
    try:
        return {"models": llm.list_models(cfg), "base_url": cfg.base_url}
    except llm.LLMError as e:
        raise HTTPException(400, f"couldn't list models from {cfg.base_url}: {str(e)[:300]}")


@app.post("/api/agents/{role_id}/test")
def test_role(role_id: str, p: str):
    """One tiny chat request with the role's settings in world p (not logged to any project)."""
    role = not_found(get_role, role_id)
    cfg = dataclasses.replace(not_found(role.config, _world(p)), max_tokens=64, extra={})
    start = time.time()
    try:
        reply = llm.chat(cfg, [{"role": "user", "content": "Reply with the single word OK."}])
    except llm.LLMError as e:
        return {"ok": False, "error": str(e)[:400], "base_url": cfg.base_url, "model": cfg.model}
    return {"ok": True, "reply": llm.text_of(reply)[:200], "ms": round((time.time() - start) * 1000),
            "base_url": cfg.base_url, "model": cfg.model}


@app.post("/api/agents/{role_id}/apply-provider")
def apply_provider(role_id: str, body: ApplyProvider):
    """Copy this role's model and tier to other roles (the host and key are the world's)."""
    source = not_found(get_role, role_id)
    raw = source.raw_config()
    changes = {k: raw.get(k) for k in ("model", "tier")}
    done = []
    for rid in body.roles:
        if rid == role_id:
            continue
        not_found(get_role, rid).save_settings(changes)
        done.append(rid)
    return {"updated": done}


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


@app.get("/api/projects")
def list_projects():
    return {"projects": projects.list_projects()}


@app.post("/api/projects")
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


@app.get("/api/projects/{slug}")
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


@app.post("/api/projects/{slug}/export")
def export_project(slug: str):
    pages, book = prompts.build(slug)
    return {"folder": not_found(projects.export_output, slug, pages, book, "working-copy",
                                review.text_layers(slug))}


@app.get("/api/projects/{slug}/images/{name}")
def get_image(slug: str, name: str):
    return FileResponse(not_found(projects.image_path, slug, name))


@app.get("/api/projects/{slug}/artifacts/{name}", response_class=PlainTextResponse)
def get_artifact(slug: str, name: str, desk: str = projects.PROD):
    content = not_found(projects.read_artifact, slug, name, desk=_desk(desk))
    if content is None:
        raise HTTPException(404)
    return content


@app.put("/api/projects/{slug}/artifacts/{name}")
def put_artifact(slug: str, name: str, body: ArtifactBody, desk: str = projects.PROD):
    not_found(projects.write_artifact, slug, name, body.content, desk=_desk(desk))
    if name == "layouts.md":  # hand edits to layouts redraw the preview too
        md, _, feedback = thumbnails.render_layouts(body.content, projects.read_artifact(slug, "thumbnails.md"))
        projects.write_artifact(slug, "thumbnails.md", md)
        return {"ok": True, "thumbnail_issues": feedback}
    return {"ok": True}


PREVIEW_FILES = {"layout": "thumbnails.md"}     # the page sketch, drawn in code from layouts.md


@app.get("/api/projects/{slug}/prompts")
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


@app.get("/api/projects/{slug}/keypages")
def keypages_list(slug: str):
    """The key pages: which book page each is, its locked words, whether it has art."""
    not_found(projects.project_dir, slug)
    return {"pages": [{"chapter": k["chapter"], "page": k["page"], "book": k["book"], "title": k["title"],
                       "lines": [f"{w + ': ' if w else ''}{t}" for w, t in k["lines"]],
                       "art": k["art"].name if k["art"] else None} for k in keypages.pages(slug)]}


@app.get("/api/projects/{slug}/keypages/{name}")
def keypage_file(slug: str, name: str):
    if not keypages.NAME_RE.match(name):
        raise HTTPException(404, "not a key page")
    path = keypages.folder(slug) / name
    if not path.is_file():
        raise HTTPException(404, "not found")
    return FileResponse(path)


@app.get("/api/projects/{slug}/packet.zip")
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


@app.post("/api/projects/{slug}/lettering/{page}/lettered")
def put_lettered_page(slug: str, page: int, body: LetteredPage):
    """The finished page: art with the lettering flattened onto it, as the browser drew it."""
    head, _, b64 = body.data_url.partition(",")
    if not b64 or "image/png" not in head:
        raise HTTPException(400, "expected a PNG data URL")
    path = not_found(projects.save_lettered_page, slug, page, base64.b64decode(b64))
    return {"lettered": path}


@app.get("/api/projects/{slug}/previews")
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


@app.put("/api/projects/{slug}/previews/{method}/{page}")
def edit_preview(slug: str, method: str, page: int, body: PreviewEdit):
    """Save a hand-edited page. It is kept when previews are regenerated."""
    name, md = _preview_file(slug, method)
    grid, _ = thumbnails.text_to_grid(body.art.replace(FENCE, "'" * 3), thumbnails.geometry())
    art = "\n".join("".join(r) for r in grid)
    invert = None if body.invert is None else thumbnails.mask_text(thumbnails.text_to_mask(body.invert, thumbnails.geometry()))
    new = not_found(thumbnails.replace_page, md, page, art, True, invert)
    projects.write_artifact(slug, name, new)
    return {"ok": True}


@app.delete("/api/projects/{slug}/previews/{method}/{page}")
def revert_preview(slug: str, method: str, page: int):
    """Drop the hand-edited mark. The layout render redraws at once; the others on their next run."""
    name, md = _preview_file(slug, method)
    new = not_found(thumbnails.replace_page, md, page, None, False)
    if method == "layout":
        layouts = projects.read_artifact(slug, "layouts.md") or ""
        new, _, _ = thumbnails.render_layouts(layouts, new)
    projects.write_artifact(slug, name, new)
    return {"ok": True}


@app.get("/api/projects/{slug}/library/{name:path}", response_class=PlainTextResponse)
def get_reference(slug: str, name: str):
    content = not_found(projects.read_reference, slug, name)
    if content is None:
        raise HTTPException(404)
    return content


# ---- versions --------------------------------------------------------------

@app.get("/api/projects/{slug}/versions/{version}")
def get_version(slug: str, version: str, desk: str = projects.PROD):
    meta = not_found(projects.version_meta, slug, version, _desk(desk))
    return {**meta, "artifacts": projects.list_artifacts(slug, version, desk),
            "image_files": projects.list_images(slug, version),
            "reference_files": projects.list_references(slug, version)}


@app.get("/api/projects/{slug}/versions/{version}/library/{name:path}", response_class=PlainTextResponse)
def get_version_reference(slug: str, version: str, name: str):
    content = not_found(projects.read_reference, slug, name, version)
    if content is None:
        raise HTTPException(404)
    return content


def _calls_dir(slug, version):
    return not_found(projects._folder, slug, version) / "calls"


@app.get("/api/projects/{slug}/versions/{version}/calls")
def list_calls(slug: str, version: str):
    path = not_found(projects.round_path, slug, version, "calls.jsonl")
    rows = [json.loads(l) for l in path.read_text().splitlines() if l] if path.exists() else []
    return {"calls": rows, "report": usage.report(rows)}


@app.get("/api/projects/{slug}/versions/{version}/calls/{name}")
def get_call(slug: str, version: str, name: str):
    if not re.fullmatch(r"[a-z0-9-]+-call-\d{4}-[a-z0-9-]+\.json", name):
        raise HTTPException(400)
    path = _calls_dir(slug, version) / name
    if not path.exists():
        raise HTTPException(404)
    return FileResponse(path, media_type="application/json")


@app.get("/api/projects/{slug}/versions/{version}/calls/blobs/{name}")
def get_call_blob(slug: str, version: str, name: str):
    if not re.fullmatch(r"[0-9a-f]{20}\.(png|jpg|webp|gif|bin)", name):
        raise HTTPException(400)
    path = _calls_dir(slug, version) / "blobs" / name
    if not path.exists():
        raise HTTPException(404)
    return FileResponse(path)



@app.get("/api/projects/{slug}/versions/{version}/artifacts/{name}", response_class=PlainTextResponse)
def get_version_artifact(slug: str, version: str, name: str, desk: str = projects.PROD):
    content = not_found(projects.read_artifact, slug, name, version, _desk(desk))
    if content is None:
        raise HTTPException(404)
    return content


@app.get("/api/projects/{slug}/versions/{version}/images/{name}")
def get_version_image(slug: str, version: str, name: str):
    return FileResponse(not_found(projects.image_path, slug, name, version))


@app.get("/api/projects/{slug}/versions/{version}/events")
def get_version_events(slug: str, version: str, desk: str = projects.PROD):
    return {"events": not_found(projects.version_events, slug, version, _desk(desk))}


@app.post("/api/projects/{slug}/versions/{version}/restore")
def restore_version(slug: str, version: str):
    if room.active_run(slug):
        raise HTTPException(409, "wait for the current run to finish")
    not_found(projects.restore_version, slug, version)
    return {"ok": True}


@app.get("/api/projects/{slug}/versions/{version}/files")
def list_round_files(slug: str, version: str):
    folder = not_found(projects._folder, slug, version)
    return {"files": sorted(p.name for p in folder.iterdir() if p.is_file())}


@app.get("/api/projects/{slug}/versions/{version}/files/{name}", response_class=PlainTextResponse)
def get_round_file(slug: str, version: str, name: str):
    pre = projects.prefix(slug, version)
    if not name.startswith(pre):
        raise HTTPException(404)
    content = not_found(projects.read_round_file, slug, version, name[len(pre):])
    if content is None:
        raise HTTPException(404)
    return content


@app.get("/api/projects/{slug}/pages/{page}")
def get_page_view(slug: str, page: int, version: str | None = None):
    """The page as the screen shows it: the panel map, and each panel's description and dialog."""
    spec = lettering.page_spec(slug, page, version)
    if not spec:
        raise HTTPException(404, f"no layout for page {page}")
    return {**prompts.page_view(spec), "kept": review.kept(slug).get(page)}


@app.post("/api/projects/{slug}/pages/{page}/keep")
def keep_page(slug: str, page: int):
    """Keep the page as it stands — the room leaves it alone from here, mid-round included."""
    try:
        return {"kept": not_found(review.keep_page, slug, page, "kept by the showrunner")["round"]}
    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.delete("/api/projects/{slug}/pages/{page}/keep")
def release_page(slug: str, page: int):
    not_found(review.release_page, slug, page)
    return {"kept": None}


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


@app.get("/api/projects/{slug}/lettering/{page}")
def get_lettering(slug: str, page: int, version: str | None = None):
    return _lettering(slug, page, version)


def _proof_changed(slug, page):
    """A proof edit: the page's overlay and the candidate script follow it, off the request."""
    from . import studio
    threading.Thread(target=lambda: _quiet(studio._proof_refresh, slug, page), daemon=True).start()


def _quiet(fn, *args):
    try:
        fn(*args)
    except Exception:      # noqa: BLE001 - the proof shows the edit already; the files catch up next time
        pass


@app.put("/api/projects/{slug}/lettering/{page}")
def put_lettering(slug: str, page: int, edit: LetteringEdit):
    try:
        lettering.set_items(slug, page, edit.changes)
    except ValueError as e:
        raise HTTPException(400, str(e))
    _proof_changed(slug, page)
    return _lettering(slug, page)


@app.delete("/api/projects/{slug}/lettering/{page}/items/{index}")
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


@app.post("/api/projects/{slug}/lettering/{page}/items")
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


@app.post("/api/projects/{slug}/render/{tag}/letter")
def letter_rendered(slug: str, tag: str, body: LetterPages):
    """The second step after rendering: composite the current text layer over the drawn art."""
    not_found(projects.project_dir, slug)
    if tag not in render.MODELS:
        raise HTTPException(404, "no such model")
    results = render.letter_pages(slug, tag, body.pages)
    ok = sorted(n for n, r in results.items() if r == "ok")
    return {"lettered": ok, "skipped": {n: r for n, r in results.items() if r != "ok"}}


@app.post("/api/projects/{slug}/render/{tag}/adopt")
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


@app.post("/api/projects/{slug}/lettering/{page}/art")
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


# ---- standing rules: what the room must always or never do ---------------------

class NewRule(BaseModel):
    text: str
    kind: str = "always"


@app.get("/api/projects/{slug}/rules")
def get_rules(slug: str):
    return {"rules": not_found(rules.all, slug)}


@app.post("/api/projects/{slug}/rules")
def add_rule(slug: str, body: NewRule):
    try:
        return {"rules": rules.add(slug, body.text, body.kind)}
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.delete("/api/projects/{slug}/rules/{rule_id}")
def drop_rule(slug: str, rule_id: int):
    return {"rules": not_found(rules.drop, slug, rule_id)}


# ---- showrunner notes ----------------------------------------------------------

class Note(BaseModel):
    text: str
    page: int | None = None


@app.get("/api/projects/{slug}/notes")
def get_notes(slug: str):
    return {"pending": notes.pending(slug), "all": notes._all(slug)}


@app.post("/api/projects/{slug}/notes")
def add_note(slug: str, note: Note):
    try:
        return notes.add(slug, note.text, note.page)
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.delete("/api/projects/{slug}/notes/{note_id}")
def drop_note(slug: str, note_id: int):
    notes.drop(slug, note_id)
    return {"ok": True}


@app.post("/api/projects/{slug}/notes/synthesize")
def synthesize_notes(slug: str):
    """One model call that turns the jotted notes into organized feedback."""
    try:
        return notes.synthesize(slug)
    except (ValueError, llm.LLMError) as e:
        raise HTTPException(400, str(e))


# ---- writing rounds and review -------------------------------------------------

class RoundSettings(BaseModel):
    pages: int | None = None
    chapter: int | None = None
    lettering: str | None = None   # "art" (the model letters it) or "layer" (we do)
    max_passes: int | None = None
    auto_rounds: int | None = None  # keep going without a review for this many more rounds
    execution_rounds: int | None = None   # production: rounds of pages before the book is taken as is
    cold_read_rounds: int | None = None   # production: cold reads of the script before it is taken as is
    analysis_rounds: int | None = None    # production: analyses of the script before it is taken as is
    issue_pages: int | None = None   # pages an issue, for a script without "## Issue" headings
    models: dict[str, str | dict] | None = None  # {role id: model or {model, thinking_budget, max_tokens, ...}}: over agent.json
    references: list[str] | None = None   # library files to use; ["*"] = all
    use_references_during_synthesis: bool | None = None   # let intake's pass 1 read references/
    draft_mode: str | None = None   # "improve" or "edit": how production treats the showrunner's draft
    expand_pages: int | None = None  # edit mode: pages the edited drafts grow by
    proof_page: int | None = None    # the book page a proof lays out
    max_panels: int | None = None    # drawability: panels a page
    max_characters: int | None = None  # drawability: named characters a panel


class RoundRequest(BaseModel):
    note: str | None = None
    phase: str | None = None   # run this phase rather than the one the book is in (the desk: intake)
    mode: str | None = None    # intake only: "synthesis" or "revision"; default is chosen


class PageReview(BaseModel):
    kept: bool | None = None       # the page is done and locked; everything else is feedback
    comment: str | None = None
    art: str | None = None
    invert: str | None = None


class Submit(BaseModel):
    action: str
    comment: str | None = None


def _idle(slug):
    if room.active_run(slug):
        raise HTTPException(409, "the room is working — wait for the round to finish")


@app.put("/api/projects/{slug}/settings")
def update_settings(slug: str, body: RoundSettings):
    not_found(projects.project_dir, slug)
    if body.max_passes is not None and not 0 <= body.max_passes <= 10:
        raise HTTPException(400, "max_passes must be 0-10")
    if body.auto_rounds is not None and not 0 <= body.auto_rounds <= 20:
        raise HTTPException(400, "auto_rounds must be 0-20")
    if body.execution_rounds is not None and not 1 <= body.execution_rounds <= 10:
        raise HTTPException(400, "execution_rounds must be 1-10")
    if body.cold_read_rounds is not None and not 1 <= body.cold_read_rounds <= 5:
        raise HTTPException(400, "cold_read_rounds must be 1-5")
    if body.analysis_rounds is not None and not 1 <= body.analysis_rounds <= 5:
        raise HTTPException(400, "analysis_rounds must be 1-5")
    if body.proof_page is not None and not 1 <= body.proof_page <= 500:
        raise HTTPException(400, "proof_page must be 1-500")
    if body.expand_pages is not None and not 0 <= body.expand_pages <= 200:
        raise HTTPException(400, "expand_pages must be 0-200")
    if body.max_panels is not None and not 1 <= body.max_panels <= 9:
        raise HTTPException(400, "max_panels must be 1-9")
    if body.max_characters is not None and not 1 <= body.max_characters <= 8:
        raise HTTPException(400, "max_characters must be 1-8")
    if body.draft_mode not in (None, "improve", "edit"):
        raise HTTPException(400, "draft_mode must be improve or edit")
    if body.references not in (None, ["*"]):
        known = {f["name"] for f in projects.library(slug)}
        unknown = [r for r in body.references if r not in known]
        if unknown:
            raise HTTPException(400, f"not in the library: {', '.join(unknown)}")
    return review.save_settings(slug, **body.model_dump())


@app.post("/api/projects/{slug}/rounds")
def start_round(slug: str, body: RoundRequest):
    not_found(projects.project_dir, slug)
    if body.mode is not None and body.mode not in (intake.SYNTHESIS, intake.REVISION, "integration"):
        raise HTTPException(400, f"mode must be {intake.SYNTHESIS!r} or {intake.REVISION!r}")
    try:
        run = room.start_round(slug, (body.note or "").strip() or None, body.mode, body.phase)
    except RuntimeError as e:
        raise HTTPException(409, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"run_id": run.id, "version": run.version.id, "kind": run.plan["kind"]}


# ---- phases: where the book is, and the gate out of each one ----------------

class PhaseMove(BaseModel):
    action: str                    # "approve", "approve_preproduction", "pick" (with writer) or "go" (with phase)
    writer: str | None = None
    phase: str | None = None
    confirm: str | None = None     # approve_preproduction: the word typed to confirm


@app.post("/api/projects/{slug}/phase")
def move_phase(slug: str, body: PhaseMove):
    not_found(projects.project_dir, slug)
    _idle(slug)
    try:
        if body.action == "approve":
            return phases.approve(slug)
        if body.action == "approve_preproduction":
            return phases.approve_preproduction(slug, body.confirm)
        if body.action == "pick":
            return phases.pick(slug, body.writer)
        if body.action == "go":
            return phases.go_to(slug, body.phase)
    except ValueError as e:
        raise HTTPException(400, str(e))
    raise HTTPException(400, "action must be approve, approve_preproduction, pick or go")


# ---- open items: what intake could not settle, and your answers ---------------

class OpenItemAnswer(BaseModel):
    answer: str | None = None      # your answer; empty takes it back and leaves the item open
    feedback: str | None = None    # a note about this item that is not an answer to it
    defer: str | None = None       # leave it open on purpose; the text is why


class Feedback(BaseModel):
    feedback: str | None = None    # about the book, not about one item; empty clears it


@app.get("/api/projects/{slug}/open-items")
def open_items(slug: str):
    not_found(projects.project_dir, slug)
    return {**openitems.state(slug), "readiness": phases.readiness(slug)}


@app.post("/api/projects/{slug}/open-items/{n}")
def answer_open_item(slug: str, n: int, body: OpenItemAnswer):
    """Answer item n, leave a note about it, defer it — or any combination."""
    not_found(projects.project_dir, slug)
    try:
        state = openitems.state(slug)
        for field, value in (("feedback", body.feedback), ("defer", body.defer)):
            if value is not None:
                state = openitems.note_on(slug, n, field, value)
        if body.answer is not None:
            state = openitems.answer(slug, n, body.answer)
        return state
    except ValueError as e:
        raise HTTPException(404, str(e))


@app.post("/api/projects/{slug}/open-items-feedback")
def open_items_feedback(slug: str, body: Feedback):
    """The showrunner's general note about the book: a rule for the next integration."""
    not_found(projects.project_dir, slug)
    return openitems.set_feedback(slug, body.feedback)


@app.get("/api/projects/{slug}/review")
def review_state(slug: str):
    not_found(projects.project_dir, slug)
    st = review.state(slug)
    if room.active_run(slug):
        st["open"] = False
    return st


@app.put("/api/projects/{slug}/review/pages/{page}")
def review_page(slug: str, page: int, body: PageReview):
    _idle(slug)
    return not_found(review.save_page, slug, page, body.kept, body.comment, body.art, body.invert)


@app.put("/api/projects/{slug}/review/comment")
def review_comment(slug: str, body: Submit):
    not_found(review.save_comment, slug, body.comment or "")
    return {"ok": True}


@app.post("/api/projects/{slug}/review/submit")
def review_submit(slug: str, body: Submit):
    _idle(slug)
    rid = not_found(review.submit, slug, body.action, body.comment)
    out = {"round": rid}
    if body.action == "send":
        run = room.start_round(slug)
        out.update(run_id=run.id, version=run.version.id)
    return out


# ---- search: hybrid over everything the room can read -----------------------

@app.get("/api/search")
def search_room(q: str, scope: str | None = None, kind: str | None = None,
                mode: str = "hybrid", limit: int = 10):
    try:
        return {"hits": search.search(q, limit=min(limit, 50), scope=scope, kind=kind, mode=mode)}
    except Exception as e:
        raise HTTPException(503, f"search unavailable: {type(e).__name__}: {str(e)[:200]}")


@app.get("/api/search/health")
def search_health():
    return search.health()


@app.post("/api/search/index")
def search_index(project: str | None = None):
    try:
        return search.index(project)
    except Exception as e:
        raise HTTPException(503, f"indexing failed: {type(e).__name__}: {str(e)[:200]}")


# ---- costs -----------------------------------------------------------------

@app.get("/api/usage")
def usage_report(project: str | None = None, version: str | None = None):
    """Cost and tokens from logs/usage.jsonl, grouped by role, model and kind."""
    rows = usage.read_ledger(project, version)
    return {"report": usage.report(rows), "pricing_models": sorted(usage.pricing())}


# ---- runs ------------------------------------------------------------------

@app.post("/api/projects/{slug}/runs")
def start_run(slug: str, body: RunRequest):
    not_found(projects.project_dir, slug)
    try:
        run = room.start(slug, body.roles, (body.note or "").strip() or None)
    except RuntimeError as e:
        raise HTTPException(409, str(e))
    except KeyError as e:
        raise HTTPException(400, f"unknown role: {e}")
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"run_id": run.id, "version": run.version.id}


def _get_run(run_id):
    run = room.RUNS.get(run_id)
    if not run:
        raise HTTPException(404, "no such run")
    return run


# ---- production, run all the way ------------------------------------------------

class MagicStart(BaseModel):
    step: str = "development"    # where to (re-)enter the chain
    until: str = "layouts"       # where to stop: page1, coldread, analysis, layouts (the default) or final
    note: str | None = None      # carried into the first round


@app.get("/api/projects/{slug}/magic")
def magic_state(slug: str):
    not_found(projects.project_dir, slug)
    return {**magic.state(slug), "plan": magic.plan(slug), "pages": review.settings(slug)["pages"],
            "drafts": magic.drafts(slug),
            "proof": {"page": review.proof_page(slug), "chapters": magic.chapter_pages(slug)}}


@app.post("/api/projects/{slug}/magic")
def magic_start(slug: str, body: MagicStart):
    not_found(projects.project_dir, slug)
    try:
        return magic.start(slug, body.step, (body.note or "").strip() or None, body.until)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except RuntimeError as e:
        raise HTTPException(409, str(e))


@app.post("/api/projects/{slug}/magic/stop")
def magic_stop(slug: str):
    not_found(projects.project_dir, slug)
    return magic.stop(slug)


@app.post("/api/runs/{run_id}/stop")
def stop_run(run_id: str):
    run = _get_run(run_id)
    run.stop_requested = True
    with run.cond:                 # a paused run is waiting: wake it so it can stop
        run.cond.notify_all()
    return {"ok": True}


@app.post("/api/runs/{run_id}/pause")
def pause_run(run_id: str):
    """Hold the round as soon as the agent at work finishes — not mid-task."""
    run = _get_run(run_id)
    run.pause_requested = True
    return {"ok": True, "paused": run.paused}


@app.post("/api/runs/{run_id}/resume")
def resume_run(run_id: str):
    """Carry on, with whatever settings and notes changed while it was held."""
    run = _get_run(run_id)
    run.pause_requested = False
    with run.cond:
        run.cond.notify_all()
    return {"ok": True}


@app.get("/api/runs/{run_id}/events")
def run_events(run_id: str, after: int = 0):
    run = _get_run(run_id)

    def stream():
        pos = after
        while True:
            events, done = run.wait(pos)
            for ev in events:
                yield f"data: {json.dumps(ev)}\n\n"
            pos += len(events)
            if done and pos >= len(run.events):
                yield "event: end\ndata: {}\n\n"
                return
            if not events:
                yield ": keepalive\n\n"

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache"})


# ---- the dialog simulator: talk with a character, tune the voice (app/voices.py) -----------------

class VoiceStart(BaseModel):
    character: str
    as_: str | None = None          # who the showrunner is: another character's key, or none for a stranger
    moment: str | None = None       # where in the story: a page ("p12") or a scene ("s40")


class VoiceSay(BaseModel):
    text: str


class VoiceJudge(BaseModel):
    verdict: str                    # "yes": that's them · "no": not them
    rewrite: str | None = None      # not them: how they would really say it
    why: str | None = None


class VoiceNote(BaseModel):
    text: str


def _voices(fn, *a):
    try:
        return fn(*a)
    except FileNotFoundError as e:
        raise HTTPException(404, f"not found: {e}")
    except ValueError as e:
        raise HTTPException(400, str(e))
    except llm.LLMError as e:
        raise HTTPException(502, f"the model did not answer: {str(e)[:300]}")


@app.get("/api/voices/{slug}")
def voices_overview(slug: str):
    not_found(projects.project_dir, slug)
    return _voices(voices.overview, slug)


@app.post("/api/voices/{slug}/chats")
def voices_start(slug: str, body: VoiceStart):
    not_found(projects.project_dir, slug)
    return _voices(voices.start, slug, body.character, body.as_, body.moment)


@app.get("/api/voices/{slug}/chats/{cid}")
def voices_chat(slug: str, cid: str):
    return _voices(voices.load_chat, slug, cid)


@app.post("/api/voices/{slug}/chats/{cid}/say")
def voices_say(slug: str, cid: str, body: VoiceSay):
    return _voices(voices.say, slug, cid, body.text)


@app.post("/api/voices/{slug}/chats/{cid}/turns/{i}/again")
def voices_again(slug: str, cid: str, i: int):
    return _voices(voices.again, slug, cid, i)


@app.post("/api/voices/{slug}/chats/{cid}/turns/{i}/judge")
def voices_judge(slug: str, cid: str, i: int, body: VoiceJudge):
    chat, tuning = _voices(voices.judge, slug, cid, i, body.verdict, body.rewrite, body.why)
    return {"chat": chat, "tuning": tuning}


@app.post("/api/voices/{slug}/tuning/{character}/notes")
def voices_note(slug: str, character: str, body: VoiceNote):
    return _voices(voices.note, slug, character, body.text)


@app.delete("/api/voices/{slug}/tuning/{character}/{entry}")
def voices_forget(slug: str, character: str, entry: str):
    return _voices(voices.forget, slug, character, entry)


# ---- the renderer: the book drawn by each image model, lettered by the room (app/render.py) --------

class RenderStart(BaseModel):
    models: list[str] | None = None     # sunburst; none = sunburst
    pages: list[int] | None = None      # none = every page in layouts.md
    redo: bool = False                  # draw pages that are already drawn again


@app.get("/api/projects/{slug}/render")
def render_state(slug: str):
    not_found(projects.project_dir, slug)
    return {**render.status(slug), "pages": [s["page"] for s in render.book(slug)], "models": render.MODELS,
            "state": render.status(slug)["models"]}


@app.get("/api/projects/{slug}/needs")
def render_needs(slug: str, props: str = ""):
    """What the book draws - characters, places, the props asked about - and on which pages:
    what the Art Department has to have a reference for before rendering."""
    not_found(projects.project_dir, slug)
    return render.needs(slug, [p for p in props.split("|") if p.strip()])


@app.post("/api/projects/{slug}/render")
def render_start(slug: str, body: RenderStart):
    not_found(projects.project_dir, slug)
    try:
        return render.start(slug, body.models, body.pages, body.redo)
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/api/projects/{slug}/render/{tag}/{kind}/{name}")
def render_file(slug: str, tag: str, kind: str, name: str):
    if tag not in render.MODELS or kind not in ("art", "lettered") or not re.fullmatch(r"p\d{2,3}\.png", name):
        raise HTTPException(404, "not a render")
    path = render.folder(slug, tag, kind) / name
    if not path.is_file():
        raise HTTPException(404, "not drawn yet")
    return FileResponse(path)


@app.get("/api/projects/{slug}/render/{tag}/{kind}.zip")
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


@app.get("/api/projects/{slug}/render/{tag}/{kind}.pdf")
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


@app.get("/api/projects/{slug}/story-desk")
def story_desk(slug: str, desk: str | None = None, file: str = "story.md"):
    """The desk the book is on (intake: pre-production; after: production), and one working file
    as sections (the outline, by default)."""
    phase = phases.state(slug)["phase"]
    desk = desk or projects.desk_for(phase)
    run = room.active_run(slug)
    return {"phase": phase, "running": bool(run), **_sd(storydesk.outline, slug, desk, file)}


@app.put("/api/projects/{slug}/story-desk/sections/{i}")
def story_section_update(slug: str, i: int, body: SectionBody, desk: str = projects.PRE, file: str = "story.md"):
    return _sd(storydesk.update_section, slug, desk, body.hash, i, body.title, body.body, file)


@app.post("/api/projects/{slug}/story-desk/sections")
def story_section_add(slug: str, body: SectionBody, desk: str = projects.PRE, file: str = "story.md"):
    return _sd(storydesk.add_section, slug, desk, body.hash, body.after, body.level, body.title, body.body, file)


@app.delete("/api/projects/{slug}/story-desk/sections/{i}")
def story_section_delete(slug: str, i: int, hash: str, desk: str = projects.PRE, file: str = "story.md"):
    return _sd(storydesk.delete_section, slug, desk, hash, i, file)


@app.post("/api/projects/{slug}/story-desk/sections/{i}/move")
def story_section_move(slug: str, i: int, body: SectionBody, desk: str = projects.PRE, file: str = "story.md"):
    return _sd(storydesk.move_section, slug, desk, body.hash, i, body.direction, file)


@app.get("/api/projects/{slug}/story-desk/structure/{framework}")
def story_structure(slug: str, framework: str, desk: str = projects.PRE):
    return _sd(storydesk.structure, slug, desk, framework)


@app.post("/api/projects/{slug}/story-desk/structure/{framework}")
def story_structure_check(slug: str, framework: str, desk: str = projects.PRE):
    return _sd(storydesk.check_structure, slug, desk, framework)


class LookBody(BaseModel):
    name: str
    hash: str = ""
    text: str = ""
    folder: str = ""
    note: str = ""
    file: str = ""


@app.get("/api/projects/{slug}/story-desk/locks")
def story_locks(slug: str, desk: str = projects.PRE):
    return _sd(storydesk.locks, slug, desk)


@app.put("/api/projects/{slug}/story-desk/locks/look")
def story_look_save(slug: str, body: LookBody, desk: str = projects.PRE):
    return _sd(storydesk.save_look, slug, desk, body.name, body.hash, body.text)


@app.post("/api/projects/{slug}/story-desk/locks/compare")
def story_lock_compare(slug: str, body: LookBody, desk: str = projects.PRE):
    return _sd(storydesk.compare, slug, desk, body.name, body.folder)


@app.post("/api/projects/{slug}/story-desk/locks/redraw")
def story_lock_redraw(slug: str, body: LookBody, desk: str = projects.PRE):
    return _sd(storydesk.redraw, slug, desk, body.name, body.note)


@app.post("/api/projects/{slug}/story-desk/locks/keep")
def story_lock_keep(slug: str, body: LookBody):
    return _sd(storydesk.keep, slug, body.folder, body.file)


@app.post("/api/projects/{slug}/story-desk/locks/discard")
def story_lock_discard(slug: str, body: LookBody):
    return _sd(storydesk.discard, slug, body.folder, body.file)


@app.get("/api/projects/{slug}/story-desk/locks/{folder}/{name}")
def story_lock_image(slug: str, folder: str, name: str):
    return FileResponse(_sd(storydesk.lock_file, slug, folder, name), headers={"Cache-Control": "no-cache"})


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


@app.post("/api/projects/{slug}/story-desk/riff")
def riff_chat(slug: str, body: RiffChat, desk: str = projects.PRE):
    return _sd(riff.chat, slug, desk, body.messages)


@app.post("/api/projects/{slug}/story-desk/riff/propose")
def riff_propose(slug: str, body: RiffEdit, desk: str = projects.PRE):
    return _sd(riff.propose, slug, desk, body.file, body.section, body.change, body.new)


@app.post("/api/projects/{slug}/story-desk/riff/accept")
def riff_accept(slug: str, body: RiffEdit, desk: str = projects.PRE):
    return _sd(riff.accept, slug, desk, body.file, body.hash, body.i, body.title, body.body, body.new, body.level, body.why)


# ---- the easy desk: one campaign, what it can do next, in plain words (app/easy.py) ----------

from . import easy  # noqa: E402 - kept with its routes, so the desk can be taken out in one piece


@app.get("/easy")
def easy_page():
    """The easy desk: pick a campaign, see where it stands, and do the next thing - draw it, fix
    a page, change a character's look and redraw their pages, edit the words, download."""
    return FileResponse(STATIC / "easy.html")


class EasyDraw(BaseModel):
    pages: list[int] | None = None      # none = every page
    again: bool = False                 # draw pages already drawn again (a copy is kept first)


@app.get("/api/easy/{slug}")
def easy_status(slug: str):
    return not_found(easy.status, slug)


@app.post("/api/easy/{slug}/draw")
def easy_draw(slug: str, body: EasyDraw):
    return not_found(easy.draw, slug, body.pages, body.again)


@app.post("/api/easy/{slug}/restore/{page}")
def easy_restore(slug: str, page: int):
    return not_found(easy.restore, slug, page)


# ---- the studio: every book on a shelf, and one book in create, run, pages or versions (app/studio.py) ----

from . import studio  # noqa: E402 - kept with its routes, so the studio can be taken out in one piece


def _st(fn, *args):
    try:
        return not_found(fn, *args)
    except RuntimeError as e:
        raise HTTPException(409, str(e))


# ---- the proof: each drawn page a version - Edit, Save, Discard, Approve (app/proof.py) ----

from . import proof  # noqa: E402


@app.get("/api/projects/{slug}/proof")
def proof_book(slug: str):
    """Every page's version, approval and edit, the book version being worked on, the chapters,
    and the pages worked on in the page editor (newest first)."""
    d = studio._dir(slug) / "pages"
    worked = [int(f.stem[1:]) for f in sorted(d.glob("p*.json"), key=lambda f: -f.stat().st_mtime)] if d.is_dir() else []
    return {**not_found(proof.status, slug), "chapters": studio.chapters(slug), "worked": worked}


@app.get("/api/projects/{slug}/proof/{page}")
def proof_page(slug: str, page: int):
    """One page's state: its version, approved or not, being edited or not; the showrunner's draft of
    it; an art redraw running."""
    st = (render.status(slug)["models"].get(studio.TAG, {}).get("pages", {}).get(str(page)) or {})
    return {"page": page, "state": proof.page_status(slug, page), "open": proof.is_open(slug, page),
            "draft": not_found(proof.draft, slug, page),
            "fix": studio._fix_jobs.get((slug, page)) or {},
            "progress": {k: st.get(k) for k in ("state", "stage", "attempt", "started")},
            "check": st.get("check") or {}, "error": st.get("error")}


@app.post("/api/projects/{slug}/proof/{page}/edit")
def proof_edit(slug: str, page: int):
    return _st(proof.edit, slug, page)


@app.post("/api/projects/{slug}/proof/{page}/save")
def proof_save(slug: str, page: int):
    return _st(proof.save, slug, page)


@app.post("/api/projects/{slug}/proof/{page}/discard")
def proof_discard(slug: str, page: int):
    return _st(proof.discard, slug, page)


@app.get("/api/projects/{slug}/proof/{page}/versions")
def proof_versions(slug: str, page: int):
    return {"versions": not_found(proof.versions, slug, page)}


@app.get("/api/projects/{slug}/proof/{page}/versions/{vid}.png")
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


@app.get("/api/projects/{slug}/proof/{page}/versions/{vid}.svg")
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


@app.post("/api/projects/{slug}/proof/{page}/versions/{vid}/use")
def proof_use_version(slug: str, page: int, vid: str):
    return _st(proof.use_version, slug, page, vid)


@app.post("/api/projects/{slug}/proof/{page}/approve")
def proof_approve(slug: str, page: int):
    return _st(proof.approve, slug, page)


class ProofArt(BaseModel):
    note: str


@app.post("/api/projects/{slug}/proof/{page}/art")
def proof_art(slug: str, page: int, body: ProofArt):
    """Redraw the art alone from a note - the bubbles are an overlay and stay where they are."""
    if not body.note.strip():
        raise HTTPException(400, "say what should change in the art")
    return _st(studio.fix_page, slug, page, body.note.strip())


@app.post("/api/projects/{slug}/proof/{page}/place")
def proof_place(slug: str, page: int, tails_only: bool = True):
    """One look at the drawn page aims every tail at its speaker - and, with tails_only=false, puts
    every balloon in calm space too (a few cents). A starting point to correct by hand."""
    _st(proof.check_editing, slug, page)
    result = render.place_lettering(slug, studio.TAG, [page], redo=True, tails_only=tails_only)
    _proof_changed(slug, page)
    return {"result": result, **_lettering(slug, page)}


@app.post("/api/projects/{slug}/proof/final")
def proof_final(slug: str):
    raise HTTPException(410, studio.SUNBURST_OFF)


@app.get("/api/projects/{slug}/suggest/{page}")
def suggest_get(slug: str, page: int):
    """The page's suggested words, when it has some for its words and art as they are now."""
    from . import suggest
    return _st(suggest.view, slug, page)


class SuggestAsk(BaseModel):
    note: str = ""
    fresh: bool = False


@app.post("/api/projects/{slug}/suggest/{page}")
def suggest_make(slug: str, page: int, body: SuggestAsk | None = None):
    """Ask for the page's suggested words: one look at the drawn page (a few cents). A note revises
    the last suggestion with it and the page's earlier notes; fresh starts over without them."""
    from . import suggest
    body = body or SuggestAsk()
    return _st(lambda: suggest.view(slug, page, suggest.make(slug, page, body.note, body.fresh)))


@app.post("/api/projects/{slug}/suggest/{page}/clear")
def suggest_clear(slug: str, page: int):
    """Forget the page's notes; the suggestion stays."""
    from . import suggest
    return _st(lambda: suggest.view(slug, page, suggest.clear_notes(slug, page)))


@app.post("/api/projects/{slug}/suggest/{page}/apply")
def suggest_apply(slug: str, page: int):
    """Replace the page's words with its suggestion, saved as the next version, not approved."""
    from . import suggest
    out = _st(suggest.apply, slug, page)
    return out


@app.get("/api/projects/{slug}/composite/{page}.png")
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


@app.get("/api/projects/{slug}/composite.pdf")
def composite_pdf(slug: str, first: int = 1, last: int = 999):
    """Pages first..last as they stand - composites, no AI calls - each marked with its version and
    whether it is approved or being edited, after a page that sums them up."""
    pdf, name = _st(studio.composite_pdf, slug, first, last)
    return Response(pdf, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{name}.pdf"'})


@app.get("/studio")
def studio_page():
    """The studio: the shelf of books; open one in the mode it is at - create, run, pages, versions."""
    return FileResponse(STATIC / "studio.html")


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


@app.get("/api/studio/books")
def studio_books():
    return {"books": studio.books()}


@app.get("/api/studio/{slug}")
def studio_state(slug: str):
    return _st(studio.state, slug)


@app.get("/api/studio/{slug}/chat")
def studio_chat(slug: str):
    return {"messages": _st(studio.chat_history, slug)}


@app.post("/api/studio/{slug}/chat")
def studio_say(slug: str, body: StudioSay):
    return _st(studio.say, slug, body.text)


@app.delete("/api/studio/{slug}/chat")
def studio_clear(slug: str):
    return _st(studio.clear_chat, slug)


@app.post("/api/studio/{slug}/save")
def studio_save(slug: str, body: StudioSave):
    if body.data:
        return _st(studio.save_image, slug, body.kind, body.name, body.data)
    return _st(studio.save_text, slug, body.kind, body.name, body.text)


@app.post("/api/studio/{slug}/locks")
def studio_save_lock(slug: str, body: StudioLock):
    return _st(studio.save_lock, slug, body.name, body.look, body.data, body.draw)


@app.post("/api/studio/{slug}/locks/{folder}/redraw")
def studio_redraw_lock(slug: str, folder: str, body: StudioLockAct):
    return _st(studio.redraw_lock, slug, folder, body.note)


@app.post("/api/studio/{slug}/locks/{folder}/keep")
def studio_keep_lock(slug: str, folder: str, body: StudioLockAct):
    return _st(studio.keep_lock, slug, folder, body.file)


@app.post("/api/studio/{slug}/locks/{folder}/discard")
def studio_discard_lock(slug: str, folder: str, body: StudioLockAct):
    return _st(studio.discard_lock, slug, folder, body.file)


@app.get("/api/studio/{slug}/file")
def studio_file(slug: str, path: str):
    return FileResponse(_st(studio.read_file, slug, path))


@app.delete("/api/studio/{slug}/file")
def studio_remove(slug: str, path: str):
    return _st(studio.remove_file, slug, path)


@app.put("/api/studio/{slug}/pages")
def studio_set_pages(slug: str, body: StudioPages):
    return _st(studio.set_pages, slug, body.pages)


@app.post("/api/studio/{slug}/run")
def studio_run(slug: str, body: StudioRun):
    return _st(studio.start_run, slug, body.budget, body.fresh)


@app.post("/api/studio/{slug}/stop")
def studio_stop(slug: str):
    return _st(studio.stop_run, slug)


@app.get("/api/studio/{slug}/page/{name}")
def studio_page_image(slug: str, name: str, kind: str = "lettered"):
    if kind not in ("art", "lettered", "lettered-model") or not re.fullmatch(r"p\d{2,3}\.png", name):
        raise HTTPException(404)
    p = render.folder(slug, studio.TAG, kind) / name
    if not p.is_file():
        raise HTTPException(404)
    return FileResponse(p, headers={"Cache-Control": "no-cache"})


@app.get("/api/studio/{slug}/pages.zip")
def studio_pages_zip(slug: str, first: int = 1, last: int = 999, name: str = "pages"):
    """Pages first..last as shown in the studio, for download: a chapter, or the whole book."""
    try:
        data = studio.pages_zip(slug, first, last)
    except ValueError as e:
        raise HTTPException(404, str(e))
    fn = re.sub(r"[^a-z0-9]+", "-", f"{slug}-{name}".lower()).strip("-") + ".zip"
    return Response(data, media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="{fn}"'})


@app.post("/api/studio/{slug}/versions")
def studio_save_version(slug: str, body: StudioName):
    return _st(studio.save_version, slug, body.name)


@app.get("/api/studio/{slug}/versions/{vid}/page/{n}")
def studio_version_page(slug: str, vid: str, n: int):
    return FileResponse(_st(studio.version_page, slug, vid, n))


@app.post("/api/studio/{slug}/versions/{vid}/restore")
def studio_restore_version(slug: str, vid: str):
    return _st(studio.restore_version, slug, vid)


class StudioWords(BaseModel):
    texts: dict[str, str] = {}
    delete: list[int] = []


@app.get("/api/studio/{slug}/pages/{n}")
def studio_page_state(slug: str, n: int):
    """One page for the editor: its words, its chat, whether a fix is drawing."""
    return _st(studio.page_state, slug, n)


@app.post("/api/studio/{slug}/pages/{n}/chat")
def studio_page_chat(slug: str, n: int, body: StudioSay):
    return _st(studio.page_say, slug, n, body.text, body.texts, body.delete)


@app.post("/api/studio/{slug}/pages/{n}/layout")
def studio_page_layout(slug: str, n: int):
    """Lay out a page that has a script but no layout yet."""
    return _st(studio.lay_out_page, slug, n)


@app.post("/api/studio/{slug}/pages/{n}/draw")
def studio_page_draw(slug: str, n: int):
    """Draw one laid-out page that isn't drawn yet."""
    return _st(studio.draw_page, slug, n)


class StudioFix(BaseModel):
    note: str = ""          # what changes in the art; empty letters the page again only
    letter_note: str = ""   # what changes in the lettering


@app.post("/api/studio/{slug}/pages/{n}/fix")
def studio_page_fix(slug: str, n: int, body: StudioFix):
    """Redraw a page from its layout as it is now (the art with a note, then the lettering), or with
    no note letter it again - for layout edits made outside the page editor. A copy is kept first."""
    return _st(studio.fix_from_layout, slug, n, body.note, body.letter_note)


@app.put("/api/studio/{slug}/pages/{n}/words")
def studio_page_words(slug: str, n: int, body: StudioWords):
    return _st(studio.save_words, slug, n, body.texts, body.delete)


# ---- the art check's eval set (app/evalset.py) ----

from . import evalset  # noqa: E402


class EvalLabel(BaseModel):
    answer: str | None = None
    problem: int | None = None


@app.get("/api/projects/{slug}/evals/art")
def evals_queue(slug: str):
    not_found(evalset.sync_approved, slug)
    return not_found(evalset.queue, slug)


@app.get("/api/projects/{slug}/evals/art/{cid}.png")
def evals_image(slug: str, cid: str):
    return FileResponse(not_found(evalset.image, slug, cid), headers={"Cache-Control": "max-age=86400"})


@app.post("/api/projects/{slug}/evals/art/{cid}")
def evals_label(slug: str, cid: str, body: EvalLabel):
    return not_found(evalset.label, slug, cid, body.answer, body.problem)
