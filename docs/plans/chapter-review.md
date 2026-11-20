# Plan: chapter review, and parallel layouts

Written 2026-11-20, after chapter 5 of Prosperity was brought in on the VM (pages 79–92).
**Built the same day, not deployed.** Nothing touches the VM until the user says go.

## Built (2026-11-20, uncommitted on `containers-refactor`)

| Part | Where |
|---|---|
| One lock per book on `layouts.md` | `projects.layouts_lock`; held by `write_artifact`, `restore_version`, `studio._add_layout` and every lettering writer (`lettering._holds_layouts`). `render._write_lock` is gone |
| Chapter layouts at once | `studio.lay_out_pages`, `LAYOUT_WORKERS` (8); `POST/GET /api/studio/{slug}/layout`; **Lay out N pages** on the chapter row |
| Chapter review R1–R6 | `app/chapter_review.py`; `POST/GET /api/studio/{slug}/chapters/{name}/review`, `POST .../review/apply`; **Review chapter** on the chapter row, a dialog of fixes to tick |
| Facts to the art check | `chapter_review.facts_text` is added to the drawing prompt and the check in `render.page` and `studio.fix_page`, once a review has kept facts |
| Tests | `tests/test_layouts_lock.py` (fails with the lock taken out), `tests/test_chapter_review.py` |

**Tried on the real chapter** (a local copy of chapter 5 as first drawn, in a throwaway container):
$1.39 and 112 s for 14 pages. It found the watch on 7 pages (page 81's band too, which the by-hand
review let pass), Bi11bot's open paper, Adrian drawn old in the flashback, every white Alpha balloon,
the out-of-order lines, and the doubled text on 84 and 85. It missed Mera's present-day coat on 85.
The reorder put 27 of 31 out-of-order panels right, free; 4 are left to move by hand.

**Changed from the plan below:**
- **A speaker's balloon style is a book setting**, `"speaker_styles"` in `round-settings.json`
  (`{"ALPHA": {"invert": true, "no_tail": true}}`). Chapters 1–4 letter Alpha dark only 4 times in
  13, so no rule can be learned for Alpha. A style the book keeps (three in four, at least three) is
  still learned. **Prosperity needs the setting added before Alpha is checked.**
- **Each art problem is its own fix to tick**, but one page's ticked ones go into one redraw. Broken
  chapter facts start ticked; other beats start unticked. The page look reports at most three.
- Balloons and captions are put in order separately: a caption never takes a balloon's spot.
- A reorder is repeated up to three times, keeping the best arrangement; what's left is reported.
- The new page's draft isn't passed to its layout: `proof.draft` finds a page by its laid-out words,
  so it can't for a page with no layout. The script page already carries the draft.
- About **$0.10 a page**, not $0.06.
- Not done: reviewed claims into the eval set (Check the checker).

Two changes, both from what that run showed:

1. **Parallel layouts.** Laying out a new chapter is the one AI step that runs one page at a time.
2. **Chapter review.** The art check works one page at a time, so it misses mistakes that only show
   against the whole chapter. A Claude Code session caught them by reading the chapter end to end.
   The site should do the same.

## What the chapter 5 run showed

| Step | Wall time | AI time (sum) | Cost |
|---|---|---|---|
| Layouts, 14 pages, one at a time | 12 min | 11 min | $2.77 |
| Draw + art check + placement, 8 at once | 13 min | 80 min | $11.07 |
| Review by the Claude Code session | 4 min | (not logged) | (Claude Code plan) |
| Redraws, 9 pages at once | 6 min | 30 min | $5.44 |
| Re-place balloons, then hand fixes | 12 min | 11 min | $1.50 |
| **Total** | **49 min** | | **$21.07** |

Without review, the run would have taken 27 minutes and $13.93. It would have shipped these:

| Mistake | Pages | Caught by the art check? |
|---|---|---|
| Alex wears his watch. Bob locks it in the Covenant on page 1 of the chapter | 80, 83, 86, 87, 89, 90, 92 | once (83), as a side note |
| Mera in her present-day coat in a flashback 15 years earlier; Tomas drawn old | 85 | Tomas yes, Mera no |
| Bi11bot holds the stolen paper openly; the beat is that he hides it | 82 | yes, but it failed 3 tries and was kept |
| Alpha in white balloons. Its lines need `invert: true`, which the layout model left off | 83, 85, 86, 87, 88, 89, 91, 92 | no (lettering isn't checked) |
| Balloons over faces | about 10 pages | no |
| Balloons out of Bob's line order, or tails at the wrong speaker | 85, 86, 87, 88, 90, 91, 92 | no |

The pattern: the art check compares a page to **its own layout**. A fact stated once
(page 79's "his wrist bare") never reaches page 86's check. Lettering is never looked at after
placement.

---

## Part 1: parallel layouts

### Today

- `studio.lay_out_page(slug, n)` (`app/studio.py:1556`) starts one thread per page. The thread asks
  Opus for the layout, checks the words against the script, then `_add_layout` reads, edits and
  rewrites `layouts.md`.
- Two pages laid out at once can lose one page: both read the file, both write it, and the second
  write drops the first page's block. So on 2026-11-20 the pages were laid out one after another
  from a shell loop: 12 minutes for 14 pages.
- The same read-edit-write race exists for every writer of `layouts.md`:

| Writer | Lock today |
|---|---|
| `studio._add_layout` | none |
| `lettering.write_spec` (every balloon edit: `PUT /lettering/{page}`, delete, add) | none |
| `render.place_lettering` → `lettering.set_items` | `render._write_lock` (only against itself) |
| `projects` writes of the whole file (a run, `keep_saved`) | none |

### Change

1. **One lock for `layouts.md`.** Add `projects.layouts_lock(slug)`, an `RLock` per book. Take it
   around every read-edit-write of the file: `_add_layout`, `lettering.write_spec`,
   `lettering.set_items`, `projects` whole-file writes. `render._write_lock` goes away. The model
   call stays outside the lock; only the file edit is inside it, so pages still run in parallel.
2. **A chapter's layouts in one call.** `POST /api/studio/{slug}/layout` with `{"pages": [79, ...]}`
   or `{"chapter": "Chapter 5"}`. It lays out every page that has a script but no layout, up to
   `LAYOUT_WORKERS` (default 8) at once, and reports each page's state the way the page view does now.
   A **Lay out chapter** button on the chapter's row calls it.
3. **Neighbours for manner.** Each page is shown its two nearest laid-out pages "for manner". In
   parallel, every new page sees the last pages of the chapter before, not the page before it.
   That is fine for manner, which is about how descriptions are written. Pass the chapter's own
   draft page (`proof.draft`) as well, so each page still gets Bob's page function and layout rows.
4. **Tests.** A test that runs 14 `_add_layout` calls from threads and checks all 14 blocks are in
   the file, in page order. A test that a balloon edit and a layout add at the same moment both land.

**Expected:** 14 pages in about 1.5 minutes instead of 12, at the same cost (about $0.20 a page).

---

## Part 2: chapter review

### What it does

A **Review chapter** button on each chapter's row. It returns one report for the chapter, in the
form the Claude Code session gave by hand:
- the problems, by page;
- for each one, a ready fix and its cost;
- each fix with a checkbox.

**Apply checked** runs the fixes, then reviews the changed pages again. Nothing is approved by it.

### The steps

| # | Step | How | Cost |
|---|---|---|---|
| R1 | **Chapter facts.** Read the showrunner's draft of the chapter once. Pull out what holds across its pages: props and where they are (the watch is locked in the Covenant), who is in flashback and how they look then (Mera in her late thirties in a grey field coat), injuries, time of day, who knows what | one Opus call per chapter, JSON out, kept in `studio/review/<chapter>/facts.json` until the draft changes | about $0.10 |
| R2 | **Rule checks** (no AI) | Alpha's lines have `invert: true` and no tail; every balloon's speaker is in the script's line for it; balloons read in the script's line order inside each panel (positions against item order); captions too; no item outside its panel | free |
| R3 | **Page look.** Each lettered page (the overlay PNG, not the art alone) with: the chapter facts, the page's draft page, the page's items in order, the cast's visual locks. Asks: facts broken; script beats missing; balloons over a face, a hand or the panel's subject; tails at the wrong speaker; text drawn into the art twice | one Opus vision call per page, in parallel; claims about hands and faces confirmed on a close-up as `artcheck` does now | about $0.06 a page |
| R4 | **Fixes.** Each problem becomes one of: a redraw note (art); a balloon change, as positions or `invert` (lettering); "re-place this page" (`place_lettering`, tails_only false); or "leave it", with the reason | built from R2 and R3, no extra call | free |
| R5 | **Report.** Grouped as art (costs money) and lettering (free), with each page's thumbnail and the claim beside it | page in the Studio, `studio/review/<chapter>/report.json` | free |
| R6 | **Apply.** For checked fixes: open the page (`proof.edit`), redraw with the note (`studio.fix_page`, in parallel across pages), apply balloon changes (`lettering.set_items`), save (`proof.save`). Then run R2 and R3 again on the changed pages | existing APIs | redraws about $0.40–1.20 a page |

For a 14-page chapter: about **$1** and **2 minutes** for the review. Then whatever redraws you
check.

### Details that matter

- **Item indexes.** `GET /lettering/{page}` returns the lettered items only, each with `"i"`, its
  index among *all* the page's items, figures included. `set_items` takes that `i`. On 2026-11-20 a
  hand fix used the position in the returned list instead and darkened six wrong balloons. R4 must
  carry `i`, never the list position. Add a test.
- **The overlay rebuild is a background thread** (`main._proof_changed`). Two quick edits in a row
  sometimes left a page's PNG stale. Apply should rebuild each changed page's overlay once at the
  end, in the request, and only then run R3 again.
- **Reading order** is decided by position, so a panel with many balloons may have no clean
  arrangement. R2 reports it; R4 offers a placement; the person can still drag balloons.
- **Bob's words are never changed.** R4 never offers a word change. A problem with the words is
  reported as a note for the showrunner.
- **Facts come from the draft only**, never invented. Each fact quotes the line it comes from, and
  the report shows it, so a wrong fact is easy to spot and delete.
- **The art check stays as it is.** R1's facts can also be passed to it (the `script=` text in
  `render.page` and `studio.fix_page`), so new drawings are checked against them too. That's a
  small second change, worth making once R1 exists.
- **Every claim is evidence, not a verdict.** Reviewed problems go to the eval set
  (`app/evalset.py`), so Check the checker can score the reviewer the way it scores the art check.

### Where the code goes

| File | What |
|---|---|
| `app/review_chapter.py` (new) | R1–R4: facts, rule checks, page look, fixes |
| `app/studio.py` | `review_chapter(slug, chapter)`, `apply_review(slug, chapter, fixes)`; both run as jobs in `jobs.JobTable` |
| `app/main.py` | `POST /api/studio/{slug}/chapters/{name}/review`, `GET` its report, `POST .../review/apply` |
| `app/static/letter.*` or the Studio chapter row | the button, the report, the checkboxes |
| `tests/` | rule checks on a fixed layout; the `i` index; apply on a test book with a fake model |

### Order of work

1. Part 1 (the lock, then the chapter layout call). Small and on its own.
2. R2, the rule checks. No AI; it alone would have caught the Alpha balloons and the order problems.
3. R1 and R3, then R4–R6.
4. Pass R1's facts to the art check.

Each step is one commit, tested locally on a copy of the book. The VM gets it with a backup first
and on a go-ahead, as the operations notes say.
