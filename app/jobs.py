"""Job state that survives a restart.

The room's background jobs (lock a character, fix a page, lay out a page, the story desk's
redraws) keep their state in dicts keyed by tuples. JobTable is a drop-in for those dicts:
reads come from memory as before, and every assignment is also written to one SQLite file
(STATE_DIR/jobs.sqlite). After a restart the table is loaded back, and close_interrupted()
(called once at app startup, never on import) turns any job left "running" into "failed",
with an error that says the app restarted, so the page shows what happened instead of
nothing. A job is still run by a thread in the app; this only keeps its record.

If the file can't be written (a read-only or missing mount) the table carries on in memory,
as before, and says so once.
"""
import functools
import json
import os
import socket
import sqlite3
import threading
import time
from collections.abc import MutableMapping
from pathlib import Path

from .config import DATA_DIR

STATE_DIR = Path(os.environ.get("STATE_DIR") or DATA_DIR / "state")
DB = STATE_DIR / "jobs.sqlite"
_lock = threading.RLock()
_tables = []
_warned = False
INTERRUPTED = "interrupted: the app restarted while this was running; run it again"


def _connect():
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(DB, timeout=10)
    c.execute("CREATE TABLE IF NOT EXISTS jobs (tbl TEXT, key TEXT, value TEXT, updated REAL, "
              "PRIMARY KEY (tbl, key))")
    return c


def _warn(e):
    global _warned
    if not _warned:
        print(f"jobs: state kept in memory only ({type(e).__name__}: {str(e)[:160]})", flush=True)
        _warned = True


def _enc(key):
    return json.dumps(list(key) if isinstance(key, tuple) else key)


def _dec(text):
    k = json.loads(text)
    return tuple(k) if isinstance(k, list) else k


class JobTable(MutableMapping):
    def __init__(self, name):
        self.name = name
        self._mem = {}
        try:
            with _lock, _connect() as c:
                for k, v in c.execute("SELECT key, value FROM jobs WHERE tbl = ?", (name,)):
                    self._mem[_dec(k)] = json.loads(v)
        except Exception as e:      # noqa: BLE001 - memory is the fallback
            _warn(e)
        _tables.append(self)

    def _save(self, key, value):
        try:
            with _lock, _connect() as c:
                if value is None:
                    c.execute("DELETE FROM jobs WHERE tbl = ? AND key = ?", (self.name, _enc(key)))
                else:
                    c.execute("INSERT OR REPLACE INTO jobs VALUES (?, ?, ?, ?)",
                              (self.name, _enc(key), json.dumps(value, default=str), time.time()))
        except Exception as e:      # noqa: BLE001
            _warn(e)

    def _read(self, key):
        try:
            with _lock, _connect() as c:
                row = c.execute("SELECT value FROM jobs WHERE tbl = ? AND key = ?", (self.name, _enc(key))).fetchone()
        except Exception as e:      # noqa: BLE001 - memory is the fallback
            _warn(e)
            return self._mem[key]
        if row is None:
            raise KeyError(key)
        return json.loads(row[0])

    def __getitem__(self, key):
        if remote():                # the worker writes these: read them where it does
            return self._read(key)
        return self._mem[key]

    def __setitem__(self, key, value):
        self._mem[key] = value
        self._save(key, value)

    def __delitem__(self, key):
        del self._mem[key]
        self._save(key, None)

    def _keys(self):
        try:
            with _lock, _connect() as c:
                return [_dec(k) for (k,) in c.execute("SELECT key FROM jobs WHERE tbl = ?", (self.name,))]
        except Exception as e:      # noqa: BLE001
            _warn(e)
            return list(self._mem)

    def __iter__(self):
        return iter(self._keys() if remote() else list(self._mem))

    def __len__(self):
        return len(self._keys() if remote() else self._mem)


def close_interrupted():
    """At app startup: every job still marked running was cut off by the restart."""
    closed = []
    for t in _tables:
        for k, v in list(t.items()):
            if isinstance(v, dict) and v.get("state") == "running":
                t[k] = {**v, "state": "failed", "error": INTERRUPTED, "interrupted": time.time()}
                closed.append(f"{t.name}{list(k) if isinstance(k, tuple) else k}")
    return closed


# ---- where long jobs run -----------------------------------------------------------------------
#
# JOBS=inline (the default: tests, a laptop): a job runs in a thread of the process that starts it.
# JOBS=queue (compose.yml): the web app (`app`) puts each start on the calls table and the worker
# (`python -m app.worker`, the same image) runs it. Either way a job's state is in this one SQLite
# file, so the app reads it the same way: alive(key) for "is it running", flag(key) for stop and
# pause, and the runs tables (app/room.py) for a round's events.

MODE = os.environ.get("JOBS", "inline")
ROLE = "app"                      # app/worker.py sets "worker"
OWNER = f"{socket.gethostname()}:{os.getpid()}"
STALE = 30                        # seconds without a heartbeat: the process running it is gone
BEAT = 5
CALL_TIMEOUT = 60                 # a start that the worker hasn't answered by then is reported
REGISTRY = {}                     # name -> function, for the worker
_mine = {}                        # key -> the thread in this process holding it
_beating = False


def remote():
    """True in the web app when long jobs run in the worker."""
    return MODE == "queue" and ROLE != "worker"


SCHEMA = """
CREATE TABLE IF NOT EXISTS live (key TEXT PRIMARY KEY, owner TEXT, beat REAL, started REAL);
CREATE TABLE IF NOT EXISTS flags (key TEXT PRIMARY KEY, value TEXT, updated REAL);
CREATE TABLE IF NOT EXISTS calls (id INTEGER PRIMARY KEY AUTOINCREMENT, fn TEXT, args TEXT,
    state TEXT, result TEXT, etype TEXT, error TEXT, created REAL, taken REAL, finished REAL, owner TEXT);
CREATE TABLE IF NOT EXISTS runs (id TEXT PRIMARY KEY, slug TEXT, version TEXT, kind TEXT,
    done INTEGER DEFAULT 0, paused INTEGER DEFAULT 0, created REAL);
CREATE TABLE IF NOT EXISTS run_events (run TEXT, i INTEGER, event TEXT, PRIMARY KEY (run, i));
"""
_schema_done = False


def _ensure_schema():
    global _schema_done
    if not _schema_done:
        with _lock, _connect() as c:
            c.executescript(SCHEMA)
        _schema_done = True


def db(query, args=(), one=False, many=False):
    """One statement on the job file. Raises if the file can't be used: shared state has no
    in-memory fallback, because a second process couldn't see it."""
    _ensure_schema()
    with _lock, _connect() as c:
        cur = c.execute(query, args)
        return cur.fetchone() if one else cur.fetchall() if many else cur.rowcount


# ---- alive: is a job running, from any process ---------------------------------------------------

def _heartbeat():
    while True:
        time.sleep(BEAT)
        for key, t in list(_mine.items()):
            try:
                if t.is_alive():
                    db("UPDATE live SET beat = ? WHERE key = ? AND owner = ?", (time.time(), key, OWNER))
                else:
                    _release(key, t)
            except Exception as e:      # noqa: BLE001 - try again next beat
                _warn(e)


def _release(key, t):
    if _mine.get(key) is t:
        _mine.pop(key, None)
        db("DELETE FROM live WHERE key = ? AND owner = ?", (key, OWNER))


class holding:
    """`with holding(key):` - this thread is the running job `key` until the block ends."""
    def __init__(self, key):
        self.key = _enc(key)

    def __enter__(self):
        global _beating
        t = threading.current_thread()
        _mine[self.key] = t
        db("INSERT OR REPLACE INTO live VALUES (?, ?, ?, ?)", (self.key, OWNER, time.time(), time.time()))
        with _lock:
            if not _beating:
                _beating = True
                threading.Thread(target=_heartbeat, daemon=True, name="jobs-heartbeat").start()
        return self

    def __exit__(self, *exc):
        _release(self.key, threading.current_thread())
        return False


def spawn(key, target, *args):
    """target(*args) in a thread of this process, held as `key` while it runs, so alive(key) is
    true in every process until it ends."""
    ready = threading.Event()

    def run():
        with holding(key):
            ready.set()
            target(*args)
    t = threading.Thread(target=run, daemon=True, name=f"job-{_enc(key)[:60]}")
    t.start()
    ready.wait(5)
    return t


def alive(key):
    k = _enc(key)
    t = _mine.get(k)
    if t is not None and t.is_alive():
        return True
    row = db("SELECT beat FROM live WHERE key = ?", (k,), one=True)
    return bool(row and row[0] > time.time() - STALE)


# ---- flags: stop and pause, set from any process -------------------------------------------------

def set_flag(key, value=True):
    if value in (None, False):
        db("DELETE FROM flags WHERE key = ?", (_enc(key),))
    else:
        db("INSERT OR REPLACE INTO flags VALUES (?, ?, ?)", (_enc(key), json.dumps(value), time.time()))


def flag(key):
    row = db("SELECT value FROM flags WHERE key = ?", (_enc(key),), one=True)
    return json.loads(row[0]) if row else None


# ---- calls: a start made in the app, run in the worker ------------------------------------------

ERRORS = {c.__name__: c for c in (ValueError, KeyError, FileNotFoundError, LookupError, PermissionError,
                                  TypeError, RuntimeError)}


class WorkerError(RuntimeError):
    pass


ERRORS["WorkerError"] = WorkerError


def in_worker(fn):
    """A function that starts long work. Called in the web app with JOBS=queue, it runs in the
    worker instead, and its result (JSON) or its error comes back here. Elsewhere it runs as is.
    Its arguments and result must be JSON."""
    name = f"{fn.__module__}.{fn.__qualname__}"
    REGISTRY[name] = fn

    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        if remote():
            return call(name, args, kwargs)
        return fn(*args, **kwargs)
    wrapper.direct = fn
    return wrapper


def call(name, args=(), kwargs=None, timeout=None):
    cid = None
    _ensure_schema()
    with _lock, _connect() as c:
        cid = c.execute("INSERT INTO calls (fn, args, state, created) VALUES (?, ?, 'queued', ?)",
                        (name, json.dumps({"args": list(args), "kwargs": kwargs or {}}), time.time())).lastrowid
    end = time.time() + (timeout or CALL_TIMEOUT)
    while time.time() < end:
        row = db("SELECT state, result, etype, error FROM calls WHERE id = ?", (cid,), one=True)
        if row and row[0] == "done":
            db("DELETE FROM calls WHERE id = ?", (cid,))
            return json.loads(row[1]) if row[1] else None
        if row and row[0] == "failed":
            db("DELETE FROM calls WHERE id = ?", (cid,))
            raise ERRORS.get(row[2], WorkerError)(row[3])
        time.sleep(0.1)
    db("UPDATE calls SET state = 'abandoned' WHERE id = ? AND state = 'queued'", (cid,))
    raise WorkerError(f"the worker didn't take this in {timeout or CALL_TIMEOUT} s: is it running? "
                      "(docker compose ps worker)")


def take_call():
    """For the worker: the oldest queued call, now marked taken; or None."""
    _ensure_schema()
    with _lock, _connect() as c:
        c.execute("BEGIN IMMEDIATE")
        row = c.execute("SELECT id, fn, args FROM calls WHERE state = 'queued' ORDER BY id LIMIT 1").fetchone()
        if not row:
            return None
        c.execute("UPDATE calls SET state = 'taken', taken = ?, owner = ? WHERE id = ?", (time.time(), OWNER, row[0]))
    return row[0], row[1], json.loads(row[2])


def answer_call(cid, result=None, error=None):
    if error is None:
        db("UPDATE calls SET state = 'done', result = ?, finished = ? WHERE id = ?",
           (json.dumps(result, default=str), time.time(), cid))
        return
    etype = next((k.__name__ for k in type(error).__mro__ if k.__name__ in ERRORS), "RuntimeError")
    text = error.args[0] if len(error.args) == 1 and isinstance(error.args[0], str) else str(error)
    db("UPDATE calls SET state = 'failed', etype = ?, error = ?, finished = ? WHERE id = ?",
       (etype, text[:2000], time.time(), cid))


def run_call(cid, name, payload):
    fn = REGISTRY.get(name)
    if fn is None:
        return answer_call(cid, error=WorkerError(f"the worker doesn't run {name}"))
    try:
        answer_call(cid, fn(*payload.get("args", []), **payload.get("kwargs", {})))
    except Exception as e:      # noqa: BLE001 - carried back to the app
        answer_call(cid, error=e)


def forget_old_calls(age=3600):
    db("DELETE FROM calls WHERE created < ?", (time.time() - age,))


@in_worker
def ping():
    """Which process runs long jobs: the worker's name with JOBS=queue, else this one's."""
    return {"owner": OWNER, "role": ROLE}
