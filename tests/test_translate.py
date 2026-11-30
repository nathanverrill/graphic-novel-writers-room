"""Draft translations: the spreadsheet round trip keeps the English honest.
No model calls: the draft is written into items.json by hand."""
import json
import os
import tempfile
from pathlib import Path

import pytest

_TMP = Path(tempfile.mkdtemp(prefix="room-translate-"))
for _name in ("WORLDS_DIR", "LOGS_DIR", "DEBUG_DIR", "STATE_DIR"):
    if _name not in os.environ:
        os.environ[_name] = str(_TMP / _name.split("_")[0].lower())
        Path(os.environ[_name]).mkdir(parents=True, exist_ok=True)

from app import projects, translate  # noqa: E402

pytest.importorskip("openpyxl")


def _layouts(lines):
    spec = {"page": 1, "side": "right",
            "tiers": [{"h": 1, "panels": [{"label": "P1", "description": "a room", "w": 1}]}],
            "items": [{"panel": 1, "type": "balloon", "speaker": "ALEX", "text": t} for t in lines]}
    return f"# T — Layouts\n\n## Page 1 (right)\n\n```layout\n{json.dumps(spec)}\n```\n"


@pytest.fixture
def book(tmp_path, monkeypatch):
    monkeypatch.setattr(projects, "WORLDS_DIR", tmp_path)
    slug = "tr-test"
    prod = tmp_path / slug / "comic"
    prod.mkdir(parents=True)
    (prod / "layouts.md").write_text(_layouts(["Hello there.", "ALEX: Go home."]))
    (prod / "chapters.json").write_text(json.dumps([{"name": "Chapter 1", "first": 1, "last": 1}]))
    data = {}
    for i, (en, es) in enumerate([("Hello there.", "Hola."), ("Go home.", "Váyase a la casa.")]):
        data[translate.key_of(1, i)] = {"page": 1, "i": i, "chapter": "Chapter 1", "type": "balloon",
                                        "speaker": "ALEX", "en": en, "draft": es, "final": "",
                                        "status": "draft", "note": ""}
    translate._save(slug, "es-CO", data)
    return slug, prod


def _fill(path, finals):
    from openpyxl import load_workbook
    wb = load_workbook(path)
    ws = wb["Chapter 1"]
    head = [c.value for c in ws[1]]
    for row in ws.iter_rows(min_row=2):
        k = row[head.index("id")].value
        if k in finals:
            row[head.index("final")].value = finals[k]
    wb.save(path)


def test_speaker_prefix_is_not_translated(book):
    assert translate._english({"speaker": "ALEX", "text": "ALEX: Go home."}) == "Go home."


def test_finals_come_back_from_the_spreadsheet(book):
    slug, _ = book
    f = translate.export_xlsx(slug, "es-CO")
    _fill(f, {"p01.0": "¡Hola, pues!"})
    got = translate.import_xlsx(slug, "es-CO", f)
    assert got == {"applied": 1, "refused": [], "pages": [1]}
    row = translate.load(slug, "es-CO")["p01.0"]
    assert row["final"] == "¡Hola, pues!" and row["status"] == "done"
    assert translate.text_of(row) == "¡Hola, pues!"


def test_a_final_for_english_that_changed_is_refused(book):
    slug, prod = book
    f = translate.export_xlsx(slug, "es-CO")
    (prod / "layouts.md").write_text(_layouts(["Hello again.", "ALEX: Go home."]))   # the English moved on
    assert translate.stale(slug, "es-CO") == {"p01.0": ("Hello there.", "Hello again.")}
    _fill(f, {"p01.0": "Hola otra vez.", "p01.1": "Váyase pa' la casa."})
    got = translate.import_xlsx(slug, "es-CO", f)
    assert got["refused"] == ["p01.0"] and got["applied"] == 1
    assert translate.load(slug, "es-CO")["p01.0"]["final"] == ""


def test_unknown_language_is_refused(book):
    with pytest.raises(ValueError):
        translate.folder(book[0], "xx")
