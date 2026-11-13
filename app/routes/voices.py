"""The dialog simulator (app/voices.py)."""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from .. import llm, projects, voices
from .common import not_found

router = APIRouter()


# ---- the dialog simulator: talk with a character, tune the voice (app/voices.py) -----------------

class VoiceStart(BaseModel):
    character: str
    as_: str | None = None          # who the showrunner is: another character's key, or none for a stranger
    moment: str | None = None       # where in the story: a page ("p12") or a scene ("s40")


class VoiceSay(BaseModel):
    text: str


class VoiceJudge(BaseModel):
    verdict: str                    # "yes": that's them · "no": not them
    rewrite: str | None = None      # not them: how they would really say it
    why: str | None = None


class VoiceNote(BaseModel):
    text: str


def _voices(fn, *a):
    try:
        return fn(*a)
    except FileNotFoundError as e:
        raise HTTPException(404, f"not found: {e}")
    except ValueError as e:
        raise HTTPException(400, str(e))
    except llm.LLMError as e:
        raise HTTPException(502, f"the model did not answer: {str(e)[:300]}")


@router.get("/api/voices/{slug}")
def voices_overview(slug: str):
    not_found(projects.project_dir, slug)
    return _voices(voices.overview, slug)


@router.post("/api/voices/{slug}/chats")
def voices_start(slug: str, body: VoiceStart):
    not_found(projects.project_dir, slug)
    return _voices(voices.start, slug, body.character, body.as_, body.moment)


@router.get("/api/voices/{slug}/chats/{cid}")
def voices_chat(slug: str, cid: str):
    return _voices(voices.load_chat, slug, cid)


@router.post("/api/voices/{slug}/chats/{cid}/say")
def voices_say(slug: str, cid: str, body: VoiceSay):
    return _voices(voices.say, slug, cid, body.text)


@router.post("/api/voices/{slug}/chats/{cid}/turns/{i}/again")
def voices_again(slug: str, cid: str, i: int):
    return _voices(voices.again, slug, cid, i)


@router.post("/api/voices/{slug}/chats/{cid}/turns/{i}/judge")
def voices_judge(slug: str, cid: str, i: int, body: VoiceJudge):
    chat, tuning = _voices(voices.judge, slug, cid, i, body.verdict, body.rewrite, body.why)
    return {"chat": chat, "tuning": tuning}


@router.post("/api/voices/{slug}/tuning/{character}/notes")
def voices_note(slug: str, character: str, body: VoiceNote):
    return _voices(voices.note, slug, character, body.text)


@router.delete("/api/voices/{slug}/tuning/{character}/{entry}")
def voices_forget(slug: str, character: str, entry: str):
    return _voices(voices.forget, slug, character, entry)


