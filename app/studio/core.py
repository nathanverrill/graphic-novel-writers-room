"""What every part of the Studio shares: its constants and its state files."""
import json
import threading
from .. import jobs, projects

TAG = "sunburst"
COST_PAGE = 0.40            # a drawn page, art check and redraws included
PREVIEW_PAGE = 1
DRAW_WORKERS = 4            # pages at a time: few enough that they arrive roughly in order
MAX_INTAKE_ROUNDS = 5
KINDS = {"material": projects.INPUT, "research": projects.REFERENCES, "rule": projects.RULES}
IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp")

_lock = threading.Lock()


def book_running(slug):
    """A whole-book run (bookrun.py), in any process."""
    return jobs.alive(("book", slug))


def stopping(slug):
    """A stop asked for the whole-book run, from any process."""
    return bool(jobs.flag(("book", slug, "stop")))


def ask_stop(slug, on=True):
    jobs.set_flag(("book", slug, "stop"), on or None)


def _dir(slug):
    d = projects.campaign_dir(slug) / "studio"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _load(slug, name, default):
    p = _dir(slug) / name
    try:
        return json.loads(p.read_text())
    except (OSError, ValueError):
        return default


def _save(slug, name, data):
    p = _dir(slug) / name
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1))
    tmp.replace(p)


