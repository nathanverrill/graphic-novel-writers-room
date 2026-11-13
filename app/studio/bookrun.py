"""Run: the whole book, under a budget."""
import concurrent.futures
import threading
import time
from .. import llm, magic, openitems, phases, projects, render, review, riff, room, usage
from ..agents import load_roles
from . import core, create, shelf

# ---- run: the whole book, under a budget --------------------------------------------------------

STEPS = [("intake", "Reading your material"), ("development", "Planning the book"),
         ("audition", "Two writers try the opening"), ("preview", "Drawing a preview page"),
         ("writing", "Writing the script"), ("coldread", "Test readers read it"),
         ("analysis", "Checking it works"), ("execution", "Laying out the pages"),
         ("drawing", "Drawing the pages")]
TITLES = dict(STEPS)


def run_state(slug):
    st = core._load(slug, "run.json", {"status": "idle"})
    if st.get("status") == "running" and not (core._threads.get(slug) and core._threads[slug].is_alive()):
        st.update(status="stopped", error="The app restarted during the run. Run again to go on.")
        core._save(slug, "run.json", st)
    st["spent"] = round(_spent_since(slug, st.get("started_iso")), 2) if st.get("started_iso") else 0
    now = time.time()
    total = sum(s["est"] for s in st.get("steps", []))
    done = 0
    for s in st.get("steps", []):
        if s.get("end"):
            done += s["est"]
        elif s.get("start"):
            done += min(now - s["start"], s["est"] * 0.95)
    st["progress"] = round(done / total, 3) if total else 0
    st["eta"] = round(max(0, total - done)) if st.get("status") == "running" else 0
    return st


def _set(slug, **changes):
    with core._lock:
        st = core._load(slug, "run.json", {})
        st.update(changes)
        core._save(slug, "run.json", st)
        return st


def _step(slug, sid, **changes):
    with core._lock:
        st = core._load(slug, "run.json", {})
        for s in st.get("steps", []):
            if s["id"] == sid:
                s.update(changes)
        if changes.get("start"):
            st["step"] = sid
        core._save(slug, "run.json", st)


def _spent_since(slug, iso):
    return sum(r["cost_usd"] for r in usage.read_ledger(slug)
               if isinstance(r.get("cost_usd"), (int, float)) and (r.get("time") or "") >= iso)


def _estimates(slug, steps):
    roles = {r.id: r for r in load_roles()}
    plan = {p["step"]: p["seconds"] for p in magic.plan(slug)}
    intake_s = room.estimates([roles["script_coordinator"]]).get("script_coordinator", 600) if "script_coordinator" in roles else 600
    pages = review.settings(slug).get("pages") or len(render.book(slug)) or 24
    est = {"intake": intake_s * 3, "development": plan.get("development", 600),
           "audition": plan.get("audition", 600), "preview": plan.get("page1", 300) + 180,
           "writing": plan.get("writing", 600), "coldread": plan.get("coldread", 400) * 1.5,
           "analysis": plan.get("analysis", 0) * 1.5, "execution": plan.get("execution", 600),
           "drawing": -(-pages // core.DRAW_WORKERS) * 150}
    return [{"id": s, "title": TITLES[s], "est": max(30, int(est[s]))} for s in steps]


def where(slug):
    """Where a run picks up: the steps still to do."""
    approved = review.settings(slug).get("approved")
    m = magic.state(slug)
    if not approved:
        return [s for s, _ in STEPS]
    if m["status"] == "done":
        return ["drawing"]
    step = m["step"] if m["status"] in ("failed", "stopped") and m.get("step") else "development"
    order = ["development", "audition", "preview", "writing", "coldread", "analysis", "execution", "drawing"]
    step = {"page1": "preview", "drafts": "development", "layouts": "execution", "final": "execution"}.get(step, step)
    if step not in order:
        step = "development"
    return order[order.index(step):]


def start_run(slug, budget, fresh=False):
    if budget is None or budget <= 0:
        raise ValueError("set a budget above $0")
    if shelf.running(slug):
        raise RuntimeError("this book is already being worked on")
    riff._key(slug)
    steps = where(slug)
    if fresh and "intake" not in steps:
        steps = ["development", "audition", "preview", "writing", "coldread", "analysis", "execution", "drawing"]
    core._stops.discard(slug)
    core._save(slug, "run.json", {"status": "running", "budget": float(budget), "started": time.time(),
                             "started_iso": time.strftime("%Y-%m-%dT%H:%M:%S"), "finished": None,
                             "error": None, "step": steps[0], "steps": _estimates(slug, steps),
                             "preview": None, "log": []})
    t = threading.Thread(target=_run, args=(slug, steps), daemon=True)
    core._threads[slug] = t
    t.start()
    threading.Thread(target=_watch, args=(slug,), daemon=True).start()
    return run_state(slug)


def stop_run(slug, why="Stopped. Everything finished so far is kept."):
    core._stops.add(slug)
    _set(slug, stopping=why)
    if magic.state(slug)["active"]:
        magic.stop(slug)
    run = room.active_run(slug)
    if run:
        run.stop_requested = True
        with run.cond:
            run.cond.notify_all()
    return run_state(slug)


def _log(slug, text):
    with core._lock:
        st = core._load(slug, "run.json", {})
        st.setdefault("log", []).append({"t": time.time(), "text": text})
        core._save(slug, "run.json", st)


class Stopped(Exception):
    pass


def _check(slug):
    if slug in core._stops:
        raise Stopped()


def _watch(slug):
    """The budget: stop before the next piece of work would go over it."""
    while core._threads.get(slug) and core._threads[slug].is_alive():
        st = run_state(slug)
        margin = core.COST_PAGE * core.DRAW_WORKERS if st.get("step") == "drawing" else 1.0
        if st["spent"] + margin >= st["budget"] and slug not in core._stops:
            stop_run(slug, f"Stopped at ${st['spent']:.2f} of the ${st['budget']:.2f} budget. Everything finished so far is kept.")
        time.sleep(5)


def _run(slug, steps):
    try:
        for sid in steps:
            _check(slug)
            _step(slug, sid, start=time.time())
            {"intake": _intake, "development": _magic_to_page1, "audition": _audition, "preview": _preview,
             "writing": _magic_to_final, "coldread": _noop, "analysis": _noop, "execution": _noop,
             "drawing": _draw}[sid](slug, steps)
            _step(slug, sid, end=time.time())
        _set(slug, status="done", finished=time.time())
        _log(slug, "Done.")
    except Stopped:
        st = core._load(slug, "run.json", {})
        _set(slug, status="stopped", finished=time.time(), error=st.get("stopping"))
    except Exception as e:      # noqa: BLE001 - the run must say what failed and end
        _set(slug, status="failed", finished=time.time(), error=f"{type(e).__name__}: {e}"[:400])


def _noop(slug, steps):
    pass


def _wait_round(slug, run):
    with run.cond:
        run.cond.wait_for(lambda: run.done)
    status = run.version.meta.get("status")
    if status == "stopped" or slug in core._stops:
        raise Stopped()
    if status not in ("done", "awaiting_showrunner_decisions", "ready_for_review"):
        raise RuntimeError(f"intake round {run.version.id} ended with status {status!r}")


def _intake(slug, steps):
    """Intake until pre-production is ready, taking the room's suggested answer to every open
    item, then approve it. Every answer goes to rules/decisions.md as if typed on the desk."""
    if not projects.read_artifact(slug, "story.md", desk=projects.PRE):
        if not any(f["kind"] in ("material", "rule") for f in create.files(slug)):
            raise ValueError("there is no material yet: save something in Create first")
    for _ in range(core.MAX_INTAKE_ROUNDS):
        _check(slug)
        answered = 0
        for item in openitems.state(slug)["items"]:
            if item.get("answer") or item.get("status") == openitems.DEFERRED:
                continue
            opts = item.get("options") or []
            opt = next((o for o in opts if o.get("id") == item.get("suggested")), None) or (opts[0] if opts else None)
            if opt:
                openitems.answer(slug, item["n"], opt["text"].split(" (suggested", 1)[0].strip())
            else:
                openitems.note_on(slug, item["n"], "defer", "no options offered; left for development")
            answered += 1
        if answered:
            _log(slug, f"Took the suggested answer to {answered} open question{'s' if answered > 1 else ''}.")
            time.sleep(2)       # rounds are stamped to the second: answers must be older than the round
        ready = phases.readiness(slug)
        if ready["ready"]:
            break
        phases.go_to(slug, "intake")
        _wait_round(slug, room.start_round(slug))
    else:
        ready = phases.readiness(slug)
    if not ready["ready"]:
        raise RuntimeError(f"pre-production is not ready after {core.MAX_INTAKE_ROUNDS} rounds: {ready['why']}")
    phases.approve_preproduction(slug, phases.CONFIRM_WORD)
    _log(slug, "The plan is settled.")


def _wait_magic(slug, *ok):
    while magic.state(slug)["active"]:
        if slug in core._stops:
            magic.stop(slug)
        time.sleep(3)
        st = magic.state(slug)
        cur = {"page1": "preview", "layouts": "execution", "final": "execution"}.get(st.get("step"), st.get("step"))
        for sid in ("development", "audition", "writing", "coldread", "analysis", "execution"):
            if sid == cur:
                _mark_through(slug, sid)
    st = magic.state(slug)
    if st["status"] == "stopped" or slug in core._stops:
        raise Stopped()
    if st["status"] not in ok:
        raise RuntimeError(st.get("error") or f"production ended as {st['status']}")


def _mark_through(slug, sid):
    """The chain moved on to sid: every step before it is done, sid has started."""
    with core._lock:
        st = core._load(slug, "run.json", {})
        ids = [s["id"] for s in st.get("steps", [])]
        if sid not in ids:
            return
        for s in st["steps"][:ids.index(sid)]:
            s.setdefault("start", time.time())
            s.setdefault("end", time.time())
        cur = st["steps"][ids.index(sid)]
        cur.setdefault("start", time.time())
        st["step"] = sid
        core._save(slug, "run.json", st)


def _magic_to_page1(slug, steps):
    magic.start(slug, "development", until="page1")
    _wait_magic(slug, "page1")


def _audition(slug, steps):
    """Only when a run picks up at the audition: development already ran with it."""
    st = magic.state(slug)
    if steps[0] == "audition" and st["status"] in ("failed", "stopped"):
        magic.start(slug, "audition", until="page1")
        _wait_magic(slug, "page1")


def _preview(slug, steps):
    """One finished page, as early as there is a layout for it."""
    if magic.state(slug).get("status") == "failed" and magic.state(slug).get("step") == "page1":
        magic.start(slug, "page1", until="page1")
        _wait_magic(slug, "page1")
    if any(s["page"] == core.PREVIEW_PAGE for s in render.book(slug)):
        _draw_pages(slug, [core.PREVIEW_PAGE], redo=True)
        _set(slug, preview=core.PREVIEW_PAGE)


def _magic_to_final(slug, steps):
    st = magic.state(slug)
    step = "writing"
    if steps and steps[0] in ("coldread", "analysis", "execution") and st["status"] in ("failed", "stopped"):
        step = st["step"] if st["step"] in magic.STEPS else steps[0]
    magic.start(slug, step, until="final")
    _wait_magic(slug, "done")


def _layouts_time(slug):
    p = projects.project_dir(slug) / "layouts.md"
    return p.stat().st_mtime if p.is_file() else 0


def _draw(slug, steps):
    if "writing" not in steps and "execution" in steps:
        _magic_to_final(slug, ["execution"])
    laid = _layouts_time(slug)
    todo = [s["page"] for s in render.book(slug)
            if not shelf._art(slug, "art", s["page"]).is_file() or shelf._art(slug, "art", s["page"]).stat().st_mtime < laid]
    if not todo:
        _log(slug, "Every page is already drawn.")
        return
    _draw_pages(slug, todo, redo=True)


def _draw_pages(slug, pages, redo=False):
    key = render.api_key(slug)
    if not key:
        raise ValueError(llm.NO_KEY)
    specs = {s["page"]: s for s in render.book(slug)}
    from .. import prompts
    ctx = {**prompts.context(slug), "slug": slug, "lettering": "layer"}
    todo = [specs[n] for n in sorted(pages) if n in specs]
    render._update(slug, core.TAG, state="running", total=len(todo), started=time.time(), finished=None)
    render._threads[(slug, core.TAG)] = threading.current_thread()

    from .. import proof
    closed = proof.closed(slug)

    def one(spec):
        if slug in core._stops or spec["page"] in closed:      # a drawn page is redrawn only while it is being edited
            return
        render.page(slug, core.TAG, spec, ctx, key)
        try:
            render.letter_pages(slug, core.TAG, [spec["page"]])
        except Exception:       # noqa: BLE001 - an unlettered page still shows its art
            pass
    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=core.DRAW_WORKERS) as pool:
            list(pool.map(one, todo))
    finally:
        render._update(slug, core.TAG, state="done", finished=time.time())
        render._threads.pop((slug, core.TAG), None)
    _check(slug)


