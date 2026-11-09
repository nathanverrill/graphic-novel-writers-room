"""Settings.

Global defaults come from .env (plain KEY=VALUE lines; real env vars win).
Each role can override them in roles/<id>/agent.json — see AgentConfig.
"""
import json
import os
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# The data folders default to the checkout; each can be set by env, so the code and the
# book don't have to live in one folder (and tests can point at a temp one).
AGENTS_DIR = Path(os.environ.get("AGENTS_DIR") or ROOT / "agents")   # one folder per agent, plus agents.json
CAMPAIGNS_DIR = Path(os.environ.get("CAMPAIGNS_DIR") or ROOT / "campaigns")   # a campaign is a project: rules/ · input/ · preproduction/ · production/
# the desks inside a campaign - preproduction/ and production/ - are named in projects.py
TOOLS_DIR = AGENTS_DIR / "tools"       # what an agent can call: one json schema per tool
LOGS_DIR = Path(os.environ.get("LOGS_DIR") or ROOT / "logs")      # usage ledger
DEBUG_DIR = Path(os.environ.get("DEBUG_DIR") or ROOT / "debug")   # last run's prompts and raw replies (app/intake.py)
PRICING_FILE = ROOT / "pricing.json"
REFERENCE_MODES = ("full", "list")


def load_env(path=ROOT / ".env"):
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key.strip(), value)


load_env()


def env(name, default=""):
    """A setting: NAME, or the contents of the file NAME_FILE names (Docker / Secret Manager
    secrets mounted as files, e.g. OPENAI_API_KEY_FILE=/run/secrets/openai), or the default."""
    value = os.environ.get(name)
    if value is None and os.environ.get(name + "_FILE"):
        try:
            value = Path(os.environ[name + "_FILE"]).read_text().strip()
        except OSError:
            value = None
    return default if value is None else value


def env_float(name):
    v = env(name)
    return float(v) if v else None


def env_int(name):
    v = env(name)
    return int(v) if v else None


@dataclass
class AgentConfig:
    """Everything one agent needs to talk to its models, from roles/<id>/agent.json.

    agent.json is committed: it holds the role's provider, model and tuned defaults,
    never a key. A null (or missing) value falls back to the .env default.

    Keys are looked up per provider (app/keys.py, set in the UI), or from the env
    var named by api_key_env. Only an agent on the default provider falls back to
    OPENAI_API_KEY, so a key is never sent to a host it wasn't saved for.
    """
    # chat
    base_url: str = None
    api_key_env: str = None
    model: str = None
    temperature: float = None
    max_tokens: int = None
    thinking_budget: int = None   # cap on a reasoning model's thinking tokens (None = the provider's default; 0 = as little as it allows)
    max_steps: int = None
    timeout: int = None
    send_images: bool = None
    extra: dict = field(default_factory=dict)   # merged into the request body, e.g. {"top_p": 0.9}
    references: str = None   # for a role that reads the library — "full": the files go in the prompt; "list": names only, read on demand
    tools: list = None       # tools from agents/tools/ this agent may call (None = all it can use)
    # ASCII Artist
    min_density: float = None     # share of a panel's free cells that must be inked (default 0.25)
    refine_passes: int = None     # "look at it and improve it" passes per panel (default 1)
    parallel: int = None          # panels drawn at once (default 3)
    # images
    generate_images: bool = False
    image_base_url: str = None
    image_api_key_env: str = None
    image_model: str = None
    image_size: str = None
    image_extra: dict = field(default_factory=dict)
    # resolved at load time, never read from agent.json, never shown or logged
    api_key: str = field(default=None, repr=False)
    image_api_key: str = field(default=None, repr=False)
    key_source: str = None
    image_key_source: str = None

    FILE_KEYS = ()  # filled in below

    @classmethod
    def load(cls, path):
        raw = json.loads(path.read_text()) if path.exists() else {}
        try:
            return cls.load_dict(raw)
        except ValueError as e:
            raise ValueError(f"{path.name}: {e}") from None

    @classmethod
    def load_dict(cls, raw):
        raw = {k: v for k, v in raw.items() if not k.startswith("_")}  # "_note" keys are comments
        if raw.get("api_key") or raw.get("image_api_key"):
            raise ValueError("API keys don't belong in agent.json — set them in the UI (they're saved per provider)")
        raw.pop("api_key", None)
        raw.pop("image_api_key", None)
        unknown = set(raw) - set(cls.FILE_KEYS)
        if unknown:
            raise ValueError(f"unknown keys {sorted(unknown)}")
        cfg = cls(**{k: v for k, v in raw.items() if v is not None})
        return cfg.resolve()

    @staticmethod
    def _key(url, key_env, fallback_env=None):
        """(key, source) for a provider: named env var, then the saved key, then a fallback env var."""
        from . import keys
        if key_env:
            return env(key_env) or None, f"env:{key_env}"
        saved = keys.get(url)
        if saved:
            return saved, "saved"
        if fallback_env and env(fallback_env):
            return env(fallback_env), f"env:{fallback_env}"
        return None, None

    def resolve(self):
        default_base = env("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
        own_provider = self.base_url is not None
        self.base_url = (self.base_url or default_base).rstrip("/")
        self.api_key, self.key_source = self._key(
            self.base_url, self.api_key_env, None if own_provider else "OPENAI_API_KEY")
        self.model = self.model or env("OPENAI_MODEL", "gpt-4o")
        if self.temperature is None:
            self.temperature = env_float("OPENAI_TEMPERATURE")
        if self.max_tokens is None:
            self.max_tokens = env_int("OPENAI_MAX_TOKENS")
        self.max_steps = self.max_steps or env_int("AGENT_MAX_STEPS") or 12
        self.timeout = self.timeout or env_int("OPENAI_TIMEOUT") or 300
        if self.send_images is None:
            self.send_images = env("SEND_IMAGES", "true").lower() in ("1", "true", "yes")
        self.references = self.references or env("REFERENCES_MODE", "full")
        if self.references not in REFERENCE_MODES:
            raise ValueError(f"references must be one of {REFERENCE_MODES}, got {self.references!r}")

        if self.image_base_url:                       # its own image host
            self.image_base_url = self.image_base_url.rstrip("/")
            self.image_api_key, self.image_key_source = self._key(self.image_base_url, self.image_api_key_env)
        elif env("IMAGE_BASE_URL"):                   # the global image host
            self.image_base_url = env("IMAGE_BASE_URL").rstrip("/")
            self.image_api_key, self.image_key_source = self._key(
                self.image_base_url, self.image_api_key_env, "IMAGE_API_KEY")
        else:                                         # same host as chat: same key
            self.image_base_url = self.base_url
            if self.image_api_key_env:
                self.image_api_key, self.image_key_source = self._key(self.image_base_url, self.image_api_key_env)
            else:
                self.image_api_key, self.image_key_source = self.api_key, self.key_source
        self.image_model = self.image_model or env("IMAGE_MODEL") or None
        self.image_size = self.image_size or env("IMAGE_SIZE", "1024x1024")
        return self

    @property
    def can_generate_images(self):
        return bool(self.generate_images and self.image_model)

    def public(self):
        """Safe to show and to record: no key values."""
        d = {k: v for k, v in asdict(self).items() if k not in ("api_key", "image_api_key")}
        d["api_key_set"] = bool(self.api_key)
        d["image_api_key_set"] = bool(self.image_api_key)
        return d


AgentConfig.FILE_KEYS = tuple(f.name for f in fields(AgentConfig)
                              if f.name not in ("api_key", "image_api_key", "key_source", "image_key_source"))


# ---- every setting the room reads from the environment, in one list ----------------------
# (name, default, what it is, secret). The code still reads each one where it is used, with
# env(); this list is what /healthz shows, what startup logs, and what tests/test_settings.py
# holds every env() call and .env.example to, so a new setting can't go unlisted.
SETTINGS = [
    ("OPENAI_BASE_URL", "https://api.openai.com/v1", "chat provider, any OpenAI-compatible URL", False),
    ("OPENAI_API_KEY", "", "key for the default provider (keys saved in the UI win)", True),
    ("OPENAI_MODEL", "gpt-4o", "default chat model", False),
    ("OPENAI_TEMPERATURE", "", "blank = not sent", False),
    ("OPENAI_MAX_TOKENS", "", "blank = provider default", False),
    ("OPENAI_TIMEOUT", "300", "seconds per call", False),
    ("SEND_IMAGES", "true", "send reference images to the model", False),
    ("AGENT_MAX_STEPS", "12", "model calls per agent turn", False),
    ("REFERENCES_MODE", "full", "full | list", False),
    ("IMAGE_MODEL", "", "default image model", False),
    ("IMAGE_SIZE", "1024x1024", "default image size", False),
    ("IMAGE_BASE_URL", "", "image host, if not the chat host", False),
    ("IMAGE_API_KEY", "", "key for IMAGE_BASE_URL", True),
    ("OPENROUTER_API_KEY", "", "OpenRouter key for the renderer", True),
    ("LETTERING_PT", "7.5", "ASCII previews: lettering size", False),
    ("PAGE_TRIM", "6.625x10.25", "page trim in inches", False),
    ("RENDER_WORKERS", "", "pages drawn at once", False),
    ("FINAL_WORKERS", "8", "pages lettered at once", False),
    ("S3_ENDPOINT", "", "object store; blank = plain files", False),
    ("S3_BUCKET", "writers-room", "bucket", False),
    ("S3_REGION", "us-east-1", "region", False),
    ("S3_ACCESS_KEY", "", "object store user", False),
    ("S3_SECRET_KEY", "", "object store password", True),
    ("S3_SYNC_SECONDS", "2", "ledger sync interval", False),
    ("OPENSEARCH_URL", "http://localhost:9200", "search index", False),
    ("OLLAMA_URL", "http://localhost:11434", "embedding server (optional)", False),
    ("EMBED_MODEL", "embeddinggemma", "embedding model", False),
    ("SHEETS_URL", "", "sheets container, proxied at /sheets", False),
    ("SHEETS_CHARACTERS", "", "sheets/characters folder, if not the default", False),
    ("ART_URL", "", "Art Department container, proxied at /art", False),
    ("TOOL_URLS", "", "sprint tools' links: name=url,name=url (default: local ports)", False),
    ("GIT_SHA", "", "the commit this image was built from (set at build)", False),
    ("AGENTS_DIR", "", "agents folder, if not ./agents", False),
    ("CAMPAIGNS_DIR", "", "campaigns folder, if not ./campaigns", False),
    ("LOGS_DIR", "", "logs folder, if not ./logs", False),
    ("DEBUG_DIR", "", "debug folder, if not ./debug", False),
    ("SECRETS_DIR", "", "saved keys folder, if not ./secrets", False),
    ("STATE_DIR", "", "job records folder, if not ./state", False),
]


def settings_report():
    """Every setting with its value as resolved, secrets shown only as set or not."""
    out = {}
    for name, default, _what, secret in SETTINGS:
        value = env(name, default)
        out[name] = ("set" if value else "") if secret else value
    return out
