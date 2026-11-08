"""The art check's eval set, with no model called and nothing written outside a temp folder.

Runs with plain python3 from the repo root (PYTHONPATH=.)."""
import io, json, tempfile
from pathlib import Path
from PIL import Image
from app import artcheck, evalset, projects

tmp = Path(tempfile.mkdtemp())
projects.campaign_dir = lambda slug: tmp

def png(colour):
    buf = io.BytesIO(); Image.new("RGB", (64, 96), colour).save(buf, "PNG"); return buf.getvalue()

ref = tmp / "lock.png"; ref.write_bytes(png("blue"))
bad = {"problems": [{"panel": 1, "kind": "hands", "severity": "major", "what": "six fingers", "box": [1, 1, 9, 9]},
                    {"panel": 2, "kind": "craft", "severity": "minor", "what": "a floating cup"}]}
answers = [json.dumps(bad), json.dumps({"mistakes": ["six"]}), '{"problems": []}']
artcheck._ask = lambda content, key, model: (answers.pop(0), 0.0)
arts = [png("red"), png("green")]

# 1. a redraw keeps the rejected drawing with its claims; the clean kept one is not stored
art, report, _ = artcheck.draw_checked(lambda text, r: (arts.pop(0), 0.0), "draw it", [("lock", ref)], "k",
                                       script="page 3", lettered=False, keep=evalset.keeper("b", "page", 3))
assert report["pass"] and len(report["attempts"]) == 2
cases = json.loads((tmp / "_evals/art/cases.json").read_text())["cases"]
(c,) = cases.values()
assert c["kind"] == "flagged" and c["page"] == 3 and c["attempt"] == 1 and not c["kept"] and c["script"] == "page 3"
assert c["lettered"] is False and c["labels"] == [None, None] and (tmp / "_evals/art" / f"{c['id']}.png").read_bytes() == png("red")
assert (tmp / "_evals/art/refs" / c["refs"][0][1]).read_bytes() == ref.read_bytes(), "references stored for a rerun"

# 2. only the major claim is asked about; answering it moves it to the counts, and None takes it back
q = evalset.queue("b")
assert [t["problem"] for t in q["todo"]] == [0] and q["todo"][0]["claim"]["what"] == "six fingers"
q = evalset.label("b", c["id"], "wrong", 0)
assert not q["todo"] and q["counts"]["wrong"] == 1
assert evalset.label("b", c["id"], None, 0)["todo"]
for bad_answer, problem in (("maybe", 0), ("right", 1 + 5), ("right", None)):
    try:
        evalset.label("b", c["id"], bad_answer, problem); raise AssertionError("accepted")
    except ValueError:
        pass

# 3. a drawing you asked to have fixed is asked about once, mistake or change; the same drawing twice is one case
f = tmp / "fix.png"; f.write_bytes(png("yellow"))
fid = evalset.fixed("b", 7, f, "her left hand has two thumbs", "page 7", False)
assert evalset.fixed("b", 7, f, "again", "page 7", False) is None
assert any(t["id"] == fid and t["note"] == "her left hand has two thumbs" for t in evalset.queue("b")["todo"])
assert evalset.label("b", fid, "mistake")["counts"]["mistake"] == 1

# 4. a keep callback that fails never costs the drawing
answers[:] = ['{"problems": []}']
def broken(*a): raise OSError("disk full")
art, report, _ = artcheck.draw_checked(lambda text, r: (png("white"), 0.0), "p", [], "k", keep=broken)
assert report["pass"]
print("evalset ok")
