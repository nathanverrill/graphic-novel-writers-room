"""The app: startup, the middleware, the MCP mount and the health check. The routes are in
app/routes/, one module per area."""
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import auth, mcp, objectstore, projects, search
from .routes import agents as agents_routes
from .routes import ai, bible, easy, evals, gateway, pages, runs, screens, versions, worlds
from .routes import lettering as lettering_routes
from .routes import render as render_routes
from .routes import riff as riff_routes
from .routes import room as room_routes
from .routes import search as search_routes
from .routes import studio as studio_routes
from .routes import voices as voices_routes
from .routes.common import STATIC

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
    from . import bible, jobs, worker
    for slug in projects.list_projects():
        bible.refresh_quietly(slug)           # bible/characters/ and the rest, from intake's files
    if jobs.remote():
        print("jobs: run by the worker (JOBS=queue)", flush=True)
    else:
        worker.startup()                      # jobs run in this process: close what can't still run
    index_in_background()
    threading.Thread(target=search.watch, args=(0.5, lambda msg: print(f"search: {msg}")),
                     daemon=True).start()   # a file changes, its passages are reindexed
    async with room_mcp.session_manager.run():
        yield
    objectstore.shutdown()


app = FastAPI(title="Graphic Novel Writers' Room", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.middleware("http")
async def signed_in(request: Request, call_next):
    """The roles (app/auth.py): viewers read, editors work, admins also open AI Config."""
    who = auth.person(request.headers)
    refused = auth.allowed(who, request.method, request.url.path)
    if refused:
        if "text/html" in request.headers.get("accept", ""):     # a page: say it in words
            return HTMLResponse(f'<!doctype html><meta charset="utf-8"><title>Not for you</title>'
                                f'<p style="font:16px system-ui;margin:2rem">{refused[1].capitalize()}. '
                                f'<a href="/">Back to the worlds</a></p>', status_code=refused[0])
        return JSONResponse({"detail": refused[1]}, status_code=refused[0])
    request.state.person = who
    return await call_next(request)


@app.get("/api/me")
def me(request: Request):
    """Who is signed in and their role; the nav shows it and hides what they can't open."""
    return request.state.person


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


# the routes, one module per area (app/routes/), in the order they match
app.include_router(screens.router)
app.include_router(pages.router)
app.include_router(ai.router)
app.include_router(gateway.router)
app.include_router(agents_routes.router)
app.include_router(worlds.router)
app.include_router(versions.router)
app.include_router(lettering_routes.router)
app.include_router(room_routes.router)
app.include_router(search_routes.router)
app.include_router(runs.router)
app.include_router(voices_routes.router)
app.include_router(render_routes.router)
app.include_router(bible.router)
app.include_router(riff_routes.router)
app.include_router(easy.router)
app.include_router(studio_routes.router)
app.include_router(evals.router)
