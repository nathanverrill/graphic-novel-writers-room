"""Who is asking, and what they may do (docs/plans/world-builder.md, step 5).

With AUTH=keycloak the app sits behind compose.infra.yml's Caddy and oauth2-proxy, which
sign people in with Keycloak and hand the app who they are in X-Auth-Request-User / -Email
and their roles in X-Auth-Request-Groups ("role:world-builder:editor"). Caddy strips those
headers from what a browser sends, so only oauth2-proxy's answer reaches the app. Each
person has one of three roles, the highest they hold:

    viewer   reads everything: worlds, bibles, pages, backstage. Changes nothing (GET only).
    editor   works on worlds: writes, runs the room, draws, letters, uses the tools.
    admin    also opens each world's AI Config: its endpoint, key and models.

A signed-in person with no role is a viewer. The tools (tools/compose.yml) reach the app
inside the network, not through Caddy; they show TOOLS_TOKEN in X-Tools-Token and count as
an editor.

Without AUTH (a laptop, CI) everyone who reaches the app is an admin: compose.yml binds it to
127.0.0.1.
"""
import hmac

from .config import env

ROLES = ("viewer", "editor", "admin")
READS = ("GET", "HEAD", "OPTIONS")
OPEN = ("/healthz", "/static/", "/favicon")      # no sign-in needed: the container's health, the page assets
LOCAL = {"user": "local", "email": "", "role": "admin", "auth": False}


def mode():
    return (env("AUTH") or "").strip().lower()


def person(headers):
    """{"user", "email", "role", "auth"} for a request's headers, or None when no one is signed in."""
    if mode() != "keycloak":
        return LOCAL
    token = env("TOOLS_TOKEN") or ""
    shown = headers.get("x-tools-token") or ""
    if token and shown and hmac.compare_digest(token, shown):
        return {"user": "tools", "email": "", "role": "editor", "auth": True}
    user = headers.get("x-auth-request-user") or headers.get("x-auth-request-email")
    if not user:
        return None
    held = {g.strip().split(":")[-1] for g in (headers.get("x-auth-request-groups") or "").split(",") if g.strip()}
    role = next((r for r in reversed(ROLES) if r in held), "viewer")
    return {"user": user, "email": headers.get("x-auth-request-email") or "", "role": role, "auth": True}


def admin_only(path):
    """Each world's AI Config: its page and its API."""
    parts = path.strip("/").split("/")
    return (len(parts) >= 3 and parts[0] == "worlds" and parts[2] == "ai") \
        or (len(parts) >= 4 and parts[:2] == ["api", "projects"] and parts[3] == "ai") \
        or path.rstrip("/") == "/ai"


def allowed(who, method, path):
    """None when the request may go ahead, else (status, why)."""
    if path.startswith(OPEN):
        return None
    if who is None:
        return 401, "sign in first"
    if admin_only(path) and who["role"] != "admin":
        return 403, "only an admin opens a world's AI Config"
    if method not in READS and who["role"] == "viewer":
        return 403, "you can look, not change: ask an admin for the editor role"
    return None


def can(who, role):
    return who is not None and ROLES.index(who["role"]) >= ROLES.index(role)
