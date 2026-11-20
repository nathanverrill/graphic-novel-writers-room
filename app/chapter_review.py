"""Chapter review: the drawn, lettered chapter looked at as a whole, the way an editor reads it.

The art check looks at one page against its own layout, so a fact the script states once ("his
wrist bare" on the chapter's first page) never reaches the check of a page ten pages on. And
nothing looks at the lettering once it is placed. This reads the chapter, then each page, and
returns one report: the problems, each with a ready fix and its cost, for the person to tick.

    review(slug, chapter)        -> starts the job; report(slug, chapter) reads it
    apply(slug, chapter, ids)    -> runs the ticked fixes, then reviews those pages again

The steps:
  R1 facts     one call per chapter: what holds across its pages, each fact quoting its line
  R2 rules     no AI: a speaker's balloon style (Alpha's dark balloon), reading order in a panel
  R3 look      one vision call per lettered page: facts, script beats, faces covered, tails, order
  R4 fixes     each problem as a fix: a balloon change, a reorder, a placement pass, a redraw note,
               or a note for the showrunner (never a change of the script's words)
  R6 apply     edit -> redraw -> place -> balloon changes -> letter -> save, then R2 and R3 again

Item numbers are always the item's "i" - its index among ALL the page's layout items, figures
included - never its position in a list of lettering. That is what lettering.set_items takes.
"""
import concurrent.futures
import functools
import hashlib
import json
import os
import re
import threading
import time
import urllib.error

from . import artcheck, jobs, lettering, projects, prompts, proof, render, usage

TAG = "sunburst"
MODEL = artcheck.MODEL
WORKERS = max(1, int(os.getenv("REVIEW_WORKERS") or 8))
VERSION = 1                                  # bump when the prompts change: cached facts are redone
TAILED = ("balloon", "whisper", "thought", "shout")
ORDERED = (TAILED, ("caption",))             # each group is read in the script's order; a caption
                                             # sits in a corner by convention, so never trades spots with a balloon
COST = {"place": 0.10, "redraw": 0.60}       # what a fix is expected to cost, shown before it runs
_jobs = jobs.JobTable("studio.review")       # (slug, chapter) -> {"state", "stage", "done", "of", ...}
_io = threading.RLock()                      # report.json is read-edit-written by apply


# ---- where things are ---------------------------------------------------------------------------

def _chapter(slug, chapter):
    from . import studio
    c = next((c for c in studio.chapters(slug) if c["name"].lower() == str(chapter).strip().lower()), None)
    if not c:
        raise FileNotFoundError(f"no chapter {chapter!r} in chapters.json")
    return c


def _dir(slug, chapter):
    from . import studio
    d = studio._dir(slug) / "review" / projects.slugify(chapter)
    d.mkdir(parents=True, exist_ok=True)
    return d


def _art(slug, n):
    return render.folder(slug, TAG, "art") / f"p{n:02d}.png"


def _lettered(slug, n):
    """The page as a reader sees it, lettered again first if its lettering is older than the art."""
    art, let = _art(slug, n), render.folder(slug, TAG, "lettered") / f"p{n:02d}.png"
    if not art.is_file():
        return None
    if not let.is_file() or let.stat().st_mtime < art.stat().st_mtime:
        render.letter_pages(slug, TAG, [n])
    return let if let.is_file() else None


def _norm(t):
    t = (t or "").replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    return " ".join(re.sub(r"[^a-z0-9' ]", " ", t.lower()).split())


def _speaker(item):
    return (item.get("speaker") or "").upper().split(" (")[0].strip()


# ---- R1: the chapter's facts --------------------------------------------------------------------

FACTS_ASK = """You are the continuity editor of a graphic novel. Below is one chapter of its script.
The pages are drawn one at a time by an artist who sees only the page in front of them, so a fact
stated once - on the chapter's first page, in a style note, in a stage direction - is lost by the
pages after it. List those facts: what must stay true across the chapter's pages.

Look for:
- props: where each important object is and who has it (locked away, given, stolen, hidden);
- how characters look at that point: clothes, injuries, age - and in a flashback, how they looked
  then (younger, other clothes, other hair);
- the place, light and time of day of each scene;
- secrets: who must NOT be seen doing something, or what must stay hidden from whom;
- how a voice is shown, when the script says (a machine, a recording, a voice over a speaker).

Every fact must be stated in the text. Quote the words it comes from exactly as written, a short
quote (under 25 words). No interpretation, no guesses, nothing the text doesn't say. Say which of
the chapter's own pages (its PAGE numbers, as the script numbers them) the fact applies to.

Answer with JSON only:
{"facts": [{"fact": "Alex's father's watch is locked in the archive's central mechanism; Alex's wrist is bare", "quote": "Alex sleeps sitting against a stone wall, his wrist bare", "pages": "all"}]}"""


def _source(slug, c):
    """The chapter's text: the showrunner's draft when there is one, else the script's pages."""
    from . import studio
    f = proof._chapter_file(slug, c["first"])
    if f and f.is_file():
        return f.read_text()
    return "\n\n".join(studio._script_of(slug, n) for n in range(c["first"], c["last"] + 1))


def facts(slug, chapter, key=None, refresh=False):
    """(facts, cost): the chapter's facts, kept in facts.json until the chapter's text changes."""
    c = _chapter(slug, chapter)
    text = _source(slug, c)
    digest = hashlib.sha256(f"{VERSION}\n{text}".encode()).hexdigest()[:16]
    f = _dir(slug, c["name"]) / "facts.json"
    if f.is_file() and not refresh:
        kept = json.loads(f.read_text())
        if kept.get("digest") == digest:
            return kept["facts"], 0.0
    key = key or render.api_key(slug)
    t0 = time.time()
    answer, cost = artcheck._ask([{"type": "text", "text": FACTS_ASK + "\n\n=== THE CHAPTER ===\n\n" + text}], key, MODEL)
    got = (artcheck._json(answer) or {}).get("facts") or []
    said = _norm(text)
    kept = [{"fact": str(x.get("fact", "")).strip(), "quote": str(x.get("quote", "")).strip(),
             "pages": str(x.get("pages", "all")).strip()}
            for x in got if isinstance(x, dict) and x.get("fact") and _norm(x.get("quote")) and _norm(x.get("quote")) in said]
    usage.ledger(slug, "review", "chapter-facts", MODEL, cost, time.time() - t0, chapter=c["name"],
                 facts=len(kept), dropped=len(got) - len(kept))
    f.write_text(json.dumps({"digest": digest, "facts": kept}, ensure_ascii=False, indent=1))
    return kept, cost or 0.0


# ---- R2: rules, no AI -----------------------------------------------------------------------------

def _drawn(slug, n, spec):
    """({i: (x0, y0, x1, y1)}, {panel: (x, y, w, h)}): each lettering item's drawn box and each
    panel, as page fractions - the same layer the lettered page was made from."""
    ctx = prompts.context(slug)
    art = _art(slug, n)
    rects, size = None, None
    if art.is_file():
        from PIL import Image
        data = art.read_bytes()
        rects = lettering.detect_rects(spec, data)
        im = Image.open(art)
        size = (1000, round(1000 * im.height / im.width))
    rects = rects or lettering.panel_rects(spec)
    _, boxes, _ = lettering.layer(spec, {**ctx, "page_label": False, **({"page_size": size} if size else {})}, rects)
    return boxes, rects


def _before(a, b):
    """True when box a is read before box b: a is clearly higher, or they share a row and a is left."""
    ah, bh = a[3] - a[1], b[3] - b[1]
    overlap = min(a[3], b[3]) - max(a[1], b[1])
    if overlap > 0.5 * min(ah, bh):                    # one row: left to right
        return (a[0] + a[2]) / 2 <= (b[0] + b[2]) / 2
    return (a[1] + a[3]) / 2 <= (b[1] + b[3]) / 2      # else top to bottom


def styles(slug):
    """Each speaker's balloon style: {SPEAKER: {"invert": True, "no_tail": True}}.

    The book's own rule comes first: "speaker_styles" in production/round-settings.json, e.g.
    {"ALPHA": {"invert": true, "no_tail": true}} for a machine voice in a dark balloon with no tail.
    A speaker with no rule there gets one only when the book already keeps it: at least three of
    their balloons, three in four, agree. (Prosperity's chapters 1-4 letter Alpha dark 4 times in
    13, so no rule is learned for Alpha: it has to be set.)"""
    f = projects.project_dir(slug) / "round-settings.json"
    try:
        given = json.loads(f.read_text()).get("speaker_styles") or {} if f.is_file() else {}
    except (OSError, ValueError):
        given = {}
    given = {str(k).upper(): {k2: True for k2 in ("invert", "no_tail") if v.get(k2)}
             for k, v in given.items() if isinstance(v, dict)}
    count = {}
    for s in render.book(slug):
        for it in lettering.items(s):
            if it["type"] in TAILED and _speaker(it):
                c = count.setdefault(_speaker(it), [0, 0, 0])
                c[0] += 1
                c[1] += bool(it.get("invert"))
                c[2] += it.get("tail") == "none"
    out = {}
    for who, (n, inv, notail) in count.items():
        rule = {}
        if inv >= 3 and inv >= 0.75 * n:
            rule["invert"] = True
        if notail >= 3 and notail >= 0.75 * n:
            rule["no_tail"] = True
        if rule:
            out[who] = rule
    out.update({k: v for k, v in given.items() if v})
    return out


def rules(slug, n, book_styles=None):
    """Problems the layout alone shows: [{"kind", "panel", "item", "what", "action"}]."""
    spec = lettering.page_spec(slug, n)
    if not spec:
        return []
    book_styles = styles(slug) if book_styles is None else book_styles
    out = []
    for it in lettering.items(spec):
        rule = book_styles.get(_speaker(it)) if it["type"] in TAILED else None
        if not rule:
            continue
        change = {}
        if rule.get("invert") and not it.get("invert"):
            change["invert"] = True
        if rule.get("no_tail") and it.get("tail") != "none":
            change["tail"] = "none"
        if change:
            out.append({"kind": "style", "panel": it.get("panel"), "item": it["i"],
                        "what": f"{_speaker(it).title()}'s line \"{it['text'][:50]}\" isn't in {_speaker(it).title()}'s balloon style "
                                f"({'dark' if change.get('invert') else 'as the rest of the book'}{', no tail' if change.get('tail') else ''})",
                        "action": {"type": "lettering", "changes": {str(it["i"]): change}}})
    if not _art(slug, n).is_file():
        return out
    boxes, _ = _drawn(slug, n, spec)
    for panel in sorted({it.get("panel") for it in lettering.items(spec)} - {None}):
        wrong = []
        for group in ORDERED:
            its = _group(spec, panel, group, boxes)
            wrong += [(a, b) for a, b in zip(its, its[1:]) if not _before(boxes[a["i"]], boxes[b["i"]])]
        if wrong:
            a, b = wrong[0]
            out.append({"kind": "order", "panel": panel, "item": b["i"],
                        "what": f"panel {panel}: \"{b['text'][:40]}\" reads before \"{a['text'][:40]}\"" +
                                (f", and {len(wrong) - 1} more out of order" if len(wrong) > 1 else ""),
                        "action": {"type": "reorder", "panel": panel}})
    return out


def _group(spec, panel, kinds, boxes):
    return [it for it in lettering.items(spec) if it.get("panel") == panel and it["type"] in kinds and it["i"] in boxes]


def _out_of_order(slug, n, panel):
    spec = lettering.page_spec(slug, n)
    boxes, _ = _drawn(slug, n, spec)
    return sum(not _before(boxes[a["i"]], boxes[b["i"]])
               for group in ORDERED for its in [_group(spec, panel, group, boxes)] for a, b in zip(its, its[1:]))


def _reorder(slug, n, panel, tries=3):
    """Deal the panel's spots out again until it reads in order. Balloons of different sizes get
    nudged apart when they land, which can undo a swap, so this goes round up to `tries` times and
    keeps the arrangement with the fewest lines out of order. Returns how many are left."""
    spec = lettering.page_spec(slug, n)
    start = {str(it["i"]): {k: it[k] for k in ("x", "y") if k in it} for it in lettering.items(spec) if it.get("panel") == panel}
    best = (_out_of_order(slug, n, panel), start)
    for _ in range(tries):
        if best[0] == 0:
            break
        ch = reorder_changes(slug, n, panel)
        if not ch:
            break
        lettering.set_items(slug, n, ch)
        left = _out_of_order(slug, n, panel)
        if left < best[0]:
            best = (left, ch)
    keep = {i: v for i, v in best[1].items() if "x" in v and "y" in v}     # the best found, or where they started
    if keep:
        lettering.set_items(slug, n, keep)
    return best[0]


def reorder_changes(slug, n, panel):
    """{i: {"x", "y"}}: the panel's dialogue keeps the spots it has, dealt out again so the script's
    first line takes the spot read first. Words and tails stay with their lines."""
    spec = lettering.page_spec(slug, n)
    boxes, rects = _drawn(slug, n, spec)
    rx, ry, rw, rh = rects.get(panel, (0, 0, 1, 1))
    out = {}
    for group in ORDERED:
        its = _group(spec, panel, group, boxes)
        spots = sorted((boxes[it["i"]] for it in its), key=functools.cmp_to_key(lambda a, b: -1 if _before(a, b) else 1))
        for it, b in zip(its, spots):
            cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
            out[str(it["i"])] = {"x": round(max(0, min(100, (cx - rx) / rw * 100)), 1),
                                 "y": round(max(0, min(100, (cy - ry) / rh * 100)), 1)}
    return out


# ---- R3: the page look ----------------------------------------------------------------------------

PAGE_ASK = """You are the editor reviewing one finished, lettered page of a graphic novel against its
whole chapter. The art check has already looked at anatomy and spelling; don't repeat it. Look for
what only an editor who knows the chapter would catch:

1. FACTS. The art breaks one of the chapter's facts below, where this page's scene puts it in play:
   a prop that should be locked away shown on someone; a flashback character drawn as they look now;
   a secret drawn in the open. Don't apply a fact to a scene it doesn't cover.
2. BEATS. Something this page's script asks for is missing or reads differently: the wrong person
   doing it, an action meant to be hidden shown openly, a reaction drawn as its opposite.
3. LETTERING. A balloon or caption covers any part of a face, a hand, or the thing the panel is
   about. A tail points at someone other than its speaker. A reader would read the balloons in an
   order other than the numbered list. The same words appear twice (drawn into the art and lettered
   on top).

Don't report style choices, lighting or colour, camera angles, prop details that change nothing in
the story, or anatomy. A redraw costs money and can bring new mistakes, so report at most THREE
facts and beats on a page, the ones a reader would notice or that change the story; leave the rest.
Never ask the art to carry lettering (captions, balloons, document text): lettering is a separate layer.

For each problem give the panel, the kind, one plain sentence a showrunner can read, the lettering
item's number when it is about one item, and - for facts and beats only - the note an artist needs
to redraw just that, in one short sentence.

Answer with JSON only:
{"problems": [{"panel": 2, "kind": "fact", "what": "Alex wears his father's watch; it is locked in the archive this chapter", "item": null, "redraw": "Alex's wrists are bare: no watch or band on either wrist."}]}
"kind" is one of: fact, beat, covers, tail, order, double, other. An empty list when the page is right."""


def _page_prompt(slug, n, spec, chapter_facts):
    from . import studio
    lines = [f'#{it["i"]} panel {it.get("panel")}, {it["type"]}' + (f" ({it['speaker']})" if it.get("speaker") else "") + f': "{it["text"]}"'
             for it in lettering.items(spec) if it.get("text") and it["type"] != "location"]
    fx = "\n".join(f"- {f['fact']} (\"{f['quote']}\"; pages: {f['pages']})" for f in chapter_facts) or "(none)"
    cast = render._cast(slug, lettering.items(spec))
    return (PAGE_ASK + f"\n\n=== THE CHAPTER'S FACTS ===\n{fx}\n\n=== WHO IS WHO ===\n{cast}\n\n"
            f"=== THIS PAGE'S SCRIPT (page {n}) ===\n{studio._script_of(slug, n)}\n\n"
            f"=== THE LETTERING, IN THE SCRIPT'S ORDER (numbers are item numbers) ===\n" + "\n".join(lines))


def look(slug, n, chapter_facts, key=None):
    """(problems, cost): one look at the lettered page."""
    spec = lettering.page_spec(slug, n)
    page = _lettered(slug, n)
    if not spec or not page:
        return [], 0.0
    key = key or render.api_key(slug)
    t0 = time.time()
    try:
        answer, cost = artcheck._ask([{"type": "text", "text": _page_prompt(slug, n, spec, chapter_facts)},
                                      {"type": "image_url", "image_url": {"url": artcheck._url(page.read_bytes())}}], key, MODEL)
    except (urllib.error.URLError, TimeoutError) as e:
        why = ("the AI provider is out of credits" if "402" in str(e) else str(e))[:160]
        return [{"kind": "error", "panel": None, "item": None,
                 "what": f"This page wasn't looked at ({why}). Review the chapter again once that's fixed."}], 0.0
    known = {it["i"] for it in lettering.items(spec)}
    out = []
    for p in (artcheck._json(answer) or {}).get("problems") or []:
        if not isinstance(p, dict) or not p.get("what"):
            continue
        item = p.get("item")
        item = int(item) if str(item).isdigit() and int(item) in known else None
        out.append({"kind": str(p.get("kind") or "other"), "panel": p.get("panel"), "item": item,
                    "what": str(p["what"])[:300], "redraw": str(p.get("redraw") or "")[:400]})
    usage.ledger(slug, "review", "page-review", MODEL, cost, time.time() - t0, page=n, problems=len(out))
    return out, cost or 0.0


# ---- R4: fixes ------------------------------------------------------------------------------------

def fixes_for(n, found):
    """The page's problems as fixes, each {"id", "page", "kind", "what", "action", "cost", "checked"}.
    Each art problem is its own fix to tick, but the ticked ones of a page go into ONE redraw (so the
    page's first redraw fix carries the cost and the rest ride on it). A broken chapter fact is ticked
    to start with; other beats aren't. One placement pass covers every covered face and wrong tail;
    an order problem is a reorder of its panel, once."""
    out, place, panels = [], [], set()
    first_redraw = True

    def add(kind, what, action, cost=0.0, checked=True, detail=None):
        out.append({"id": f"p{n}-{len(out) + 1}", "page": n, "kind": kind, "what": what, "action": action,
                    "cost": cost, "checked": checked and action is not None, "detail": detail or []})

    for p in found:
        k = p["kind"]
        if k == "style":
            add("lettering", p["what"], p["action"])
        elif k == "order":
            if p.get("panel") not in panels and p.get("panel") is not None:
                panels.add(p["panel"])
                add("lettering", p["what"], {"type": "reorder", "panel": p["panel"]})
        elif k in ("fact", "beat") and p.get("redraw"):
            note = p["redraw"].replace("Change nothing else.", "").strip()
            add("redraw", f"{'fact' if k == 'fact' else 'beat'}: {p['what']}", {"type": "redraw", "note": note},
                COST["redraw"] if first_redraw else 0.0, checked=k == "fact")
            first_redraw = False
        elif k in ("covers", "tail"):
            place.append(p)
        elif k == "error":
            add("note", p["what"], None)
        else:
            add("note", p["what"], None)      # double text, words, other: for the showrunner, never a word change
    if place:
        add("placement", f"{len(place)} balloon problem{'s' if len(place) > 1 else ''}: re-place the page's balloons",
            {"type": "place"}, COST["place"], detail=[p["what"] for p in place])
    return out


# ---- the review job -------------------------------------------------------------------------------

def _save_report(slug, chapter, data):
    with _io:
        (_dir(slug, chapter) / "report.json").write_text(json.dumps(data, ensure_ascii=False, indent=1))


def report(slug, chapter):
    c = _chapter(slug, chapter)
    f = _dir(slug, c["name"]) / "report.json"
    with _io:
        data = json.loads(f.read_text()) if f.is_file() else None
    return {"chapter": c, "report": data, "job": _jobs.get((slug, c["name"])) or {}}


def _review_pages(slug, pages, chapter_facts, key, progress):
    """{n: [problem]} and the cost, R2 and R3 for each page, WORKERS pages at once."""
    book_styles = styles(slug)
    found, cost = {}, 0.0

    def one(n):
        try:
            a = rules(slug, n, book_styles)
        except Exception as e:      # noqa: BLE001 - one page never stops the review
            a = [{"kind": "error", "panel": None, "item": None, "what": f"rule checks failed: {e}"[:200]}]
        b, c = look(slug, n, chapter_facts, key)
        progress()
        return n, a + b, c

    with concurrent.futures.ThreadPoolExecutor(max_workers=WORKERS) as pool:
        for n, probs, c in pool.map(one, pages):
            found[n] = probs
            cost += c
    return found, cost


def review(slug, chapter):
    """Start the chapter's review in the background. Drawn pages only; a page not drawn is listed."""
    c = _chapter(slug, chapter)
    jk = (slug, c["name"])
    if (_jobs.get(jk) or {}).get("state") == "running":
        raise ValueError("this chapter is already being reviewed")
    key = render.api_key(slug)
    if not key:
        raise ValueError("this world has no AI access set (AI Config)")
    pages = [n for n in range(c["first"], c["last"] + 1) if _art(slug, n).is_file()]
    if not pages:
        raise ValueError("none of this chapter's pages are drawn yet")
    _jobs[jk] = {"state": "running", "stage": "reading the chapter", "done": 0, "of": len(pages), "started": time.time()}
    threading.Thread(target=_review, args=(slug, c, pages, key), daemon=True).start()
    return _jobs[jk]


def _review(slug, c, pages, key):
    jk, t0 = (slug, c["name"]), time.time()
    lock = threading.Lock()
    try:
        chapter_facts, cost = facts(slug, c["name"], key)
        _jobs[jk] = {**_jobs[jk], "stage": "looking at the pages"}

        def progress():
            with lock:
                _jobs[jk] = {**_jobs[jk], "done": _jobs[jk].get("done", 0) + 1}

        found, c2 = _review_pages(slug, pages, chapter_facts, key, progress)
        fixes = [f for n in pages for f in fixes_for(n, found[n])]
        data = {"chapter": c["name"], "pages": pages,
                "not_drawn": [n for n in range(c["first"], c["last"] + 1) if n not in pages],
                "facts": chapter_facts, "problems": {str(n): found[n] for n in pages}, "fixes": fixes,
                "cost": round(cost + c2, 4), "seconds": round(time.time() - t0), "at": time.time(), "applied": []}
        _save_report(slug, c["name"], data)
        _jobs[jk] = {"state": "done", "cost": data["cost"], "seconds": data["seconds"], "fixes": len(fixes)}
    except Exception as e:      # noqa: BLE001 - shown with the chapter
        _jobs[jk] = {"state": "failed", "error": str(e)[:300]}


# ---- R6: apply the ticked fixes -------------------------------------------------------------------

def apply(slug, chapter, ids):
    """Run the fixes ticked (by id) in the background: per page, open it, redraw, place, change
    balloons, letter it, save it - then review those pages again. A page you were already editing
    is left open; a page this opened is saved as its next version, not approved."""
    c = _chapter(slug, chapter)
    jk = (slug, c["name"])
    if (_jobs.get(jk) or {}).get("state") == "running":
        raise ValueError("this chapter is already being reviewed or fixed")
    data = report(slug, c["name"])["report"]
    if not data:
        raise ValueError("review the chapter first")
    chosen = [f for f in data["fixes"] if f["id"] in set(ids or []) and f.get("action")]
    if not chosen:
        raise ValueError("no fixes ticked")
    key = render.api_key(slug)
    if not key and any(f["action"]["type"] in ("redraw", "place") for f in chosen):
        raise ValueError("this world has no AI access set (AI Config)")
    by_page = {}
    for f in chosen:
        by_page.setdefault(f["page"], []).append(f)
    _jobs[jk] = {"state": "running", "stage": "fixing", "done": 0, "of": len(by_page), "started": time.time()}
    threading.Thread(target=_apply, args=(slug, c, by_page, key), daemon=True).start()
    return _jobs[jk]


def _wait_fix(slug, n, limit=1200):
    from . import studio
    t0 = time.time()
    while (studio._fix_jobs.get((slug, n)) or {}).get("state") == "running":
        if time.time() - t0 > limit:
            raise TimeoutError(f"page {n}'s redraw is still running after {limit // 60} minutes")
        time.sleep(2)
    job = studio._fix_jobs.get((slug, n)) or {}
    if job.get("state") == "failed":
        raise RuntimeError(f"the redraw failed: {job.get('error')}")


def fix_page(slug, n, fixes, key=None):
    """The ticked fixes of one page, in the order that keeps each one: the art first (a redraw
    re-places nothing already placed), then a placement pass, then the balloon changes and reorders
    (so a placement can't undo an order), then the overlay and the save. Returns what was done."""
    from . import studio
    done = []
    state = proof.page_status(slug, n)
    opened = not (state and state.get("editing"))
    if opened:
        proof.edit(slug, n)
    acts = [f["action"] for f in fixes]
    redraws = list(dict.fromkeys(a["note"].replace("Change nothing else.", "").strip() for a in acts if a["type"] == "redraw"))
    if redraws:
        studio.fix_page(slug, n, " ".join(redraws) + " Change nothing else.")
        _wait_fix(slug, n)
        done.append("redrawn")
    if any(a["type"] == "place" for a in acts):
        render.place_lettering(slug, TAG, [n], redo=True, tails_only=False)
        done.append("re-placed")
    changes = {}
    for a in acts:
        if a["type"] == "lettering":
            for i, ch in a["changes"].items():
                changes.setdefault(str(i), {}).update(ch)
    if changes:
        lettering.set_items(slug, n, changes)
        done.append(f"{len(changes)} balloon{'s' if len(changes) > 1 else ''} changed")
    for a in acts:
        if a["type"] == "reorder":
            left = _reorder(slug, n, a["panel"])
            done.append(f"panel {a['panel']} reordered" + (f" ({left} still out of order: move by hand)" if left else ""))
    studio._proof_refresh(slug, n)       # the overlay now, not in a background thread: the next look sees it
    if opened:
        proof.save(slug, n)
        done.append("saved")
    return done


def _apply(slug, c, by_page, key):
    jk, t0 = (slug, c["name"]), time.time()
    lock = threading.Lock()
    results = {}
    try:
        def one(n):
            try:
                r = {"done": fix_page(slug, n, by_page[n], key)}
            except Exception as e:      # noqa: BLE001 - one page never stops the rest
                r = {"error": str(e)[:300]}
            with lock:
                _jobs[jk] = {**_jobs[jk], "done": _jobs[jk].get("done", 0) + 1}
            return n, r

        with concurrent.futures.ThreadPoolExecutor(max_workers=WORKERS) as pool:
            for n, r in pool.map(one, sorted(by_page)):
                results[n] = r
        _jobs[jk] = {**_jobs[jk], "stage": "reviewing the fixed pages", "done": 0, "of": len(by_page)}
        chapter_facts, _ = facts(slug, c["name"], key)
        pages = [n for n in sorted(by_page) if "error" not in results[n]]

        def progress():
            with lock:
                _jobs[jk] = {**_jobs[jk], "done": _jobs[jk].get("done", 0) + 1}

        found, cost = _review_pages(slug, pages, chapter_facts, key, progress) if pages else ({}, 0.0)
        with _io:
            data = report(slug, c["name"])["report"]
            ids = {f["id"] for fs in by_page.values() for f in fs}
            data["applied"] = data.get("applied", []) + [{"at": time.time(), "fixes": sorted(ids), "results": {str(k): v for k, v in results.items()}}]
            for n in pages:
                data["problems"][str(n)] = found[n]
            data["fixes"] = [f for f in data["fixes"] if f["page"] not in pages] + [f for n in pages for f in fixes_for(n, found[n])]
            data["fixes"].sort(key=lambda f: (f["page"], f["id"]))
            data["cost"] = round(data.get("cost", 0) + cost, 4)
            _save_report(slug, c["name"], data)
        _jobs[jk] = {"state": "done", "applied": {str(k): v for k, v in results.items()}, "seconds": round(time.time() - t0)}
    except Exception as e:      # noqa: BLE001
        _jobs[jk] = {"state": "failed", "error": str(e)[:300], "applied": {str(k): v for k, v in results.items()}}


# ---- for the art check: the facts that hold on this page ----------------------------------------

def facts_text(slug, n):
    """The chapter's kept facts as text for page n's art check, "" when none are kept. Never calls
    a model: only a review writes facts.json."""
    from . import studio
    c = next((c for c in studio.chapters(slug) if c["first"] <= n <= c["last"]), None)
    if not c:
        return ""
    f = _dir(slug, c["name"]) / "facts.json"
    try:
        kept = json.loads(f.read_text())["facts"] if f.is_file() else []
    except (OSError, ValueError, KeyError):
        return ""
    if not kept:
        return ""
    return ("\n\n=== FACTS THAT HOLD ACROSS THIS CHAPTER (a drawing that breaks one where this page's scene "
            "puts it in play is a major problem) ===\n" + "\n".join(f"- {x['fact']}" for x in kept))
