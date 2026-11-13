"""Two desks: intake writes to bible/, the comic starts from a copy, and never the other way
round. Also scripts/to_worlds.py, which copies an old campaign into a world."""
import pathlib, tempfile

tmp = pathlib.Path(tempfile.mkdtemp()) / "worlds"
tmp.mkdir(parents=True)
from app import config; config.WORLDS_DIR = tmp
from app import projects, review
projects.WORLDS_DIR = tmp

slug = projects.create_project("Two Desks", "a pitch")
c = tmp / slug
assert (c / "bible").is_dir() and (c / "comic").is_dir() and not (c / "output").exists()

# 1. intake writes to its own desk, through a round and through a hand edit
v = projects.Round(slug, desk=projects.PRE, run_id="t")
v.write("story.md", "# Story\n\nintake's reading\n")
projects.write_artifact(slug, "open-items.md", "## 1. Q?\n", desk=projects.PRE)
assert (c / "bible" / "story.md").read_text().startswith("# Story")
assert not (c / "comic" / "story.md").exists(), "intake must never write to production/"
assert v.dir.parent == c / "bible" / "previous", "intake's rounds live on intake's desk"
assert projects.list_versions(slug) == [] and len(projects.list_versions(slug, projects.PRE)) == 1
print("1. intake writes only to preproduction/: ok")

# 2. production starts from a copy; rewriting it leaves intake's alone
assert sorted(projects.seed_production(slug)) == ["open-items.md", "story.md"]
projects.write_artifact(slug, "story.md", "# Story\n\nthe Plotter's rewrite\n")
assert "intake's reading" in projects.read_artifact(slug, "story.md", desk=projects.PRE)
assert "Plotter" in projects.read_artifact(slug, "story.md")
r = projects.Round(slug, run_id="p")
assert r.dir.parent == c / "comic" / "previous" and r.id == "r01-ai", "production numbers its own rounds"
print("2. production is a copy, and its rounds are its own: ok")

# 3. neither desk is library material
assert not any(projects.never_read(pathlib.Path(x)) is False for x in ("x/bible/a.md", "x/comic/a.md", "x/preproduction/a.md", "x/production/a.md", "x/output/a.md", "x/minecraft/a.md"))
assert projects.never_read(pathlib.Path("x/input/a.md")) is False
print("3. never_read skips both desks: ok")

# 4. an old campaign is copied into a world by scripts/to_worlds.py, byte for byte
import importlib.util, sys
spec = importlib.util.spec_from_file_location("to_worlds", pathlib.Path(__file__).resolve().parent.parent / "scripts" / "to_worlds.py")
to_worlds = importlib.util.module_from_spec(spec); spec.loader.exec_module(to_worlds)
camps = tmp.parent / "campaigns"
old = camps / "oldbook"
for sub in ("input", "preproduction/previous", "production"): (old / sub).mkdir(parents=True)
(old / "input" / "pitch.md").write_text("# Old Book\n\nthe showrunner's words, typo and all: teh end\n")
(old / "preproduction" / "story.md").write_text("# as intake left it\n")
(old / "production" / "script.md").write_text("# the script\n")
(camps.parent / "logs").mkdir()
(camps.parent / "logs" / "usage.jsonl").write_text('{"project": "oldbook", "cost_usd": 1}\n{"project": "other", "cost_usd": 2}\n')
assert to_worlds.main(["--from", str(camps), "--to", str(tmp), "--data-from", str(camps.parent), "oldbook"]) == 0
w = tmp / "oldbook"
assert (w / "usage.jsonl").read_text() == '{"project": "oldbook", "cost_usd": 1}\n', "its own lines only"
assert (w / "bible" / "story.md").read_text() == "# as intake left it\n" and (w / "comic" / "script.md").exists()
assert (w / "input" / "pitch.md").read_bytes() == (old / "input" / "pitch.md").read_bytes(), "never edited"
assert projects.world("oldbook")["name"] == "Old Book" and old.is_dir(), "copied, not moved"
assert projects.read_artifact("oldbook", "story.md", desk=projects.PRE).startswith("# as intake")
(w / "comic" / "script.md").write_text("# changed in the world\n")
assert to_worlds.main(["--from", str(camps), "--to", str(tmp), "oldbook"]) == 0
assert (w / "comic" / "script.md").read_text() == "# changed in the world\n", "an existing world is left alone"
(old / "output").mkdir()
try:
    to_worlds.main(["--from", str(camps), "--to", str(tmp / "other"), "oldbook"]); raise AssertionError("both desks")
except SystemExit:
    pass
print("4. to_worlds copies a campaign into bible/ and comic/, byte for byte, once: ok")

# 5. the desk a phase works on
assert projects.desk_for("intake") == projects.PRE and projects.desk_for("development") == projects.PROD
print("5. desk_for: ok")

# 6. drafts come onto the production desk as draft.md, and go when they go
(c / "drafts").mkdir(exist_ok=True)
(c / "drafts" / "chapter-02.md").write_text("# Two\n\nlater\n")
(c / "drafts" / "chapter-01.md").write_text("# One\n\nfirst\n")
assert "draft.md" in projects.seed_production(slug)
d = projects.read_artifact(slug, "draft.md")
assert d.index("chapter-01.md") < d.index("chapter-02.md") and "first" in d and "later" in d
from app import phases
assert "draft.md" in (phases.note(slug, phases.get("writing")) or "")
assert "draft.md" not in (phases.note(slug, phases.get("execution")) or "")
for p in (c / "drafts").glob("*.md"): p.unlink()
projects.seed_production(slug)
assert projects.read_artifact(slug, "draft.md") is None
print("6. drafts seed production as draft.md, in order, and the phases brief the room on it: ok")

# 7. approve for production: only with every item answered or deferred, folded in, and facts written
from app import openitems as _oi
aslug = projects.create_project("Approve Book", "a pitch")
r = phases.readiness(aslug)
assert not r["ready"] and "facts.md" in r["why"], r
projects.write_artifact(aslug, "facts.md", "- a fact", desk=projects.PRE)
projects.write_artifact(aslug, _oi.ITEMS, "## 1. Who is the woman?\n- why: it matters\n- A: Mera\n", desk=projects.PRE)
r = phases.readiness(aslug)
assert not r["ready"] and "1 open item" in r["why"], r
try:
    phases.approve_preproduction(aslug, "evoke"); raise AssertionError("approved with an open item")
except ValueError:
    pass
projects.write_artifact(aslug, _oi.ITEMS, "## 1. Who is the woman?\n- why: it matters\n- defer: later\n", desk=projects.PRE)
review.save_settings(aslug, magic={"status": "failed", "step": "development", "log": [{"t": 0, "text": "old"}]})
assert phases.readiness(aslug)["ready"]
try:
    phases.approve_preproduction(aslug, "yes"); raise AssertionError("approved without the word")
except ValueError:
    pass
st = phases.approve_preproduction(aslug, " Evoke ")
s = review.settings(aslug)
assert st["phase"] == "development" and s["approved"]["at"] and s["magic"]["status"] == "idle"
assert [l["text"] for l in s["magic"]["log"]] and "old" not in s["magic"]["log"][0]["text"]
print("7. approve for production waits for every item, then starts production clean: ok")

# 8. the second update of the canon takes the room's recommendation for what is left unanswered
from app import intake as _in
rslug = projects.create_project("Recs Book", "a pitch")
projects.write_artifact(rslug, _oi.ITEMS, "## 1. Who is the woman?\n- why: it matters\n- A: Mera\n- B: Ada\n- suggested: B\n"
                        "## 2. How old is he?\n- why: it matters\n- A: nine\n- defer: later\n", desk=projects.PRE)
real = projects.list_versions
try:
    projects.list_versions = lambda slug, desk=projects.PROD: [{"id": "r02-ai", "status": "awaiting_showrunner_decisions", "intake": {"mode": "synthesis"}}]
    assert _oi.revisions(rslug) == 0 and _oi.recommended(rslug) == [], "the first update is the showrunner's alone"
    projects.list_versions = lambda slug, desk=projects.PROD: [
        {"id": "r03-ai", "status": "ready_for_review", "intake": {"mode": "revision"}},
        {"id": "r02-ai", "status": "awaiting_showrunner_decisions", "intake": {"mode": "synthesis"}}]
    assert _oi.revisions(rslug) == 1
    recs = _oi.recommended(rslug)
    assert [r["n"] for r in recs] == [1] and recs[0]["answer"].startswith("Ada (the room's recommendation, option B")
    work = _in.pending(rslug)
    assert work["any"] and [d["n"] for d in work["decisions"]] == [1] and [d["n"] for d in work["deferred"]] == [2]
    r = phases.readiness(rslug)
    assert r["will_recommend"] == 1 and "Update canon again" in r["why"], r
finally:
    projects.list_versions = real
print("8. the second update takes the room's recommendation; deferred items stay put: ok")

# 9. voices: the cast and the moments from the canon, tuning kept per character, folded in by Update canon
from app import voices
vslug = projects.create_project("Voice Book", "a pitch")
projects.write_artifact(vslug, "characters.md", "# Characters\n\n## Characters\n\n### Bi11bot\n\nDry, warm.\n\n### Alex Phantum\n\nSeventeen.\n\n## Open\n\n### Nobody\n\nx\n", desk=projects.PRE)
projects.write_artifact(vslug, "story.md", "# Story\n\n## 2. Story map\n\nThe ending: Alex wins.\n\n## 3. Page plot\n\n### Chapter 1\n\n**Page 1:** Alex tests the pump.\n**Page 2:** Bi11bot wakes. **Page-turn reveal:** a node.\n**Page 3:** The mine.\n\n## 4. Setups\n\nlater\n", desk=projects.PRE)
assert [c["key"] for c in voices.characters(vslug)] == ["bi11bot", "alex-phantum"]
ms = voices.moments(vslug)
assert [m["id"] for m in ms] == ["p1", "p2", "p3"] and ms[1]["label"] == "Page 2 · Bi11bot wakes.", ms
upto = voices.story_until(vslug, "p2")
assert "Bi11bot wakes" in upto and "The mine" not in upto and "Alex wins" not in upto and "later" not in upto
assert not voices.pending(vslug)
voices.note(vslug, "bi11bot", "Never says certainly.")
t = voices.tuning(vslug, "bi11bot")
assert t["notes"][0]["text"] == "Never says certainly." and voices.pending(vslug)
assert "Never says certainly." in voices.all_tuning_md(vslug)[0][1]
chat = {"id": "abcdef123456", "character": "bi11bot", "as": "alex-phantum", "moment": "p2", "moment_label": "Page 2 · x"}
sp = voices.system_prompt(vslug, chat)
assert "Never says certainly." in sp and "Seventeen." in sp and "The mine" not in sp
voices.forget(vslug, "bi11bot", t["notes"][0]["id"])
assert not voices.tuning(vslug, "bi11bot")["notes"]
try:
    voices.tuning(vslug, "../x"); raise AssertionError("a path got through")
except ValueError:
    pass
from app import intake as _in2
assert _in2.pending(vslug)["voices"]
print("9. voices: cast, moments that stop at the page, tuning kept and carried to Update canon: ok")
