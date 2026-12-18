from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from oidc_fake import make_settings
from sqlalchemy import Engine
from test_evaluation_store import World
from test_findings_api import gitlab_env  # noqa: F401 - applies the GitLab settings

from baluarte.auth.dependencies import Principal, auth_settings, current_principal, database_engine
from baluarte.auth.roles import Role
from baluarte.main import create_app

pytestmark = pytest.mark.db


def client_as(engine: Engine, *roles: Role) -> TestClient:
    app = create_app()
    app.dependency_overrides[database_engine] = lambda: engine
    app.dependency_overrides[current_principal] = lambda: Principal(
        user_id=1,
        subject="user-1",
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
