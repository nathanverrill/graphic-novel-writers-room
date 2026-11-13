# store.py: one storage interface, two backends. With BUCKET set, state lives in that bucket
# through the S3 API (boto3 alone, nothing store-specific), so any S3-compatible store works,
# swapped by config: SeaweedFS (compose.infra.yml, the default in tools/compose.yml) or MinIO locally,
# AWS S3, Cloudflare R2, or Google Cloud Storage through its S3 endpoint. Where the bucket is
# and how to sign in is the deployment's business, set by env:
#   BUCKET          the bucket name (unset = local mode, below)
#   S3_ENDPOINT     the S3 URL; unset = AWS
#   S3_REGION       default us-east-1 (some stores want "auto")
#   AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY   the standard boto3 credentials (or any
#                   other way boto3 finds credentials)
# With BUCKET unset, state is plain files under DATA_DIR (default ./data) and boto3 isn't
# needed: local mode.
#
# The surface is small: bucket(name=None).blob(key) with exists / download_as_text /
# download_as_bytes / upload_from_string(data, content_type) / delete, .metadata (a dict
# set before an upload, read after) and .content_type; and bucket().list_blobs(prefix).
#
# One copy for all the sprint tools: each image copies it (tools/<tool>/Dockerfile).
import json
import os
from pathlib import Path

BUCKET = os.getenv("BUCKET", "")


# ---- local mode: files under DATA_DIR ------------------------------------------------------

class _LocalBlob:
    def __init__(self, root, name):
        self.name = name
        self._p = root / name
        self._m = root / (name + ".meta.json")
        self.metadata = None
        self.content_type = None
        if self._m.exists():
            try:
                side = json.loads(self._m.read_text())
                self.metadata = side.get("metadata")
                self.content_type = side.get("content_type")
            except Exception:
                pass

    def exists(self):
        return self._p.exists()

    def download_as_text(self):
        return self._p.read_text()

    def download_as_bytes(self):
        return self._p.read_bytes()

    def upload_from_string(self, data, content_type=None):
        self._p.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(data, str):
            self._p.write_text(data)
        else:
            self._p.write_bytes(data)
        if self.metadata is not None or content_type:
            self._m.write_text(json.dumps({"metadata": self.metadata, "content_type": content_type}))

    def delete(self):
        self._p.unlink(missing_ok=True)
        self._m.unlink(missing_ok=True)


class _LocalBucket:
    def __init__(self, root):
        self.root = Path(root)

    def blob(self, name):
        return _LocalBlob(self.root, name)

    def list_blobs(self, prefix=""):
        if not self.root.exists():
            return []
        return [
            _LocalBlob(self.root, p.relative_to(self.root).as_posix())
            for p in sorted(self.root.rglob("*"))
            if p.is_file() and not p.name.endswith(".meta.json")
            and p.relative_to(self.root).as_posix().startswith(prefix)
        ]


# ---- bucket mode: any S3-compatible store ----------------------------------------------------

_client = None


def _s3():
    global _client
    if _client is None:
        import boto3
        _client = boto3.client("s3", endpoint_url=os.getenv("S3_ENDPOINT") or None,
                               region_name=os.getenv("S3_REGION", "us-east-1"))
    return _client


def _ensure(name):
    """Make the bucket on first use if the store doesn't have it yet."""
    try:
        _s3().head_bucket(Bucket=name)
    except Exception:
        try:
            _s3().create_bucket(Bucket=name)
        except Exception:      # made by someone else meanwhile, or not ours to make: calls will say
            pass


class _S3Blob:
    def __init__(self, bucket, name):
        self.bucket = bucket
        self.name = name
        self._meta = None
        self._ctype = None
        self._loaded = False         # S3 lists don't carry metadata: fetched on first read

    def _load(self):
        if not self._loaded:
            self._loaded = True
            try:
                h = _s3().head_object(Bucket=self.bucket, Key=self.name)
                self._meta = self._meta if self._meta is not None else (h.get("Metadata") or None)
                self._ctype = self._ctype or h.get("ContentType")
            except Exception:
                pass

    @property
    def metadata(self):
        if self._meta is None:
            self._load()
        return self._meta

    @metadata.setter
    def metadata(self, value):
        self._meta = value

    @property
    def content_type(self):
        if self._ctype is None:
            self._load()
        return self._ctype

    def exists(self):
        try:
            _s3().head_object(Bucket=self.bucket, Key=self.name)
            return True
        except Exception:
            return False

    def download_as_bytes(self):
        return _s3().get_object(Bucket=self.bucket, Key=self.name)["Body"].read()

    def download_as_text(self):
        return self.download_as_bytes().decode("utf-8")

    def upload_from_string(self, data, content_type=None):
        body = data.encode("utf-8") if isinstance(data, str) else data
        extra = {}
        if self._meta:
            extra["Metadata"] = {str(k): str(v) for k, v in self._meta.items()}
        if content_type:
            extra["ContentType"] = content_type
        _s3().put_object(Bucket=self.bucket, Key=self.name, Body=body, **extra)
        self._ctype = content_type
        self._loaded = True

    def delete(self):
        _s3().delete_object(Bucket=self.bucket, Key=self.name)


class _S3Bucket:
    def __init__(self, name):
        self.name = name
        _ensure(name)

    def blob(self, name):
        return _S3Blob(self.name, name)

    def list_blobs(self, prefix=""):
        out = []
        for page in _s3().get_paginator("list_objects_v2").paginate(Bucket=self.name, Prefix=prefix):
            out += [_S3Blob(self.name, o["Key"]) for o in page.get("Contents", [])]
        return out


_buckets = {}


def bucket(name=None):
    """The tool's own bucket, or another one by name (BUCKET mode only)."""
    name = name or BUCKET
    if name not in _buckets:
        _buckets[name] = _S3Bucket(name) if name else _LocalBucket(os.getenv("DATA_DIR", "data"))
    return _buckets[name]
