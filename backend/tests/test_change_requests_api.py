import base64
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from oidc_fake import make_settings
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session
from test_evaluation_store import World
from test_findings_api import gitlab_env  # noqa: F401 - applies the GitLab settings

from baluarte.api.v1.gitlab import gitlab_transport
from baluarte.auth.dependencies import Principal, auth_settings, current_principal, database_engine
from baluarte.auth.roles import Role
from baluarte.db.models import AppUser, AuditEvent, ChangeRequest
from baluarte.main import create_app

pytestmark = pytest.mark.db


def client_as(engine: Engine, *roles: Role, user_id: int = 1) -> TestClient:
    app = create_app()
    app.dependency_overrides[database_engine] = lambda: engine
    app.dependency_overrides[current_principal] = lambda: Principal(
        user_id=user_id,
        subject=f"user-{user_id}",
        email=None,
        display_name=None,
        roles=frozenset(roles),
        session_id=1,
        session_expires_at=datetime(2030, 1, 1, tzinfo=UTC),
        csrf_token="csrf",
    )
    app.dependency_overrides[auth_settings] = lambda: make_settings()
    return TestClient(app)


@pytest.fixture
def world(migrated_engine: Engine) -> World:
    world = World(migrated_engine)
    world.assign()
    return world


def test_open_findings_with_the_same_change_are_one_request(world: World) -> None:
    world.project(1, "public")
    world.project(2, "public")
    world.project(3, "private")
    world.run()

    response = client_as(world.engine, Role.ANALYST).get("/api/v1/change-requests")

    assert response.status_code == 200, response.text
    body = response.json()
    (request,) = body["items"]
    assert body["cannot_tell"] == 0
    assert request["change"] == "Set visibility to private or internal"
    assert (request["who"], request["kind"], request["baluarte_fix"]) == (
        "project_maintainer",
        "setting",
        True,
    )
    assert request["finding_count"] == 2
    assert [place["label"] for place in request["places"]] == ["platform/p1", "platform/p2"]
    assert request["places"][0]["url"].endswith("/platform/p1/edit")


def test_change_requests_need_the_findings_permission(world: World) -> None:
    response = client_as(world.engine).get("/api/v1/change-requests")

    assert response.status_code == 403


def user(engine: Engine, name: str = "ana") -> int:
    with Session(engine) as db:
        row = AppUser(issuer="https://idp.example", subject=name, display_name=name.title())
        db.add(row)
        db.commit()
        return row.id


VISIBILITY = "Set visibility to private or internal"


def save(world: World, user_id: int) -> dict[str, Any]:
    client = client_as(world.engine, Role.ANALYST, user_id=user_id)
    (item,) = client.get("/api/v1/change-requests").json()["items"]
    response = client.post("/api/v1/change-requests/saved", json={"key": item["key"]})
    assert response.status_code == 200, response.text
    result: dict[str, Any] = response.json()
    return result


def test_a_saved_request_is_shown_and_saving_again_adds_new_findings(world: World) -> None:
    ana = user(world.engine)
    world.project(1, "public")
    world.run()
    saved = save(world, ana)
    assert (saved["state"], saved["change"], saved["created_by"]) == ("open", VISIBILITY, "Ana")
    assert saved["open_findings"] == 1

    world.project(2, "public")
    world.run()
    client = client_as(world.engine, Role.ANALYST, user_id=ana)
    (item,) = client.get("/api/v1/change-requests").json()["items"]
    assert item["saved"]["id"] == saved["id"]
    assert item["saved"]["new_findings"] == 1
    assert item["who_text"] == "A maintainer of each project"

    again = save(world, ana)
    assert again["id"] == saved["id"]
    assert [place["label"] for place in again["places"]] == ["platform/p1", "platform/p2"]
    with Session(world.engine) as db:
        actions = list(
            db.scalars(
                select(AuditEvent.action)
                .where(AuditEvent.resource_type == "change_request")
                .order_by(AuditEvent.id)
            )
        )
    assert actions == ["change_request.saved", "change_request.extended"]


def test_a_request_is_sent_as_text_or_export_and_withdrawn(world: World) -> None:
    ana = user(world.engine)
    world.project(1, "public")
    world.run()
    saved = save(world, ana)
    client = client_as(world.engine, Role.ANALYST, user_id=ana)

    message = client.get(f"/api/v1/change-requests/saved/{saved['id']}/message").json()
    assert message["subject"] == VISIBILITY
    assert "- platform/p1: " in message["body"]

    exported = client.post("/api/v1/change-requests/saved/export", json={"ids": [saved["id"]]})
    assert exported.status_code == 200, exported.text
    assert exported.headers["content-type"].startswith("text/csv")
    assert exported.text.splitlines()[1].startswith(f"{saved['id']},{VISIBILITY},")
    (listed,) = client.get("/api/v1/change-requests/saved").json()["items"]
    assert (listed["state"], listed["sent_via"], listed["sent_by"]) == ("sent", "export", "Ana")

    sent = client.post(f"/api/v1/change-requests/saved/{saved['id']}/sent", json={"via": "text"})
    assert sent.json()["sent_via"] == "text"

    withdrawn = client.post(
        f"/api/v1/change-requests/saved/{saved['id']}/withdraw",
        json={"note": "Handled in the platform migration instead"},
    )
    assert withdrawn.json()["state"] == "withdrawn"
    again = client.post(f"/api/v1/change-requests/saved/{saved['id']}/sent", json={"via": "text"})
    assert again.status_code == 409
    assert client.get("/api/v1/change-requests/saved").json()["items"] == []
    (gone,) = client.get("/api/v1/change-requests/saved?state=withdrawn").json()["items"]
    assert gone["withdrawn_by"] == "Ana"


def test_a_request_is_done_once_its_findings_are_resolved(world: World) -> None:
    ana = user(world.engine)
    first = world.project(1, "public")
    second = world.project(2, "public")
    world.run()
    saved = save(world, ana)

    world.observe(first, "private")
    world.run()
    with Session(world.engine) as db:
        assert db.get_one(ChangeRequest, saved["id"]).state == "open"

    world.observe(second, "internal")
    world.run()
    client = client_as(world.engine, Role.ANALYST, user_id=ana)
    (done,) = client.get("/api/v1/change-requests/saved?state=done").json()["items"]
    assert (done["id"], done["resolved_findings"], done["open_findings"]) == (saved["id"], 2, 0)
    assert done["done_at"] is not None


def test_exceptions_are_only_for_past_activity(world: World) -> None:
    ana = user(world.engine)
    world.project(1, "public")
    world.run()
    saved = save(world, ana)

    response = client_as(world.engine, Role.ANALYST, user_id=ana).post(
        f"/api/v1/change-requests/saved/{saved['id']}/exceptions",
        json={"justification": "Past merges cannot be undone"},
    )

    assert response.status_code == 409


def test_saving_needs_the_plan_permission(world: World) -> None:
    world.project(1, "public")
    world.run()
    client = client_as(world.engine, Role.AUDITOR)
    (item,) = client.get("/api/v1/change-requests").json()["items"]

    response = client.post("/api/v1/change-requests/saved", json={"key": item["key"]})

    assert response.status_code == 403


@pytest.fixture
def secret_key(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    key = tmp_path / "secret-key"
    key.write_text(base64.b64encode(os.urandom(32)).decode() + "\n")
    monkeypatch.setenv("BALUARTE_SECRET_KEY_FILE", str(key))
    monkeypatch.delenv("BALUARTE_SECRET_KEY_PREVIOUS_FILE", raising=False)
    monkeypatch.delenv("BALUARTE_ISSUE_WRITES", raising=False)


def test_issues_are_refused_while_issue_writes_are_off(world: World, secret_key: None) -> None:
    ana = user(world.engine)
    world.project(1, "public")
    world.run()
    saved = save(world, ana)
    client = client_as(world.engine, Role.ADMIN, user_id=ana)

    writes = client.get("/api/v1/change-requests/issues").json()
    refused = client.post(
        f"/api/v1/change-requests/saved/{saved['id']}/issue", json={"project": "platform/p1"}
    )

    assert writes["available"] is False and "BALUARTE_ISSUE_WRITES" in writes["reason"]
    assert refused.status_code == 409
    assert saved["suggested_project"] == "platform/p1"


def test_a_request_opens_one_gitlab_issue_with_its_message(
    world: World, secret_key: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    ana = user(world.engine)
    world.project(1, "public")
    world.run()
    saved = save(world, ana)
    client = client_as(world.engine, Role.ADMIN, user_id=ana)
    monkeypatch.setenv("BALUARTE_ISSUE_WRITES", "true")
    stored = client.put("/api/v1/settings/label-write-token", json={"token": "glpat-write"})
    assert stored.status_code == 200, stored.text
    sent: list[httpx.Request] = []

    def gitlab(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        return httpx.Response(
            201, json={"iid": 7, "web_url": "https://gitlab.example.test/platform/p1/-/issues/7"}
        )

    client.app.dependency_overrides[gitlab_transport] = lambda: httpx.MockTransport(gitlab)  # type: ignore[attr-defined]
    assert client.get("/api/v1/change-requests/issues").json() == {
        "available": True,
        "reason": None,
        "provider": "gitlab",
    }

    response = client.post(
        f"/api/v1/change-requests/saved/{saved['id']}/issue", json={"project": "platform/p1"}
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["state"], body["sent_via"]) == ("sent", "gitlab_issue")
    assert body["issue_url"] == "https://gitlab.example.test/platform/p1/-/issues/7"
    (request,) = sent
    assert (request.method, request.url.path) == ("POST", "/api/v4/projects/1/issues")
    assert request.headers["PRIVATE-TOKEN"] == "glpat-write"
    form = httpx.QueryParams(request.content.decode())
    assert form["title"] == VISIBILITY
    assert "- platform/p1:" in form["description"]
    with Session(world.engine) as db:
        actions = list(
            db.scalars(
                select(AuditEvent.action)
                .where(AuditEvent.resource_type == "change_request")
                .order_by(AuditEvent.id)
            )
        )
    assert actions[-2:] == ["issues.write", "change_request.sent"]
