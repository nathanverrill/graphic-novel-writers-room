"""Rounds: their files, calls, events, restore; a page and its keep."""
import json
import re

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, PlainTextResponse

from .. import lettering, projects, prompts, review, room, usage
from .common import not_found
from .worlds import _desk

router = APIRouter()


# ---- versions --------------------------------------------------------------

@router.get("/api/projects/{slug}/versions/{version}")
def get_version(slug: str, version: str, desk: str = projects.PROD):
    meta = not_found(projects.version_meta, slug, version, _desk(desk))
    return {**meta, "artifacts": projects.list_artifacts(slug, version, desk),
            "image_files": projects.list_images(slug, version),
            "reference_files": projects.list_references(slug, version)}


@router.get("/api/projects/{slug}/versions/{version}/library/{name:path}", response_class=PlainTextResponse)
def get_version_reference(slug: str, version: str, name: str):
    content = not_found(projects.read_reference, slug, name, version)
    if content is None:
        raise HTTPException(404)
    return content


def _calls_dir(slug, version):
    return not_found(projects._folder, slug, version) / "calls"


@router.get("/api/projects/{slug}/versions/{version}/calls")
def list_calls(slug: str, version: str):
    path = not_found(projects.round_path, slug, version, "calls.jsonl")
    rows = [json.loads(l) for l in path.read_text().splitlines() if l] if path.exists() else []
    return {"calls": rows, "report": usage.report(rows)}


@router.get("/api/projects/{slug}/versions/{version}/calls/{name}")
def get_call(slug: str, version: str, name: str):
    if not re.fullmatch(r"[a-z0-9-]+-call-\d{4}-[a-z0-9-]+\.json", name):
        raise HTTPException(400)
    path = _calls_dir(slug, version) / name
    if not path.exists():
        raise HTTPException(404)
    return FileResponse(path, media_type="application/json")


@router.get("/api/projects/{slug}/versions/{version}/calls/blobs/{name}")
def get_call_blob(slug: str, version: str, name: str):
    if not re.fullmatch(r"[0-9a-f]{20}\.(png|jpg|webp|gif|bin)", name):
        raise HTTPException(400)
    path = _calls_dir(slug, version) / "blobs" / name
    if not path.exists():
        raise HTTPException(404)
    return FileResponse(path)



@router.get("/api/projects/{slug}/versions/{version}/artifacts/{name}", response_class=PlainTextResponse)
def get_version_artifact(slug: str, version: str, name: str, desk: str = projects.PROD):
    content = not_found(projects.read_artifact, slug, name, version, _desk(desk))
    if content is None:
        raise HTTPException(404)
    return content


@router.get("/api/projects/{slug}/versions/{version}/images/{name}")
def get_version_image(slug: str, version: str, name: str):
    return FileResponse(not_found(projects.image_path, slug, name, version))


@router.get("/api/projects/{slug}/versions/{version}/events")
def get_version_events(slug: str, version: str, desk: str = projects.PROD):
    return {"events": not_found(projects.version_events, slug, version, _desk(desk))}


@router.post("/api/projects/{slug}/versions/{version}/restore")
def restore_version(slug: str, version: str):
    if room.active_run(slug):
        raise HTTPException(409, "wait for the current run to finish")
    not_found(projects.restore_version, slug, version)
    return {"ok": True}


@router.get("/api/projects/{slug}/versions/{version}/files")
def list_round_files(slug: str, version: str):
    folder = not_found(projects._folder, slug, version)
    return {"files": sorted(p.name for p in folder.iterdir() if p.is_file())}


@router.get("/api/projects/{slug}/versions/{version}/files/{name}", response_class=PlainTextResponse)
def get_round_file(slug: str, version: str, name: str):
    pre = projects.prefix(slug, version)
    if not name.startswith(pre):
        raise HTTPException(404)
    content = not_found(projects.read_round_file, slug, version, name[len(pre):])
    if content is None:
        raise HTTPException(404)
    return content


@router.get("/api/projects/{slug}/pages/{page}")
def get_page_view(slug: str, page: int, version: str | None = None):
    """The page as the screen shows it: the panel map, and each panel's description and dialog."""
    spec = lettering.page_spec(slug, page, version)
    if not spec:
        raise HTTPException(404, f"no layout for page {page}")
    return {**prompts.page_view(spec), "kept": review.kept(slug).get(page)}


@router.post("/api/projects/{slug}/pages/{page}/keep")
def keep_page(slug: str, page: int):
    """Keep the page as it stands — the room leaves it alone from here, mid-round included."""
    try:
        return {"kept": not_found(review.keep_page, slug, page, "kept by the showrunner")["round"]}
    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.delete("/api/projects/{slug}/pages/{page}/keep")
def release_page(slug: str, page: int):
    not_found(review.release_page, slug, page)
    return {"kept": None}


