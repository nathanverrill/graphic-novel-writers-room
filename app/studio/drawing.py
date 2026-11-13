"""An undrawn page: lay it out, then draw it."""
import json
import os
import re
import threading
import time
from .. import jobs, projects, render, riff, thumbnails, usage
from ..agents import get_role
from . import onepage, shelf

# ---- an undrawn page: lay it out, then draw it -------------------------------------------------

DRAW_SECONDS = 120      # a page's draw, check and lettering when the book has no timings yet
_layout_jobs = jobs.JobTable("studio.layout")

LAYOUT_ASK = """You are the layout artist of {title}. Lay out page {n} only, as one ```layout block of JSON.

{rules}

Hard rules:
- Every balloon, caption and sound effect carries the script's words EXACTLY - same spelling, punctuation
  and capitals. Never add, cut, merge or reword a line. Speakers are the names the script uses.
- Every line of dialogue and caption on the script's page appears, in the script's order.
- "page": {n}, "side": "{side}".
- Match the neighbouring pages' manner: the same kind of panel descriptions, the same characters' looks.
- Reply with the block only."""


def _layout_rules():
    try:
        role = get_role("layout").body()
    except (KeyError, ValueError, OSError):
        role = ""
    i = role.find("# The layout block")
    rules = role[i:] if i >= 0 else role
    return rules.split('- "file" is one of')[0].strip()


def _norm(t):
    t = str(t).replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"')
    return " ".join(t.lower().split())


def _layout_block(md, n):
    for m in thumbnails.LAYOUT_RE.finditer(md or ""):
        try:
            if int(json.loads(re.sub(r",(\s*[\]}])", r"\1", m.group(1))).get("page", 0)) == n:
                return m.group(1).strip()
        except ValueError:
            continue
    return ""


@jobs.in_worker
def lay_out_page(slug, n):
    """Write page n's layout from its script page, in the manner of the pages around it, and add it
    to layouts.md. The words are checked against the script; a layout that changes them is not kept."""
    if any(s["page"] == n for s in render.book(slug)):
        raise ValueError(f"page {n} is already laid out")
    script = onepage._script_of(slug, n)
    if script.startswith("(no script"):
        raise ValueError(f"page {n} has no script yet")
    jk = (slug, n)
    if (_layout_jobs.get(jk) or {}).get("state") == "running":
        raise ValueError("this page is already being laid out")
    key = riff._key(slug)
    _layout_jobs[jk] = {"state": "running", "started": time.time()}
    md = projects.read_artifact(slug, "layouts.md") or ""
    near = sorted({s["page"] for s in render.book(slug)}, key=lambda p: abs(p - n))[:2]
    side = "right" if n % 2 else "left"
    system = LAYOUT_ASK.format(title=shelf.title(slug), n=n, side=side, rules=_layout_rules())
    parts = [f"## The script's page {n}\n\n{script}"]
    parts += [f"## Page {p}'s layout, for its manner\n\n```layout\n{_layout_block(md, p)}\n```" for p in sorted(near)]
    for name in ("characters.md", "world.md"):
        text = projects.read_artifact(slug, name, desk=projects.PRE) or projects.read_artifact(slug, name) or ""
        if text:
            parts.append(f"## {name}\n\n{text[:12000]}")
    msgs = [{"role": "system", "content": system}, {"role": "user", "content": "\n\n".join(parts)}]
    threading.Thread(target=_lay_out, args=(slug, n, script, msgs, key, side), daemon=True).start()
    return onepage.page_state(slug, n)


def _lay_out(slug, n, script, msgs, key, side):
    jk, t0, spent = (slug, n), time.time(), 0.0
    try:
        for _ in range(2):
            reply, cost = riff._ask(msgs, key, max_tokens=6000)
            spent += cost or 0
            specs, errors = thumbnails.parse_layouts(reply if "```layout" in reply else f"```layout\n{reply}\n```")
            if not specs:
                problem = "; ".join(errors) or "no layout block"
            else:
                spec = {**specs[0], "page": n, "side": specs[0].get("side") or side}
                said = _norm(script)
                changed = [i.get("text", "") for i in spec.get("items") or []
                           if i.get("type") in thumbnails.LETTERING and _norm(i.get("text", "")) not in said]
                problem = ("these words aren't the script's: " + " | ".join(changed)) if changed else ""
            if not problem:
                break
            msgs += [{"role": "assistant", "content": reply},
                     {"role": "user", "content": f"Not kept - {problem}. Write the block again with the script's exact words."}]
        else:
            raise ValueError(f"the layout wasn't kept: {problem}")
        _add_layout(slug, n, spec)
        usage.ledger(slug, "studio", "page-layout", riff.MODEL, spent, time.time() - t0, page=n)
        _layout_jobs[jk] = {"state": "done", "cost": spent}
    except Exception as e:      # noqa: BLE001 - shown on the page
        _layout_jobs[jk] = {"state": "failed", "error": str(e)[:300]}


def _add_layout(slug, n, spec):
    """Page n's block into layouts.md, in page order. The file keeps its time, so a run does not
    take the new page for a change to every drawn page and redraw them."""
    path = projects.project_dir(slug) / "layouts.md"
    md = path.read_text() if path.is_file() else f"# {shelf.title(slug)} — Layouts\n"
    section = f"## Page {n} ({spec['side']})\n\n```layout\n{json.dumps(spec, ensure_ascii=False, indent=1)}\n```\n\n"
    later = [m for m in re.finditer(r"^## Page (\d+)\b", md, re.M) if int(m.group(1)) > n]
    md = md[:later[0].start()] + section + md[later[0].start():] if later else md.rstrip("\n") + "\n\n" + section
    times = path.stat() if path.is_file() else None
    projects.write_artifact(slug, "layouts.md", md)
    if times:
        os.utime(path, (times.st_atime, times.st_mtime))


def draw_page(slug, n):
    """Draw one laid-out page that isn't drawn yet - the same draw, check and lettering as a run."""
    from .. import easy
    if shelf._art(slug, "art", n).is_file():
        raise ValueError("the page is drawn - say what should change in the chat instead")
    if not any(s["page"] == n for s in render.book(slug)):
        raise ValueError(f"page {n} isn't laid out yet")
    if (onepage._fix_jobs.get((slug, n)) or {}).get("state") == "running":
        raise ValueError("this page is being drawn")
    easy.draw(slug, [n])
    return onepage.page_state(slug, n)
