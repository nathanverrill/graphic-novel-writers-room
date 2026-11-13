"""The worker (app/worker.py): with JOBS=queue a start made in the app runs in another process,
its result or error comes back, and a job's liveness and flags are seen from both sides."""
import importlib
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def env_for(tmp_path):
    return {**os.environ, "DATA_DIR": str(tmp_path), "WORLDS_DIR": str(tmp_path / "worlds"),
            "LOGS_DIR": str(tmp_path / "logs"), "DEBUG_DIR": str(tmp_path / "debug"),
            "STATE_DIR": str(tmp_path / "state"), "JOBS": "queue", "WORKER_GRACE": "5"}


@pytest.fixture
def app_jobs(monkeypatch, tmp_path):
    for k, v in env_for(tmp_path).items():
        monkeypatch.setenv(k, v)
    from app import jobs
    jobs = importlib.reload(jobs)
    monkeypatch.setattr(jobs, "ROLE", "app")
    yield jobs
    importlib.reload(jobs)


@pytest.fixture
def worker(tmp_path, app_jobs):
    p = subprocess.Popen([sys.executable, "-m", "app.worker"], cwd=ROOT, env=env_for(tmp_path),
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    yield p
    p.terminate()
    out, _ = p.communicate(timeout=30)
    print(out)


def test_inline_runs_here(monkeypatch):
    from app import jobs
    monkeypatch.setattr(jobs, "MODE", "inline")
    assert jobs.ping()["owner"] == jobs.OWNER


def test_queue_runs_in_the_worker(worker, app_jobs):
    assert app_jobs.remote()
    got = app_jobs.call("app.jobs.ping", timeout=60)       # the first call waits for the worker to start
    assert got["role"] == "worker" and got["owner"] != app_jobs.OWNER


def test_errors_come_back_by_type(worker, app_jobs):
    app_jobs.call("app.jobs.ping", timeout=60)
    with pytest.raises(ValueError, match="API key"):       # raised in the worker, same type here
        app_jobs.call("app.render.start", ["no-such-world"], timeout=20)
    with pytest.raises(app_jobs.WorkerError):
        app_jobs.call("app.os.system", ["true"], timeout=20)   # only registered starts run


def test_no_worker_is_reported(app_jobs):
    with pytest.raises(app_jobs.WorkerError, match="worker"):
        app_jobs.call("app.jobs.ping", timeout=1)


def test_alive_and_flags_across_processes(tmp_path, app_jobs):
    code = "from app import jobs; import time\nwith jobs.holding(('render', 'w', 'x')):\n    time.sleep(3)"
    p = subprocess.Popen([sys.executable, "-c", code], cwd=ROOT, env=env_for(tmp_path))
    end = time.time() + 15
    while not app_jobs.alive(("render", "w", "x")) and time.time() < end:
        time.sleep(0.1)
    assert app_jobs.alive(("render", "w", "x"))
    p.wait(timeout=30)
    assert not app_jobs.alive(("render", "w", "x"))
    app_jobs.set_flag(("book", "w", "stop"))
    out = subprocess.run([sys.executable, "-c", "from app import jobs; print(jobs.flag(('book', 'w', 'stop')))"],
                         cwd=ROOT, env=env_for(tmp_path), capture_output=True, text=True)
    assert out.stdout.strip() == "True"
