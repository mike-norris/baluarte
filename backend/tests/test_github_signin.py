"""GitHub sign-in (M23.3, docs/SIGN_IN.md): set up in Settings, then signing in through the
fake GitHub, against PostgreSQL."""

from collections.abc import Iterator
from pathlib import Path
from typing import Annotated, Any
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from fastapi import Depends
from github_signin_fake import CLIENT_ID, CLIENT_SECRET, CODE, ORGANIZATION, TOKEN, FakeGitHub
from oidc_fake import PUBLIC_URL, make_settings
from sqlalchemy import Engine, select, text
from sqlalchemy.orm import Session
from test_settings_store import Harness as SettingsHarness
from test_settings_store import secret_key  # noqa: F401 - a fixture

from baluarte.api.v1 import accounts
from baluarte.api.v1.github_auth import github_signin_client, github_signin_settings
from baluarte.auth.dependencies import CSRF_HEADER
from baluarte.auth.github_signin import (
    CALLBACK_PATH,
    GitHubSignInClient,
    GitHubSignInSettings,
    load_deployment_github_signin,
)
from baluarte.auth.roles import Role
from baluarte.configuration import effective
from baluarte.db.models import AppUser
from baluarte.settings import ConfigurationError

pytestmark = pytest.mark.db

CALLBACK = "/api/v1/auth/github/callback"


def github_body(**overrides: Any) -> dict[str, Any]:
    return {
        "client_id": CLIENT_ID,
        "client_secret": CLIENT_SECRET,
        "organization": ORGANIZATION.upper(),
        "admin_teams": ["platform-admins"],
        "analyst_teams": ["platform-analysts", " "],
    } | overrides


class Harness(SettingsHarness):
    def __init__(self, engine: Engine) -> None:
        super().__init__(engine)
        self.github = FakeGitHub()
        github = self.github

        def fake_client(
            settings: Annotated[GitHubSignInSettings, Depends(github_signin_settings)],
        ) -> GitHubSignInClient:
            return GitHubSignInClient(settings, httpx.Client(transport=github.transport))

        self.app.dependency_overrides[github_signin_client] = fake_client

    def configure(self, **overrides: Any) -> httpx.Response:
        response = self.put("/api/v1/settings/github-signin", github_body(**overrides))
        assert response.status_code == 200, response.text
        return response

    def github_start(self) -> dict[str, list[str]]:
        response = self.client.get("/api/v1/auth/github/login", params={"return_to": "/findings"})
        assert response.status_code == 302, response.text
        location = urlsplit(response.headers["location"])
        assert f"{location.scheme}://{location.netloc}{location.path}" == (
            "https://github.com/login/oauth/authorize"
        )
        return parse_qs(location.query)

    def github_sign_in(self, code: str = CODE) -> httpx.Response:
        query = self.github_start()
        return self.client.get(CALLBACK, params={"state": query["state"][0], "code": code})

    def methods(self) -> dict[str, bool]:
        response = self.client.get("/api/v1/auth/methods")
        assert response.status_code == 200
        return response.json()


@pytest.fixture
def harness(
    migrated_engine: Engine,
    secret_key: Path,  # noqa: F811 - the fixture imported above
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[Harness]:
    for name in ("CLIENT_ID", "ORGANIZATION", "ADMIN_TEAMS", "ANALYST_TEAMS"):
        monkeypatch.delenv(f"BALUARTE_GITHUB_SIGNIN_{name}", raising=False)
    monkeypatch.setattr(effective, "engine_provider", lambda: migrated_engine)
    effective.invalidate()
    harness = Harness(migrated_engine)
    harness.start()
    yield harness
    harness.client.close()
    effective.invalidate()


def sign_in_error(response: httpx.Response) -> str:
    assert response.status_code == 303, response.text
    location = urlsplit(response.headers["location"])
    assert location.path == "/sign-in"
    return parse_qs(location.query)["error"][0]


def test_setting_up_github_sign_in_and_signing_in(harness: Harness) -> None:
    assert harness.client.get("/api/v1/settings/github-signin").status_code == 404
    assert harness.methods()["github"] is False
    missing_secret = harness.put("/api/v1/settings/github-signin", github_body(client_secret=None))
    assert missing_secret.status_code == 422
    assert "client secret" in missing_secret.json()["detail"]

    saved = harness.configure().json()

    assert saved == {
        "source": "database",
        "client_id": CLIENT_ID,
        "client_secret": "configured",
        "organization": ORGANIZATION,
        "admin_teams": ["platform-admins"],
        "analyst_teams": ["platform-analysts"],
        "auditor_teams": [],
        "manager_teams": [],
        "finance_teams": [],
        "redirect_uri": PUBLIC_URL + CALLBACK_PATH,
    }
    assert CLIENT_SECRET not in harness.dump()
    assert harness.methods()["github"] is True

    query = harness.github_start()
    assert query["client_id"] == [CLIENT_ID]
    assert query["redirect_uri"] == [PUBLIC_URL + CALLBACK]
    assert query["scope"] == ["read:org"]
    assert query["code_challenge_method"] == ["S256"]
    assert query["allow_signup"] == ["false"]
    response = harness.client.get(CALLBACK, params={"state": query["state"][0], "code": CODE})

    assert response.status_code == 303
    assert response.headers["location"] == "/findings"
    me = harness.client.get("/api/v1/auth/me").json()
    assert me["subject"] == "4242"
    assert me["display_name"] == "Octo Admin"
    assert me["roles"] == ["admin"]
    assert harness.github.revoked == [TOKEN]
    assert harness.github.token_requests[0]["redirect_uri"] == [PUBLIC_URL + CALLBACK]
    with Session(harness.engine) as db:
        user = db.scalars(select(AppUser).where(AppUser.subject == "4242")).one()
        assert (user.issuer, user.username) == ("https://github.com", "octo-admin")
    events = harness.audit()
    assert (
        harness.actor,
        "settings.github_signin_updated",
        {
            "client_id": CLIENT_ID,
            "organization": ORGANIZATION,
            "teams": {
                "admin": ["platform-admins"],
                "analyst": ["platform-analysts"],
                "auditor": [],
                "manager": [],
                "finance": [],
            },
            "client_secret_replaced": True,
        },
    ) in events
    assert events[-1] == (
        f"user:{user.id}",
        "auth.login",
        {
            "roles": ["admin"],
            "workspaces": {"1": ["admin"]},
            "mfa": False,
            "method": "github",
            "teams": ["platform-admins"],
        },
    )


def test_people_outside_the_organization_or_its_mapped_teams_are_refused(
    harness: Harness,
) -> None:
    harness.configure()
    harness.github.membership = None
    assert sign_in_error(harness.github_sign_in()) == "not_authorized"

    harness.github.membership = "pending"
    assert sign_in_error(harness.github_sign_in()) == "not_authorized"

    harness.github.membership = "active"
    # A team with a mapped name, but in another organization, grants nothing.
    harness.github.teams = [(ORGANIZATION, "everyone"), ("other-org", "platform-admins")]
    assert sign_in_error(harness.github_sign_in()) == "not_authorized"

    reasons = [
        (actor, details["reason"])
        for actor, action, details in harness.audit()
        if action == "auth.login_failed"
    ]
    assert reasons == [
        ("github:4242", "not_an_organization_member"),
        ("github:4242", "not_an_organization_member"),
        ("github:4242", "no_mapped_team"),
    ]
    assert harness.github.revoked == [TOKEN] * 3


def test_github_errors_are_audited_without_detail_in_the_redirect(harness: Harness) -> None:
    harness.configure()
    assert sign_in_error(harness.github_sign_in(code="wrong")) == "sign_in_failed"

    query = harness.github_start()
    denied = harness.client.get(
        CALLBACK, params={"state": query["state"][0], "error": "access_denied"}
    )
    assert sign_in_error(denied) == "provider_denied"

    harness.github.scope = ""
    assert sign_in_error(harness.github_sign_in()) == "sign_in_failed"

    reasons = [details for _, action, details in harness.audit() if action == "auth.login_failed"]
    assert reasons == [
        {"reason": "token_error:bad_verification_code", "method": "github"},
        {"reason": "provider_error:access_denied", "method": "github"},
        {"reason": "scope_not_granted", "method": "github"},
    ]


def test_the_callback_needs_the_browser_that_started_sign_in(harness: Harness) -> None:
    harness.configure()
    query = harness.github_start()
    harness.client.cookies.clear()
    response = harness.client.get(CALLBACK, params={"state": query["state"][0], "code": CODE})
    assert sign_in_error(response) == "expired"


def test_workspace_teams_grant_roles_there_and_groups_never_do(harness: Harness) -> None:
    harness.configure()
    created = harness.post(
        "/api/v1/workspaces",
        {
            "slug": "payments",
            "name": "Payments",
            # The same name as an identity provider group grants nothing to a GitHub sign-in.
            "group_roles": {"analyst": ["platform-admins"]},
            "github_team_roles": {"auditor": ["Platform-Admins"]},
        },
    )
    assert created.status_code == 201, created.text
    assert created.json()["github_team_roles"] == {"auditor": ["platform-admins"]}

    harness.github_sign_in()

    workspaces = {
        row["slug"]: row["roles"]
        for row in harness.client.get("/api/v1/auth/me").json()["workspaces"]
    }
    assert workspaces == {"default": ["admin"], "payments": ["auditor"]}


def test_default_workspace_teams_are_set_in_the_sign_in_settings(harness: Harness) -> None:
    response = harness.client.patch(
        "/api/v1/workspaces/default",
        json={"github_team_roles": {"admin": ["platform-admins"]}},
        headers={CSRF_HEADER: harness.csrf},
    )
    assert response.status_code == 409


def test_required_mfa_sends_a_github_sign_in_to_the_code_page(harness: Harness) -> None:
    harness.configure()
    with harness.engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO app_setting (key, value, updated_by) VALUES ('operations', "
                "'{\"settings\": {\"require_mfa\": true}}', 'test') ON CONFLICT (key) DO UPDATE "
                "SET value = EXCLUDED.value"
            )
        )
    effective.invalidate()

    response = harness.github_sign_in()

    assert response.status_code == 303
    assert response.headers["location"] == "/mfa?return_to=%2Ffindings"
    assert harness.audit()[-1][1] == "auth.mfa_challenged"


def test_changing_the_client_id_needs_the_secret_again(harness: Harness) -> None:
    harness.configure()
    kept = harness.put("/api/v1/settings/github-signin", github_body(client_secret=None))
    assert kept.status_code == 200, kept.text

    changed = harness.put(
        "/api/v1/settings/github-signin", github_body(client_id="Iv-other", client_secret=None)
    )
    assert changed.status_code == 422
    assert "client ID" in changed.json()["detail"]

    bad_team = harness.put("/api/v1/settings/github-signin", github_body(admin_teams=["a b"]))
    assert bad_team.status_code == 422


def test_github_sign_in_cannot_be_removed_while_it_is_the_only_way_in(harness: Harness) -> None:
    harness.configure()
    harness.github_sign_in()
    harness.csrf = harness.client.get("/api/v1/auth/me").json()["csrf_token"]
    with harness.engine.begin() as connection:
        connection.execute(text("UPDATE local_account SET disabled_at = now()"))

    refused = harness.client.delete(
        "/api/v1/settings/github-signin", headers={CSRF_HEADER: harness.csrf}
    )
    assert refused.status_code == 409
    assert harness.methods()["github"] is True

    with harness.engine.begin() as connection:
        connection.execute(text("UPDATE local_account SET disabled_at = NULL"))
    removed = harness.client.delete(
        "/api/v1/settings/github-signin", headers={CSRF_HEADER: harness.csrf}
    )
    assert removed.status_code == 204
    assert harness.audit()[-1][1] == "settings.github_signin_removed"
    assert harness.methods()["github"] is False
    with harness.engine.connect() as connection:
        stored = connection.execute(
            text(
                "SELECT count(*) FROM app_setting WHERE key = 'github_signin'"
                " UNION ALL SELECT count(*) FROM app_secret WHERE name LIKE 'github_signin%'"
            )
        ).scalars()
        assert list(stored) == [0, 0]


def test_a_github_admin_team_keeps_a_way_in_for_local_account_changes(
    harness: Harness,
) -> None:
    settings = make_settings(issuer="", group_roles={})
    assert accounts.provider_admins(settings) is False
    harness.configure()
    assert accounts.provider_admins(settings) is True
    harness.configure(admin_teams=[], analyst_teams=["platform-analysts"])
    assert accounts.provider_admins(settings) is False


def test_deployment_settings_must_be_complete(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("BALUARTE_GITHUB_SIGNIN_CLIENT_ID", CLIENT_ID)
    monkeypatch.delenv("BALUARTE_GITHUB_SIGNIN_ORGANIZATION", raising=False)
    with pytest.raises(ConfigurationError, match="ORGANIZATION"):
        load_deployment_github_signin()

    monkeypatch.setenv("BALUARTE_GITHUB_SIGNIN_ORGANIZATION", ORGANIZATION)
    monkeypatch.setenv("BALUARTE_GITHUB_SIGNIN_ADMIN_TEAMS", "platform-admins, ops")
    monkeypatch.delenv("BALUARTE_GITHUB_SIGNIN_CLIENT_SECRET_FILE", raising=False)
    with pytest.raises(ConfigurationError, match="CLIENT_SECRET_FILE"):
        load_deployment_github_signin()

    secret = tmp_path / "github-secret"
    secret.write_text(CLIENT_SECRET)
    monkeypatch.setenv("BALUARTE_GITHUB_SIGNIN_CLIENT_SECRET_FILE", str(secret))
    loaded = load_deployment_github_signin()
    assert loaded is not None
    assert loaded.team_roles[Role.ADMIN] == frozenset({"platform-admins", "ops"})
    assert loaded.client_secret == CLIENT_SECRET
    assert CLIENT_SECRET not in repr(loaded)
