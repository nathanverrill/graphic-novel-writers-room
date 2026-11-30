"""Draft translations: the book's lettering in another language, for a translator to finish.

The art carries no words (lettering.py draws them on a layer), so a translated page is the
same art with other text on the layer: no image model runs. The English is never touched.

    glossary(slug, lang)        names kept in English, fixed terms, who says tú/usted to whom
    draft(slug, lang)           one call per chapter -> items.json, every line with its English
    letter(slug, lang)          the language's lettered pages, and balloons that grew too big
    shorten(slug, lang)         one more ask for the lines flagged long
    export_xlsx(slug, lang)     the spreadsheet a translator fills in (final, notes)
    import_xlsx(slug, lang, f)  their finals back in; rows whose English changed are refused
    preview(slug, lang)         side-by-side HTML per chapter: English left, the language right

Everything is in data/worlds/<slug>/translations/<lang>/:

    glossary.md     edit it, then draft again: every chapter follows it
    items.json      {"p05.3": {page, i, type, speaker, en, draft, final, status, note}}
    lettered/       pNN.png, the page in the language
    preview/        one HTML page per chapter
    <slug>-<lang>.xlsx

    python -m app.translate <world> es-CO            # glossary, draft, letter, shorten, export
    python -m app.translate <world> es-CO --pages 5-16
"""
import concurrent.futures
import html
import io
import json
import os
import sys
import threading
import time

from . import artcheck, lettering, projects, prompts, render, usage

MODEL = "anthropic/claude-opus-5.5"
TAG = "sunburst"
LONG = 1.2               # a balloon this much bigger (by area) than the English one is flagged
WORKERS = max(1, int(os.getenv("TRANSLATE_WORKERS") or 5))

LOCALES = {
    "es-CO": ("Colombian Spanish",
              "Spanish as spoken in Colombia (Bogotá/Andean register by default). Choose usted, tú or vos "
              "per relationship: Colombians often use usted even with family and friends; set it in the "
              "glossary and keep it. Plural 'you' is ustedes. Colombian vocabulary where it is natural "
              "(e.g. 'parcero', 'chévere', 'bacano' only where the character's voice allows), never forced."),
    "es-419": ("Latin American Spanish",
               "Neutral Latin American Spanish, readable from Mexico to Argentina: tú for informal, usted "
               "for formal, ustedes for plural. No regional slang, no voseo, no vosotros."),
    "es-ES": ("Spain Spanish",
              "Spanish as spoken in Spain: vosotros for informal plural, tú/usted as in Spain, Spain "
              "vocabulary (ordenador, móvil, coche, vale)."),
    "pt-BR": ("Brazilian Portuguese",
              "Brazilian Portuguese: você for 'you', a gente where natural, Brazilian vocabulary and spelling."),
    "fr": ("French",
           "Standard French (France): tu/vous per relationship, set in the glossary and kept. French comics "
           "punctuation: a space before ! ? ; : and guillemets « » for quotes."),
}
_io = threading.RLock()


# ---- where things are ---------------------------------------------------------------------------

def check_lang(lang):
    if lang not in LOCALES:
        raise ValueError(f"{lang!r} isn't one of {', '.join(LOCALES)}")
    return lang


def folder(slug, lang, kind=None):
    d = projects.campaign_dir(slug) / "translations" / check_lang(lang)
    d = d / kind if kind else d
    d.mkdir(parents=True, exist_ok=True)
    return d


def english_dir(slug):
    """The English lettered from the same art as the translations, for the preview: the book's own
    lettered pages can be older than the art, and the two sides must be the same drawing."""
    d = projects.campaign_dir(slug) / "translations" / "en" / "lettered"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _items_file(slug, lang):
    return folder(slug, lang) / "items.json"


def load(slug, lang):
    f = _items_file(slug, lang)
    return json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}


def _save(slug, lang, data):
    f = _items_file(slug, lang)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(f)


def key_of(page, i):
    return f"p{page:02d}.{i}"


def _english(item):
    """The words the layer letters, without a "SPEAKER:" prefix (the layer drops it too)."""
    text = " ".join(str(item.get("text", "")).split())
    speaker = (item.get("speaker") or "").strip()
    if speaker and text.upper().startswith(speaker.upper() + ":"):
        text = text[len(speaker) + 1:].strip()
    return text


def chapters(slug, pages=None):
    """The book's chapters, clipped to the pages that are laid out (and to `pages`, if given)."""
    from . import studio
    have = {s["page"] for s in render.book(slug)}
    if pages:
        have &= set(pages)
    out = []
    for c in studio.chapters(slug) or [{"name": "Book", "first": min(have), "last": max(have)}]:
        ps = [n for n in range(int(c["first"]), int(c["last"]) + 1) if n in have]
        if ps:
            out.append({"name": c["name"], "pages": ps})
    return out


def text_of(row):
    """What a line letters: the translator's final, else the draft, else the English."""
    return row.get("final") or row.get("draft") or row.get("en") or ""


def stale(slug, lang):
    """Keys whose English changed since they were translated: {key: (was, now)}."""
    data, out = load(slug, lang), {}
    for spec in render.book(slug):
        for it in lettering.items(spec):
            k = key_of(spec["page"], it["i"])
            if k in data and data[k]["en"] != _english(it):
                out[k] = (data[k]["en"], _english(it))
    return out


# ---- the glossary -------------------------------------------------------------------------------

GLOSSARY_ASK = """You are preparing a graphic novel for translation into {name} ({lang}).
{guide}

Write the translator's glossary, in Markdown, from the book's characters, world and lettering below:

## Names kept as they are
People, places, houses, companies and invented proper nouns that stay in English (or as written).

## Terms
One line per invented or recurring term: English -> {name}, and a few words on why.

## Forms of address
For each relationship that speaks in the book, which form of "you" each uses to the other, and why.

## Voice
For each main character, one line on how their voice should sound in {name}.

Be concrete and short. Markdown only, no preamble."""


def glossary(slug, lang, key=None, refresh=False):
    """glossary.md: made once, then the translator's to edit. Returns its text."""
    f = folder(slug, lang) / "glossary.md"
    if f.is_file() and not refresh:
        return f.read_text(encoding="utf-8")
    name, guide = LOCALES[lang]
    lines = [f"{s['page']}: [{it.get('speaker') or it['type']}] {_english(it)}"
             for s in render.book(slug) for it in lettering.items(s)]
    prod = projects.project_dir(slug)
    ask = (GLOSSARY_ASK.format(name=name, lang=lang, guide=guide)
           + "\n\n=== CHARACTERS ===\n" + _read(prod / "characters.md")
           + "\n\n=== WORLD ===\n" + _read(prod / "world.md")
           + "\n\n=== EVERY LINE OF LETTERING (page: [speaker] text) ===\n" + "\n".join(lines))
    t0 = time.time()
    answer, cost = artcheck._ask([{"type": "text", "text": ask}], key or render.api_key(slug), MODEL)
    usage.ledger(slug, "translate", "glossary", MODEL, cost, time.time() - t0, lang=lang)
    text = f"# Glossary: {name} ({lang})\n\nMade by the room as a starting point. Edit it, then draft again.\n\n" + answer.strip() + "\n"
    f.write_text(text, encoding="utf-8")
    return text


def _read(p):
    return p.read_text(encoding="utf-8") if p.is_file() else "(none)"


# ---- the draft ----------------------------------------------------------------------------------

DRAFT_ASK = """Translate this chapter of a graphic novel's lettering into {name} ({lang}).
{guide}

This is a first draft for a professional translator to finish, so:
- Translate what each line says and how the character says it. Do not improve, explain, soften or
  add to the English. Keep its punctuation style (ellipses, dashes, exclamations), with the
  language's own conventions.
- Follow the glossary exactly: names kept, terms, forms of address.
- Balloons are small. Prefer the shorter natural phrasing; a translated line should be at most
  about 20% longer than the English.
- Lettering is drawn in capitals, so do not rely on case.
- Screens, signs and headlines are in-world text: translate them as that object would read.
- Sound effects (sfx): give the language's comic onomatopoeia, or keep the English if that is
  what comics in this language do.
- When a line has wordplay, a double meaning, a cultural reference or a choice the translator
  should look at, add a short "note" in English. Otherwise no note.

Each line has an id. Answer with JSON only, every id exactly once:
{{"lines": [{{"id": "p05.3", "text": "...", "note": ""}}]}}"""


def _chapter_block(specs):
    out = []
    for s in specs:
        out.append(f"\n--- PAGE {s['page']} ---")
        for n, p in enumerate((p for t in s.get("tiers") or [] for p in t.get("panels") or []), 1):
            out.append(f"Panel {n}: {p.get('description', '')[:600]}")
        for it in lettering.items(s):
            who = f" {it['speaker']}" if it.get("speaker") else ""
            out.append(f"[{key_of(s['page'], it['i'])}] {it['type']}{who} (panel {it.get('panel', '?')}): {_english(it)}")
    return "\n".join(out)


def _draft_chapter(slug, lang, c, gloss, key):
    name, guide = LOCALES[lang]
    specs = [s for s in render.book(slug) if s["page"] in c["pages"]]
    want = {key_of(s["page"], it["i"]): (s, it) for s in specs for it in lettering.items(s)}
    ask = (DRAFT_ASK.format(name=name, lang=lang, guide=guide)
           + "\n\n=== GLOSSARY ===\n" + gloss
           + f"\n\n=== {c['name'].upper()} (panel descriptions, then each line) ===\n" + _chapter_block(specs))
    t0, got, cost = time.time(), {}, 0.0
    for _ in range(2):           # a second ask for any ids the first answer left out
        missing = [k for k in want if k not in got]
        if not missing:
            break
        extra = "" if not got else "\n\nOnly these ids, which the last answer left out: " + ", ".join(missing)
        answer, c_cost = artcheck._ask([{"type": "text", "text": ask + extra}], key, MODEL)
        cost += c_cost or 0
        for line in (artcheck._json(answer) or {}).get("lines") or []:
            if isinstance(line, dict) and line.get("id") in want and str(line.get("text", "")).strip():
                got[line["id"]] = line
    usage.ledger(slug, "translate", "draft", MODEL, cost, time.time() - t0, lang=lang, chapter=c["name"],
                 lines=len(got), of=len(want))
    sfx_art = prompts.sfx_in_art(prompts.context(slug))
    rows = {}
    for k, (s, it) in want.items():
        line = got.get(k) or {}
        status = "missing" if not line else ("in art" if it["type"] == "sfx" and sfx_art else "draft")
        rows[k] = {"page": s["page"], "i": it["i"], "chapter": c["name"], "type": it["type"],
                   "speaker": it.get("speaker") or "", "en": _english(it),
                   "draft": " ".join(str(line.get("text", "")).split()), "final": "",
                   "status": status, "note": str(line.get("note") or "").strip()}
    return rows, cost


def draft(slug, lang, pages=None, key=None, keep_finals=True):
    """Draft every chapter (or the chapters `pages` touches), in parallel. Returns the cost.
    A line the translator has finished is kept unless its English changed."""
    key = key or render.api_key(slug)
    if not key:
        raise ValueError("no OpenRouter key: save one in the room's model settings")
    gloss = glossary(slug, lang, key)
    total = 0.0
    with concurrent.futures.ThreadPoolExecutor(WORKERS) as pool:
        jobs = [pool.submit(_draft_chapter, slug, lang, c, gloss, key) for c in chapters(slug, pages)]
        for job in concurrent.futures.as_completed(jobs):
            rows, cost = job.result()
            total += cost
            with _io:
                data = load(slug, lang)
                for k, row in rows.items():
                    old = data.get(k)
                    if keep_finals and old and old.get("final") and old["en"] == row["en"]:
                        row["final"], row["note"] = old["final"], old.get("note") or row["note"]
                        row["status"] = old.get("status", "done")
                    data[k] = row
                _save(slug, lang, data)
    return total


# ---- lettering ----------------------------------------------------------------------------------

def _spec_in(spec, data):
    out = json.loads(json.dumps(spec))
    for i, item in enumerate(out.get("items") or []):
        row = data.get(key_of(spec["page"], i))
        if row and item.get("type") in lettering.KINDS:
            item["text"] = _letterable(text_of(row))     # speaker stays: it picks the balloon style
    return out


SPELLED = {"œ": "oe", "Œ": "OE"}     # letters the lettering font lacks, spelled out on the page only


def _letterable(text):
    for ch, alt in SPELLED.items():
        text = text.replace(ch, alt)
    return text


def _boxes(art, spec, ctx):
    """(png layer, {item index: area}) as render.overlay draws it."""
    import cairosvg
    from PIL import Image
    im = Image.open(io.BytesIO(art))
    rects = lettering.detect_rects(spec, art)
    size = (1000, round(1000 * im.height / im.width))
    svg, boxes, _ = lettering.layer(spec, {**ctx, "page_label": False, "page_size": size}, rects)
    png = cairosvg.svg2png(bytestring=svg.encode(), output_width=im.width, output_height=im.height)
    return png, {int(i): max(1e-9, (b[2] - b[0]) * (b[3] - b[1])) for i, b in boxes.items()}


def letter(slug, lang, pages=None):
    """Letter the language's pages over the drawn art and flag balloons that grew past LONG.
    Returns {page: "ok" | why not}."""
    data = load(slug, lang)
    ctx = prompts.context(slug)
    drawn_sfx = {k for k, v in render.status(slug)["models"].get(TAG, {}).get("pages", {}).items() if v.get("sfx_art")}
    out_dir = folder(slug, lang, "lettered")
    results = {}
    for spec in render.book(slug):
        n = spec["page"]
        if pages and n not in pages:
            continue
        art_f = render.folder(slug, TAG, "art") / f"p{n:02d}.png"
        if not art_f.is_file():
            results[n] = "art not drawn yet"
            continue
        try:
            art = art_f.read_bytes()
            c = {**ctx, "skip_sfx": str(n) in drawn_sfx}
            en_png, en_boxes = _boxes(art, spec, c)
            (english_dir(slug) / f"p{n:02d}.png").write_bytes(render.letter(art, spec, ctx, en_png))
            png, boxes = _boxes(art, _spec_in(spec, data), c)
            (out_dir / f"p{n:02d}.png").write_bytes(render.letter(art, spec, ctx, png))
            for i, area in boxes.items():
                row = data.get(key_of(n, i))
                if not row or i not in en_boxes:
                    continue
                row["grew"] = round(area / en_boxes[i], 2)
                if row["status"] in ("draft", "long"):
                    row["status"] = "long" if row["grew"] > LONG else "draft"
            results[n] = "ok"
        except Exception as e:      # noqa: BLE001
            results[n] = str(e)[:200]
    with _io:
        fresh = load(slug, lang)
        for k, row in data.items():
            if k in fresh and "grew" in row:
                fresh[k]["grew"], fresh[k]["status"] = row["grew"], row["status"]
        _save(slug, lang, fresh)
    return results


SHORTEN_ASK = """These {name} ({lang}) lines from a graphic novel are too long for their balloons.
{guide}
For each, give a shorter version that says the same thing in the same voice, at most as long as
the English. Follow the glossary. If it can't be shorter without losing meaning, return the line
unchanged and say why in "note".

Answer with JSON only: {{"lines": [{{"id": "p05.3", "text": "...", "note": ""}}]}}"""


def shorten(slug, lang, key=None):
    """One more ask for the lines flagged long (drafts only, never a translator's final)."""
    data = load(slug, lang)
    long = {k: r for k, r in data.items() if r["status"] == "long" and not r.get("final")}
    if not long:
        return 0.0, []
    name, guide = LOCALES[lang]
    ask = (SHORTEN_ASK.format(name=name, lang=lang, guide=guide)
           + "\n\n=== GLOSSARY ===\n" + glossary(slug, lang)
           + "\n\n=== LINES (id | type speaker | English | too-long draft) ===\n"
           + "\n".join(f"{k} | {r['type']} {r['speaker']} | {r['en']} | {r['draft']}" for k, r in long.items()))
    t0 = time.time()
    answer, cost = artcheck._ask([{"type": "text", "text": ask}], key or render.api_key(slug), MODEL)
    usage.ledger(slug, "translate", "shorten", MODEL, cost, time.time() - t0, lang=lang, lines=len(long))
    changed = []
    with _io:
        data = load(slug, lang)
        for line in (artcheck._json(answer) or {}).get("lines") or []:
            k = isinstance(line, dict) and line.get("id")
            text = " ".join(str(line.get("text", "")).split()) if k else ""
            if k in long and text and text != data[k]["draft"]:
                data[k]["was"] = data[k]["draft"]
                data[k]["draft"] = text
                changed.append(k)
            if k in long and line.get("note"):
                data[k]["note"] = (data[k]["note"] + " " + str(line["note"]).strip()).strip()
        _save(slug, lang, data)
    return cost or 0.0, sorted({int(k[1:3]) for k in changed})


# ---- the spreadsheet ----------------------------------------------------------------------------

COLUMNS = ("id", "page", "type", "speaker", "English", "draft", "final", "status", "grew", "notes")
EDITABLE = ("final", "notes")


def export_xlsx(slug, lang):
    """<slug>-<lang>.xlsx: a tab per chapter, a flags tab, and es-compare for Spanish."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    data, old = load(slug, lang), stale(slug, lang)
    wb = Workbook()
    wb.remove(wb.active)
    bold, wrap = Font(bold=True), Alignment(wrap_text=True, vertical="top")
    edit = PatternFill("solid", fgColor="FFF6D5")
    widths = {"id": 9, "page": 6, "type": 9, "speaker": 14, "English": 45, "draft": 45, "final": 45,
              "status": 9, "grew": 6, "notes": 40}

    def sheet(title, cols, rows):
        ws = wb.create_sheet(title[:31])
        ws.append(list(cols))
        for c in ws[1]:
            c.font = bold
        for r in rows:
            ws.append(r)
        for idx, col in enumerate(cols, 1):
            letter = ws.cell(1, idx).column_letter
            ws.column_dimensions[letter].width = widths.get(col, 30)
            for cell in ws[letter][1:]:
                cell.alignment = wrap
                if col in EDITABLE:
                    cell.fill = edit
        ws.freeze_panes = "B2"
        return ws

    def row(k, r):
        status = "stale" if k in old else r["status"]
        return [k, r["page"], r["type"], r["speaker"], r["en"], r["draft"], r.get("final", ""), status,
                r.get("grew", ""), r.get("note", "")]

    by_ch = {}
    for k in sorted(data, key=lambda k: (data[k]["page"], data[k]["i"])):
        by_ch.setdefault(data[k]["chapter"], []).append(k)
    for ch, keys in by_ch.items():
        sheet(ch, COLUMNS, [row(k, data[k]) for k in keys])
    flags = [row(k, r) for k, r in sorted(data.items(), key=lambda kv: (kv[1]["page"], kv[1]["i"]))
             if k in old or r["status"] in ("long", "in art", "missing") or r.get("note")]
    sheet("flags", COLUMNS, flags)
    if lang.startswith("es-"):
        others = [l for l in LOCALES if l.startswith("es-") and _items_file(slug, l).is_file()]
        if len(others) > 1:
            all_ = {l: load(slug, l) for l in others}
            rows = []
            for k in sorted(data, key=lambda k: (data[k]["page"], data[k]["i"])):
                texts = [text_of(all_[l].get(k, {})) for l in others]
                if len(set(texts)) > 1:
                    rows.append([k, data[k]["page"], data[k]["en"], *texts])
            sheet("es-compare", ("id", "page", "English", *others), rows)
    f = folder(slug, lang) / f"{slug}-{lang}.xlsx"
    wb.save(f)
    return f


def import_xlsx(slug, lang, path):
    """Read final and notes back. A row whose English no longer matches the book is refused.
    Returns {"applied": n, "refused": [ids], "pages": [changed pages]}."""
    from openpyxl import load_workbook
    wb = load_workbook(path, read_only=True)
    applied, refused, pages = 0, [], set()
    with _io:
        data = load(slug, lang)
        current = {key_of(s["page"], it["i"]): _english(it) for s in render.book(slug) for it in lettering.items(s)}
        for ws in wb.worksheets:
            if ws.title in ("flags", "es-compare"):
                continue
            head = None
            for vals in ws.iter_rows(values_only=True):
                if head is None:
                    head = [str(v or "") for v in vals]
                    continue
                r = dict(zip(head, vals))
                k = r.get("id")
                if k not in data:
                    continue
                final = " ".join(str(r.get("final") or "").split())
                note = str(r.get("notes") or "").strip()
                if (final or note) and current.get(k) != (r.get("English") or ""):
                    refused.append(k)
                    continue
                if final != data[k].get("final", "") or note != data[k].get("note", ""):
                    data[k]["final"], data[k]["note"] = final, note
                    data[k]["status"] = "done" if final else data[k]["status"]
                    applied += 1
                    pages.add(data[k]["page"])
        _save(slug, lang, data)
    return {"applied": applied, "refused": refused, "pages": sorted(pages)}


# ---- the side-by-side preview -------------------------------------------------------------------

PAGE_CSS = """body{font:15px/1.45 system-ui,sans-serif;margin:0;background:#f4f2ec;color:#1b1b1b}
header{position:sticky;top:0;background:#1b1b1b;color:#f4f2ec;padding:10px 20px;display:flex;gap:18px;
align-items:baseline;flex-wrap:wrap;z-index:2}header a{color:#f4d978}h1{font-size:17px;margin:0}
section{padding:22px 20px;border-bottom:1px solid #d9d5ca}h2{font-size:15px;margin:0 0 10px}
.pair{display:grid;grid-template-columns:1fr 1fr;gap:14px}.pair figure{margin:0}
.pair img{width:100%;display:block;box-shadow:0 1px 4px #0003}figcaption{font-size:12px;color:#666;margin:4px 0}
table{border-collapse:collapse;width:100%;margin-top:12px;font-size:13.5px}td,th{border-top:1px solid #ddd;
padding:5px 8px;text-align:left;vertical-align:top}th{font-weight:600;color:#555}
.long td{background:#fff1d6}.stale td{background:#fde2e2}.inart td{color:#888}.note{color:#6a5a2a;font-size:12.5px}"""


def preview(slug, lang):
    """preview/<chapter>.html per chapter, and preview/index.html. Returns the index path."""
    data, old = load(slug, lang), stale(slug, lang)
    name = LOCALES[lang][0]
    out = folder(slug, lang, "preview")
    en_dir = english_dir(slug)
    tr_dir = folder(slug, lang, "lettered")
    chs = chapters(slug)
    links = " ".join(f'<a href="{projects.slugify(c["name"])}.html">{html.escape(c["name"])}</a>' for c in chs)
    for c in chs:
        body = []
        for n in c["pages"]:
            rows = sorted((r for r in data.values() if r["page"] == n), key=lambda r: r["i"])
            trs = []
            for r in rows:
                k = key_of(n, r["i"])
                cls = "stale" if k in old else {"long": "long", "in art": "inart"}.get(r["status"], "")
                note = f'<div class="note">{html.escape(r["note"])}</div>' if r.get("note") else ""
                grew = f' ({r["grew"]:.0%})' if r.get("grew") else ""
                trs.append(f'<tr class="{cls}"><td>{k}</td><td>{html.escape(r["speaker"] or r["type"])}</td>'
                           f'<td>{html.escape(r["en"])}</td><td>{html.escape(text_of(r))}{note}</td>'
                           f'<td>{html.escape("stale" if k in old else r["status"])}{grew}</td></tr>')
            body.append(
                f'<section id="p{n}"><h2>Page {n}</h2><div class="pair">'
                f'<figure><figcaption>English</figcaption><img loading="lazy" src="{os.path.relpath(en_dir / f"p{n:02d}.png", out)}"></figure>'
                f'<figure><figcaption>{html.escape(name)}</figcaption><img loading="lazy" src="{os.path.relpath(tr_dir / f"p{n:02d}.png", out)}"></figure>'
                f'</div><table><tr><th>id</th><th>who</th><th>English</th><th>{html.escape(lang)}</th><th>status</th></tr>'
                + "".join(trs) + "</table></section>")
        (out / f"{projects.slugify(c['name'])}.html").write_text(
            f'<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{html.escape(c["name"])} · {lang}</title><style>{PAGE_CSS}</style>'
            f'<header><h1>{html.escape(c["name"])} · {html.escape(name)}</h1>{links}'
            f'<span style="color:#aaa">orange: balloon grew over {LONG - 1:.0%} · red: English changed · grey: drawn in the art</span></header>'
            + "".join(body), encoding="utf-8")
    counts = {}
    for k, r in data.items():
        s = "stale" if k in old else r["status"]
        counts[s] = counts.get(s, 0) + 1
    index = out / "index.html"
    index.write_text(
        f'<!doctype html><meta charset="utf-8"><title>{slug} · {lang}</title><style>{PAGE_CSS}</style>'
        f'<header><h1>{html.escape(slug)} · {html.escape(name)}</h1>{links}</header><section>'
        + "".join(f"<div>{html.escape(s)}: {n}</div>" for s, n in sorted(counts.items())) + "</section>",
        encoding="utf-8")
    return index


# ---- the whole run ------------------------------------------------------------------------------

def _pages(arg):
    out = set()
    for part in (arg or "").split(","):
        if "-" in part:
            a, b = part.split("-")
            out |= set(range(int(a), int(b) + 1))
        elif part.strip():
            out.add(int(part))
    return out or None


def run(slug, lang, pages=None, say=print):
    t0 = time.time()
    say(f"glossary: {folder(slug, lang) / 'glossary.md'}")
    glossary(slug, lang)
    cost = draft(slug, lang, pages)
    say(f"draft: ${cost:.2f}")
    res = letter(slug, lang, pages)
    bad = {n: r for n, r in res.items() if r != "ok"}
    say(f"lettered {len(res) - len(bad)} pages" + (f"; not: {bad}" if bad else ""))
    c2, redo = shorten(slug, lang)
    if redo:
        letter(slug, lang, set(redo))
        say(f"shortened lines on {len(redo)} pages: ${c2:.2f}")
    data = load(slug, lang)
    counts = {}
    for r in data.values():
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    say(f"lines: {counts}")
    say(f"spreadsheet: {export_xlsx(slug, lang)}")
    say(f"preview: {preview(slug, lang)}")
    say(f"total ${cost + c2:.2f}, {time.time() - t0:.0f}s")


if __name__ == "__main__":
    args = sys.argv[1:]
    p = None
    if "--pages" in args:
        j = args.index("--pages")
        p = _pages(args[j + 1])
        del args[j:j + 2]
    run(args[0], args[1], p)
