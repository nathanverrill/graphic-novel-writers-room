"""Every setting the code reads is in config.SETTINGS and in .env.example, so neither goes stale."""
import re
from pathlib import Path

from app import config

ROOT = Path(__file__).resolve().parent.parent
CALL = re.compile(r'(?:\benv|env_int|env_float|os\.getenv|os\.environ\.get)\(\s*["\']([A-Z][A-Z0-9_]+)["\']')
# set by the build or the deploy, not by a person editing .env
NOT_IN_EXAMPLE = {"GIT_SHA", "AGENTS_DIR", "SKILLS_DIR", "TEAMS_DIR", "DATA_DIR", "WORLDS_DIR", "LOGS_DIR", "DEBUG_DIR", "STATE_DIR", "SHEETS_URL", "ART_URL", "SHEETS_CHARACTERS", "RENDER_WORKERS", "FINAL_WORKERS", "LAYOUT_WORKERS", "REVIEW_WORKERS", "TRANSLATE_WORKERS"}


def used():
    names = set()
    for f in (ROOT / "app").glob("*.py"):
        names |= set(CALL.findall(f.read_text()))
    return names


def test_every_setting_is_listed():
    listed = {s[0] for s in config.SETTINGS}
    missing = used() - listed
    assert not missing, f"read in app/ but not in config.SETTINGS: {sorted(missing)}"


def test_example_env_lists_every_setting():
    example = (ROOT / ".env.example").read_text()
    names = set(re.findall(r"^#?\s*([A-Z][A-Z0-9_]+)=", example, re.M))
    missing = {s[0] for s in config.SETTINGS} - names - NOT_IN_EXAMPLE
    assert not missing, f"in config.SETTINGS but not in .env.example: {sorted(missing)}"


def test_report_masks_secrets(monkeypatch):
    monkeypatch.setenv("WRITERS_ROOM_SECRET", "a-real-secret")
    assert config.settings_report()["WRITERS_ROOM_SECRET"] == "set"


def test_localhost_in_container_is_flagged(monkeypatch):
    from app import health
    monkeypatch.setattr(health, "IN_CONTAINER", True)
    monkeypatch.setenv("OPENSEARCH_URL", "http://localhost:9200")
    assert any("OPENSEARCH_URL" in p for p in health.config_problems())


def test_key_from_file(monkeypatch, tmp_path):
    (tmp_path / "k").write_text("sk-from-file\n")
    monkeypatch.delenv("WRITERS_ROOM_SECRET", raising=False)
    monkeypatch.setenv("WRITERS_ROOM_SECRET_FILE", str(tmp_path / "k"))
    assert config.env("WRITERS_ROOM_SECRET") == "sk-from-file"
    monkeypatch.setenv("WRITERS_ROOM_SECRET", "sk-env")         # the variable itself wins
    assert config.env("WRITERS_ROOM_SECRET") == "sk-env"


if __name__ == "__main__":
    import pytest, sys
    sys.exit(pytest.main([__file__, "-q"]))
