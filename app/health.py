"""What /healthz says: the process is up, which commit it is, and anything misconfigured.

It always answers 200 when the process is alive (the container healthcheck needs no more);
"status" is "ok" or "degraded", and "problems" says why in plain words. Checks of other
services are cached for a few seconds so the healthcheck's polling costs nothing.
"""
import os
import shutil
import time
import urllib.request

from . import config
from .config import env

IN_CONTAINER = os.path.exists("/.dockerenv")
_cache = {"at": 0.0, "checks": None}
TTL = 15


def _reachable(url, timeout=2):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return r.status < 500, None
    except urllib.error.HTTPError as e:      # answered, just not 2xx: it is up
        return e.code < 500, None if e.code < 500 else f"HTTP {e.code}"
    except Exception as e:
        return False, f"{type(e).__name__}: {str(e)[:120]}"


def config_problems():
    """Mistakes that can be seen from the settings alone, without calling anything."""
    problems = []
    if IN_CONTAINER:
        for name in ("OPENSEARCH_URL", "S3_ENDPOINT", "SHEETS_URL", "ART_URL"):
            v = env(name)
            if v and ("://localhost" in v or "://127.0.0.1" in v):
                problems.append(f"{name}={v} points at this container, not a service "
                                f"(check .env: it overrides the compose default)")
    from . import keys
    if not (env("OPENAI_API_KEY") or keys.get(env("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/"))):
        problems.append("no API key for the default provider (set one in the UI or OPENAI_API_KEY)")
    return problems


def _checks():
    now = time.time()
    if _cache["checks"] is not None and now - _cache["at"] < TTL:
        return _cache["checks"]
    checks = {}
    if env("OPENSEARCH_URL"):
        ok, err = _reachable(env("OPENSEARCH_URL").rstrip("/") + "/_cluster/health")
        checks["opensearch"] = "up" if ok else f"down: {err}"
    if env("S3_ENDPOINT"):
        ok, err = _reachable(env("S3_ENDPOINT").rstrip("/"))
        checks["object_store"] = "up" if ok else f"down: {err}"
    for name, var in (("sheets", "SHEETS_URL"), ("art", "ART_URL")):
        if env(var):
            ok, err = _reachable(env(var).rstrip("/") + "/")
            checks[name] = "up" if ok else f"down: {err}"
    free = shutil.disk_usage(config.CAMPAIGNS_DIR if config.CAMPAIGNS_DIR.exists() else config.ROOT).free
    checks["disk_free_gb"] = round(free / 1e9, 1)
    _cache.update(at=now, checks=checks)
    return checks


def report():
    checks = _checks()
    problems = config_problems()
    problems += [f"{k} is {v}" for k, v in checks.items() if isinstance(v, str) and v.startswith("down")]
    if checks.get("disk_free_gb", 99) < 5:
        problems.append(f"only {checks['disk_free_gb']} GB free")
    return {"status": "degraded" if problems else "ok", "commit": env("GIT_SHA") or None,
            "problems": problems, "checks": checks}


def log_startup():
    """One block at startup: the commit, every setting (secrets masked), and any problem."""
    print(f"room: commit {env('GIT_SHA') or 'unknown'}", flush=True)
    for name, value in config.settings_report().items():
        if value:
            print(f"room: {name}={value}", flush=True)
    for p in config_problems():
        print(f"room: WARNING {p}", flush=True)
