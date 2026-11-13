# named to sort after test_api.py, which sets the data folders before anything imports app

"""Agents are files: agents/<name>.md, skills/<tool>/*.md, teams/<tool>.json (app/agents.py).

Every name a team lists exists, every skill it lists exists, every agent file parses and is
named for its file, and every phase names agents that exist."""
import json
import pathlib

from app import agents

ROOT = pathlib.Path(__file__).resolve().parent.parent


def test_every_agent_file_parses():
    roles = agents.load_roles()
    assert roles, "no agents"
    for r in roles:
        assert r.title and r.mission, r.id
        assert r.tags, f"{r.id}: no tags"
        r.config()                     # its settings are valid


def test_team_names_exist():
    names = {p.stem for p in (ROOT / "agents").glob("*.md")}
    for team_file in (ROOT / "teams").glob("*.json"):
        team = json.loads(team_file.read_text())
        for ref in team.get("shared") or []:
            assert (ROOT / "skills" / f"{ref}.md").is_file(), f"{team_file.name}: no skill {ref}"
        for agent, seq in team["agents"].items():
            assert agent in names, f"{team_file.name}: no agent {agent}"
            assert agent in seq, f"{team_file.name}: {agent} is not given its own file"
            for ref in seq:
                ok = (ROOT / "skills" / f"{ref}.md").is_file() if "/" in ref else ref in names
                assert ok, f"{team_file.name}: {agent} is given {ref}, which doesn't exist"
        for phase in team.get("phases") or []:
            for a in phase.get("agents") or []:
                assert a in names or a == "writer", f"{team_file.name}: phase {phase['id']} names {a}"


def test_settings_round_trip(tmp_path, monkeypatch):
    src = ROOT / "agents" / "director.md"
    copy = tmp_path / "director.md"
    copy.write_text(src.read_text())
    monkeypatch.setattr(agents, "AGENTS_DIR", tmp_path)
    r = agents.get_role("director")
    body = r.body()
    r.save_settings({"temperature": "0.3", "model": ""})
    r = agents.get_role("director")
    assert r.config().temperature == 0.3 and r.raw_config()["model"] is None
    assert r.body() == body, "saving settings never touches the agent's brief"
