"""What every route module shares."""
from pathlib import Path

from fastapi import HTTPException

STATIC = Path(__file__).resolve().parent.parent / "static"


def not_found(fn, *args, **kw):
    try:
        return fn(*args, **kw)
    except (FileNotFoundError, KeyError) as e:
        raise HTTPException(404, f"not found: {e}")
    except ValueError as e:
        raise HTTPException(400, str(e))
