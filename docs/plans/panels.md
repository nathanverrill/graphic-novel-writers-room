# Plan: panels as first-class assets

Written 2026-11-25. **Not built.** Nothing runs until the user says go.

## What it is

Today the page is the unit of art. `render.page()` draws one PNG per page, the art check redraws the
whole page, and a Studio art fix sends the whole page back to the model. Panels exist only as
rectangles in `layouts.md` (for lettering). A fix to panel 3 can change panels 1, 2, 4 and 5.

After this change:

- A **panel** is its own asset: art, prompt, references, check result, and versions.
- A **page** is a composition: the grid, gutters and balloons, pointing at one version of each panel.
- Editing a panel's content and arranging a page are separate jobs. Arranging costs no model calls.
- Kept panels go into a **library**, to be found and reused on other pages, chapters and remakes.

## Why

From `logs/usage.jsonl` (94 pages, 177 page draws):

| | Now | Panel-level (est.) | Saved |
|---|---|---|---|
| Check retries (155 extra calls) | ~$46 | ~$15 | ~$31 |
| Studio redraws (31 pages, 84 extra draws) | ~$47 | ~$15 | ~$32 |
| **Total** | **~$93** | **~$30** | **~$60** (≈40% of drawing, ≈$0.65 a page) |

The estimate assumes a panel call costs about a third of a page call. Stage 0 measures it.
Not counted: fewer chains of redraws, because a fix no longer breaks the panels next to it.
Not touched: Sunburst lettering ($48) and QA ($148).

## Rules

- **The first pass stays a full page.** One call draws the page, so style, light and continuity hold
  across gutters. The page is then cut into panels. Drawing every panel alone from the start would
  cost about 5× (about 5.4 panels a page) and look less like one page.
- **A panel edit never changes another panel's pixels.** The page is assembled from saved panel art.
- **A panel's words stay the script's.** Balloons already carry `"panel"` in `layouts.md`; that does not
  change. No rewording, ever (see the rule on Bob's words).
- **Every panel edit keeps the version before it.** Nothing overwrites.
- Model is Sunburst only. The art check (Claude Opus 5.5) runs on every new panel, with the standing
  checklist (hands, poses, eyelines, tails).
- No world names in the code. Storage goes through the existing S3 sync (plain boto3).

## Data model

Flat files, side by side, under each world's comic folder (names follow the world-builder layout):

```
comic/
  panels/
    p01-1_v1.png             panel art, cut from the page or drawn alone
    p01-1_v2.png
    p01-1.json               the panel's record (below)
  pages/
    p01.json                 the composition: grid + which panel version goes where
  library.json               the index of kept panels, for search and reuse
```

`p01-1.json`:

```json
{
  "id": "p01-1",
  "source": {"page": 1, "panel": 1},
  "current": 2,
  "versions": [
    {"v": 1, "art": "p01-1_v1.png", "from": "page-cut", "rect": [0, 0, 1, 0.33], "cost": 0.0,
     "check": {"pass": true, "problems": []}, "time": "..."},
    {"v": 2, "art": "p01-1_v2.png", "from": "edit", "note": "her left hand has five fingers",
     "refs": ["plate", "alex-sunburst", "p01-2_v1"], "cost": 0.11, "check": {...}, "time": "..."}
  ],
  "tags": {"characters": ["ALEX"], "places": ["terrace"], "props": ["contraption"], "shot": "wide"}
}
```

`pages/p01.json`:

```json
{"page": 1, "layout": "layouts.md#1", "panels": [{"slot": 1, "panel": "p01-1", "v": 2}, ...]}
```

- The panel description, shot and angle stay in `layouts.md`, which is still the source of truth.
- A page version is just its `pages/pNN.json`. A saved book version copies those small files, and
  the panel PNGs are hard links (the `_copier` in `studio.py` already does this).
- A library panel used on another page is the same file, referenced by id and version. It is never
  copied, so a fix doesn't fork it silently.

## How a panel is drawn

1. **Cut.** After the page is drawn, use `lettering.detect_rects()` to find the drawn grid and
   save each panel as `pNN-K_v1.png`. Cost $0.
2. **Edit.** Redraw one panel with these references:
   - its own current art ("keep this, change only ...")
   - the style plate
   - the locks of the characters in that panel only
   - its left and right neighbours ("match light, colour and continuity")

   It is drawn at the panel's aspect ratio, then checked by `artcheck.draw_checked` with the
   panel's description as the script.
3. **Compose.** Paste each panel's current version into its slot on the page grid, draw the gutters,
   then lay the balloon overlay on top. Cost $0. The lettering placement saved in `layouts.md`
   (percent of the panel) still fits.
4. **Check retries per panel.** Run the page check once on the first pass. If it fails, retry only
   the panels the problems name, not the page.

If the image endpoint supports a mask, an edit can be a masked redraw of the full page with the
other panels kept by the paste. Stage 0 finds out which way looks better.

## Studio

- Click a panel on the proof to select it. The page chat then works on that panel only. An ART fix
  quotes the panel cost, not the page cost (`COST_PAGE` becomes `COST_PANEL`, set from Stage 0).
- Each panel has a strip of its versions. Picking an older one re-composes the page for free.
- **Arrange** mode lets you swap two panels, change a panel's size in the tier, or pull a panel
  from the library into a slot. No model calls. Balloons follow their panel.
- **Library** view lets you search kept panels by character, place, prop or shot, and see where each
  one is used.

## Stages

| Stage | What | Done when |
|---|---|---|
| 0. Measure | Cut 5 pages into panels; redraw 2 panels on each, alone and as a masked page edit. Log the cost per call and the art check. | Real panel cost known; method picked; the user has seen the results |
| 1. Paste-back | Today's page fix, but only the target panel's rectangle is pasted onto the old art. No new data model. | A panel fix leaves the other panels pixel-identical |
| 2. Panel records | `panels/`, `pages/` files; cut on every first draw; compose step; existing pages migrated by cutting their current art (with a backup first) | Every page re-composes from panels with no visible change |
| 3. Panel edits | Panel-scoped Studio fixes and per-panel check retries; version strip | A fix costs a panel, not a page; ledger shows `kind: "panel"` |
| 4. Arrange | Swap, resize and reorder panels; balloons follow | Rearranging a page costs $0 |
| 5. Library | Tags at cut time (from `layouts.md` cast and props), search, reuse across pages and worlds' own remakes | A panel can be used on two pages and found by character |

Stage 1 gets the main benefit (fixes don't change other panels) in about a day, before the bigger
change.

## Risks

- **Seams.** A redrawn panel may not match its neighbours in light or line weight. The neighbour
  references and the art check ("matches panels either side") handle it. If they don't, fall back to
  the masked page edit.
- **Grid detection.** `detect_rects` can miss panels on irregular pages (splashes, insets,
  bleeds). In that case use the `layouts.md` rects, and treat a splash as one panel.
- **Art across gutters.** A figure or effect that breaks a panel border belongs to both panels. Mark
  the page `"breaks": true` and edit it as a whole page.
- **Migration.** Cutting existing pages changes nothing you can see, but it is still a change to
  live data. Back up on the VM first, and get a go-ahead before any deploy.

## Open questions

- Does the OpenRouter images endpoint take a mask for Sunburst? (Stage 0)
- Should the library be per world only, or can a remake world pull from its source world's panels?
  The current rule is that a world reads only its own bible.
