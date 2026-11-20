# Highlights

Measured from git history (all 7 branches), `logs/usage.jsonl`, `docs/`, the book's
`production/` files, test runs on 2026-11-18, and `~/writers-room-deploy/gcp-vm/operations-notes.md`.
Format: **achieved X, as measured by Y, by doing Z.** Units are in brackets.

Data limits: `logs/usage.jsonl` holds local runs only (477 calls, 2026-09-16 to 2026-11-07); the VM
keeps its own log, so VM spend is quoted from the operations notes. Local book files hold 62 pages;
the VM book has 78.

## Delivery and pace

- Built and shipped a full graphic-novel production app in 60 days, as measured by
  `commits` = 335 [commits] over `active_days` = 39 [days] (2026-09-16 to 2026-11-14,
  `commits_per_active_day` = 8.6), by working in small, single-purpose commits across 7 branches
  (main, art-evals, containers-refactor, room-lettering, sign-off, world-builder, prosperity-showrunner).
- Produced a 78-page book in 5 chapters (Prologue 1–4, Ch1 5–16, Ch2 17–35, Ch3 36–59, Ch4 60–78),
  as measured by `book_pages` = 78 [pages] in `production/chapters.json`, by running the room from
  intake through layout, art, art check and lettering.
- Ran the Prosperity book through 143 production rounds, as measured by `production_rounds` = 143
  [rounds] (r01–r143 in `campaigns/prosperity/production/previous/`), by keeping every round as a
  versioned folder that can be brought back.
- Ran 14 separate books and tests (10 Prosperity variants, Avalanche ×2, Avengers crossover,
  Lebowski), as measured by `campaigns` = 14 [folders, not counting `_morgue`] holding
  `images` = 2,334 [files], by making each
  campaign read only its own material.
- Got pages to sign-off, as measured by `approved_pages` = 25 of 62 [pages] (40%) in the local
  `proof.json`, by adding page versions (Edit, Save, Discard, Approve) and locking drawn pages.

## Cost and speed

- Kept total local AI spend at `total_cost_usd` = $255.92 [USD] for `calls` = 477 [model calls], as
  measured by `logs/usage.jsonl`, by logging every page, check and chat call with tokens, cost and
  duration.
  - Image calls (`page`, `letter`, `cover`, `prop`): $104.85 [USD], 41% of spend, 201 [calls].
  - Art check (`qa`): $148.28 [USD], 58% of spend, 90 [calls].
  - Text calls (chat, speakers, suggest): $2.77 [USD], 1% of spend, 186 [calls].
- Cut the cost of lettering a page to $0 in model calls, as measured by `relettered_pages` = 78
  [pages] re-lettered with `model_calls` = 0 [calls], by writing `app/lettering.py` to draw every
  balloon and caption from the layout with real glyph widths and outlined text, instead of asking the
  image model to letter (Sunburst lettering averaged `cost_per_page` = $0.74 [USD/page]; chapter 3
  was $17.71 [USD] for 24 [pages], with `pass_rate` = 8/24 = 33% [pages passing]).
- Made batch lettering 3.9× faster, as measured by `wall_time` = 19 [min] for 15 [pages] at 4
  workers versus about 75 [min] one at a time, by running pages in parallel (`FINAL_WORKERS`,
  default 8, live on the VM since 2026-11-06; `RENDER_WORKERS` draws 8 pages at a time).
- Reused prompt cache on 29% of input, as measured by `cached_tokens` = 1,099,562 of
  `input_tokens` = 3,781,670 [tokens], by sending the stable context first.
- Kept the model-call failure rate at 1.5%, as measured by `errors` = 7 of 477 [calls], by retrying
  busy errors (429) at 60 s then 180 s, carrying on cut-off replies, and stopping at once on
  out-of-credit errors (402) instead of retrying.
- Measured per-call latency for planning, as measured by median `duration_ms`: page art 193,428
  [ms], Sunburst lettering 375,119 [ms], word suggestions 20,581 [ms] at $0.06 [USD/call], by
  recording `duration_ms` on every call.

## Quality

- Caught art faults before a page is kept, as measured by `checks` = 7 [categories] (hands, bodies,
  faces, characters vs. locks, lettering, craft, script) run on every drawn page, by adding an art
  check that redraws a failing page; moved the check from Llama 4 Maverick to Claude Opus 5.5
  (2026-10-21) to cut false failures and wasted redraws, and made it read the page's own layout
  instead of `script.md` after page numbers drifted.
- Picked the best model for character sheets with data, as measured by `kept_rate` [picked/rolled]:
  GPT Image 2 = 19/67 (28%), Gemini 3.1 Flash Image = 2/50 (4%), FLUX.2 Pro = 0/44 (0%) in the
  alex-phantum lineage log, by having Sheets show a kept-rate per model and offer only models worth
  rolling.
- Dropped a model that could not finish the job, as measured by `timeouts` = 2 [timeouts] of 600 [s]
  each from Kimi K3 on a 54-page read, by moving the second Cold Reader to Gemini 3.1 Pro with a
  900 [s] limit.
- Protected canon files from bad rewrites, as measured by `min_revision_ratio` = 80% [of file size],
  by asking again, then refusing, any revision shorter than that.
- Surfaced open story questions at intake, as measured by `open_items` = 33 then 43 [items] on the
  Avengers crossover runs, by having the room propose answers and the showrunner decide.

## Engineering

- Shrank the app image 95%, as measured by `image_size` = 5.1 GB → 262 MB [bytes], by an allow-list
  `.dockerignore`, a multi-stage Dockerfile pinned by digest, and hash-locked requirements.
- Split the web app's entry point 94%, as measured by `main_py_lines` = 1,961 → 120 [lines]
  (`app/main.py`, main vs. world-builder), by moving routes into 20 [modules] under `app/routes/`.
- Grew the test suite 3.4×, as measured by `tests_passed` = 19 → 65 [tests] (containers-refactor at
  `bdd5b59` vs. world-builder at `c31e10d`, both with 1 skipped, 2 xfailed; world-builder run
  2026-11-18 in 15.46 [s]), by moving script tests under pytest, adding API, jobs, settings, store
  and tool tests, and running them plus ruff in CI.
- Made job records survive a restart, as measured by `lost_jobs_after_restart` = 0 [jobs] (running
  jobs are marked failed, not lost), by storing jobs in SQLite (`STATE_DIR/jobs.sqlite`).
- Put 8 sprint tools (riff, spine, nemesis, canon, forge, station, easel, persona) behind one store,
  as measured by `store_copies_to_edit` = 1 [file] plus a drift test, by making `tools/store.py`
  canonical and syncing it with `scripts/sync_tools.sh`.
- Made releases reversible, as measured by `release_steps` = backup, checks, rollback in one script
  (`release.sh`, with `DRY=1`), by moving VM deploy and backups out of the app into
  `writers-room-deploy`.
- Cut a routine backup from 10 GB to 15 MB, as measured by `backup_size` [bytes], by backing up
  only `production/` and `drafts/` unless the art itself is changing.
- Turned the app into a world builder, as measured by `agents` = 15 [one-file agents] and worlds kept
  in `data/` out of git, by giving each world its own `bible/` (a file per character, place and prop),
  `comic/`, AI endpoint and key, and `usage.jsonl`; added viewer/editor/admin roles from Keycloak
  and a separate worker for long jobs.

## Applied AI

Sources: agent files on `world-builder` (`agents/*.md`), `app/aiconfig.py`, `app/search.py`,
`app/artcheck.py`, `app/evalset.py`, 299 round event logs (`campaigns/**/*-events.jsonl`) and
`logs/usage.jsonl`.

### At a glance

| Measure | Value |
|---|---|
| `agents` | 15 [room agents] + 1 Claude Code agent (`understudy`) |
| `agent_types` | 13 [tags] grouped into 9 types: coordinator/bible, director, story, characters, editor, writer, reader/analysis, layout/lettering, continuity/check |
| `phases` | 10 [phases], each with a showrunner gate |
| `parallel_groups` | 4 [groups that run side by side] |
| `skills` | 25 [.md skill files] + 2 [word lists] (9 bible, 16 comic) |
| `agent_tools` | 7 [tools], also served over MCP |
| `models_used` | 15 [models in logs] + `embeddinggemma` + Llama 4 Maverick (agent files) = 17 |
| `model_tiers` | 3 [tiers]: `art`, `fast`, `thoughtful` |
| `production_runs` | 298 [runs], 1,079 [calls], $69.71 [USD] |

### How AI is used

| Stage | What the AI does | Models (from logs and config) |
|---|---|---|
| Intake | Script Coordinator turns the showrunner's notes into `characters.md`, `world.md`, `story.md`, `facts.md`, `open-items.md` | GPT-5.6 Luna |
| Writing | Director, Plotter, Character Designer, Writer A/B, Draft Editor, Continuity Editor | GPT-5.6 Luna, Luna Pro, Llama 4 Maverick |
| Reading | First Reader, two Cold Readers and the Analyst read the finished script, pages only | Claude Opus 5.5, Llama 4 Maverick (Gemini 3.1 Pro and Kimi K3 in earlier rounds) |
| Pages | Layout Agent, Letterer, Press Check | GPT-5.6 Luna |
| Art | Page art, covers, props, character locks | GPT Image 2.5 Sunburst |
| Art check | 7-point review of every drawn page; failing pages are redrawn | Gemini 4 Argon, Gemini 3.1 Pro, now Claude Opus 5.5 |
| Lettering help | Speaker detection and word suggestions per page | Gemini 3.1 Pro (speakers), Claude Opus 5.5 (suggest) |
| Search | Hybrid search over everything the room reads | `embeddinggemma` via Ollama, 768 dims, cosine; keyword fallback in OpenSearch |
| Sprint tools | Riff, Spine, Nemesis, Canon, Forge, Station, Easel, Persona: brainstorm and story-structure chats; Easel draws each prompt with 2 image models | per-world `fast` / `thoughtful` / `art` defaults |

- Ran AI through a full production pipeline, as measured by `production_runs` = 298 [runs],
  `model_calls` = 1,079 [calls] and `run_cost` = $69.71 [USD] across the round event logs, by
  having 15 agents hand off files stage by stage with a showrunner gate between phases.
  - `avg_cost_per_run` = $0.23 [USD/run]; `avg_cost_per_call` = $0.065 [USD/call].
  - `input_tokens` = 82,561,627, `output_tokens` = 8,401,384, `reasoning_tokens` = 1,059,505,
    `cached_tokens` = 15,423,877 [tokens].
- Added AI image work on top, as measured by `image_calls` = 201 [calls] for $104.85 [USD] and
  `art_check_calls` = 90 [calls] for $148.28 [USD] in `logs/usage.jsonl`.

### Agents

15 agents, one file each (`agents/<name>.md`) with tags, tier, model and settings, plus
`skills` = 25 [skill files] holding medium know-how, and `agent_tools` = 7 [MCP tools]
(`search`, `read_artifact`, `list_artifacts`, `write_artifact`, `generate_image`, `provoke`, `finish`).

| Agent | Model (file) | Temp | Max tokens | Max steps | Timeout [s] | Calls | Cost [USD] | Median call [s] |
|---|---|---|---|---|---|---|---|---|
| Script Coordinator | gpt-5.6-luna | 0.2 | 64,000 | 60 | 900 | 474 | 14.44 | 51 |
| Continuity Editor | gpt-5.6-luna | 0.1 | 10,000 | 12 | 300 | 161 | 5.79 | 33 |
| Layout Agent | gpt-5.6-luna | 0.5 | 16,000 | 8 | 1,200 | 92 | 1.78 | 59 |
| Second Cold Reader | llama-4-maverick | 0.3 | 16,000 | 4 | 900 | 56 | 7.29 | 53 |
| Draft Editor | gpt-5.6-luna | 0.2 | 16,000 | 1 | 600 | 55 | 0.78 | 11 |
| Writer B | gpt-5.6-luna-pro | 1.0 | 16,000 | 16 | 600 | 51 | 9.33 | 92 |
| Cold Reader | claude-opus-5.5 | 0.3 | 24,000 | 4 | 600 | 39 | 11.71 | 140 |
| Director | gpt-5.6-luna | 0.6 | 16,000 | 12 | 300 | 27 | 1.39 | 30 |
| Plotter | gpt-5.6-luna | 0.9 | 8,000 | 12 | 300 | 27 | 1.09 | 62 |
| Character Designer | gpt-5.6-luna | 0.7 | 8,000 | 12 | 300 | 27 | 1.34 | 72 |
| Writer A | llama-4-maverick | 0.7 | 16,000 | 16 | 600 | 23 | 4.80 | 42 |
| Analyst | claude-opus-5.5 | 0.3 | 24,000 | 4 | 900 | 20 | 8.51 | 187 |
| First Reader | claude-opus-5.5 | 0.3 | 24,000 | 4 | 600 | 16 | 1.38 | 57 |
| Press Check | gpt-5.6-luna | 0.2 | 8,000 | 8 | 300 | 7 | 0.06 | 23 |
| Letterer | gpt-5.6-luna | 0.2 | 8,000 | 8 | 300 | 6 | 0.07 | 44 |

Calls, cost and median time are from the round event logs. Several agents ran on more than one model
over time (Script Coordinator 4, Writer A/B 3 each), so a row's cost is not all from the model in its
file. Temperature follows the job: 0.1–0.3 for checkers and readers, 0.7–1.0 for writers and plotting.

- Concentrated spend on intake, as measured by `script_coordinator_share` = 474 of 1,079 calls (44%)
  [calls], by giving it the largest budget (64,000 tokens, 60 steps) to sort raw notes into the
  room's files.
- Spent most per call on reading, as measured by `cost_per_call`: Analyst $0.43, Cold Reader $0.30
  [USD/call], by running the full script through Claude Opus 5.5 with a 24,000-token reply budget.

### Agent types

| Type (tag) | Agents | Count |
|---|---|---|
| Coordinator / bible | Script Coordinator | 1 |
| Director | Director | 1 |
| Story | Plotter | 1 |
| Characters | Character Designer | 1 |
| Editor | Draft Editor | 1 |
| Writer | Writer A (image-led), Writer B (dialogue-led) | 2 |
| Reader / analysis | First Reader, Cold Reader, Second Cold Reader, Analyst | 4 |
| Layout / lettering | Layout Agent, Letterer, Press Check | 3 |
| Continuity / check | Continuity Editor (also Press Check) | 1 |

- Split the work into makers and checkers, as measured by `checker_agents` = 6 of 15 [agents]
  (4 readers, Continuity Editor, Press Check) running at temperature 0.1–0.3, by keeping every
  checker separate from the agent whose work it checks.

### Skills and config

- Kept know-how out of the agent brief, as measured by `skills` = 25 [.md files] in `skills/bible/`
  (9) and `skills/comic/` (16), plus `shared_deck.txt` and `shared_words.txt` for the `provoke`
  tool, by making each medium's craft a skill a tool adds to an agent.
- Assigned skills per agent in one file, as measured by `skills_per_agent` [skills]: Script
  Coordinator 9, Layout Agent 5, Writer A/B 3 each, Director, Plotter, Character Designer, the 3
  readers, Letterer and Continuity Editor 1 each, Draft Editor, Analyst and Press Check 0; every
  agent also gets 2 shared skills (`shared_craft`, `shared_house-style`), by listing them in
  `teams/comic.json`. A test checks every name in a team file exists.
- Configured each agent in its own file, as measured by `config_fields` = 8 [settings]
  (`temperature`, `max_tokens`, `max_steps`, `timeout`, `send_images`, `generate_images`,
  `image_model`, `extra`) plus `tier`, `model`, `tags`, `reads`, `outputs` in the frontmatter of
  `agents/<name>.md`.
- Made model choice overridable per world, as measured by `model_precedence` = 3 [levels]: the
  world's override for that agent, then the agent's `model:`, then the world's default for the
  agent's tier, by setting the AI endpoint, key and tier defaults per world in the website.
- Limited what each agent can touch, as measured by `write_scope` = the agent's own `outputs`
  [files] (`write_artifact` refuses anything else), `generate_image` only where
  `generate_images: true`, and readers with `context: minimal` getting 2 [tools] (`write_artifact`,
  `finish`) so they cannot browse the room.

### Modeled on the real world

- Modeled the room on a TV writers' room and a comic studio's full-script process (script,
  layouts, art, lettering), as measured by `real_world_roles` = 15 [job titles] (Script
  Coordinator, Director, Plotter, Character Designer, Draft Editor, 2 Writers, First Reader, 2 Cold
  Readers, Analyst, Layout Agent, Letterer, Press Check, Continuity Editor), by giving each agent
  one studio job and one deliverable.
- Kept the showrunner in charge, as measured by `human_gates` = 10 [gates], one after each phase,
  by having agents propose and the showrunner approve, pick, note or send back.
- Ran a blind audition like a real hiring call, as measured by 2 [writers] writing the same opening
  pages without seeing each other's, read cold by the First Reader, "a student handed the book as
  homework", who reports and never picks.
- Tested the script on real kinds of readers, as measured by `reader_views` = 2 cold readers on 2
  model families, plus the Analyst's 5 [personas] (the partner, the backer, a comic writer, a game
  designer, a streaming showrunner), the political read and a "smells like school" count
  (`teaching_pages` ≤ 3 [pages]).
- Planned agents as real people, as measured by the world-builder plan's design (`agents/gehry.md`
  as the example: one person, any medium, a skill per tool). Not done yet: agents are still job
  roles, and which people to use is your call.
- Added a way to study real masters, as measured by `understudy` = 1 [Claude Code agent] that builds
  `masters/<slug>/<slug>.md` from saved interviews and making-ofs so the room can ask "how would
  they solve this". No studies have been saved yet (`masters/` does not exist).

### Orchestration

| # | Phase | Agents, in order | Side by side |
|---|---|---|---|
| 1 | Intake | Script Coordinator (5 passes) | pass 4 rewrites 3 files at once |
| 2 | Development | Director → Plotter + Character Designer → Continuity Editor | Plotter, Character Designer |
| 3 | Draft edit (edit mode) | Draft Editor, one call per chapter | chapters |
| 4 | Audition | Writer A + Writer B → First Reader | Writer A, Writer B |
| 5 | Writing | picked writer → Continuity Editor | |
| 6 | Cold read | Cold Reader + Second Cold Reader | both readers |
| 7 | Analysis | Cold Reader + Second Cold Reader + Analyst | all 3 |
| 8 | Execution | Layout Agent → Continuity Editor | |
| 9 | Lettering | Letterer | |
| 10 | Press check | Press Check | |

- Orchestrated the room as a stage-gate pipeline, as measured by `phases` = 10 [phases] defined as
  data in `teams/comic.json` and run by `app/phases.py` and `app/room.py`, by giving each phase its
  agents, order, parallel groups and gate.
- Reran only what changed, as measured by `rerun_scope` = 1 [phase] (a phase never reruns the ones
  before it; each agent revises its own last draft against the note).
- Ran independent agents at once, as measured by `parallel_groups` = 4 [groups] (2 writers, Plotter
  + Character Designer, 2 cold readers, 2 readers + Analyst), plus `RENDER_WORKERS` = 8 and
  `FINAL_WORKERS` = 8 [pages at a time] for drawing and lettering.
- Made intake a fixed pipeline, not a tool loop, as measured by `intake_passes` = 5 [passes]
  (synthesis → open items → options → revision → facts) in `app/intake.py`.
- Let the late gates measure themselves, as measured by the execution gate checking page count,
  layout issues and `BLOCKERS:` lines from the Continuity Editor, rerunning up to **Fix passes**
  [passes] before asking you, and the Analyst's `VERDICT` line read by code, not a model.
- Looped the reading until it passes, as measured by readers → writer → readers rounds until both
  cold readers are won, both partners are at least partly satisfied and `teaching_pages` ≤ 3, or
  the budget is spent.
- Offered a one-button run, as measured by **Produce** taking all gates itself from development to
  page packets, and **Auto rounds** rerunning execution without review.
- Kept long jobs off the web app, as measured by a separate `worker` process
  (`python -m app.worker`, same image) on `world-builder`, so restarting the app no longer cuts off
  a round or a page; jobs are recorded in SQLite and survive a restart.
- Opened the room to outside clients, as measured by `mcp_tools` = 5 room tools + 3
  (`list_projects`, `reindex`, `page_prompts`) [tools] at `/mcp`.

### Models

| Model | Calls | Cost [USD] | Source |
|---|---|---|---|
| openai/gpt-5.6-luna | 813 | 18.75 | rounds |
| anthropic/claude-opus-5.5 | 63 + 5 | 21.17 + 0.31 | rounds + suggest |
| moonshotai/kimi-k3 | 63 | 14.41 | rounds (dropped) |
| openai/gpt-5.6-luna-pro | 42 | 6.36 | rounds |
| google/gemini-3.1-pro-preview | 30 + 77 | 3.97 + 8.01 | rounds + speakers/qa |
| google/gemini-3.1-flash-lite | 30 | 0.32 | rounds |
| google/gemini-2.5-pro | 21 | 2.58 | rounds |
| openai/gpt-5.6-sol | 5 | 1.41 | rounds |
| anthropic/claude-sonnet-5 | 4 | 0.75 | rounds |
| meta-llama/llama-3.3-70b-instruct | 4 | 0.02 | rounds |
| google/gemini-3.5-flash-lite | 6 | 0.01 | rounds |
| google/gemma-4-31b-it | 38 | 1.41 | local chat |
| gpt-4o-mini | 5 | 0.03 | local chat |
| openai/gpt-image-2.5-sunburst | 201 | 104.85 | art and lettering |
| google/gemini-4-argon | 87 | 141.29 | art check |

- Tried 17 models in production, as measured by `distinct_models` = 15 in logs + `embeddinggemma`
  + Llama 4 Maverick in agent files [models], by routing every call through one OpenAI-compatible
  endpoint (OpenRouter) set per world, with 3 tiers (`art`, `fast`, `thoughtful`; defaults
  Sunburst, GPT-5.6 Luna, Claude Opus 5.5) so an agent names a model or takes its tier's default.
- Offered 14 image models in the code (GPT Image 1/2/2.5 Flare/2.5 Sunburst, MAI 2.5/2.6, Gemini 3
  Pro Image, FLUX.2 and others), as measured by model ids in `app/`, `sheets/`, `tools/`, by letting
  Sheets roll several at once and keep score.
- Picked the image model by keep rate, as measured by `kept_rate`: GPT Image 2 28%, Gemini 3.1
  Flash Image 4%, FLUX.2 Pro 0% [picked/rolled], by logging every roll and pick in Sheets'
  `lineage.jsonl`, then defaulting to the models worth rolling.
- Ran the cheapest model that did the job, as measured by `cost_per_call`: GPT-5.6 Luna $0.023,
  Gemini 3.1 Flash Lite $0.011, Claude Opus 5.5 $0.34, Kimi K3 $0.23 [USD/call], by putting most
  agents on Luna and keeping Opus for the readers and Analyst.
- Ran a test model with no cost, as measured by `mock_calls` = 64 [calls] at $0 [USD] with a
  median of 315 [ms], by adding `tests/mock_openai.py` as a local OpenAI-compatible server.

### Logging

- Logged every model call, as measured by `usage_fields` = 22 [fields per row] in
  `logs/usage.jsonl` (time, world, version, run id, role, kind, provider, model, response model,
  price key, input/cached/image-input/output/reasoning/total tokens, cost, cost source, duration,
  status, error, log path), by writing one row per page, check and chat call.
- Kept the full request and reply for each call, as measured by `call_logs` = 1,618 [JSON files]
  (1,081 in campaigns, the rest in instance copies), by saving one file per call and pointing to it
  from the usage row.
- Recorded each run as a stream of events, as measured by `event_logs` = 299 [files] with 7,500+
  events: `usage` 1,081, `artifact` 1,041, `message` 781, `thinking` 658, `role_start` 635,
  `role_cost` 633, `context` 625, `role_done` 603, `run_start` 299, `run_cost` 298, `tool` 215,
  `warn` 189, `gate` 91 [events].
- Priced every call, as measured by `cost_source` = `provider` (OpenRouter's reported cost) or
  `pricing.json` (list prices per 1M tokens), with unknown models marked `unpriced` instead of $0.
- Compared experiments on the record, as measured by per-round, per-role and per-model totals from
  `scripts/timing.py`, by summing each round's call logs.
- Built an eval set for the art check, as measured by `eval_cases` = 25 [approved pages] in
  `_evals/art/cases.json`, each with the drawing, script, lettering mode and reference images, by
  freezing pages at approval; flagged and fixed pages join the same set.
- Moved logging per world on `world-builder`, as measured by one `usage.jsonl` per world, so a
  world's spend is its own.

### AI performance improvements

- Cut false art-check failures and wasted redraws, by moving the check from Llama 4 Maverick to
  Claude Opus 5.5 (2026-10-21) and having it read the page's own layout, not `script.md`, whose page
  numbers drifted.
- Made the art check stricter where it matters, as measured by `checks` = 7 [categories] with
  explicit rules (count fingers: a thumb and four), and on 2026-11-13 failed any art-only page with
  dialogue drawn in.
- Gave the art model consistent references, as measured by `MAX_REFS` = 6 [images per page] (style
  plate, key art, up to 4 character locks) and `locks` = 17 [Sunburst character locks], by sending
  the book's style and locked characters with every page.
- Stopped losing long replies, as measured by `warn` events where a cut-off reply carried on instead
  of losing its end (2026-10-18), by continuing truncated output.
- Guarded canon from lossy rewrites, as measured by `min_revision_ratio` = 80% [of file size] and
  `preservation_warnings` = 13 [runs] where distinctive names were checked and lost material was
  caught, by asking again, then refusing.
- Raised script quality by loop, not one pass, as measured by readers rerun until both Cold
  Readers are won or the budget is spent, by making the cold read a loop (readers, writer, readers)
  and running readers and the Analyst side by side in one round.
- Cut reading wait time, as measured by `parallel_readers` = 3 [agents per round] (2 Cold Readers +
  Analyst) instead of one after another.
- Kept rounds alive through bad tool calls, as measured by rounds that carry on after a malformed
  call (215 `tool` events logged), by repairing the call instead of ending the round (2026-09-19).
- Fixed slow or stuck models, as measured by `timeouts` = 2 × 600 [s] on Kimi K3, by dropping it for
  the second Cold Reader and raising that agent's limit to 900 [s]; gave the Layout Agent 1,200 [s]
  a call and one retry after a wall-clock timeout.
- Cut tokens for simple roles, as measured by `steps` = 1 call per agent and no tool loop for the 4
  Llama roles, by running them on the intake model with no thinking.
- Reduced repeat input cost, as measured by `cache_rate` = 18.7% in production rounds
  (15.4M of 82.6M [tokens]) and 29.1% in the local log (1.10M of 3.78M [tokens]).
- Lowered AI error impact, as measured by `error_rate` = 3.1% (33 of 1,079 [calls]) in rounds and
  1.5% (7 of 477) in the local log, by retrying busy errors at 60 s then 180 s and stopping on
  out-of-credit errors.
- Kept the AI's words in check, as measured by server-held limits on suggestions: at most 70% of a
  page's bubbles, 25 words a balloon, 2 balloons and captions a panel, 1 silent panel on pages of 3+
  panels, by rejecting replies that break them.
- Replaced an AI step with code where code was better, as measured by lettering `model_calls` = 0
  [calls] for 78 [pages] versus a 33% pass rate and $0.74 [USD/page] with the image model.

Note: `agents/cold_reader_b.md` on `world-builder` names Llama 4 Maverick, while commit `b33cb93`
(2026-10-10) moved the Second Cold Reader to Gemini 3.1 Pro. The logs show both models for this
agent. Worth checking which one is intended.

## Open items found while measuring

- The current working tree (`containers-refactor` plus uncommitted changes from another session)
  has 1 failing test: `tests/test_settings.py::test_example_env_lists_every_setting`
  (18 passed, 1 skipped, 2 xfailed).
- 37 of 62 local pages are not yet approved; the proof's QA findings for pages 36–59 were never
  applied (operations notes §5).
