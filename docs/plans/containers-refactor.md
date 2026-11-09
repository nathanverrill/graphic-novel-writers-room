# Plan: containers and best practices

Status (2026-11-09, branch `containers-refactor`, not pushed, nothing on the VM):

| Step | State |
|---|---|
| 1 Safe builds | done |
| 2 Config | done |
| 3 Secrets | code done (`NAME_FILE`, `SECRETS_PATH`); Secret Manager and key rotation not done |
| 4 Image deploys | CI pushes to GitHub's registry (ghcr.io) on main; `gcp-vm/release.sh` in writers-room-deploy, never run against the VM |
| 5 Worker | job records persist across restarts; jobs still run in the app process |
| 6 Tests + CI | done; `test_production` and `test_prompts` were failing before and are marked known |
| 7 Split files | not started |
| 8 Shared code | done as one canonical copy + drift test (Cloud Run `--source` needs a copy per tool) |
| 9 Data apart | data folders settable by env; nothing moved |
| 10 Logs | not started |
| No cloud in the app | done 2026-11-09: deploy scripts, VM docs and backups moved to the `writers-room-deploy` repo; sprint tools on S3 (boto3) instead of Google's library; tool links from `TOOL_URLS` |

Written 2026-11-09 from the repo on branch `art-evals`.
No step here touches the VM until the go-ahead, and each VM step starts with a backup
(`gcp-vm/operations-notes.md` §6 in writers-room-deploy).

## Where things stand

The room already runs in containers: `app`, `seaweedfs`, `opensearch`, `sheets`, `art`, and
`mock` in `docker-compose.yml`; `caddy` and `filebrowser` added by `deploy/gcp/caddy.yml`;
extra copies through `docker-compose.instance.yml`. Eight sprint tools (riff, spine, nemesis,
canon, forge, station, easel, persona) each have their own Dockerfile and deploy to Cloud Run.

What hurts, in order of cost:

| # | Problem | Where | Effect |
|---|---|---|---|
| 1 | Deploys are `docker cp` of single files + restart | ops notes §1 | VM code drifts from git (4277ad0 / 356ce85 were this); no clean rollback |
| 2 | Job state is in memory (`_lock_jobs`, `_fix_jobs`, `final_state`), jobs run as threads in the web process | `app/studio.py:265`, `app/main.py:36` | A restart loses every running job and its status; you can't restart while someone works |
| 3 | `.dockerignore` misses `campaigns/`, `backups/`, `instances/`, `art/data/`, `sheets/characters/`, `*/data/` | `.dockerignore` | `COPY . .` sends about 5 GB to the build, and `backups/` holds pasted API keys, which end up inside the image |
| 4 | Secrets are plain files (`secrets/keys.json`, `bob-login.txt`, `keys.from-proof-worktree.json`) mounted into 3 containers | compose | Keys copy around with folders; no rotation |
| 5 | Unpinned deps (`fastapi>=0.110`...), no lock file, base image by tag | `requirements.txt`, `Dockerfile` | Two builds a week apart can differ |
| 6 | Root user except in the GCP overlay | `Dockerfile` | Local and VM behave differently (file owners) |
| 7 | Config from 3 places (compose defaults, `.env`, code defaults); a stale `.env` line beat the compose default | ops notes §5 | Search broken on the VM with no startup error |
| 8 | No healthcheck or restart policy on `app`, `sheets`, `art` | compose | A crashed app stays down |
| 9 | `store.py` copied 8 times (same md5); `art` copies `sheets/sheets.py` into its image | sprint tools, `art/Dockerfile` | A fix has to be made 8 times |
| 10 | `app/main.py` is 1,961 lines with 177 routes; `studio.py` 1,636 | `app/` | Hard to review, every change touches the same file |
| 11 | Tests are plain scripts, no CI | `tests/` | Nothing runs before a deploy |
| 12 | Generated output (renders, `previous/`) lives in the git checkout; `.git` is 1.2 GB, `campaigns/` 5.3 GB | repo | Slow clones, and code deploys and book data share one folder |

## Target shape

```
            caddy (TLS, auth)
               │
   ┌───────────┼──────────────┬───────────┐
  app (web)  sheets          art       filebrowser
   │  enqueue
  worker ──── jobs (SQLite or Redis, on a volume)
   │
 seaweedfs (renders, ledger)   opensearch (search)
```

- **One image per service, built from a git commit, tagged with the SHA**, pushed to GitHub's container
  registry (ghcr.io). The VM runs `docker compose pull && up -d` on a tag. Rollback = the previous tag.
- **Code in the image, data in volumes.** Nothing under `app/` is ever copied onto the VM.
- **Web and work split.** `app` answers requests and queues jobs; `worker` (same image,
  different command) runs drawing, lettering, intake and production. Job state is stored, so
  a restart of either one loses nothing.

## Steps

Each step is its own PR, works on its own, and can be reverted alone.

### 1. Safe builds (no behavior change)
- Rewrite `.dockerignore` as an allow-list: ignore `*`, then allow `app/`, `agents/`, `scripts/`,
  `tests/`, `requirements*.txt`, `pricing.json`. Same for `sheets/`, `art/`.
- Check the current VM image for leaked keys (`docker run --rm <image> ls /app/backups /app/secrets`).
  If found, rotate those keys.
- Lock deps: `requirements.in` → `requirements.txt` with hashes (`uv pip compile`). Pin
  `python:3.12-slim` by digest.
- Multi-stage Dockerfile: build wheels in stage 1, copy into a slim runtime. Add `USER app`
  (uid 1000) in the Dockerfile so local matches the VM; drop `user:` from `caddy.yml`.
- Add `HEALTHCHECK` / compose healthchecks for `app` (`GET /healthz`), `sheets`, `art`, and
  `restart: unless-stopped` on all long-running services.

### 2. One config, checked at start
- `app/config.py` becomes the only reader of the environment: a typed settings object
  (pydantic-settings), every variable listed once with its default.
- At startup, log the resolved config (keys masked) and check each dependency (OpenSearch,
  SeaweedFS, provider). A wrong `OPENSEARCH_URL` fails loudly in `/healthz` instead of filling
  the log.
- `.env.example` generated from the settings object, so it can't go stale.

### 3. Secrets
- Local: compose `secrets:` (files outside the repo, mounted at `/run/secrets/`).
- VM: GCP Secret Manager, fetched at deploy into the same `/run/secrets/` paths. Code reads one
  path either way (`app/keys.py`).
- Keys pasted in the UI still save, but to the secrets volume only, never to the repo tree.
- Move `bob-login.txt` and `keys.from-proof-worktree.json` out, rotate anything that was in
  `backups/`.

### 4. Image deploys instead of file copies
- GitHub Actions: on push to `main`, build each image, run tests (step 6), push
  `ghcr.io/nathanverrill/graphic-novel-writers-room/app:<sha>`.
- `gcp-vm/release.sh` (writers-room-deploy) sets `APP_TAG=<sha>` in the VM's `.env` and runs `compose pull && up -d`.
  `scripts/rollback.sh <sha>` does the same with an older tag.
- Keep the VM's checkout for compose files only, or replace it with a single released
  `compose.yml`.
- Retire the `docker cp` section of the ops notes once this works.

### 5. Jobs out of the web process
- A small job table (SQLite on a volume to start; Redis if there are ever 2+ workers):
  id, kind, slug, page, state, progress, cost, error, started, finished.
- Move `_lock_jobs`, `_fix_jobs`, `final_state`, the threads in `main.py` and the
  `ThreadPoolExecutor` runs into `worker` (same image, `command: python -m app.worker`).
- The UI reads job state from the table, the same JSON shape it reads now, so the pages don't
  change.
- On worker start, jobs marked `running` with no heartbeat go to `interrupted`, shown in the UI.
- Graceful stop: SIGTERM finishes the current page, then exits (`stop_grace_period` already 30 s;
  raise to the longest page, about 130 s).
- Result: restarting `app` for a code change no longer has to wait for nobody to be working.

### 6. Tests and CI
- Run the existing scripts under pytest (they already need no network). Add
  `tests/test_api.py`: start the app against the mock provider in a temp campaign and hit the
  main routes.
- CI: lint (ruff), tests, image build, a compose smoke test (`up`, wait for healthy, `curl
  /healthz`, `down`).

### 7. Split the big files (no behavior change)
- `app/main.py` → FastAPI routers: `routes/projects.py`, `studio.py`, `lettering.py`,
  `proof.py`, `search.py`, `keys.py`, … `main.py` keeps app setup only.
- `studio.py`: split drawing, versions/history and proof refresh along the same lines.
- Done one router per PR, with the API smoke test as the check.

### 8. Shared code for the side services
- `packages/roomstore/` (the one `store.py`) and `packages/imagecalls/` (what `art` borrows from
  `sheets`), installed into each image instead of copied.
- One base image for the 8 sprint tools; one `tools.compose.yml` so they also run locally.

### 9. Book data apart from code
- Renders, `previous/` and history move to SeaweedFS (or a dedicated volume); the book's text
  files (`drafts/`, `production/*.md`, `proof.json`) stay files, in their own git repo or a
  volume with nightly backups.
- `campaigns/` mounted from `${ROOM_DATA:-./campaigns}`, so a code checkout is just code.
- `backup/backup.sh` (writers-room-deploy) covers the volume + bucket; folder names keep the timestamp-first rule.
- This is the largest move; do it last, and only with a full backup and a dry run on a copy of
  `prosperity-book`.

### 10. Logs and watching
- JSON logs to stdout (`logging` instead of `print`), with job id and slug on each line.
- `logs/usage.jsonl` stays as the cost ledger.
- Optional: a `/status` page showing job queue, last errors, disk free, credit balance.

## Order and size

| Step | Size | Touches VM | Needs |
|---|---|---|---|
| 1 Safe builds | S | rebuild | — |
| 2 Config | S | `.env` fix | — |
| 3 Secrets | M | yes | 1 |
| 4 Image deploys | M | yes | 1, 6 |
| 5 Worker | L | yes | 2 |
| 6 Tests + CI | M | no | — |
| 7 Split files | M | no | 6 |
| 8 Shared packages | S | no | — |
| 9 Data apart | L | yes | 4, backups |
| 10 Logs | S | no | — |

Start with 1, 6 and 2: no VM risk, and they make every later step safer. Step 1 also closes the
possible key leak, so do it first.

## Not changing
- The file-based book (`layouts.md`, drafts, canon): it is the design, not a problem.
- Bob's drafts: never touched by any migration.
- The `layouts.md` modification-time trick: keep it, and test it in step 6.
- Prometheus: not part of this.
