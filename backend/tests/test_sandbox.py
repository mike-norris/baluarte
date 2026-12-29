"""Sandbox mode (roadmap M20.1, docs/SANDBOX.md): a setting and an unchangeable database mark
that must agree, persona sign-in only in the sandbox, and nothing leaving the deployment."""

import json

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session
from test_exceptions import client_as
from test_people import user

from baluarte import sandbox
from baluarte.api.v1.ready import optional_engine
from baluarte.auth.dependencies import database_engine
from baluarte.auth.roles import Role
from baluarte.db.models import AuditEvent
from baluarte.evidence.verify import Report, verify_json
from baluarte.jobs import queue
from baluarte.jobs.handlers import HANDLERS, SANDBOX_KINDS, for_sandbox
from baluarte.labels.write_token import TOKEN as LABEL_TOKEN
from baluarte.main import create_app
from baluarte.sandbox import SandboxRefused, manifest_mark
from baluarte.sandbox.personas import PERSONAS
from baluarte.timetracking import issue_plans

HEADERS = {"X-Baluarte-Sandbox": "1"}


@pytest.fixture
def sandbox_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BALUARTE_SANDBOX", "true")


def app_for(engine: Engine) -> TestClient:
    app = create_app()
    app.dependency_overrides[database_engine] = lambda: engine
    app.dependency_overrides[optional_engine] = lambda: engine
    return TestClient(app)


def marked(engine: Engine) -> Engine:
    with Session(engine) as db:
        sandbox.mark_sandbox(db)
        db.commit()
    return engine


def environment(engine: Engine) -> str:
    with Session(engine) as db:
        return sandbox.database_environment(db)


@pytest.mark.db
def test_a_database_is_live_until_marked_empty_and_then_never_changes(
    migrated_engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert environment(migrated_engine) == "live"
    # Live mode never marks a sandbox.
    with Session(migrated_engine) as db, pytest.raises(Exception, match="only a deployment"):
        sandbox.mark_sandbox(db)
    monkeypatch.setenv("BALUARTE_SANDBOX", "true")
    marked(migrated_engine)
    assert environment(migrated_engine) == "sandbox"
    marked(migrated_engine)  # again: nothing to do
    for statement in (
        "UPDATE deployment_environment SET environment = 'live'",
        "DELETE FROM deployment_environment",
        "TRUNCATE deployment_environment",
        "INSERT INTO deployment_environment (id, environment) VALUES (2, 'live')",
    ):
        with Session(migrated_engine) as db, pytest.raises(DBAPIError):
            db.execute(text(statement))
            db.flush()
    assert environment(migrated_engine) == "sandbox"


@pytest.mark.db
def test_a_database_with_data_refuses_to_become_the_sandbox(
    migrated_engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    user(migrated_engine, "someone")
    monkeypatch.setenv("BALUARTE_SANDBOX", "true")
    with Session(migrated_engine) as db, pytest.raises(DBAPIError, match="set once"):
        sandbox.mark_sandbox(db)
        db.flush()
    assert environment(migrated_engine) == "live"


@pytest.mark.db
def test_the_api_refuses_to_serve_when_setting_and_database_disagree(
    migrated_engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Sandbox mode on a live database: only the probes answer.
    monkeypatch.setenv("BALUARTE_SANDBOX", "true")
    api = app_for(migrated_engine)
    assert api.get("/api/v1/health").json()["environment"] == "sandbox"
    ready = api.get("/api/v1/ready")
    assert ready.status_code == 503 and ready.json()["checks"]["environment"] == "mismatch"
    refused = api.get("/api/v1/auth/sandbox")
    assert refused.status_code == 503
    assert refused.json()["detail"]["code"] == "environment_mismatch"
    # Anonymous requests are still told to sign in first.
    assert api.get("/api/v1/auth/me").status_code == 401

    # Live mode on a sandbox database: the same.
    marked(migrated_engine)
    monkeypatch.delenv("BALUARTE_SANDBOX")
    api = app_for(migrated_engine)
    assert api.get("/api/v1/health").json()["environment"] == "live"
    assert api.get("/api/v1/ready").json()["checks"]["environment"] == "mismatch"
    assert api.get("/api/v1/auth/sandbox").status_code == 503
    assert api.get("/api/v1/auth/login", follow_redirects=False).status_code == 503
    # A session is refused too.
    signed = client_as(migrated_engine, user(migrated_engine, "someone"), Role.ADMIN)
    signed.app.dependency_overrides[optional_engine] = lambda: migrated_engine  # type: ignore[attr-defined]
    assert signed.get("/api/v1/connections").status_code == 503


@pytest.mark.db
def test_personas_sign_in_only_in_the_sandbox(migrated_engine: Engine, sandbox_on: None) -> None:
    api = app_for(marked(migrated_engine))
    listed = api.get("/api/v1/auth/sandbox").json()
    assert listed["environment"] == "sandbox" and listed["banner"]
    assert {p["key"]: p["roles"] for p in listed["personas"]} == {
        "jordan": ["admin"],
        "alex": ["admin"],
        "morgan": ["manager"],
        "fran": ["finance"],
        "riley": ["finance"],
        "avery": ["auditor"],
        "sam": ["analyst"],
        "dana": ["analyst"],
        "omar": ["analyst"],
    }
    # A cross-site form cannot send the header; an unknown persona does not exist.
    refused = api.post("/api/v1/auth/sandbox/sign-in", json={"persona": "fran"})
    assert refused.status_code == 403
    unknown = api.post("/api/v1/auth/sandbox/sign-in", json={"persona": "eve"}, headers=HEADERS)
    assert unknown.status_code == 404

    signed = api.post("/api/v1/auth/sandbox/sign-in", json={"persona": "fran"}, headers=HEADERS)
    assert signed.status_code == 204
    me = api.get("/api/v1/auth/me").json()
    assert (me["display_name"], me["roles"], me["environment"]) == (
        "Fran Okafor",
        ["finance"],
        "sandbox",
    )
    assert "rates:read" in me["permissions"]
    # Switching persona ends the previous session.
    api.post("/api/v1/auth/sandbox/sign-in", json={"persona": "sam"}, headers=HEADERS)
    assert api.get("/api/v1/auth/me").json()["roles"] == ["analyst"]
    with Session(migrated_engine) as db:
        logins = db.scalars(select(AuditEvent).where(AuditEvent.action == "auth.login")).all()
    assert [e.details["sandbox_persona"] for e in logins] == ["fran", "sam"]
    assert len(PERSONAS) == 9


@pytest.mark.db
def test_identity_provider_sign_in_leads_to_the_personas(
    migrated_engine: Engine, sandbox_on: None
) -> None:
    api = app_for(marked(migrated_engine))
    for path in ("/api/v1/auth/login?return_to=%2F", "/api/v1/auth/callback?state=x&code=y"):
        response = api.get(path, follow_redirects=False)
        assert (response.status_code, response.headers["location"]) == (303, "/sign-in")


@pytest.mark.db
def test_persona_sign_in_does_not_exist_outside_the_sandbox(migrated_engine: Engine) -> None:
    api = app_for(migrated_engine)
    assert api.get("/api/v1/auth/sandbox").status_code == 404
    response = api.post("/api/v1/auth/sandbox/sign-in", json={"persona": "alex"}, headers=HEADERS)
    assert response.status_code == 404


@pytest.mark.db
def test_the_sandbox_refuses_connections_webhooks_setup_and_writes(
    migrated_engine: Engine, sandbox_on: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    api = app_for(marked(migrated_engine))
    api.post("/api/v1/auth/sandbox/sign-in", json={"persona": "alex"}, headers=HEADERS)
    csrf = {"X-CSRF-Token": api.get("/api/v1/auth/me").json()["csrf_token"]}
    added = api.post(
        "/api/v1/connections",
        json={"name": "Real", "url": "https://gitlab.example.com", "token": "x"},
        headers=csrf,
    )
    assert added.status_code == 409 and added.json()["detail"]["code"] == "sandbox"
    assert api.post("/api/v1/gitlab/projects/discover", headers=csrf).status_code == 409
    assert api.get("/api/v1/connections").status_code == 200  # reading is fine
    assert api.post("/api/v1/webhooks/github/1", content=b"{}").status_code == 404
    assert api.post("/api/v1/webhooks/bitbucket/3", content=b"{}").status_code in (400, 404)
    assert (
        api.post("/api/v1/auth/local/login", json={"username": "a", "password": "b"}).status_code
        == 404
    )
    # Provider writes stay off whatever the switches say.
    monkeypatch.setenv("BALUARTE_LABEL_WRITES", "true")
    monkeypatch.setenv("BALUARTE_ISSUE_WRITES", "true")
    assert not LABEL_TOKEN.writes_enabled()
    assert not issue_plans.writes_enabled()


def test_nothing_leaves_the_sandbox(sandbox_on: None, monkeypatch: pytest.MonkeyPatch) -> None:
    # Restored after the test, as the guard replaces them for the whole process.
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", httpx.HTTPTransport.handle_request)
    monkeypatch.setattr(
        httpx.AsyncHTTPTransport,
        "handle_async_request",
        httpx.AsyncHTTPTransport.handle_async_request,
    )
    monkeypatch.setattr(sandbox, "_installed", False)
    sandbox.install_outbound_guard()
    with pytest.raises(SandboxRefused), httpx.Client() as client:
        client.get("https://gitlab.example.com/api/v4/version")
    with pytest.raises(SandboxRefused, match="Notifications"):
        sandbox.refuse("Notifications")
    # The worker runs evaluations and retention only.
    handlers = for_sandbox(HANDLERS)
    assert set(handlers) == set(HANDLERS)
    for kind, handler in handlers.items():
        if kind in SANDBOX_KINDS:
            assert handler is HANDLERS[kind]
        else:
            job = queue.ClaimedJob(
                id=1,
                kind=kind,
                idempotency_key="k",
                payload={},
                attempt=1,
                max_attempts=1,
                lease_owner="test",
            )
            with pytest.raises(queue.PermanentJobError, match="sandbox"):
                handler(job, None)  # type: ignore[arg-type]


def test_sandbox_output_says_where_it_came_from(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert manifest_mark() == {}
    monkeypatch.setenv("BALUARTE_SANDBOX", "true")
    assert manifest_mark() == {"environment": "sandbox"}
    report = Report()
    with pytest.raises(ValueError):
        verify_json({"manifest": "nope"}, report)
    document = {"manifest": {"environment": "sandbox", "metadata_sha256": ""}}
    try:
        verify_json(json.loads(json.dumps(document)), report)
    except (KeyError, ValueError, TypeError):
        pass
    assert any("sandbox" in warning for warning in report.warnings)
