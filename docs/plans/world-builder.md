# Plan: the world builder

Written 2026-11-12 from branch `containers-refactor`. It records the model agreed in conversation
and the steps that take today's writers' room there. It builds on
[production-readiness.md](production-readiness.md) and
[containers-refactor.md](containers-refactor.md). **This is a plan only:** no code changes and no
files moved until the user says go. Nothing here touches the VM.

## The idea

The application is a **world builder**. A world holds everything that is true about one story:
its people, places and plot. Tools make things from that world: a comic, a Minecraft world, a
video. The writers' room is the tool that writes the story and makes the comic.

Every tool reads the same bible, so the comic and the Minecraft world can't drift apart.

## Rules

1. **The app names no world.** No `prosperity`, `avalanche` or any other name in the code.
   Anything one world needs that another doesn't goes in that world's `world.json`.
2. **One level.** Each EVOKE title (Prosperity, Avalanche, Impact) is its own world. Nothing sits
   above a world and nothing sits inside one. If shared EVOKE material drifts later, a shared
   level can be added then.
3. **A world reads only its own files**, never another world's.
4. **Flat files.** Items sit side by side as `<thing>.md` and `<thing>_<kind>.png`, with no
   folder per item.
5. **Nothing about AI endpoints in env vars or config files.** Each world sets its endpoint and
   key in the website.
6. **Tools talk to the app only through its API.** No tool mounts the data folder.
7. **If it can bring the app down, it's core.** Value-add tools run in their own compose project.

## A world

```
worlds/prosperity/
  world.json              name and settings, e.g. which checks run
  input/                  the showrunner's source material, never changed
  rules/                  the showrunner's rules for this world: look, vocabulary, reader...
  bible/
    characters/
      bi11bot.md
      bi11bot_lock.png
      alex.md
      alex_lock.png
    places/
      the_market.md
      the_market_lock.png
    world.md              how the world works
    story.md              what happens, not tied to any medium
    facts.md              the continuity ledger
  comic/                  the writers' room output: script, layouts, art, lettering
  minecraft/
  video/
  usage.jsonl             every model call and its cost for this world
  _morgue/                this world's clippings: old drafts, forks, runs. Agents never read it
```

- One file name per character gives one name everywhere. This fixes the UX review's "B11" in
  Studio against "Bi11Bot" on the Easy desk.
- `world.md`, `story.md` and `facts.md` are the files the Script Coordinator already writes.
  They move into `bible/`.
- Experiment forks become extra output folders (`comic-kimi/`) or move to the world's
  `_morgue/`. They stop being worlds.
- **Each world has its own morgue. There is no main morgue.**
- A new instance starts with `worlds/example/`, copied from `examples/worlds/example/` in the
  repo.

## Agents

```
agents/
  gehry.md
  gehry_ref.png
```
```markdown
---
name: gehry
description: Architect. Designs buildings and places from a world's bible.
tags: [architect]
tier: thoughtful
model:                # optional, overrides the tier
---
How Gehry thinks, what he cares about, how he gives a brief...
```

- **Agents are real people.** Their brief works for any medium.
- **The tool adds medium know-how as a skill.** The Minecraft tool adds "build it in blocks"
  and the comic adds "draw it on a page". There is one Gehry for both.
- **Categories are tags, not folders.** An architect serves Minecraft and comics; a Minecraft
  YouTuber serves only Minecraft.
- **Each tool has a team file** listing the agents it uses. A test checks that every name exists.
- **Model choice**, first one set wins:
  1. the world's override for that agent;
  2. the agent's own `model:`;
  3. the world's default for the agent's tier (art, fast or thoughtful).

  If a model isn't on the world's endpoint, the agent falls back to the tier default and shows
  a warning.
- **Files in git are the truth. The Agents page is the UI on top** and edits those files. Git is
  the version history, `usage.jsonl` the traces and cost, the eval set the evals. This is the
  pattern open-source teams use (CrewAI, Dotprompt, Prompty, Agent Skills); a database registry
  such as Langfuse is optional later, for traces, not the place agents are stored.

## AI Config (one screen per world)

| Field | Notes |
|---|---|
| Endpoint | OpenAI-compatible, defaults to `https://openrouter.ai/api/v1` |
| API key | Shows the last 4 characters only, with a Test button |
| Status | OK, missing, or invalid/expired. Drives the banner |
| Balance | From OpenRouter's `/api/v1/key`. Other endpoints show "not available" |
| Spent in this world | From the world's `usage.jsonl` |
| Default art model | e.g. `openai/gpt-image-2.5-sunburst` |
| Default fast LLM | checks, captions, quick edits |
| Default thoughtful LLM | writing, script, review |

Inside a world, a missing or expired key shows a banner with a "Set key" button. The key is
tested when saved, and any later 401 or 403 marks it invalid.

**Safety (agreed 2026-11-12):**
- The key is stored encrypted in the app's `state/`, never in `worlds/`, which is backed up and
  read by tools. One instance secret, set once as a Docker secret, does the encrypting.
- The key is never sent back to the browser after saving.
- **Changing the endpoint clears the key**, so a key can't be sent to a new host. This closes
  readiness finding S2.
- `usage.jsonl` strips the auth header before saving a request.
- Only admins open AI Config (Keycloak roles below). This closes readiness finding S3.

## Navigation

```
World Builder   [Prosperity ▾]   Agents   Tools                [Sign in]
──────────────────────────────────────────────────────────────────────────
⚠ No working API key for Prosperity.  [Set key]   ← only inside a world
```

| URL | Screen | Comes from today |
|---|---|---|
| `/` | **Worlds**: a card per world, "New world" (from `example`) | home's shelf and Studio's shelf |
| `/worlds/<w>` | **Overview**: where it stands, cost, the next step as action cards | Easy desk |
| `/worlds/<w>/bible` | **Bible**: characters with lock images, places, world, story | canon and locks, Story |
| `/worlds/<w>/comic` | **Comic**: Create, Run, Pages, Versions | Studio's four tabs |
| `/worlds/<w>/minecraft`, `/video` | one tab per output, shown only if that tool is installed | new |
| `/worlds/<w>/ai` | **AI Config**, admins only | keys screen, env vars |
| `/worlds/<w>/backstage` | logs, model ids, files, phase runs | Pre-production, Production, Lettering, Renders, Voices, Evals |
| `/agents` | **Agents**: the pool, filters by tag and team, model and cost per agent | new |
| `/tools` | installed tools | tools page |

One app, one look, one nav. The UX review's "three front doors" become one.

## Architecture

```
world-builder        (compose)  app: API + UI        worker: long jobs
world-builder-infra  (compose)  caddy  keycloak  opensearch  seaweedfs
world-builder-tools  (compose)  art  sheets  riff  canon  easel  forge
                                nemesis  persona  spine  station  minecraft
                                → the app's API only

data/                           a mounted folder, never in the repo
  worlds/
  state/                        jobs, encrypted keys
  logs/
```

Each compose file sets a top-level `name:` so `docker compose ls` shows the three names. All
three share one Docker network, `world-builder`.

### Core modules

| Module | Job |
|---|---|
| `worlds` | finds worlds on disk, reads `world.json`, works out one status per world |
| `bible` | characters, places, world, story, facts. The only source of names |
| `ai` | per-world endpoint and key, model choice, cost logging |
| `agents` | the pool, teams, skills |
| `jobs` | the queue; the worker runs it |
| `auth` | Keycloak roles: viewer, editor, admin |
| `comic` | the writers' room pipeline: script → layouts → art → lettering |

Every screen reads cost and status from one call, `GET /api/worlds/<w>/status`. This fixes the
UX review's screens that disagree ($235.66 in Studio against $8.79 in Production; 62/62 done
against 0/62 approved).

### The repo

```
world-builder/
  app/
  agents/
  tools/
    compose.yml            name: world-builder-tools
    art/  sheets/  riff/  canon/  ...
  examples/worlds/example/
  tests/  docs/  scripts/
  Dockerfile
  compose.yml              name: world-builder
  compose.infra.yml        name: world-builder-infra
  pricing.json
```

Deploy files stay in `~/writers-room-deploy`.

## Changes to today

| # | Today | Becomes | Evidence |
|---|---|---|---|
| 1 | `campaigns/`: 14 folders plus `_morgue/`, 26,933 files in git | `data/worlds/`: 4 worlds (see the campaign map), out of git except `example` | `git ls-files` |
| 2 | Hardcoded world names | `world.json` settings | `app/magic.py:447`, `app/static/home.html:109`, `showrunner.html:141`, `renders.html:129`, `app/main.py:113`, `riff/app.py:28`, `riff/index.html:127`, `app/readers.py:16,42`, `art/art.html:133`, `app/static/tools.html:27`, `scripts/overnight.py` |
| 3 | Locks under `style/locks/`, names that disagree between screens | `bible/characters/<name>.md` + `<name>_lock.png` | UX review point 3 |
| 4 | `app/keys.py`, `secrets/`, env vars, editable `base_url` | AI Config per world | readiness S2, S3 |
| 5 | Folder per agent (`role.md`, `craft.md`, `agent.json`), `agents.json`, `phases.json`, `_shared/`, `_writers/`, `_readers/` | `agents/<name>.md`, team files, skills | `agents/` |
| 6 | 14 HTML pages, three looks | the 9 screens above | `app/static/` |
| 7 | `main.py` 1,982 lines, `studio.py` 1,636 | the core modules above | `wc -l app/*.py` |
| 8 | Long jobs in threads inside the web process | worker container | readiness plan |
| 9 | One compose file; Keycloak in the deploy repo | three compose projects; Keycloak in infra | `docker-compose.yml`, `writers-room-deploy/gcp-vm/compose.keycloak.yml` |
| 10 | Words sometimes drawn into the art, then lettered again | art check fails drawn-in dialogue | UX review point 4 |
| 11 | Repo `writers-room` | `world-builder` | |
| 12 | `instances/two`, `instances/three`, `debug/`, `temp/`, `backups/`, `deliverables/`, `state/` in the repo folder | one `data/` folder per instance, or deleted | top-level listing |
| 13 | `sheets` mounts `campaigns/` read-only; `art` keeps its own data | both call the app's API | `docker-compose.yml` |

## Campaign map (decided 2026-11-12)

| Campaign | Becomes |
|---|---|
| avalanche | world `avalanche` |
| avalanche-2 | world `avalanche-2` |
| avengers | world `avengers` |
| lebowski | world `lebowski` |
| prosperity, prosperity-book, prosperity-lean, prosperity-prologue, prosperity-kimi, prosperity-kimi-b, prosperity-kimi-opus, prosperity-room, prosperity-v5-review, prosperity-v6-ch1 | archive |
| _morgue | archive. Its Prosperity material can go into `worlds/prosperity/_morgue/` later |

- **The real Prosperity is on the VM.** The local `prosperity-*` copies are not the source. The
  VM's `campaigns/prosperity-book` moves to `worlds/prosperity/` when the VM is migrated, after a
  backup on the VM and only on the user's go.
- **When Prosperity moves over,** its settings need `"stakeholders": ["Young Americans Center",
  "Bill Reynolds"]`, or the analysis step is skipped. The names must match the `##` headings in its
  `rules/stakeholders.md`. (Done in step 1: the partner check is now a per-world setting.)
- **Archive** (agreed 2026-11-12) means a dated `.tgz` kept outside the app (for example in
  `~/writers-room-deploy/backup/`), not shown in the app. The archive is checked to open before
  anything is deleted from the repo.

## Order

1. **No world names in code (2) and AI Config per world (4).** Small, and they close two
   security findings.
   **Done 2026-11-12** on branch `world-builder` (b6ff0e6, b27d5f9). Left for later: Sheets, Art
   and the sprint tools still use their own keys until they call the app's API (step 5); only
   admins should open AI Config once Keycloak roles exist (step 5).
2. **Move to `worlds/` (1, 3, 12).** Write a script that maps each campaign to its new folder and
   run it on a copy first. Bob's words are copied, never edited.
   **Done 2026-11-12** on branch `world-builder`. The work is in `data/` (worlds, logs, state,
   debug), out of git; an empty instance starts with `examples/worlds/example/`. Inside a world,
   `preproduction/` is `bible/` and `production/` is `comic/` (the API keeps the desk ids).
   `scripts/to_worlds.py` copies a campaign into a world and checks every file by SHA-256. It ran
   on a copy first, then for avalanche, avalanche-2, avengers and lebowski. The ten `prosperity-*`
   folders, `_morgue`, `deliverables/` and `temp/` are archived as `.tgz` in
   `~/writers-room-deploy/backup/archives/2026-11-12-1950-campaigns/` (checksums in
   `SHA256SUMS`; `prosperity-book` unpacked and compared identical) and removed from git.
   Left for step 3, with the `bible` module: one file per character (`characters/<name>.md`),
   locks moved from `style/locks/<name>-<model>/` to `characters/<name>_lock.png`, `places/`,
   and a `usage.jsonl` per world. The VM still runs `campaigns/`. When it moves: back up, run
   `to_worlds.py --from campaigns --to data/worlds prosperity-book --data-from .`, and add the
   `stakeholders` setting to the world's `comic/round-settings.json`.
3. **Agents (5) and splitting the big files (7).**
   **Done 2026-11-12** on branch `world-builder`: agents are `agents/<name>.md` with frontmatter;
   know-how is in `skills/comic/` and `skills/bible/`; `teams/comic.json` holds who gets what
   and the phases. Every agent is given the same texts in the same order as before (only the
   guide headings changed). `main.py` is 90 lines, with the routes in `app/routes/` (route table
   unchanged); `studio.py` is the package `app/studio/`. Not done: the agents are still job
   roles, not real people (which people is the user's call); their briefs still name the comic;
   and the bible items left from step 2, done after: `app/bible.py` makes
   `bible/characters/<name>.md` (with `<name>_lock.png`, the lock the renderer uses), `places/`
   and `props/` from intake's `characters.md` and `world.md`, after intake, after an edit and at
   startup, so the prompts don't change. Each world has its own `usage.jsonl`; `to_worlds.py
   --data-from` splits the old ledger into them.
4. **The new nav (6)**, with `/status` as the one source for cost and status.
   **Done 2026-11-12** on branch `world-builder`: the nine screens and one nav bar (`nav.js`,
   `nav.css`) on every page; `GET /api/worlds/<w>/status` (`app/worlds.py`) gives phase, pages
   (laid out, drawn, lettered, approved, flagged) and spend (writing, drawing, other) to the nav,
   Worlds, Backstage, Production's spend card and the Studio shelf. `/studio`, `/easy`, `/quick`,
   `/showrunner` and `/ai` redirect; `landing.html`, `home.html` and `showrunner.html` are gone
   (git history). One look **done 2026-11-19** on branch `one-look`: `app/static/theme.css` holds
   the colours, type and shapes; `style.css`, `nav.css` and the Comic tab read it; the Comic tab
   lost its dark mode and pill tabs; the desks lost the old "Writers' room" header and
   Production's blue; every page title is "<screen> · World Builder". Left as they are: the
   Comic tab reads at 16px against the desks' 14px, and the live feed and the full-screen
   reader stay dark. Not done: minecraft/video tabs wait for those tools.
5. **Worker, three compose projects, Keycloak (8, 9, 13).**
   **Done 2026-11-13** on branch `world-builder`. Worker: `app/worker.py` (`python -m app.worker`,
   the app's image) runs long jobs when `JOBS=queue`; starts marked `@jobs.in_worker` are queued
   by the app, and a job's state (alive by heartbeat, stop and pause flags, a round's events) is
   in `data/state/jobs.sqlite`, read the same way by both. `JOBS=inline` (default, no Docker)
   runs them in the app. Compose: `compose.infra.yml` (world-builder-infra: SeaweedFS,
   OpenSearch; `--profile auth` adds Caddy, Keycloak, oauth2-proxy; makes the `world-builder`
   network), `compose.yml` (world-builder: app, worker), `tools/compose.yml`
   (world-builder-tools); the tools moved to `tools/<tool>/`. Roles: `app/auth.py` with
   `AUTH=keycloak` reads oauth2-proxy's headers: viewer (GET only), editor, admin (AI Config);
   the tools come in with `TOOLS_TOKEN`. Sheets and Art read worlds through
   `GET /api/worlds/<w>/canon` and make images through `POST /api/worlds/<w>/ai/images` on the
   world's key; they mount no world and hold no key. The eight sprint tools too (decided
   2026-11-13: they don't run on Cloud Run): each page's World button picks a world, and
   `tools/room.py` sends every call through `POST /api/worlds/<w>/ai/chat` or `/images`. Not
   done: nothing ran in Docker here (Docker was off), CI brings the three projects up. For the VM: its
   Keycloak realm (`writers-room`) needs the three client roles, and its Caddyfile must copy
   `X-Auth-Request-Groups` and strip the identity headers, as `infra/Caddyfile` does.
6. **Rename the repo (11).** On hold (the user, 2026-11-13).
7. **The art check for drawn-in words (10)** can go at any point.
   **Done 2026-11-13** on branch `world-builder`: on art-only pages (and locks) the checker also
   transcribes every piece of writing it sees, in the same call, and `artcheck.drawn_words()`
   fails the page for any balloon or caption, or for any of the page's own lines drawn in as
   anything; signs, screens and the page's sound effects pass. A failed page is redrawn with
   "draw NO speech balloons, captions or dialogue". Not yet run against real pages (it needs a
   world's key); the evals screen shows its calls as lettering problems to mark right or wrong.
8. **SeaweedFS for everything** (the user, 2026-11-13).
   **Done 2026-11-13** on branch `world-builder`, through the S3 API with boto3 alone, nothing
   SeaweedFS-specific, so the store is swapped by config (`S3_ENDPOINT`, `S3_REGION`,
   `S3_ACCESS_KEY`, `S3_SECRET_KEY`); SeaweedFS in compose.infra.yml is the default. The app:
   `app/objectstore.py` syncs `worlds/` and `logs/` with its bucket (the source of truth; a fresh
   disk is filled from it). Sheets and Art: `tools/filesync.py`, the same for their folder. The
   sprint tools: `tools/store.py`, a bucket each (`tool-<name>`), made on first use. Not synced:
   `data/state/` (SQLite: jobs, locked keys) and `data/debug/`. Tested against moto's S3 server.
   A FUSE mount of SeaweedFS was tried first and taken out (Linux-only, fragile across
   containers). Not done: nothing ran in Docker here; the app's code still reads worlds as
   files (a working copy), not straight from S3.

The VM keeps running the current layout until the user says go. Back up on the VM before any
change there.

## Open questions

1. ~~Showrunner rules~~ **Decided 2026-11-12:** rules are per world, in `worlds/<w>/rules/`.
2. ~~Campaign map~~ **Decided 2026-11-12:** see the campaign map.
3. ~~Safety rules~~ **Agreed 2026-11-12.**
4. The writers' room stays core. The user set this question aside.
