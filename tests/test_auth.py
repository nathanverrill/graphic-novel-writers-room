"""Roles (app/auth.py): viewers read, editors work, admins also open AI Config; the tools come
in with TOOLS_TOKEN; without AUTH everyone is an admin."""
import pytest

from app import auth

KC = {"x-auth-request-user": "sam", "x-auth-request-email": "sam@example.org"}


@pytest.fixture
def keycloak(monkeypatch):
    monkeypatch.setenv("AUTH", "keycloak")
    monkeypatch.setenv("TOOLS_TOKEN", "tools-secret")


def who(groups=None, **extra):
    h = {**KC, **extra}
    if groups is not None:
        h["x-auth-request-groups"] = groups
    return auth.person(h)


def test_without_auth_everyone_is_admin(monkeypatch):
    monkeypatch.delenv("AUTH", raising=False)
    assert auth.person({})["role"] == "admin"
    assert auth.allowed(auth.person({}), "PUT", "/api/projects/w/ai") is None


def test_roles_from_groups(keycloak):
    assert who()["role"] == "viewer"
    assert who("role:world-builder:editor")["role"] == "editor"
    assert who("role:offline_access,role:world-builder:admin,role:world-builder:viewer")["role"] == "admin"
    assert auth.person({}) is None


def test_what_each_role_may_do(keycloak):
    viewer, editor, admin = who(), who("role:world-builder:editor"), who("role:world-builder:admin")
    assert auth.allowed(None, "GET", "/worlds/w")[0] == 401
    assert auth.allowed(None, "GET", "/healthz") is None
    assert auth.allowed(viewer, "GET", "/worlds/w/comic") is None
    assert auth.allowed(viewer, "POST", "/api/projects/w/rounds")[0] == 403
    assert auth.allowed(editor, "POST", "/api/projects/w/rounds") is None
    for path in ("/worlds/w/ai", "/api/projects/w/ai", "/api/projects/w/ai/key", "/ai"):
        assert auth.allowed(editor, "GET", path)[0] == 403, path
        assert auth.allowed(admin, "PUT", path) is None, path
    assert auth.allowed(editor, "POST", "/api/worlds/w/ai/images") is None   # the tools' gateway: editors


def test_tools_token(keycloak):
    assert auth.person({"x-tools-token": "tools-secret"})["role"] == "editor"
    assert auth.person({"x-tools-token": "wrong"}) is None


def test_middleware(keycloak):
    from fastapi.testclient import TestClient

    from app.main import app
    c = TestClient(app)
    assert c.get("/api/me").status_code == 401
    assert c.get("/api/me", headers=KC).json()["role"] == "viewer"
    assert c.post("/api/projects", headers=KC, json={"title": "x"}).status_code == 403
    assert c.get("/api/projects/example/ai", headers={**KC, "x-auth-request-groups": "role:world-builder:editor"}).status_code == 403
