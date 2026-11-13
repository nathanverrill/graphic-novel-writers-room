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
import json
import os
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

    def __getitem__(self, key):
        return self._mem[key]

    def __setitem__(self, key, value):
        self._mem[key] = value
        self._save(key, value)

    def __delitem__(self, key):
        del self._mem[key]
        self._save(key, None)

    def __iter__(self):
        return iter(self._mem)

    def __len__(self):
        return len(self._mem)


def close_interrupted():
    """At app startup: every job still marked running was cut off by the restart."""
    closed = []
    for t in _tables:
        for k, v in list(t.items()):
            if isinstance(v, dict) and v.get("state") == "running":
                t[k] = {**v, "state": "failed", "error": INTERRUPTED, "interrupted": time.time()}
                closed.append(f"{t.name}{list(k) if isinstance(k, tuple) else k}")
    return closed
