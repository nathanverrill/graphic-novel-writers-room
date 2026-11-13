"""bible/characters/<name>.md, places/ and props/ are made from intake's characters.md and
world.md (app/bible.py), with each character's lock beside it, and remade when either changes."""
import pytest

from app import bible, config, projects

CHARS = """# Book — Characters

## What the Showrunner Wants From These People

Warm people.

## Characters

### Gopal “Guddu” Godara

**Look:** tall.

### Alpha Dynamics Founder and CEO

**Look:** a suit.

## Open

- nothing
"""
WORLD = """# Book — World

## Geography and Major Locations

### The Market

Loud.

## Key props

### The Ledger

Red.
"""


@pytest.fixture()
def world(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "WORLDS_DIR", tmp_path)
    monkeypatch.setattr(projects, "WORLDS_DIR", tmp_path)
    slug = projects.create_project("Book", "")
    return slug, tmp_path / slug / "bible"


def test_made_from_intakes_files(world):
    slug, b = world
    projects.write_artifact(slug, "characters.md", CHARS, desk=projects.PRE)
    projects.write_artifact(slug, "world.md", WORLD, desk=projects.PRE)
    assert sorted(p.name for p in (b / "characters").iterdir()) == ["alpha_dynamics_founder_and_ceo.md", "gopal_guddu_godara.md"]
    text = (b / "characters" / "gopal_guddu_godara.md").read_text()
    assert "# Gopal “Guddu” Godara" in text and "**Look:** tall." in text and "Alpha" not in text
    assert (b / "places" / "the_market.md").read_text().endswith("Loud.\n")
    assert (b / "props" / "the_ledger.md").exists()
    assert projects.read_artifact(slug, "characters.md", desk=projects.PRE) == CHARS, "intake's file is untouched"


def test_remade_when_the_file_changes(world):
    slug, b = world
    projects.write_artifact(slug, "characters.md", CHARS, desk=projects.PRE)
    projects.write_artifact(slug, "characters.md", CHARS.replace("### Alpha Dynamics Founder and CEO", "### Moti"), desk=projects.PRE)
    assert sorted(p.stem for p in (b / "characters").glob("*.md")) == ["gopal_guddu_godara", "moti"]
    projects.write_artifact(slug, "characters.md", CHARS, desk=projects.PROD)
    assert (b / "characters" / "moti.md").exists(), "the comic desk's copy is not the bible"


def test_lock_beside_the_character(world):
    slug, b = world
    lock = projects.campaign_dir(slug) / "style" / "locks" / "guddu-godara-sunburst"
    lock.mkdir(parents=True)
    (lock / "lock.png").write_bytes(b"\x89PNG")
    projects.write_artifact(slug, "characters.md", CHARS, desk=projects.PRE)
    assert (b / "characters" / "gopal_guddu_godara_lock.png").read_bytes() == b"\x89PNG"
    got = {i["name"]: i["lock"] for i in bible.listing(slug)["characters"]}
    assert got["Gopal “Guddu” Godara"] == "characters/gopal_guddu_godara_lock.png"
    assert got["Alpha Dynamics Founder and CEO"] is None


def test_each_world_keeps_its_own_usage(world, tmp_path, monkeypatch):
    from app import usage
    slug, _ = world
    monkeypatch.setattr(usage, "LOGS_DIR", tmp_path / "logs")
    monkeypatch.setattr(usage, "LEDGER", tmp_path / "logs" / "usage.jsonl")
    usage.ledger(slug, "renderer", "page", "m", cost=0.04)
    usage.ledger("not-a-world", "renderer", "page", "m", cost=1.0)
    assert len(usage.read_ledger(slug)) == 1 and (tmp_path / slug / "usage.jsonl").is_file()
    assert len(usage.read_ledger()) == 2, "the instance's ledger has every line"
    assert not (tmp_path / "not-a-world").exists()
