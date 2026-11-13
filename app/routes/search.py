"""Search, and what everything cost."""
from fastapi import APIRouter, HTTPException

from .. import search, usage

router = APIRouter()


# ---- search: hybrid over everything the room can read -----------------------

@router.get("/api/search")
def search_room(q: str, scope: str | None = None, kind: str | None = None,
                mode: str = "hybrid", limit: int = 10):
    try:
        return {"hits": search.search(q, limit=min(limit, 50), scope=scope, kind=kind, mode=mode)}
    except Exception as e:
        raise HTTPException(503, f"search unavailable: {type(e).__name__}: {str(e)[:200]}")


@router.get("/api/search/health")
def search_health():
    return search.health()


@router.post("/api/search/index")
def search_index(project: str | None = None):
    try:
        return search.index(project)
    except Exception as e:
        raise HTTPException(503, f"indexing failed: {type(e).__name__}: {str(e)[:200]}")


# ---- costs -----------------------------------------------------------------

@router.get("/api/usage")
def usage_report(project: str | None = None, version: str | None = None):
    """Cost and tokens from logs/usage.jsonl, grouped by role, model and kind."""
    rows = usage.read_ledger(project, version)
    return {"report": usage.report(rows), "pricing_models": sorted(usage.pricing())}


