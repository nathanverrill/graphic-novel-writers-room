"""Each world's AI Config (app/aiconfig.py): the rules in docs/plans/world-builder.md.

No network: the key check is replaced. Run: python -m pytest tests/test_world_ai.py -q (named to sort after test_api.py, which sets its data folders before the app is imported)
"""
import sqlite3

import pytest

from app import aiconfig, config, llm


@pytest.fixture
def ai(tmp_path, monkeypatch):
    monkeypatch.setattr(aiconfig, "STATE_DIR", tmp_path)
    monkeypatch.setattr(aiconfig, "DB", tmp_path / "ai.sqlite")
    monkeypatch.setenv("WRITERS_ROOM_SECRET", "test-secret")
    probes = []

    def probe(base, key):
        probes.append((base, key))
        if key == "bad":
            raise aiconfig.AIConfigError("the endpoint didn't accept that key")
        return {"data": {"usage": 1.5, "limit": 10, "limit_remaining": 8.5}}

    monkeypatch.setattr(aiconfig, "_probe", probe)
    return probes


def test_defaults(ai):
    p = aiconfig.public("w")
    assert p["endpoint"] == aiconfig.DEFAULT_ENDPOINT and p["status"] == aiconfig.MISSING
    assert aiconfig.access("w") is None
    assert aiconfig.model("w", "art") == aiconfig.DEFAULT_MODELS["art"]


def test_key_is_tested_kept_locked_and_never_shown(ai):
    aiconfig.save("w", key="sk-or-secret-1234")
    assert ai == [(aiconfig.DEFAULT_ENDPOINT, "sk-or-secret-1234")], "tested before it is kept"
    p = aiconfig.public("w")
    assert p["status"] == aiconfig.OK and p["key_last4"] == "1234"
    assert "sk-or-secret-1234" not in repr(p)
    raw = sqlite3.connect(aiconfig.DB).execute("select key_enc from worlds").fetchone()[0]
    assert "secret" not in raw, "stored encrypted"
    a = aiconfig.access("w")
    assert a.key == "sk-or-secret-1234" and a.base == aiconfig.DEFAULT_ENDPOINT
    assert "sk-or" not in repr(a), "an Access never prints its key"


def test_a_refused_key_is_not_kept(ai):
    with pytest.raises(aiconfig.AIConfigError):
        aiconfig.save("w", key="bad")
    assert aiconfig.status("w") == aiconfig.MISSING


def test_changing_the_endpoint_clears_the_key(ai):
    aiconfig.save("w", key="sk-1")
    aiconfig.save("w", endpoint_url=aiconfig.DEFAULT_ENDPOINT)        # the same one: kept
    assert aiconfig.status("w") == aiconfig.OK
    aiconfig.save("w", endpoint_url="https://api.openai.com/v1")
    assert aiconfig.status("w") == aiconfig.MISSING and aiconfig.access("w") is None
    assert "cleared" in aiconfig.public("w")["status_note"]


def test_endpoint_must_be_https_unless_local(ai):
    with pytest.raises(aiconfig.AIConfigError):
        aiconfig.save("w", endpoint_url="http://evil.example.com/v1")
    aiconfig.save("w", endpoint_url="http://mock:8765/v1")
    assert aiconfig.endpoint("w") == "http://mock:8765/v1"


def test_worlds_are_separate(ai):
    aiconfig.save("a", key="sk-a")
    aiconfig.save("b", endpoint_url="https://api.openai.com/v1")
    assert aiconfig.access("a").key == "sk-a" and aiconfig.access("b") is None
    assert aiconfig.endpoint("a") != aiconfig.endpoint("b")


def test_a_refusal_marks_the_key_invalid(ai):
    aiconfig.save("w", key="sk-1")
    aiconfig.noticed(aiconfig.access("w"), 402)                      # out of credit: still the right key
    assert aiconfig.status("w") == aiconfig.OK
    aiconfig.noticed(aiconfig.access("w"), 401)
    assert aiconfig.status("w") == aiconfig.INVALID and aiconfig.access("w") is None


def test_no_secret_no_saving(ai, monkeypatch):
    monkeypatch.delenv("WRITERS_ROOM_SECRET")
    with pytest.raises(aiconfig.AIConfigError, match="WRITERS_ROOM_SECRET"):
        aiconfig.save("w", key="sk-1")


def test_models_per_tier(ai):
    aiconfig.save("w", models={"fast": "openai/gpt-5.6-luna-mini", "art": ""})
    assert aiconfig.model("w", "fast") == "openai/gpt-5.6-luna-mini"
    assert aiconfig.model("w", "art") == aiconfig.DEFAULT_MODELS["art"]
    with pytest.raises(aiconfig.AIConfigError):
        aiconfig.save("w", models={"loud": "x"})


def test_an_agent_gets_its_world(ai):
    aiconfig.save("w", key="sk-1", models={"thoughtful": "anthropic/claude-opus-5.5", "fast": "f/fast"})
    cfg = config.AgentConfig.load_dict({"tier": "fast"}).for_world("w")
    assert (cfg.base_url, cfg.api_key, cfg.model, cfg.world) == (aiconfig.DEFAULT_ENDPOINT, "sk-1", "f/fast", "w")
    own = config.AgentConfig.load_dict({"model": "own/model"}).for_world("w")
    assert own.model == "own/model", "an agent's own model wins over the tier default"
    old = config.AgentConfig.load_dict({"base_url": "https://elsewhere/v1", "api_key_env": "X"}).for_world("w")
    assert old.base_url == aiconfig.DEFAULT_ENDPOINT, "an old agent.json host is ignored"
    with pytest.raises(ValueError):
        config.AgentConfig.load_dict({"api_key": "sk-in-a-file"})


def test_no_key_no_call(ai):
    cfg = config.AgentConfig.load_dict({}).for_world("w")
    with pytest.raises(llm.LLMError, match="AI Config"):
        llm.chat(cfg, [{"role": "user", "content": "hi"}])


def test_balance(ai):
    aiconfig.save("w", key="sk-1")
    assert aiconfig.balance("w") == {"used": 1.5, "limit": 10, "remaining": 8.5}
    aiconfig.save("x", endpoint_url="https://api.openai.com/v1")
    assert aiconfig.balance("x") is None
