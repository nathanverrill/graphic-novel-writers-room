"""Runs: starting, stopping, pausing and following them; production run all the way."""
import json

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from .. import magic, projects, review, room
from .common import not_found
from .worlds import RunRequest

router = APIRouter()


# ---- runs ------------------------------------------------------------------

@router.post("/api/projects/{slug}/runs")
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


@router.get("/api/projects/{slug}/magic")
def magic_state(slug: str):
    not_found(projects.project_dir, slug)
    return {**magic.state(slug), "plan": magic.plan(slug), "pages": review.settings(slug)["pages"],
            "drafts": magic.drafts(slug),
            "proof": {"page": review.proof_page(slug), "chapters": magic.chapter_pages(slug)}}


@router.post("/api/projects/{slug}/magic")
def magic_start(slug: str, body: MagicStart):
    not_found(projects.project_dir, slug)
    try:
        return magic.start(slug, body.step, (body.note or "").strip() or None, body.until)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except RuntimeError as e:
        raise HTTPException(409, str(e))


@router.post("/api/projects/{slug}/magic/stop")
def magic_stop(slug: str):
    not_found(projects.project_dir, slug)
    return magic.stop(slug)


@router.post("/api/runs/{run_id}/stop")
def stop_run(run_id: str):
    run = _get_run(run_id)
    run.stop_requested = True
    with run.cond:                 # a paused run is waiting: wake it so it can stop
        run.cond.notify_all()
    return {"ok": True}


@router.post("/api/runs/{run_id}/pause")
def pause_run(run_id: str):
    """Hold the round as soon as the agent at work finishes — not mid-task."""
    run = _get_run(run_id)
    run.pause_requested = True
    return {"ok": True, "paused": run.paused}


@router.post("/api/runs/{run_id}/resume")
def resume_run(run_id: str):
    """Carry on, with whatever settings and notes changed while it was held."""
    run = _get_run(run_id)
    run.pause_requested = False
    with run.cond:
        run.cond.notify_all()
    return {"ok": True}


@router.get("/api/runs/{run_id}/events")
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


