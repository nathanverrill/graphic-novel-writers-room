# Writers' Room: operations notes (VM, proof, lettering)

What was learned running the Prosperity book on the VM, 2026-11-04 to 11-06.
Read this before changing the VM, the proof or the lettering.

## 1. The VM

| What | Value |
|---|---|
| Site | https://34-123-63-255.sslip.io (signed in) |
| GCP | project `voltaic-quest-502915-u7`, zone `us-central1-a`, instance `writers-room` |
| Repo on the VM | `/home/nathan/writers-room`, on branch `prosperity-showrunner`, matching git (33582c5 on 2026-11-06, the same commit as `main`). Only the book's own files show as modified: that's live work |
| Book | `campaigns/prosperity-book` (about 10 GB, mostly renders) |
| Containers | `writers-room-app-1` (the app), plus caddy, opensearch, seaweedfs, sheets, art and filebrowser |
| Disk | 49 GB, about 19 GB free (2026-11-06) |

**SSH**:
```sh
gcloud compute ssh writers-room --project voltaic-quest-502915-u7 --zone us-central1-a --command '...'
```
- You arrive as `nathanverrill`, not `nathan`.
- `/home/nathan/backups` is owned by root, so use `sudo` there.

**Inside the app**:
- The app answers on `http://localhost:8000` with no sign-in. Use curl from the VM for the API.
- The app keeps job state in memory, for example `studio.final_state`. A new process started with `docker exec ... python` sees an empty `{}`.
- So read a job's state from the API. For final lettering, that's `GET /api/projects/prosperity-book/proof`, which includes `final`.

**Deploying one file** (the app code is built into the image):
1. Back up first (§6).
2. `gcloud compute scp <file> writers-room:/tmp/`
3. `sudo cp /tmp/<file> app/<path>`, which updates the host copy.
4. `sudo docker cp app/<path> writers-room-app-1:/app/app/<path>`
5. **Python files only:**
   ```sh
   sudo docker compose -f docker-compose.yml -f deploy/gcp/caddy.yml restart app
   ```
   Static files (HTML, JS, CSS) need no restart.

Before copying, compare the VM's copy with the commit you last deployed (`md5sum`), so a change made only on the VM isn't overwritten. Before restarting, check nobody is saving work: look for `POST` or `PUT` in `sudo docker logs --since 15m writers-room-app-1`.

**Running a script inside the app**:
```sh
sudo docker compose -f docker-compose.yml -f deploy/gcp/caddy.yml exec -T app python - < script.py
```

## 2. Where a page's data lives

| File | What it is |
|---|---|
| `production/layouts.md` | **Each page's words, speakers, bubble positions and tails.** `lettering.write_spec` writes it and **puts the file's old modification time back**, so its timestamp says nothing about recent edits |
| `production/thumbnails.md` | The ASCII sketches drawn from the layouts. Rewritten on every edit |
| `production/script.md` | The **candidate script**, rebuilt from the layouts after each proof edit (`proof.write_candidate`). It is *not* Bob's draft |
| `drafts/0N-*.md` | **Bob's drafts. Never changed.** Chapter 3 is "The Price of Ownership" |
| `production/chapters.json` | Chapters by page: Prologue 1–4, Ch1 5–16, Ch2 17–35, Ch3 36–59, Ch4 60–78 |
| `production/proof.json` | Approved, locked pages, each with a snapshot of its approved layout |

**Renders** are in `renders/sunburst/`:

| Folder | Contents |
|---|---|
| `art/` | Art with no words |
| `lettered/` | The room's overlay lettering over the art. It costs nothing to rebuild |
| `overlay/` | The overlay layer on its own |
| `lettered-model/` | Pages Sunburst lettered whole |
| `previous/<YYYYMMDD-HHMMSS-mmm>[-label]/` | Copies kept before each redraw or lettering. Folder names **must start with the timestamp** |

- **Which version a reader sees**: the Studio shows the newest lettering made after the art was drawn, by file time (`studio._shown`). A newer overlay therefore hides an older Sunburst page without deleting it.
- **Pages 62–78 were rebuilt, not laid out** (2026-11-07). Their layout blocks had been lost. Panels come from the drawn gutters, labels and descriptions from `drafts/04-chapter-04.md`, and balloon positions and styles from the Nov 4 overlay SVGs. The panels carry no `shot`, `angle` or `horizon`, and the figure and object items are gone, so check a page's spec before redrawing its art. The backup is `/home/nathan/backups/20261107-before-panels-62-78/`.
- **The room letters the book itself** (2026-11-07). `app/lettering.py` draws every balloon, caption and screen from the layout with real glyph widths and outlined text, so the SVG needs no installed font. Each character's outline is stored once in the SVG's `<defs>`, and every letter refers to it. The book's font is `"font"` in `production/round-settings.json` (now `comic-neue-bold`). Each font is a file in `app/fonts/`, made once with `scripts/font_outlines.py` (fontTools runs locally only). To change the book's font, add the file, change the setting, and re-letter with `render.letter_pages(slug, "sunburst")`, which costs no model calls. Screens are pale yellow boxes and lettering is 15% larger than before. All 78 pages were re-lettered this way, so the Studio shows the room's lettering on each of them, and the Sunburst files stay in `lettered-model/`. The backup from before the switch is `/home/nathan/backups/20261107-lettering-switch/`.
- **Panels are measured from the art first**: the strict gutter check, then full-width gutters only (`lettering.band_rects`), then the spec's proportions. The second step fixed pages 8, 13, 30, 31, 34, 35, 50, 63, 65, 67 and 78. Positions on the unlocked ones were converted so each balloon kept its place on the page. Page 50 is locked and was left as it is, which moves it by less than 1%.
- **`layouts.md` keeps its modification time on purpose.** A Studio draw redraws every page whose art is older than the file, so after writing the file directly, put its old time back (`touch -d`), as `lettering.write_spec` does.

## 3. A page's versions: Edit, Save, Approve

On the Lettering page, `/letter?p=prosperity-book#<page>`, every drawn page is a **version**: 1 when it is first
drawn, then 1.01, 1.02 as it is saved. The major number is the **book version** being worked on: 1, plus one for
each book version saved by hand (`studio/book.json`). Nothing approves a page on its own.

| The page is | The bar shows | You can |
|---|---|---|
| Drawn, not approved | `Version 1.02 · Not approved` | **Edit…**, **Approve…** |
| Approved | `✓ Version 1.02 · Approved` | **revise** (= Edit…) |
| Being edited | `Editing — every change saves as you go` | **Save**, **Discard changes…** |

- **Edit…** opens the page: redraw the art from pinned notes (about $0.40), move and change the bubbles (free).
  Every change saves as it is made.
- **Save** closes the edit and records the next version, not approved. A Save with nothing changed only closes it.
- **Discard changes…** puts back the version as saved: words, placement, and the art if it was redrawn.
- **Approve…** works on a saved page only, and covers its art and its bubbles.
- **Nothing changes a page that isn't being edited**: the desk, the Studio page chat, a layout run, a bring back,
  a draw run (`proof.check_editing`, `proof.keep_saved`). Pages not drawn yet stay open for the room.
- **Every drawing is kept**, append-only, in `renders/sunburst/history/pNN/<time>-<what>/` (art.png, layout.json,
  meta.json). Not shown anywhere. A drawing that is the same as the one before is a hard link, so it costs nothing.
  Bringing back a book version never rolls this back.
- **Book versions** (Save version… on the desk, the list under Versions) share every file that hasn't changed
  since the last one, as hard links: a version costs only the pages that changed.
- **Chapter view** (View chapter on each chapter's row) scrolls the chapter as it stands; Esc closes it.
  **Download PDF** there, and **Book PDF** in the top bar, make the composites: the art with the room's
  lettering, no AI call, a summary page first, and each page marked with its version and whether it is
  approved or being edited.
- **Show Suggested** (desk toolbar) hides the script's words and shows the words the AI suggests for the page:
  fewer and shorter, leaning on the drawing. **Suggest words** is one look at the page by Opus (about $0.05,
  about 20 s); the answer is kept in `renders/sunburst/suggestions/pNN.json` until the page's words, its art or
  the prompt change. A suggestion only cuts, shortens, merges or rewords the page's own lines (`suggest._build`
  drops any line that comes from none of them). **Apply…** replaces all the page's words at once and saves the
  next version, not approved; the words before stay in the page's history. A page being edited can't take one.
  The script's words are the draft word for word (an edit-mode book's writing phase is told so), so this is
  where the room's rules for words are applied: the picked writer's `voice.md`, the Rules of thumb in
  `agents/_writers/craft.md`, and each speaker's **Voice** from characters.md plus their section of
  `rules/vocabulary.md`. The model also places each line in the drawing's calm space and aims its tail; inside a
  panel the spots are dealt out in reading order. The server holds every suggestion to: at most 70% of the
  page's bubbles, fewer words, 25 words a balloon, 2 balloons and captions a panel (the location header
  aside), and at least one panel with no words on a page of 3 panels or more. A reply that breaks them goes
  back once with what it broke (so some pages cost two calls); one that still does is shown with its
  problems and can't be applied. **✦ Change…** redoes the suggestion with a note ("keep Grandmother's
  repeat"); notes stack per page, newest winning, until **clear notes**.
- **Sunburst lettering is off** (`studio.SUNBURST_OFF`; `POST .../proof/final` answers 410). The notes below are
  from when it ran.

**Final lettering facts** (from `logs/usage.jsonl`, `kind: page-letter`):
- **Cost**: $0.27 a page on the first try, up to about $0.89 after 3 tries. The average is **$0.74 a page**: chapter 3 cost $17.71 for 24 pages.
- **Each try takes about 100–130 s.** Sunburst redraws the whole page, then a second model checks it, and it tries again up to 3 times.
- **Pass rate is about 1 in 3.** Chapter 3 passed 8 of 24 (39, 40, 44, 51, 52, 55, 56, 57), and 60–61 both failed. A page that fails the check is still lettered, so look at it by eye.
- **8 pages at a time** (`FINAL_WORKERS`, default 8; live on the VM since 2026-11-06). 15 pages took 19 minutes at 4 at a time; one at a time it would have been about 75.
- **Busy errors** (429, or OpenRouter's in-flight budget) wait 60 s, then 180 s, then try again.
- **Out of credits** (402 with `openrouter_credits`, "Insufficient credits") stops the run, and the pages not started say so. That happened on 2026-11-06: pages 45–59 failed within seconds before the fix.
- **OpenRouter's limits**: OpenRouter publishes no cap for paid models on requests at the same time. The real limit is the credit balance, so keep it well above the cost of a run.
- **Where to watch progress**:
  - `logs/usage.jsonl`: one line per lettered page, with `tries` and `check_pass`
  - the render status file, `status.json` under `renders/`: each page's `state`, `stage` and `error`
  - `GET .../proof`, then `final`

**Seeing and downloading pages**:

| What | Link |
|---|---|
| Studio, where each page shows its newest lettering | `/studio?p=prosperity-book` |
| One page | `/api/studio/prosperity-book/page/p60.png?kind=lettered-model` (or `kind=lettered`, `kind=art`) |
| Whole book, overlay lettering (no Sunburst) | `/api/projects/prosperity-book/render/sunburst/lettered.zip` (78 pages, 214 MB) |
| A page range as the Studio shows it | `/api/studio/prosperity-book/pages.zip?first=36&last=59&name=chapter-3` |

## 4. Rolling back

- **Bring back** in the Studio steps back one saved copy at a time, using the newest folder in `previous/` that holds that page's art. Copies are made only before an art redraw or a final lettering. **Edits to words and bubbles make no copy**, so bring back can't undo them.
- For edits you mean to undo, take a **checkpoint** first. The one made for chapter 4 is `/home/nathan/backups/20261106-ch4-checkpoint/`, with these contents:

| File | Contents |
|---|---|
| `production/` | `layouts.md`, `script.md`, `proof.json`, `characters.md` and `chapters.json` at 07:19 UTC |
| `renders/` | Art, lettered and overlay images for pages 60–78 |
| `ch4-pages.json` | Each page's layout as JSON |
| `before-today/.../layouts.md` | The layouts from before the 2026-11-06 edits |
| `restore-ch4.sh` and `restore_60_61.py` | The one-step restore of pages 60–61. `DRY=1 sudo -E sh restore-ch4.sh` only reports; `sudo sh restore-ch4.sh` restores |
| `sunburst-60-61/` | Copies of the Sunburst-lettered pages 60–61 |

**What the restore does**, in order:
1. Keeps the edited layouts, and copies of the overlay and Sunburst pages, in `previous/<time>-edited-60-61/`.
2. Unlocks the pages.
3. Writes back the old layout blocks.
4. Rebuilds the overlay and the candidate script.
5. Leaves the Sunburst file where it is. The rebuilt overlay is newer, so the Studio shows the original, but the Sunburst link still downloads the lettered version.

To restore other pages, copy the script and change `PAGES` and the source layouts file.

## 5. Known problems (not fixed)

- **Search on the VM doesn't work until the next deploy.**
  - The repo's `.env.example` now says `OPENSEARCH_URL=http://opensearch:9200`. The VM's `.env` still has `http://localhost:9200` (copied from the old example, and it overrides the Compose default). Fix the line in the VM's `.env` when deploying.
  - There's no Ollama on the VM. Search now falls back to keywords (`mode: keywords` in results), so it works once OpenSearch is reachable.
  - Until then the log fills with `search: reindex failed: ... Connection refused`.
  - Nothing else depends on search.
- **Keep the VM's code in step with git.** Deploy from a pushed commit: `sudo git fetch origin <branch>` then `sudo git merge --ff-only FETCH_HEAD` on the VM, then `docker cp` the changed files into the app and restart. Copying files by hand leaves the checkout out of step, as happened until 2026-11-06.
- **Branches**: `proof-approval` is merged into `prosperity-showrunner` and `main` (all at 33582c5, 2026-11-06). Its old worktree under `/private/tmp/...` can be wiped; use the main checkout.
- **Page 37, panel 2**: "Anything not worth having" still has no tail drawn by Sunburst.
- **The proof's QA findings for 36–59 were never applied** (tails pointing at the wrong figure, reading order, covered faces). Bob's punctuation changes on p39 and p44 were flagged, not changed.

## 6. Backups on the VM (`/home/nathan/backups`)

| Folder | Taken before |
|---|---|
| `20261105-before-bringback-fix/` | The bring-back folder-order fix |
| `20261105-2000-before-proof-deploy/` | The proof deploy: app code, the app inside the container, and a full tar of the book |
| `letter.html.before-hash` | The page-number-in-the-URL change |
| `20261106-before-parallel-lettering/` | The parallel lettering: app code, the app inside the container, the book's `production/` and `drafts/`, and status files (15 MB) |
| `20261106-ch4-checkpoint/` | Tonight's chapter 4 edits (§4) |
| `20261106-before-git-update/` | Bringing the VM's checkout up to git: code, the app inside the container, `production/` and `drafts/`, and the earlier uncommitted changes as a diff |

A full tar of the book is about 10 GB. Back up `production/` and `drafts/` (15 MB) unless the art itself is changing.

## 7. How to work on this (lessons)

- **Look at the live state before asking or acting.**
  - Who is editing what: `PUT /lettering/<n>` in the logs.
  - Which pages are locked: `proof.json`.
  - What is running: `usage.jsonl`, the status file, and `final`.

  Once, a question about which version to letter was rejected because the answer was already on the VM: the user had re-edited and locked the pages.
- **Back up before every VM change, and deploy only on a go-ahead.** No restart without one.
- **The cheap proof comes before Sunburst.** No Sunburst lettering until the words, the speakers and the tails are approved.
- **Never change Bob's words without an OK.** Edits go to the candidate script, and the drafts stay as they are.
- **Check each lettered page by eye.** The check fails often, and a failed check isn't always a bad page.
- **Report times in Central and money in dollars.** Usage logs are in UTC.

## Check the checker (the art check's eval set)

Backstage → **Check the checker** (`/evals`). The art check's claims are only evidence once a
person has judged them, so the room collects the cases and asks, one at a time:

- **Flagged drawings.** Every attempt the art check found a major problem on — redrawn or kept,
  pages, fixes, Sunburst-lettered pages and character locks — is saved with its claims, script,
  lettering mode and reference images. Each major claim (and each one the close-up overruled)
  is asked once: right, false alarm, or can't tell. Keys 1/2/3, s to skip, z to undo.
- **Fixes.** The drawing before a Fix, with your note: was it a mistake the checker should have
  caught, or just a change? The "mistake" answers are the checker's misses.
- **Approved pages.** Copied in as known good when approved (and on opening the screen), once
  per drawing. No question asked.

Everything is in `campaigns/<slug>/_evals/art/` (cases.json, one PNG per case, refs/ by
content hash); the underscore keeps agents from reading it, and git ignores it like renders/.
Nothing reruns the check against the set yet: that is the next step.

## Page versions (lettering page)

**page versions** in the page's state bar lists every saved version of that page, newest first,
each as its drawing with its own lettering laid over it (click for full size). While the page is
being edited, **Use this version** puts back that version's art, words and placement; what the
page had is kept in its history first. The page stays open: Save records the result as the next
version, Discard undoes it. Not editing, the list is for looking only.
