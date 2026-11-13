"""The worker: runs the room's long jobs, apart from the web app.

    JOBS=queue python -m app.worker

The web app (JOBS=queue) puts each start on the jobs file's calls table (app/jobs.py); this
takes them in order, runs each in a thread of its own (a start returns quickly and leaves its
work running here), and writes back the result or the error. Rounds, drawing, lettering,
locks and whole-book runs then run here, and the app reads their state from the same file.

On start, whatever the file says was running here is closed: no job outlives its process.
On SIGTERM it takes no more calls and waits for the jobs at work to finish, up to GRACE
seconds (compose gives it stop_grace_period a little longer), so restarting the app for a code
change never cuts a page off, and restarting the worker cuts one off only after GRACE.
"""
import os
import signal
import threading
import time

from . import jobs

GRACE = int(os.environ.get("WORKER_GRACE") or 140)
_stopping = threading.Event()


def startup():
    """What the app did at start when jobs ran in it: close what can't still be running."""
    from . import magic, main, projects, room, studio  # noqa: F401 - registers every job and table
    closed = room.close_stale()
    if closed:
        print(f"worker: {closed} round(s) were open when jobs last stopped; closed", flush=True)
    for slug in projects.list_projects():
        for rid in projects.close_stale_rounds(slug):
            print(f"{slug}: round {rid} was running when jobs last stopped; marked interrupted", flush=True)
        if magic.close_stale(slug):
            print(f"{slug}: production was running when jobs last stopped; marked failed, resumable", flush=True)
    for job in jobs.close_interrupted():
        print(f"{job}: was running when jobs last stopped; marked failed", flush=True)


def busy():
    return [k for k, t in list(jobs._mine.items()) if t.is_alive()]


def loop(poll=0.2):
    last_sweep = 0
    while not _stopping.is_set():
        if time.time() - last_sweep > 600:
            jobs.forget_old_calls()
            last_sweep = time.time()
        taken = jobs.take_call()
        if not taken:
            _stopping.wait(poll)
            continue
        cid, name, payload = taken
        print(f"worker: {name}", flush=True)
        threading.Thread(target=jobs.run_call, args=(cid, name, payload), daemon=True,
                         name=f"call-{cid}").start()


def drain():
    end = time.time() + GRACE
    while busy() and time.time() < end:
        print(f"worker: waiting for {len(busy())} job(s) to finish", flush=True)
        time.sleep(5)
    left = busy()
    if left:
        print(f"worker: stopping with {len(left)} job(s) cut off: {', '.join(left)[:300]}", flush=True)


def main():
    jobs.ROLE = "worker"
    if jobs.MODE != "queue":
        print("worker: JOBS is not 'queue', so the app runs its own jobs; nothing to do here", flush=True)
    signal.signal(signal.SIGTERM, lambda *_: _stopping.set())
    signal.signal(signal.SIGINT, lambda *_: _stopping.set())
    startup()
    print(f"worker: ready ({jobs.OWNER}), {len(jobs.REGISTRY)} kinds of start", flush=True)
    loop()
    drain()


if __name__ == "__main__":
    main()
