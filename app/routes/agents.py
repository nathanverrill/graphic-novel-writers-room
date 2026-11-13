"""The agents: their files, guides, images and settings (app/agents.py)."""
import dataclasses
import mimetypes
import time

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, PlainTextResponse
from pydantic import BaseModel

from .. import llm
from ..agents import IMAGE_TYPES, get_role, guide_text, images_of, load_roles, load_team, load_tools
from .ai import _world
from .common import not_found

router = APIRouter()


# ---- agents -----------------------------------------------------------------

@router.get("/api/agents")
def roles():
    team = load_team()
    return {"roles": [r.to_dict() for r in load_roles()], "shared": team.get("shared") or [],
            "phases": team["phases"], "tools": sorted(load_tools())}


@router.get("/api/agents/{role_id}/guides/{name:path}", response_class=PlainTextResponse)
def role_guide(role_id: str, name: str):
    """One guide the agent is given, by its label: agents/<name>.md or <tool>/<skill>.md."""
    text = guide_text(not_found(get_role, role_id), name)
    if text is None:
        raise HTTPException(404)
    return text


@router.get("/api/agents/{role_id}/images/{name}")
def role_image(role_id: str, name: str):
    path = next((p for p in images_of(not_found(get_role, role_id)) if p.name == name), None)
    if not path:
        raise HTTPException(404)
    return FileResponse(path, media_type=IMAGE_TYPES.get(path.suffix.lower()) or mimetypes.guess_type(path)[0])


class SettingsChange(BaseModel):
    changes: dict


class ApplyProvider(BaseModel):
    roles: list[str]


@router.put("/api/agents/{role_id}/settings")
def save_role_settings(role_id: str, body: SettingsChange):
    role = not_found(get_role, role_id)
    return not_found(role.save_settings, body.changes)


@router.get("/api/agents/{role_id}/models")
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


@router.post("/api/agents/{role_id}/test")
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


@router.post("/api/agents/{role_id}/apply-provider")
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


