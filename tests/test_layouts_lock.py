"""layouts.md takes many writers at once without losing one (projects.layouts_lock), and a
chapter is laid out in one call with the model calls side by side (studio.lay_out_pages)."""
import json
import os
import tempfile
import threading
import time
from pathlib import Path

import pytest

_TMP = Path(tempfile.mkdtemp(prefix="room-layouts-"))
for _name in ("CAMPAIGNS_DIR", "LOGS_DIR", "DEBUG_DIR", "SECRETS_DIR", "STATE_DIR"):
    if _name not in os.environ:        # another test module may have set them first; any temp folder will do
        os.environ[_name] = str(_TMP / _name.split("_")[0].lower())
        Path(os.environ[_name]).mkdir(parents=True, exist_ok=True)

from app import lettering, projects, render, riff, studio, thumbnails  # noqa: E402

PAGES = list(range(79, 93))


def _spec(n, lines=("Hello there.",)):
    return {"page": n, "side": "right" if n % 2 else "left",
            "tiers": [{"h": 100, "panels": [{"label": "P1", "description": f"page {n}", "w": 1}]}],
            "items": [{"panel": 1, "type": "balloon", "speaker": "ALEX", "text": t} for t in lines]}


@pytest.fixture
def book(tmp_path, monkeypatch):
    monkeypatch.setattr(projects, "WORLDS_DIR", tmp_path)
    slug = "lock-test"
    prod = tmp_path / slug / "comic"
    prod.mkdir(parents=True)
    first = "".join(f"## Page {n} ({'right' if n % 2 else 'left'})\n\n```layout\n{json.dumps(_spec(n))}\n```\n\n"
                    for n in (77, 78))
    (prod / "layouts.md").write_text("# Lock Test — Layouts\n\n" + first)
    (prod / "chapters.json").write_text(json.dumps([{"name": "Chapter 4", "first": 77, "last": 78},
                                                    {"name": "Chapter 5", "first": 79, "last": 92}]))
    script = "```markdown\n# lock-test — Script\n" + "".join(
        f"## Page {n} (right)\n\nALEX: Line {n} one.\nADA: Line {n} two.\n\n" for n in [77, 78] + PAGES) + "```\n"
    (prod / "script.md").write_text(script)
    monkeypatch.setattr(studio.drawing.usage, "ledger", lambda *a, **k: None)
    return slug


def _pages(slug):
    return [s["page"] for s in render.book(slug)]


def test_layouts_added_at_once_all_land(book):
    errors = []

    def add(n):
        try:
            studio._add_layout(book, n, _spec(n))
        except Exception as e:      # noqa: BLE001
            errors.append(e)

    threads = [threading.Thread(target=add, args=(n,)) for n in reversed(PAGES)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    assert _pages(book) == [77, 78] + PAGES                       # every page, none lost
    md = projects.read_artifact(book, "layouts.md")
    heads = [int(h) for h in __import__("re").findall(r"^## Page (\d+)", md, flags=__import__("re").M)]
    assert heads == sorted(heads)                                 # and in page order


def test_a_page_is_never_added_twice(book):
    studio._add_layout(book, 80, _spec(80))
    with pytest.raises(ValueError, match="already laid out"):
        studio._add_layout(book, 80, _spec(80))


def test_balloon_edits_and_layout_adds_at_once_all_land(book):
    def move(k):
        lettering.set_items(book, 77, {"0": {"x": 10 + k, "y": 20}})

    def add(n):
        studio._add_layout(book, n, _spec(n))

    threads = [threading.Thread(target=add, args=(n,)) for n in PAGES]
    threads += [threading.Thread(target=move, args=(k,)) for k in range(10)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert _pages(book) == [77, 78] + PAGES
    item = lettering.page_spec(book, 77)["items"][0]
    assert 10 <= item["x"] <= 19 and item["y"] == 20               # the moves landed too


def test_lay_out_chapter_runs_side_by_side(book, monkeypatch):
    live, peak = [0], [0]
    gate = threading.Lock()

    def ask(msgs, key, max_tokens=0):
        with gate:
            live[0] += 1
            peak[0] = max(peak[0], live[0])
        time.sleep(0.2)
        with gate:
            live[0] -= 1
        n = int(__import__("re").search(r"page (\d+) only", msgs[0]["content"]).group(1))
        return "```layout\n" + json.dumps(_spec(n, (f"Line {n} one.", f"Line {n} two."))) + "\n```", 0.1

    monkeypatch.setattr(riff, "_key", lambda slug=None: "k")
    monkeypatch.setattr(riff, "_ask", ask)
    out = studio.lay_out_pages(book, chapter="chapter 5")
    assert out["started"] == PAGES and out["skipped"] == {}
    deadline = time.time() + 20
    while any(j.get("state") == "running" for j in studio.layout_jobs(book, PAGES).values()) and time.time() < deadline:
        time.sleep(0.05)
    assert all(j.get("state") == "done" for j in studio.layout_jobs(book, PAGES).values())
    assert _pages(book) == [77, 78] + PAGES
    assert 1 < peak[0] <= studio.LAYOUT_WORKERS                    # side by side, within the limit
    again = studio.lay_out_pages(book, pages=[79, 93])
    assert again["started"] == [] and again["skipped"][79] == "already laid out" and 93 in again["skipped"]


def test_a_layout_that_changes_the_words_is_not_kept(book, monkeypatch):
    monkeypatch.setattr(riff, "_key", lambda slug=None: "k")
    monkeypatch.setattr(riff, "_ask", lambda msgs, key, max_tokens=0: (
        "```layout\n" + json.dumps(_spec(79, ("Words nobody wrote.",))) + "\n```", 0.1))
    studio.lay_out_pages(book, pages=[79])
    deadline = time.time() + 10
    while studio.layout_jobs(book, [79])[79].get("state") == "running" and time.time() < deadline:
        time.sleep(0.05)
    job = studio.layout_jobs(book, [79])[79]
    assert job["state"] == "failed" and "script" in job["error"]
    assert 79 not in _pages(book)


def test_no_chapter(book):
    with pytest.raises(FileNotFoundError):
        studio.lay_out_pages(book, chapter="Chapter 9")
    assert thumbnails  # imported for parse_layouts through render.book
