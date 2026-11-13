"""Each world's AI Config (app/aiconfig.py)."""
import dataclasses

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from .. import aiconfig, llm, projects, usage
from ..config import AgentConfig
from .common import not_found

router = APIRouter()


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


@router.get("/api/projects/{slug}/ai")
def ai_config(slug: str):
    """The world's endpoint, key status (its last 4 characters only), default models and spend."""
    return _ai(slug)


@router.put("/api/projects/{slug}/ai")
def save_ai_config(slug: str, body: AIConfigChange):
    """A new endpoint clears the key; a new key is tested before it is kept."""
    try:
        aiconfig.save(_world(slug), body.endpoint, body.key, body.models)
    except aiconfig.AIConfigError as e:
        raise HTTPException(400, str(e))
    return _ai(slug)


@router.post("/api/projects/{slug}/ai/test")
def test_ai_config(slug: str):
    aiconfig.test(_world(slug))
    return _ai(slug)


@router.delete("/api/projects/{slug}/ai/key")
def clear_ai_key(slug: str):
    aiconfig.clear_key(_world(slug))
    return _ai(slug)


@router.get("/api/projects/{slug}/ai/balance")
def ai_balance(slug: str):
    """What's left on the key, where the endpoint reports it (OpenRouter); null elsewhere."""
    return {"balance": aiconfig.balance(_world(slug))}


@router.get("/api/projects/{slug}/ai/models")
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


