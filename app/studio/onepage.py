"""One page: its words, and a chat that fixes it; lettering and the final pass."""
import base64
import concurrent.futures
import json
import os
import re
import shutil
import threading
import time
from .. import artcheck, llm, evalset, jobs, projects, render, riff, usage
from . import core, drawing, paging, shelf

# ---- one page: its words, and a chat that fixes it ---------------------------------------------
#
# The page editor: the page full size, its words as plain fields, and a chat. The chat sees the
# page as drawn and lettered, asks what it needs to, and when the change is clear applies it: a
# lettering change at once (free), an art change by redrawing this page from itself (Sunburst,
# art-checked), the drawing before kept so it can be brought back.

PAGE_SYSTEM = """You help the showrunner of {title} fix one finished comic page: page {n}. The page as it is
now is attached: drawn art with the lettering over it.

The page is a proof: its balloons are an overlay on the drawn art. The final lettering comes last,
only when the showrunner approves the page, so never promise it here.

Two kinds of fix:
- WORDS: a balloon's words, its speaker, its spot, its tail, or the balloon itself. The proof
  updates at once and costs nothing. The words in the proof ARE the script.
- ART: anything in the drawing - hands, fingers, poses, faces, props, who is where. The art alone is
  redrawn from itself with only that change, about ${cost:.2f}, and the page before is kept.
- SOUND EFFECTS: any redraw draws every sound effect into the art, big and hand-lettered, spelled as
  the layout has it, and takes it off the lettering layer. So to make a sound effect bigger, bolder or
  move it, send an ART fix and keep the item (change its "text" if the spelling changes) - never
  delete it.

Look at the page yourself. When the showrunner's ask is clear, apply it - don't ask for permission.
When it is not clear which character, panel or hand they mean, ask one short question. Never change
the script's words unless the showrunner asks for new words.

To apply, end your reply with one fenced block, and say in one plain line before it what you did:

```apply
{{"words": {{"<item number>": {{"text": "new words"}} | {{"speaker": "NAME"}} | {{"delete": true}} | {{"tail": [x, y]}} | {{"tail": "none"}} | {{"at": "<spot>"}}}},
 "art": "for the artist: exactly what to change, where (panel, character, which hand), and what to keep"}}
```

Use only the keys you need ("words", "art" or both). "tail": [x, y] points the tail at that spot,
in percent of the whole page (0,0 top-left; 100,100 bottom-right) - aim at the speaker's mouth or head.
When a line moves to another character, set "speaker" as well as the tail: the speaker is who says it.
A spot is one of: {spots}. Keep "art" concrete and visual: "Panel 3: Min points with her RIGHT index finger;
her left hand rests on the table, five fingers" - never a story note.

The lettering on the page, by item number (positions in percent of the page):
{items}

The script for this page:
{script}"""


def _page_file(slug, n):
    d = core._dir(slug) / "pages"
    d.mkdir(exist_ok=True)
    return d / f"p{n:02d}.json"


def page_chat(slug, n):
    try:
        return json.loads(_page_file(slug, n).read_text())
    except (OSError, ValueError):
        return []


def _geometry(slug, n):
    """(spec, rects, boxes, tails) for page n, the panels measured from its drawn art."""
    from .. import lettering, prompts
    spec = lettering.page_spec(slug, n)
    if not spec:
        raise ValueError(f"page {n} has no layout yet, so its words can't be edited here")
    rects = lettering.panel_rects(spec)
    art = shelf._art(slug, "art", n)
    if art.is_file():
        rects = lettering.detect_rects(spec, art.read_bytes()) or rects
    _, boxes, tails = lettering.layer(spec, prompts.context(slug), rects)
    return spec, rects, boxes, tails


def page_words(slug, n):
    """The page's words in reading order, for the editor's fields."""
    from .. import lettering
    spec = lettering.page_spec(slug, n)
    drawn = _sfx_drawn(slug, n)
    return [{"i": it["i"], "text": it["text"], "type": it["type"]} for it in lettering.items(spec)
            if not (drawn and it["type"] == "sfx")] if spec else []


def _sfx_drawn(slug, n):
    return bool(render.status(slug)["models"].get(core.TAG, {}).get("pages", {}).get(str(n), {}).get("sfx_art"))


def _items_text(slug, n):
    from .. import lettering
    try:
        spec, rects, boxes, tails = _geometry(slug, n)
    except ValueError:
        return "(this page isn't laid out yet, so it has no lettering to change)"
    pc = lambda v: round(v * 100)
    drawn = _sfx_drawn(slug, n)
    lines = []
    for it in lettering.items(spec):
        i, r = it["i"], rects.get(it.get("panel"))
        where = f"panel {it.get('panel')}" + (f" (page x {pc(r[0])}-{pc(r[0] + r[2])}, y {pc(r[1])}-{pc(r[1] + r[3])})" if r else "")
        box = boxes.get(i)
        at = f"; box x {pc(box[0])}-{pc(box[2])}, y {pc(box[1])}-{pc(box[3])}" if box else ""
        tail = f"; tail points at x {pc(tails[i][0])}, y {pc(tails[i][1])}" if i in tails else ""
        who = f" {it['speaker']}" if it.get("speaker") else ""
        if it["type"] == "sfx" and drawn:
            lines.append(f"{i}. sound effect, {where}, drawn into the art (change it with an art fix, not words): \"{it['text']}\"")
            continue
        lines.append(f"{i}. {it['type']}{who}, {where}{at}{tail}: \"{it['text']}\"")
    return "\n".join(lines) or "(no lettering)"


def _page_image(slug, n):
    """The page as the showrunner sees it, small enough to send: a JPEG data URL, or None."""
    import io
    from PIL import Image
    a = shelf._art(slug, "art", n)
    src = shelf._shown(slug, n) or a
    if not src.is_file():
        return None
    im = Image.open(src).convert("RGB")
    im.thumbnail((1100, 1650))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=85)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def _script_of(slug, n):
    """What page n should show, for the art check: its layout when it has one - the same spec the
    page is drawn from (script.md's page numbers drift from the layouts after edits) - else script.md."""
    spec = next((s for s in render.book(slug) if s["page"] == n), None)
    if spec:
        out = [f"## Page {n}"]
        for t in spec.get("tiers") or []:
            for p in t.get("panels") or []:
                out.append(f"\n**{p.get('label') or 'Panel'}.** {p.get('description') or ''}")
        for it in spec.get("items") or []:
            who = it.get("speaker") or it.get("type", "").upper()
            out.append(f"panel {it.get('panel')}, {it.get('type')}: {who}: {it.get('text')}")
        return "\n".join(out)
    script = projects.read_artifact(slug, "script.md") or ""
    m = re.search(rf"^##\s*Page\s+{n}\b.*?(?=^##\s*Page\s+\d+|\Z)", script, re.M | re.S | re.I)
    return m.group(0).strip() if m else "(no script for this page)"


def page_say(slug, n, text, texts=None, delete=None):
    """One update of the page: the words changed in the fields, exactly as typed, and whatever the
    message asks. Both go into one redraw - the lettering, or the art and then its lettering."""
    from .. import lettering
    text = (text or "").strip()
    fields = {str(i): {"text": t} for i, t in (texts or {}).items()}
    fields.update({str(i): {"delete": True} for i in delete or []})
    if not text and not fields:
        raise ValueError("say what should change")
    if not text:
        return save_words(slug, n, texts, delete)
    from .. import proof
    proof.check_editing(slug, n)
    _check_free(slug, n)
    key = riff._key(slug)
    from .. import easy
    kept = shelf._art(slug, "art", n).is_file()
    if kept:
        easy._keep_copy(slug, [n])      # before any word changes: the copy has the words it showed
    fnote = _apply_words(slug, n, fields)[1] if fields else ""
    hist = page_chat(slug, n)
    hist.append({"role": "user", "content": text[:8000] + (f"\n\n(Changed in the word fields already, exactly as typed:\n{fnote})" if fnote else ""),
                 "t": time.time()})
    system = PAGE_SYSTEM.format(title=shelf.title(slug), n=n, cost=core.COST_PAGE, cost2=2 * core.COST_PAGE, spots=", ".join(lettering.ANCHORS),
                                items=_items_text(slug, n), script=_script_of(slug, n)[:12000])
    msgs = [{"role": m["role"], "content": m["content"]} for m in hist[-20:]]
    pic = _page_image(slug, n)
    if pic:      # the page as it is now, with the newest message
        msgs[-1] = {"role": "user", "content": [{"type": "image_url", "image_url": {"url": pic}},
                                               {"type": "text", "text": msgs[-1]["content"]}]}
    t0 = time.time()
    reply, cost = riff._ask([{"role": "system", "content": system}] + msgs, key, max_tokens=3000)
    usage.ledger(slug, "studio", "page-chat", riff.MODEL, cost, time.time() - t0, page=n)
    shown, done = reply, []
    m = re.search(r"```apply\s*(\{.*?\})\s*```", reply, re.S)
    if m:
        shown = (reply[:m.start()] + reply[m.end():]).strip()
        try:   # the first whole object: a stray brace or note after it is not the change
            act = json.JSONDecoder(strict=False).raw_decode(m.group(1))[0]
        except ValueError:
            act = None
            shown = "I couldn't apply that change, so nothing on the page changed. Please say it again."
            done.append("couldn't read the change - say it again")
        if isinstance(act, dict):
            if act.get("words") and (act.get("art") or "").strip():
                # a redraw draws the sound effects into the art, so a sound effect the chat moves there stays
                # in the layout (the drawing prompt lists it, the overlay then leaves it out)
                sfx = {it["i"] for it in lettering.items(lettering.page_spec(slug, n) or {}) if it["type"] == "sfx"}
                act["words"] = {k: v for k, v in act["words"].items()
                                if not (isinstance(v, dict) and v.get("delete") and str(k).isdigit() and int(k) in sfx)}
            note = fnote
            if act.get("words"):
                try:
                    _check_free(slug, n)
                    said, more = _apply_words(slug, n, act["words"])
                    note = "\n".join(x for x in (note, more) if x)
                    done.append(said)
                except ValueError as e:
                    done.append(f"words not changed: {e}")
            if (act.get("art") or "").strip():
                try:
                    fix_page(slug, n, act["art"].strip(), kept=kept, letter=False)
                    done.append("redrawing the art")
                except ValueError as e:
                    done.append(f"not redrawn: {e}")
    if (fnote or any(d.startswith("changed") for d in done)) and shelf._art(slug, "art", n).is_file():
        _proof_refresh(slug, n)
        done.append("proof updated")
    hist.append({"role": "assistant", "content": shown or "Done.", "t": time.time(), "cost": cost, "done": done,
                 "art": (act.get("art") if m and isinstance(act, dict) else None)})
    _page_file(slug, n).write_text(json.dumps(hist, indent=1))
    return page_state(slug, n)


def _apply_words(slug, n, words):
    """The chat's or the fields' lettering changes - text, a tail aimed at a spot on the page, a
    spot, a deletion - into the layout. Returns (summary, note): the note tells the lettering
    redraw what changed. The page itself is lettered again by Sunburst (reletter)."""
    from .. import lettering
    spec, rects, _, _ = _geometry(slug, n)
    items = {it["i"]: it for it in lettering.items(spec)}
    changes, drop, notes = {}, [], []
    for k, ch in (words or {}).items():
        i = int(k)
        if i not in items or not isinstance(ch, dict):
            raise ValueError(f"no item {k} on this page")
        old = items[i]["text"]
        if ch.get("delete"):
            drop.append(i)
            notes.append(f'remove the {items[i]["type"]} "{old}" entirely')
            continue
        c = {}
        if "text" in ch and " ".join(str(ch["text"]).split()) != " ".join(str(old).split()):
            c["text"] = str(ch["text"])
            notes.append(f'the {items[i]["type"]} that read "{old}" now reads "{" ".join(str(ch["text"]).split())}"')
        elif "text" in ch:      # the layout already says it, so the drawn lettering is what's wrong
            notes.append(f'the {items[i]["type"]} must read exactly "{" ".join(str(old).split())}"; '
                         f'the page as lettered now gets it wrong')
        if (ch.get("speaker") or "").strip() and ch["speaker"].strip().upper() != (items[i].get("speaker") or "").upper():
            c["speaker"] = ch["speaker"].strip().upper()
            notes.append(f'"{old}" is now said by {c["speaker"]}')
        if ch.get("at"):
            c["at"] = ch["at"]
            notes.append(f'move "{old}" to the {ch["at"]} of its panel')
        t = ch.get("tail")
        if t == "none":
            c["tail"] = "none"
            notes.append(f'"{old}" has no tail (the speaker is off panel)')
        elif isinstance(t, (list, tuple)) and len(t) == 2:
            notes.append(f'point the tail of "{old}" at the spot {round(float(t[0]))}% across and {round(float(t[1]))}% down the page')
            r = rects.get(items[i].get("panel")) or (0, 0, 1, 1)
            c["tail_x"] = (float(t[0]) / 100 - r[0]) / r[2] * 100      # page percent to panel percent
            c["tail_y"] = (float(t[1]) / 100 - r[1]) / r[3] * 100
        if c:
            changes[str(i)] = c
    if changes:
        lettering.set_items(slug, n, changes)
    for i in sorted(drop, reverse=True):
        lettering.delete_item(slug, n, i)
    k = len(changes) + len(drop)
    return f"changed {k} balloon{'s' if k != 1 else ''}", "\n".join(f"- {x}" for x in notes)


def save_words(slug, n, texts, delete):
    """The editor's fields: new words by item number, and the items struck out."""
    words = {str(i): {"text": t} for i, t in (texts or {}).items()}
    for i in delete or []:
        words[str(i)] = {"delete": True}
    if not words:
        return page_state(slug, n)
    _check_free(slug, n)
    from .. import easy
    drawn = shelf._art(slug, "art", n).is_file()
    if drawn:
        easy._keep_copy(slug, [n])      # before the words change, so the copy has the words it showed
    _, note = _apply_words(slug, n, words)
    if note and drawn:
        _proof_refresh(slug, n)
    return page_state(slug, n)


def _check_free(slug, n):
    from .. import easy
    if (_fix_jobs.get((slug, n)) or {}).get("state") == "running" or easy.running(slug):
        raise ValueError("this page is being drawn - wait for it to finish")


def _letter_lines(slug, n):
    from .. import lettering
    spec = lettering.page_spec(slug, n) or {}
    drawn = _sfx_drawn(slug, n)
    return "\n".join(f'- Panel {i.get("panel")}, {i["type"]}' + (f' ({i["speaker"]})' if i.get("speaker") else "") + f': "{i["text"]}"'
                     for i in lettering.items(spec) if i.get("text") and not (drawn and i["type"] == "sfx"))


LETTER_PROMPT = """Letter this comic page. Image 1 is the finished art: keep every line of it EXACTLY the same and change nothing in the drawing. {now}
Add only the lettering below, designed into the panels{ref}: clean white speech balloons with short tails and thin outlines, in calm space beside the speaker, the tail pointing at the speaker's mouth, never over a face, a hand or the key object; captions as small cream boxes with dark text in panel corners; place-and-time captions as small yellow boxes top-left. Use exactly these words, spelled and punctuated exactly, in uppercase comic lettering, in reading order. ADD NO OTHER TEXT: no captions, titles, place names, dates or words that are not in this list.
{lines}"""


SUNBURST_OFF = "Sunburst lettering is turned off: every page is lettered by the room, at no cost"


def _letter_with_model(slug, n, note, key):
    """Sunburst letters the clean art whole - the balloons drawn into the page - checked word for
    word, into lettered-model/. Turned off: the room's composite is the page."""
    raise ValueError(SUNBURST_OFF)
    art = shelf._art(slug, "art", n)
    shown = shelf._shown(slug, n)
    refs = [("the finished art: keep it exactly, add only the lettering", art)]
    if shown:
        base = art.parent / f".letter-p{n:02d}.png"
        shutil.copyfile(shown, base)
        refs.append(("the page as lettered now: keep each balloon's spot, size and look unless the changes say otherwise", base))
    lref = projects.campaign_dir(slug) / "style" / "lettering-reference.png"
    if lref.is_file():
        refs.append(("lettering reference: letter in exactly this style", lref))
    lines = _letter_lines(slug, n)
    prompt = LETTER_PROMPT.format(
        now=("Image 2 is the page as lettered now: keep its balloons where they are and as they look, and make only these changes:\n" + note + "\n") if shown and note
        else ("Image 2 is the page as lettered now: keep its balloons where they are and as they look.\n" if shown else ""),
        ref=" like the lettering reference" if lref.is_file() else "", lines=lines)
    try:
        t0 = time.time()
        img, report, cost = artcheck.draw_checked(
            lambda text, r: render.generate(render.art_model(slug), text, r, key), prompt, refs, key,
            script=lines, lettered=True, stage=render.stager(slug, core.TAG, n), keep=evalset.keeper(slug, "letter", n))
        d = render.folder(slug, core.TAG, "lettered-model")
        d.mkdir(parents=True, exist_ok=True)
        (d / f"p{n:02d}.png").write_bytes(img)
        usage.ledger(slug, "studio", "page-letter", render.art_model(slug), cost, time.time() - t0, page=n,
                     tries=len(report["attempts"]), check_pass=report["pass"])
        return cost
    finally:
        if shown:
            base.unlink(missing_ok=True)


@jobs.in_worker
def reletter(slug, n, note, kept=False):
    """Letter page n again with Sunburst after its words changed, in the background."""
    from .. import easy
    key = render.api_key(slug)
    if not key:
        raise ValueError(llm.NO_KEY)
    jk = (slug, n)
    if not kept:
        easy._keep_copy(slug, [n])
    _fix_jobs[jk] = {"state": "running", "started": time.time(), "note": note}
    render._update(slug, core.TAG, n, state="drawing", stage="drawing", attempt=1, job="letter", started=time.time())

    def work():
        try:
            cost = _letter_with_model(slug, n, note, key)
            render._update(slug, core.TAG, n, state="done", stage=None, error=None)
            _fix_jobs[jk] = {"state": "done", "cost": cost}
        except Exception as e:      # noqa: BLE001 - shown on the page
            render._update(slug, core.TAG, n, state="done", stage=None, error=str(e)[:400])
            _fix_jobs[jk] = {"state": "failed", "error": str(e)[:300]}

    threading.Thread(target=work, daemon=True).start()
    return _fix_jobs[jk]


_fix_jobs = jobs.JobTable("studio.fix")


def _proof_refresh(slug, n):
    """The proof after a change: the overlay over the art again (the page shows it), and the
    candidate script rewritten from the layouts."""
    from .. import proof
    render.letter_pages(slug, core.TAG, [n])
    proof.write_candidate(slug)


_final = {}


FINAL_WORKERS = int(os.getenv("FINAL_WORKERS") or 8)   # pages lettered at a time; OpenRouter publishes no cap, so ours is the limit
_BUSY = ("429", "rate limit", "rate_limit", "in_flight_budget", "in-flight")   # wait and go again
_BROKE = ("openrouter_credits", "insufficient credits")                        # stop the run


@jobs.in_worker
def final_letter(slug, pages):
    """The last step: Sunburst letters approved (locked) pages, FINAL_WORKERS at a time, from their
    approved layouts. Pages that aren't locked are refused. A page turned away by the provider for
    being busy (429, or OpenRouter's in-flight budget) waits and goes again, twice at most; once the
    account is out of credits the run stops, and the pages not started say so."""
    from .. import easy, proof
    key = render.api_key(slug)
    if not key:
        raise ValueError(llm.NO_KEY)
    raise ValueError(SUNBURST_OFF)
    lk = set(proof.status(slug)["approved"])
    pages = sorted({int(p) for p in pages})
    if not pages:
        raise ValueError("no pages chosen")
    bad = [p for p in pages if p not in lk]
    if bad:
        raise ValueError(f"sign off these pages first: {', '.join(map(str, bad))}")
    if (_final.get(slug) or {}).get("state") == "running":
        raise ValueError("final lettering is already running")
    job = _final[slug] = {"state": "running", "pages": pages, "done": [], "failed": {}, "cost": 0.0,
                          "started": time.time(), "workers": FINAL_WORKERS}
    tally = threading.Lock()
    broke = threading.Event()

    def one(n):
        if broke.is_set():
            with tally:
                job["failed"][n] = "not started: the OpenRouter account is out of credits"
            return
        if not shelf._art(slug, "art", n).is_file():
            with tally:
                job["failed"][n] = "no art"
            return
        jk = (slug, n)
        easy._keep_copy(slug, [n])
        _fix_jobs[jk] = {"state": "running", "started": time.time(), "note": "final lettering"}
        render._update(slug, core.TAG, n, state="drawing", stage="drawing", attempt=1, job="letter", started=time.time())
        for wait in (60, 180, None):
            try:
                c = _letter_with_model(slug, n, "Letter the page with exactly the words listed, in the order listed, "
                                                "each balloon where the page as lettered now has it, its tail on its speaker.", key)
                with tally:
                    job["cost"] += c
                    job["done"].append(n)
                render._update(slug, core.TAG, n, state="done", stage=None, error=None)
                _fix_jobs[jk] = {"state": "done", "cost": c}
                return
            except Exception as e:      # noqa: BLE001 - shown on the page
                low = str(e).lower()
                if any(b in low for b in _BROKE):
                    broke.set()
                elif wait and any(b in low for b in _BUSY):
                    render._update(slug, core.TAG, n, stage=f"provider busy, trying again in {wait} s")
                    time.sleep(wait)
                    continue
                with tally:
                    job["failed"][n] = str(e)[:200]
                render._update(slug, core.TAG, n, state="done", stage=None, error=str(e)[:400])
                _fix_jobs[jk] = {"state": "failed", "error": str(e)[:300]}
                return

    def work():
        with concurrent.futures.ThreadPoolExecutor(max_workers=FINAL_WORKERS) as pool:
            list(pool.map(one, pages))
        job["state"] = "stopped: out of credits" if broke.is_set() else "done"

    threading.Thread(target=work, daemon=True).start()
    return job


def final_state(slug):
    return _final.get(slug) or {}


def fix_from_layout(slug, n, note="", letter_note=""):
    """The page drawn again to match its layout after an edit made outside the editor: with a note,
    the art redrawn and lettered; without one, lettered only. The page before is kept."""
    from .. import easy
    _check_free(slug, n)
    kept = bool(easy._keep_copy(slug, [n]))
    if (note or "").strip():
        fix_page(slug, n, note.strip(), kept=kept)
    else:
        _proof_refresh(slug, n)
    return page_state(slug, n)


@jobs.in_worker
def fix_page(slug, n, note, letter_note="", kept=False, letter=False):
    """Redraw page n's art from its own drawing with one change, art-checked; the drawing before is
    kept. The proof's overlay is put back over the new art; Sunburst letters it only with letter=True."""
    from .. import easy, prompts, proof
    proof.check_editing(slug, n)
    key = render.api_key(slug)
    if not key:
        raise ValueError(llm.NO_KEY)
    art = shelf._art(slug, "art", n)
    if not art.is_file():
        raise ValueError("the page isn't drawn yet")
    spec = next((s for s in render.book(slug) if s["page"] == n), None)
    if not spec:
        raise ValueError("the page has no layout")
    jk = (slug, n)
    if (_fix_jobs.get(jk) or {}).get("state") == "running" or easy.running(slug):
        raise ValueError("this book is being drawn - wait for it to finish")
    if not kept:
        easy._keep_copy(slug, [n])
    ctx = {**prompts.context(slug), "slug": slug, "lettering": "layer"}
    base = art.parent / f".fix-p{n:02d}.png"      # the drawing being fixed, kept still while the new one lands
    shutil.copyfile(art, base)
    refs = [("this page as drawn now - redraw this same page, changing only what the fix says", base)]
    refs += [r for r in render.references(slug, core.TAG, spec, ctx) if "as drawn before" not in r[0]]
    refs = refs[:render.MAX_REFS]
    sfx = render.sfx_words(spec, ctx)
    evalset.fixed(slug, n, base, note, _script_of(slug, n), sfx or False, refs[1:])
    from .. import chapter_review
    prompt = (render.prompt_for(spec, ctx, refs) + chapter_review.facts_text(slug, n) +
              f"\n\n**THE FIX.** Image 1 is this page as drawn now. Redraw it the same - same panels, "
              f"compositions, characters, colours and style - and change only this:\n{note}\n")
    _fix_jobs[jk] = {"state": "running", "started": time.time(), "note": note}
    render._update(slug, core.TAG, n, state="drawing", stage="drawing", attempt=1, job="fix", started=time.time())

    def work():
        t0 = time.time()
        try:
            img, report, cost = artcheck.draw_checked(
                lambda text, r: render.generate(render.art_model(slug), text, r, key), prompt, refs, key,
                script=f"{_script_of(slug, n)}{chapter_review.facts_text(slug, n)}\n\nThis drawing is a fix of the page: {note}", lettered=sfx or False,
                stage=render.stager(slug, core.TAG, n), keep=evalset.keeper(slug, "fix", n))
            art.write_bytes(img)
            proof.keep_drawing(slug, n, "redrawn")
            render._update(slug, core.TAG, n, cost=cost, error=None, sfx_art=bool(sfx),
                           check={"pass": report["pass"], "problems": report["problems"], "tries": len(report["attempts"])})
            usage.ledger(slug, "studio", "page-fix", render.art_model(slug), cost, time.time() - t0, page=n,
                         tries=len(report["attempts"]), check_pass=report["pass"])
            render.after_drawing(slug, core.TAG, n)      # the overlay files, balloons where the user placed them
            if letter:
                render._update(slug, core.TAG, n, stage="drawing", attempt=1, job="fix-letter")
                cost += _letter_with_model(slug, n, letter_note, key)      # and the page lettered whole
            render._update(slug, core.TAG, n, state="done", stage=None, seconds=round(time.time() - t0))
            _fix_jobs[jk] = {"state": "done", "cost": cost}
        except Exception as e:      # noqa: BLE001 - shown on the page
            render._update(slug, core.TAG, n, state="failed", error=str(e)[:400])
            _fix_jobs[jk] = {"state": "failed", "error": str(e)[:300]}
        finally:
            base.unlink(missing_ok=True)

    threading.Thread(target=work, daemon=True).start()
    return _fix_jobs[jk]


def page_state(slug, n):
    p = next((x for x in paging.pages(slug) if x["page"] == n), None)
    if not p:
        raise FileNotFoundError(f"no page {n}")
    from .. import easy
    from .. import lettering
    spec = lettering.page_spec(slug, n)
    panels = [[round(v, 4) for v in r] for _, r in sorted(lettering.panel_rects(spec).items())] if spec else []
    return {**p, "words": page_words(slug, n), "chat": page_chat(slug, n), "panels": panels,
            "fix": _fix_jobs.get((slug, n)) or {}, "earlier": bool(easy._earlier(slug, n)), "cost_page": core.COST_PAGE,
            "layout_job": drawing._layout_jobs.get((slug, n)) or {}, "now": time.time()}


