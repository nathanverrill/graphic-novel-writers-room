"""The art check's eval set (app/evalset.py)."""
from fastapi import APIRouter
from fastapi.responses import FileResponse
from pydantic import BaseModel

from .common import not_found

router = APIRouter()


# ---- the art check's eval set (app/evalset.py) ----

from .. import evalset  # noqa: E402


class EvalLabel(BaseModel):
    answer: str | None = None
    problem: int | None = None


@router.get("/api/projects/{slug}/evals/art")
def evals_queue(slug: str):
    not_found(evalset.sync_approved, slug)
    return not_found(evalset.queue, slug)


@router.get("/api/projects/{slug}/evals/art/{cid}.png")
def evals_image(slug: str, cid: str):
    return FileResponse(not_found(evalset.image, slug, cid), headers={"Cache-Control": "max-age=86400"})


@router.post("/api/projects/{slug}/evals/art/{cid}")
def evals_label(slug: str, cid: str, body: EvalLabel):
    return not_found(evalset.label, slug, cid, body.answer, body.problem)
