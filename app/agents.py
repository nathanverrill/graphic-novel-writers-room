"""An agent is one file, agents/<name>.md (docs/plans/world-builder.md, "Agents"):

    ---
    name: director
    title: Director
    description: what the agent is for; sent to the model as its mission
    tags: [director]          categories, for the Agents page: one agent can sit in many
    tier: thoughtful          fast | thoughtful: which world default it uses when it names no model
    model: null               its own model, over the tier (a world can override it, review.py)
    reads: [brief.md, ...]    the room's files it is given
    outputs: [brief.md, ...]  the files it writes
    settings: {...}           its tuning: temperature, max_tokens, tools... (AgentConfig)
    why: ...                  why it is tuned the way it is, for whoever edits the file
    ---
    The agent's own brief: who they are and what they deliver.

    agents/<name>_<kind>.png  reference images, sent to the model with its brief

Flags in the frontmatter, all optional:
    context: minimal   the agent gets only its own file, its skills and its `reads`
                       (no shared skills, no tools to browse the room)
    library: true      reads the world's material: rules/, input/, drafts/, references/. Only
                       intake does; everyone else knows the book through the room's own files
    pipeline: intake   run by a named pipeline instead of the agent tool loop (app/intake.py)
    page_art: true     is sent the showrunner's uploaded page art (the Letterer)
    lettered_art: true is sent the lettered renders (the Press Check)
    pages_only: true   reads the script as its audience does (the Analyst)
    briefing: x.md     a file in the world's rules/ it is given as well

A medium's know-how is a skill, never part of the agent: skills/<tool>/<owner>_<kind>.md. A tool
says which agents it uses, and what each is given, in its team file, teams/<tool>.json:

    "shared": [skills every agent on the team gets, unless its context is minimal]
    "agents": {"writer_a": ["comic/writers_role", ..., "writer_a"], ...}
              in order; a bare name is that agent's own file. An agent not listed gets its own file.
    "phases": who runs in which phase, in which order (phases.py)

skills/comic/shared_deck.txt and shared_words.txt are the provocation deck, drawn from by the
`provoke` tool (see random_entry). Files in git are the truth; the Agents page edits them.
"""
import json
import re
import random
from dataclasses import dataclass, field

import yaml

from .config import AGENTS_DIR, SKILLS_DIR, TEAMS_DIR, TOOLS_DIR, AgentConfig

IMAGE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
               ".webp": "image/webp", ".gif": "image/gif"}
TEAM = "comic"           # the writers' room's team: the one tool in the core today
READER = "reader"        # the tag that makes an agent read as the audience: the pages only
DECK, WORDS = "comic/shared_deck.txt", "comic/shared_words.txt"
FRONT = re.compile(r"\A---\n(.*?)\n---\n", re.S)


def read_agent_file(path):
    """(frontmatter dict, body) of an agents/<name>.md."""
    text = path.read_text()
    m = FRONT.match(text)
    if not m:
        raise ValueError(f"{path.name}: no frontmatter (--- name: ... ---)")
    return yaml.safe_load(m.group(1)) or {}, text[m.end():]


def write_agent_file(path, front, body):
    path.write_text("---\n" + yaml.safe_dump(front, sort_keys=False, allow_unicode=True, width=100, default_flow_style=None)
                    + "---\n" + body)


def load_team(name=TEAM):
    path = TEAMS_DIR / f"{name}.json"
    return json.loads(path.read_text()) if path.exists() else {"shared": [], "agents": {}, "phases": []}


@dataclass
class Role:
    id: str
    title: str
    mission: str
    reads: list = field(default_factory=list)
    outputs: list = field(default_factory=list)
    tags: list = field(default_factory=list)
    context: str = "full"
    library: bool = False    # reads the showrunner's material (the Script Coordinator)
    pipeline: str = None     # run by a named pipeline instead of the tool loop, e.g. "intake"
    page_art: bool = False   # is sent the showrunner's uploaded page art (the Letterer)
    lettered_art: bool = False   # is sent the lettered renders, as composited (the Press Check)
    pages_only: bool = False     # reads the script as its audience does, without being one of the readers (the Analyst)
    briefing: str = None         # a file in the world's rules/ this role is given as well, e.g. "stakeholders.md"

    @classmethod
    def from_file(cls, path):
        front, _body = read_agent_file(path)
        if front.get("name") != path.stem:
            raise ValueError(f"{path.name}: name is {front.get('name')!r}, the file says {path.stem!r}")
        known = {f for f in cls.__dataclass_fields__} - {"id", "title", "mission"}
        return cls(id=path.stem, title=front.get("title") or path.stem, mission=front.get("description") or "",
                   **{k: v for k, v in front.items() if k in known and v is not None})

    @property
    def minimal(self):
        return self.context == "minimal"

    @property
    def reader(self):
        """Reads as the audience: the pages only (app/readers.py), plus rules/reader.md. Any agent
        tagged reader, and any marked pages_only (the Analyst)."""
        return READER in self.tags or self.pages_only

    @property
    def path(self):
        return AGENTS_DIR / f"{self.id}.md"

    config_path = path

    def body(self):
        return read_agent_file(self.path)[1]

    def config(self, slug=None):
        """Its frontmatter's model, tier and settings; with a world, its host, key and default
        models filled in."""
        try:
            cfg = AgentConfig.load_dict(self.raw_config())
        except ValueError as e:
            raise ValueError(f"{self.path.name}: {e}") from None
        return cfg.for_world(slug) if slug else cfg

    def raw_config(self):
        """The frontmatter as AgentConfig reads it: model, tier and settings, with why as a note."""
        front, _ = read_agent_file(self.path)
        raw = {"model": front.get("model"), "tier": front.get("tier") or "thoughtful",
               **(front.get("settings") or {})}
        if front.get("why"):
            raw["_why"] = front["why"]
        return raw

    def settings(self):
        """The settings form's fields. The host and key are the world's, never here."""
        raw = self.raw_config()
        out = {k: raw.get(k) for k in EDITABLE}
        out["notes"] = {k[1:]: v for k, v in raw.items() if k.startswith("_")}
        return out

    def save_settings(self, changes):
        """Merge form changes into the frontmatter. Missing fields are left alone; "" or null
        means "use the default". A host or a key is refused: those are each world's."""
        changes = dict(changes)
        for name in ("api_key", "image_api_key", *AgentConfig.RETIRED):
            if changes.pop(name, None) not in (None, ""):
                raise ValueError(f"{name} is set per world, in its AI Config, not on an agent")
        raw = {k: v for k, v in self.raw_config().items() if not k.startswith("_")}
        for name, value in changes.items():
            if name not in EDITABLE:
                raise ValueError(f"unknown setting {name!r}")
            raw[name] = _coerce(name, value)
        AgentConfig.load_dict(raw)   # validates before anything is written
        front, body = read_agent_file(self.path)
        front["model"] = raw.pop("model", None)
        front["tier"] = raw.pop("tier", None) or "thoughtful"
        front["settings"] = raw
        write_agent_file(self.path, front, body)
        return self.settings()

    def to_dict(self):
        d = {**self.__dict__, "assets": assets(self), "config": None, "config_error": None,
             "config_file": self.path.name, "settings": self.settings(), "tools": []}
        try:
            d["config"] = self.config().public()
            d["tools"] = self.tool_names()
        except (ValueError, TypeError) as e:
            d["config_error"] = str(e)
        return d

    def tool_names(self):
        """What this agent may call — the same list the model is offered."""
        from .agent import tools_for
        return [t["function"]["name"] for t in tools_for(self, self.config())]


EDITABLE = {
    "model": str, "tier": str,
    "temperature": float, "max_tokens": int, "thinking_budget": int, "max_steps": int, "timeout": int,
    "send_images": bool, "extra": dict, "references": str, "tools": list,
    "min_density": float, "refine_passes": int, "parallel": int,
    "generate_images": bool, "image_model": str, "image_size": str, "image_extra": dict,
}


def _coerce(key, value):
    kind = EDITABLE[key]
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    try:
        if kind is bool:
            return value if isinstance(value, bool) else str(value).lower() in ("1", "true", "yes", "on")
        if kind is dict:
            value = json.loads(value) if isinstance(value, str) else value
            if not isinstance(value, dict):
                raise ValueError
            return value
        if kind is list:
            if isinstance(value, str):
                value = [v.strip() for v in re.split(r"[,\n]", value) if v.strip()]
            if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
                raise ValueError
            return value or None
        if kind is str:
            return str(value).strip()
        return kind(value)
    except (ValueError, TypeError):
        raise ValueError(f"{key}: expected {kind.__name__}, got {value!r}") from None


def load_roles():
    """Every agent: agents/*.md, in the order the team lists them, then the rest by name."""
    order = list(load_team()["agents"])
    paths = sorted(AGENTS_DIR.glob("*.md"), key=lambda p: (order.index(p.stem) if p.stem in order else len(order), p.stem))
    return [Role.from_file(p) for p in paths]


def get_role(role_id):
    if not re.fullmatch(r"[a-z0-9_]+", role_id or "") or not (AGENTS_DIR / f"{role_id}.md").is_file():
        raise KeyError(role_id)
    return Role.from_file(AGENTS_DIR / f"{role_id}.md")


def given(role, team=None):
    """What the agent is given, in order: [(label, path, is its own file)]. Labels are what the
    model sees as each guide's heading."""
    team = team or load_team()
    seq = ([] if role.minimal else list(team.get("shared") or [])) + list(team["agents"].get(role.id) or [role.id])
    out = []
    for ref in seq:
        if "/" in ref:
            out.append((f"{ref}.md", SKILLS_DIR / f"{ref}.md", False))
        else:
            out.append((f"agents/{ref}.md", AGENTS_DIR / f"{ref}.md", True))
    return out


def images_of(role):
    return sorted(p for p in AGENTS_DIR.glob(f"{role.id}_*") if p.suffix.lower() in IMAGE_TYPES)


def assets(role):
    """The guide labels and image names an agent is given, for the Agents page."""
    return {"guides": [label for label, _, _ in given(role)], "images": [p.name for p in images_of(role)]}


def guide_text(role, label):
    """One guide's text by its label, or None if the agent isn't given it."""
    for lab, path, own in given(role):
        if lab == label:
            return read_agent_file(path)[1] if own else path.read_text()
    return None


def own_skill(role, kind):
    """The text of skills/<tool>/<role>_<kind> in the agent's team list, e.g. own_skill(sc,
    "synthesis.md"), or "" when it has none."""
    for label, path, own in given(role):
        if not own and label.rpartition("/")[2] == f"{role.id}_{kind}" and path.is_file():
            return path.read_text()
    return ""


def kind_of(role, label):
    """"bible/script_coordinator_synthesis.md" -> "synthesis.md" for that agent's own skills."""
    return label.rpartition("/")[2].removeprefix(f"{role.id}_")


def gather_context(role, log=lambda msg: None):
    """Collect guide text and images for a role: its team's shared skills, its own file and
    its skills. Returns (guides: [(label, text)], images: [(label, mime, bytes)])."""
    guides = []
    for label, path, own in given(role):
        if not path.is_file():
            log(f"{label}: missing, skipped")
            continue
        guides.append((label, read_agent_file(path)[1] if own else path.read_text()))
    images = [(f"agents/{p.name}", IMAGE_TYPES[p.suffix.lower()], p.read_bytes()) for p in images_of(role)]
    return guides, images


def _lines(path):
    if not path.exists():
        return []
    return [l.strip() for l in path.read_text().splitlines() if l.strip() and not l.startswith("#")]


def random_entry(targets, cards=3):
    """Random sparks drawn in code, not by the model: cards, 1 word, 1 target, from the
    room's shared deck. Returns None when there is no deck to draw from."""
    deck = _lines(SKILLS_DIR / DECK)
    if not deck:
        return None
    words = _lines(SKILLS_DIR / WORDS)
    return {
        "cards": random.sample(deck, max(1, min(cards, len(deck)))),
        "word": random.choice(words) if words else None,
        "target": random.choice(targets) if targets else None,
    }


# ---- tools: one json schema per file, in agents/tools/ ---------------------

def load_tools():
    """{name: schema} from agents/tools/*.json. The filename is the tool's name, and keys
    starting with "_" are comments for whoever edits the file, not sent to the model."""
    out = {}
    if not TOOLS_DIR.is_dir():
        return out
    for path in sorted(TOOLS_DIR.glob("*.json")):
        try:
            body = json.loads(path.read_text())
        except ValueError as e:
            raise ValueError(f"agents/tools/{path.name}: {e}") from None
        body = {k: v for k, v in body.items() if not k.startswith("_")}
        out[path.stem] = {"type": "function", "function": {"name": path.stem, **body}}
    return out
