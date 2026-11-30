# Plan: the room and its outputs

Written 2026-11-15. It builds on [world-builder.md](world-builder.md): one world, one bible, and
tools that make things from it. **This is a plan only.** No code changes and no files move until
the user says go. Nothing here touches the VM or the live Minecraft server.

## The idea

**The room writes the story. The graphic novel is one output among five.**

Today the writers' room is one pipeline from intake to lettering. It splits in two:

- **The room** (phases 1–7 today: intake, development, draft edit, audition, writing, cold read,
  analysis) makes the four inputs every output reads: script, canon, locks and creative notes.
  It names no medium.
- **Outputs** each turn those inputs into one thing. They are equals: one tab and one team file
  each, and each can be installed or not.

This settles world-builder.md's open question 4 ("the writers' room stays core"): the room stays
core, the comic doesn't.

| Output | What it hands over |
|---|---|
| **Graphic novel** | page packets, drawn pages, a lettering layer, the lettered book as PNGs or a PDF (today's phases 8–10: execution, lettering, press check) |
| **Minecraft** | a datapack of build functions, plus `.nbt` structures for `/place template` |
| **Blender** | a `.blend` file and a `.glb` per asset, with preview renders |
| **LEGO** | an LDraw model (`.mpd`) with build steps, a parts list, and step drawings rendered in Blender |
| **Roblox** | an `.rbxmx` model per set, with optional `.glb` meshes for MeshParts |

Every output reads the same four inputs, so a place looks the same in all of them:

| Input | Where it lives today | What an output takes from it |
|---|---|---|
| **Script** | `comic/script.md` (and `layouts.md` for camera angles) | which places, props and vehicles appear, on which pages, and what happens there |
| **Canon** | `bible/` (`world.md`, `story.md`, `facts.md`, `characters/`, `places/`, `props/`) | what each thing is, who made it, what it is made of |
| **Locks** | `<name>_lock.png` in the bible, `facts.md`, and a new **palette lock** per place | the look that must not drift, and hard facts (for example, "the gauge reads 62%") |
| **Creative notes** | `rules/` and the showrunner notes (`app/notes.py`) | the showrunner's direction, now with a tool tag so a note can target one output or all of them |

**The script stays as it is.** It is written in pages and panels today, and that's fine: the other
outputs read it scene by scene, and the breakdown (below) maps pages to places. A scene-only
script that names no medium is possible later, but nothing here needs it.

Where the files go:

```
worlds/prosperity/
  input/  rules/  bible/        the room's inputs and canon (as world-builder.md)
  script/                       script.md, notes, cold reads, analysis: the room's output
  sets/                         breakdown.md and one brief per place: shared by every output
  comic/                        the graphic novel: layouts, packets, art, lettering
  minecraft/  blender/  lego/  roblox/
```

`comic/` keeps its name so the API and the VM's layout don't change; its tab is labelled
"Graphic novel".

## Rules (on top of world-builder.md)

0. **No output is special.** The graphic novel gets nothing the others don't. The
   room's screens name no medium; anything comic-only (page counts, balloons, the press check)
   moves into the graphic-novel output.
1. **One agent, every medium.** Gehry is one file. The maker adds "build it in blocks", "build it
   in bricks" or "model it in Blender" as a skill.
2. **The brief is medium-neutral.** An architect or look designer writes it once per place. Each
   maker turns that brief into its own spec. A change to the brief reaches every medium; a change
   to one medium's spec reaches only that one.
3. **Builds are code.** Every output comes from a seeded generator kept with the world, so a
   rerun is identical and a fix is one rerun. This is how the Basin already works
   (`adventure/*/generate.py`).
4. **Nothing deploys itself.** A maker's output is a file in `worlds/<w>/<maker>/`. Putting it on
   a live server, a Roblox account or a store is a separate step, and only on the user's go.
5. **Makers run code in their own container** (rule 7 of world-builder.md), and talk to the app
   only through its API (rule 6). The app never runs Blender or a generator itself.

## The agents

The Basin repo already has the people (`evoke-prosperity-minecraft/.claude/`): 37 agents and
129 skills, written for Claude Code. They fall into three groups:

| Group | Agents | Skills | Serves |
|---|---|---|---|
| **Architects** | Aalto, Ando, Bawa, Brunelleschi, Corbusier, Gaudí, Gehry, Hadid, Kahn, Kuma, Mies, Niemeyer, Palladio, Sinan, Tange, Wren, Wright | `architect-brief`, `<name>-principles`, `<name>-review` and topic skills | every maker, and the comic's layouts |
| **Look designers** | Carter, Cole, Ferrand, Fraser, McQuarrie, Mead, Sipos, Vermette | `art-direction-brief` and their own | every maker, and the comic |
| **Minecraft builders** | BdoubleO100, Cortezerino, Grian, Keralis, Pearlescent Moon, RagePlaysGames, Rizzial, Mythical Sausage, Scar, synn0, Zaypixel | 55 builder skills, plus `mc-generator` | Minecraft, and Roblox for blocky sets |
| **Checker** | world-check | — | every maker (it becomes medium-neutral; see step 4) |

None of the 74 architect and look-designer skills mention blocks or Minecraft, so they move over
unchanged. This also settles world-builder.md's open item "the agents are still job roles, not
real people": these are the real people, tagged `architect`, `look`, `builder`.

**One difference matters.** In Claude Code these agents run generators with Bash and inspect a
world copy. The room's agent loop (`app/agent.py`) can only read and write files and make images.
The makers add three tools to that loop, run in the maker's container:

| Tool | Does |
|---|---|
| `run_generator` | runs the world's generator for one asset in a sandbox (no network, a time limit, writes only to the asset's folder) and returns its log |
| `render_preview` | returns images of the output: an isometric and an eye-level view for Minecraft, LEGO and Roblox, and a Blender render for all four |
| `validate` | the maker's own automatic checks (below), returned as a list of failures |

## The graphic novel as an output

It keeps today's phases 8–10 unchanged: layouts and page packets, drawing with the art check,
lettering, and the press check, with today's agents (Layout Agent, Letterer, Press Check, and the
Continuity Editor). Two things change:

- Its layouts can read `sets/<place>/brief.md` and the place's lock image, so a page draws the
  same Old Works that Minecraft builds. The `layout_near-future-set-design` skill gives way to
  the place briefs.
- `teams/comic.json` splits into `teams/room.json` (phases 1–7) and
  `teams/graphic-novel.json` (8–10). The writers' comic-craft skills
  (`writers_actual-script-writing` and the others) stay with the room, because the script is
  still written in pages.

## The pipeline for the other outputs (the first two phases shared)

| | Phase | Who | Output | Gate |
|---|---|---|---|---|
| 1 | **Breakdown** (shared) | Script Coordinator + a set skill | `sets/breakdown.md`: every place, prop and vehicle in the script, with pages, scene action, and links to the canon and locks. New places get `bible/places/<name>.md` | **Approve the list**: what gets built, and in which media |
| 2 | **Design** (shared) | the architect or look designer chosen per place (the room suggests one from the agent tags; you can override) | `sets/<place>/brief.md`, plus a **palette lock** (`<place>_palette.json`: named materials, each with its colour and its Minecraft block, LEGO colour, Roblox material and Blender material) | **Approve the brief**, once for every medium |
| 3 | **Spec** | a builder skill per medium | `<maker>/<place>/spec.md`: size in that medium's units, a parts plan, and what to leave out | **Approve**, or skip it |
| 4 | **Make** | the builder, with `run_generator` | `<maker>/<place>/generate.py` and its output | none: it goes straight to the check |
| 5 | **Check** | `validate`, then the designer from phase 2 reviews the previews against the brief and the locks, then world-check applies `rules/` | `<maker>/<place>/check.md`. A major problem goes back to Make, up to three tries, like the art check | **Keep, note, or send back** |
| 6 | **Package** | code, $0 | the download (below) | **Download** |

Phases 1–2 are paid for once. A new medium for a place that is already designed starts at phase 3.

## Each maker

### Minecraft

- **Output:** `datapack/` (functions, like `cavern:build72`), `.nbt` structures (the Basin already
  has `tools/world-tools/export_structure.py`), and `world.json`'s target namespace and origin.
- **Checks:** every block id exists in the target version; every block is one that Bedrock
  (Geyser) players can see too; there are no stray water or lava sources (the pipe build's leak
  sweep); routes are reachable; the build stays inside its box.
- **Previews:** a top-down map (as `pipe-topdown.png`) and an isometric render.
- **Prosperity:** the Basin repo stays the home of the live world. The maker writes a generator
  into `worlds/prosperity/minecraft/`; moving it into `adventure/<place>/` and deploying stay
  manual, under WORLD_CONFIG.md's rules.

### Blender

- **Output:** a `bpy` script per asset, run headless (`blender -b -P generate.py`) in the maker's
  container. It saves a `.blend` with named collections and materials from the palette lock, a
  `.glb` per asset, and renders.
- **Scale:** metres. One Minecraft block is 1 m, so a Minecraft spec and a Blender spec agree.
- **Checks:** the file opens; there are no non-manifold meshes on printable props; the polygon
  count is under the world's budget; every material comes from the palette lock.
- **Characters:** sets and props first. Characters come later, built against their lock image,
  because they need rigging and are the hardest to keep on-model.

### LEGO

- **Output:** an LDraw `.mpd` (the open text format: parts by LDraw part number, colours by LDraw
  code, `0 STEP` for each build step), a parts list as a CSV (part, colour, count), and
  **instruction drawings**: one image per step, rendered in Blender through the LDraw importer,
  laid out as pages.
- **How:** the generator builds a voxel model of the set first (shared with Minecraft, see
  below). Code then turns the voxels into bricks: it merges cells into the largest standard
  bricks, staggers the joints between layers so the model holds together, and orders the steps
  bottom-up. The builder's spec adds the detail parts (slopes, tiles, plates) by hand.
- **Checks:** every part and colour exists in the LDraw library; every brick rests on another
  (nothing floats); there are no long unbroken seams; the part count is under budget;
  optionally, every part–colour pair is a real one.
- **Name:** the output is internal. Anything public calls it a brick model and not LEGO,
  because LEGO is a trademark.

### Roblox

- **Output:** an `.rbxmx` (Roblox's XML model) per set, built from Parts with Roblox materials
  from the palette lock. Sets with curved or organic parts also get `.glb` meshes from the
  Blender maker, for MeshParts.
- **How:** blocky sets come from the shared voxel model, merged into the fewest boxes. A Luau
  script is included only when the set has something that moves (a door, a valve).
- **Checks:** the file parses (with Lune, a standalone Luau runtime); the part count is under
  budget; everything is anchored; no scripts other than the ones the spec lists.
- **Publishing** to a Roblox account (Open Cloud) is a separate step with its own key in AI
  Config, never automatic.

## One voxel model under three makers (recommended)

Minecraft, LEGO and blocky Roblox sets are all grids. If phase 4 writes **one voxel model per
place** (a grid of named palette materials, saved as `voxels.npz`), then each of the three makers
is a converter:

- voxels → Minecraft blocks (a lookup in the palette lock);
- voxels → bricks (merged and staggered);
- voxels → Roblox Parts (merged into boxes).

Blender reads the same model as a blockout and refines it into meshes. A place then has the same
shape in every medium, and fixing the model fixes all four. Build-specific detail (Minecraft
stairs and trapdoors, LEGO slopes, Blender bevels) is added by each maker on top.

## Changes to today

| # | Today | Becomes |
|---|---|---|
| 0 | One pipeline, `teams/comic.json`, intake to press check | `teams/room.json` (phases 1–7) and `teams/graphic-novel.json` (8–10); the room's screens and the Overview name no medium; the nav lists outputs side by side |
| 1 | Architects, look designers and builders in `evoke-prosperity-minecraft/.claude/` | `agents/<name>.md` and `skills/{architect,look,minecraft}/` in world-builder, tagged; the Claude Code copies are generated from them so the Basin keeps working |
| 2 | world-check reads `WORLD_CONFIG.md` | it reads `worlds/<w>/rules/`. The Basin's rules (no compass directions, Last Chance naming, simulation framing) become `rules/` files in `worlds/prosperity/` |
| 3 | Locks are character images and a style plate | plus place lock images and a palette lock per place |
| 4 | Showrunner notes are for the comic | each note gets a target: `all`, `comic`, `minecraft`, `blender`, `lego`, `roblox` |
| 5 | `app/agent.py` has six tools | the makers add `run_generator`, `render_preview` and `validate`, run in the maker container |
| 6 | `/worlds/<w>/minecraft` waits for a tool | four tabs, shown when each maker is installed; each lists sets with their status in that medium |
| 7 | `tools/` has no maker | `tools/makers/`: one image with Python, numpy, Blender (headless), the LDraw library and Lune, in `world-builder-tools` |

## Order

1. **Split the room from the graphic novel** (change 0). Every agent gets the same texts in the
   same order as before, so a book made after the split matches one made before. A test checks
   that.
2. **Move the agents** (change 1): the agent files, the tags and a team file per output. A test
   checks every name. No new behaviour yet.
3. **Breakdown and design** (phases 1–2, changes 3–4). These pay off even before the new outputs
   exist: the graphic novel's layouts can use the same place briefs.
4. **The maker container, and Minecraft first** (changes 5–7), on one place from the script.
   Suggested: the Old Works junction (script pp. 24–32: the two pipes, the gauge, the Measure's
   panel, the valve). It is a real next build for the Basin, so the result can be checked
   against a world that already works.
5. **The voxel model and Blender**, for the same place.
6. **LEGO**, for the same place.
7. **Roblox**, for the same place.
8. Then the rest of the breakdown, a place at a time.

## Open questions

1. **LEGO "drawings":** step-by-step building instructions (as planned above), or only
   renders of the finished model?
2. **Roblox:** files you import into Roblox Studio (as planned), or publishing to an account?
3. **Characters:** sets and props only at first (as planned), or characters in Blender and
   Roblox from the start?
4. **Which repo:** world-builder (branch `world-builder`), as planned.
5. **The script's form:** keep writing it in pages and panels (as planned), or have the room
   write scenes and let the graphic novel break them into pages?
