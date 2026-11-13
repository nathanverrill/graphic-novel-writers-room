"""Production, run all the way: the room takes every gate, the showrunner sees finished work.

The phases (app/phases.py) each stop for the showrunner. This runs them back to back and
takes the decisions itself:

    development   Director, then Plotter and Character Designer side by side, then Continuity
    audition      Writer A and Writer B side by side; the First Reader's reaction picks the writer
    page1         the proof: execution on one page only (page 1, or proof_page), from the script
                  -> only when asked for (until="page1"): a cheap look at the book before the rest
    writing       the picked writer writes the whole book
    layouts       one pass of the Layout Agent alone: the page maps and panel definitions
                  -> the default stop: look at the pages before the long part
    execution     layouts, round after round, until the readiness gate passes; then the packets
    final         the book is finalized: the page packets are the deliverable

"Produce" runs development to the layouts stop. "Make the pages" runs on to final. The page 1 proof is there for a
showrunner who wants to see the look first; a chain running to final skips it, because the
whole book's pages are made right after the writing anyway.

Lettering is not in the chain. It comes after the pages are drawn from the packets, as its own
phase, over the uploaded art (teams/comic.json, "lettering").

Every choice the room makes for the showrunner is written down (choices), with the round it
was made in, so it can be seen and stepped back to. Stepping back is start(slug, step, note):
the chain is re-entered at that step, with the note, and runs on from there. Nothing before
the step is rerun.

State lives in round-settings.json under "magic", so it survives a restart of the app and the
production page can read it with the rest of the project.
"""
import re
import threading
import time

from . import phases, projects, review, room
from .agents import load_roles

STEPS = ("development", "drafts", "audition", "page1", "writing", "coldread", "analysis", "layouts", "execution", "final")
PHASE_OF = {"development": "development", "drafts": "drafts", "audition": "audition", "page1": "execution",
            "writing": "writing", "coldread": "coldread", "analysis": "analysis", "layouts": "execution", "execution": "execution", "final": "execution"}
TITLES = {"development": "Development", "drafts": "Draft edit", "audition": "Audition", "page1": "Proof page",
          "writing": "Writing", "coldread": "Cold read", "analysis": "Analysis", "layouts": "Layouts", "execution": "Pages", "final": "Final"}
STOPS = {"drafts": "drafts", "page1": "page1", "coldread": "coldread", "analysis": "analysis", "layouts": "layouts", "final": "final"}    # a chain ends here and waits for the showrunner

def chapter_pages(slug):
    """[{chapter, title, first, pages}]: where each chapter starts in the book, for the proof picker.

    An edit of the drafts counts its own chapters (the pages table in draft-changes.md); otherwise
    the page plot in story.md numbers every page under its chapter heading."""
    if phases.editing(slug):
        rows = re.findall(r"^\|\s*(chapter-(\d+)[^|]*?)\s*\|[^|]*\|[^|]*\|[^|]*\|\s*\**(\d+)\**\s*\|\s*$",
                          projects.read_artifact(slug, "draft-changes.md") or "", re.M)
        if rows:
            out, first = [], 1
            for name, n, pages in rows:
                out.append({"chapter": int(n), "title": name, "first": first, "pages": int(pages)})
                first += int(pages)
            return out
    # the Plotter writes pages either through the whole book ("**Page 33:**") or within each
    # chapter ("#### Page 1", "Pages 5-6"); a chapter whose pages start again at 1 is the second kind
    text = projects.read_artifact(slug, "story.md") or ""
    out, after = [], 0
    for m in re.finditer(r"^#{2,3}\s+Chapter\s+(\d+)\b[^\n]*\n(.*?)(?=^#{2,3}\s|\Z)", text, re.M | re.S | re.I):
        nums = []
        for a, b in re.findall(r"^\s*(?:#{1,6}\s*|\*\*)?Pages?\s+(\d+)(?:\s*[\u2013\u2014-]\s*(\d+))?", m.group(2), re.M | re.I):
            nums += [int(a), int(b or a)]
        if not nums:
            continue
        low, high = min(nums), max(nums)
        first = low if low > after else after + 1
        title = m.group(0).split("\n", 1)[0].lstrip("# ").strip()
        out.append({"chapter": int(m.group(1)), "title": title, "first": first, "pages": high - low + 1})
        after = first + high - low
    return out


def max_execution_rounds(slug):
    """Rounds of pages before the book is taken as it is (the execution_rounds setting)."""
    return max(1, int(review.settings(slug).get("execution_rounds") or 2))

_threads = {}
_lock = threading.Lock()


# ---- state -------------------------------------------------------------------------

def state(slug):
    st = review.settings(slug).get("magic") or {}
    return {"status": st.get("status", "idle"),      # idle | running | page1 | done | stopped | failed
            "step": st.get("step"), "until": st.get("until"),
            "choices": st.get("choices", []), "log": st.get("log", []),
            "error": st.get("error"), "started": st.get("started"), "finished": st.get("finished"),
            "active": bool(_threads.get(slug) and _threads[slug].is_alive())}


def _set(slug, **changes):
    with _lock:
        st = review.settings(slug).get("magic") or {}
        st.update(changes)
        review.save_settings(slug, magic=st)
    return st


def _log(slug, text):
    with _lock:
        st = review.settings(slug).get("magic") or {}
        st.setdefault("log", []).append({"t": time.time(), "text": text})
        st["log"] = st["log"][-200:]
        review.save_settings(slug, magic=st)


def _choice(slug, step, what, why, rnd):
    with _lock:
        st = review.settings(slug).get("magic") or {}
        st.setdefault("choices", []).append({"t": time.time(), "step": step, "what": what, "why": why, "round": rnd})
        review.save_settings(slug, magic=st)


class Halted(Exception):
    pass


def close_stale(slug):
    """At startup: a chain the record says is running cannot be - the process it ran in is
    gone. Say so, rather than showing "working" forever."""
    st = review.settings(slug).get("magic") or {}
    if st.get("status") == "running" and not state(slug)["active"]:
        _set(slug, status="failed", finished=projects.now(),
             error="The app restarted while the room was working. Resume picks up at that step.")
        _log(slug, f"The app restarted during {TITLES.get(st.get('step'), st.get('step') or 'the run')}. Resume to go on.")
        return True
    return False


# ---- the chain ------------------------------------------------------------------------

def start(slug, step="development", note=None, until="final"):
    """Run the chain from `step` to `until` (a stop: page1 or final) in a thread."""
    if step not in STEPS or until not in STOPS:
        raise ValueError(f"step must be one of {', '.join(STEPS)} and until one of {', '.join(STOPS)}")
    if STEPS.index(until) < STEPS.index(step):
        raise ValueError(f"{until} comes before {step}")
    if room.active_run(slug) or state(slug)["active"]:
        raise RuntimeError("the room is already working on this project")
    if not (projects.read_artifact(slug, "story.md", desk=projects.PRE) or "").strip():
        raise ValueError("there is no story.md yet - run pre-production first")
    _set(slug, status="running", step=step, until=until, error=None, stop=False,
         started=projects.now(), finished=None)
    if step == "development":
        _set(slug, choices=[], log=[])
    if STEPS.index(step) <= STEPS.index("page1"):
        _set(slug, written_for_page1=False)     # a chain that reaches page 1 again writes again
    _log(slug, f"Production starts at {TITLES[step]}, running to {TITLES[until].lower()}."
               + (f" With your note: {note[:120]}" if note else ""))
    t = threading.Thread(target=_run, args=(slug, step, until, note), daemon=True)
    _threads[slug] = t
    t.start()
    return state(slug)


def stop(slug):
    _set(slug, stop=True)
    run = room.active_run(slug)
    if run:
        run.stop_requested = True
        with run.cond:
            run.cond.notify_all()
    return state(slug)


def _stopping(slug):
    return bool((review.settings(slug).get("magic") or {}).get("stop"))


def _run(slug, step, until, note):
    try:
        i = STEPS.index(step)
        while True:
            step = STEPS[i]
            _set(slug, step=step)
            if _stopping(slug):
                raise Halted()
            if step == "drafts" and not phases.editing(slug):
                i += 1                  # only an edit of the showrunner's drafts has a draft edit
                continue
            if step == "page1" and until != "page1":
                i += 1                  # no proof asked for: straight on to the writing
                continue
            if step == "layouts" and until != "layouts":
                i += 1                  # not stopping there: the pages step lays out and fixes
                continue
            note = {"development": _development, "drafts": _drafts, "audition": _audition, "page1": _page1,
                    "writing": _writing, "coldread": _coldread, "analysis": _analysis, "layouts": _layouts, "execution": _execution, "final": _final}[step](slug, note)
            if step == until or step == "drafts":     # an edit always stops at the edited drafts
                break
            i += 1
        if step == "drafts":
            _set(slug, status="drafts", finished=projects.now())
            _log(slug, "Your drafts are edited to the canon: every change and everything that does not fit "
                       "is in draft-changes.md. Read them, then script them - or stop here.")
        elif until == "page1":
            _set(slug, status="page1", finished=projects.now())
            _log(slug, f"The proof, page {review.proof_page(slug)}, is ready. Have a look: is this about right?")
        elif until == "coldread":
            _set(slug, status="coldread", finished=projects.now())
            _log(slug, "The script is revised against two cold reads: cold-read.md, cold-read-b.md and the writer's "
                       "answer in script.md and notes.md. Read it, then Make the pages.")
        elif until == "analysis":
            _set(slug, status="analysis", finished=projects.now())
            _log(slug, "The script has been read cold and analysed: analysis.md says how the partner, the backer and "
                       "the professionals would take it. Read it, then Make the pages.")
        elif until == "layouts":
            _set(slug, status="layouts", finished=projects.now())
            _log(slug, "The layouts are drawn: every page's map and panels. Look them over, then Make the pages.")
        else:
            _set(slug, status="done", finished=projects.now())
            _log(slug, "The book is done. The page packets are ready to paste into an image model; "
                       "upload the art it draws and run the lettering.")
    except Halted:
        _set(slug, status="stopped", finished=projects.now())
        _log(slug, "Stopped.")
    except Exception as e:      # noqa: BLE001 - whatever failed, the chain must say so and end
        _set(slug, status="failed", error=f"{type(e).__name__}: {e}"[:400], finished=projects.now())
        _log(slug, f"Failed at {TITLES.get(step, step).lower()}: {type(e).__name__}: {str(e)[:200]}")


def _round(slug, phase_id, note=None, scope=0, only=None):
    """One round of a phase, waited for. Returns the run; raises if it failed or was stopped."""
    phases.go_to(slug, phase_id)
    review.save_settings(slug, scope=scope)
    run = room.start_round(slug, note, only=only)
    _set(slug, run=run.id, round=run.version.id)
    _log(slug, f"Round {run.version.id}: {phases.get(phase_id)['title'].lower()}, "
               f"{', '.join(r.title for r in run.roles)}.")
    with run.cond:
        run.cond.wait_for(lambda: run.done)
    status = run.version.meta.get("status")
    if status == "stopped":
        raise Halted()
    if status not in ("done", "awaiting_showrunner_decisions", "ready_for_review"):
        raise RuntimeError(f"round {run.version.id} ended with status {status!r}")
    return run


def _development(slug, note):
    seeded = projects.seed_production(slug)
    _log(slug, f"Production starts from intake's files: {', '.join(seeded) or 'none found'}.")
    _round(slug, "development", note)
    _choice(slug, "development", "Approved the development files as written.",
            "The brief, story and people go forward as the Director's room left them.",
            review.latest_round(slug)["id"])
    return None


TITLE_OF = {"writer_a": "Writer A", "writer_b": "Writer B"}
def _drafts(slug, note):
    """Edit mode: the Draft Editor brings the showrunner's drafts into line with the canon."""
    _round(slug, "drafts", note)
    return None


PICK_RE = re.compile(r"(version|writer)\s*([ab])\b", re.I)


def _audition(slug, note):
    if phases.editing(slug):        # an edit of the draft has one voice already: the draft's
        phases.start_edit(slug)
        writer = review.settings(slug)["writer"]
        _choice(slug, "audition", f"No audition: {TITLE_OF.get(writer, writer)} edits the draft.",
                "The book is an edit of the showrunner's draft (draft_mode \"edit\").",
                (review.latest_round(slug) or {}).get("id"))
        return note                 # the note was for the writers: it goes on to the writing
    _round(slug, "audition", note)
    rnd = review.latest_round(slug)["id"]
    reaction = projects.read_artifact(slug, "first-read.md") or ""
    writer, why = pick_from_first_read(reaction)
    if not writer:
        writer, why = "writer_a", "The First Reader gave no plain verdict, so Writer A goes forward."
    phases.pick(slug, writer)
    _choice(slug, "audition", f"Picked {'Writer A' if writer == 'writer_a' else 'Writer B'}.", why, rnd)
    _log(slug, f"Audition: picked {'Writer A' if writer == 'writer_a' else 'Writer B'} - {why}")
    return None


def pick_from_first_read(text):
    """The First Reader's "which one I would keep reading" section names a version. No second
    model call: the section is read, and if it does not say plainly, the last version named
    anywhere in the report counts."""
    m = re.search(r"#+\s*Which one I would keep reading.*?\n(.*?)(?=\n#+\s|\Z)", text, re.S | re.I)
    body = m.group(1).strip() if m else ""
    found = [x.group(2).upper() for x in PICK_RE.finditer(body)]
    if found and (len(set(found)) == 1 or found[0] == found[-1]):
        letter = found[-1]
        return ("writer_a" if letter == "A" else "writer_b"), " ".join(body.split())[:240]
    tail = [x.group(2).upper() for x in PICK_RE.finditer(text or "")]
    if tail:
        return ("writer_a" if tail[-1] == "A" else "writer_b"), "The report did not conclude plainly; the last version it named."
    return None, None




def _page1(slug, note):
    """The proof page is laid out from the script. After an audition the script holds its first pages; an
    edit of the draft has no audition, so the writer edits the draft into the script first."""
    if phases.editing(slug) and not (projects.read_artifact(slug, "script.md") or "").strip():
        _log(slug, "No audition in an edit: the writer scripts the drafts first, for the proof page to be laid out from.")
        note = _writing(slug, note)
        _set(slug, written_for_page1=True)
    _round(slug, "execution", note, scope=1)
    return None


def _writing(slug, note):
    review.save_settings(slug, scope=0)
    st = review.settings(slug).get("magic") or {}
    if st.get("written_for_page1") and not note and (projects.read_artifact(slug, "script.md") or "").strip():
        _set(slug, written_for_page1=False)     # written for the page 1 proof already: not twice
        _log(slug, "The script was written for the proof; going on from it.")
        return note
    _round(slug, "writing", note)
    _choice(slug, "writing", "Approved the script as written.", "The whole book, in the picked writer's voice.",
            (review.latest_round(slug) or {}).get("id"))
    return None


COLD_READS = ("cold-read.md", "cold-read-b.md")


def max_cold_reads(slug):
    """Cold reads of the script before it is taken as it is (the cold_read_rounds setting)."""
    return max(1, int(review.settings(slug).get("cold_read_rounds") or 2))


def _coldread(slug, note):
    """Two readers read the finished script cold; the writer answers; the readers read again.

    The loop ends when both readers are won - nobody puts an issue down on its first page, and
    everybody wants the next issue - or when the budget of reads is spent. A read that fails is
    followed by a writer's revision with both reports in hand; the last read is not, since a
    revision nobody reads is not a result. The rules the readers hold the script to are the
    writers' own (skills/comic/writers_role.md)."""
    review.save_settings(slug, scope=0)
    most = max_cold_reads(slug)
    for n in range(1, most + 1):
        _round(slug, "coldread", note if n == 1 else None)
        rnd = (review.latest_round(slug) or {}).get("id")
        starts = issue_starts(projects.read_artifact(slug, "script.md") or "", review.settings(slug).get("issue_pages"))
        reports = [(name, projects.read_artifact(slug, name) or "") for name in COLD_READS]
        won, reasons = cold_verdict(reports, starts)
        if won:
            _choice(slug, "coldread", f"Both readers won on read {n}.", "; ".join(reasons)[:400] or
                    "Nobody put an issue down on its first page, and everybody wants the next issue.", rnd)
            _log(slug, f"Cold read {n}: both readers won. " + "; ".join(reasons)[:200])
            return None
        if n == most:
            _choice(slug, "coldread", f"Took the script after {n} cold reads, not fully won.", "; ".join(reasons)[:400], rnd)
            _log(slug, f"Cold read {n}: not won ({'; '.join(reasons)[:200]}). Taking the script as it is.")
            return None
        _choice(slug, "coldread", f"Read {n}: sent the script back to the writer with both cold reads.", "; ".join(reasons)[:400], rnd)
        _log(slug, f"Cold read {n}: not won ({'; '.join(reasons)[:200]}). The writer revises.")
        revision = ("Two readers who did not choose this book have read the whole script cold. Their reports are "
                    "cold-read.md and cold-read-b.md, and each ends every issue with a VERDICT line. The rules are the "
                    "two in your role guide: nobody puts an issue down on its first page, and everybody wants the next "
                    "issue. Where a verdict names a put-down page, fix that page, not its wording. Where it says no to "
                    "the next issue, the last page is not yet a question about a person. Revise the script against "
                    "both reports; where the two readers disagree, decide, and say why in notes.md.")
        _round(slug, "writing", revision)
        _choice(slug, "writing", f"Revised the script after cold read {n}.", "Against both reports.",
                (review.latest_round(slug) or {}).get("id"))
    return None


VERDICT_RE = re.compile(r"VERDICT\s+Issue\s+(\d+)\s*:\s*put\s*down\s*:\s*(?:page\s*)?(\d+|none|nowhere)[^;,|\n]*[;,|]\s*next\s+(?:issue|book)\s*:\s*(yes|no|maybe)", re.I)
PUT_DOWN_RE = re.compile(r"#+\s*Where I would have put it down[^\n]*\n(.*?)(?=\n#+\s|\Z)", re.S | re.I)


def verdicts(text):
    """[(issue, put_down_page or None, wants_next)] from a reader's VERDICT lines."""
    out = []
    for issue, page, nxt in VERDICT_RE.findall(text or ""):
        out.append((int(issue), int(page) if page.isdigit() else None, nxt.lower() == "yes"))
    return out


def issue_starts(script, issue_pages=None):
    """{issue number: its first page}: from the script's "## Issue N" headings, or, when the writer
    marked none, from the campaign's issue length (the issue_pages setting)."""
    starts, issue = {}, None
    for m in re.finditer(r"^## (?:Issue\s+(\d+)\b|Page\s+(\d+)\b)", script or "", re.M):
        if m.group(1):
            issue = int(m.group(1))
        elif issue is not None and issue not in starts:
            starts[issue] = int(m.group(2))
    if not starts and issue_pages:
        pages = max((int(n) for n in re.findall(r"^## Page\s+(\d+)\b", script or "", re.M)), default=0)
        starts = {i + 1: i * issue_pages + 1 for i in range(max(1, -(-pages // issue_pages)))}
    return starts


def cold_verdict(reports, starts):
    """(won, reasons): the two rules, held against every reader's VERDICT lines. A reader whose
    report carries no verdict for an issue has not been won on it: the room does not guess. "page 1
    (nearly)" counts as page 1. The last issue is not held to "wants the next issue"."""
    issues = sorted(starts) or sorted({i for _, t in reports for i, _, _ in verdicts(t)}) or [1]
    last = issues[-1]
    reasons, won = [], True
    for name, text in reports:
        found = {issue: (page, nxt) for issue, page, nxt in verdicts(text)}
        lost = []
        for issue in issues:
            if issue not in found:
                lost.append(f"no VERDICT for Issue {issue:02d}")
                continue
            page, nxt = found[issue]
            if page is not None and page == starts.get(issue, 1):
                lost.append(f"put Issue {issue:02d} down on its first page")
            if not nxt and issue != last:
                lost.append(f"does not want the issue after Issue {issue:02d}")
        if lost:
            won = False
            reasons += [f"{name}: {r}" for r in lost]
        else:
            reasons.append(f"{name}: won")
    return won, reasons


def put_down(text):
    """The first "where I would have put it down" a report names, as one line, or None."""
    m = PUT_DOWN_RE.search(text or "")
    if not m:
        return None
    body = " ".join(m.group(1).split())
    return body[:160] or None


ANALYSIS = "analysis.md"
ANALYSIS_LINE_RE = re.compile(r"\bVERDICT\s+([^\n]*:[^\n]*)", re.M)
SCHOOL_RE = re.compile(r"smells?\s+like\s+school", re.I)
PAGES_RE = re.compile(r"school\s+pages", re.I)


def stakeholders(slug):
    """Who the analysis reads the book as: the world's stakeholders setting, a list of names, the
    same names as the headings in its rules/stakeholders.md. No names, no analysis step."""
    return [str(n).strip() for n in (review.settings(slug).get("stakeholders") or []) if str(n).strip()]


def partner_checks(slug):
    """Whether the analysis step runs: only for a world that names its stakeholders."""
    return bool(stakeholders(slug))


def max_analyses(slug):
    """Analyses of the script before it is taken as it is (the analysis_rounds setting)."""
    return max(1, int(review.settings(slug).get("analysis_rounds") or 2))


def _same(a, b):
    a, b = (re.sub(r"\s+", " ", x).strip().lower() for x in (a, b))
    return a.startswith(b) or b.startswith(a)


def analysis_verdict(text, names=None):
    """(passed, reasons) from the Analyst's VERDICT line:
    `VERDICT <name>: yes|partly|no; ...; smells like school: yes|no; school pages: N`.
    The rule: every stakeholder satisfied at least in part, and it does not smell like school.
    `names`, when given, are the stakeholders that must each be in the line. No verdict line is not
    a pass: the room does not guess."""
    lines = ANALYSIS_LINE_RE.findall(text or "")
    if not lines:
        return False, ["no VERDICT line"]
    people, school, pages = [], None, None
    for part in lines[-1].strip().strip("`").split(";"):     # the last verdict line is the one that counts
        key, sep, value = part.partition(":")
        if not sep:
            continue
        key, word = key.strip(), (re.match(r"\s*([a-z]+)", value.lower()) or [None, ""])[1]
        if PAGES_RE.search(key):
            pages = (re.search(r"\d+", value) or [None])[0]
        elif SCHOOL_RE.search(key):
            school = word
        elif word in ("yes", "partly", "no"):
            people.append((key, word))
    reasons, passed = [], True
    for name in names or [k for k, _ in people]:
        got = next((w for k, w in people if _same(k, name)), None)
        reasons.append(f"{name}: {got or 'missing'}")
        passed = passed and got in ("yes", "partly")
    if school not in ("yes", "no"):
        reasons.append("smells like school: missing")
        passed = False
    else:
        reasons.append(f"smells like school: {school}" + (f" ({pages} pages)" if pages else ""))
        passed = passed and school == "no"
    return passed and bool(names or people), reasons


def words(text):
    return len((text or "").split())


def _analysis(slug, note):
    """The Analyst reads the script as its partner, its backer and the professionals would, and the
    two cold readers' rules still hold. The loop ends when both partners are satisfied at least in
    part, the book does not smell like school, and both cold readers are won - or when the budget
    of analyses is spent. After the first analysis the cold read comes from the cold read step; after
    each revision both readers read again, so a revision that wins the partners cannot quietly lose
    the readers. A revision here is a cut pass: the writer takes out the pages that teach and may not
    grow the script, because every pass that answered an objection with more words added a lesson.
    As with the cold read, the last analysis is not followed by a revision nobody would read."""
    if not partner_checks(slug):
        _choice(slug, "analysis", "Skipped the analysis: this world names no stakeholders.",
                "Its stakeholders setting is empty.", (review.latest_round(slug) or {}).get("id"))
        _log(slug, "Analysis skipped: this world names no stakeholders.")
        return None
    review.save_settings(slug, scope=0)
    most = max_analyses(slug)
    for n in range(1, most + 1):
        # the first analysis reads the script the cold read step just read; after a cut pass the two
        # cold readers read again in the same round as the Analyst, side by side, not one after another
        _round(slug, "analysis", note if n == 1 else None, only=["analyst"] if n == 1 else None)
        rnd = (review.latest_round(slug) or {}).get("id")
        script = projects.read_artifact(slug, "script.md") or ""
        passed, reasons = analysis_verdict(projects.read_artifact(slug, ANALYSIS) or "", stakeholders(slug))
        starts = issue_starts(script, review.settings(slug).get("issue_pages"))
        won, cold = cold_verdict([(name, projects.read_artifact(slug, name) or "") for name in COLD_READS], starts)
        lost = [r for r in cold if not r.endswith(": won")]
        why = "; ".join(reasons + lost)
        if passed and won:
            _choice(slug, "analysis", f"The analysis passed on read {n}, and both cold readers are won.", why, rnd)
            _log(slug, f"Analysis {n}: passed. {why}")
            return None
        if n == most:
            _choice(slug, "analysis", f"Took the script after {n} analyses, not passed.", why, rnd)
            _log(slug, f"Analysis {n}: not passed ({why}). Taking the script as it is.")
            return None
        _choice(slug, "analysis", f"Analysis {n}: sent the script back to the writer for a cut pass.", why, rnd)
        _log(slug, f"Analysis {n}: not passed ({why}). The writer cuts.")
        budget = words(script)
        revision = ("This revision is a CUT PASS. The Analyst has read the whole script, the pages only, as the book's "
                    f"stakeholders ({', '.join(stakeholders(slug))}) and three professionals would; the "
                    "report is analysis.md. Its \"Does it smell like school\" section numbers every page where a line "
                    "or caption exists to teach. Take each one in turn: cut the line, or replace it with something a "
                    "person does, wants or pays for on the page. A lesson replaced by another lesson is not a fix. "
                    "Then make the report's \"What would change the verdicts\" changes the same way: through what "
                    "happens, never through what someone says about it. "
                    + (f"The cold readers are not all won: {'; '.join(lost)}. Fix those pages too (cold-read.md, "
                       "cold-read-b.md): a first page that loses a reader is a page that explains, and a last page "
                       "nobody wants to turn is not yet a question about a person. " if lost else
                       "Both cold readers are won: keep what won them. ")
                    + f"The script is {budget} words. It comes back no longer than that. Say in notes.md what you cut, "
                    "page by page.")
        _round(slug, "writing", revision)
        after = words(projects.read_artifact(slug, "script.md"))
        grew = after > budget * 1.02
        _choice(slug, "writing", f"Cut pass after analysis {n}: {budget} words to {after}.",
                "It grew past its budget." if grew else "Within its budget.", (review.latest_round(slug) or {}).get("id"))
        if grew:
            _log(slug, f"The cut pass grew the script from {budget} to {after} words.")
    return None


def _layouts(slug, note):
    """The Layout Agent alone, once: no continuity, no fix passes. The quick look."""
    review.save_settings(slug, scope=0)
    _round(slug, "execution", note, only=["layout"])
    return None


def _execution(slug, note):
    """Layouts until the readiness gate passes, or the round budget is spent."""
    review.save_settings(slug, scope=0)
    most = max_execution_rounds(slug)
    for n in range(1, most + 1):
        run = _round(slug, "execution", note if n == 1 else None)
        gate = run.version.meta.get("gate") or {}
        if gate.get("ready"):
            _log(slug, f"Pages: ready after round {n} of layouts.")
            return None
        reasons = "; ".join(gate.get("reasons") or [])[:200]
        if n == most:
            _choice(slug, "execution", f"Took the pages after {n} rounds, not fully ready.",
                    reasons or "The readiness gate still had reasons.", run.version.id)
            _log(slug, f"Pages: not fully ready after {n} rounds - taking them as they are ({reasons}).")
            return None
        _log(slug, f"Pages: round {n} not ready ({reasons}); sending it back for another.")
        review.submit(slug, "send")     # an empty review: every page open, nothing said
    return None


def _final(slug, note):
    st = review.state(slug)
    if not st["open"]:
        raise RuntimeError("there is no finished round to finalize")
    rnd = review.submit(slug, "finalize")
    _choice(slug, "final", "Finalized the book.", "Every page as the last round left it.", rnd)
    _log(slug, f"Finalized as {rnd}.")
    return None


# ---- what the page shows before it begins -----------------------------------------------------

def drafts(slug):
    """The showrunner's drafts/ files, which production starts from when there are any."""
    d = projects.campaign_dir(slug) / projects.DRAFTS
    return sorted(p.name for p in d.glob("*.md")) if d.is_dir() else []


def plan(slug):
    """The chain as it will run: each step, who works in it, on which model, and how long it took last time."""
    roles = {r.id: r for r in load_roles()}
    st = review.settings(slug)
    edit = st.get("draft_mode") == "edit" and bool(drafts(slug))
    out = []
    for step in STEPS:
        if step == "audition" and edit:
            continue                # an edit has no audition (see _audition)
        if step == "drafts" and not edit:
            continue                # only an edit has a draft edit
        if step == "analysis" and not partner_checks(slug):
            continue                # no stakeholders, no analysis
        phase = phases.get(PHASE_OF[step])
        ids = [st["writer"] or "writer_a" if a == phases.WRITER else a for a in phase["agents"]]
        if step == "layouts":
            ids = ["layout"]
        who = [roles[i] for i in ids if i in roles] if step != "final" else []   # finalizing is no round
        est = room.estimates(who)
        does = {"page1": f"Lay out one page only, page {review.proof_page(slug)}, from the script: a proof of the look.",
                "layouts": "One pass of the Layout Agent alone: every page's map and its panels, to look at before the long part.",
                "final": "The book is finalized as the last round left it, and the page packets are ready to download."}.get(step, phase["does"])
        groups = [set(g) for g in phase.get("parallel") or []]
        seconds = 0                     # agents side by side count once, as the longest of them
        for g in groups:
            seconds += max([est.get(i, 0) for i in g] or [0])
        seconds += sum(v for i, v in est.items() if not any(i in g for g in groups))
        out.append({"step": step, "title": TITLES[step], "phase": phase["id"], "does": does,
                    "agents": [{"id": r.id, "title": r.title, "model": r.config(slug).public().get("model"),
                                "parallel": any(r.id in g for g in groups)} for r in who],
                    "seconds": seconds, "stop": step in STOPS, "optional": step == "page1",
                    "note": {"page1": "Only if you ask for a proof first.",
                             "drafts": "An edit stops here: read what changed, then script it - or stop.",
                             "coldread": f"Up to {max_cold_reads(slug)} cold reads, the writer revising between them, until both readers are won.",
                             "analysis": f"Up to {max_analyses(slug)} analyses, a cut pass and a fresh cold read between them, until every stakeholder is satisfied, it does not smell like school and both readers are still won.",
                             "layouts": "Produce stops here. Make the pages goes on.",
                             "execution": f"Up to {max_execution_rounds(slug)} rounds, until the pages pass the readiness check."}.get(step)})
    letterer = roles.get("letterer")
    if letterer:                    # not in the chain: after the art comes back
        out.append({"step": "lettering", "title": "Lettering", "phase": "lettering", "after": True,
                    "does": "You draw the pages from the packets and upload the art. The Letterer checks every "
                            "balloon against the real page, and the room draws the words over the art.",
                    "agents": [{"id": "letterer", "title": letterer.title,
                                "model": letterer.config(slug).public().get("model"), "parallel": False}],
                    "seconds": room.estimates([letterer]).get("letterer", 0), "stop": False, "optional": False,
                    "note": "Runs from the Lettering tab, page by page as the art comes in."})
    return out
