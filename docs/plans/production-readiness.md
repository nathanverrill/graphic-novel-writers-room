# Plan: production readiness

Written 2026-11-11 from branch `containers-refactor` (uncommitted work on top of `bdd5b59`).
It lists what a receiving production team will reject today, with the evidence, then the steps
that close each gap. It builds on [containers-refactor.md](containers-refactor.md) and
[educational-guardrails.md](educational-guardrails.md) rather than repeating them. Nothing here
touches the VM until the user says go.

## Where it stands

The README says it plainly: "Prototype, not a product." Much of the container work is already
done:
- a pinned base image, hash-locked dependencies and an allow-list `.dockerignore`;
- a non-root user, health checks, and job records that survive a restart;
- CI that lints, tests, builds, smoke-tests and pushes images by commit;
- no cloud code in the app.

What is left is mostly what a production team checks first: who can do what, what it costs, and
what happens when it breaks.

## What a receiving team will flag

### 1. Access and security (blockers)

| # | Finding | Evidence |
|---|---|---|
| S1 | **No identity in the app.** None of the 174 routes checks who is calling. Sign-in exists only at the edge (oauth2-proxy in `writers-room-deploy/gcp-vm/Caddyfile.sso`), so anyone who reaches the port has full control | `app/main.py`: no auth dependency anywhere; the only middleware sets cache headers |
| S2 | **Anyone can redirect the models.** `PUT /api/agents/{id}/settings` and `apply-provider` change any role's `base_url` and `model`. A caller can send the book, and the prompts, to a host they choose | `app/main.py:314`, `:346` |
| S3 | **Anyone can set the API key** the whole room spends on | `POST /api/keys/openrouter`, `app/main.py:242` |
| S4 | **`/mcp` is open**, including `write_artifact`, which writes into any campaign | `app/main.py:77`, `app/mcp.py:111` |
| S5 | **Stored XSS.** Markdown from models, Riff and MCP writes is rendered with `marked.parse` and assigned with `innerHTML`, with no sanitizer | `app/static/app.js:22`; 145 `innerHTML` sites in `app/static/*.js` |
| S6 | **No roles or per-campaign access.** Every user sees and edits every campaign; one instance per team is the only isolation | `app/projects.py`, `docker-compose.instance.yml` |
| S7 | **The sprint tools have no sign-in** and run on public URLs. Anyone can generate on the key that was pasted in, and that key is stored in plain text in the bucket's `settings.json` | `easel/app.py:43-52`; the same pattern in the other seven tools |
| S8 | **Secrets are a plain file** (`secrets/keys.json`, 0600). There is no secret store and no rotation. Keys sat in `backups/`, and their rotation is not recorded | `app/keys.py`; containers-refactor step 3 |
| S9 | **OpenSearch runs with its security plugin off** | `docker-compose.yml:95` |
| S10 | **No CSRF protection, no rate limits, no request-size limits** | `app/main.py` |

### 2. Cost control (blocker)

| # | Finding | Evidence |
|---|---|---|
| C1 | **Spend is recorded, never capped.** `logs/usage.jsonl` logs every call, but nothing stops a run. Produce loops cold-read, analysis and execution rounds on its own, and redraws cost about $0.40 a page | `app/usage.py`; the `*_rounds` fields in `app/main.py:925-933` |
| C2 | **No alert on spend or on a provider's remaining credit** | none |

### 3. Content safety and data (blocker for student readers)

| # | Finding | Evidence |
|---|---|---|
| D1 | **The guardrails are proposed, not built.** Readers are 15 to 18, and nothing checks the lettered words, translations, Riff or Voices | `docs/plans/educational-guardrails.md` ("proposed, not built") |
| D2 | **Student-made characters and drafts go to third-party model providers** (OpenRouter, OpenAI, Anthropic, Meta-hosted Llama). There is no record of their data terms, no retention policy and no deletion path | `app/render.py`, `app/llm.py`, `agents/*/agent.json` |
| D3 | **No licence file.** The ownership and terms of generated art and text are unstated. The font's OFL licence is present | repo root; `app/fonts/OFL-comic-neue.txt` |

### 4. Reliability and operations

| # | Finding | Evidence |
|---|---|---|
| R1 | **Work runs as threads in the web process** (26 thread or executor sites). A restart or crash kills running drawing and production, and only one copy of the app can run | containers-refactor step 5 |
| R2 | **The book's files have no cross-process locking.** The 91 locks are in-process `threading` locks, so a second worker or replica would corrupt `layouts.md` | `app/*.py` |
| R3 | **Data lives in the code checkout.** Of 27,186 tracked files, 26,933 are under `campaigns/` (5.3 GB, with `.git` at 1.2 GB) | containers-refactor step 9, not started |
| R4 | **Logging is `print`**, with no job id or campaign on a line. There are no metrics and no alerts | containers-refactor step 10, not started |
| R5 | **Image deploys are built but never used.** `release.sh` has never run, and the VM is still updated by file copy | containers-refactor step 4 |
| R6 | **No restore has ever been rehearsed.** A backup script exists in the deploy repo | `writers-room-deploy/backup/` |
| R7 | **No stated service level, runbook for incidents, or on-call owner** | none |

### 5. Code and tests

| # | Finding | Evidence |
|---|---|---|
| Q1 | **The working tree is uncommitted and the branch unpushed** (the AI endpoint work and the S3 tools) | `git status` |
| Q2 | **Two of the three end-to-end checks are known to fail and marked xfail.** That leaves 19 passing tests for about 40,000 lines, with no coverage figure and no browser tests | `tests/test_scripts.py:25` |
| Q3 | **CI does not lint the eight tool folders.** `ruff` reports one error there (F841 in `riff/app.py:576`) | `.github/workflows/ci.yml` |
| Q4 | **Two files hold most of the logic.** `app/main.py` is 1,982 lines with 174 routes; `app/studio.py` is 1,636 lines | containers-refactor step 7, not started |
| Q5 | **`store.py` is copied into eight tools**, held together by a drift test | containers-refactor step 8 |
| Q6 | **No dependency or image vulnerability scan, and no SBOM** | CI |
| Q7 | **`temp/` is tracked** (12 draft files) | `git ls-files temp` |
| Q8 | **No type checking** | `ruff.toml` only |

## Decisions needed first

These change the shape of the work, so the user and the receiving team settle them before
step 2:

1. **Who the users are.** One showrunner per team, or many users with roles? This decides
   between a trusted proxy header and full in-app accounts, and whether campaigns need owners.
2. **One instance per team, or one shared, multi-tenant app.** One per team keeps S6 and R2
   small; a shared app makes both real work.
3. **The sprint tools: in scope, folded into the room, or retired.** They were built for a
   hackathon. Hardening eight services is the largest single item if they stay.
4. **Which model providers are allowed**, given D2. This becomes the `base_url` allow-list in
   step 2.
5. **Where it runs.** This decides only the deploy repo, not the app.

## Steps

Each step is its own PR, can be reverted alone, and has an exit check that the receiving team
can run.

### 1. Commit and baseline
- Commit and push `containers-refactor`, then merge it to `main` and tag the result `v0.9.0`.
- Remove `temp/`, add a `LICENSE`, and fix the F841. Make CI lint every folder (Q1, Q3, Q7).
- Fix the two xfailed end-to-end checks, or replace them, so the suite has no known failures (Q2).
- **Exit:** a clean clone of the tag passes `ruff`, `pytest` and the compose smoke test with no
  xfails.

### 2. Close the open doors
- **Identity:** a FastAPI dependency on every route reads the signed-in user, either from the
  trusted proxy's header (only from the proxy's network) or from OIDC directly. No user means a
  401. `/healthz` is the only open route (S1).
- **Roles:** at least `admin`, `showrunner` and `viewer`. Provider settings, keys and agent
  config are admin-only. Gates and runs are for showrunners (S2, S3, S6).
- **`base_url` allow-list** from config. Anything else is rejected at save and again at call
  time (S2).
- **MCP** behind the same identity, or per-client tokens, read-only unless granted (S4).
- **Sanitize all rendered Markdown** (DOMPurify after `marked`) and add a Content-Security-Policy
  header (S5).
- **CSRF** on state-changing routes, plus rate and body-size limits (S10).
- **Secrets** read from `/run/secrets` only. Keys entered in the UI go to that store. Rotate
  every key that was ever in `backups/` and record the rotation (S8).
- Turn on **OpenSearch security**, or bind it to the internal network only with that written
  down (S9).
- **Exit:** an API test suite proves that every route except `/healthz` returns 401 without a
  user and 403 for the wrong role. An XSS payload in `layouts.md` renders as text.

### 3. Cap the spend
- A budget per campaign and per day in config. A call that would exceed it fails before it is
  sent, with a clear message in the UI (C1).
- Produce's automatic rounds count against the budget and stop at it.
- Alert when spend passes a threshold, or when the provider's remaining credit runs low (C2).
- **Exit:** a test with the mock provider and a $1 budget stops at $1.

### 4. Content safety and data
- Build the educational guardrails as planned: the script, the lettered words, translations,
  Riff and Voices; the critics are left unfiltered (D1).
- A data note for each provider: what is sent, its retention and training terms, and the region.
  Only providers on the allow-list from step 2 (D2).
- A retention and deletion policy, plus a command that deletes a campaign everywhere: files,
  renders, search index and backups after their window (D2).
- State the terms for generated work in the README and the licence (D3).
- **Exit:** a fixture with seeded profanity is caught at each checkpoint, and deleting a campaign
  leaves nothing in search or the object store.

### 5. Work that survives a restart
- A `worker` service runs the jobs. The web process only queues them (containers-refactor
  step 5) (R1).
- One writer per campaign: a lock file per campaign, or a job-queue rule, before any second
  worker (R2).
- Campaign data moves out of the code repo onto `ROOM_DATA` and renders into the object store,
  after a full backup and a dry run on a copy of `prosperity-book` (containers-refactor step 9)
  (R3).
- **Exit:** killing `app` mid-render loses nothing, and killing `worker` marks the job
  `interrupted`, with a resume.

### 6. Operable
- JSON logs with job id, campaign and user on each line (R4).
- Metrics: requests, errors, job durations, queue depth, spend. Alerts on errors, a stuck queue,
  low disk and spend (R4, C2).
- The first deploy by image tag, with a rollback rehearsed once (R5).
- A restore drill, from backup into a scratch instance, written up with its byte counts (R6).
- A runbook for incidents, a stated service level and a named owner (R7).
- **Exit:** the receiving team deploys a tag, rolls it back and restores a campaign from the
  runbook alone.

### 7. Maintainable
- Split `main.py` and `studio.py` into routers, one per PR, with the API tests as the check (Q4).
- One shared package for `store.py` and one base image for the tools, if the tools stay (Q5).
- An end-to-end test of Produce on the mock provider, and a browser smoke test of the main pages
  (Q2).
- `pip-audit`, an image scan and an SBOM in CI, failing on high-severity findings (Q6).
- Type checking on `app/` core modules, `llm`, `keys`, `projects` and `jobs` first (Q8).
- **Exit:** CI fails on a new vulnerable dependency, a type error in a core module, or a broken
  page.

### 8. Hand-over package
- An architecture document (services, data, where state lives, trust boundaries).
- A threat model covering S1 to S10, the runbook, the data note, and this plan's open items.
- The receiving team brings it up from a clean clone and the deploy repo, with no help, and files
  what they find.
- **Exit:** their issues are triaged, and the blockers are closed.

## Order

Steps 1 to 4 are the blockers: a production team will not take it without them. Step 1 comes
first because it is a dependency of everything else. Step 2 comes before anyone outside the
current teams gets access. Steps 5 to 7 can run in parallel once step 2 is in. Step 8 comes
last.

| Step | Size | Blocks hand-over | Touches the VM | Needs |
|---|---|---|---|---|
| 1 Commit and baseline | S | yes | no | — |
| 2 Close the open doors | L | yes | rebuild | 1, decisions 1-4 |
| 3 Cap the spend | M | yes | rebuild | 2 |
| 4 Content safety and data | L | yes, for student readers | rebuild | 2 |
| 5 Survive a restart | L | no | yes | 1 |
| 6 Operable | M | yes, for the runbook | yes | 5 |
| 7 Maintainable | M | no | no | 2 |
| 8 Hand-over | S | — | no | 1-7 |

The sprint tools are left out of the sizes above. If decision 3 keeps them, each needs steps 2
and 3 of its own.
