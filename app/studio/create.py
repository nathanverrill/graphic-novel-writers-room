"""Create: the chat, and what is saved from it."""
import base64
import json
import re
import shutil
import time
from .. import projects, riff, usage
from . import core, locking, shelf

# ---- create: the chat, and what is saved from it ----------------------------------------------

CHAT_SYSTEM = """You are the creative partner of the showrunner of {title}, a graphic novel in the making.
The showrunner pastes and drops material in here and works it up with you, the way they would in any
chat: ideas, characters, the world, research, scenes. Their saved material, rules and character looks are above.

Be concrete and specific to this book. Keep replies tight: short paragraphs, plain words, no filler.
When asked to write or rewrite something, write the finished text itself, ready to save, not a
description of it. When asked for a character's look, write it as one paragraph an artist could draw
from: age, build, skin, face, hair, clothes and colors, signature details. Rules are binding: never
contradict them. Research is about the real world: keep it factual and say where you are unsure."""


def files(slug):
    out = []
    base = projects.campaign_dir(slug)
    for kind, sub in core.KINDS.items():
        d = base / sub
        for p in sorted(d.glob("*")) if d.is_dir() else []:
            if p.is_file() and not p.name.startswith("."):
                out.append({"kind": kind, "path": f"{sub}/{p.name}", "name": p.name, "size": p.stat().st_size,
                            "image": p.suffix.lower() in core.IMAGE_SUFFIXES})
    return out


def _path(slug, rel):
    sub, _, name = (rel or "").partition("/")
    if sub not in core.KINDS.values() or not name or "/" in name or name.startswith("."):
        raise ValueError("not a material, research or lock file")
    return projects.campaign_dir(slug) / sub / name


def read_file(slug, rel):
    p = _path(slug, rel)
    if not p.is_file():
        raise FileNotFoundError(rel)
    return p


def _context(slug, cap=150_000):
    """The saved material, research and locks, newest last, cut to fit."""
    parts = []
    for f in files(slug):
        if f["image"]:
            continue
        try:
            text = read_file(slug, f["path"]).read_text(errors="replace")
        except OSError:
            continue
        label = {"material": "MATERIAL", "research": "RESEARCH", "rule": "RULE (binding)"}[f["kind"]]
        parts.append(f"## {label}: {f['path']}\n\n{text[:40_000]}")
    for lk in locking.locks(slug):
        if lk["look"]:
            parts.append(f"## CHARACTER LOOK (art lock): {lk['name']}\n\n{lk['look']}")
    text = "\n\n".join(parts) or "(nothing saved yet)"
    return "# THE BOOK SO FAR\n\n" + text[-cap:]


def chat_history(slug):
    return core._load(slug, "chat.json", [])


def say(slug, text):
    text = (text or "").strip()
    if not text:
        raise ValueError("say something")
    key = riff._key(slug)
    hist = chat_history(slug)
    hist.append({"role": "user", "content": text[:60_000], "t": time.time()})
    msgs = [{"role": m["role"], "content": m["content"][:20_000]} for m in hist[-30:]]
    system = [{"type": "text", "text": _context(slug), "cache_control": {"type": "ephemeral"}},
              {"type": "text", "text": CHAT_SYSTEM.format(title=shelf.title(slug))}]
    t0 = time.time()
    reply, cost = riff._ask([{"role": "system", "content": system}] + msgs, key, max_tokens=8000)
    usage.ledger(slug, "studio", "chat", riff.MODEL, cost, time.time() - t0)
    hist.append({"role": "assistant", "content": reply, "t": time.time(), "cost": cost})
    core._save(slug, "chat.json", hist)
    return {"messages": hist, "cost": cost}


def clear_chat(slug):
    hist = chat_history(slug)
    if hist:
        (core._dir(slug) / f"chat-{time.strftime('%Y%m%d-%H%M%S')}.json").write_text(json.dumps(hist, indent=1))
    core._save(slug, "chat.json", [])
    return {"messages": []}


def _free_name(d, name, suffix):
    stem = re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-")[:60] or "untitled"
    p = d / f"{stem}{suffix}"
    i = 2
    while p.exists():
        p = d / f"{stem}-{i}{suffix}"
        i += 1
    return p


def save_text(slug, kind, name, text):
    if kind not in core.KINDS:
        raise ValueError(f"kind must be one of {', '.join(core.KINDS)}")
    text = (text or "").strip()
    if not text:
        raise ValueError("nothing to save")
    d = projects.campaign_dir(slug) / core.KINDS[kind]
    d.mkdir(exist_ok=True)
    p = _free_name(d, name, ".md")
    p.write_text(text + "\n")
    return {"path": f"{core.KINDS[kind]}/{p.name}", "files": files(slug)}


def save_image(slug, kind, name, data):
    if kind not in core.KINDS:
        raise ValueError(f"kind must be one of {', '.join(core.KINDS)}")
    suffix = "." + (name.rsplit(".", 1)[-1].lower() if "." in name else "png")
    if suffix not in core.IMAGE_SUFFIXES:
        raise ValueError("images must be png, jpg or webp")
    raw = base64.b64decode(data.split(",", 1)[-1])
    if len(raw) > 15_000_000:
        raise ValueError("that image is over 15 MB")
    d = projects.campaign_dir(slug) / core.KINDS[kind]
    d.mkdir(exist_ok=True)
    p = _free_name(d, name.rsplit(".", 1)[0], suffix)
    p.write_bytes(raw)
    return {"path": f"{core.KINDS[kind]}/{p.name}", "files": files(slug)}


def remove_file(slug, rel):
    """Moved aside, never deleted: data/worlds/<slug>/studio/removed/<time>-<name>."""
    p = read_file(slug, rel)
    to = core._dir(slug) / "removed"
    to.mkdir(exist_ok=True)
    shutil.move(str(p), to / f"{time.strftime('%Y%m%d-%H%M%S')}-{p.parent.name}-{p.name}")
    return {"files": files(slug)}


