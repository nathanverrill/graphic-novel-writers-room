# Writers' Room

![Page 55 of Prosperity in English and Brazilian Portuguese](examples/prosperity-p55-en-pt.jpg)

*Page 55 of* Prosperity *(story by Bob Hawkins), in English and Brazilian Portuguese. The art
carries no words: each language is lettered on its own layer over the same drawing.*

*Another example: a 24-page book produced end to end in the room — written, laid out, rendered
and lettered. **[Download it as a PDF](examples/example-novel-art.pdf)** (24 pages).
The example art is inspired by and generated based on characters created by students at the
CU Boulder creative hackathon.*

> **Prototype, not a product.** This is proof-of-concept code, developed at speed with
> assistance from Claude Code. Elements have been user tested. It is not yet intended for
> production use.

A web-based, agentic writers' room for graphic novels: **fifteen agents across ten phases**,
on four models from three labs, with the showrunner approving every stage. It writes the book,
lays out every page as a **page packet** (a complete brief for an image model, with **no text
on the page**), draws the pages with an art check on every drawing, and letters them itself
as a separate layer over the art. The words can change, or be translated, without
redrawing anything.

### Why it is built this way

One-shot AI hands you a whole book to keep or throw away: words drawn into the art come out
garbled, characters drift from page to page, and one late fix means redoing everything. The
room is a stage-gate pipeline modeled on a TV writers' room and a comic studio's full-script
process (script, layouts, art, lettering), built on six principles:

- **The showrunner holds every gate.** Agents propose; you approve, pick, note or send back.
- **Everything is editable.** The book lives in plain files - story, characters, world, script,
  layouts - that you, the agents and Riff edit one section at a time.
- **Change the smallest thing.** A phase reruns alone; a redraw is one page.
- **Text stays separate from art.** Pages are drawn with no words; the room letters them as a
  layer. A text change costs $0 and takes seconds, against about $0.40 and two minutes a page to
  redraw (about $28 for a 72-page book), and the approved art cannot drift because it is never
  touched. See **Changing the words, and translating them**.
- **Consistency is locked in.** One style plate and a lock image per character go with every
  page, and an art check sends back any drawing that drifts.
- **Many readers, fast.** Agents work side by side, two writers audition, and two cold readers
  and an analyst read the script before anything is drawn.

### How a book gets made

```mermaid
flowchart LR
  M[Your material<br/>input/ rules/ drafts/ references/] --> I[Intake<br/>Script Coordinator]
  I -->|open items, you answer| G1{{evoke}}
  G1 --> D[Development<br/>Director, Plotter,<br/>Character Designer]
  D --> A[Audition<br/>Writer A vs Writer B]
  A -->|First Reader| W[Writing]
  W --> C[Cold read x2<br/>+ Analyst]
  C -->|cut pass| W
  C --> L[Layouts<br/>one JSON block a page]
  L --> P[Draw<br/>Sunburst]
  P --> K{Art check<br/>Opus 5.5}
  K -->|major problem, up to 3 tries| P
  K --> B[Balloons placed<br/>Opus 5.5]
  B --> T[Lettering layer<br/>code, $0]
  T --> O[Pages: art / overlay / lettered]
```

Each box is a phase you can rerun alone, and the showrunner holds the gate after each one.
Words live in `layouts.md` and are drawn over the art by code, so the loop from **T** back to
itself (change a line, letter it again) costs nothing; only **P** spends money.

## Quick start

The fastest path, with Docker:

```sh
git clone https://github.com/nathanverrill/graphic-novel-writers-room
cd graphic-novel-writers-room
export WRITERS_ROOM_SECRET="<a long random string>"   # locks each world's API key; keep it in your shell profile
docker compose -f compose.infra.yml up -d             # search and the object store (and the network)
docker compose up -d --build                          # the app and the worker
docker compose -f tools/compose.yml up -d --build     # the tools: Sheets, Art, the sprint tools (optional)
# then open a book and set its endpoint and key under "AI Config" (top right)
```

Open http://localhost:8000 and:

1. **Create a campaign** on the front page — a title and a one-line pitch.
2. **Add your material**: drop `.md` files into `data/worlds/<slug>/input/` (anything to read),
   `rules/` (what the book must not contradict), `drafts/` (chapters already written) and
   `references/` (research to draw on). They are plain files on your disk — no upload step,
   and git keeps their history.
3. **Pre-production** (`/preproduction`): press **Run intake**, answer the open items it
   raises, **Update canon**, answer what is left, **Update canon** again (the room's
   recommendation settles anything still unanswered). Before you approve, open the **Story
   desk** (`/story`) to read the outline as a board, check it against the hero's journey,
   compare the character locks with their words, and riff on what is weak. Then approve by
   typing `evoke`.
4. **Produce** (`/production`): one button runs development, the audition, the writing and
   the pages, and ends with a packet per page. `/renders` draws every page with the image
   models and downloads each version as a zip of PNGs or as a single PDF.

No Docker, no API key, or port 8000 already taken? **Run it** below has the plain-python path
and a mock provider that fakes every call for free; **Docker** has running beside another
stack on a different port.

**Produce** is one button (`/production`): it runs development, the audition, the writing and
the pages back to back, takes every gate itself, and ends with the packets to download. Or
take the gates yourself. The room works in **ten phases** (Draft edit runs only in edit
mode), and you stand at the gate between each. Nothing moves on by itself:

| | Phase | Who runs, in order | What you get | Your gate |
|---|---|---|---|---|
| 1 | **Intake** | Script Coordinator | `characters.md`, `world.md`, `story.md`, `open-items.md`, then `facts.md` | **Answer the open items** — approve an option, edit it, defer it, or leave it — add weighted notes if you have any, **Update canon**; read it, answer what is left, **Update canon** again (the room's recommendation settles anything still unanswered), then **Approve for production** (type `evoke`) |
| 2 | **Development** | Director → Plotter → Character Designer → Continuity Editor | `brief.md`, and the same `world.md`, `story.md`, `characters.md`, built up; `notes.md` | **Approve**: is this the right story, told by these people? |
| 3 | **Draft edit** *(edit mode only)* | Draft Editor | `draft-edited.md`, `draft-final.md`, `draft-changes.md` | **Approve**: are these your drafts, brought into line with the canon? Answer what does not fit, then script them — or stop here |
| 4 | **Audition** | Writer A → Writer B → First Reader | `audition-a.md`, `audition-b.md` (the same opening pages, twice), `first-read.md` | **Pick**: whose book do you want to read? |
| 5 | **Writing** | the writer you picked → Continuity Editor | `script.md`, `notes.md` | **Approve**: are these the words? |
| 6 | **Cold read** | Cold Reader + Second Cold Reader, at the same time | `cold-read.md`, `cold-read-b.md` | **Read** what two readers who did not choose the book made of the whole script, the pages only. Send it back to the writer with the reports, or go on. **Produce** sends it back once by itself |
| 7 | **Analysis** | Analyst | `analysis.md` | **Read** how the partner and the backer (the campaign's `rules/stakeholders.md`), a comic writer, a game designer and a streaming showrunner would take the whole script, the pages only; the political read; what might offend, and whom; whether it smells like school. Send it back to the writer, or go on. **Produce** sends it back for a cut pass (the pages that teach come out; the script may not grow), then both cold readers and the Analyst read again, side by side in one round, until both partners are satisfied at least in part, it does not smell like school (three or fewer teaching pages) and both readers are still won |
| 8 | **Execution** | Layout Agent → Continuity Editor | `layouts.md`, the page sketches, and the **page packets**. A rewrite of `layouts.md` that drops pages ("Pages 11–19 retained") gets them back from the version before it, and the agent is told to write every page in full | **Review** the pages: keep, note, send back, or finalize. Then draw them |
| 9 | **Lettering** | Letterer | `lettering.md`, balloons moved in `layouts.md`, the lettered pages | **Download** the lettered pages, or note and run again |
| 10 | **Press check** | Press Check | `presscheck.md`, moves applied to `layouts.md`, the pages re-lettered | **Read** the suggested rewrites: take a line into `layouts.md`, edit it, or leave it. Then letter again and ship |

Four rules make this work, and they are the whole design:

- **A phase never reruns the ones before it.** A lettering problem reruns the Letterer, not the
  writer. Not happy with a phase? Add a note and run it again; each agent revises its own last draft.
- **Agents that don't need each other run side by side.** The two writers in the audition; the
  Plotter and the Character Designer in development (`"parallel"` in the phases of `teams/comic.json`).
- **The first four gates are your judgment; the last one is measured.** Execution checks itself
  — right page count, no layout issues, no continuity blockers — and reruns its own agents until
  it passes (up to **Fix passes**), before it asks you anything.
- **You can always go back.** Click any phase to take the book there. Nothing is deleted.

The definition is the "phases" list in `teams/comic.json`: who runs in each phase, in what order,
and what to read before you decide. The code that runs it is `app/phases.py` and `app/room.py`.

## The agents

Fifteen agents. Each is one file, `agents/<agent>.md`: its model and settings in the
frontmatter, then its brief (the job and its deliverable). Most also have a craft skill in
`skills/comic/` (how to do that job well).

| Agent | Phase | Writes | What it is for |
|---|---|---|---|
| Script Coordinator | intake | `characters.md`, `world.md`, `story.md`, `open-items.md`, `facts.md` | the Director's assistant and the only reader of what you put in, whatever you named it: organizes it into the three files the room works from, lists what is still undecided, offers options, carries your decisions back in, and derives the fact list for the Continuity Editor. A five-pass pipeline, not a tool loop (`app/intake.py`) |
| Director | development | `brief.md`, `world.md`, `taste-writers.md` | owns the vision, the canon, the decision log and the visual direction; settles what the world leaves open |
| Plotter | development | `story.md` | what happens, in what order, on which page — never the dialogue |
| Character Designer | development | `characters.md` | a visual lock per character, pasted word for word into every page prompt |
| Draft Editor | draft edit | `draft-edited.md`, `draft-final.md`, `draft-changes.md` | edit mode only: brings your chapters into line with the canon and expands them by insertion, one call per chapter, side by side (`app/draftedit.py`) |
| Writer A | audition, writing | `script.md` | the writer who trusts the picture: spare, image-led |
| Writer B | audition, writing | `script.md` | the writer who trusts the voices: dialogue-led |
| First Reader | audition | `first-read.md` | reads both auditions cold, as a student handed the book as homework: the pages, nothing else, with the writer's notes stripped (`app/readers.py`). Reports reactions, page by page. Never picks |
| Cold Reader, Second Cold Reader | cold read | `cold-read.md`, `cold-read-b.md` | read the whole script the same way, at the same time, on two different model families, and never see each other's report. The writer revises against both; where they disagree is the note |
| Analyst | analysis | `analysis.md` | reads the whole script the way the readers do, the pages only, with the campaign's `rules/stakeholders.md`, and reports the political read, what might offend and whom, how Young Americans Center and Bill Reynolds would take it, how a comic writer, a game designer and a streaming showrunner would, and whether it smells like school. Ends on a `VERDICT` line the room reads without a model |
| Layout Agent | execution | `layouts.md` (+ `thumbnails.md`, drawn in code) | the shape of each page; its layout blocks are the source of the page packets, the sketch and the lettering |
| Letterer | lettering | `lettering.md` | runs over the art you upload: checks balloon order, placement and fit against the real page, and moves a balloon off a face with a `moves` block the room applies to `layouts.md` |
| Press Check | press check | `presscheck.md` | reads the lettered pages as a reader would: moves lettering that covers what matters or fights the eye path, and lists the lines that no longer make sense against the drawn page, each with a suggested rewrite |
| Continuity Editor | closes development, writing and execution | `notes.md` | finds what is broken; ends with the `BLOCKERS:` / `FIX:` lines the execution gate reads |

**The two writers** are the room's one deliberate act of divergence. They share a job and a
craft (`skills/comic/writers_role.md` and `writers_craft.md`) and differ in voice (`agents/writer_a.md`,
`agents/writer_b.md`) and settings — give them different models if you can. The audition
is blind: neither can read the other's pages. When you pick, the winner's audition pages become
the start of `script.md` and that writer writes the rest.

The Director also keeps `taste-writers.md`: what you actually said and changed in your
reviews, plus your standing rules, which every writer reads. Everything is labeled canon, observation, proposal, risk
or decision needed (see `skills/comic/shared_house-style.md`).

Everything the room can read — a campaign's rules, everything in its input, the craft skills,
each project's own files — is searchable, hybrid, keywords and meaning at once, and reindexed
a second or two after you save a file. The same tools the agents call are served over MCP, so a
chat client or an editor can work on a book without the screen.

### The models

Each agent has its own model and temperature (the frontmatter of `agents/<agent>.md`, see **Per-agent
settings**), chosen per job, and the room mixes labs on purpose: the two writers run on
different models so their voices differ, and the two cold readers come from different labs so
they do not share blind spots. In short: GPT does the routine work, GPT Image draws, Claude
does quality control, and Llama is the second opinion. As committed:

| Model | Used by |
|---|---|
| OpenAI GPT-5.6 Luna | Script Coordinator, Director, Plotter, Character Designer, Draft Editor, Layout Agent, Letterer, Press Check, Continuity Editor |
| OpenAI GPT-5.6 Luna Pro | Writer B |
| Meta Llama 4 Maverick | Writer A, Second Cold Reader, Voices (it borrows the picked writer's model) |
| Anthropic Claude Opus 5.5 | First Reader, Cold Reader, Analyst, Riff, the structure check, the lock comparison, the art check and its close-up confirmation, balloon placement |
| OpenAI GPT Image 2.5 Sunburst | every page and every character lock: the only drawing model |

No Gemini, anywhere: it was dropped on 2026-10-17 (drawing, art review, Writer A and the Second
Cold Reader), and every `google/` image model is excluded from the pickers.

```mermaid
flowchart TB
  subgraph OpenAI
    Luna[GPT-5.6 Luna<br/>9 production roles]
    Pro[GPT-5.6 Luna Pro<br/>Writer B]
    Sun[GPT Image 2.5 Sunburst<br/>every drawing]
  end
  subgraph Meta
    Llama[Llama 4 Maverick<br/>Writer A, Second Cold Reader]
  end
  subgraph Anthropic
    Opus[Claude Opus 5.5<br/>readers, Analyst, art check,<br/>balloon placement, Riff]
  end
  Luna --> Sun
  Pro --> Opus
  Llama --> Opus
  Sun --> Opus
```

Around the fifteen agents sit five supporting tools on the same models: **Riff**, the
**structure check** and the **lock comparison** (all on the Story desk), the **art check**
(every drawing) and **Voices** (the character simulator).

## Two screens

**`/production` is Produce.** One button runs development to the **layouts** and takes every
gate itself (the First Reader's report picks the writer). It stops with every page's map and its
panels on the Pages tab, to look at before the long part. **Make the pages** then runs the fix
rounds (the pages rerun until the readiness check passes, up to **Page rounds**) and ends with
the packets. **Page 1 first** stops at a proof of page 1 instead. From the command line,
`scripts/make_packets.py <slug>` does the same from the material with every default accepted
(`--to final` for the packets zip). The
**Packets** tab has every page to copy, and the whole set as a zip; the **Lettering** tab takes
the art back, page by page, runs the Letterer, and downloads each lettered page as a PNG.

**One way in, one nav** (docs/plans/world-builder.md, "Navigation"). Every page has the same bar:
**World Builder**, the world you're in, **Agents** and **Tools**; inside a world, its tabs and
where it stands — phase, pages drawn and approved, and what it has cost — all from one call,
`GET /api/worlds/<w>/status` (app/worlds.py). A missing or refused key shows a banner with
**Set key**.

| URL | Screen |
|---|---|
| `/` | **Worlds**: a card per world, and **New world** |
| `/worlds/<w>` | **Overview**: where the book stands and only what fits next — draw it, fix a page, check the flagged pages, change a character's look, edit a page's words, download. Every spend asks twice |
| `/worlds/<w>/bible` | **Bible**: each character with its lock, places, props, and the whole files |
| `/worlds/<w>/comic` | **Comic**: the Studio — create, run, pages, versions (see **The Studio** below) |
| `/worlds/<w>/backstage` | **Backstage**: pre-production, production, lettering, renders, voices, the art check's evals, the whole room; the models and the spend split |
| `/worlds/<w>/ai` | **AI Config** |
| `/agents` | **Agents**: the pool, by tag, with each one's model and what it is given |
| `/tools` | the sprint tools |

The old front doors lead here: `/studio`, `/easy`, `/quick`, `/showrunner` and `/ai` redirect to
the matching screen.

**`/room` is everything else** — every writer, every file, every round — and the rest of this
document is about that screen. It is under Backstage.

## The Studio

The Comic tab (`/worlds/<w>/comic`) opens one book at a time in four modes, with the
room's machinery out of sight (`app/studio/`, state under `data/worlds/<slug>/studio/`):

| Mode | What it does |
|---|---|
| **Create** | one chat box. Anything in it can be saved as material (`input/`), research (`references/`), a rule, or a character's art lock (`style/locks/<name>-sunburst/`), drawn by Sunburst from the words or taken as a dropped image |
| **Run** | one button with a budget: intake (taking the suggested answers), production, a preview page as early as the book allows, then every page drawn in order, four at a time. A bar, an ETA, the dollars spent, and a stop that keeps whatever is finished. It stops before going over the budget (a page is counted at about $0.40) |
| **Pages** | the book as one long scroll: drawn where drawn, the script set as a page where not. Each page is its own editor (below) |
| **Versions** | a named copy of the book's words and pages, to compare and to bring back |

```mermaid
flowchart LR
  S[Script page] -->|Lay out| L[Layout block<br/>layouts.md]
  L -->|Draw| A[art/]
  A -->|art check| A
  A -->|Opus places balloons| O[overlay/<br/>SVG + PNG]
  O --> X[lettered/]
  X -->|edit words: free| O
  X -->|chat or note: redraw| A
```

**The page editor.** A page opens at its own address (`/worlds/<w>/comic?m=pages&p=N`). It
shows the page, its words as plain fields, and a chat that sees the page:

- **Words.** Edit a balloon or caption, or strike it to remove it, and **Update page**: the
  fields say exactly which words change, and the page is lettered again for free. Word edits
  keep `layouts.md`'s time, so a later run does not redraw the page for them.
- **Chat.** Say what is wrong. Lettering fixes apply at once; art fixes redraw the page from
  itself, with the note, and a copy of the drawing before is kept first. A word fix whose text
  the layout already has still letters the page again, since the drawn lettering is what is wrong.
- **Undrawn pages.** A page with a script and no layout can be laid out on its own, then drawn,
  with progress by step and time left.
- **Edited outside the editor.** A page whose layout block was changed by hand can be redrawn to
  match (with a note) or lettered again (without one).
- **Art check notes** show on the page: a count and hover in the list, the full list in the
  editor, and a button that puts them in the chat box.
- **Bringing a page back.** Every drawing is copied to `renders/sunburst/previous/` before it
  is drawn again, with the words it had, so restoring a page restores its lettering too.

**A finished page is three files**: `art/` (the drawing), `overlay/` (the lettering layer as SVG
and transparent PNG) and `lettered/` (the two together). When Sunburst lettered a page whole and
that is the newest, the Studio shows it from `lettered-model/`.

**Sound effects are drawn in.** Sunburst draws them as part of the scene, and the art check reads
their spelling; balloons and captions stay on the lettering layer, exact and free to change.
The round setting `"sfx": "layer"` puts sound effects back on the layer.

**Balloons are placed on the drawn page.** After each drawing, one look by Claude Opus 5.5
places every balloon in calm space, off faces, and aims its tail.

**Art direction per page.** A page's layout block can carry `"art_notes": [...]`: production's
art direction, added to the drawing prompt and kept out of the script document. A page can also
pin its own lock folders with `"locks": {"ALEX": ["alex-2070"]}` (the prologue's older Alex,
`style/locks/alex-2070-sunburst/`; a list when a page shows someone at two ages); otherwise a speaker finds its lock by name, or by the last word of its canon name
(DAUGHTER, SUPERVISOR).

**Downloads.** `/api/studio/<slug>/pages.zip` is the whole book as lettered PNGs; with
`production/chapters.json` (`[{"name": "chapter-1", "first": 1, "last": 16}, ...]`) the Studio
offers one zip per chapter (`?first=1&last=16&name=chapter-1`). One page is
`/api/studio/<slug>/page/pNN.png`, and `?kind=art` gives it unlettered.

## The Story desk

`/story` is pre-production at a high level: what you look at before you press run. It works on
whichever desk the book is on (intake: pre-production; after: production), and on
pre-production it says plainly that changes reach production only if you approve again, which
starts production over at development.

- **Outline.** `story.md` as a board: one lane per issue or act, a short card per beat; click a
  card for its full text, edit it, add, move or delete a section. Sections that are not story
  (stakes, aims) fold into *Around the story*. Across the top, the **arc**: every beat as a tick
  in book order, with the last structure check's stages pinned to the beats that carry them,
  colored strong, thin or missing, and the missing ones listed under it.
- **Structure.** Scores the outline against the **hero's journey** (twelve stages, drawn as a
  wheel) or **seven-point structure** (drawn as a line): each stage rated, the beats that carry
  it, a note and a suggested fix. About $0.15-0.20 a check, on Claude Opus 5.5. A result older
  than the story is flagged. Saved as `structure-hero.json` / `structure-seven.json` on the desk.
- **Locks.** Every character's visual lock from `characters.md` beside its drawing. **Compare**
  lists where the words and the drawing disagree, with a fix for each and revised words to take
  into the file (about $0.05). **Redraw** draws a candidate from the words, the style plate and
  the old lock on GPT Image 2.5 Sunburst, art-checked (about $0.10); **Keep** it (the old lock
  moves to `previous/`) or discard it.
- **Riff.** A side panel, on any tab: brainstorm with a model that has read the three working
  files, the campaign's `rules/` and the last structure checks. Every idea it proposes names one
  section of one file; **Preview the edit** shows that section rewritten, with the changes
  marked, and nothing is written until you **Accept**. Every accepted change is logged in
  `riff-log.md` on the desk. On the Structure tab, **Riff on this** takes any thin or missing
  stage to Riff, and **Fill the gaps with Riff** asks for a fix for every weak stage at once.
  The draft is sent as one cached prompt: the first message costs about $0.50, and each message
  or preview after it within five minutes about $0.03.

Edits are section by section and hash-checked: if the file changed under you (the room, another
tab), the edit is refused and the board reloads, and untouched sections are written back byte
for byte. The code is `app/storydesk.py`, `app/riff.py` and `app/static/story.js`.

## The room's screen

Campaigns on the left; the book in the middle; what the room is doing on the right.

| Where | What |
|---|---|
| Middle, **Pages** tab | page 1 building itself as the room writes (panel boxes and numbers, with each panel's description and dialog beside it), the layout sketch to edit, and the page prompts — the deliverable, so it opens here |
| Middle, **Lettering** tab | the text layer over your uploaded art (only once there are pages) |
| Middle, **The room** tab | the agents, on which model, and this round's settings: lettering, chapter, pages, fix passes, references |
| Middle, under the tabs | **Stats** — what the room has spent, by project, round or agent |
| Right, watch pad | progress, the agents and what each is doing, your notes while you watch, and the live feed |
| Far right, **Files** | the room's markdown files and their previews, references, images and past rounds |

**Run *phase*** sits above the tabs with the phases, the gate and the showrunner note, so
it's there whichever tab you're on; in execution, when a review is waiting, **Review ↓** appears
next to it. Changing the previewed page opens
that page's prompt below it.

### Watching a page get made

The **Pages** tab opens on one page and watches it being built. Before you run a phase
it's an empty frame at trim proportions, with a card waiting for its **Description** and
**Dialog**. Then the room writes, and the page takes a step each time a writer's file lands —
not token by token; a file at a time, in step with the live feed:

| When | What appears |
|---|---|
| `story.md` — the Plotter | the page's beat, above the frame |
| `script.md` — the writer | one card per panel, marked *from the script*, with its description and dialog |
| `layouts.md` — the Layout Agent | the panel boxes appear in the frame, numbered; the cards become the real panels — shot and angle, where they sit, who stands where and how big, and every balloon, caption and sound effect with its exact position |
| `notes.md` — the Continuity Editor | that page's flags, under the cards |

The boxes are the tier and panel fractions themselves, nothing else — so any layout the format
can describe draws correctly: a nine-panel grid, one splash, a wide tier over two narrow ones
(`3*` bleeds off the page edge). Click a number to jump to that panel; hovering a card lights up
its box. The map stays put while you scroll the panels.

The room always writes the whole book. This screen follows **page 1** — one page is enough to
form a focused opinion before the rest arrives (`BUILD_PAGE` in `app/static/app.js`). The
remaining pages are all there in **Layout sketch** below (the drawn page with lettering in
place, which is what you edit and review) and in the page prompts, each with its own page picker.

## Page prompts — the deliverable

`page-prompts.md` (in the project, and in every round) has one section per page. Each is
self-contained, so you can paste a single page into an image model:

Each packet is complete on its own, and the book packet in front of them (`00-book.md` in the
zip) says how to use them, the rules that hold for every page, a **character sheet** prompt to
draw first, and a page index. A page packet holds:

- **Format** — trim (`PAGE_TRIM`), portrait, left or right page, how many panels. **No text.**
- **Style** — the brief's visual direction, the same on every page.
- **Characters** — the visual lock in `characters.md` for everyone on the page, word for word.
- **Layout** — a box diagram of the page, panels drawn to scale where they sit, then rows
  and panels with their share of the page, bleeds; and the **sketch at print scale**, one
  character cell per letter, with the balloons boxed where they will go.
- **Panels** — shot and angle, the Layout Agent's scene description, light, who stands where
  and how big, and the clear space to leave for each balloon, caption and sound effect.
- **Rules and a checklist** — no text anywhere; then what to look for before you keep the
  image: the panel count, each panel's one thing, the cast, the clear space, no letters.

Set **Lettering** to *art* and the packet asks the image model to letter the page itself instead.
- **Rules**, and the page's script for reference.

They're **assembled in code**, not written by a model: free, always in step with the room's
files, and the character descriptions never get paraphrased. In the app, **Page prompts** has
a **Copy** button per page and **Copy all pages**; the review screen shows the prompt for the
page you're reviewing. Each round also saves `-pNN-prompt.md` per page, and the final round
saves `book-prompts.md`. So the prompts are only as good as the brief's visual direction, the
visual locks in `characters.md` and the Layout Agent's panel descriptions — that's where to push the room.

## Rounds and review

1. **New project** — title, page count (e.g. 7), an optional pitch (saved as `input/pitch.md`), and an optional draft
   script (high level, directional; saved as `drafts/draft-script.md`). It starts in intake.
2. **Run *phase*** — runs the phase the book is in, then stops for you. Read what the gate lists,
   and approve, pick, or add a note and run it again. **Pause** holds a round between two agents.
   In execution the room also checks the **readiness gate**: exactly the right pages, zero
   layout issues, zero continuity blockers, and locked pages matched. If it fails, only the
   execution agents that can fix it run again (up to **Fix passes**, default 2). Readiness is
   measured, not the model's opinion. A blocker that belongs to an earlier phase stops the
   passes: sending the book back is your call. The page prompts are written at the end.
   **Auto rounds** reruns execution without waiting for your review.
3. **Review** — step through the pages (‹ › or the chips). Each page shows its layout sketch
   (editable in place) and its prompt. A page is one of two things:

   | | What happens |
   |---|---|
   | **Kept** | done: script section, layout and sketch are locked and never change again |
   | **Open** | the room can work on it. Edit the sketch or write a note and it works from that; an edited page is locked as your version and the room brings script and layout into line with it. Say nothing and the room carries on with the page as it sees fit |

   Nothing has to be decided: keep what's finished, say what you want on the rest. Your
   notes and edits are saved as you go.
4. **Send to the room** or **Finalize**. Sending saves your review as a human round and runs
   execution again, working only from it: the Layout Agent and Letterer work the open pages, and
   the gate checks that the pages you redrew now match yours (`min_text_match` / `min_layout_match` in `round-settings.json`).

Locks are enforced in code: whatever an agent writes, locked pages are put back.

### The text rule (sketches)

In the layout sketch, letters, digits and `. , ! ? ' " - : ;` appear **only as text**
(dialogue, captions, sound effects, signs); drawing uses every other character (panel borders
`_ |`, balloons `_ ~ ( ) / \`, captions `+ = |`, figures filled with `% # @ & $` — the legend
says who is who). So your sketch edits diff cleanly: text changes word for word, art changes
as before/after crops by panel.

## Rounds and file names

Every round is a complete folder, and every file name carries the project and round, so a
file means the same thing wherever it ends up:

```
data/worlds/<slug>/comic/previous/
  <slug>-r01-ai/        the room's work
    <slug>-r01-ai-page-prompts.md, -script.md, -layouts.md, -brief.md, -taste-writers.md …
    <slug>-r01-ai-p03-prompt.md      the page's prompt for the image model
    <slug>-r01-ai-p03-ascii.txt      the page's layout sketch
    <slug>-r01-ai-p03-script.md      the page's script section
    <slug>-r01-ai-p03-layout.json    the page's layout block
    <slug>-r01-ai-run.json, -events.jsonl, -calls.jsonl, calls/<slug>-r01-ai-call-0007-….json
  <slug>-r02-human/     your review
    <slug>-r02-human-review.json / -review.md          what you kept, notes, instructions
    <slug>-r02-human-p02-ascii.txt / -p02-ai-ascii.txt your sketch and the room's
    <slug>-r02-human-p02-diff.md                       text and art diff
  <slug>-r03-ai/        the revision
  <slug>-r04-final/     the approved book: <slug>-r04-final-book-prompts.md, per-page prompts
```

Rounds are numbered in one sequence. The desk (`data/worlds/<slug>/comic/*.md`, or `bible/` for intake) is the live copy
the agents read and write; `locks.json`, `review-draft.json` and `round-settings.json` sit beside
it, and every finished round is kept under the desk's `previous/`.

## Run it

```sh
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
export WRITERS_ROOM_SECRET="<a long random string>"
.venv/bin/uvicorn app.main:app --reload     # then set a book's endpoint and key in its AI Config
```

Open http://localhost:8000.

Search is optional. OpenSearch (`docker compose up -d opensearch`, or the whole stack) does the
keyword side. Ollama on your machine with `ollama pull embeddinggemma` adds the meaning side. With
OpenSearch but no Ollama, search runs on keywords alone; with neither, the room runs exactly as before.

To try it with no key and no bill, use the mock endpoint (it fakes chat, images and token usage;
`MOCK_REPORT_COST=1` imitates a provider that reports its own cost):

```sh
.venv/bin/python tests/mock_openai.py &
.venv/bin/uvicorn app.main:app
```

Then, in a book's AI Config, set the endpoint to `http://localhost:8765/v1` and any key.

## Docker

```sh
cp .env.example .env                                  # optional tuning; no AI endpoint or key goes here
docker compose -f compose.infra.yml up -d             # first: it makes the world-builder network
docker compose up -d --build                          # http://localhost:8000
docker compose -f tools/compose.yml up -d --build     # optional
```

Three compose projects share one Docker network, `world-builder` (`docker compose ls` shows them):

| File | Project | Services |
|---|---|---|
| `compose.infra.yml` | `world-builder-infra` | **SeaweedFS** (the S3 store, swappable), **OpenSearch** (search); with `--profile auth`, **Caddy**, **Keycloak** and **oauth2-proxy** for sign-in |
| `compose.yml` | `world-builder` | the **app** (API and pages) and the **worker** (rounds, drawing, lettering, locks, whole-book runs) |
| `tools/compose.yml` | `world-builder-tools` | **Sheets** and the **Art Department** (reached as `/sheets` and `/art` on the app's port), and the eight sprint tools |

**The worker.** The app answers requests and queues long jobs; the worker (the same image,
`python -m app.worker`) runs them. Their state (alive or not, stop and pause, a round's events)
is in `data/state/jobs.sqlite`, so the pages read it the same way wherever a job runs.
Restarting the app no longer cuts off a round or a page; stopping the worker waits up to
140 s for the page at work. Without Docker, `JOBS` is `inline` and the app runs jobs itself.

**Sign-in.** `docker compose -f compose.infra.yml --profile auth up -d` puts Caddy (HTTPS) and
Keycloak in front of the app; set `ROOM_HOST`, the secrets listed at the top of
`compose.infra.yml`, and `AUTH=keycloak` in `.env`. Each person gets a role in Keycloak
(client `world-builder`): **viewer** reads, **editor** works on worlds, **admin** also opens
each world's AI Config. Without `AUTH`, everyone who reaches the app (bound to 127.0.0.1) is
an admin.

Ollama stays on your machine — the app reaches it at `host.docker.internal:11434`.

**Configuration** — `agents/` (with its skills and tools) and `pricing.json` — is mounted from
this folder, so you edit it in place, and a saved file is reindexed about a second later.

**The work is kept in S3.** The app and the tools reach storage through boto3 alone, so any
S3-compatible store works, and which one is config: `S3_ENDPOINT`, `S3_REGION`,
`S3_ACCESS_KEY`, `S3_SECRET_KEY` in `.env` (and `S3_BUCKET` for the app). By default it is
compose.infra.yml's SeaweedFS, whose data is the `seaweedfs-data` volume; point the same
settings at MinIO, AWS S3, Cloudflare R2 or Google Cloud Storage's S3 endpoint to swap it.

| Who | Bucket | How |
|---|---|---|
| the app | `S3_BUCKET` (`writers-room`) | `app/objectstore.py`: `worlds/` and `logs/` are synced both ways with `data/` on this disk. The bucket is the source of truth; a fresh disk gets everything back on start, and changes go up every `S3_SYNC_SECONDS` |
| Sheets, Art | `tool-sheets`, `tool-art` | `tools/filesync.py`: the same, for their working folder |
| the sprint tools | `tool-<name>` | `tools/store.py`: they read and write the bucket directly; nothing on disk |

Buckets are made on first use. The app's code still works on plain files in `data/`
(`data/worlds/<world>/`: `rules/`, `input/`, `bible/`, `comic/`), so you can read them on your
disk too; `data/` is never in git. Not synced: `data/state/` (two SQLite files: job records, and
each world's API key, locked with the instance secret) and `data/debug/`. An empty store starts
with `examples/worlds/example/`. A checkout laid out the old way (`campaigns/`) is copied over
with `scripts/to_worlds.py`; on the next start the app pushes what the bucket lacks.

`docker compose -f compose.infra.yml down -v` deletes the SeaweedFS volume and everything in it;
the search index in `opensearch-data` is rebuilt from the files.

```sh
docker compose exec app python -m app.objectstore status    # the bucket, from inside the app
```

The S3 API is published on `127.0.0.1:8333` for backup tools. Change the credentials with
`S3_ACCESS_KEY` / `S3_SECRET_KEY` in `.env` before the first start. Without Docker, leave
`S3_ENDPOINT` unset and everything stays plain files.

To use a model server running on your machine (Ollama, LM Studio), set a world's endpoint to
`http://host.docker.internal:11434/v1` in its AI Config, not `localhost`.

To use the fake provider, run `docker compose --profile mock up -d` and pick **Fake provider
(mock)** as a world's endpoint.

After changing `.env`, run `docker compose up -d` again to apply it.

If another stack on your machine already holds a port (8000 for the app, 8333 for SeaweedFS,
9200 for OpenSearch), start the room with a compose override instead of editing
`compose.yml` — for example, the app alone on 8010 with the object store off:

```yaml
# override.yml
services:
  app:
    ports: !override
      - "127.0.0.1:8010:8000"
    environment:
      S3_ENDPOINT: ""
```

```sh
docker compose -f compose.yml -f override.yml up -d --no-deps app
```

Another independent instance of the whole room — its own campaigns, agents and index — is
`scripts/instance.sh <name> <port>` (see `compose.instance.yml`). Instances share the infra
project, each under its own search index and bucket.

## Deploying it

This repo has no cloud code and no cloud settings. It builds images (CI pushes them to
`ghcr.io/<repo>/<service>:<commit>` on `main`), and the three compose files are the whole stack. A
deployment adds its own compose file beside them and sets what it needs through env: where the
images come from (`REGISTRY`, `APP_TAG`), who the containers run as (`ROOM_UID`),
sign-in (`AUTH`, `ROOM_HOST`), the sprint tools' links (`TOOL_URLS`), and so on — every setting is
listed in `app/config.py` and shown, keys masked, at `/healthz`.

How the room runs on a particular machine lives in a separate repo, `writers-room-deploy`: the
GCP VM (HTTPS, sign-in, releases with backup and rollback, operations notes) and backups.

## The sprint tools

Eight small web apps grew out of the Avalanche hackathon (September 2026). Each is one folder
under `tools/` holding one small FastAPI file and one HTML page; they share `tools/store.py`
(their storage) and `tools/room.py` (their way to the models). They run in
`tools/compose.yml` beside Sheets and Art, each on its own port (8101–8108), and hold no API
key: each page's **World** button picks one of the app's worlds, and every AI call (drawing,
chat, ideas, the canon check) goes through the app on that world's key and its default models
(AI Config), with the cost in that world's `usage.jsonl`. Their output feeds the room by
dropping files into a world's `input/`.

| Folder | App | What it is |
|---|---|---|
| `tools/easel/` | **Easel** | image chat: every prompt drawn with the world's art model (GPT Image 2.5 Sunburst), iterate by reference, everything kept in a shared gallery |
| `tools/forge/` | **Forge** | a character in seven answers — why, incentive, motive, weakness, change, return — on a hero's-journey wheel with a completion checklist |
| `tools/spine/` | **Spine** | a story on the Seven-Point structure, asked in sprint order (ends first, the choice last), drawn as the wall |
| `tools/station/` | **Station** | a hard-SF Antarctic facility under the 80/15/5 rule, drawn as a station map of hub and modules |
| `tools/nemesis/` | **Nemesis** | the antagonist and existential threat — and the convergence: who comes together and what each brings |
| `tools/persona/` | **Persona** | one character bot built by everyone: `.md` knowledge files, a face, a voice tuned take by take with parallel retakes and a version strip |
| `tools/canon/` | **Canon** | story files and research files on two shelves, and seven checks a model run marks pass / thin / fail with receipts |
| `tools/riff/` | **Riff** | the brainstorming room after the writers' room: chat with a campaign's material as draft, accept suggestions into a refinements layer (the newest canon), fold them back into the drafts with one synthesis click, compile everything to one canon file, and visualize it — infographics, story beats, wordless pages |

Shared conventions across Forge, Spine, Station and Nemesis: one question at a time with a big
answer box, a live "how it plays out" line, ✨ AI ideas (three concise options plus your own
hand), a conclusion stage whose text you edit and can re-roll, and every change auto-saved as an
immutable version grouped by lineage on a shared roster — nothing is ever lost or overwritten.

### Running them

```sh
docker compose -f tools/compose.yml up -d --build     # all of them; the app must be up (compose.yml)
```

State is kept in the tool's bucket, `tool-<name>`. Storage is isolated in
`tools/store.py`: read text/bytes, write with metadata, exists, delete, list by prefix.
`BUCKET` set (as tools/compose.yml does) → that bucket on any S3-compatible store (`S3_ENDPOINT`,
`S3_REGION`, `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY`); `BUCKET` unset → local files under
`DATA_DIR`, for running one by hand.

## Layout sketch

The sketch is ASCII art at **print scale**: one character cell is one letter of lettering. At
`LETTERING_PT=7.5` a cell is ~0.057" wide and one lettering line (0.125") tall, so a
6.625" x 10.25" page (`PAGE_TRIM`) is 116 x 82 cells, and a balloon in the sketch is the size
it will be on the page. The UI draws cells at that same 2.18:1 ratio, so pages show in their
true proportions.

The Layout Agent writes a ```` ```layout ```` JSON block per page (format:
`agents/layout.md`). Every save of `layouts.md` — by the Layout Agent or by you
in the editor — redraws `thumbnails.md`: panel borders, gutters, bleeds, horizon lines,
balloons/whispers/thoughts/shouts with tails pointing at the speaker, captions, figlet sound
effects and figure placeholders, in code and for free. The renderer reports overlapping
lettering, copy that doesn't fit, over-wordy panels, reading-order conflicts, lettering over
faces, tiny panels and left/right page mistakes back to the Layout Agent.

**Light and dark.** Any cell can be shown inverted (light on dark), for night scenes,
silhouettes, flashbacks or emphasis. Inversion is a separate mask stored after each page as a
```` ```invert ```` block (`#` = inverted) and saved as `-pNN-invert.txt`. The Layout Agent sets
it per panel or item (`"invert": true` — which also tells the image model the panel is dark),
and you can paint it in the editor with the **invert brush** or **⌘I**. Review diffs report
inversion changes, and locks keep them.

(The ASCII Artist, which drew full pages in ASCII, is retired; it is in git history and the archived morgue.)

### Editing the sketch in place

The sketch is plain markdown (`thumbnails.md`): one ```` ```text ```` block per page, then the
panel legend and issues. Click **Edit** (or edit on the review screen) to change it on a fixed
grid — the page never reflows:

| | |
|---|---|
| type | overwrite the cell under the cursor |
| click, arrows, Enter | move (Enter returns to the column you started typing in) |
| drag | select a rectangle; typing fills it, Delete clears it |
| ⌘/Ctrl C, X, V | copy, cut and paste rectangular blocks |
| ⌘/Ctrl Z, ⇧⌘Z | undo, redo |
| ⌘/Ctrl I | invert the selection or cell (light on dark) |
| invert brush | tick it and drag to paint inversion on (or off, starting from an inverted cell) |
| paint | tick **paint** and drag to stamp the brush character |

Saved pages are marked `— edited` and are **kept** when the sketch is redrawn; if the page's
layout changes afterwards, the page gets a warning. **Revert** drops the mark and redraws.
Past rounds are read-only.

## Morgue

Each world's `_morgue/` keeps reviewed documents we don't use but don't want to lose, with a README
noting what was adopted from each and why the rest wasn't. It is there so a person can find an
old document again, and nothing in it reaches an agent — the leading underscore is the rule (see
**The library**).

## Running the room

What the screen gives you while the room works, and the controls that decide what it does.

**Holding the room.** **Pause** stops the round at the next clean break: the writer at work
finishes and hands off, and the round waits there — same version, same place in the order,
nothing torn down. While it's held, change any writer's model, temperature or anything else in
**The room**, and jot notes in the watch pad. **Resume** hands both to the writer about to
start and everyone after it (every agent reads its file when it starts, so the change is
real, and the feed says what changed: `carrying on — Writer B → temperature 0.15 · your notes
go to the writers still to come`). The notes are marked used by that round and saved with it.
**Stop** still ends the round outright, and works while it's held.

**Auto rounds.** **Auto rounds** in **The room** tab runs execution without you. After each
execution round the room hands the round back to itself — every page open, nothing said about any
of them — and starts the next one, counting down as it goes. It stops and finalizes the book
when the readiness gate comes back ready, or when the count runs out. The header shows how many
rounds are left and **Stop auto** ends it after the current round; **Pause**, **Stop** and
**Keep this page** all still work while it runs, and each writer still runs on its own model and
settings.

What the gate measures is structure — page count, layout issues, continuity blockers, locked
pages matched — not whether the book is any good. A run that finishes clean is a draft nobody
has read yet.

**Page count.** You own it: set **Pages** in **The room** tab, or use − / + in the review. The room
can propose a different count by writing one line in `notes.md` —
`PAGE COUNT: 5 — the Leona reveal needs a page of its own` — which shows up in the review as a
suggestion with a button to accept it. Nothing changes the count without you.

**Keeping a page.** Above the panel map, **Keep this page** marks the page as it stands —
the same lock the review writes when you keep a page, but you can set it while the room is working
(pause first if you want to stop it mid-round). From then on the page's script section, layout
block and sketch are put back into whatever an agent saves, the writer is told its changes to
that page were discarded, and the readiness gate stops reporting layout issues for it. Click
again to release it.

**Your notes.** The watch pad on the right has a box to jot thoughts while you watch — half-formed
ones welcome (⌘⏎ adds one). Each note keeps its time and the page you were on. They sit there
until something takes them: the next round folds them into the room's brief, and
submitting a review adds them to `review.md`; either way they're saved in that round's folder and
marked used. **Tidy into feedback** is one model call (the Director's model) that groups the pile
by theme and drops the text into your note box to edit before sending — it doesn't spend the
notes. **x** drops a note you've changed your mind about.

**Standing rules.** These are a different thing from the campaign's `rules/` folder: that holds
what is true in the book, while these are how you want the room to work. A jotted note is for
the next round only — the room reads it and it's spent. A rule holds for good. In the watch pad,
say **Always**, **Never** or **Remember** and add it; the rule goes into the Director's
`taste-writers.md`, the file every writer reads before it starts, in a block the room doesn't
own:

```markdown
<!-- showrunner rules -->
## The showrunner's standing rules
- **Always:** open every chapter on a wide establishing shot
- **Never:** put narration captions on a character's face
<!-- end showrunner rules -->
```

The Director rewrites that file every round, so the block is put back on every save and the
writer is told the rules are yours, not its. **Make a rule** on a jotted note moves its words
into the rule box — pick always, never or remember, add it, and the note is spent. **x** drops
a rule, which also takes it out of the taste file.

**Who is working.** The watch pad lists every writer with a dot — idle, working, done, error —
the step the working one is on, and what it spent last run, so you can see what the room is doing
from any tab without opening **The room**. Under it, the live feed; **Expand** opens it across
the window to read properly, **Close the feed** or Escape puts it back.

**Progress.** Above the live feed in the watch pad, a bar shows the pass and step (e.g. "Pass 1 of up to 3 ·
step 2 of 6: Plotter"), time elapsed, roughly how long is left (the median of each agent's past
real runs from `logs/usage.jsonl`, 2 minutes for an agent with no history), and how long the room
has been waiting on the model, highlighted after 3 minutes.

**Lettering as its own layer.** Set **Lettering** in **The room** tab to *separate layer* and the
page prompts ask the image model for finished art with **no text at all**, keeping the balloon
areas uncluttered. The room then draws the lettering itself, from the layout's items, as a
transparent SVG over the art — so the words are exactly what you typed, and changing a line never
touches the art. The **Lettering** tab is side by side: the page on the left (your uploaded art
with the text layer over it), every balloon, caption and sound effect on the right. Edit the words
or move a balloon to one of nine spots in its panel, and the layer redraws; **x** on a balloon,
caption or sound effect deletes it (after a confirmation). Every change is written back to
`layouts.md` and redraws the layout sketch, so the next round and the page prompts say the same
thing. **Upload art**
attaches the page's art, **Download text layer** saves the SVG, and each round and export writes
`pNN-letters.svg` next to the prompts. Balloons that would overlap are nudged apart automatically.

**Outputs.** The **Pages** tab has the page prompts (Copy / Copy all) and the main story files.
Every finished round, review and finalize also writes `page-prompts.md` and
`pages/pNN-prompt.md` to the campaign's `production/`, beside the script and the layouts that
produced them — overwritten each time, with every earlier round kept under the desk's `previous/`.
**Save to output folder** does it on demand. There is nothing to fetch: the files are in
`data/worlds/<slug>/comic/` on your disk.

**Page numbers.** Every page prompt asks for the page number in small light-blue lettering in
the top-left corner (`PAGE 2`). Set **Chapter** in **The room** tab and page 1 reads
`CHAPTER 4 — PAGE 1`.

Intake always pastes the material in full, so `references` and `max_steps` in the Script
Coordinator's settings do not apply to it — it has no tool loop to step through. What it
does need is `max_tokens` big enough for one whole file per reply; short of that the envelope
comes back truncated and the call is retried.

## The library

**A world is the project.** `data/worlds/<world>/` holds the whole of it, and opening that
folder is opening the work. The Script Coordinator reads `rules/`, `input/`, `drafts/` and `references/`, and the room writes two desks — `bible/`, intake's, and `comic/`, which starts from a copy of it —
the agents share — the script, the layouts, the page prompts, the settings, and every finished
round under the desk's `previous/`.

**The room never reads its own desks back as material.** A round that took its own last
script as input would be working from its own echo, and the drift compounds every round, so
`never_read` in `app/projects.py` skips both desks the way it skips an underscore folder. The
desk still reaches an agent — under its own file names, as the project's own work — which is a
different thing from reference material.

The campaign folders are what the room calls the **library**, and one agent reads it: the
**Script Coordinator**, the Director's assistant and the whole of the intake phase, who goes
through every file the round picked — `rules/`, `input/`, `drafts/` and `references/` — and
sorts it into the three files the room works from:

| File | Holds | Who takes it over in development |
|---|---|---|
| `characters.md` | the people: look, voice, wants, relationships | Character Designer |
| `world.md` | how the world works: places, systems, money, technology | Director |
| `story.md` | what happens: what you are reaching for, the beats so far, then the structure and the page-by-page plot | Plotter |

Every point is cited and keeps its T / EG / S / L label, and each file ends with an **Open**
list: what your material leaves undecided or contradicts itself on. You approve the three
files at the first gate. In development their owners decide what is open and build what is
missing, in the same files — there is no second copy — and the Director's `brief.md` says what
the book is and wins wherever it differs. The Script Coordinator organizes; it decides
nothing. A file reaches it under its real path, `worlds/<world>/<folder>/<file>`.

**The pre-production desk is at `/preproduction`.** Intake stops for you between pass 3 and
pass 4, and that screen is where the waiting happens: the material going in, the documents the
room has written, the preservation numbers, and the open items — one at a time, each with its
evidence, why it matters, where it came from, and its options with their provenance labels.
The status-and-material column is a drawer: hidden by default so the open items read wide, shown
with the **status & material** button in the header, and the choice is remembered per browser.
Answer it, skip it for now, defer it, or write notes to the room as a whole. Under the answer is
a second box for anything you want to add to your selection: it is saved with the answer in
`rules/decisions.md` as "Showrunner's comment", becomes the reason if you defer, or can be saved
on its own as a note. Skipping saves nothing; the numbered strip above the item takes you back.
The button then changes from "Run intake" to "Fold my answers in". `/` and `/room` are unchanged.

**With drafts, edit mode: your drafts are the book.** With Draft set to *Edit it to the canon*
on Produce's Begin tab, Produce runs development and then the **Draft Editor**
(`app/draftedit.py`), one call per chapter, side by side, in two stages:

1. **The canon pass.** It changes only the scenes and details the canon contradicts, and dialogue
   that breaks how the canon says people talk (the slang and vocabulary rules in `rules/`, each
   character's Voice, the tuning from Voices). Everything else comes back word for word. What no
   longer fits is flagged, never rewritten. A chapter that comes back much shorter is asked for
   again, then kept as written.
2. **The expansion**, when *expand it by N pages* is set. The pages go where a chapter falls
   short of its pages in the page plot, then evenly. Each chapter grows by inserting only - a
   payoff the canon sets up, a character with no moment, a transition the draft jumps, a
   breather - steered by your note, every addition marked `[NEW 3.2]`. An expansion that changed
   your text is refused.

Out come `draft-edited.md` (the canon pass), `draft-final.md` (the book) and `draft-changes.md`:
every change, every addition, what does not fit, the pages by chapter, and which characters in
the book still need a sheet. Produce stops there. **Edit the drafts again** takes notes ("cut NEW
3.2", "more TJ in chapter 4"); **Script them and lay out** makes the script from `draft-final.md`
by breaking it into pages and panels only - its lines word for word, nothing added. Without
drafts, or with *Improve it*, the room develops the whole script instead.

**Pages are counted for an image model.** Each page is one generation from the sheets, and a
page drifts when it carries too much, so the page count comes from drawability limits, not comic
convention: at most **4 panels a page** and **3 named characters a panel** (Settings), one location
a page where the story allows, a splash for a big moment. The draft edit counts each chapter
that way and sets the book's page count to the total; the writer and the Layout Agent are held
to the same limits.

**Key pages lock the look and the words.** Finished pages go in `data/worlds/<slug>/keypages/` as
`ch01-p01.md` (purpose, description, dialogue, layout, notes) and `ch01-p01.jpg` (the page as drawn
and lettered). A key page is chapter N's page K; the chapter map puts it in the book. Its art is
sent to every agent that sees images as the book's style reference, rides in the packet zip, and
is named in every page packet as the reference to attach. Its words are locked: the Draft Editor
and the writer are told them, and the gate sends a script that drops or changes one back to the
writer. Its layout is that page's. The production room shows the key art on its page.

**The Art Department** (`/art`, `tools/art/server.py`, its own container) is the simple way to lock a book's visuals,
starting fresh. Make a project, upload a reference image or two, and roll the **style plate**:
each candidate is a whole plate - wide shot, two-shot, lit close-up, detail, a palette strip and
material swatches, no text. Keep one per model. Then add characters (a name, a description, a
reference image if you have one) and roll: each candidate is a whole **character sheet** - front,
three-quarter, side and back at one scale, and four expressions - drawn from that model's plate,
the reference, the first character kept and the one kept before. Keep one per model, Next.
Pick a **campaign** and its canon's characters and places are listed to add with one click - a
character with its Visual lock as the description, a place with its world entry. A place rolls
as a **location sheet** (establishing, reverse, street level, detail, another light), drawn from
the plate and the places kept before it; characters follow characters. **Props** (the chip, the
key, the old book) roll as an object sheet - four views, a hand for scale, a close detail, its
other state. **Ready to render** lists every character, place and prop the campaign's laid-out book
draws (`/api/projects/<slug>/needs`), with the pages each is on, against every model with a kept
plate - kept, missing, or not in the cast yet (add it in one click). Choose the models on every roll. Projects live in `art/data/` (not committed); every roll records
what each model was shown.

**Renders** (`/renders`) draw the whole book with GPT Image 2.5 Sunburst, the only drawing
model, art only, with no lettering on it. Every page is drawn from its packet with
reference images: Sheets' style plate (the book's look), the page's key art when it has one, and
that model's own kept lock of every character on the page - built in Sheets, kept with the
campaign under `data/worlds/<slug>/style/locks/<name>-<model>/`, like the style plate at
`data/worlds/<slug>/style/plate.*`; a plate or lock is one book's look and is never shared
across campaigns. Pages are drawn eight at a time (`RENDER_WORKERS` in `.env`; the provider's rate limit is the
ceiling); drawn pages are kept, and one page can be drawn again.

**Every drawing is art-checked** (`app/artcheck.py`): Claude Opus 5.5 looks for extra or missing
fingers, broken limbs, bad faces, cloned figures, stray text and characters off their locks,
against the page's own layout block (not `script.md`, whose page numbers drift after edits). A
major hands, body or face problem is confirmed by a second Opus call on an enlarged crop; one
the close-up does not bear out is kept as minor. A page with a confirmed major problem is drawn
again with the problems named, up to three tries; the report is kept beside the page. (The
first look was Gemini until 2026-10-17 and Llama 4 Maverick until 2026-10-21; Opus finds fewer
false problems, so fewer pages are redrawn for nothing.) On
Prosperity a page costs about $0.19 to draw and $0.09 to check, and about 4 in 10 pages need a
second try, so a page averages **about $0.40 and two minutes**, and a 72-page book **about
$28** (about $14 without the check).

**Lettering is the second step, at `/letter`** - the page on the left, its text on the right.
The rendered art sits under the live text layer; every balloon, caption and sound effect has a
drag handle, and moving one works anywhere on the page, across panels. The rail lists each
item - edit its words, speaker and style (speech, whisper, thought, shout, caption, a
**location header**, or display **sfx** in four sizes, light or dark), or remove it - plus an
add bar and the page's script: click a script line to take its words, pick a kind, and the new
item lands mid-page, selected, ready to drag. Every change writes back to the page's block in
`layouts.md`, so production, the packets and the sketch all say the same thing. **Letter this
page** / **Letter all pages** composite the layer over the drawn art on the server (cairo),
and each version downloads from `/renders` as a zip of PNGs or as a single multi-page PDF.
Renders live in `data/worlds/<slug>/renders/` and are not committed.

**Voices** (`/voices`) is a dialog simulator. Pick who to talk to, who you are - another
character, or a stranger in the world - and when in the story: a page of the page plot, or a
scene of the outline. The character speaks first and never leaves the world; they know the story
only up to that moment. They talk on the picked writer's model (Writer A until one is picked), so
the voice you tune is the voice that writes the script. Mark their lines **that's them** or
**not them** (with how they would really say it, and why), or add a note on the voice as a whole;
**say it again** redraws a line with the voice as tuned now. The tuning shapes the conversation at
once and is kept in `data/worlds/<slug>/voices/` - `<character>.json`, and `<character>.md` for
intake - with every conversation under `voices/chats/`. It is a proposal: the next **Update
canon** carries it into that character's Voice in `characters.md`, and until it has, pre-production
cannot be approved.

**Update canon** runs intake's revision. The canon is the three files - the premise and outline
(`story.md`), the characters, the world - and updating it is not a rewrite: only what an answer,
a note or a rule touches changes, everything else comes back word for word, `facts.md` is
derived again, and only what is still open stays on the list.

**Two updates, then approve.** The desk shows three steps. First, answer the open items, edit
the canon, add notes, and Update canon. Second, read what came back, answer what is still open,
and Update canon again: from the second update on, every item still unanswered and not deferred
takes the room's recommendation (its suggested option), and the round records which ones it
took. Third, **Approve for production**. It opens only when every item is answered or
deferred and the canon carries every answer; it says what approving does and asks you to type
`evoke`. Approving copies the canon onto the production desk, puts the book in development and
starts the Produce chain clean, so the production room's log opens on nothing older than the
approval.

**Intake is five passes, and the room writes the files.** The Script Coordinator has no tools.
The room builds every prompt, parses the file envelope that comes back, checks it and writes
the files itself.

| | pass | in | out |
|---|---|---|---|
| 1 | **synthesis** | everything in `input/`, `rules/`, `references/` | `characters.md`, `world.md`, `story.md` — **three calls at once** |
| 2 | **open items** | those three, your own open-items list — **no references** | `open-items.md`, questions only |
| 3 | **options** | those items, the three files, `references/` | `open-items.md`, every item answered, plus what the research exposes |
| | *the run stops and waits for you* | | |
| 4 | **revision** | your decisions and notes, the three files | the three files **in parallel**, then what is still open |
| 5 | **facts** | the settled three files | `facts.md` |

**Throw your material in under any names.** There is no file you have to create first.
`input/` is whatever you have — `brainstorm.md`, `rough-chapter-1.md`, `pitch.txt`,
`notes-to-self.md`, an old outline, a half-finished `characters.md`. Intake reads each one and
works out what it holds; making the structure is its job, not something you do before calling
it. Early drafts go in `input/` too — a separate `drafts/` folder still works but is not
needed. `.md` and `.txt` are both read.

**Every specialist gets the whole room, but only one job.** Pass 1 is three calls running at
the same time, one per file, each reading all your material; pass 4 is the same, then the
open-items list. This is measured, not theoretical: asked for several long files in one reply,
the model wrote the first properly and thinned out, delivering 38–52% of the source with the
last file half empty. Each call now has its own output budget.

Reading broadly is the other half of it. A character fact turns up in a chapter draft, a world
rule in a line of dialogue, a story beat in a character note — so nothing is routed by
filename. Every call sees everything and takes what belongs to it.

The three calls are independent views of one snapshot, and they may read an ambiguity
differently — `characters.md` saying Leona chose exile while `story.md` says she was forced
out. That is fine. Pass 2 exists to catch exactly that, and there is no hidden reconciliation
step in pass 1. Each call validates and retries on its own, so a file that came back fine is
never thrown away because a sibling failed.

**One artifact per reply, and formatting is the room's job.** Each call returns the plain
markdown of its file — no envelope, no markers. A code fence, a stray marker or a line of "Here
is the document" gets stripped. Then the room *repairs* the shape rather than rejecting it: a
characters file whose names came back at `##` with no `## Characters` wrapper gets the names
demoted and the wrapper added; bolded field lines in `open-items.md` (`- **file:** x`) are
rewritten so the screen can read them; unnumbered items get numbered; a missing title is added.
Every repair is logged in `run.json` and shown in the feed.

**Whatever the model returns is used.** There is exactly one reason to make a call again: the
reply came back empty. Everything else is written down and carried on with. A short file, an
items list the parser cannot read, an option with no source label, a file that ran to the token
ceiling, something that reads more like a refusal than a document — all of it is noted in
`run.json` and shown in the feed, and all of it is used. A model is a model, not a
deterministic function; spending another call and throwing away what it wrote is the wrong
answer to a formatting problem. Shaping the result is the room's job, afterwards.

Each call gets a 64,000-token output budget, near the model's ceiling, so a file that should
run long runs long instead of coming back cut off.

**`facts.md` comes last, and only after you have decided.** It is a continuity ledger derived
from the settled project — ages, dates, who is related to whom, how a device works, what is
locked — for the Continuity Editor to check pages against. It is never an input to synthesis,
and it is not a mirror of your rules: a rule that shapes how the book is written but settles
nothing about the world produces no line in it.

Pass 1 organizes and enriches; it does not resolve. Pass 2 finds the gaps and is deliberately
the one pass with no research in reach — a reader holding a shelf will use it to make a thin
file look finished, and then what it reports missing is not really missing. Pass 3 is the only
pass that proposes answers.

**Pass 3 also challenges the book against the research.** It is the first pass to see the
shelf, so it is the only one that can catch what the project's own documents never could:
fictional geology that conflicts with real geology, a journey that cannot take that long, a
legal mechanism implausible in the jurisdiction intended, a technology that breaks the hard-SF
rules, an economy that does not work the way the book says. Three documents agreeing with each
other is not evidence they are right about the world. Where research materially challenges
something the project proposes, Pass 3 raises a new item marked `from: research-check` and
gives it options on the spot — not because the shelf holds more detail than the book needs,
but only where ignoring it would cost you plausibility, continuity or credibility.

**The room checks each call:** all the files present, none empty, none truncated, each reading
like the document its name promises, every option in pass 3 carrying a source label. A call
that fails is retried — the same call, with every problem seen so far plus the standing bar —
up to three times, then the run fails. It does not advance and it does not report done.

**The files are working source documents, not summaries.** The room writes the book from them
and never sees your sources again, so a page-by-page draft stays page-by-page: beats,
decisions, consequences, reveals, dialogue worth keeping, on-screen text, numbers, objects,
specific actions and the causal link between one beat and the next. Duplication collapses;
detail does not. Reducing a detailed chapter to a synopsis is the one failure the synthesis
guides warn about hardest.

**Preservation is telemetry, not a gate.** Passes 1 and 4 are measured against what they were
given — what share of the distinctive names, terms and numbers survived, and the rough mass
ratio — across the whole set rather than file by file, and against your own material and rules,
never the research shelf. Dropped terms are sorted into numbers, names and terms, on-screen
text and craft vocabulary, so you can tell a lost measurement from a lost formatting word; a
second coverage figure ignores the craft vocabulary entirely. Below 85% coverage or 30% mass it
says so, in the feed and in `run.json`. It never discards a reply and never re-runs a pass, and
none of the categories is a failure condition. The numbers are there to compare models and
prompts, and to tell you a synthesis is worth reading closely before you approve it.

**The guard never measures research.** It compares against `input/` and `rules/` only. The
shelf is there to make the book better and most of it should rightly leave no trace; measuring
against it would demand the files transcribe your research.

**Research is part of the creative loop.** Have the idea, find the real-world material that
makes it richer, stranger or more specific, put it in `references/`, and intake uses it twice —
in pass 1 while it shapes the project, and in pass 3 to ground the options. So
`use_references_during_synthesis` defaults to **on**. What research may not do is become canon
by being plausible: a point from the shelf is cited and marked as real-world reporting, and
anything built on it is written as a proposal and raised as an open item. Set the flag to
`false` for a consolidation run.

**Open items: the room proposes, you decide.** Passes 2 and 3 write `open-items.md`: every gap
and contradiction the three files leave, numbered, each with

**Open items are reconciled, never restarted.** Pass 2 works from two independent sources: the
questions it finds in the new synthesis, and every open item that already existed — the list on
the desk from the last round, with whatever you edited into it, plus an `input/open-items.md`
if you keep one. For each prior item it decides: still unresolved (kept, in your words, with
your proposed solution), resolved by an explicit decision or a binding rule or material that
now directly settles it (removed), partly resolved (rewritten around what is still uncertain),
a duplicate (merged, keeping your wording), or contradicted by the synthesis (kept — the
disagreement is evidence). What comes back is one reconciled list, each item marked `from:`
showrunner, script coordinator or both.

**A question does not disappear because the synthesis forgot it.** A working document stating
one version confidently settles nothing — very often it has just carried the problematic
version forward, which is why you raised the item. Pass 2 is told this explicitly, with a
worked example.

**Every option says where it comes from.** Pass 3 labels each one **[established]** in your own
material, **[research]** from the shelf, **[inferred]** from the four files, or **[invented]**,
with its source — so a plausible suggestion never reads as something the book already settled.
A pass 3 reply with an unlabelled option is rejected and asked again.

**Three things you can do with an item.** **Answer** it — on either screen, which writes it to
`rules/decisions.md`, or with a `- decision:` line in `preproduction/open-items.md`. **Defer** it with
a `- defer: <why>` line, which leaves it open on purpose and holds nothing up; pass 4 must not
quietly answer it. Or leave it alone.

**Notes carry weight.** Not everything you want to say answers a question: "Adrian should stay
morally ambiguous", "Oasis should feel more desirable and less sterile", "give Bi11bot slightly
more humour". Write those in a `## Feedback` block at the end of `open-items.md`, or attach one
to a single item with `- feedback:`. Mark each with **[HIGH]**, **[MEDIUM]** or **[LOW]** — an
unmarked note is MEDIUM:

- **[HIGH]** must materially shape all the revision work it touches.
- **[MEDIUM]** shapes the relevant material unless something with more authority says otherwise.
- **[LOW]** is a preference: used where it improves the work, never at the cost of an unrelated
  change.

Pass 4 is given them with the authority of a rule for that run. Where a note and a decision
pull against each other, the decision says *what is true* and the note says *how it reads*.
Notes are *not* written into `rules/` — promoting one to a permanent rule is yours to do.

**Pass 4 and 5.** **Run intake again** and the round is a revision: each answer goes into the
file it belongs to, stated as settled and cited, followed through every other file it touches;
your notes shape how all of it reads; deferred items stay put; and `open-items.md` comes back
holding only what is still open. It is a controlled revision, not another synthesis — nothing
unrelated changes and nothing may fall out. The shelf is absent unless a decision rests on it.
Then pass 5 derives `facts.md` from the settled project.

The round picks its own mode: revision when the three files exist and anything is waiting — an
answer *or* a note — and a fresh synthesis otherwise. Post a round with `{"mode": "synthesis"}`
or `{"mode": "revision"}` to override.

**How a round ends.** Passes 1–3 leave it `awaiting_showrunner_decisions`; a finished pass 5
leaves it `ready_for_review`. Neither is `done`, and `run.json` also records which files this
run generated, which were carried forward, and which **you** edited by hand since the last
round.

**Other mediums.** The pipeline does not care whether the book is a graphic novel, a novel, a
screenplay, a game or an audio drama. What changes is `craft.md` and the expected shape of
`story.md`; `characters.md`, `world.md`, `facts.md` and `open-items.md` stay as they are.

**Under the hood.** All three synthesis calls work from one snapshot of the material, recorded
in `run.json`, so a set of files can never be half from one state and half from another. They
share an identical system prompt and payload prefix — only the last few lines differ — so a
provider that caches prefixes can reuse it. Each call gets its own 30,000-token output budget,
and the room warns if a prompt goes past a soft ceiling well below the model's advertised
window, since an advertised context is not a good working range.

**Two ways a book starts, one path through the room.** From scratch, `drafts/` is empty and
`input/` holds raw notes: the three files come out thin with long Open lists, and development
does most of the building. With chapters already written (Prosperity), they go in `drafts/`:
`story.md` starts as the beats of what exists and `characters.md` as the people the way the
drafts play them, and development is mostly deciding what to keep. Drafts are idea drafts
either way — the room writes its own version.

One folder per world, and the same words inside each, so a person opening any folder knows
what they are looking at (docs/plans/world-builder.md):

```
data/worlds/
  <world>/
    world.json      its name and settings
    rules/          what the book must not contradict
    input/          anything you want read, any quality: notes, sketches, plans
    drafts/         pages or chapters already written. Empty when a book starts from scratch
    references/     material to draw on, grouped for your own sake
    bible/          intake's desk: characters, world, story, facts, open items, and its rounds
      characters/   one file per character, and its lock (<name>_lock.png), made from characters.md
      places/ props/  one file per place and key prop, made from world.md (app/bible.py)
    comic/          the room's desk from development on: brief, script, layouts, page prompts, previous/
    usage.jsonl     every model call and drawn page for this world, and what it cost
    _morgue/        this world's clippings, kept for people, so an old document is never lost
```

**One question decides where a file goes: does it bind the book?** `rules/` binds — the bible,
each chapter's own truth, who each character is. (Not to be confused with **the showrunner's
standing rules**, which are how you want the room to work and live in `taste-writers.md`.)
Nothing else in a world binds: `input/` for anything you want read at any quality,
`drafts/` for what is already written, `references/` for material to draw on, `bible/` and `comic/` for what the room wrote.

**Only `rules/` binds**, so a folder you invent inside a campaign is non-binding by default —
group your material however suits you, and you cannot turn a rough note into canon by filing it
somewhere. `references/` is research about the real world, and part of the creative loop: read in intake's
first pass to enrich the project and in its third to ground the options, never canon until you
approve it. It is otherwise a folder for your own sake, read the same way `input/`
is read.

**The pitch is optional, and it is input.** If you want to say what the book should be, write
`input/pitch.md`; the Script Coordinator reads it with everything else and carries it into the
three files. No agent is handed it separately, and nothing on either desk steers intake: the
desk starts empty.

`input/` is the heap, and it is meant to be one: a reference document, a prompt that worked,
rough notes, dropped in without deciding anything first. The room reads it, mines it, and is
never bound by it.

**Nothing in the code decides whether a document is worldbuilding or reporting.** A
document says what it is in its own words — its title, its frontmatter, its first line — and the
agent reading it works that out. `triangle-money.md` opens with "Grounded worldbuilding for what
money is like…"; `hard-sf-rules.md` opens with "How a grounded story invents things without lying to the
reader." Those sentences
are the classification, and they are also what a person reads. There is no marker to write:
if you want the hard SF rules to bind the book, the document goes in `rules/`, which is where
Prosperity keeps it. The one folder that does say what a file is is `drafts/`: a draft is read for what
happens in it and how its people talk, and reaches the Script Coordinator under its own heading.

A file is
named by its path, so `prosperity/rules/chapter-04.md` and
`prosperity/drafts/chapter-04.md` are two different things and are read as what they are.
A new world is `data/worlds/<name>/` with `world.json`, `rules/`, `input/`, `drafts/`,
`references/`, `bible/` and `comic/`, which is what **+ New campaign** makes.

And a third rule that is only a naming convention: **inside the library — `data/worlds/` — a
folder whose name starts with an underscore is not library material.**
The room skips it when it lists the library, when a round carries references into a prompt, and
when an agent asks for a file by name; `never_read` in `app/projects.py` is the whole of it, and
there is no list of special folder names anywhere. Those folders are for people. (An agent's own folder is not library material
either, so the underscore says nothing there: `skills/` are given by the team file, not read as library material.)

**A campaign reads its own folder and never another campaign's.** That is a folder rule, not
a setting: the room only ever walks `data/worlds/<the world that is running>/`. Material two
books share is copied into each (`hard-sf-rules.md` sits in both campaigns' `rules/`). So Prosperity is not told about emperor penguins because Avalanche exists, a new
campaign cannot reach into the others, and a file you drop into a campaign's `input/` is read
the moment you save it, with nothing to add to a list. It holds for a file asked for by name
too, so an agent cannot read across the boundary either.

**Within that, a campaign picks what it uses** — **References…** in **The room** tab lists both
folders; default: all of them. The summary beside the picker shows how many KB the Script Coordinator
will carry. With references in place the pitch is optional. Each round keeps a copy of the references it used, and `run.json` records
a hash of each.

The campaign's files are the campaign's files: edit them in place. The scripts that once
split a long source document into them were one-off utilities for importing older material,
and they are retired (git history, and the archived morgue).

**What a reference is.** Four kinds, each arriving under its own heading so the Script Coordinator is
told which it is reading:

| Kind | Where it comes from | What the room does with it |
|---|---|---|
| rules | a campaign's `rules/` | must not contradict it; where it conflicts with the room's files, the rules win |
| drafts | a campaign's `drafts/` | what is written so far: the best evidence of the story and the voices, and still an idea draft — it binds nothing, and the room writes its own version |
| input | a campaign's `input/`, or anywhere else in it | your own material, under any names: brainstorms, fragments, notes, rough chapters, old outlines, earlier structured files. It binds the book to nothing and none of it has happened. What each document *is* comes from the document, never from its filename. `.md` and `.txt` |
| references | a campaign's `references/` | research about the real world, gathered to feed the creative work. Pass 1 reads it to enrich the project (unless you turn `use_references_during_synthesis` off) and pass 3 reads it for options labelled **[research]**; passes 2, 4 and 5 never see it. Nothing here becomes canon by being plausible — it becomes canon when you approve it |

`rules/alpha.md` is the case in point for the one question a folder answers: it
arrived as a craft skill, but it is who Alpha is rather than a menu of options, so it sits in
`rules/` and binds the book.

The skills label their material with the vocabulary in
the campaign's `rules/hard-sf-rules.md` — **T** truth, **EG** educated guess, **S** speculation, **L** license,
**Cut** — along with the rules for a license, the license log and the Thorne and Tyson tests.
Writers keep those labels when they use guide material, and the Continuity Editor's
**plausibility ledger** reports unlicensed inventions, licenses that contradict a truth beside
them, and a license used to skip work the characters should have done.

**Only the Script Coordinator reads the library, and the room reads its three files.**
`characters.md`, `world.md` and `story.md` go to the Director, the Plotter, the Character
Designer, the writers, the Layout Agent and the Continuity Editor. (The First Reader reads cold
and the Letterer reads only the pages, so neither gets them.) `facts.md` is the
fact-checker's list — every checkable statement in the material, one per line, tagged with the
material's own label and its source — and the Continuity Editor reads it beside the book. An
agent that asks `read_artifact` for a file under `worlds/` is refused and pointed at the three files.

## Changing the words, and translating them

The art and the words are kept apart on purpose. Pages are drawn with no text; every balloon,
caption and sound effect lives in the page's block in `layouts.md`, and the room draws it as a
layer over the art (`app/lettering.py`, composited with cairo in `app/render.py`). Lettering
calls no model.

| Change | Re-letter | Redraw instead |
|---|---|---|
| One line on one page | $0, seconds | about $0.40, two minutes |
| A dialogue pass on a 72-page book | $0, seconds | about $28, hours |
| Ten rounds of text notes | $0 | about $280 |

A text change also needs no new art check: the approved drawing is never touched, so faces,
poses and composition cannot drift. What is left to look at is the lettering itself - a longer
line can outgrow its balloon - which the Letterer and Press Check read. Redraw only when the
picture is wrong; a line that changes what is drawn (a new action, a different character) needs
that page redrawn.

**To change a line:** edit it at `/letter` (or in `layouts.md`), then **Letter this page** or
**Letter all pages**.

### How to: apply a translation offline, at no cost

`scripts/translate.py` letters the drawn book in another language over the art already drawn.
No model is called, nothing leaves the machine, and nothing in the campaign changes:
`layouts.md`, the art and the English pages stay as they are. On Prosperity it letters 46 pages
in about 15 seconds.

1. **Export the lines** to a spreadsheet, one row per balloon, caption and sound effect:

   ```sh
   .venv/bin/python scripts/translate.py export prosperity lines.csv
   ```

   Columns: `page`, `panel`, `item`, `type`, `speaker`, `text`, and an empty `translation`.

2. **Translate** by filling the `translation` column - by hand, with a translator, or with any
   tool you like, offline or not. Leave the other columns as they are; a row left blank keeps
   the original line. Save it as CSV in UTF-8 (`lines-es.csv`).

3. **Apply it** to the drawn art, into a folder of its own:

   ```sh
   .venv/bin/python scripts/translate.py apply prosperity lines-es.csv out/es
   ```

   One lettered PNG per page that has art (`renders/sunburst/art`). In Docker, put the CSV in the repo and run
   `docker compose exec app python scripts/translate.py apply prosperity /app/lines-es.csv /app/out/es`.

4. **Read the pages.** Translations run longer (German and Spanish often by a fifth or more),
   and a long line can crowd its balloon: shorten the line in the CSV and apply again, which
   costs nothing.

Notes:

- **Export again after the layouts change.** Rows are matched by page and item number; `apply`
  says how many translated lines matched nothing.
- **Fonts and scripts.** Lettering uses Comic Neue (Comic Sans on a Mac), which covers Latin
  alphabets with accents. Other alphabets (Cyrillic, Greek, CJK, Arabic) need a font with those
  glyphs installed, and right-to-left languages are not laid out right-to-left.
- **Sound effects** are in the sheet too; translate them or leave them, as comics do both.

## Guiding the agents

An agent is one file. What a medium needs is a skill, and a tool's team file says who it uses
(docs/plans/world-builder.md, "Agents"):

```
agents/
  <agent>.md              frontmatter: name, title, description, tags, tier, model, reads,
                          outputs, settings, why; then the agent's own brief
  <agent>_ref.png         reference images (png, jpg, webp, gif), sent with the brief
  tools/                  what an agent can call: one json schema per tool
skills/
  comic/                  the writers' room's know-how: shared_craft.md, shared_house-style.md,
                          writers_role.md, writers_craft.md, layout_emotion.md, ... and the
                          provocation deck (shared_deck.txt, shared_words.txt)
  bible/                  making a world's bible: the Script Coordinator's passes
teams/
  comic.json              "shared": skills every agent gets; "agents": what each is given, in
                          order (a bare name is the agent's own file); "phases": who runs when
```

- **Change how an agent works:** edit its `agents/<agent>.md` or one of its skills. The team
  file sets the order the model reads them in; a new skill is a new file named in the team.
- **Long craft references** are skills of the agent that needs them: the Layout Agent carries
  four (layout, panel picking, set design, emotion), the writers one (`writers_actual-script-writing.md`).
- **Add references:** add `agents/<agent>_ref.png`. Images are sent to the model, so use a vision-capable model or set `SEND_IMAGES=false`.
- **Change what a tool says:** edit its file in `agents/tools/`. The `description` and
  `parameters` are what the model sees, so the wording steers behaviour; `_why` lines are
  comments for the next person. An agent gets every implemented tool unless its settings
  name a `tools` list, `write_artifact` refuses any file that is not its own output, and
  `generate_image` needs `generate_images: true`. A cold reader (`context: minimal`) gets
  `write_artifact` and `finish` only, so it can neither browse the room nor be provoked.
- **Add an agent:** write `agents/<name>.md`, list it in `teams/comic.json` under "agents" and
  in a phase. `context: minimal` gives it only its own file, its skills and its `reads` — no
  shared skills, references or tools to browse the room (the First Reader uses this).
  `tests/test_team.py` checks every name a team lists exists.
- **Random entry:** the `provoke` tool deals 3 cards from `skills/comic/shared_deck.txt` (one move
  per line), a word from `shared_words.txt` and a random heading from the story or script as a
  target. Drawn by code, so it is not an idea the model talked itself into, and pulled rather
  than dealt: a writer asks when the obvious version of a beat is the one it keeps writing, and
  a writer who isn't stuck pays nothing. The draw shows in the live feed.

## Each world's AI Config

Every world (book) sets its own model **endpoint**, **API key** and **default models** in the
website: open the book, then **AI Config** at the top right (`/ai?p=<book>`). Nothing about an
AI endpoint is set in `.env` or a config file. Two worlds can use different endpoints and keys.

- The endpoint is any OpenAI-compatible URL, OpenRouter by default. It must be `https://`, or
  plain `http://` only for a server on this machine or this compose network (Ollama, the mock).
- A key is tested with the endpoint before it is kept. It is stored encrypted in
  `state/ai.sqlite`, never in the world's folder, locked with the instance secret
  `WRITERS_ROOM_SECRET` (or `WRITERS_ROOM_SECRET_FILE`, a Docker secret). It is never shown
  again, only its last four characters, and never logged.
- **Changing the endpoint clears the key**, so a key is never sent to a host it wasn't saved for.
- A 401 or 403 from the endpoint marks the key as not working, and every page in that world shows
  a banner with **Set key**.
- On OpenRouter the page shows what's left on the key. Every endpoint shows what the world has
  spent, from the usage ledger.
- Three default models: **art** (what draws the pages), **fast** and **thoughtful**. An agent
  with no model of its own uses its tier's default.

## Per-agent settings

Click **Model** on an agent's card: its **tier** (fast or thoughtful) and, if it should have one,
its own **model**, with **Load models** (the world's endpoint's list), **Test** (one tiny call in
the current book) and **Use this model & tier for all agents**. **Show advanced** reveals
everything else. The endpoint and key are not here: they are the world's.

**Each agent's frontmatter is committed** and holds its tier, its own model if it
has one, and **tuned defaults for that kind of agent**: no host, no key. Its `why` note (shown in the advanced
view) explains them:

| Agent | Temp | Max tokens | Why |
|---|---|---|---|
| Script Coordinator | 0.2 | 64,000 | reading and organizing, not invention; one whole file per reply, so max tokens near the model's ceiling |
| Director | 0.6 | 16,000 | judgment and consistency; sees reference images |
| Plotter | 0.9 | 8,000 | structure with surprises |
| Character Designer | 0.7 | 8,000 | exact, reusable descriptions; sees reference images |
| Draft Editor | 0.2 | 16,000 | checking and minimal change, not invention; a whole chapter back per call |
| Writer A | 0.7 | 16,000 | the spare, image-led voice; the longest output, 600 s timeout |
| Writer B | 1.0 | 16,000 | the dialogue-led voice; same budget. Give the two different models if you can |
| Layout Agent | 0.5 | 16,000 | valid layout JSON for every page |
| Letterer | 0.2 | 8,000 | literal and careful |
| Press Check | 0.2 | 8,000 | literal reading of the lettered pages; needs a model that reads images |
| Continuity Editor | 0.1 | 10,000 | catches everything; exact `BLOCKERS` line |
| First Reader | 0.3 | 24,000 | reads both auditions cold, the pages only; the strongest model in the room, and a stranger to Writer A |
| Cold Reader, Second Cold Reader | 0.3 | 24,000 | the whole script, read cold; the second from a model family the picked writer does not use, so the two disagree for real |
| Analyst | 0.3 | 24,000 | the book as its audience, partner and backer would meet it |

Blank or `null` fields use the defaults (the world's model for the tier); keys starting with `_` are comments. When the
UI changes a setting, the change shows up in `git diff`.

| Field | Meaning |
|---|---|
| `tier` | `fast` or `thoughtful` (default): which of the world's default models it uses. |
| `model` | Its own model, over the tier default (usually set in the UI). Must exist on the world's endpoint. |
| `temperature`, `max_tokens` | Sent with every chat request. Models that reject them (e.g. reasoning models) are handled: `temperature` is dropped and `max_tokens` becomes `max_completion_tokens`, remembered per model. |
| `extra` | Merged into the chat request body (`top_p`, `reasoning_effort`, …). |
| `max_steps`, `timeout`, `send_images` | Loop length, request timeout in seconds, and whether reference images are sent. |
| `tools` | Which tools from `agents/tools/` this agent may call — `list_artifacts`, `read_artifact`, `search`, `provoke`, `write_artifact`, `generate_image`, `finish`. Empty means all it can use. |
| `references` | Script Coordinator only: `"full"` (the chosen library files go into every call) or `"list"` (names and sizes only, read on demand). |
| `generate_images`, `image_*` | Image generation (art room), on the world's endpoint and key; with no `image_model`, the world's art model. |

A bad agent file is flagged on the card and blocks runs that include that agent.

## Rounds, runs and images

- Every run is a round — **Run selected roles only** too — starting from the current working copy (including your manual edits) and recording every write. A stopped or failed run still leaves a complete round.
- Images (art-room roles, or chat replies that include images) are saved with round-prefixed names in `images/`, so nothing is overwritten.
- Pick a round from the **Files** dropdown to browse its files, replay its feed, see its model calls, or **Restore** its book files into the working copy.

## Search

Everything the room can read is indexed for hybrid search: each campaign's `rules/` and
`input/`, the craft skills, and each campaign's own desk. A scope is the folder a file sits in
(`prosperity/rules`, `prosperity/input`, `skills`) or `project:<slug>` for the desk, so a search
can ask one campaign or one part of it without knowing file names. Deleting a file drops its
passages: `indexed_as` in `app/search.py` rebuilds the key the file was indexed under, because
by then the file is gone and cannot be looked up.

- **Keywords** — BM25 in OpenSearch over the passage, its heading path, and the keywords drawn
  from it. A term that is common in one passage and rare everywhere else is a keyword, so a
  record carries *brine*, *cooperative*, *Evokation* rather than *page* and *the room*.
- **Meaning** — `embeddinggemma`, served by Ollama on your machine. Local, free to re-run.
- **Hybrid** — both at once, normalised and combined by OpenSearch's own pipeline, so
  `balloon tails` and `how does a family here talk about money` both work.

A passage is a markdown section carrying its heading path, so a hit reads
`triangle-money.md › The big truths › Three countries, three money cultures` instead of naming a
22 KB file. Indexing is keyed by content hash — an unchanged passage is never re-embedded — so
the first pass over this library is 763 passages and a few minutes of embedding, while a full
pass with nothing changed walks the same 763 and re-embeds none of them in about half a second.

The index lives in the `opensearch-data` Docker volume and is published on
`127.0.0.1:9200`, so you can query it yourself:

```sh
curl -s 'localhost:9200/writers-room/_count'
curl -s localhost:8000/api/search/health          # what is up, and how much is indexed
curl -s 'localhost:8000/api/search?q=water+permits&scope=skills&mode=keywords'
```

**Who searches.** The **Files** pane has the search box — pick hybrid, keywords or meaning, and
a scope, and click a hit to open that file, whether or not this round carries it. The agents have it as a tool (`agents/tools/search.json`),
so a writer can reach the whole library without carrying it. MCP clients get `search_room` and
`reindex`.

**Staying current.** The app watches every file the index covers and reindexes the ones that
change: **an edit is searchable a second or two after you save it** — 0.16 s for a host save to
reach the container, up to 0.5 s of poll, then chunking the one file, embedding what changed
(0.15 s a passage) and a refresh. The same applies to what an agent writes mid-round, so a page
the Layout Agent has just written is searchable while the round is still going.

One changed file costs one file's work: the passages it lost are dropped, the ones it gained are
embedded, everything else is left alone. Rewriting one passage of a 22 KB file re-embeds that
passage and leaves the other twenty alone.

It polls (twice a second, a few dozen `stat` calls) rather than using an OS file watcher,
because the app runs in the container while you edit on the host: macOS bind mounts do not
forward inotify events, so a watcher would see what the agents write and stay silent for
everything you save. Running the app natively instead makes an OS watcher the better choice —
only the trigger would change.

**Running it.** `docker compose up -d` starts OpenSearch beside the app, which indexes on start
and watches from then on. Ollama runs on your machine with `ollama pull embeddinggemma`.
Without either, the room works as before: the box says search is off, and the agents' tool tells
them to fall back to `list_artifacts` and `read_artifact`.

## The room's tools, over MCP

The seven tools an agent calls are defined in `agents/tools/`. The room also serves them over
MCP, so a chat client, an editor or another agent can work on a book without going through the
screen:

```sh
claude mcp add --transport http writers-room http://localhost:8000/mcp/
```

| Tool | What it does |
|---|---|
| `list_projects` | the campaigns you can run, by name |
| `list_artifacts` | a project's room files and its reference material |
| `read_artifact` | one file, e.g. `script.md` or `worlds/my-world/rules/alpha.md` |
| `write_artifact` | overwrite one room file with complete markdown |
| `search_room` | hybrid search over the library, the skills and a project's files |
| `provoke` | three cards, a word and a target heading drawn from the project's story or script |
| `reindex` | rebuild the index from disk; unchanged passages are not re-embedded |
| `page_prompts` | the deliverable: every page's prompt, or one page's |

Outside a round there is no agent, so every tool takes the project it acts on and
`write_artifact` is not restricted to one agent's outputs. The guards are the same either way,
and in the same code: pages you have kept are put back, your standing rules are restored, and
saving `layouts.md` redraws the sketch. `finish` is not served — it ends an agent's turn, which
means nothing from outside — and neither is `generate_image`.

## Always the file on disk

Nothing about an agent is cached between turns. Every time an agent takes the floor it reads
its guides, its settings, the tool files in `agents/tools/`, and whichever library files it
carries, straight from disk — so editing a `.md` while a round is running changes what the next
writer sees, and pausing the round to edit one is a real way to work. The same goes for the
tools served over MCP: their descriptions are re-read before a client is shown them.

The exceptions are not markdown: code under `app/` is baked into the Docker image and needs
`docker compose up -d --build app`, and the browser caches
the app's own JS and CSS (a hard reload picks up a new build).

## Call logs and costs

Every model call — chat and image, successful or failed — is recorded three ways:

```
rounds/<slug>-r03-ai/calls/<slug>-r03-ai-call-0007-writer-a-chat.json   full request + response
rounds/<slug>-r03-ai/<slug>-r03-ai-calls.jsonl                           one summary line per call
logs/usage.jsonl                                               the same lines, across all campaigns
```

A summary line has: project, round (`version`), agent, kind (`chat`/`image`), provider host, model,
input / cached / image / output / reasoning tokens, `cost_usd`, `cost_source`, duration,
HTTP status, error, and the path to the full log.

- **Cost** comes from the provider when it reports one (`usage.cost`, which OpenRouter returns). Otherwise it's worked out from `pricing.json` (USD per 1M tokens, or `per_image`). A model found in neither is logged as `unpriced` and flagged in the UI. **Check `pricing.json` against your providers' current prices**; the file reloads automatically when you change it.
- **Images** inside requests and responses (base64) are saved once to `calls/blobs/` and replaced by `<blob:calls/blobs/…>`, so logs stay readable. API keys are never logged.
- **In the UI:** each call shows its tokens and cost in the live feed, and agent cards show what their last run cost. The **Costs** section breaks spending down by role, by provider/model, by role × provider/model, and by chat vs image, for this project, a selected round, or all projects. A round's **Model calls** button lists its calls, with links to the full JSON.
- **Your own analysis:** `logs/usage.jsonl` loads straight into pandas: `pd.read_json("logs/usage.jsonl", lines=True)`.
- **Totals:** each round's `run.json` has a `usage` block with totals per agent.
- **Outside rounds:** every drawn page (model, seconds, cost, art-check tries and result), every
  Story desk check and lock redraw, and every Riff message and preview also get a line in
  `logs/usage.jsonl`, so pages, minutes and cost per run stay on record after `renders/` is
  redrawn. Docker mounts `./logs`, so the ledger survives rebuilds.

## How an agent works

`app/agent.py` is a plain loop:

1. The system prompt is the agent's mission plus its guides (`role.md`, `craft.md`, the shared ones).
2. The first message is the upstream files listed in `reads`, any previous draft, the phase it is running in, your note, and the images.
3. The model calls tools — the ones in `agents/tools/` this agent carries: `list_artifacts`, `read_artifact`, `search`, `provoke`, `write_artifact` (its own outputs only), `generate_image` (if enabled) and `finish` — until it calls `finish` or stops calling tools.
4. The handoff note is appended to `room-log.md`.

If the endpoint rejects tool calling, the agent retries as a plain chat and saves the reply as its deliverable.

Tool calls are repaired before they run. Some models glue two calls into one `arguments`
string — `{"name": "script.md"}{"name": "layouts.md"}` — and a provider that validates the
transcript then rejects every later request in that turn, which used to kill the round. Each
object becomes its own call, anything that still will not parse becomes an empty call for the
tool to complain about, and the feed says which happened.

## Limits

- One run per project at a time.
- Search is optional: without OpenSearch or Ollama the room works, and the agents' `search` tool
  tells them to fall back to `list_artifacts` and `read_artifact`.
- The MCP endpoint and the API have no authentication. Both are bound to `127.0.0.1`; anything
  that can reach them can read and write your books.
- With the object store, up to `S3_SYNC_SECONDS` of writes can be lost if the app container is killed without a clean stop.
- Live runs are tracked in memory: restarting the server during a run ends it. The run's round keeps everything written up to that point, but its status stays `running`.

## License and credits

- **Software:** Copyright (c) 2026 Nathan Verrill. Free to use, change and share for any noncommercial purpose, under the [PolyForm Noncommercial License 1.0.0](LICENSE.md). Keep the `Required Notice` line with any copy. Commercial use needs a separate license from the copyright holder.
- **Story:** the Prosperity story, its characters and its world are Copyright (c) Bob Hawkins, all rights reserved. They are not covered by the software license.
