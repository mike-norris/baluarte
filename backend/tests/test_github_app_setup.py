"""Creating and installing the GitHub App from Baluarte (roadmap M22.3).

GitHub is scripted with an ``httpx.MockTransport``; nothing here reaches github.com.
"""

import json
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select, update
from sqlalchemy.orm import Session
from test_connections import client_as
from test_connections import environment as environment  # the fixture
from test_github import FakeGitHub

from baluarte.api.v1.connections import github_transport
from baluarte.auth.dependencies import Principal, current_principal
from baluarte.auth.roles import Role
from baluarte.db.models import AuditEvent, GitHubAppSetup, GitLabInstance, StoredSecret
from baluarte.integrations.github.app_setup import PERMISSIONS, key_name, webhook_name

CSRF = {"X-CSRF-Token": "csrf"}
APP_ID = 4242
INSTALLATION = 777


def private_key() -> tuple[str, Any]:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()
    return pem, key.public_key()


PEM, PUBLIC = private_key()


def conversion(owner: str = "acme", **extra: Any) -> dict[str, Any]:
    return {
        "id": APP_ID,
        "slug": "baluarte-acme",
        "name": "Baluarte acme",
        "owner": {"login": owner, "type": "Organization"},
        "pem": PEM,
        "webhook_secret": "hook-secret-example",
        "client_id": "Iv1.example",
        "client_secret": "client-secret-example",
        **extra,
    }


def installation_lookup(account: str = "acme", app_id: int = APP_ID) -> Any:
    def answer(request: httpx.Request) -> httpx.Response:
        token = request.headers["Authorization"].removeprefix("Bearer ")
        claims = jwt.decode(token, PUBLIC, algorithms=["RS256"])
        assert claims["iss"] == str(APP_ID)
        return httpx.Response(
            200,
            json={
                "id": INSTALLATION,
                "app_id": app_id,
                "account": {"login": account, "type": "Organization"},
                "target_type": "Organization",
            },
        )

    return answer


def fake(**routes: Any) -> FakeGitHub:
    return FakeGitHub(
        {
            "POST /app-manifests/the-code/conversions": lambda _: httpx.Response(
                201, json=conversion()
            ),
            f"GET /app/installations/{INSTALLATION}": installation_lookup(),
            **routes,
        }
    )


def admin(engine: Engine, github: FakeGitHub | None = None, user: int = 1) -> TestClient:
    http = client_as(engine, Role.ADMIN)
    app: Any = http.app
    if user != 1:
        app.dependency_overrides[current_principal] = lambda: Principal(
            user_id=user,
            subject=f"user-{user}",
            email=None,
            display_name=None,
            roles=frozenset({Role.ADMIN}),
            session_id=user,
            session_expires_at=datetime(2030, 1, 1, tzinfo=UTC),
            csrf_token="csrf",
        )
    if github is not None:
        app.dependency_overrides[github_transport] = lambda: github.transport
    return http


def start(engine: Engine, **body: Any) -> dict[str, Any]:
    response = admin(engine).post(
        "/api/v1/connections/github/app", json={"organization": "acme", **body}, headers=CSRF
    )
    assert response.status_code == 200, response.text
    started: dict[str, Any] = response.json()
    started["state"] = parse_qs(urlsplit(started["action"]).query)["state"][0]
    return started


def convert(engine: Engine, github: FakeGitHub, state: str, user: int = 1) -> httpx.Response:
    return admin(engine, github, user).post(
        "/api/v1/connections/github/app/conversion",
        json={"code": "the-code", "state": state},
        headers=CSRF,
    )


def install(engine: Engine, github: FakeGitHub, installation: int = INSTALLATION) -> httpx.Response:
    return admin(engine, github).post(
        "/api/v1/connections/github/app/installation",
        json={"installation_id": installation},
        headers=CSRF,
    )


def test_the_manifest_asks_to_read_only_with_no_webhook(
    migrated_engine: Engine, environment: None
) -> None:
    started = start(migrated_engine)
    action = urlsplit(started["action"])
    assert (action.scheme, action.netloc, action.path) == (
        "https",
        "github.com",
        "/organizations/acme/settings/apps/new",
    )
    manifest = json.loads(started["manifest"])
    assert manifest["name"] == "Baluarte acme"
    assert manifest["public"] is False
    assert "hook_attributes" not in manifest and "default_events" not in manifest
    assert set(manifest["default_permissions"].values()) == {"read"}
    assert manifest["default_permissions"] == PERMISSIONS
    assert manifest["redirect_url"].endswith("/connections/github-app")
    assert manifest["setup_url"].endswith("/connections/github-app")
    with Session(migrated_engine) as db:
        row = db.scalars(select(GitHubAppSetup)).one()
        # Only the state's digest is kept.
        assert row.state_sha256 != started["state"] and len(row.state_sha256) == 64


def test_created_installed_and_collected_without_anyone_handling_the_key(
    migrated_engine: Engine, environment: None
) -> None:
    github = fake()
    created = convert(migrated_engine, github, start(migrated_engine)["state"])
    assert created.status_code == 200, created.text
    body = created.json()
    assert body["install_url"] == "https://github.com/apps/baluarte-acme/installations/new"
    assert "pem" not in created.text and "PRIVATE KEY" not in created.text
    waiting = admin(migrated_engine).get("/api/v1/connections/github/app").json()
    assert [w["slug"] for w in waiting] == ["baluarte-acme"]

    added = install(migrated_engine, github)
    assert added.status_code == 201, added.text
    connection = added.json()
    assert connection["provider"] == "github" and connection["token"] == "configured"
    assert connection["auth_kind"] == "app"
    assert (connection["app_id"], connection["installation_id"]) == (APP_ID, INSTALLATION)
    assert admin(migrated_engine).get("/api/v1/connections/github/app").json() == []
    with Session(migrated_engine) as db:
        names = set(db.scalars(select(StoredSecret.name)))
        row = db.scalars(select(GitHubAppSetup)).one()
        actions = list(db.scalars(select(AuditEvent.action).order_by(AuditEvent.id)))
        audited = str(db.scalars(select(AuditEvent.details)).all())
    # The key moved to the connection; the webhook secret stays sealed for later.
    assert f"connection_token:{connection['id']}" in names
    assert key_name(row.id) not in names
    assert webhook_name(row.id) in names
    assert row.instance_id == connection["id"]
    assert "connection.github_app_created" in actions
    assert "connection.github_app_installed" in actions
    assert "PRIVATE KEY" not in audited and "hook-secret-example" not in audited
    # Only the code exchange and the installation lookup reached GitHub.
    assert [f"{r.method} {r.url.path}" for r in github.requests] == [
        "POST /app-manifests/the-code/conversions",
        f"GET /app/installations/{INSTALLATION}",
    ]


def test_a_state_from_someone_else_or_nowhere_is_refused(
    migrated_engine: Engine, environment: None
) -> None:
    github = fake()
    state = start(migrated_engine)["state"]
    assert convert(migrated_engine, github, "made-up").status_code == 422
    assert convert(migrated_engine, github, state, user=2).status_code == 422
    assert github.requests == []
    assert convert(migrated_engine, github, state).status_code == 200
    # Used once.
    assert convert(migrated_engine, github, state).status_code == 409


def test_a_setup_older_than_an_hour_is_refused(migrated_engine: Engine, environment: None) -> None:
    github = fake()
    state = start(migrated_engine)["state"]
    with Session(migrated_engine) as db:
        db.execute(
            update(GitHubAppSetup).values(
                requested_at=datetime.now(UTC) - timedelta(hours=1, minutes=1)
            )
        )
        db.commit()
    refused = convert(migrated_engine, github, state)
    assert refused.status_code == 422 and "hour" in refused.json()["detail"]
    assert github.requests == []


def test_an_expired_code_and_an_app_for_another_owner_are_refused(
    migrated_engine: Engine, environment: None
) -> None:
    expired = fake(
        **{
            "POST /app-manifests/the-code/conversions": lambda _: httpx.Response(
                404, json={"message": "Not Found"}
            )
        }
    )
    refused = convert(migrated_engine, expired, start(migrated_engine)["state"])
    assert refused.status_code == 422 and "expires" in refused.json()["detail"]

    elsewhere = fake(
        **{
            "POST /app-manifests/the-code/conversions": lambda _: httpx.Response(
                201, json=conversion(owner="someone-else")
            )
        }
    )
    refused = convert(migrated_engine, elsewhere, start(migrated_engine)["state"])
    assert refused.status_code == 422 and "someone-else" in refused.json()["detail"]
    with Session(migrated_engine) as db:
        assert (
            db.scalars(select(StoredSecret.name).where(StoredSecret.name.like("github_app%"))).all()
            == []
        )


def test_an_installation_id_is_checked_with_github_not_trusted(
    migrated_engine: Engine, environment: None
) -> None:
    github = fake(
        **{
            # Another App's installation: GitHub does not show it to this App.
            "GET /app/installations/999": lambda _: httpx.Response(
                404, json={"message": "Not Found"}
            ),
            # This App, installed on the wrong account.
            "GET /app/installations/555": installation_lookup(account="someone-else"),
        }
    )
    assert install(migrated_engine, github).status_code == 422  # nothing created yet
    assert convert(migrated_engine, github, start(migrated_engine)["state"]).status_code == 200
    spoofed = install(migrated_engine, github, 999)
    assert spoofed.status_code == 422 and "does not belong" in spoofed.json()["detail"]
    wrong = install(migrated_engine, github, 555)
    assert wrong.status_code == 422 and "someone-else" in wrong.json()["detail"]
    with Session(migrated_engine) as db:
        assert (
            db.scalars(select(GitLabInstance).where(GitLabInstance.provider == "github")).all()
            == []
        )
    assert install(migrated_engine, github).status_code == 201


def test_an_organization_already_connected_is_refused(
    migrated_engine: Engine, environment: None
) -> None:
    added = admin(migrated_engine).post(
        "/api/v1/connections/github",
        json={"organization": "acme", "secret": "github_pat_example"},
        headers=CSRF,
    )
    assert added.status_code == 201, added.text
    refused = admin(migrated_engine).post(
        "/api/v1/connections/github/app", json={"organization": "acme"}, headers=CSRF
    )
    assert refused.status_code == 409


def test_an_app_never_installed_can_be_forgotten(
    migrated_engine: Engine, environment: None
) -> None:
    assert convert(migrated_engine, fake(), start(migrated_engine)["state"]).status_code == 200
    setup_id = admin(migrated_engine).get("/api/v1/connections/github/app").json()[0]["id"]
    gone = admin(migrated_engine).delete(f"/api/v1/connections/github/app/{setup_id}", headers=CSRF)
    assert gone.status_code == 204, gone.text
    with Session(migrated_engine) as db:
        assert (
            db.scalars(select(StoredSecret.name).where(StoredSecret.name.like("github_app%"))).all()
            == []
        )
        assert db.scalars(select(AuditEvent.action).order_by(AuditEvent.id.desc())).first() == (
            "connection.github_app_forgotten"
        )


def test_only_admins_set_up_apps(migrated_engine: Engine, environment: None) -> None:
    http = client_as(migrated_engine, Role.AUDITOR)
    assert (
        http.post(
            "/api/v1/connections/github/app", json={"organization": "acme"}, headers=CSRF
        ).status_code
        == 403
    )


def test_the_sandbox_never_creates_an_app(
    migrated_engine: Engine, environment: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("BALUARTE_SANDBOX", "true")
    refused = admin(migrated_engine).post(
        "/api/v1/connections/github/app", json={"organization": "acme"}, headers=CSRF
    )
    assert refused.status_code >= 400
    with Session(migrated_engine) as db:
        assert db.scalars(select(GitHubAppSetup)).all() == []
