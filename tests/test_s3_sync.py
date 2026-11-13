"""The work is kept in S3 through boto3 alone, any store chosen by config. Tested against moto's
S3 server on a local port: the same calls go to SeaweedFS, MinIO or AWS.

- the app (app/objectstore.py): worlds and the ledger go up; a fresh disk gets them back
- Sheets and Art (tools/filesync.py): the same for a tool's folder
- the sprint tools (tools/store.py): a bucket per tool, made on first use
"""
import importlib
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def s3_url():
    from moto.server import ThreadedMotoServer
    server = ThreadedMotoServer(ip_address="127.0.0.1", port=0)
    server.start()
    host, port = server.get_host_and_port()
    yield f"http://{host}:{port}"
    server.stop()


@pytest.fixture
def creds(monkeypatch, s3_url):
    for k, v in {"S3_ENDPOINT": s3_url, "S3_ACCESS_KEY": "k", "S3_SECRET_KEY": "s", "S3_REGION": "us-east-1",
                 "AWS_ACCESS_KEY_ID": "k", "AWS_SECRET_ACCESS_KEY": "s", "AWS_DEFAULT_REGION": "us-east-1"}.items():
        monkeypatch.setenv(k, v)
    return s3_url


def test_app_worlds_survive_a_fresh_disk(creds, monkeypatch, tmp_path):
    from app import objectstore
    monkeypatch.setenv("S3_BUCKET", "app-test")
    disk = tmp_path / "one"
    roots = {"worlds/": disk / "worlds", "logs/": disk / "logs"}
    monkeypatch.setattr(objectstore, "ROOTS", roots)
    (disk / "worlds" / "w" / "bible").mkdir(parents=True)
    (disk / "worlds" / "w" / "bible" / "story.md").write_text("Bob's words, as written.")
    (disk / "logs").mkdir()
    (disk / "logs" / "usage.jsonl").write_text('{"cost_usd": 0.1}\n')
    store = objectstore.Store()
    store.start()
    store.shutdown()
    keys = set(store.remote())
    assert {"worlds/w/bible/story.md", "logs/usage.jsonl"} <= keys

    fresh = tmp_path / "two"                                    # a new machine, an empty volume
    monkeypatch.setattr(objectstore, "ROOTS", {"worlds/": fresh / "worlds", "logs/": fresh / "logs"})
    again = objectstore.Store()
    again.start()
    assert (fresh / "worlds" / "w" / "bible" / "story.md").read_text() == "Bob's words, as written."
    (fresh / "worlds" / "w" / "bible" / "story.md").unlink()    # removed in the app: removed in the bucket
    again.shutdown()
    assert "worlds/w/bible/story.md" not in again.remote()


def load_tool_module(monkeypatch, name, **env):
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    monkeypatch.syspath_prepend(str(ROOT / "tools"))
    sys.modules.pop(name, None)
    return importlib.import_module(name)


def test_filesync_keeps_a_tool_folder(creds, monkeypatch, tmp_path):
    fs = load_tool_module(monkeypatch, "filesync", BUCKET="tool-sheets-test", SYNC_SECONDS="0.2")
    folder = tmp_path / "characters"
    (folder / "ada").mkdir(parents=True)
    (folder / "ada" / "lock.png").write_bytes(b"\x89PNG lock")
    assert fs.start(folder)                     # makes the bucket, pushes what it lacks
    (folder / "ada" / "description.txt").write_text("tall, red coat")
    fs.stop()
    fs = load_tool_module(monkeypatch, "filesync", BUCKET="tool-sheets-test")
    fresh = tmp_path / "fresh"
    fs.start(fresh)
    fs.stop()
    assert (fresh / "ada" / "lock.png").read_bytes() == b"\x89PNG lock"
    assert (fresh / "ada" / "description.txt").read_text() == "tall, red coat"


def test_filesync_off_without_a_bucket(monkeypatch, tmp_path):
    fs = load_tool_module(monkeypatch, "filesync", BUCKET="")
    assert fs.start(tmp_path) is False


def test_sprint_tool_bucket_is_made_on_first_use(creds, monkeypatch):
    store = load_tool_module(monkeypatch, "store", BUCKET="tool-forge-test")
    b = store.bucket()
    b.blob("roster/a.json").upload_from_string('{"name": "Ada"}', "application/json")
    assert store.bucket().blob("roster/a.json").download_as_text() == '{"name": "Ada"}'
    sys.modules.pop("store", None)
