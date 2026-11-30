"""The art check: a vision model looks at every drawn page for what image models get wrong -
fingers, limbs, faces, clones, garbled text, characters off their locks - before the page is kept.

    check(art, script, refs, key)  ->  {"pass": bool, "problems": [{"panel", "severity", "what"}], "cost"}
    draw_checked(generate, prompt, refs, key)  ->  (art, report, cost): drawn, checked, and redrawn
                                                  with the problems named until it passes or tries run out

A page passes with no "major" problem. Minor problems are recorded, never redrawn for. A major
hands, bodies or faces claim is confirmed on an enlarged crop first; one the close-up doesn't bear
out is kept as minor and marked unconfirmed (small hands are where checkers see ghosts).

On art-only pages (lettered False, or only the sound effects) the checker also transcribes every
piece of writing it sees, and drawn_words() fails the page for a balloon or caption, or for any
of the page's own lines drawn in as anything (a sign that reads like the dialogue counts).
"""
import base64
import io
import json
import re
import urllib.error
import urllib.request

from . import aiconfig

MODEL = "anthropic/claude-opus-5.5"    # the art reviewer, the page sent as image bytes (gemini-3.1-pro-preview to 2026-10-15, gemini-4-argon to 10-17, llama-4-maverick to 10-21)
TRIES = 3          # the first drawing and two redraws
TIMEOUT = 300

ASK = """You are the art checker for a graphic novel. Image models make the same mistakes again and
again; your job is to catch them on this page before it is printed. Look at every panel closely.

Check, panel by panel:
1. HANDS. Count the fingers on every hand large enough to read: a human hand has a thumb and four
   fingers. Flag extra, missing, fused or boneless fingers, two thumbs, a hand on backwards, a hand
   that melts into an object.
2. BODIES. Extra or missing arms or legs, limbs that come from nowhere, impossible joints, bodies
   merged with each other or with furniture, a head on the wrong way, broken necks, feet sinking into
   floors.
3. FACES. Eyes that don't match or look in two directions, melted or smeared features, extra eyes or
   teeth, a crowd of identical cloned faces, the same named character twice in one panel.
4. CHARACTERS. Compare each named character with their attached reference sheet, if any: wrong
   design, colours, age, hair, costume, or a robot drawn as a different robot.
5. LETTERING. Read every balloon, caption and sign. Flag misspellings, garbled or invented words,
   gibberish signage, lines that are not in the script, script lines that are missing, balloon tails
   pointing at the wrong speaker, balloons that read out of order. Lettering of the panel
   descriptions or stage directions (text meant as instructions) is a major problem.
6. CRAFT. Objects floating or fused, broken perspective that reads as an error, panel borders that
   break or overlap by mistake, a panel that is unreadable mush.
7. SCRIPT. A panel or beat the script asks for that is missing or shows the wrong action.

Severity: "major" only for what a reader would trip over at reading size:
- any misspelled, garbled or invented word in a balloon or caption, or a clearly misspelled sign;
- a balloon tail on the wrong speaker, balloons read in the wrong order, speaker names, stage
  directions or panel descriptions lettered onto the page, a script line missing;
- the wrong person in a role (one character drawn with another's design), a character twice in a
  panel, a character's design clearly changed (different face, hair, costume, colours, robot);
- a real anatomy error you can clearly see; a panel that doesn't read; a story action missing.
Everything else is "minor": a design mirrored left-to-right, a patch or marking on the other side,
lighting, camera angle or prop details that differ from the script, tiny background text. Don't
report style choices. Don't guess about hands too small to read.

Answer with JSON only, no prose around it. "kind" is one of hands, bodies, faces, characters,
lettering, craft, script. "box" is where the problem is, as [ymin, xmin, ymax, xmax] on a 0-1000
scale of the whole page:
{"problems": [{"panel": 1, "kind": "hands", "severity": "major", "what": "Alex's left hand has six fingers", "box": [120, 300, 180, 380]}]}
An empty list when the page is clean."""

# The showrunner's standing checks (2026-10-15): every one is MAJOR when you can see it, on every page.
ALWAYS = """
ALWAYS CHECK, EVERY PAGE - each of these is MAJOR when you can see it:
- Hands: every person has one LEFT hand on the left arm and one RIGHT hand on the right arm (thumb on the correct side). Two right hands, two left hands, or a hand on the wrong arm is major. A pointing arm must end in its own hand. Five fingers on every readable hand.
- Poses and physics: nobody sits or stands balanced on top of a thin railing, floats, or passes through an object. People sit on solid ledges, steps, crates or chairs.
- Eyelines: a speaker faces and looks at the person they are talking to; nobody looks at someone awkwardly, sideways, or at the wrong thing. Two people in conversation face each other.
- Objects a character looks at (a photo, paper, sketch, screen, watch) face THE CHARACTER, not the reader.
- No body part (crotch, elbow, back) beside another character's face; close two-shots are face to face at eye level.
- People who are together in the script stay together: nobody walks away with their back to the person they are with.
- Continuity: lighting, place and mood stay the same across adjacent panels of one continuous moment.
- Setting: each panel is in the place the script says (a scene in a home stays in that home; no stray outdoor or industrial background).
- Tone: the expressions match the script (hard times are not drawn as happy or celebratory).
- Characters match their locks exactly; one character is never drawn with another's design (Alex's daughter is never drawn as Ada).
- Lettering, when there is lettering: every balloon tail points at the character who speaks that line; no balloon or caption covers ANY part of a face; no text that is not in the script (no invented captions, titles or place names); every word spelled and punctuated exactly.
"""

CONFIRM = """This is a close-up from a graphic novel page. Look for drawing mistakes in the {kind} here:
for hands, count the fingers you can clearly see on each hand (a finger hidden by an object or the
angle is not missing; a thumb and four fingers is correct) and look for fused or extra fingers; for
bodies, extra, missing or impossible limbs; for faces, mismatched or melted features. Report only
mistakes you can clearly see, not ones you suspect. Answer with JSON only:
{{"mistakes": ["..."]}}, an empty list when the drawing is correct or too small to judge."""
CONFIRM_MODEL = "anthropic/claude-opus-5.5"   # a second pair of eyes, not the first checker again
ZOOMED = {"hands", "bodies", "faces"}       # small-detail claims are confirmed on a close-up


def _url(data, mime="image/png"):
    return f"data:{mime};base64," + base64.b64encode(data).decode()


def _ask(content, key, model):
    """(text, cost) from one chat call; raises on a network failure."""
    body = {"model": model, "messages": [{"role": "user", "content": content}], "temperature": 0}
    req = aiconfig.request(key, "/chat/completions", body, "artcheck")
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            data = json.loads(r.read())
    except urllib.error.HTTPError as e:
        aiconfig.noticed(key, e.code)
        raise
    return (data.get("choices") or [{}])[0].get("message", {}).get("content") or "", (data.get("usage") or {}).get("cost") or 0


def _json(text):
    m = re.search(r"\{.*\}", text or "", re.S)
    try:
        return json.loads(m.group(0)) if m else None
    except json.JSONDecodeError:
        return None


def crop(art, box, pad=0.35, side=768):
    """The flagged area, padded by a share of its own size and enlarged, as PNG bytes; None
    without a usable box."""
    from PIL import Image
    try:
        y0, x0, y1, x1 = [float(v) / 1000 for v in box]
    except (TypeError, ValueError):
        return None
    im = Image.open(io.BytesIO(art)).convert("RGB")
    w, h = im.size
    px, py = max(0.015, (x1 - x0) * pad), max(0.01, (y1 - y0) * pad)
    x0, y0, x1, y1 = max(0, x0 - px), max(0, y0 - py), min(1, x1 + px), min(1, y1 + py)
    if x1 <= x0 or y1 <= y0:
        return None
    c = im.crop((int(x0 * w), int(y0 * h), int(x1 * w), int(y1 * h)))
    size = (side, max(1, int(side * c.height / c.width))) if c.width >= c.height else (max(1, int(side * c.width / c.height)), side)
    buf = io.BytesIO()
    c.resize(size, Image.LANCZOS).save(buf, "PNG")
    return buf.getvalue()


def confirm(art, problem, key, model=CONFIRM_MODEL):
    """(real, cost): a second, blind look at a hands/bodies/faces claim on an enlarged crop - the
    second model is not told the claim, only what kind of thing to look at."""
    close = crop(art, problem.get("box"))
    if close is None:
        return True, 0
    text, cost = _ask([{"type": "text", "text": CONFIRM.format(kind=problem.get("kind", "drawing"))},
                       {"type": "image_url", "image_url": {"url": _url(close)}}], key, model)
    verdict = _json(text)
    return bool(verdict.get("mistakes")) if verdict else True, cost


# Art-only pages: the checker also writes down every piece of writing it can read, and the app
# decides (drawn_words) - a balloon or caption, or a script line drawn as anything, fails the page.
# The words go on their own layer; drawn in, they get lettered twice (UX review, point 4).
TRANSCRIBE = ("\n\nAlso list, under \"text\", every piece of writing you can read anywhere in the art, exactly as "
              "written, even partly: {\"text\": \"...\", \"where\": \"balloon\" | \"caption\" | \"sfx\" | \"sign\" | "
              "\"screen\" | \"other\", \"panel\": 1, \"box\": [ymin, xmin, ymax, xmax]}. \"balloon\" is any speech or "
              "thought balloon, \"caption\" any box of narration. An empty list when the art carries no writing. "
              "The answer is then {\"problems\": [...], \"text\": [...]}.")

UNLETTERED = ("\n\nTHIS PAGE IS ART ONLY: the lettering is added later on its own layer. Don't check for script "
              "lines. Any balloon, caption or lettered dialogue drawn into the art is a major problem; in-world "
              "signs and screens are fine if spelled correctly.")


UNLETTERED_SFX = ("\n\nTHIS PAGE IS ART PLUS SOUND EFFECTS: balloons and captions are added later on their own layer. "
                  "Don't check for script lines. The only lettering drawn into the art should be these sound effects, "
                  "each spelled exactly: {sfx}. A sound effect misspelled, missing or doubled is a major problem; any "
                  "balloon, caption or lettered dialogue drawn into the art is a major problem; in-world signs and "
                  "screens are fine if spelled correctly.")


# A book can ask for stricter checks (round-settings.json "art_check": "strict"): words on in-world
# objects must be blank, and props are held to the script. What the script asks for on purpose
# (an over-the-shoulder shot, a speaker looking away...) is not reported.
STRICT = """
THIS BOOK'S STRICTER RULES - they override anything above that calls these minor or fine:
- Words drawn on in-world screens, signs, cards, labels or posters are MAJOR: these must be drawn blank (the words are lettered later). Sound effects listed for the page are the only lettering allowed in the art.
- A worn item (a watch, a wrist band) on the wrong side is MAJOR, not a mirrored detail.
- An object the script hasn't introduced yet, an object carried over from a scene that has ended, or the wrong count of a scripted object is MAJOR.
- When the script or art notes ask for an over-the-shoulder shot, a speaker looking away, an object turned to the reader, or a state that differs from a character's reference (such as a robot's eyes dull before it wakes), that is the script, not a mistake: don't report it.
"""
SIGNS_FINE = " in-world signs and screens are fine if spelled correctly."


WORD = re.compile(r"[a-z0-9']+")
SCRIPT_ITEM = re.compile(r"^panel [^,\n]*, (\w+): [^:\n]*: (.+)$", re.M | re.I)    # onepage._script_of's lines


def _norm(text):
    return WORD.findall(str(text or "").lower().replace("\u2019", "'"))


def script_words(script):
    """The balloon and caption lines in a page's script, as _script_of writes them."""
    return [t.strip() for kind, t in SCRIPT_ITEM.findall(script or "") if kind.lower() != "sfx"]


def _is_line(found, line):
    """Whether text read in the art is (most of) one of the page's lines."""
    common = len(set(found) & set(line))
    if len(found) >= 3:
        return common >= 3 and common >= 0.6 * len(set(found))
    return bool(found) and found == line


def drawn_words(found, words, sfx=""):
    """Major problems for writing in art-only art: anything in a balloon or caption, and any of
    the page's own lines (words) wherever it is drawn. Signs, screens and the page's sound
    effects (sfx, as check() gets them) are fine."""
    lines = [_norm(w) for w in words or [] if _norm(w)]
    allowed = {" ".join(_norm(x)) for x in re.findall(r'"([^"]+)"', sfx or "")}
    out = []
    for t in found or []:
        if not isinstance(t, dict):
            continue
        text, where = str(t.get("text") or "").strip(), str(t.get("where") or "other").lower()
        n = _norm(text)
        if not n:
            continue
        if where in ("balloon", "caption"):
            why = f"a {where} drawn into the art"
        elif " ".join(n) not in allowed and any(_is_line(n, line) for line in lines):
            why = f"a line of the script drawn into the art as a {where}"
        else:
            continue
        out.append({"panel": t.get("panel"), "kind": "lettering", "severity": "major", "box": t.get("box"),
                    "drawn_words": True,
                    "what": f'{why}: "{text[:120]}" - the words are lettered later on their own layer'})
    return out


def check(art, script, refs, key, model=MODEL, lettered=True, words=None, strict=False):
    """lettered: True (the page carries all its lettering), False (art only), or the sound
    effects, as text, when the art carries those and nothing else. words: the page's balloon
    and caption lines, which an art-only page must not show (else read from the script).
    strict: the book's stricter rules (STRICT)."""
    tail = "" if lettered is True else (UNLETTERED_SFX.format(sfx=lettered) if lettered else UNLETTERED) + TRANSCRIBE
    if strict:
        tail = tail.replace(";" + SIGNS_FINE, ".") + STRICT
    ask = ASK + ALWAYS + tail
    content = [{"type": "text", "text": ask + "\n\n=== THE SCRIPT FOR THIS PAGE ===\n\n" + (script or "(none)")}]
    for label, path in refs or []:
        content += [{"type": "text", "text": f"Reference: {label}"},
                    {"type": "image_url", "image_url": {"url": _url(path.read_bytes())}}]
    content += [{"type": "text", "text": "THE PAGE TO CHECK:"}, {"type": "image_url", "image_url": {"url": _url(art)}}]
    try:
        text, cost = _ask(content, key, model)
    except (urllib.error.URLError, TimeoutError) as e:
        return {"pass": True, "problems": [], "cost": None, "error": f"check did not run: {e}"[:300]}
    answer = _json(text)
    if not answer or not isinstance(answer.get("problems"), list):
        return {"pass": True, "problems": [], "cost": cost, "error": "unreadable answer"}
    problems = answer["problems"]
    if lettered is not True:
        problems += drawn_words(answer.get("text"), script_words(script) if words is None else words,
                                lettered or "")
    for p in problems:
        if p.get("severity") == "major" and p.get("kind") in ZOOMED:
            try:
                real, c = confirm(art, p, key)
            except (urllib.error.URLError, TimeoutError):
                real, c = True, 0
            cost += c
            if not real:
                p["severity"], p["unconfirmed"] = "minor", True
    return {"pass": not any(p.get("severity") == "major" for p in problems), "problems": problems, "cost": cost}


def fix_note(problems):
    drawn = any(p.get("drawn_words") for p in problems)
    return ("\n\nTHE LAST DRAWING OF THIS PAGE FAILED THE ART CHECK. Draw it fresh and avoid these mistakes:\n"
            + "\n".join(f"- panel {p.get('panel', '?')}: {p.get('what')}" for p in problems if p.get("severity") == "major")
            + ("\nDraw NO speech balloons, captions or dialogue anywhere in the art: leave the space empty; "
               "the words are added later on their own layer." if drawn else "")
            + "\nEvery visible hand has a thumb and four fingers. Every word is spelled exactly as written.")


def draw_checked(generate, prompt, refs, key, script=None, tries=TRIES, lettered=True, stage=None, keep=None,
                 words=None, strict=False):
    """Draw, check, redraw with the problems named. Keeps the drawing with the fewest major problems.
    stage(name, attempt), if given, hears "drawing" and "checking" as each try moves on.
    keep(drawn, script, refs, lettered, model), if given, gets every attempt as (art, report, kept)
    for the eval set (evalset.keeper); it never fails the drawing."""
    best, total, history, drawn = None, 0.0, [], []
    note = ""
    stage = stage or (lambda name, attempt: None)
    for attempt in range(1, tries + 1):
        stage("drawing", attempt)
        art, cost = generate(prompt + note, refs)
        stage("checking", attempt)
        report = check(art, script or prompt, refs, key, lettered=lettered, words=words, strict=strict)
        total += (cost or 0) + (report.get("cost") or 0)
        majors = sum(p.get("severity") == "major" for p in report["problems"])
        history.append({"attempt": attempt, "majors": majors, "problems": report["problems"], "error": report.get("error")})
        drawn.append((art, report))
        if best is None or majors < best[0]:
            best = (majors, art, report)
        if report["pass"]:
            break
        note = fix_note(report["problems"])
    majors, art, report = best
    if keep:
        try:
            keep([(a, r, a is art) for a, r in drawn], script or prompt, refs, lettered, MODEL)
        except Exception:      # noqa: BLE001 - the eval set never costs a drawing
            pass
    return art, {**report, "attempts": history}, total
