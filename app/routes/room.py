"""The writers' room: standing rules, notes, rounds, phases, open items, review."""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from .. import intake, llm, notes, openitems, phases, projects, review, room, rules
from .common import not_found

router = APIRouter()


# ---- standing rules: what the room must always or never do ---------------------

class NewRule(BaseModel):
    text: str
    kind: str = "always"


@router.get("/api/projects/{slug}/rules")
def get_rules(slug: str):
    return {"rules": not_found(rules.all, slug)}


@router.post("/api/projects/{slug}/rules")
def add_rule(slug: str, body: NewRule):
    try:
        return {"rules": rules.add(slug, body.text, body.kind)}
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.delete("/api/projects/{slug}/rules/{rule_id}")
def drop_rule(slug: str, rule_id: int):
    return {"rules": not_found(rules.drop, slug, rule_id)}


# ---- showrunner notes ----------------------------------------------------------

class Note(BaseModel):
    text: str
    page: int | None = None


@router.get("/api/projects/{slug}/notes")
def get_notes(slug: str):
    return {"pending": notes.pending(slug), "all": notes._all(slug)}


@router.post("/api/projects/{slug}/notes")
def add_note(slug: str, note: Note):
    try:
        return notes.add(slug, note.text, note.page)
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.delete("/api/projects/{slug}/notes/{note_id}")
def drop_note(slug: str, note_id: int):
    notes.drop(slug, note_id)
    return {"ok": True}


@router.post("/api/projects/{slug}/notes/synthesize")
def synthesize_notes(slug: str):
    """One model call that turns the jotted notes into organized feedback."""
    try:
        return notes.synthesize(slug)
    except (ValueError, llm.LLMError) as e:
        raise HTTPException(400, str(e))


# ---- writing rounds and review -------------------------------------------------

class RoundSettings(BaseModel):
    pages: int | None = None
    chapter: int | None = None
    lettering: str | None = None   # "art" (the model letters it) or "layer" (we do)
    max_passes: int | None = None
    auto_rounds: int | None = None  # keep going without a review for this many more rounds
    execution_rounds: int | None = None   # production: rounds of pages before the book is taken as is
    cold_read_rounds: int | None = None   # production: cold reads of the script before it is taken as is
    analysis_rounds: int | None = None    # production: analyses of the script before it is taken as is
    issue_pages: int | None = None   # pages an issue, for a script without "## Issue" headings
    models: dict[str, str | dict] | None = None  # {role id: model or {model, thinking_budget, max_tokens, ...}}: over the agent's own
    references: list[str] | None = None   # library files to use; ["*"] = all
    use_references_during_synthesis: bool | None = None   # let intake's pass 1 read references/
    draft_mode: str | None = None   # "improve" or "edit": how production treats the showrunner's draft
    expand_pages: int | None = None  # edit mode: pages the edited drafts grow by
    proof_page: int | None = None    # the book page a proof lays out
    max_panels: int | None = None    # drawability: panels a page
    max_characters: int | None = None  # drawability: named characters a panel


class RoundRequest(BaseModel):
    note: str | None = None
    phase: str | None = None   # run this phase rather than the one the book is in (the desk: intake)
    mode: str | None = None    # intake only: "synthesis" or "revision"; default is chosen


class PageReview(BaseModel):
    kept: bool | None = None       # the page is done and locked; everything else is feedback
    comment: str | None = None
    art: str | None = None
    invert: str | None = None


class Submit(BaseModel):
    action: str
    comment: str | None = None


def _idle(slug):
    if room.active_run(slug):
        raise HTTPException(409, "the room is working — wait for the round to finish")


@router.put("/api/projects/{slug}/settings")
def update_settings(slug: str, body: RoundSettings):
    not_found(projects.project_dir, slug)
    if body.max_passes is not None and not 0 <= body.max_passes <= 10:
        raise HTTPException(400, "max_passes must be 0-10")
    if body.auto_rounds is not None and not 0 <= body.auto_rounds <= 20:
        raise HTTPException(400, "auto_rounds must be 0-20")
    if body.execution_rounds is not None and not 1 <= body.execution_rounds <= 10:
        raise HTTPException(400, "execution_rounds must be 1-10")
    if body.cold_read_rounds is not None and not 1 <= body.cold_read_rounds <= 5:
        raise HTTPException(400, "cold_read_rounds must be 1-5")
    if body.analysis_rounds is not None and not 1 <= body.analysis_rounds <= 5:
        raise HTTPException(400, "analysis_rounds must be 1-5")
    if body.proof_page is not None and not 1 <= body.proof_page <= 500:
        raise HTTPException(400, "proof_page must be 1-500")
    if body.expand_pages is not None and not 0 <= body.expand_pages <= 200:
        raise HTTPException(400, "expand_pages must be 0-200")
    if body.max_panels is not None and not 1 <= body.max_panels <= 9:
        raise HTTPException(400, "max_panels must be 1-9")
    if body.max_characters is not None and not 1 <= body.max_characters <= 8:
        raise HTTPException(400, "max_characters must be 1-8")
    if body.draft_mode not in (None, "improve", "edit"):
        raise HTTPException(400, "draft_mode must be improve or edit")
    if body.references not in (None, ["*"]):
        known = {f["name"] for f in projects.library(slug)}
        unknown = [r for r in body.references if r not in known]
        if unknown:
            raise HTTPException(400, f"not in the library: {', '.join(unknown)}")
    return review.save_settings(slug, **body.model_dump())


@router.post("/api/projects/{slug}/rounds")
def start_round(slug: str, body: RoundRequest):
    not_found(projects.project_dir, slug)
    if body.mode is not None and body.mode not in (intake.SYNTHESIS, intake.REVISION, "integration"):
        raise HTTPException(400, f"mode must be {intake.SYNTHESIS!r} or {intake.REVISION!r}")
    try:
        run = room.start_round(slug, (body.note or "").strip() or None, body.mode, body.phase)
    except RuntimeError as e:
        raise HTTPException(409, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"run_id": run.id, "version": run.version.id, "kind": run.plan["kind"]}


# ---- phases: where the book is, and the gate out of each one ----------------

class PhaseMove(BaseModel):
    action: str                    # "approve", "approve_preproduction", "pick" (with writer) or "go" (with phase)
    writer: str | None = None
    phase: str | None = None
    confirm: str | None = None     # approve_preproduction: the word typed to confirm


@router.post("/api/projects/{slug}/phase")
def move_phase(slug: str, body: PhaseMove):
    not_found(projects.project_dir, slug)
    _idle(slug)
    try:
        if body.action == "approve":
            return phases.approve(slug)
        if body.action == "approve_preproduction":
            return phases.approve_preproduction(slug, body.confirm)
        if body.action == "pick":
            return phases.pick(slug, body.writer)
        if body.action == "go":
            return phases.go_to(slug, body.phase)
    except ValueError as e:
        raise HTTPException(400, str(e))
    raise HTTPException(400, "action must be approve, approve_preproduction, pick or go")


# ---- open items: what intake could not settle, and your answers ---------------

class OpenItemAnswer(BaseModel):
    answer: str | None = None      # your answer; empty takes it back and leaves the item open
    feedback: str | None = None    # a note about this item that is not an answer to it
    defer: str | None = None       # leave it open on purpose; the text is why


class Feedback(BaseModel):
    feedback: str | None = None    # about the book, not about one item; empty clears it


@router.get("/api/projects/{slug}/open-items")
def open_items(slug: str):
    not_found(projects.project_dir, slug)
    return {**openitems.state(slug), "readiness": phases.readiness(slug)}


@router.post("/api/projects/{slug}/open-items/{n}")
def answer_open_item(slug: str, n: int, body: OpenItemAnswer):
    """Answer item n, leave a note about it, defer it — or any combination."""
    not_found(projects.project_dir, slug)
    try:
        state = openitems.state(slug)
        for field, value in (("feedback", body.feedback), ("defer", body.defer)):
            if value is not None:
                state = openitems.note_on(slug, n, field, value)
        if body.answer is not None:
            state = openitems.answer(slug, n, body.answer)
        return state
    except ValueError as e:
        raise HTTPException(404, str(e))


@router.post("/api/projects/{slug}/open-items-feedback")
def open_items_feedback(slug: str, body: Feedback):
    """The showrunner's general note about the book: a rule for the next integration."""
    not_found(projects.project_dir, slug)
    return openitems.set_feedback(slug, body.feedback)


@router.get("/api/projects/{slug}/review")
def review_state(slug: str):
    not_found(projects.project_dir, slug)
    st = review.state(slug)
    if room.active_run(slug):
        st["open"] = False
    return st


@router.put("/api/projects/{slug}/review/pages/{page}")
def review_page(slug: str, page: int, body: PageReview):
    _idle(slug)
    return not_found(review.save_page, slug, page, body.kept, body.comment, body.art, body.invert)


@router.put("/api/projects/{slug}/review/comment")
def review_comment(slug: str, body: Submit):
    not_found(review.save_comment, slug, body.comment or "")
    return {"ok": True}


@router.post("/api/projects/{slug}/review/submit")
def review_submit(slug: str, body: Submit):
    _idle(slug)
    rid = not_found(review.submit, slug, body.action, body.comment)
    out = {"round": rid}
    if body.action == "send":
        run = room.start_round(slug)
        out.update(run_id=run.id, version=run.version.id)
    return out


