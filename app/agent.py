"""One agent = one role working on one project.

The loop is deliberately plain:
    1. build a system prompt from the role's guides
    2. send the task (+ reference images)
    3. while the model asks for tools: run them, send results back
    4. stop when the model calls `finish` or stops asking for tools

Each agent uses its own AgentConfig (its agents/<name>.md frontmatter), so roles can run
on different providers, models and temperatures.

If the endpoint does not support tool calling, the agent falls back to a
single request and saves the reply as its deliverable.
"""
import base64
import dataclasses
import json
import re

from . import llm, projects, review, rules, search, thumbnails, keypages
from . import readers
from . import agents as agents_mod
from .agents import gather_context, random_entry
from .usage import CallLogger

REF_PREFIX = "worlds/"  # the showrunner's material: intake's to read (app/intake.py), nobody else's


IMPLEMENTED = ("list_artifacts", "read_artifact", "search", "provoke", "write_artifact", "generate_image", "finish")
MINIMAL = ("write_artifact", "finish")     # a cold reader cannot browse the room
PRIVATE = ("facts.md",)    # the fact-checker's list: only the roles listed as reading it


def repair_calls(calls, warn=lambda msg: None):
    """Make a model's tool calls valid before they are run or sent back.

    Some models emit two calls glued into one `arguments` string —
    `{"name": "script.md"}{"name": "layouts.md"}` — which is what the model meant to be two
    reads. A provider that validates the transcript rejects the whole next request over it, so
    the malformed call must not be kept in the history: each object becomes its own call, with
    its own id, and anything that still will not parse becomes an empty argument object for the
    tool itself to complain about."""
    out = []
    for call in calls:
        raw = (call.get("function") or {}).get("arguments") or "{}"
        objects, rest, decoder = [], raw.strip(), json.JSONDecoder()
        while rest:
            try:
                obj, end = decoder.raw_decode(rest)
            except json.JSONDecodeError:
                break
            objects.append(obj)
            rest = rest[end:].strip()
        if not objects or rest:
            warn(f"{call['function']['name']}: arguments were not valid JSON; "
                 f"sent back as an empty call")
            objects = objects or [{}]
        if len(objects) > 1:
            warn(f"{call['function']['name']}: {len(objects)} calls arrived glued together; "
                 "split into separate calls")
        for i, obj in enumerate(objects):
            out.append({**call,
                        "id": call["id"] if i == 0 else f"{call['id']}-{i + 1}",
                        "function": {**call["function"], "arguments": json.dumps(obj)}})
    return out


def tools_for(role, cfg, emit=None):
    """The tools this agent may call, from agents/tools/*.json.

    Its settings can name a `tools` list; otherwise it gets everything implemented here,
    minus generate_image unless it is set up for images. A schema with no implementation is
    skipped with a warning rather than offered to the model."""
    available = agents_mod.load_tools()
    for name in sorted(set(available) - set(IMPLEMENTED)):
        available.pop(name)
        if emit:
            emit("warn", text=f"agents/tools/{name}.json has no implementation; skipped")
    order = [n for n in IMPLEMENTED if n in available]      # a sensible order, not the file order
    wanted = MINIMAL if role.minimal else (order if cfg.tools is None else cfg.tools)   # [] = no tools: plain chat
    if not cfg.can_generate_images:
        wanted = [n for n in wanted if n != "generate_image"]
    return [available[n] for n in wanted if n in available]



def story_targets(slug):
    """Headings from the story and script: the places a random target can point at."""
    found = []
    for name in ("story.md", "script.md"):
        text = projects.read_artifact(slug, name) or ""
        found += [l.lstrip("#").strip() for l in text.splitlines() if re.match(r"^#{2,3} \S", l)]
    return found


def page_of(message):
    m = re.match(r"page (\d+)", message)
    return int(m.group(1)) if m else None


def _review_size(data):
    """A page image at review size: the model judges placement and sense, not pixels, and a
    book of full-resolution PNGs in one request breaks the pipe."""
    import io
    from PIL import Image
    im = Image.open(io.BytesIO(data)).convert("RGB")
    im.thumbnail((1100, 1700))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=80)
    return buf.getvalue()


def page_art_images(slug, limit=24):
    """The showrunner's uploaded page art, as (label, mime, bytes), lowest page first."""
    out = []
    for n in range(1, 400):
        rel = projects.page_art(slug, n)
        if not rel:
            continue
        path = projects.project_dir(slug) / rel
        out.append((f"page {n} art (no lettering)", "image/jpeg", _review_size(path.read_bytes())))
        if len(out) >= limit:
            break
    return out


def lettered_images(slug, limit=24):
    """The lettered renders - the words composited over the art - as (label, mime, bytes).
    Prefers the model tag with the most lettered pages (sunburst breaks ties)."""
    base = projects.campaign_dir(slug) / "renders"
    tags = sorted((d.name for d in base.iterdir() if (d / "lettered").is_dir()),
                  key=lambda tag: (-len(list((base / tag / "lettered").glob("p*.png"))), tag != "sunburst")) \
        if base.is_dir() else []
    if not tags:
        return []
    out = []
    for f in sorted((base / tags[0] / "lettered").glob("p*.png"))[:limit]:
        out.append((f"page {int(f.stem[1:])} lettered ({tags[0]})", "image/jpeg", _review_size(f.read_bytes())))
    return out


class Stopped(Exception):
    pass


EXPERIMENT_KEYS = ("model", "thinking_budget", "max_tokens", "temperature", "timeout")


def experiment_config(override):
    """A campaign's own setting for one role: a model name, or {model, thinking_budget, max_tokens,
    temperature, timeout}. Anything else is ignored, so an experiment cannot reach a key or a host."""
    if isinstance(override, str):
        return {"model": override}
    return {k: override[k] for k in EXPERIMENT_KEYS if k in override and override[k] is not None}


class Agent:
    def __init__(self, role, version, emit, should_stop=lambda: False):
        self.role = role
        self.cfg = role.config(version.slug)
        self.version = version  # projects.Version — where this run's output goes
        self.slug = version.slug
        override = (review.settings(self.slug).get("models") or {}).get(role.id)   # a campaign's own models, for an experiment
        if override:
            self.cfg = dataclasses.replace(self.cfg, **experiment_config(override))
        self.emit = emit  # emit(type, **data) -> shows up in the UI
        self.should_stop = should_stop
        self.written = set()
        self.tools = tools_for(role, self.cfg, emit)
        self.log = CallLogger(version, role.id, emit)

    # ---- prompt building -------------------------------------------------

    def system_prompt(self, guides, use_tools, only=None):
        r = self.role
        parts = [
            f"You are the {r.title} in a graphic novel writers' room.",
            r.mission,
            "# Your guides",
            *[f"## {label}\n\n{text}" for label, text in guides],
        ]
        if use_tools and self.role.minimal:
            parts.append(
                "# How to work\n"
                f"Everything you may read is in the message. Write {r.outputs[0]} in full with "
                "write_artifact, then call finish with a one-line note."
            )
        elif use_tools:
            parts.append(
                "# How to work\n"
                "The room shares a folder of markdown files. Use list_artifacts and read_artifact "
                "to check colleagues' work when you need it. "
                + f"Your deliverables: {', '.join(r.outputs)}. Write each one in full with "
                "write_artifact (it overwrites). When they are done, call finish with a short "
                "handoff note for the rest of the room: decisions made, open questions."
            )
            if self.cfg.can_generate_images:
                parts.append(
                    "You can create images with generate_image. Use it for the visuals your role "
                    "is responsible for, write complete prompts (character looks and palette "
                    "verbatim from the room's files), and embed the returned paths in your deliverable."
                )
        else:
            parts.append(
                "# How to work\n"
                f"Reply with the complete markdown content of {only or r.outputs[0]} and nothing else."
            )
        return "\n\n".join(parts)

    def task_message(self, note, images):
        r = self.role
        text = [f"Project: {self.slug}"]

        if getattr(r, "reader", False):       # the audience: who they are, then the pages and nothing else
            who = readers.profile(self.slug)
            if who:
                text += [f"# rules/{readers.READER} (who reads this book)", who]
        brief = readers.briefing(self.slug, getattr(r, "briefing", None))
        if brief:
            text += [f"# rules/{r.briefing}", brief]
        for name in r.reads:
            content = projects.read_artifact(self.slug, name)
            if content and getattr(r, "reader", False):
                content = readers.pages_only(content)
            if content:
                text += [f"# {name} (from the room)", content]
            elif name != projects.DRAFT:      # a book with no draft has nothing to say about it
                text.append(f"# {name}\n(not written yet — work from what you have)")

        existing = [] if r.minimal else [(n, projects.read_artifact(self.slug, n)) for n in r.outputs]
        existing = [(n, c) for n, c in existing if c and c.strip()]
        if existing:
            text.append("# The files you write, as they stand — revise rather than start over")
            text += [f"## {n}\n{c}" for n, c in existing]

        if note:
            text += ["# Note from the showrunner — address this first", note]

        if r.page_art and self.cfg.send_images:
            images = list(images) + page_art_images(self.slug)
        if getattr(r, "lettered_art", False) and self.cfg.send_images:
            images = list(images) + lettered_images(self.slug)
        if images:
            text.append("# Reference images attached: " + ", ".join(l for l, _, _ in images))

        content = [{"type": "text", "text": "\n\n".join(text)}]
        for _, mime, data in images:
            url = f"data:{mime};base64,{base64.b64encode(data).decode()}"
            content.append({"type": "image_url", "image_url": {"url": url}})
        return {"role": "user", "content": content}

    # ---- tools -----------------------------------------------------------

    def run_tool(self, name, args):
        if name not in {t["function"]["name"] for t in self.tools}:
            return f"Tool {name!r} is not available to you."
        if name == "list_artifacts":
            return json.dumps([a["name"] for a in projects.list_artifacts(self.slug)
                               if self.may_read(a["name"])])
        if name == "read_artifact":
            target = args.get("name", "")
            if target.startswith("audition-") and not self.may_read(target):
                return "That is the other writer's audition. It is blind: write your own pages."
            if target in PRIVATE and not self.may_read(target):
                return (f"{target} is not yours to read. What the room knows about the material "
                        "is in characters.md, world.md and story.md.")
            if target.startswith(REF_PREFIX):
                return ("The showrunner's material is intake's to read. What it says is in "
                        "characters.md, world.md and story.md.")
            try:
                content = projects.read_artifact(self.slug, target)
            except ValueError as e:
                return str(e)
            return content if content is not None else f"No file named {args.get('name')!r}."
        if name == "search":
            scope = args.get("scope")
            if scope == "project":
                scope = f"project:{self.slug}"
            try:
                hits = search.search(args.get("query", ""), limit=int(args.get("limit") or 6),
                                     scope=scope or None, kind=args.get("kind") or None)
            except Exception as e:      # the index is optional: say so, do not fail the turn
                return f"Search is unavailable ({type(e).__name__}). Use list_artifacts and read_artifact."
            self.emit("tool", name="search", args={"query": args.get("query", "")[:80], "hits": len(hits)})
            return search.as_text(hits)
        if name == "provoke":
            sparks = random_entry(story_targets(self.slug), int(args.get("cards") or 3))
            if not sparks:
                return "The deck is empty (skills/comic/shared_deck.txt)."
            self.emit("random_entry", **sparks)
            out = ["Cards:"] + [f"- {c}" for c in sparks["cards"]]
            if sparks["word"]:
                out.append(f"Unrelated word: {sparks['word']}")
            if sparks["target"]:
                out.append(f"Target: {sparks['target']}")
            out.append("None of this is canon. Use what strengthens the page and say what you used.")
            return "\n".join(out)
        if name == "write_artifact":
            target = args.get("name", "")
            if target not in self.role.outputs:
                return f"Refused: you may only write {', '.join(self.role.outputs)}."
            return self.save(target, args.get("content", ""))
        if name == "generate_image" and self.cfg.can_generate_images:
            prompt = args.get("prompt", "")
            if not prompt:
                return "A prompt is required."
            self.emit("image_start", name=args.get("name"), prompt=prompt, model=self.cfg.image_model)
            try:
                data = llm.generate_image(self.cfg, prompt, args.get("size"), log=self.log)
            except llm.LLMError as e:
                self.emit("warn", text=f"Image generation failed: {e}")
                return f"Image generation failed: {e}"
            path = self.save_image(args.get("name") or "image", data)
            return f"Saved {path}. Embed it as ![caption]({path})."
        return f"Unknown tool {name!r}."

    def may_read(self, name):
        """facts.md reaches only the roles listed as reading it (its reads): it is the
        Continuity Editor's checklist, not something to write from."""
        return name not in PRIVATE or name in self.role.reads + self.role.outputs

    def save(self, name, content):
        kept_pages = []
        if name == "layouts.md":
            st = review.settings(self.slug)
            if not st.get("scope"):        # a proof pass holds one page on purpose
                content, kept_pages = thumbnails.keep_dropped_pages(
                    projects.read_artifact(self.slug, name) or "", content, st.get("pages"))
        content, restored = review.enforce_locks(self.slug, name, content)
        content, kept_rules = rules.enforce_rules(self.slug, name, content)
        self.version.write(name, content)
        self.written.add(name)
        self.emit("artifact", name=name)
        result = f"Saved {name}."
        if kept_rules:
            result += " The showrunner's standing rules were put back at the end; they are theirs, not yours."
        if restored:
            pages = ", ".join(map(str, restored))
            result += f" Page(s) {pages} are locked by the showrunner; your changes to them were discarded."
            self.emit("warn", text=f"{name}: kept locked page(s) {pages}")
        if kept_pages:
            pages = ", ".join(map(str, kept_pages))
            result += (f" Your file had no layout block for page(s) {pages}; their previous blocks were kept. "
                       "Write every page in full; never summarize a page as retained or unchanged.")
            self.emit("warn", text=f"layouts.md: kept page(s) {pages} the rewrite dropped")
        if name == "layouts.md":
            result += self.render_thumbnails(content)
        return result

    def render_thumbnails(self, content):
        """Every save of layouts.md redraws thumbnails.md; problems go back to the Layout Agent."""
        md, specs, feedback = thumbnails.render_layouts(
            content, projects.read_artifact(self.slug, "thumbnails.md"))
        if not specs and not feedback:
            return " No ```layout blocks found, so no thumbnails were drawn."
        md, _ = review.enforce_locks(self.slug, "thumbnails.md", md)
        kept = {n for n, l in review.locks(self.slug).items() if l.get("kind") == review.KEPT}
        feedback = [f for f in feedback if page_of(f) not in kept]   # nothing to fix on a kept page
        self.version.write("thumbnails.md", md)
        self.emit("artifact", name="thumbnails.md")
        self.emit("thumbnails", pages=len(specs), issues=len(feedback))
        if not feedback:
            return f" Drew {len(specs)} pages into thumbnails.md with no layout issues."
        return (f" Drew {len(specs)} pages into thumbnails.md. Fix what you can and save again; "
                "flag copy-length problems for the Letterer in your handoff note:\n- "
                + "\n- ".join(feedback))

    def save_image(self, label, data):
        path = self.version.save_image(self.role.id, label, data)
        self.emit("image", path=path)
        return path

    def keep_reply_images(self, reply):
        """Some chat models return images with their text; always keep them."""
        try:
            found = llm.images_in_message(reply)
        except Exception as e:
            self.emit("warn", text=f"Couldn't save an image from the reply: {e}")
            return
        for data in found:
            self.save_image("reply", data)

    # ---- the loop --------------------------------------------------------

    def run(self, note=None):
        guides, images = gather_context(self.role, lambda m: self.emit("warn", text=m))
        if not self.cfg.send_images:
            images = []
        else:
            images += keypages.images(self.slug)     # the book's locked look
        self.emit("context", minimal=self.role.minimal, guides=[g for g, _ in guides],
                  images=[i for i, _, _ in images], model=self.cfg.model, temperature=self.cfg.temperature,
                  image_model=self.cfg.image_model if self.cfg.can_generate_images else None)
        if self.cfg.generate_images and not self.cfg.image_model:
            self.emit("warn", text="generate_images is on but no image_model is set (the agent's settings or the world's art model).")

        task = self.task_message(note, images)
        if not self.tools:      # "tools": [] in its settings — for models that write tool calls as text
            return self.run_without_tools(guides, task)
        messages = [{"role": "system", "content": self.system_prompt(guides, True)}, task]

        nudged = asked_for_rest = False
        for step in range(1, self.cfg.max_steps + 1):
            if self.should_stop():
                raise Stopped()
            self.emit("thinking", step=step)
            try:
                reply = llm.chat(self.cfg, messages, tools=self.tools, log=self.log)
            except llm.LLMError as e:
                if e.status == 400 and step == 1:
                    self.emit("warn", text=f"Endpoint rejected tool calling; retrying as plain chat. ({e})")
                    return self.run_without_tools(guides, task)
                raise

            self.keep_reply_images(reply)
            text = llm.text_of(reply)
            calls = repair_calls(reply.get("tool_calls") or [],
                                 lambda msg: self.emit("warn", text=msg))
            # send back only what every server accepts
            kept = {"role": "assistant", "content": text or None}
            if calls:
                kept["tool_calls"] = calls
            messages.append(kept)
            if text:
                self.emit("message", text=text)

            if not calls:
                if not self.written and not nudged:     # it talked about the work instead of doing it
                    nudged = True
                    self.emit("warn", text="No tool call and nothing written — asking once for the deliverable.")
                    messages.append({"role": "user", "content":
                                     f"You have not written {self.role.outputs[0]} yet. Do not describe what you will do "
                                     "and do not write a tool call as text: call write_artifact now, with the complete "
                                     "file as its content, then call finish."})
                    continue
                missing = [n for n in self.role.outputs if n not in self.written]
                if missing and not asked_for_rest and len(self.role.outputs) > 1:
                    asked_for_rest = True       # it stopped with files unwritten: ask once for the rest
                    self.emit("warn", text=f"Stopped without writing {', '.join(missing)} — asking once for them.")
                    messages.append({"role": "user", "content":
                                     f"You have not written {', '.join(missing)}. Write each of them now with "
                                     "write_artifact, then call finish."})
                    continue
                return self.wrap_up(text)

            finished = None
            for call in calls:
                fn = call["function"]["name"]
                try:
                    args = json.loads(call["function"].get("arguments") or "{}")
                except json.JSONDecodeError:
                    args = {}
                self.emit("tool", name=fn, args={k: (v if k != "content" else f"{len(v)} chars")
                                                  for k, v in args.items()})
                if fn == "finish":
                    finished = args.get("note", "")
                    result = "Thanks."
                else:
                    result = self.run_tool(fn, args)
                messages.append({"role": "tool", "tool_call_id": call["id"], "content": result})

            missing = [n for n in self.role.outputs if n not in self.written]
            if finished is not None and missing and not asked_for_rest and len(self.role.outputs) > 1:
                asked_for_rest = True       # it finished with files unwritten: ask once for the rest
                self.emit("warn", text=f"Finished without writing {', '.join(missing)} — asking once for them.")
                messages.append({"role": "user", "content":
                                 f"You called finish, but you have not written {', '.join(missing)}. Write each "
                                 "of them now with write_artifact, then call finish again."})
                continue
            if finished is not None:
                return self.wrap_up(finished)

        self.emit("warn", text=f"Stopped after {self.cfg.max_steps} steps.")
        return self.wrap_up("(ran out of steps)")

    CONTINUATIONS = 6      # a reply cut at max_tokens is asked to go on, up to this many times

    def run_without_tools(self, guides, task):
        """One reply is the deliverable. A reply cut off at the output limit (a long book's script
        or layouts) is asked to carry on from the exact point it stopped, and the parts are joined,
        so a 150-page book is not delivered as 150 pages of a 176-page plan."""
        messages = [{"role": "system", "content": self.system_prompt(guides, False)}, task]
        reply = llm.chat(self.cfg, messages, log=self.log)
        self.keep_reply_images(reply)
        text = llm.text_of(reply)
        for n in range(self.CONTINUATIONS):
            if reply.get("finish_reason") != "length" or not text.strip():
                break
            if self.should_stop():
                raise Stopped()
            self.emit("warn", text=f"The reply hit the output limit; asking it to go on ({n + 1}).")
            messages += [{"role": "assistant", "content": text},
                         {"role": "user", "content": "Your reply was cut off by the output limit. Continue exactly "
                          "where it stopped - mid-word or mid-line if that is where it ended. Do not repeat anything "
                          "already written and do not add any preamble: your next words are joined straight onto it."}]
            reply = llm.chat(self.cfg, messages, log=self.log)
            more = llm.text_of(reply)
            if not more.strip():
                break
            text += more
            messages = messages[:-2]
        return self.wrap_up(text)

    def wrap_up(self, text):
        """If the model answered in prose without saving, keep the prose as the deliverable."""
        primary = self.role.outputs[0]
        if not self.written and text.strip():
            self.save(primary, text)
            text = f"Delivered {primary}."
        self.version.append_log(self.role.title, text or "(no note)")
        return text
