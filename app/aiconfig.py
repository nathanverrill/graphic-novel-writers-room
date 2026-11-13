"""Each world's AI Config: its OpenAI-compatible endpoint, its key, and its default models.

Set only in the website, per world (docs/plans/world-builder.md, "AI Config"). Nothing about an
AI endpoint comes from an env var or a config file. The rules:

- The key is kept encrypted in STATE_DIR/ai.sqlite, never in the world's folder, which is backed
  up and read by tools. The instance secret that encrypts it is WRITERS_ROOM_SECRET (or
  WRITERS_ROOM_SECRET_FILE, a Docker secret). Without it, no key can be saved or read.
- The key is never sent back to the browser: public() shows its last 4 characters.
- Changing the endpoint clears the key, so a key is never sent to a host it wasn't saved for.
- A key is tested when it is saved. A 401 or 403 later marks it invalid, and the world's banner
  asks for a new one.
"""
import base64
import hashlib
import json
import re
import sqlite3
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field

from . import config
from .jobs import STATE_DIR

DB = STATE_DIR / "ai.sqlite"
DEFAULT_ENDPOINT = "https://openrouter.ai/api/v1"
TIERS = ("art", "fast", "thoughtful")
DEFAULT_MODELS = {"art": "openai/gpt-image-2.5-sunburst",
                  "fast": "openai/gpt-5.6-luna",
                  "thoughtful": "anthropic/claude-opus-5.5"}
OK, MISSING, INVALID = "ok", "missing", "invalid"
# plain http only for a provider on this machine or this compose network (the mock, Ollama)
LOCAL_HOSTS = re.compile(r"^http://(localhost|127\.0\.0\.1|host\.docker\.internal|mock|ollama)(:\d+)?(/|$)")
_lock = threading.Lock()


class AIConfigError(ValueError):
    pass


@dataclass(frozen=True)
class Access:
    """What a call needs: the world's endpoint and key. Passed where a bare key used to go, so
    the key always travels with the host it was saved for. True when there is a key."""
    slug: str
    base: str
    key: str = field(repr=False)

    def __bool__(self):
        return bool(self.key)

    def headers(self):
        return {"Authorization": f"Bearer {self.key}"}


def request(a, path, payload, title):
    """A POST to the world's endpoint, with its key. `a` is an Access."""
    return urllib.request.Request(a.base + path, data=json.dumps(payload).encode(),
                                  headers={**a.headers(), "Content-Type": "application/json",
                                           "HTTP-Referer": "https://github.com/writers-room", "X-Title": title})


def image_path(base):
    """Where images are made: OpenRouter's /images, the OpenAI shape elsewhere."""
    return "/images" if "openrouter.ai" in base else "/images/generations"


def noticed(a, code):
    """Called with the HTTP status of a failed call: a refused key marks the world's key invalid."""
    if a and refused(code):
        mark_invalid(a.slug, f"the endpoint answered {code}")


# ---- storage ------------------------------------------------------------------------------

def _db():
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB)
    con.execute("""create table if not exists worlds (
        slug text primary key, endpoint text, key_enc text, key_last4 text,
        art_model text, fast_model text, thoughtful_model text,
        status text, status_note text, checked_at real)""")
    return con


def _row(slug):
    with _db() as con:
        con.row_factory = sqlite3.Row
        r = con.execute("select * from worlds where slug = ?", (slug,)).fetchone()
    return dict(r) if r else {"slug": slug}


def _write(slug, **cols):
    with _lock, _db() as con:
        con.execute("insert or ignore into worlds (slug) values (?)", (slug,))
        for k, v in cols.items():
            con.execute(f"update worlds set {k} = ? where slug = ?", (v, slug))


# ---- the instance secret ------------------------------------------------------------------

def _fernet():
    secret = config.env("WRITERS_ROOM_SECRET")
    if not secret:
        return None
    from cryptography.fernet import Fernet
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(secret.encode()).digest()))


def secret_set():
    return _fernet() is not None


def _encrypt(key):
    f = _fernet()
    if not f:
        raise AIConfigError("this instance has no secret to lock keys with: set WRITERS_ROOM_SECRET "
                            "(or WRITERS_ROOM_SECRET_FILE) where the app runs, then save the key again")
    return f.encrypt(key.encode()).decode()


def _decrypt(token):
    f = _fernet()
    if not (f and token):
        return None
    try:
        return f.decrypt(token.encode()).decode()
    except Exception:       # noqa: BLE001 - a key locked with another secret is no key
        return None


# ---- reading ------------------------------------------------------------------------------

def endpoint(slug):
    return (_row(slug).get("endpoint") or DEFAULT_ENDPOINT).rstrip("/")


def model(slug, tier):
    """The world's default model for a tier: art, fast or thoughtful."""
    if tier not in TIERS:
        raise AIConfigError(f"unknown tier {tier!r}: one of {', '.join(TIERS)}")
    return _row(slug).get(f"{tier}_model") or DEFAULT_MODELS[tier]


def status(slug):
    r = _row(slug)
    if not r.get("key_enc"):
        return MISSING
    if r.get("status") == INVALID:
        return INVALID
    if _decrypt(r["key_enc"]) is None:
        return INVALID          # locked with a secret this instance doesn't have
    return OK


def access(slug):
    """The world's Access, or None when it has no working key."""
    if status(slug) != OK:
        return None
    return Access(slug, endpoint(slug), _decrypt(_row(slug)["key_enc"]))


def require(slug):
    a = access(slug)
    if not a:
        raise AIConfigError("this world has no working API key: set one in its AI Config")
    return a


def public(slug):
    """Safe to show: never the key."""
    r = _row(slug)
    return {"endpoint": endpoint(slug), "default_endpoint": DEFAULT_ENDPOINT,
            "status": status(slug), "status_note": r.get("status_note") or "",
            "key_last4": r.get("key_last4") or "", "checked_at": r.get("checked_at"),
            "models": {t: model(slug, t) for t in TIERS}, "default_models": DEFAULT_MODELS,
            "secret_set": secret_set(), "is_openrouter": "openrouter.ai" in endpoint(slug)}


# ---- changing it --------------------------------------------------------------------------

def _clean_endpoint(url):
    url = (url or "").strip().rstrip("/")
    if not url:
        return DEFAULT_ENDPOINT
    if not (url.startswith("https://") or LOCAL_HOSTS.match(url)):
        raise AIConfigError("the endpoint must be https:// (plain http only for a provider on this machine)")
    return url


def _probe(base, key):
    """Is this key good at this endpoint? OpenRouter answers /key; others /models."""
    path = "/key" if "openrouter.ai" in base else "/models"
    req = urllib.request.Request(base + path, headers={"Authorization": f"Bearer {key}"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            raise AIConfigError("the endpoint didn't accept that key") from None
        raise AIConfigError(f"couldn't check the key (HTTP {e.code})") from None
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise AIConfigError(f"couldn't reach {base}: {getattr(e, 'reason', e)}") from None


def save(slug, endpoint_url=None, key=None, models=None):
    """Change the world's endpoint, key or default models. A new endpoint clears the key; a new
    key is tested before it is kept."""
    if endpoint_url is not None:
        new = _clean_endpoint(endpoint_url)
        if new != endpoint(slug):
            _write(slug, endpoint=new, key_enc=None, key_last4=None, status=MISSING,
                   status_note="the endpoint changed, so its key was cleared", checked_at=None)
    if key is not None:
        key = key.strip()
        if not key:
            clear_key(slug)
        else:
            _probe(endpoint(slug), key)
            _write(slug, key_enc=_encrypt(key), key_last4=key[-4:], status=OK, status_note="",
                   checked_at=time.time())
    for tier, name in (models or {}).items():
        if tier not in TIERS:
            raise AIConfigError(f"unknown tier {tier!r}")
        name = (name or "").strip()
        if len(name) > 200 or not re.fullmatch(r"[\w./:@+-]*", name):
            raise AIConfigError(f"that doesn't look like a model name: {name[:60]!r}")
        _write(slug, **{f"{tier}_model": name or None})
    return public(slug)


def clear_key(slug):
    _write(slug, key_enc=None, key_last4=None, status=MISSING, status_note="", checked_at=None)


def test(slug):
    """Check the saved key again now."""
    key = _decrypt(_row(slug).get("key_enc"))
    if not key:
        return public(slug)
    try:
        _probe(endpoint(slug), key)
        _write(slug, status=OK, status_note="", checked_at=time.time())
    except AIConfigError as e:
        mark_invalid(slug, str(e))
    return public(slug)


def mark_invalid(slug, why=""):
    """A 401 or 403 from the endpoint: the key no longer works. The banner asks for a new one."""
    if slug and _row(slug).get("key_enc"):
        _write(slug, status=INVALID, status_note=(why or "the endpoint turned the key away")[:300],
               checked_at=time.time())


def refused(status_code):
    """Whether an HTTP status means the key itself was turned away."""
    return status_code in (401, 403)


def balance(slug):
    """What's left on the key, where the endpoint says: OpenRouter's /key. None elsewhere."""
    a = access(slug)
    if not a or "openrouter.ai" not in a.base:
        return None
    try:
        data = (_probe(a.base, a.key) or {}).get("data") or {}
    except AIConfigError as e:
        if "didn't accept" in str(e):
            mark_invalid(slug, str(e))
        return {"error": str(e)}
    out = {"used": data.get("usage"), "limit": data.get("limit"), "remaining": data.get("limit_remaining")}
    if out["limit"] is None:            # no limit on the key: the account's credits are the limit
        try:
            req = urllib.request.Request(a.base + "/credits", headers=a.headers())
            with urllib.request.urlopen(req, timeout=20) as r:
                c = json.loads(r.read()).get("data") or {}
            if c.get("total_credits") is not None:
                out["remaining"] = round(c["total_credits"] - (c.get("total_usage") or 0), 4)
                out["credits"] = c["total_credits"]
        except (urllib.error.URLError, OSError, ValueError):
            pass
    return out
