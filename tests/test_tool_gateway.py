"""Sheets and the Art Department reach worlds only through the app (app/routes/gateway.py):
the canon comes from GET /api/worlds/<w>/canon, and images go out on the world's own key."""
import json
import os
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
seen = []


class Provider(BaseHTTPRequestHandler):
    """A stand-in for the world's endpoint: one tiny PNG per image call."""
    def log_message(self, *a):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        seen.append({"path": self.path, "auth": self.headers.get("Authorization"), "model": body.get("model")})
        if self.headers.get("Authorization") != "Bearer sk-world-key":
            self.send_response(401); self.end_headers(); return
        if self.path.endswith("/chat/completions"):
            out = json.dumps({"choices": [{"message": {"content": '["a", "b", "c"]'}}], "usage": {"cost": 0.001}}).encode()
            self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers()
            self.wfile.write(out)
            return
        png = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
        out = json.dumps({"data": [{"b64_json": png}], "usage": {"cost": 0.04}}).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers()
        self.wfile.write(out)


@pytest.fixture
def world(monkeypatch, tmp_path):
    from app import aiconfig, config, projects, usage
    worlds = tmp_path / "worlds"
    (worlds / "w" / "comic").mkdir(parents=True)
    (worlds / "w" / "bible").mkdir(parents=True)
    (worlds / "w" / "world.json").write_text("{}")
    (worlds / "w" / "bible" / "characters.md").write_text("# Characters\n\n## Ada\nTall, red coat.\n")
    (worlds / "w" / "comic" / "world.md").write_text("# World\n\n## Setting\n### Keel\nA mining town.\n")
    for mod in (config, projects):
        monkeypatch.setattr(mod, "WORLDS_DIR", worlds, raising=False)
    monkeypatch.setattr(aiconfig, "DB", tmp_path / "ai.sqlite")
    monkeypatch.setattr(usage, "LOGS_DIR", tmp_path / "logs", raising=False)
    monkeypatch.setenv("WRITERS_ROOM_SECRET", "test-secret")
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Provider)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setattr(aiconfig, "_probe", lambda base, key: {"data": {}})     # no test call when saving
    aiconfig.save("w", f"http://localhost:{srv.server_port}/v1", "sk-world-key")
    yield worlds
    srv.shutdown()


def test_canon_is_the_newest_copy(world):
    from app.main import app
    files = TestClient(app).get("/api/worlds/w/canon").json()["files"]
    assert files["characters.md"]["path"] == "w/bible/characters.md"
    assert files["world.md"]["path"] == "w/comic/world.md" and "Keel" in files["world.md"]["text"]
    assert "story.md" not in files


def test_images_go_out_on_the_worlds_key(world):
    from app.main import app
    seen.clear()
    r = TestClient(app).post("/api/worlds/w/ai/images", json={"model": "openai/gpt-image-2.5-sunburst", "prompt": "Ada"},
                             headers={"X-Title": "sheets"})
    assert r.status_code == 200 and r.json()["data"][0]["b64_json"]
    assert seen == [{"path": "/v1/images/generations", "auth": "Bearer sk-world-key", "model": "openai/gpt-image-2.5-sunburst"}]
    assert "sk-world-key" not in r.text


def test_no_key_says_so(world):
    from app import aiconfig
    from app.main import app
    aiconfig.clear_key("w")
    r = TestClient(app).post("/api/worlds/w/ai/images", json={"model": "m", "prompt": "p"})
    assert r.status_code == 409 and "AI Config" in r.json()["detail"]


def test_sheets_reads_and_draws_through_the_app(world, tmp_path):
    """The real sheets server, pointed at the app: it lists the world, reads its cast, and
    rolls a lock with the image made on the world's key. It never sees the key."""
    import uvicorn

    from app.main import app
    seen.clear()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning", lifespan="off"))
    threading.Thread(target=server.run, daemon=True).start()
    end = time.time() + 20
    while not server.started:
        assert time.time() < end, "the app didn't start"
        time.sleep(0.05)
    port = server.servers[0].sockets[0].getsockname()[1]
    env = {**os.environ, "ROOM_URL": f"http://127.0.0.1:{port}", "SHEETS_DIR": str(tmp_path / "chars"),
           "CANON_DIR": str(tmp_path / "canon"), "PORT": "0"}
    code = ("import sys, json; sys.path.insert(0, 'tools/sheets'); import server as s\n"
            "print(json.dumps({'worlds': s.campaigns(), 'cast': [c['name'] for c in s.subjects('w', use=True)['characters']],"
            " 'world': s.world()}))\n"
            "e = s.key(); print(json.dumps({'base': e.base}))\n")
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    first, second = [json.loads(line) for line in out.stdout.strip().splitlines()]
    assert first == {"worlds": ["w"], "cast": ["Ada"], "world": "w"}
    assert second["base"] == f"http://127.0.0.1:{port}/api/worlds/w/ai"
    draw = ("import sys; sys.path.insert(0, 'tools/sheets'); import sheets as core, pathlib\n"
            f"p = core.generate('openai/gpt-image-2.5-sunburst', 'Ada', None, pathlib.Path(r'{tmp_path}') / 'lock', core.api_key('w'))\n"
            "print(p.stat().st_size)\n")
    out = subprocess.run([sys.executable, "-c", draw], cwd=ROOT, env=env, capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    assert int(out.stdout) > 0 and seen[-1]["auth"] == "Bearer sk-world-key"
    server.should_exit = True


def test_sprint_tool_asks_through_the_app(world, tmp_path, monkeypatch):
    """Forge's AI ideas: the World button picks a world, and the call goes through the app on
    that world's key and its fast model."""
    import importlib
    import uvicorn

    from app.main import app
    seen.clear()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning", lifespan="off"))
    threading.Thread(target=server.run, daemon=True).start()
    end = time.time() + 20
    while not server.started:
        assert time.time() < end
        time.sleep(0.05)
    port = server.servers[0].sockets[0].getsockname()[1]
    monkeypatch.setenv("ROOM_URL", f"http://127.0.0.1:{port}")
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "forge"))
    monkeypatch.syspath_prepend(str(ROOT / "tools" / "forge"))
    monkeypatch.syspath_prepend(str(ROOT / "tools"))
    for m in ("room", "store", "app"):
        sys.modules.pop(m, None)
    forge = importlib.import_module("app")
    try:
        c = TestClient(forge.app)
        assert c.post("/api/suggest", json={"field": "why"}).json()["detail"].startswith("no world chosen")
        assert c.get("/api/config").json()["worlds"] == ["w"]
        assert c.post("/api/world", json={"world": "nope"}).status_code == 400
        assert c.post("/api/world", json={"world": "w"}).json() == {"ok": True, "world": "w"}
        assert c.post("/api/suggest", json={"field": "why", "answers": {}}).json() == {"ideas": ["a", "b", "c"]}
        assert seen[-1] == {"path": "/v1/chat/completions", "auth": "Bearer sk-world-key", "model": "openai/gpt-5.6-luna"}
    finally:
        for m in ("room", "store", "app"):
            sys.modules.pop(m, None)
        server.should_exit = True


def test_tools_hold_no_key():
    files = ["tools/sheets/sheets.py", "tools/sheets/server.py", "tools/art/server.py", "tools/compose.yml"]
    files += [str(p.relative_to(ROOT)) for p in (ROOT / "tools").glob("*/*") if p.suffix in (".py", ".html") or p.name == "Dockerfile"]
    for f in files:
        text = (ROOT / f).read_text()
        for bad in ("keys.json", "OPENROUTER_API_KEY", "SECRETS", "openrouter.ai", "sk-or-", "/api/key\""):
            assert bad not in text, f"{f}: {bad}"
