"""Suggested words for one page: fewer, shorter balloons that leave to the drawing what it already
shows. One look at the drawn page (no words on it) and its script words; kept per page until the
words or the art change, so a page costs one call. Applying a suggestion replaces the page's words
all at once and saves it as the page's next version (proof.save), never approved.

    renders/<tag>/suggestions/pNN.json   {"key": ..., "lines": [...], "why": ..., "items": [...], "t": ...}
"""
import hashlib
import json
import time

from . import artcheck, lettering, prompts, proof, render, usage

MODEL = artcheck.CONFIRM_MODEL
WORDS = ("balloon", "whisper", "thought", "shout", "caption", "location", "screen", "sign", "headline")

ASK = """You edit the words of a graphic novel. Image 1 is page {page} as drawn, with no words on it yet.
Below are the words the script puts on this page. On a comic page the drawing tells most of the
story; the words carry only what the pictures can't. Suggest the words this page should have.

- Only cut, shorten, merge or reword the lines below. Never add a line: every line you give comes
  from one of them ("from" is its item number; a merged line takes the first one's number).
- Fewer words than now, always. Keep every story beat a reader needs, who says it, and each
  speaker's voice.
- Cut what the drawing already shows, anything said twice, and captions that describe the picture.
  Screens and signs: keep only what the reader must read; never write text onto blank screens.
- Keep balloons short: most under 12 words, at most two in a panel. Keep a location header unless
  the page doesn't need it. Never so few words that the page stops making sense.

The panels:
{panels}

The words now, in reading order:
{lines}

The page before ends: {before}
The page after starts: {after}

Reply with ONLY JSON, the suggested words in reading order:
{{"lines": [{{"from": <the item number it replaces, or null for a new line>, "panel": <n>, "type": "<{kinds}>",
"speaker": "<NAME, or empty for a caption>", "text": "<the words>"}}], "why": "<one sentence: what you cut and why>"}}"""


def _file(slug, n):
    return render.folder(slug, _tag()) / "suggestions" / f"p{n:02d}.json"


def _tag():
    from . import studio
    return studio.TAG


def _art(slug, n):
    return render.folder(slug, _tag(), "art") / f"p{n:02d}.png"


def _words(spec):
    return [i for i in lettering.items(spec) if i["type"] in WORDS and i.get("text")]


def _key(spec, art):
    h = hashlib.sha1(json.dumps([[i["i"], i["type"], i.get("speaker"), i["text"]] for i in _words(spec)]).encode())
    h.update(hashlib.sha1(art.read_bytes()).digest())
    h.update(ASK.encode())      # a new prompt makes new suggestions
    return h.hexdigest()


def _neighbour(slug, n, last):
    spec = lettering.page_spec(slug, n)
    words = _words(spec) if spec else []
    if not words:
        return "(nothing)"
    pick = words[-2:] if last else words[:2]
    return " / ".join(f'{i.get("speaker") or i["type"]}: "{i["text"]}"' for i in pick)


def _rects(spec, art):
    return lettering.detect_rects(spec, art.read_bytes()) or lettering.panel_rects(spec)


def _spec_with(spec, items):
    return {**spec, "items": items}


def _build(spec, lines):
    """The page's items with its words replaced by the suggested lines. Each line comes from one of the
    page's items, and keeps its place and tail when it stays in the same panel and is still spoken; a
    line from no item is dropped. Sound effects and anything that isn't words stay as they are."""
    raw = spec.get("items") or []
    panels = sum(len(t.get("panels") or []) for t in spec.get("tiers") or []) or 1
    keep = [it for it in raw if it.get("type") not in WORDS or not it.get("text")]
    out = []
    for ln in lines:
        text = " ".join(str(ln.get("text") or "").split())
        if not text:
            continue
        kind = ln.get("type") if ln.get("type") in WORDS else "balloon"
        try:
            panel = min(max(int(ln.get("panel") or 1), 1), panels)
        except (TypeError, ValueError):
            panel = 1
        src = ln.get("from")
        if not (isinstance(src, int) and 0 <= src < len(raw) and raw[src].get("type") in WORDS):
            continue      # a suggestion only trims the page's own lines; it never adds one
        base = dict(raw[src])
        kind = ln.get("type") if ln.get("type") in WORDS else base["type"]
        if base.get("panel") != panel:
            base = {k: v for k, v in base.items() if k not in ("x", "y", "tail_x", "tail_y", "at")}
        base.pop("w", None)      # a width set for the old words doesn't fit the new ones
        item = {**base, "type": kind, "panel": panel, "text": text}
        speaker = (ln.get("speaker") or "").strip() or (base.get("speaker") or "")
        if speaker and kind not in lettering.BOXED:
            item["speaker"] = speaker
        else:
            item.pop("speaker", None)
            item.pop("tail_x", None), item.pop("tail_y", None)
        out.append(item)
    return out + keep


def get(slug, n):
    """The page's suggestion when there is one for its words and art as they are now, else None."""
    spec, art, f = lettering.page_spec(slug, n), _art(slug, n), _file(slug, n)
    if not spec or not art.is_file() or not f.is_file():
        return None
    s = json.loads(f.read_text())
    return s if s.get("key") == _key(spec, art) else None


def make(slug, n):
    """Ask for the page's suggested words (a few cents), and keep them."""
    spec, art = lettering.page_spec(slug, n), _art(slug, n)
    if not spec:
        raise ValueError(f"page {n} has no layout")
    if not art.is_file():
        raise ValueError(f"page {n} isn't drawn yet")
    key = render.api_key()
    if not key:
        raise ValueError("no OpenRouter key")
    words = _words(spec)
    k, panels = 0, []
    for t in spec.get("tiers") or []:
        for p in t.get("panels") or []:
            k += 1
            panels.append(f"- panel {k}: {p.get('description') or ''}")
    lines = [f'- item {i["i"]}, panel {i.get("panel")}, {i["type"]}' + (f' ({i["speaker"]})' if i.get("speaker") else "")
             + f': "{i["text"]}"' for i in words] or ["(no words yet)"]
    ask = ASK.format(page=n, panels="\n".join(panels), lines="\n".join(lines), kinds="|".join(WORDS),
                     before=_neighbour(slug, n - 1, True), after=_neighbour(slug, n + 1, False))
    t0 = time.time()
    answer, cost = artcheck._ask([{"type": "text", "text": ask},
                                  {"type": "image_url", "image_url": {"url": render.data_url(art)}}], key, MODEL)
    usage.ledger(slug, "letterer", "suggest", MODEL, cost, time.time() - t0, page=n)
    got = artcheck._json(answer) or {}
    found = [ln for ln in got.get("lines") or [] if isinstance(ln, dict)]
    if not found:
        raise ValueError("no suggestion came back - try again")
    s = {"key": _key(spec, art), "t": time.time(), "cost": cost, "why": str(got.get("why") or "")[:400],
         "lines": found, "items": _build(spec, found)}
    f = _file(slug, n)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(s, ensure_ascii=False, indent=1))
    return s


def view(slug, n, s=None):
    """The suggestion for the desk: its layer over the art, and how it compares with the words now."""
    s = s or get(slug, n)
    if not s:
        return {"suggestion": None}
    spec, art = lettering.page_spec(slug, n), _art(slug, n)
    svg, _, _ = lettering.layer(_spec_with(spec, s["items"]), prompts.context(slug), _rects(spec, art))
    now = _words(spec)
    new = [i for i in s["items"] if i.get("type") in WORDS and i.get("text")]
    count = lambda xs: sum(len(i["text"].split()) for i in xs)
    return {"suggestion": {"why": s["why"], "t": s["t"], "lines": [{"type": i["type"], "speaker": i.get("speaker"),
                                                                     "panel": i["panel"], "text": i["text"]} for i in new]},
            "svg": svg, "now": {"bubbles": len(now), "words": count(now)},
            "suggested": {"bubbles": len(new), "words": count(new)}}


def apply(slug, n):
    """Replace the page's words with its suggestion, all at once, saved as the page's next version."""
    s = get(slug, n)
    if not s:
        raise ValueError(f"page {n} changed since the suggestion - suggest again")
    st = proof.page_status(slug, n)
    if st and st["editing"]:
        raise ValueError(f"page {n} is being edited - save or discard it first")
    spec = lettering.page_spec(slug, n)
    proof.edit(slug, n)
    try:
        lettering.write_spec(slug, n, _spec_with(spec, s["items"]))
        render.letter_pages(slug, _tag(), [n])
    except Exception:
        proof.discard(slug, n)
        raise
    return proof.save(slug, n)
