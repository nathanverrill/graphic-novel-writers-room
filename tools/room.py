"""The sprint tools' way to the models: through the app (app/routes/gateway.py), on a world's key.

A tool holds no API key. Its page's World button picks one of the app's worlds; the choice is
kept in the tool's store (settings.json) and every model call goes to the app, which sends it
to that world's endpoint with that world's key (its AI Config) and logs the cost in the world's
usage.jsonl. The model is the world's own default (fast for chat, art for images) unless a call
names one.

    ROOM_URL      the app, default http://app:8000 (tools/compose.yml's network)
    TOOLS_TOKEN   shown to the app when sign-in is on (app/auth.py)
"""
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request

from fastapi import HTTPException

ROOM_URL = (os.getenv("ROOM_URL") or "http://app:8000").rstrip("/")
SETTINGS = "settings.json"
NO_WORLD = "no world chosen yet - use the World button"


def _headers(title):
    h = {"Content-Type": "application/json", "X-Title": title}
    if os.getenv("TOOLS_TOKEN"):
        h["X-Tools-Token"] = os.environ["TOOLS_TOKEN"]
    return h


def world(bucket):
    """The chosen world's name, or "" (bucket is the tool's store.bucket)."""
    try:
        return json.loads(bucket().blob(SETTINGS).download_as_text()).get("world", "")
    except Exception:
        return ""


def set_world(bucket, name):
    name = (name or "").strip()
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,60}", name) or name not in worlds():
        raise HTTPException(400, "choose one of the app's worlds")
    bucket().blob(SETTINGS).upload_from_string(json.dumps({"world": name}))
    return {"ok": True, "world": name}


def worlds():
    """The app's worlds, or [] when the app can't be reached."""
    try:
        req = urllib.request.Request(f"{ROOM_URL}/api/projects", headers=_headers("tools"))
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.loads(r.read()).get("projects", [])
    except Exception:
        return []


def call(bucket, kind, payload, title, timeout=280):
    """One model call through the app: kind "chat" (/chat/completions) or "images". Returns the
    provider's JSON; raises HTTPException with what went wrong."""
    w = world(bucket)
    if not w:
        raise HTTPException(400, NO_WORLD)
    req = urllib.request.Request(f"{ROOM_URL}/api/worlds/{urllib.parse.quote(w)}/ai/{kind}",
                                 data=json.dumps(payload).encode(), headers=_headers(title))
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        body = e.read()[:400].decode(errors="replace")
        try:
            body = json.loads(body).get("detail", body)
        except ValueError:
            pass
        raise HTTPException(502 if e.code >= 500 else e.code, f"{w}: {body}")
    except Exception as e:
        raise HTTPException(502, f"couldn't reach the app at {ROOM_URL}: {e}")
