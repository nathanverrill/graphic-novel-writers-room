"""Runs agents one after another in a background thread and records events
so the browser can follow along (see /api/runs/{id}/events).
Every run is an AI round (previous/<slug>-rNN-ai).

A round (start_round) runs the phase the book is in — see phases.py — and then stops for
the showrunner. Execution goes one step further, because its gate is measured rather than
judged: it checks the readiness gate (page count, layout issues, continuity blockers, how
closely locked pages are matched) and reruns only the agents that can fix what's wrong,
up to max_passes times, before handing the pages over for review.

Two things can interrupt that: the showrunner can hold the round between two writers
(hold(), pause/resume) and change settings or leave notes for whoever runs next, and
auto mode (auto_step) can hand a finished round straight back to the room instead of
waiting for a review.

A phase may name groups of agents that run at the same time ("parallel" in the team's phases):
the two writers in the audition, the Plotter and the Character Designer in development.
run_roles() runs such a group in threads and waits for all of them before the next agent
starts; everything else about a round is unchanged.

A round runs where long jobs run (app/jobs.py): in this process, or in the worker. Its events,
whether it is done or paused, and the stop and pause asked for are kept in the jobs file, so
the app follows a round the worker runs the same way (view(), active(), stop(), pause())."""
import json
import threading
import time
import uuid
from dataclasses import replace

from . import agent as agent_mod, draftedit as draftedit_mod, intake as intake_mod
from . import notes as notes_mod
from . import jobs, lettering, phases, projects, review, usage
from .agents import load_roles

MEASURED = "execution"      # the one phase whose gate the room can check for itself


class Run:
    def __init__(self, slug, roles, note, plan=None, mode=None):
        self.id = uuid.uuid4().hex[:12]
        self.slug = slug
        self.roles = roles
        self.mode = mode          # intake: which kind of round this is
        self.awaiting = False     # a runner stopped for the showrunner (intake passes 1-3)
        self.run_status = None    # a runner's own word for how the round ended (see intake.py)
        self.note = note
        self.plan = plan            # set for a phase's round: {"kind": phase id, "max_passes", "all", "parallel"}
        self.groups = [set(g) for g in (plan or {}).get("parallel") or []]
        self.events = []
        self._done = False
        self._paused = False
        self.last_done = None       # the writer who handed off last, for the pause banner
        self.cond = threading.Condition()
        self.estimate = estimates(roles)
        self.version = projects.Version(
            slug, desk=projects.desk_for(plan["kind"]) if plan else projects.PROD,
            run_id=self.id, note=note, roles=[r.id for r in roles],
            configs={r.id: r.config(slug).public() for r in (plan["all"] if plan else roles)},
            writing_round=plan and plan["kind"],
        )
        jobs.db("INSERT INTO runs (id, slug, version, kind, created) VALUES (?, ?, ?, ?, ?)",
                (self.id, slug, self.version.id, plan and plan["kind"], time.time()))

    # done, paused, and the stop and pause asked for: in the jobs file, for the app to read and set
    @property
    def done(self):
        return self._done

    @done.setter
    def done(self, value):
        self._done = bool(value)
        jobs.db("UPDATE runs SET done = ? WHERE id = ?", (int(self._done), self.id))

    @property
    def paused(self):
        return self._paused

    @paused.setter
    def paused(self, value):
        self._paused = bool(value)
        jobs.db("UPDATE runs SET paused = ? WHERE id = ?", (int(self._paused), self.id))

    @property
    def stop_requested(self):
        return bool(jobs.flag(("run", self.id, "stop")))

    @stop_requested.setter
    def stop_requested(self, value):
        jobs.set_flag(("run", self.id, "stop"), bool(value))
        with self.cond:
            self.cond.notify_all()

    @property
    def pause_requested(self):
        return bool(jobs.flag(("run", self.id, "pause")))

    @pause_requested.setter
    def pause_requested(self, value):
        jobs.set_flag(("run", self.id, "pause"), bool(value))
        with self.cond:
            self.cond.notify_all()

    def emit(self, type, **data):
        with self.cond:
            event = {"i": len(self.events), "type": type, "t": time.time(), **data}
            self.events.append(event)
            self.version.log_event(event)
            jobs.db("INSERT OR REPLACE INTO run_events VALUES (?, ?, ?)",
                    (self.id, event["i"], json.dumps(event, default=str)))
            self.cond.notify_all()

    def wait(self, after, timeout=15):
        """Block until there are events past `after` (or the run ends)."""
        with self.cond:
            self.cond.wait_for(lambda: len(self.events) > after or self.done, timeout)
            return self.events[after:], self.done

    def hold(self, note, next_role):
        """Between two agents: if the showrunner asked to pause, wait here until they resume.

        Nothing is torn down — the round keeps its version and its place in the order. Every
        agent's settings are read from agent.json when it starts, so a model or temperature
        changed while paused applies to whoever runs next; notes jotted while paused are
        handed to them as well. Returns the note the rest of the round should carry."""
        with self.cond:
            if not self.pause_requested or self.stop_requested:
                return note
            self.paused = True
            before = {r.id: r.config(self.slug).public() for r in (self.plan["all"] if self.plan else self.roles)}
            self.emit("paused", next=next_role.id, title=next_role.title,
                      after=self.last_done and self.last_done.id, after_title=self.last_done and self.last_done.title)
            while not self.cond.wait_for(lambda: not self.pause_requested or self.stop_requested, 1):
                pass                # resume and stop may come from another process: look each second
            self.paused = False
        if self.stop_requested:
            raise agent_mod.Stopped()
        roles = self.plan["all"] if self.plan else self.roles
        after = {r.id: r.config(self.slug).public() for r in roles}
        changed = {r: {k: v for k, v in after[r].items() if before.get(r, {}).get(k) != v}
                   for r in after if after[r] != before.get(r)}
        self.version.update(configs=after)
        jotted = notes_mod.take(self.slug, self.version.id)
        if jotted:                 # keep the notes taken at the start of the round as well
            path = self.version.path("showrunner-notes.md")
            had = path.read_text() if path.exists() else ""
            self.version.write_file("showrunner-notes.md", "\n\n".join(filter(None, [had, jotted])))
        self.emit("resumed", changed=changed, notes=bool(jotted))
        return "\n\n".join(p for p in (note, jotted) if p)

    def steps(self, roles):
        """The roles as they run: one at a time, or a group of them side by side."""
        out, i = [], 0
        while i < len(roles):
            group = next((g for g in self.groups if roles[i].id in g), None)
            if group:
                batch = [r for r in roles[i:] if r.id in group]
                rest = [r for r in roles[i:] if r.id not in group]
                if len(batch) > 1:
                    out.append(batch)
                    roles = roles[:i] + batch + rest
                    i += len(batch)
                    continue
            out.append([roles[i]])
            i += 1
        return out

    def run_roles(self, roles, note, pass_n=1):
        for batch in self.steps(list(roles)):
            note = self.hold(note, batch[0])
            if len(batch) == 1:
                self.run_role(batch[0], note, pass_n)
                continue
            self.emit("parallel", roles=[r.id for r in batch], titles=[r.title for r in batch])
            errors = []
            def one(role):
                try:
                    self.run_role(role, note, pass_n)
                except BaseException as e:       # noqa: BLE001 - carried back to the round's thread
                    errors.append(e)
            threads = [threading.Thread(target=one, args=(r,), daemon=True) for r in batch]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
            if errors:
                raise errors[0]

    def run_role(self, role, note, pass_n=1):
        role = self.reload(role)
        emit = lambda type, _id=role.id, **d: self.emit(type, role=_id, **d)
        started = time.time()
        emit("role_start", title=role.title, pass_n=pass_n, estimate=self.estimate.get(role.id))
        if role.pipeline == "intake":
            a = intake_mod.Intake(role, self.version, emit, lambda: self.stop_requested, self.mode)
        elif role.pipeline == "draftedit":
            a = draftedit_mod.DraftEdit(role, self.version, emit, lambda: self.stop_requested)
        else:
            a = agent_mod.Agent(role, self.version, emit, lambda: self.stop_requested)
        try:
            done_note = a.run(note)
        finally:
            emit("role_cost", **a.log.totals)
        if role.id in ("letterer", "presscheck"):
            source = "lettering.md" if role.id == "letterer" else "presscheck.md"
            moved = lettering.apply_moves(self.slug, projects.read_artifact(self.slug, source),
                                          locked=set(review.kept(self.slug)))
            if moved:
                emit("message", text=f"Moved {len(moved)} balloon{'s' if len(moved) > 1 else ''} as {role.title} asked.")
        emit("role_done", note=done_note, seconds=round(time.time() - started))
        self.awaiting = self.awaiting or getattr(a, "awaiting", False)
        self.run_status = getattr(a, "run_status", None) or self.run_status
        self.last_done = role

    def reload(self, role):
        """The role as it is on disk now — settings can have changed while the round was paused.
        What the phase has it write (an audition file, say) stays as the phase set it."""
        fresh = {r.id: r for r in load_roles()}.get(role.id, role)
        return replace(fresh, outputs=role.outputs)

    def fix_roles(self, g):
        """Who reruns: only agents of this phase. A blocker that belongs to an earlier phase is
        the showrunner's call, so with nobody here to fix it the passes stop."""
        fixers = {r.id for r in self.plan["all"] if r.id in g["fix"]}
        return [r for r in self.plan["all"] if r.id in fixers or (fixers and r.id == "continuity")]

    def writing_round(self):
        titles = {r.id: r.title for r in self.plan["all"]}
        g = review.gate(self.slug, titles)
        passes = 0
        while not g["ready"] and passes < self.plan["max_passes"]:
            fixers = self.fix_roles(g)
            if not fixers:
                self.emit("warn", text="What's wrong isn't this phase's to fix — it is yours to send back.")
                break
            passes += 1
            self.emit("gate", ready=False, pass_n=passes, reasons=g["reasons"], fix=g["fix"],
                      roles=[r.id for r in fixers])
            note = "\n\n".join(filter(None, [
                self.note,
                f"# Revision pass {passes} of {self.plan['max_passes']} — the round isn't ready yet",
                "Fix only these problems, and touch nothing else:\n- " + "\n- ".join(g["reasons"]),
                "\n\n".join(g["notes"][:40]),
            ]))
            self.run_roles(fixers, note, passes + 1)
            g = review.gate(self.slug, titles)
        summary = {k: g[k] for k in ("ready", "reasons", "blockers", "layout_issues", "pages", "dialed_in")}
        self.version.update(gate=summary, passes=passes)
        self.emit("gate", pass_n=passes, final=True, **{k: g[k] for k in ("ready", "reasons", "fix", "dialed_in")})
        if not g["ready"]:
            self.emit("warn", text=f"Not fully ready after {passes} revision passes — handing it to you anyway.")

    def work(self):
        measured = bool(self.plan) and self.plan["kind"] == MEASURED
        times = self.estimate
        self.emit("run_start", roles=[r.id for r in self.roles], version=self.version.id,
                  writing_round=self.plan and self.plan["kind"],
                  max_passes=self.plan["max_passes"] if measured else 0,
                  estimates=times, pass_seconds=sum(times.values()) if measured else 0)
        status = "error"
        try:
            self.run_roles(self.roles, self.note)
            if measured:
                self.writing_round()
            pages = review.export_pages(self.slug, self.version)
            self.version.update(pages=pages)
            if measured:
                self.emit("round_ready", version=self.version.id, pages=pages)
            status = self.run_status or "done"
            self.emit("run_done", version=self.version.id, awaiting=self.awaiting)
        except agent_mod.Stopped:
            status = "stopped"
            self.emit("run_stopped", version=self.version.id)
        except Exception as e:
            self.emit("error", text=f"{type(e).__name__}: {e}")
        finally:
            self.version.update(status=status, finished=projects.now())
            self.emit("run_cost", **self.version.meta["usage"]["total"])
            with self.cond:
                self.done = True
                self.cond.notify_all()
        jobs.set_flag(("run", self.id, "stop"), None)
        jobs.set_flag(("run", self.id, "pause"), None)
        if status == "done" and measured:
            threading.Thread(target=auto_step, args=(self.slug, self), daemon=True).start()


RUNS = {}
DEFAULT_ROLE_SECONDS = 120


def auto_step(slug, run):
    """Auto mode, in execution only: when a round ends, go again without waiting for a review.

    The round that just finished is handed back with nothing said about any page — every page
    open, no notes — which is what an empty review means, and the next round starts from it.
    The loop stops when the gate comes back ready, when the round budget is spent, or when
    the showrunner sets Auto rounds to 0; then the book is finalized. Nothing else changes:
    each writer still runs on its own model and settings."""
    left = int(review.settings(slug).get("auto_rounds") or 0)
    if left <= 0:
        return
    ready = bool((run.version.meta.get("gate") or {}).get("ready"))
    review.save_settings(slug, auto_rounds=max(0, left - 1))
    try:
        if ready or left <= 1:
            review.submit(slug, "finalize")
            review.save_settings(slug, auto_rounds=0)
            return
        review.submit(slug, "send")
        start_round(slug)
    except (ValueError, RuntimeError):
        review.save_settings(slug, auto_rounds=0)     # something is wrong: stop rather than spin


def estimates(roles):
    """{role: seconds} — the median of the role's past runs, with its current model if it has any."""
    past = usage.role_seconds()
    out = {}
    for r in roles:
        model = r.config().model
        runs = past.get((r.id, model)) or [s for (role, _), v in past.items() if role == r.id for s in v]
        out[r.id] = round(sorted(runs)[len(runs) // 2]) if runs else DEFAULT_ROLE_SECONDS
    return out


def active_run(slug):
    """The Run object at work on the book, in this process (where rounds run); else None."""
    for run in RUNS.values():
        if run.slug == slug and not run.done:
            return run
    return None


# ---- following a round from any process (the app, while the worker runs it) ----------------------

class View:
    """What the app knows of a round: from the jobs file, wherever the round runs."""
    def __init__(self, row):
        self.id, self.slug, self.version, self.kind, done, paused = row
        self.done, self.paused = bool(done), bool(paused)

    def events(self, after=0):
        return [json.loads(e) for (e,) in jobs.db(
            "SELECT event FROM run_events WHERE run = ? AND i >= ? ORDER BY i", (self.id, after), many=True)]

    def wait(self, after, timeout=15):
        """Events past `after`, waiting up to `timeout` for some (or for the round to end)."""
        end = time.time() + timeout
        while True:
            events = self.events(after)
            fresh = view(self.id)
            done = bool(fresh and fresh.done) or not jobs.alive(("run", self.id))
            if events or done or time.time() >= end:
                return events, done
            time.sleep(0.3)


def view(run_id):
    row = jobs.db("SELECT id, slug, version, kind, done, paused FROM runs WHERE id = ?", (run_id,), one=True)
    return View(row) if row else None


def active(slug):
    """The round at work on the book, as a View, or None. A round whose process is gone is not."""
    for row in jobs.db("SELECT id, slug, version, kind, done, paused FROM runs WHERE slug = ? AND done = 0 "
                       "ORDER BY created DESC", (slug,), many=True):
        if jobs.alive(("run", row[0])):
            return View(row)
    return None


def stop(run_id):
    jobs.set_flag(("run", run_id, "stop"))
    run = RUNS.get(run_id)
    if run:                         # here: wake it now rather than at its next look
        with run.cond:
            run.cond.notify_all()


def pause(run_id, on=True):
    jobs.set_flag(("run", run_id, "pause"), on or None)
    run = RUNS.get(run_id)
    if run:
        with run.cond:
            run.cond.notify_all()


def close_stale():
    """Where rounds run, at startup: none can still be running."""
    return jobs.db("UPDATE runs SET done = 1 WHERE done = 0")


def _begin(run):
    RUNS[run.id] = run
    jobs.spawn(("run", run.id), run.work)
    return run


@jobs.in_worker
def begin_round(slug, note=None, mode=None, phase_id=None, only=None):
    """start_round, for the app: where the round runs it starts there; the app gets its ids."""
    run = start_round(slug, note, mode, phase_id, only)
    return {"run_id": run.id, "version": run.version.id, "kind": run.plan["kind"]}


@jobs.in_worker
def begin(slug, role_ids, note=None):
    run = start(slug, role_ids, note)
    return {"run_id": run.id, "version": run.version.id}


def _check_configs(roles):
    for r in roles:  # fail before starting if an agent.json is broken
        try:
            r.config()
        except (ValueError, TypeError) as e:
            raise ValueError(f"{r.id}/{e}") from None


def magic_chapter_of(slug, n):
    """", chapter 3's page 1" for book page n, when the chapters are known."""
    from . import magic
    for c in magic.chapter_pages(slug):
        if c["first"] <= n < c["first"] + c["pages"]:
            return f" (chapter {c['chapter']}, its page {n - c['first'] + 1})"
    return ""


def start_round(slug, note=None, mode=None, phase_id=None, only=None):
    """Run the phase the book is in - or the one named. It stops for the showrunner when the
    phase's agents are done. `only` names a subset of the phase's agents to run, with no fix
    passes: production's layouts stop runs the Layout Agent alone this way."""
    if active_run(slug):
        raise RuntimeError("the room is already working on this project")
    st = review.settings(slug)
    phase = phases.get(phase_id) if phase_id else phases.current(slug)
    roles = phases.roles(slug, phase)
    if only:
        roles = [r for r in roles if r.id in only]
        if not roles:
            raise ValueError(f"none of {', '.join(only)} run in {phase['title'].lower()}")
    _check_configs(roles)
    parts = [f"The room is in {phase['title'].lower()}: {phase['does']}", phases.note(slug, phase)]
    if st["pages"]:
        parts.append(f"The book is exactly {st['pages']} pages: pages 1-{st['pages']}, no more, no fewer.")
    if st["scope"] and phase["id"] == "execution":
        n = review.proof_page(slug)
        where = magic_chapter_of(slug, n)
        parts.append(f"THIS PASS IS A PROOF: lay out and letter page {n}{where} only, from the script as it "
                     f"stands, and no other page. The showrunner will judge the book's look on this page "
                     f"before the rest is made. layouts.md holds only page {n}, numbered {n}.")
    last = review.latest_round(slug)
    if last and last.get("kind") == "human":
        parts += ["Work from the showrunner's review below. Change only what it asks for; "
                  "locked pages are restored automatically if you touch them.",
                  projects.read_artifact(slug, "review.md") or ""]
    if note:
        parts.append(f"Showrunner's note for this round: {note}")
    jotted = notes_mod.take(slug, "pending")   # the round id isn't known until the Run is made
    if jotted:
        parts.append(jotted)
    plan = {"kind": phase["id"], "max_passes": 0 if only else int(st["max_passes"]), "all": roles,
            "parallel": phase.get("parallel") or []}
    run = Run(slug, roles, "\n\n".join(p for p in parts if p), plan, mode)
    if jotted:
        notes_mod.mark_used(slug, [n["id"] for n in notes_mod._all(slug) if n["used_in"] == "pending"], run.version.id)
        run.version.write_file("showrunner-notes.md", jotted)
    return _begin(run)


def start(slug, role_ids, note=None):
    """Run just these agents, outside the phases — for trying one thing."""
    if active_run(slug):
        raise RuntimeError("the room is already working on this project")
    by_id = {r.id: r for r in load_roles()}
    unknown = [r for r in role_ids if r not in by_id]
    if unknown:
        raise KeyError(", ".join(unknown))
    roles = [by_id[r] for r in role_ids]
    _check_configs(roles)
    run = Run(slug, roles, note)
    return _begin(run)
