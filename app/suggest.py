"""Suggested words for one page: fewer, shorter balloons that leave to the drawing what it already
shows, each placed in the drawing's calm space, and at least one panel left with no words at all.
The script's words are the showrunner's draft word for word (an edit-mode book scripts it so); this
is where the room's own rules for words - the picked writer's voice, the writers' craft, each
character's Voice - are applied to them. One look at the drawn page (no words on it); kept per page
until the words or the art change. Applying a suggestion replaces the page's words all at once and
saves it as the page's next version (proof.save), never approved.

The showrunner can ask again with a note ("keep Grandmother's repeat", "panel 3 silent"): each note
is added to the page's notes, and the suggestion is revised from the last one with all of them,
until the notes are cleared.

    renders/<tag>/suggestions/pNN.json   {"key", "lines", "silent", "why", "items", "notes", "problems", "t"}
"""
import hashlib
import json
import math
import re
import time

from . import artcheck, lettering, llm, projects, prompts, proof, render, review, usage
from .agents import get_role
from .config import SKILLS_DIR

MODEL = artcheck.CONFIRM_MODEL
WORDS = ("balloon", "whisper", "thought", "shout", "caption", "location", "screen", "sign", "headline")
SPOKEN = ("balloon", "whisper", "thought", "shout")
MAX_BALLOON = 25          # words in one balloon or caption
MAX_PANEL = 2             # balloons and captions in one panel, not counting the location header
CUT = 0.7                 # a suggestion keeps at most this share of the page's bubbles
NOTES = 8

ASK = """You edit and letter the words of a graphic novel. Image 1 is page {page} as drawn, with no words on
it yet. Below are the words the script puts on this page: the author's draft, word for word, and too
many of them. On a comic page the drawing tells the story; the words carry only what the pictures
can't. Suggest the words this page should have, and where each one sits.

The book's style for words:
{style}

How the people on this page talk - every line you keep or reword must still sound like its speaker:
{voices}

The words:
- Only cut, shorten, merge or reword the lines below. Never add a line: every line you give has
  "from", the item number it comes from (a merged line takes the first one's number).
- Fewer bubbles: the page has {now} now; give at most {target}. Fewer words than its {words}.
- At most {max_balloon} words in a balloon or caption, most under 12. At most {max_panel} in a panel,
  not counting a location header.
- Cut what the drawing already shows, anything said twice, greetings, and captions that describe the
  picture. Screens and signs: only what the reader must read; never write text onto a blank screen.
- Keep every story beat a reader needs, who says it, and a location header unless the page doesn't need it.
{silent_rule}
Where each line sits. The panels, as fractions of the WHOLE PAGE (x from 0 at the left edge to 1 at
the right; y from 0 at the top to 1 at the bottom), and what each shows:
{panels}
For each line give "spot": the centre of where it sits, inside its own panel, in calm space - sky,
wall, shadow, floor - near its speaker, never over a face, a hand, or the thing the panel is about. A
balloon is about 0.2 of the page wide and 0.03 tall for each line of five words. In each panel the
line read first sits higher and further left: the eye reads top to bottom, left to right. A caption
goes against a panel corner or edge. For a spoken line also give "speaker_at": the speaker's mouth
(or their head), or "offpanel": true if they aren't drawn in that panel. Find the speaker by their look:
{cast}

The words now, in reading order:
{lines}

The page before ends: {before}
The page after starts: {after}
{revise}
Reply with ONLY JSON, the suggested words in reading order:
{{"lines": [{{"from": <item number>, "panel": <n>, "type": "<{kinds}>", "speaker": "<NAME, or empty>",
"text": "<the words>", "spot": [x, y], "speaker_at": [x, y]}}], "silent": [<panel numbers with no words>],
"why": "<one sentence: what you cut, what you left to the art, and why>"}}"""

SILENT = """- Leave {n} with no words at all - no balloon, no caption, no header: the panel whose drawing is the
  page's dramatic moment (a reveal, a face, an action, a wide shot) reads on its own. Name it in
  "silent", and move or cut its lines.
"""

REVISE = """
Your last suggestion for this page was:
{last}
The showrunner's notes on it, oldest first - follow all of them, the newest where they disagree. The
rules above still hold:
{notes}
"""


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


def _style(slug):
    """The picked writer's voice and the writers' rules of thumb, as the room's writers have them."""
    writer = review.settings(slug).get("writer") or "writer_a"
    parts = []
    try:
        voice = get_role(writer).body()
    except (KeyError, ValueError, OSError):
        voice = ""
    craft = SKILLS_DIR / "comic" / "writers_craft.md"
    for name, text in (("voice", voice), ("craft", craft.read_text() if craft.is_file() else "")):
        if name == "craft":
            m = re.search(r"^# Rules of thumb\s*$(.*?)(?=^#\s)", text, re.M | re.S)
            text = m.group(1) if m else ""
        else:
            text = re.sub(r"^(#|You are ).*$", "", text, flags=re.M)      # the rules, not who the writer is
        parts.append(text.strip())
    return "\n".join(p for p in parts if p) or "- Fewer words; let the drawing carry what it shows."


def _who(name):
    return (name or "").upper().split(" (")[0].strip()


def _match(who, names):
    return next((k for k in names if k == who), None) or next(
        (k for k in names if who and (who in k.split() or k.startswith(who))), None)


def _voices(slug, words):
    """Each speaker's Voice from characters.md, and their section of rules/vocabulary.md."""
    md = projects.read_artifact(slug, "characters.md") or ""
    found = {}
    for m in re.finditer(r"^###\s+(.+?)\s*$(.*?)(?=^###\s|\Z)", md, re.M | re.S):
        v = re.search(r"\*\*Voice:?\*\*:?\s*[—:-]?\s*(.+)", m.group(2))
        if v:
            found[m.group(1).strip().upper()] = v.group(1).strip()[:700]
    vocab = projects.project_dir(slug).parent / "rules" / "vocabulary.md"
    vocab = vocab.read_text() if vocab.is_file() else ""
    out = []
    for who in sorted({_who(i.get("speaker")) for i in words if i.get("speaker") and i["type"] in SPOKEN}):
        k = _match(who, found)
        line = f"- {who}: {found[k] if k else 'no Voice in characters.md - keep how they talk on the page'}"
        first = who.split()[0].capitalize() if who else ""
        m = re.search(rf"^#\s+{re.escape(first)}'s Voice\s*$(.*?)(?=^#\s)", vocab, re.M | re.S) if first else None
        if m:
            line += " " + " ".join(m.group(1).split())[:500]
        out.append(line)
    return "\n".join(out) or "- (no one speaks on this page)"


def _rule_counts(now):
    return now if now <= 2 else max(1, math.floor(now * CUT))


def _pct(pt, rect):
    x0, y0, w, h = rect
    return (round(min(max((float(pt[0]) - x0) / w * 100, 4), 96), 1),
            round(min(max((float(pt[1]) - y0) / h * 100, 4), 96), 1))


def _point(v):
    return isinstance(v, (list, tuple)) and len(v) == 2 and all(isinstance(c, (int, float)) for c in v)


def _build(spec, lines, rects):
    """The page's items with its words replaced by the suggested lines, each where the suggestion
    put it. A line from no item of the page is dropped. Lines keep their panel order; inside a panel,
    the spots are dealt out in reading order, so the first line read always sits highest and
    leftmost. Sound effects and anything that isn't words stay as they are."""
    raw = spec.get("items") or []
    panels = sum(len(t.get("panels") or []) for t in spec.get("tiers") or []) or 1
    keep = [it for it in raw if it.get("type") not in WORDS or not it.get("text")]
    out = []
    for ln in lines:
        text = " ".join(str(ln.get("text") or "").split())
        src = ln.get("from")
        if not text or not (isinstance(src, int) and 0 <= src < len(raw) and raw[src].get("type") in WORDS):
            continue      # a suggestion only trims the page's own lines; it never adds one
        try:
            panel = min(max(int(ln.get("panel") or 1), 1), panels)
        except (TypeError, ValueError):
            panel = 1
        base = {k: v for k, v in raw[src].items() if k not in ("w", "at", "x", "y", "tail_x", "tail_y")}
        kind = ln.get("type") if ln.get("type") in WORDS else base["type"]
        item = {**base, "type": kind, "panel": panel, "text": text}
        rect = rects.get(panel)
        old = raw[src]
        try:
            if rect and _point(ln.get("spot")):
                item["x"], item["y"] = _pct(ln["spot"], rect)
            elif old.get("panel") == panel:      # no spot given: where the line it came from sat
                item.update({k: old[k] for k in ("at", "x", "y") if k in old})
        except (TypeError, ValueError, ZeroDivisionError):
            pass
        speaker = (ln.get("speaker") or "").strip() or (base.get("speaker") or "")
        if speaker and kind not in lettering.BOXED:
            item["speaker"] = speaker
            if ln.get("offpanel"):
                item["tail"] = "none"
            elif rect and _point(ln.get("speaker_at")):
                item["tail_x"], item["tail_y"] = _pct(ln["speaker_at"], rect)
                item.pop("tail", None)
            elif old.get("panel") == panel:
                item.update({k: old[k] for k in ("tail_x", "tail_y") if k in old})
        else:
            item.pop("speaker", None)
        out.append(item)
    out.sort(key=lambda it: it["panel"])       # stable: dialogue order within a panel is kept
    for p in {it["panel"] for it in out}:
        mine = [it for it in out if it["panel"] == p and "x" in it and it["type"] != "location"]
        spots = sorted(((it["x"], it["y"]) for it in mine), key=lambda s: s[1] + 0.35 * s[0])
        for it, (x, y) in zip(mine, spots):
            it["x"], it["y"] = x, y
    return out + keep


def _problems(spec, items):
    """What the suggestion breaks of the rules the server holds it to."""
    now = _words(spec)
    new = [i for i in items if i.get("type") in WORDS and i.get("text")]
    panels = sum(len(t.get("panels") or []) for t in spec.get("tiers") or []) or 1
    out = []
    target = _rule_counts(len(now))
    if len(new) > target:
        out.append(f"{len(new)} bubbles - at most {target} (the page has {len(now)})")
    if now and sum(len(i["text"].split()) for i in new) >= sum(len(i["text"].split()) for i in now):
        out.append("no fewer words than the page has now")
    for i in new:
        if len(i["text"].split()) > MAX_BALLOON:
            out.append(f"panel {i['panel']}: a {len(i['text'].split())}-word {i['type']} - at most {MAX_BALLOON}")
    for p in range(1, panels + 1):
        k = sum(1 for i in new if i["panel"] == p and i["type"] != "location")
        if k > MAX_PANEL:
            out.append(f"panel {p}: {k} balloons and captions - at most {MAX_PANEL}")
    if panels >= 3 and all(any(i["panel"] == p for i in new) for p in range(1, panels + 1)):
        out.append("every panel has words - leave at least one panel's drawing clear")
    return out


def get(slug, n):
    """The page's suggestion when there is one for its words and art as they are now, else None."""
    spec, art, f = lettering.page_spec(slug, n), _art(slug, n), _file(slug, n)
    if not spec or not art.is_file() or not f.is_file():
        return None
    s = json.loads(f.read_text())
    return s if s.get("key") == _key(spec, art) else None


def _ask(slug, n, spec, art, rects, last=None, notes=(), retry=None):
    key = render.api_key(slug)
    if not key:
        raise ValueError(llm.NO_KEY)
    words = _words(spec)
    k, panels = 0, []
    for t in spec.get("tiers") or []:
        for p in t.get("panels") or []:
            k += 1
            r = rects.get(k)
            where = f"x {r[0]:.2f} to {r[0] + r[2]:.2f}, y {r[1]:.2f} to {r[1] + r[3]:.2f}: " if r else ""
            panels.append(f"- panel {k}: {where}{p.get('description') or ''}")
    lines = [f'- item {i["i"]}, panel {i.get("panel")}, {i["type"]}' + (f' ({i["speaker"]})' if i.get("speaker") else "")
             + f': "{i["text"]}"' for i in words] or ["(no words yet)"]
    revise = ""
    if last and notes:
        revise = REVISE.format(last=json.dumps({"lines": last.get("lines"), "silent": last.get("silent")}, ensure_ascii=False),
                               notes="\n".join(f"- {x}" for x in notes))
    if retry:
        revise += ("\nYour previous answer broke these rules - fix every one:\n" + "\n".join(f"- {x}" for x in retry[1])
                   + "\nIt was: " + json.dumps(retry[0], ensure_ascii=False) + "\n")
    ask = ASK.format(page=n, style=_style(slug), voices=_voices(slug, words), now=len(words),
                     target=_rule_counts(len(words)), words=sum(len(i["text"].split()) for i in words),
                     max_balloon=MAX_BALLOON, max_panel=MAX_PANEL,
                     silent_rule=SILENT.format(n="at least one panel") if k >= 3 else "",
                     panels="\n".join(panels), cast=render._cast(slug, words), lines="\n".join(lines),
                     before=_neighbour(slug, n - 1, True), after=_neighbour(slug, n + 1, False),
                     revise=revise, kinds="|".join(WORDS))
    t0 = time.time()
    answer, cost = artcheck._ask([{"type": "text", "text": ask},
                                  {"type": "image_url", "image_url": {"url": render.data_url(art)}}], key, MODEL)
    usage.ledger(slug, "letterer", "suggest", MODEL, cost, time.time() - t0, page=n)
    got = artcheck._json(answer) or {}
    found = [ln for ln in got.get("lines") or [] if isinstance(ln, dict)]
    return got, found, cost


def make(slug, n, note=None, fresh=False):
    """Ask for the page's suggested words (a few cents), and keep them. With a note, revise the page's
    last suggestion with it and every note before it; fresh starts over with no notes. A reply that
    breaks the rules is sent back once with what it broke; one that still does is kept with its
    problems, and can't be applied."""
    spec, art = lettering.page_spec(slug, n), _art(slug, n)
    if not spec:
        raise ValueError(f"page {n} has no layout")
    if not art.is_file():
        raise ValueError(f"page {n} isn't drawn yet")
    last = None if fresh else get(slug, n)
    notes = [] if fresh or not last else list(last.get("notes") or [])
    note = " ".join((note or "").split())[:400]
    if note:
        notes = (notes + [note])[-NOTES:]
    rects = _rects(spec, art)
    got, found, cost = _ask(slug, n, spec, art, rects, last, notes)
    if not found:
        raise ValueError("no suggestion came back - try again")
    items = _build(spec, found, rects)
    problems = _problems(spec, items)
    if problems:
        got2, found2, cost2 = _ask(slug, n, spec, art, rects, last, notes, retry=(got, problems))
        cost = (cost or 0) + (cost2 or 0)
        if found2:
            got, found = got2, found2
            items = _build(spec, found, rects)
            problems = _problems(spec, items)
    s = {"key": _key(spec, art), "t": time.time(), "cost": cost, "why": str(got.get("why") or "")[:800],
         "lines": found, "silent": [p for p in got.get("silent") or [] if isinstance(p, int)],
         "items": items, "notes": notes, "problems": problems}
    f = _file(slug, n)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(s, ensure_ascii=False, indent=1))
    return s


def clear_notes(slug, n):
    """Forget the page's notes; the suggestion itself stays."""
    s = get(slug, n)
    if s:
        s["notes"] = []
        _file(slug, n).write_text(json.dumps(s, ensure_ascii=False, indent=1))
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
    panels = sum(len(t.get("panels") or []) for t in spec.get("tiers") or []) or 1
    count = lambda xs: sum(len(i["text"].split()) for i in xs)
    return {"suggestion": {"why": s["why"], "t": s["t"], "notes": s.get("notes") or [],
                           "problems": s.get("problems") or [],
                           "silent": [p for p in range(1, panels + 1) if not any(i["panel"] == p for i in new)],
                           "lines": [{"type": i["type"], "speaker": i.get("speaker"), "panel": i["panel"],
                                      "text": i["text"]} for i in new]},
            "svg": svg, "now": {"bubbles": len(now), "words": count(now)},
            "suggested": {"bubbles": len(new), "words": count(new)}}


def apply(slug, n):
    """Replace the page's words with its suggestion, all at once, saved as the page's next version."""
    s = get(slug, n)
    if not s:
        raise ValueError(f"page {n} changed since the suggestion - suggest again")
    if s.get("problems"):
        raise ValueError("this suggestion breaks the rules (" + "; ".join(s["problems"]) + ") - suggest again")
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
