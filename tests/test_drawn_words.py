"""Step 7: an art-only page with its dialogue drawn in fails the art check (app/artcheck.py)."""
import json

from app import artcheck

LINES = ["We have to get to the mine before dark.", "No!", "Then we go now."]


def problems(found, words=LINES, sfx=""):
    return artcheck.drawn_words(found, words, sfx)


def test_balloons_and_captions_fail():
    out = problems([{"text": "Hey", "where": "balloon", "panel": 2}, {"text": "Later that night", "where": "caption"}])
    assert [p["severity"] for p in out] == ["major", "major"] and all(p["drawn_words"] for p in out)


def test_a_script_line_fails_wherever_it_is_drawn():
    out = problems([{"text": "WE HAVE TO GET TO THE MINE", "where": "sign", "panel": 1}])
    assert len(out) == 1 and "line of the script" in out[0]["what"]
    assert problems([{"text": "No!", "where": "other"}])            # a short line, whole


def test_signs_screens_and_sound_effects_pass():
    assert problems([{"text": "KEEL MINING CO.", "where": "sign"}, {"text": "NO ENTRY", "where": "sign"},
                     {"text": "BOOM", "where": "sfx"}], sfx='"BOOM"') == []
    assert problems([{"text": "No", "where": "sfx"}], sfx='"NO"') == []     # the page's own sound effect


def test_script_words_come_from_the_layout_lines():
    script = ("## Page 3\n\n**Panel 1.** A road.\npanel 1, balloon: ADA: We have to go.\n"
              "panel 2, caption: CAPTION: Later.\npanel 2, sfx: SFX: KRAK")
    assert artcheck.script_words(script) == ["We have to go.", "Later."]


def test_check_fails_an_art_only_page_with_dialogue(monkeypatch):
    answer = {"problems": [], "text": [{"text": "Then we go now", "where": "other", "panel": 4}]}
    asked = []
    monkeypatch.setattr(artcheck, "_ask", lambda content, key, model: (asked.append(content[0]["text"]) or json.dumps(answer), 0.01))
    r = artcheck.check(b"png", "script", [], None, lettered=False, words=LINES)
    assert not r["pass"] and r["problems"][0]["drawn_words"]
    assert "every piece of writing" in asked[0]
    assert "NO speech balloons" in artcheck.fix_note(r["problems"])
    # a lettered page is checked as before: no transcription asked for, no drawn-words rule
    asked.clear()
    r = artcheck.check(b"png", "script", [], None, lettered=True, words=LINES)
    assert r["pass"] and "every piece of writing" not in asked[0]
