"""Settings.

Global defaults come from .env (plain KEY=VALUE lines; real env vars win).
Each agent can override them in its agents/<name>.md frontmatter — see AgentConfig.
"""
import json
import os
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# Everything the app writes lives in one data folder, never in git: data/worlds, data/logs,
# data/state, data/debug. Each can be set by env (tests point them at a temp folder).
AGENTS_DIR = Path(os.environ.get("AGENTS_DIR") or ROOT / "agents")   # one file per agent: agents/<name>.md
SKILLS_DIR = Path(os.environ.get("SKILLS_DIR") or ROOT / "skills")   # a medium's know-how: skills/<tool>/<owner>_<kind>.md
TEAMS_DIR = Path(os.environ.get("TEAMS_DIR") or ROOT / "teams")      # which agents each tool uses: teams/<tool>.json
DATA_DIR = Path(os.environ.get("DATA_DIR") or ROOT / "data")
WORLDS_DIR = Path(os.environ.get("WORLDS_DIR") or DATA_DIR / "worlds")   # one folder per world: world.json · rules/ · input/ · bible/ · comic/
EXAMPLE_WORLD = ROOT / "examples" / "worlds" / "example"   # copied into an empty WORLDS_DIR (projects.seed_example)
# the folders inside a world - bible/ and comic/ - are named in projects.py
TOOLS_DIR = AGENTS_DIR / "tools"       # what an agent can call: one json schema per tool
LOGS_DIR = Path(os.environ.get("LOGS_DIR") or DATA_DIR / "logs")      # usage ledger
DEBUG_DIR = Path(os.environ.get("DEBUG_DIR") or DATA_DIR / "debug")   # last run's prompts and raw replies (app/intake.py)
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
    """Everything one agent needs to talk to its models, from its agents/<name>.md frontmatter.

    The frontmatter is committed: it holds the agent's tuning and, if it has one, its own model,
    never a host or a key. The host and key are the world's (app/aiconfig.py, set in the
    website); for_world() fills them in. A role with no model of its own uses the world's
    default for its tier (fast or thoughtful).
    """
    # chat
    model: str = None
    tier: str = "thoughtful"      # fast | thoughtful: which world default it uses when it names no model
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
    image_model: str = None
    image_size: str = None
    image_extra: dict = field(default_factory=dict)
    # filled in from the world by for_world(), never read from the agent's file, never shown or logged
    world: str = None
    base_url: str = None
    image_base_url: str = None
    api_key: str = field(default=None, repr=False)
    image_api_key: str = field(default=None, repr=False)
    key_source: str = None
    image_key_source: str = None

    FILE_KEYS = ()  # filled in below
    RESOLVED = ("world", "base_url", "image_base_url", "api_key", "image_api_key", "key_source", "image_key_source")
    # older agent fields: the world sets the host and key now, so these are dropped on load
    RETIRED = ("base_url", "api_key_env", "image_base_url", "image_api_key_env")

    @classmethod
    def load(cls, path):
        raw = json.loads(path.read_text()) if path.exists() else {}
        try:
            return cls.load_dict(raw)
        except ValueError as e:
            raise ValueError(f"{path.name}: {e}") from None

    @classmethod
    def load_dict(cls, raw):
        raw = {k: v for k, v in raw.items() if not k.startswith("_") and k not in cls.RETIRED}
        if raw.get("api_key") or raw.get("image_api_key"):
            raise ValueError("API keys don't belong in an agent's file: each world sets its key in its AI Config")
        raw.pop("api_key", None)
        raw.pop("image_api_key", None)
        unknown = set(raw) - set(cls.FILE_KEYS)
        if unknown:
            raise ValueError(f"unknown keys {sorted(unknown)}")
        cfg = cls(**{k: v for k, v in raw.items() if v is not None})
        return cfg.resolve()

    def resolve(self):
        if self.tier not in ("fast", "thoughtful"):
            raise ValueError(f"tier must be fast or thoughtful, got {self.tier!r}")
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
        self.image_size = self.image_size or env("IMAGE_SIZE", "1024x1024")
        return self

    def for_world(self, slug):
        """This config with the world's host, key and default models filled in."""
        from dataclasses import replace

        from . import aiconfig
        a = aiconfig.access(slug)
        base = a.base if a else aiconfig.endpoint(slug)
        key = a.key if a else None
        return replace(self, world=slug, base_url=base, image_base_url=base, api_key=key, image_api_key=key,
                       key_source="world" if key else None, image_key_source="world" if key else None,
                       model=self.model or aiconfig.model(slug, self.tier),
                       image_model=self.image_model or (aiconfig.model(slug, "art") if self.generate_images else None))

    @property
    def can_generate_images(self):
        return bool(self.generate_images and self.image_model)

    def public(self):
        """Safe to show and to record: no key values."""
        d = {k: v for k, v in asdict(self).items() if k not in ("api_key", "image_api_key")}
        d["api_key_set"] = bool(self.api_key)
        d["image_api_key_set"] = bool(self.image_api_key)
        return d


AgentConfig.FILE_KEYS = tuple(f.name for f in fields(AgentConfig) if f.name not in AgentConfig.RESOLVED)


# ---- every setting the room reads from the environment, in one list ----------------------
# (name, default, what it is, secret). The code still reads each one where it is used, with
# env(); this list is what /healthz shows, what startup logs, and what tests/test_settings.py
# holds every env() call and .env.example to, so a new setting can't go unlisted.
SETTINGS = [
    ("OPENAI_TEMPERATURE", "", "blank = not sent", False),
    ("OPENAI_MAX_TOKENS", "", "blank = provider default", False),
    ("OPENAI_TIMEOUT", "300", "seconds per call", False),
    ("SEND_IMAGES", "true", "send reference images to the model", False),
    ("AGENT_MAX_STEPS", "12", "model calls per agent turn", False),
    ("REFERENCES_MODE", "full", "full | list", False),
    ("IMAGE_SIZE", "1024x1024", "default image size", False),
    ("LETTERING_PT", "7.5", "ASCII previews: lettering size", False),
    ("PAGE_TRIM", "6.625x10.25", "page trim in inches", False),
    ("RENDER_WORKERS", "", "pages drawn at once", False),
    ("FINAL_WORKERS", "8", "pages lettered at once", False),
    ("LAYOUT_WORKERS", "8", "pages laid out at once", False),
    ("REVIEW_WORKERS", "8", "pages a chapter review looks at at once", False),
    ("TRANSLATE_WORKERS", "5", "chapters translated at once", False),
    ("S3_ENDPOINT", "", "object store; blank = plain files", False),
    ("S3_BUCKET", "writers-room", "bucket", False),
    ("S3_REGION", "us-east-1", "region", False),
    ("S3_ACCESS_KEY", "", "object store user", False),
    ("S3_SECRET_KEY", "", "object store password", True),
    ("S3_SYNC_SECONDS", "2", "ledger sync interval", False),
    ("OPENSEARCH_URL", "http://localhost:9200", "search index", False),
    ("SEARCH_INDEX", "writers-room", "the search index name; one per instance", False),
    ("OLLAMA_URL", "http://localhost:11434", "embedding server (optional)", False),
    ("EMBED_MODEL", "embeddinggemma", "embedding model", False),
    ("SHEETS_URL", "", "sheets container, proxied at /sheets", False),
    ("SHEETS_CHARACTERS", "", "tools/sheets/characters folder, if not the default", False),
    ("ART_URL", "", "Art Department container, proxied at /art", False),
    ("TOOL_URLS", "", "sprint tools' links: name=url,name=url (default: local ports)", False),
    ("GIT_SHA", "", "the commit this image was built from (set at build)", False),
    ("AGENTS_DIR", "", "agents folder, if not ./agents", False),
    ("SKILLS_DIR", "", "skills folder, if not ./skills", False),
    ("TEAMS_DIR", "", "teams folder, if not ./teams", False),
    ("DATA_DIR", "", "data folder, if not ./data", False),
    ("WORLDS_DIR", "", "worlds folder, if not data/worlds", False),
    ("LOGS_DIR", "", "logs folder, if not data/logs", False),
    ("DEBUG_DIR", "", "debug folder, if not data/debug", False),
    ("STATE_DIR", "", "job records and the worlds' locked keys, if not data/state", False),
    ("JOBS", "inline", "inline = long jobs run in the app; queue = the worker runs them", False),
    ("WORKER_GRACE", "140", "seconds the worker waits for jobs at work when stopped", False),
    ("WRITERS_ROOM_SECRET", "", "locks each world's API key (or WRITERS_ROOM_SECRET_FILE)", True),
    ("AUTH", "", "keycloak = sign-in and roles from compose.infra.yml; blank = everyone is an admin", False),
    ("TOOLS_TOKEN", "", "what the tools show the app when sign-in is on", True),
]


def settings_report():
    """Every setting with its value as resolved, secrets shown only as set or not."""
    out = {}
    for name, default, _what, secret in SETTINGS:
        value = env(name, default)
        out[name] = ("set" if value else "") if secret else value
    return out
