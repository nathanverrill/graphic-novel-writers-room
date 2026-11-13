"""Keeps a tool's folder in an S3 bucket, for the tools that work on plain files (Sheets, Art).

boto3 alone, so any S3-compatible store works, chosen by config like tools/store.py:
BUCKET (unset = off: the folder is all there is), S3_ENDPOINT, S3_REGION, and the standard
boto3 credentials (AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY).

    start(folder)  make the bucket if needed, pull every object the folder is missing, push
                   what the bucket lacks, then push changes every SYNC_SECONDS in the background
    stop()         one last push (call it on SIGTERM)

The bucket is the source of truth; the folder is a working copy a fresh container gets back.
"""
import os
import threading
import time
from pathlib import Path

BUCKET = os.getenv("BUCKET", "")
SYNC_SECONDS = float(os.getenv("SYNC_SECONDS") or 5)
_state = {"thread": None, "stop": threading.Event(), "seen": {}, "root": None, "lock": threading.Lock()}


def _s3():
    import boto3
    return boto3.client("s3", endpoint_url=os.getenv("S3_ENDPOINT") or None,
                        region_name=os.getenv("S3_REGION", "us-east-1"))


def _local(root):
    out = {}
    for p in root.rglob("*"):
        if p.is_file() and not p.name.endswith((".part", ".tmp")):
            st = p.stat()
            out[p.relative_to(root).as_posix()] = (p, (st.st_mtime_ns, st.st_size))
    return out


def _remote(s3):
    out = {}
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=BUCKET):
        for o in page.get("Contents", []):
            out[o["Key"]] = o
    return out


def push(s3=None, prune=True):
    s3, root, seen = s3 or _s3(), _state["root"], _state["seen"]
    up = gone = 0
    with _state["lock"]:
        files = _local(root)
        for key, (path, sig) in files.items():
            if seen.get(key) == sig:
                continue
            try:
                s3.upload_file(str(path), BUCKET, key)
            except FileNotFoundError:
                continue
            seen[key] = sig
            up += 1
        if prune:
            for key in [k for k in seen if k not in files]:
                s3.delete_object(Bucket=BUCKET, Key=key)
                del seen[key]
                gone += 1
    return up, gone


def start(folder, wait=90):
    """Off without BUCKET. Otherwise the folder is filled from the bucket and kept in it."""
    if not BUCKET:
        return False
    root = Path(folder).resolve()
    root.mkdir(parents=True, exist_ok=True)
    _state["root"] = root
    s3, end = _s3(), time.time() + wait
    while True:                          # the store may still be starting
        try:
            try:
                s3.head_bucket(Bucket=BUCKET)
            except s3.exceptions.ClientError:
                s3.create_bucket(Bucket=BUCKET)
            break
        except Exception:
            if time.time() > end:
                raise
            time.sleep(1)
    remote, pulled = _remote(s3), 0
    for key, obj in remote.items():
        path = (root / key).resolve()
        if root not in path.parents or path.exists():
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".part")
        s3.download_file(BUCKET, key, str(tmp))
        os.replace(tmp, path)
        stamp = obj["LastModified"].timestamp()
        os.utime(path, (stamp, stamp))
        pulled += 1
    for key, (path, sig) in _local(root).items():
        if key in remote and remote[key]["Size"] == sig[1]:
            _state["seen"][key] = sig            # already there
    pushed, _ = push(s3, prune=False)
    print(f"filesync: {root} <-> bucket {BUCKET}: pulled {pulled}, pushed {pushed}", flush=True)

    def loop():
        while not _state["stop"].wait(SYNC_SECONDS):
            try:
                push(s3)
            except Exception as e:      # noqa: BLE001 - the next pass retries
                print(f"filesync: push failed: {e}", flush=True)
    _state["thread"] = threading.Thread(target=loop, daemon=True, name="filesync")
    _state["thread"].start()
    return True


def stop():
    if _state["thread"]:
        _state["stop"].set()
        _state["thread"].join(timeout=SYNC_SECONDS + 5)
        print("filesync: final push uploaded %d, deleted %d" % push(), flush=True)
