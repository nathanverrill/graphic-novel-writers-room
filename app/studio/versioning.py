"""Versions: a named copy of the book's words and pages."""
import json
import os
import re
import shutil
import time
from .. import projects, render
from . import core, shelf

# ---- versions ------------------------------------------------------------------------------

SNAP_DIRS = (projects.INPUT, projects.REFERENCES, projects.RULES, projects.DRAFTS,
             f"renders/{core.TAG}/art", f"renders/{core.TAG}/lettered", f"renders/{core.TAG}/lettered-model", f"renders/{core.TAG}/overlay", "style/locks")
SNAP_FILES = (projects.PRE, projects.PROD)      # their top-level files, not their rounds


def versions(slug):
    d = core._dir(slug) / "versions"
    out = []
    for p in sorted(d.iterdir(), reverse=True) if d.is_dir() else []:
        try:
            out.append(json.loads((p / "meta.json").read_text()))
        except (OSError, ValueError):
            continue
    return out


def _copier(base, prev):
    """shutil.copy2, except a file the newest version already holds unchanged becomes a hard link
    to that version's copy, so an unchanged page costs no space. Unchanged: same size and time
    (copy2 keeps the time); where the disk keeps whole seconds only (a Docker Desktop bind mount),
    same bytes too. Safe because nothing writes into a version after it is saved."""
    import filecmp

    def copy(src, dst):
        old = prev / os.path.relpath(src, base) if prev else None
        if old is not None and old.is_file():
            a, b = os.stat(src), old.stat()
            if a.st_size == b.st_size and (a.st_mtime_ns == b.st_mtime_ns or (
                    a.st_mtime_ns // 10**9 == b.st_mtime_ns // 10**9 and filecmp.cmp(src, old, shallow=False))):
                try:
                    os.link(old, dst)
                    return dst
                except OSError:
                    pass
        return shutil.copy2(src, dst)
    return copy


def book_major(slug):
    """The book version being worked on: 1, and one more for each version saved by hand. Kept in
    studio/, outside the versions, so bringing one back never reuses a number."""
    try:
        return int(json.loads((core._dir(slug) / "book.json").read_text())["major"])
    except (OSError, ValueError, KeyError, TypeError):
        return 1


def save_version(slug, name, auto=False):
    name = (name or "").strip()[:80] or time.strftime("%b %d %H:%M")
    number = None if auto else book_major(slug)
    vid = time.strftime("%Y%m%d-%H%M%S") + "-" + (re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40] or "v")
    base, to = projects.campaign_dir(slug), core._dir(slug) / "versions" / vid
    prev = next((core._dir(slug) / "versions" / v["id"] for v in versions(slug)), None)
    copy = _copier(base, prev)
    for sub in SNAP_DIRS:
        if (base / sub).is_dir():
            shutil.copytree(base / sub, to / sub, ignore=shutil.ignore_patterns(".*", "previous"), copy_function=copy)
    for sub in SNAP_FILES:
        for p in (base / sub).glob("*") if (base / sub).is_dir() else []:
            if p.is_file():
                (to / sub).mkdir(parents=True, exist_ok=True)
                copy(str(p), str(to / sub / p.name))
    drawn = len(list((to / f"renders/{core.TAG}/art").glob("p*.png"))) if (to / f"renders/{core.TAG}/art").is_dir() else 0
    meta = {"id": vid, "name": name, "t": time.time(), "auto": auto, "drawn": drawn,
            "pages": len(render.book(slug)), "number": number}
    to.mkdir(parents=True, exist_ok=True)
    (to / "meta.json").write_text(json.dumps(meta, indent=1))
    if number:
        core._dir(slug).mkdir(parents=True, exist_ok=True)
        (core._dir(slug) / "book.json").write_text(json.dumps({"major": number + 1}))
    return meta


def _version_dir(slug, vid):
    if not re.fullmatch(r"[0-9]{8}-[0-9]{6}-[a-z0-9-]+", vid or ""):
        raise ValueError("no such version")
    d = core._dir(slug) / "versions" / vid
    if not d.is_dir():
        raise FileNotFoundError(vid)
    return d


def version_page(slug, vid, n):
    d = _version_dir(slug, vid) / "renders" / core.TAG
    for kind in ("lettered", "art"):
        p = d / kind / f"p{n:02d}.png"
        if p.is_file():
            return p
    raise FileNotFoundError(f"page {n}")


def chapters(slug):
    """The book's parts for downloads, from production/chapters.json: [{"name", "first", "last"}]."""
    p = projects.campaign_dir(slug) / "production" / "chapters.json"
    try:
        return [c for c in json.loads(p.read_text()) if c.get("name") and int(c["first"]) <= int(c["last"])]
    except (OSError, ValueError, TypeError, KeyError):
        return []


def pages_zip(slug, first, last):
    """Pages first..last as a reader sees them (the newest lettering, else the art), zipped."""
    import io
    import zipfile
    buf = io.BytesIO()
    k = 0
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as z:
        for n in range(first, last + 1):
            f = shelf._shown(slug, n) or shelf._art(slug, "art", n)
            if f.is_file():
                z.write(f, f"{slug}-p{n:02d}.png")
                k += 1
    if not k:
        raise ValueError("no pages drawn in that range")
    return buf.getvalue()


def composite(slug, n):
    """Page n's composite as it stands - the art with the room's lettering - lettered again first
    when the lettering is older than the art (no AI call). None when the page isn't drawn."""
    if not shelf._art(slug, "art", n).is_file():
        return None
    if not shelf._shown(slug, n):
        try:
            render.letter_pages(slug, core.TAG, [n])
        except Exception:      # noqa: BLE001 - the art alone is still the page
            pass
    return shelf._shown(slug, n) or shelf._art(slug, "art", n)


def _page_line(st):
    """What the PDF says under a page about its state."""
    if not st:
        return "Not drawn yet" if st is None else ""
    v = f"Version {st['version']}"
    if st.get("editing"):
        return f"{v} as last saved · being edited: unsaved changes shown"
    return f"{v} · {'Approved' if st['approved'] else 'Not approved'}"


def composite_pdf(slug, first=1, last=999):
    """(pdf bytes, file name): pages first..last as they stand - the art with the room's lettering,
    no AI call - each marked under it with its version and state, after a page summing them up."""
    import io
    from PIL import Image, ImageDraw, ImageFont
    from .. import proof
    st = proof.status(slug)
    nums = [s["page"] for s in render.book(slug) if first <= s["page"] <= last]
    if not nums:
        raise ValueError("no pages in that range")
    ch = next((c for c in chapters(slug) if c["first"] == first and c["last"] == last), None)
    what = ch["name"] if ch else (f"Pages {nums[0]}–{nums[-1]}" if (first, last) != (1, 999) else "The whole book")
    W, H = 1400, 2166      # 6.625 x 10.25 in; each page takes its own art's proportions at this width
    foot = 64
    font = ImageFont.load_default(size=26)
    out = []
    for n in nums:
        f = composite(slug, n)
        im = Image.open(f).convert("RGB") if f else None
        if im:
            im = im.resize((W, round(im.height * W / im.width)), Image.LANCZOS)
        h = im.height if im else H
        page = Image.new("RGB", (W, h + foot), "white")
        if im:
            page.paste(im, (0, 0))
        d = ImageDraw.Draw(page)
        d.text((24, h + 18), f"Page {n}", fill="#333", font=font)
        line = _page_line(st["pages"].get(n)) if f else "Not drawn yet"
        approved = (st["pages"].get(n) or {}).get("approved") and not (st["pages"].get(n) or {}).get("editing")
        d.text((W - 24, h + 18), line, fill="#2e7d32" if approved else "#b3261e", font=font, anchor="ra")
        out.append(page)
    pages_st = [st["pages"].get(n) for n in nums]
    ok = [n for n, s in zip(nums, pages_st) if s and s["approved"] and not s["editing"]]
    editing = [n for n, s in zip(nums, pages_st) if s and s["editing"]]
    todo = [n for n, s in zip(nums, pages_st) if n not in ok and n not in editing]
    cover = Image.new("RGB", (W, (out[0].height if out else H + foot)), "white")
    d = ImageDraw.Draw(cover)
    big, mid = ImageFont.load_default(size=64), ImageFont.load_default(size=34)
    y = 220
    for text, fnt, gap in ((shelf.title(slug), big, 110), (what, mid, 70),
                           (f"Book version {st['major']}, in progress · {time.strftime('%B %-d, %Y %H:%M')}", font, 120),
                           (f"Approved: {len(ok)} of {len(nums)} pages", mid, 70)):
        d.text((120, y), text, fill="#111", font=fnt)
        y += gap
    for head, ns in (("Not approved", todo), ("Being edited - unsaved changes shown", editing)):
        if ns:
            d.text((120, y), f"{head}: " + ", ".join(map(str, ns)), fill="#b3261e", font=font)
            y += 60
    d.text((120, cover.height - 120), "Each page is the art with the room's lettering over it, as it stands. No AI lettering.",
           fill="#555", font=font)
    buf = io.BytesIO()
    cover.save(buf, format="PDF", save_all=True, append_images=out, resolution=150)
    name = f"{slug}-" + re.sub(r"[^a-z0-9]+", "-", what.lower()).strip("-")
    return buf.getvalue(), name


def restore_version(slug, vid):
    """Put a version back. What is there now is saved as a version first, so this can be undone."""
    if shelf.running(slug):
        raise RuntimeError("stop the run first")
    src = _version_dir(slug, vid)
    meta = json.loads((src / "meta.json").read_text())
    save_version(slug, f"before bringing back {meta['name']}", auto=True)
    base = projects.campaign_dir(slug)
    for sub in SNAP_DIRS:
        if (src / sub).is_dir():
            if (base / sub).is_dir():
                for p in (base / sub).glob("*"):
                    if p.is_file():
                        p.unlink()
            shutil.copytree(src / sub, base / sub, dirs_exist_ok=True)
    for sub in SNAP_FILES:
        for p in (src / sub).glob("*") if (src / sub).is_dir() else []:
            shutil.copy2(p, base / sub / p.name)
    return meta


