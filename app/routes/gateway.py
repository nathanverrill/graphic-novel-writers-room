"""The tools' way into a world (tools/compose.yml: Sheets, the Art Department, the sprint tools).

The tools hold no API key and mount no world. They read a world's canon and make images here,
and the app sends each image call to the world's own endpoint with its own key (AI Config),
logs its cost in the world's usage.jsonl, and marks the key invalid on a 401 or 403. With
sign-in on, they show TOOLS_TOKEN (app/auth.py); people may call these too, as editors.
"""
import json
import time
import urllib.error
import urllib.request

from fastapi import APIRouter, Body, HTTPException, Request

from .. import aiconfig, projects, usage
from .common import not_found

router = APIRouter()

CANON = ("characters.md", "world.md", "story.md", "brief.md")
TIMEOUT = 300


def _world(slug):
    not_found(projects.project_dir, slug)
    return slug


@router.get("/api/worlds/{slug}/canon")
def canon(slug: str):
    """The files the tools read, each the newest copy: comic/ if the room has been there, else
    intake's in bible/, else the world's own folder. {name: {"path", "text"}}, missing ones left out."""
    d = projects.campaign_dir(_world(slug))
    out = {}
    for name in CANON:
        for rel in (f"comic/{name}", f"bible/{name}", name):
            if (d / rel).is_file():
                out[name] = {"path": f"{slug}/{rel}", "text": (d / rel).read_text(errors="replace")}
                break
    return {"world": slug, "files": out}


def _access(slug):
    a = aiconfig.access(_world(slug))
    if not a:
        raise HTTPException(409, f"{slug} has no working API key: an admin sets one in its AI Config")
    return a


def _send(slug, request, payload, path, kind):
    """One call to the world's endpoint, with its key; the provider's answer as it is. Its
    cost goes in the world's usage.jsonl under the tool's name (X-Title)."""
    a = _access(slug)
    tool = (request.headers.get("x-title") or "tool")[:40]
    req = aiconfig.request(a, path, payload, tool)
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            result = json.loads(r.read())
    except urllib.error.HTTPError as e:
        aiconfig.noticed(a, e.code)
        body = e.read()[:600].decode(errors="replace")
        usage.ledger(slug, tool, kind, payload["model"], None, time.time() - t0, error=f"HTTP {e.code}")
        raise HTTPException(e.code if 400 <= e.code < 500 else 502, f"the endpoint answered HTTP {e.code}: {body}")
    except (OSError, ValueError) as e:
        raise HTTPException(502, f"no answer from the endpoint: {e}")
    usage.ledger(slug, tool, kind, payload["model"], (result.get("usage") or {}).get("cost"), time.time() - t0)
    return result


@router.post("/api/worlds/{slug}/ai/images")
def images(slug: str, request: Request, payload: dict = Body(...)):
    """One image call (prompt, input_references; model, else the world's art model)."""
    if not isinstance(payload.get("prompt"), str):
        raise HTTPException(400, "send a prompt")
    payload = {**payload, "model": payload.get("model") or aiconfig.model(_world(slug), "art")}
    return _send(slug, request, payload, aiconfig.image_path(_access(slug).base), "image")


@router.post("/api/worlds/{slug}/ai/chat")
def chat(slug: str, request: Request, payload: dict = Body(...)):
    """One /chat/completions call (messages; model, else the world's fast model)."""
    if not isinstance(payload.get("messages"), list):
        raise HTTPException(400, "send messages")
    payload = {**payload, "model": payload.get("model") or aiconfig.model(_world(slug), "fast")}
    return _send(slug, request, payload, "/chat/completions", "chat")


@router.get("/api/worlds/{slug}/ai/image-models")
def image_models(slug: str):
    """The endpoint's image models (OpenRouter's /images/models); empty where it has none."""
    a = _access(slug)
    req = urllib.request.Request(a.base + "/images/models", headers=a.headers())
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        aiconfig.noticed(a, e.code)
        return {"data": []}
    except (OSError, ValueError):
        return {"data": []}
