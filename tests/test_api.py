"""The app's main routes, in process, against a temp data folder and no provider.

The data folders are set by env before the app is imported (app/config.py), so nothing
here reads or writes the real data/ folder.
"""
import os
import tempfile
from pathlib import Path

import pytest

TMP = Path(tempfile.mkdtemp(prefix="room-api-"))
for name in ("DATA_DIR", "WORLDS_DIR", "LOGS_DIR", "DEBUG_DIR", "STATE_DIR"):
    os.environ[name] = str(TMP / name.split("_")[0].lower())
    Path(os.environ[name]).mkdir(parents=True)
os.environ.pop("S3_ENDPOINT", None)
os.environ["OPENSEARCH_URL"] = "http://127.0.0.1:9"     # nothing there: search is optional

from fastapi.testclient import TestClient  # noqa: E402

from app import config  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(scope="module")
def client():
    assert config.WORLDS_DIR == TMP / "worlds"
    with TestClient(app) as c:        # runs the lifespan: startup log, migrations, search thread
        yield c


def test_healthz(client):
    r = client.get("/healthz")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] in ("ok", "degraded")
    assert any("OPENSEARCH_URL" in p or "opensearch" in p for p in body["problems"])


def test_pages_load(client):
    for path in ("/", "/agents", "/tools", "/letter", "/worlds/example", "/worlds/example/bible", "/worlds/example/comic", "/worlds/example/backstage", "/worlds/example/ai"):
        assert client.get(path).status_code == 200, path


def test_campaign_round_trip(client):
    assert client.get("/api/projects").json() == {"projects": ["example"]}   # an empty instance starts with one
    r = client.post("/api/projects", json={"title": "Smoke Test", "pitch": "A test book."})
    assert r.status_code == 200, r.text
    slug = r.json()["slug"]
    assert (TMP / "worlds" / slug).is_dir()
    assert client.post("/api/projects", json={"title": "Smoke Test", "pitch": "again"}).status_code == 409
    assert slug in client.get("/api/projects").json()["projects"]
    p = client.get(f"/api/projects/{slug}").json()
    assert p["slug"] == slug
    r = client.put(f"/api/projects/{slug}/artifacts/notes.md", json={"content": "# notes\nhello\n"})
    assert r.status_code == 200, r.text
    assert "hello" in client.get(f"/api/projects/{slug}/artifacts/notes.md").text


def test_unknown_project_is_404(client):
    assert client.get("/api/projects/no-such-book").status_code == 404


def test_tool_links_come_from_env(client, monkeypatch):
    monkeypatch.delenv("TOOL_URLS", raising=False)
    assert client.get("/api/tools").json() == {}
    monkeypatch.setenv("TOOL_URLS", "riff=https://riff.example,easel=https://easel.example")
    assert client.get("/api/tools").json() == {"riff": "https://riff.example", "easel": "https://easel.example"}
    assert "a.run.app" not in client.get("/tools").text


def test_one_status_and_the_old_doors(client):
    s = client.get("/api/worlds/example/status").json()
    assert s["slug"] == "example" and s["key"] == "missing" and set(s["spent"]) == {"total", "writing", "drawing", "other"}
    assert client.get("/api/worlds/nope/status").status_code == 404
    assert client.get("/worlds/nope").status_code == 404
    page = client.get("/worlds/example/comic").text
    assert 'window.WORLD = "example"' in page
    for old, new in (("/studio?b=example", "/worlds/example/comic"), ("/easy?p=example", "/worlds/example"),
                     ("/ai?p=example", "/worlds/example/ai"), ("/quick", "/worlds/"), ("/studio", "/")):
        r = client.get(old, follow_redirects=False)
        assert r.status_code == 307 and r.headers["location"].startswith(new), (old, r.headers.get("location"))
    assert [w["slug"] for w in client.get("/api/worlds").json()["worlds"]].count("example") == 1
