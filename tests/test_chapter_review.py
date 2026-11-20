"""Chapter review (app/chapter_review.py), with no model calls: the rule checks, the fixes they
become, the item numbers they carry, the facts kept only when quoted, and a page fixed end to end."""
import io
import json
import os
import tempfile
from pathlib import Path

import pytest

_TMP = Path(tempfile.mkdtemp(prefix="room-review-"))
for _name in ("CAMPAIGNS_DIR", "LOGS_DIR", "DEBUG_DIR", "SECRETS_DIR", "STATE_DIR"):
    if _name not in os.environ:
        os.environ[_name] = str(_TMP / _name.split("_")[0].lower())
        Path(os.environ[_name]).mkdir(parents=True, exist_ok=True)

from app import artcheck, chapter_review as cr, lettering, projects, proof, render, studio  # noqa: E402

FIGURE = {"panel": 1, "type": "figure", "who": "ALEX"}      # not lettering: shifts every lettering item's "i"


def _page(n, items):
    return {"page": n, "side": "right" if n % 2 else "left",
            "tiers": [{"h": 50, "panels": [{"label": "P1", "description": "the archive", "w": 1}]},
                      {"h": 50, "panels": [{"label": "P2", "description": "the office", "w": 1}]}],
            "items": items}


def _alpha(text, panel=1, invert=True, **kw):
    return {"panel": panel, "type": "balloon", "speaker": "ALPHA", "text": text, "tail": "none",
            **({"invert": True} if invert else {}), **kw}


@pytest.fixture
def book(tmp_path, monkeypatch):
    monkeypatch.setattr(projects, "WORLDS_DIR", tmp_path)
    monkeypatch.setattr(cr.usage, "ledger", lambda *a, **k: None)
    monkeypatch.setattr(studio, "_proof_refresh", lambda slug, n: None)   # the overlay needs cairo
    slug = "review-test"
    root = tmp_path / slug
    (root / "comic").mkdir(parents=True)
    (root / "drafts").mkdir()
    specs = [
        _page(77, [FIGURE, _alpha("Two records are missing."), _alpha("They remain.", panel=2)]),
        _page(78, [FIGURE, _alpha("I watch every valve."), _alpha("Nothing comes of nothing.", panel=2)]),
        _page(79, [FIGURE,
                   {"panel": 1, "type": "balloon", "speaker": "ALEX", "text": "First line.", "x": 80, "y": 80},
                   {"panel": 1, "type": "balloon", "speaker": "ADA", "text": "Second line.", "x": 20, "y": 15},
                   _alpha("Isolation is required.", panel=2, invert=False)]),
    ]
    md = "# Review Test — Layouts\n\n" + "".join(
        f"## Page {s['page']} ({s['side']})\n\n```layout\n{json.dumps(s)}\n```\n\n" for s in specs)
    (root / "comic" / "layouts.md").write_text(md)
    (root / "comic" / "chapters.json").write_text(json.dumps(
        [{"name": "Chapter 4", "first": 77, "last": 78}, {"name": "Chapter 5", "first": 79, "last": 79}]))
    (root / "drafts" / "04-chapter-04.md").write_text("## PAGE 1: A\nALPHA: Two records are missing.\n")
    (root / "drafts" / "05-chapter-05.md").write_text(
        "## PAGE 1: THE ARCHIVE\nAlex sleeps against the wall, his wrist bare.\nALEX: First line.\nADA: Second line.\n")
    from PIL import Image
    art = render.folder(slug, "sunburst", "art")
    art.mkdir(parents=True)
    for n in (77, 78, 79):
        buf = io.BytesIO()
        Image.new("RGB", (1000, 1500), "white").save(buf, "PNG")
        (art / f"p{n:02d}.png").write_bytes(buf.getvalue())
    return slug


def test_speaker_style_is_learned_from_the_book(book):
    assert cr.styles(book) == {"ALPHA": {"invert": True, "no_tail": True}}


def test_style_problem_carries_the_items_i_not_its_list_position(book):
    found = [p for p in cr.rules(book, 79) if p["kind"] == "style"]
    assert len(found) == 1
    item = found[0]["item"]
    spec = lettering.page_spec(book, 79)
    assert spec["items"][item]["speaker"] == "ALPHA"          # the layout's own index, figure counted
    lettered = lettering.items(spec)
    assert [x["i"] for x in lettered].index(item) != item       # a list position would hit another balloon
    assert found[0]["action"] == {"type": "lettering", "changes": {str(item): {"invert": True}}}


def test_reading_order_is_found_and_reordered(book, monkeypatch):
    order = [p for p in cr.rules(book, 79) if p["kind"] == "order"]
    assert len(order) == 1 and order[0]["panel"] == 1
    ch = cr.reorder_changes(book, 79, 1)
    proof.edit(book, 79)                                        # a drawn page changes only while open
    lettering.set_items(book, 79, ch)
    assert not [p for p in cr.rules(book, 79) if p["kind"] == "order"]
    words = {x["text"]: x for x in lettering.items(lettering.page_spec(book, 79))}
    assert words["First line."]["y"] < words["Second line."]["y"] or words["First line."]["x"] < words["Second line."]["x"]


def test_problems_become_fixes(book):
    found = [
        {"kind": "style", "panel": 2, "item": 3, "what": "w", "action": {"type": "lettering", "changes": {"3": {"invert": True}}}},
        {"kind": "order", "panel": 1, "item": 2, "what": "o1", "action": {"type": "reorder", "panel": 1}},
        {"kind": "order", "panel": 1, "item": 1, "what": "o2", "action": {"type": "reorder", "panel": 1}},
        {"kind": "covers", "panel": 1, "item": 1, "what": "covers Ada's face", "redraw": ""},
        {"kind": "tail", "panel": 2, "item": 3, "what": "tail at Ada", "redraw": ""},
        {"kind": "fact", "panel": 1, "item": None, "what": "watch on", "redraw": "Alex's wrists are bare. Change nothing else."},
        {"kind": "beat", "panel": 2, "item": None, "what": "paper open", "redraw": "Bi11bot hides the paper."},
        {"kind": "double", "panel": 2, "item": None, "what": "the order is drawn and lettered", "redraw": ""},
    ]
    fixes = cr.fixes_for(79, found)
    kinds = [f["kind"] for f in fixes]
    assert kinds.count("lettering") == 2                        # the style change, and one reorder for panel 1
    assert kinds.count("placement") == 1 and kinds.count("redraw") == 2 and kinds.count("note") == 1
    fact, beat = [f for f in fixes if f["kind"] == "redraw"]
    assert fact["checked"] and not beat["checked"]              # a broken fact is ticked, a beat is offered
    assert fact["cost"] == cr.COST["redraw"] and beat["cost"] == 0   # one redraw a page, its first fix carries the cost
    assert "Change nothing else" not in fact["action"]["note"]
    note = next(f for f in fixes if f["kind"] == "note")
    assert note["action"] is None and not note["checked"]       # words are never changed by a fix
    assert len({f["id"] for f in fixes}) == len(fixes)


def test_facts_kept_only_when_quoted_and_cached(book, monkeypatch):
    calls = []

    def ask(content, key, model):
        calls.append(1)
        return json.dumps({"facts": [
            {"fact": "Alex's wrist is bare", "quote": "his wrist bare", "pages": "all"},
            {"fact": "Invented", "quote": "words the draft never says", "pages": "1"}]}), 0.1

    monkeypatch.setattr(artcheck, "_ask", ask)
    got, cost = cr.facts(book, "Chapter 5", key="k")
    assert [f["fact"] for f in got] == ["Alex's wrist is bare"] and cost == 0.1
    again, cost = cr.facts(book, "chapter 5", key="k")
    assert again == got and cost == 0 and len(calls) == 1      # kept until the draft changes
    assert "Alex's wrist is bare" in cr.facts_text(book, 79)
    assert cr.facts_text(book, 77) == ""                        # chapter 4 was never reviewed


def test_page_look_keeps_only_real_item_numbers(book, monkeypatch):
    monkeypatch.setattr(cr, "_lettered", lambda slug, n: render.folder(slug, "sunburst", "art") / f"p{n:02d}.png")
    monkeypatch.setattr(artcheck, "_ask", lambda content, key, model: (json.dumps({"problems": [
        {"panel": 1, "kind": "covers", "what": "Ada's line covers her face", "item": 2},
        {"panel": 1, "kind": "tail", "what": "a tail at nobody", "item": 99},
        {"panel": 1, "kind": "fact", "what": "watch", "item": None, "redraw": "No watch. Change nothing else."}]}), 0.05))
    found, cost = cr.look(book, 79, [], key="k")
    assert [p["item"] for p in found] == [2, None, None] and cost == 0.05


def test_a_page_fixed_end_to_end(book, monkeypatch):
    monkeypatch.setattr(proof, "write_candidate", lambda slug: None)
    style = next(p for p in cr.rules(book, 79) if p["kind"] == "style")
    fixes = cr.fixes_for(79, [style, {"kind": "order", "panel": 1, "item": 2, "what": "o"}])
    notes = []
    monkeypatch.setattr(studio, "fix_page", lambda slug, n, note: notes.append(note))
    fixes += [{"page": 79, "action": {"type": "redraw", "note": "No watch."}},
              {"page": 79, "action": {"type": "redraw", "note": "Bi11bot hides the paper."}}]
    done = cr.fix_page(book, 79, fixes)
    assert "saved" in done and "panel 1 reordered" in done and "redrawn" in done
    assert notes == ["No watch. Bi11bot hides the paper. Change nothing else."]   # one redraw, both notes
    spec = lettering.page_spec(book, 79)
    assert spec["items"][style["item"]].get("invert") is True
    assert not cr.rules(book, 79)                               # nothing left for the rules to find
    st = proof.page_status(book, 79)
    assert st and not st["editing"] and not st["approved"]      # saved as a version, not approved


def test_a_speaker_style_set_for_the_book_wins(book):
    f = projects.project_dir(book) / "round-settings.json"
    f.write_text(json.dumps({"speaker_styles": {"Ada": {"invert": True}}}))
    st = cr.styles(book)
    assert st["ADA"] == {"invert": True} and st["ALPHA"]["invert"]
    assert any(p["kind"] == "style" and "Ada" in p["what"] for p in cr.rules(book, 79))
