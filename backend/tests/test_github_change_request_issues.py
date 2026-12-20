"""Change requests opened as GitHub issues (M27.2, docs/CHANGES_TO_REQUEST.md).

The connection's App mints a token narrowed to Issues write on the one repository, and the issue
is sent once. GitHub is scripted; nothing here reaches github.com.
"""

import json
from typing import Any

import httpx
import pytest
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session
from test_connections import environment as environment  # the fixture
from test_github_fixes import as_user, make_app
from test_github_label_plans import with_issues
from test_github_security_labels import collected_and_evaluated, organization

from baluarte.api.v1.connections import github_transport
from baluarte.auth.roles import Role
from baluarte.db.models import AuditEvent
from baluarte.integrations.github.client import LABEL_PERMISSIONS

pytestmark = pytest.mark.db

GRANTED = {"administration": "read", "issues": "write", "metadata": "read"}
ISSUE_URL = "https://github.com/acme/web/issues/12"


class Issues:
    def __init__(self) -> None:
        self.minted: list[Any] = []
        self.opened: list[Any] = []
        self.fake = organization(
            **{
                "GET /app/installations/88": {"id": 88, "permissions": GRANTED},
                "POST /app/installations/88/access_tokens": self.mint,
                "POST /repos/acme/web/issues": self.open,
            }
        )

    def mint(self, request: httpx.Request) -> httpx.Response:
        self.minted.append(json.loads(request.content))
        return httpx.Response(
            201, json={"token": "ghs_narrowed", "expires_at": "2099-01-01T00:00:00Z"}
        )

    def open(self, request: httpx.Request) -> httpx.Response:
        self.opened.append(json.loads(request.content))
        return httpx.Response(201, json={"number": 12, "html_url": ISSUE_URL})


class World:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine
        self.github = Issues()
        self.connection_id = collected_and_evaluated(engine, self.github.fake)
        make_app(engine, self.connection_id)
        with_issues(engine, self.connection_id)
        self.admin = as_user(engine, "cleo", Role.ADMIN, self.connection_id)
        self.admin.app.dependency_overrides[github_transport] = (  # type: ignore[attr-defined]
            lambda: self.github.fake.transport
        )

    def saved(self) -> dict[str, Any]:
        items = self.admin.get("/api/v1/change-requests").json()["items"]
        response = self.admin.post("/api/v1/change-requests/saved", json={"key": items[0]["key"]})
        assert response.status_code == 200, response.text
        result: dict[str, Any] = response.json()
        return result

    def open(self, request_id: int) -> httpx.Response:
        response: httpx.Response = self.admin.post(
            f"/api/v1/change-requests/saved/{request_id}/issue", json={"project": "acme/web"}
        )
        return response


@pytest.fixture
def world(migrated_engine: Engine, environment: None, monkeypatch: pytest.MonkeyPatch) -> World:
    monkeypatch.setenv("BALUARTE_GITHUB_ISSUE_WRITES", "true")
    return World(migrated_engine)


def test_a_request_opens_one_github_issue_with_a_narrowed_token(world: World) -> None:
    assert world.admin.get("/api/v1/change-requests/issues").json() == {
        "available": True,
        "reason": None,
        "provider": "github",
    }
    row = world.saved()

    response = world.open(row["id"])

    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["state"], body["sent_via"], body["issue_url"]) == (
        "sent",
        "github_issue",
        ISSUE_URL,
    )
    (issue,) = world.github.opened
    assert set(issue) == {"title", "body"} and issue["title"] == row["change"]
    writing = [m for m in world.github.minted if "repository_ids" in m]
    assert writing == [{"repository_ids": [2], "permissions": LABEL_PERMISSIONS}]
    with Session(world.engine) as db:
        actions = list(
            db.scalars(
                select(AuditEvent.action)
                .where(AuditEvent.resource_type == "change_request")
                .order_by(AuditEvent.id)
            )
        )
    assert actions[-2:] == ["issues.write", "change_request.sent"]


def test_github_issues_need_the_switch_and_issues_write(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    row = world.saved()
    monkeypatch.delenv("BALUARTE_GITHUB_ISSUE_WRITES")
    writes = world.admin.get("/api/v1/change-requests/issues").json()
    assert writes["available"] is False
    assert "BALUARTE_GITHUB_ISSUE_WRITES" in writes["reason"]

    monkeypatch.setenv("BALUARTE_GITHUB_ISSUE_WRITES", "true")
    with_issues(world.engine, world.connection_id, "forbidden")
    refused = world.open(row["id"])
    assert refused.status_code == 409
    assert "Issues permission" in refused.text
    assert world.github.opened == []
