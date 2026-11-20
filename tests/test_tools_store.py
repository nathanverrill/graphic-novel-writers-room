"""tools/store.py: the same behavior in local mode and against an S3 store.

The S3 half runs only when TOOLS_S3_TEST_ENDPOINT points at a disposable S3 store with a
bucket named tools-test (CI and a laptop can start SeaweedFS for it); otherwise it is skipped.
"""
import importlib
import os
import sys
import uuid
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))


def load(monkeypatch, **env):
    for k in ("BUCKET", "S3_ENDPOINT"):
        monkeypatch.delenv(k, raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    # boto3's default session keeps the first credentials it finds; an earlier test's fake keys
    # would otherwise reach this store
    import boto3
    monkeypatch.setattr(boto3, "DEFAULT_SESSION", None)
    import store
    return importlib.reload(store)


def exercise(store, prefix):
    b = store.bucket()
    blob = b.blob(f"{prefix}/a.json")
    assert not blob.exists()
    blob.upload_from_string('{"x": 1}', content_type="application/json")
    img = b.blob(f"{prefix}/img/1.png")
    img.metadata = {"title": "Cover", "prompt": "a lighthouse"}
    img.upload_from_string(b"\x89PNG", content_type="image/png")

    assert b.blob(f"{prefix}/a.json").exists()
    assert b.blob(f"{prefix}/a.json").download_as_text() == '{"x": 1}'
    got = b.blob(f"{prefix}/img/1.png")
    assert got.download_as_bytes() == b"\x89PNG"
    assert got.metadata == {"title": "Cover", "prompt": "a lighthouse"}
    assert got.content_type == "image/png"

    listed = {x.name: x for x in b.list_blobs(prefix=f"{prefix}/img/")}
    assert list(listed) == [f"{prefix}/img/1.png"]
    assert listed[f"{prefix}/img/1.png"].metadata["title"] == "Cover"

    b.blob(f"{prefix}/a.json").delete()
    assert not b.blob(f"{prefix}/a.json").exists()
    with pytest.raises(Exception):
        b.blob(f"{prefix}/missing").download_as_text()


def test_local(monkeypatch, tmp_path):
    exercise(load(monkeypatch, DATA_DIR=str(tmp_path)), "camp")


@pytest.mark.skipif(not os.environ.get("TOOLS_S3_TEST_ENDPOINT"), reason="no disposable S3 store")
def test_s3(monkeypatch):
    store = load(monkeypatch, BUCKET="tools-test", S3_ENDPOINT=os.environ["TOOLS_S3_TEST_ENDPOINT"],
                 AWS_ACCESS_KEY_ID=os.environ.get("TOOLS_S3_TEST_KEY", "tkey"),
                 AWS_SECRET_ACCESS_KEY=os.environ.get("TOOLS_S3_TEST_SECRET", "tsecret"))
    exercise(store, f"t-{uuid.uuid4().hex[:8]}")
    # another bucket by name (riff's copy into Easel's)
    assert store.bucket("tools-test") is store.bucket()
