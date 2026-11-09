"""Job records survive a restart, and a job cut off by one is marked failed (app/jobs.py)."""
import importlib


def fresh(monkeypatch, tmp_path):
    monkeypatch.setenv("STATE_DIR", str(tmp_path))
    from app import jobs
    return importlib.reload(jobs)


def test_survives_restart(monkeypatch, tmp_path):
    jobs = fresh(monkeypatch, tmp_path)
    t = jobs.JobTable("studio.fix")
    t[("book", 7)] = {"state": "done", "cost": 0.4}
    t[("book", 8)] = {"state": "running", "started": 1.0}
    assert t.get(("book", 9)) is None

    jobs = fresh(monkeypatch, tmp_path)            # the app restarts
    t = jobs.JobTable("studio.fix")
    assert t[("book", 7)] == {"state": "done", "cost": 0.4}
    assert t[("book", 8)]["state"] == "running"    # loading alone changes nothing
    assert jobs.close_interrupted() == ["studio.fix['book', 8]"]
    assert t[("book", 8)]["state"] == "failed" and "restarted" in t[("book", 8)]["error"]

    jobs = fresh(monkeypatch, tmp_path)
    assert jobs.JobTable("studio.fix")[("book", 8)]["state"] == "failed"   # and that was saved


def test_tables_are_separate(monkeypatch, tmp_path):
    jobs = fresh(monkeypatch, tmp_path)
    jobs.JobTable("a")[("x",)] = {"state": "done"}
    assert ("x",) not in jobs.JobTable("b")


def test_unwritable_falls_back_to_memory(monkeypatch, tmp_path):
    blocker = tmp_path / "file"
    blocker.write_text("")
    jobs = fresh(monkeypatch, blocker / "sub")     # a path under a file: can't be made
    t = jobs.JobTable("studio.fix")
    t[("book", 1)] = {"state": "running"}
    assert t[("book", 1)]["state"] == "running"
