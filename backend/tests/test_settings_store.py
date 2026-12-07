"""Settings entered in the web UI (BAL-034, ADR-0008), against PostgreSQL. The administrator is
the built-in one, signed in with a new password (docs/SIGN_IN.md)."""

import base64
import os
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any

import httpx
import pytest
from fastapi import Depends
from fastapi.testclient import TestClient
from gitlab_fake import FakeGitLab
from oidc_fake import CLIENT_ID, ISSUER, PUBLIC_URL, FakeIdP, make_settings
from sqlalchemy import Engine, select, text
from sqlalchemy.orm import Session

from baluarte.api.v1.gitlab import gitlab_transport
from baluarte.api.v1.local_auth import SIGN_IN_HEADER
from baluarte.api.v1.system import oidc_transport
from baluarte.auth import mfa
from baluarte.auth.dependencies import (
    CSRF_HEADER,
    Principal,
    auth_settings,
    current_principal,
    database_engine,
    oidc_client,
)
from baluarte.auth.local import BUILTIN_PASSWORD, ensure_builtin_admin
from baluarte.auth.oidc import OidcClient
from baluarte.auth.roles import Role
from baluarte.auth.settings import AuthSettings
from baluarte.configuration import cli, effective
from baluarte.configuration.crypto import SecretUnavailable, load_secret_box
from baluarte.db.models import (
    AppUser,
    AuditEvent,
    StoredSecret,
    UserTotp,
)
from baluarte.integrations.gitlab.settings import load_gitlab_settings
from baluarte.main import create_app

pytestmark = pytest.mark.db

NEW_PASSWORD = "correct-horse-battery-staple"
CLIENT_SECRET = "setup-client-secret-1"
GITLAB_URL = "https://gitlab.example.test"
GITLAB_TOKEN = "glpat-setuptesttoken000001"


def oidc_body(**overrides: Any) -> dict[str, Any]:
    return {
        "public_url": PUBLIC_URL,
        "issuer": ISSUER,
        "client_id": CLIENT_ID,
        "client_secret": CLIENT_SECRET,
        "admin_groups": ["baluarte-admins", " ", "baluarte-admins"],
        "analyst_groups": ["baluarte-analysts"],
    } | overrides


def profile_body(**settings: Any) -> dict[str, Any]:
    return {
        "frameworks": ["soc2"],
        "settings": {
            "audit_retention_days": 365,
            "evidence_retention_days": 365,
            "job_retention_days": 90,
            "session_idle_minutes": 30,
            "session_lifetime_minutes": 480,
            "require_review": True,
            "legal_hold": False,
        }
        | settings,
    }


def gitlab_body(**overrides: Any) -> dict[str, Any]:
    return {"url": GITLAB_URL, "token": GITLAB_TOKEN, "sync_interval_minutes": 60} | overrides


def write_key(path: Path) -> str:
    key = base64.b64encode(os.urandom(32)).decode()
    path.write_text(key + "\n")
    return key


@pytest.fixture
def secret_key(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    for name in ("BALUARTE_OIDC_ISSUER", "BALUARTE_OIDC_CLIENT_ID"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("BALUARTE_PUBLIC_URL", PUBLIC_URL)
    monkeypatch.delenv("BALUARTE_GITLAB_URL", raising=False)
    monkeypatch.delenv("BALUARTE_SECRET_KEY_PREVIOUS_FILE", raising=False)
    key = tmp_path / "secret-key"
    write_key(key)
    monkeypatch.setenv("BALUARTE_SECRET_KEY_FILE", str(key))
    return key


class Harness:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine
        self.idp = FakeIdP()
        self.gitlab = FakeGitLab()
        self.csrf = ""
        idp = self.idp

        def fake_oidc_client(
            settings: Annotated[AuthSettings, Depends(auth_settings)],
        ) -> OidcClient:
            return idp.client(settings)

        app = create_app()
        app.dependency_overrides[database_engine] = lambda: engine
        app.dependency_overrides[oidc_client] = fake_oidc_client
        app.dependency_overrides[oidc_transport] = lambda: httpx.MockTransport(idp)
        app.dependency_overrides[gitlab_transport] = lambda: self.gitlab.transport
        self.app = app
        self.client = TestClient(app, base_url=PUBLIC_URL, follow_redirects=False)

    def start(self) -> None:
        """Sign in as the built-in administrator, choosing a new password."""
        with Session(self.engine) as db:
            ensure_builtin_admin(db)
            db.commit()
        signed = self.client.post(
            "/api/v1/auth/local/login",
            json={"username": "admin", "password": BUILTIN_PASSWORD},
            headers={SIGN_IN_HEADER: "1"},
        )
        assert signed.status_code == 200, signed.text
        pending = self.client.get("/api/v1/auth/local/password").json()["csrf_token"]
        chosen = self.client.post(
            "/api/v1/auth/local/password",
            json={"new_password": NEW_PASSWORD},
            headers={CSRF_HEADER: pending},
        )
        assert chosen.status_code == 200, chosen.text
        me = self.client.get("/api/v1/auth/me").json()
        self.csrf = me["csrf_token"]
        self.actor = f"user:{me['user_id']}"

    def put(self, path: str, body: dict[str, Any]) -> httpx.Response:
        return self.client.put(path, json=body, headers={CSRF_HEADER: self.csrf})

    def post(self, path: str, body: dict[str, Any]) -> httpx.Response:
        return self.client.post(path, json=body, headers={CSRF_HEADER: self.csrf})

    def sign_in(self, *groups: str) -> httpx.Response:
        self.idp.claims["groups"] = list(groups)
        response = self.client.get("/api/v1/auth/login")
        assert response.status_code == 302, response.text
        query = self.idp.authorize(response.headers["location"])
        return self.client.get(
            "/api/v1/auth/callback", params={"state": query["state"], "code": self.idp.code}
        )

    def audit(self) -> list[tuple[str, str, dict[str, Any]]]:
        with Session(self.engine) as db:
            rows = db.scalars(select(AuditEvent).order_by(AuditEvent.id))
            return [(row.actor, row.action, row.details) for row in rows]

    def dump(self) -> str:
        with self.engine.connect() as connection:
            return " ".join(
                str(value)
                for table in ("app_setting", "app_secret", "audit_event")
                for row in connection.execute(text(f"SELECT * FROM {table}"))  # noqa: S608
                for value in row
            )


@pytest.fixture
def harness(
    migrated_engine: Engine, secret_key: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Harness]:
    monkeypatch.setattr(effective, "engine_provider", lambda: migrated_engine)
    harness = Harness(migrated_engine)
    yield harness
    harness.client.close()


# Identity provider


def test_saving_the_identity_provider(harness: Harness) -> None:
    harness.start()
    assert harness.client.get("/api/v1/settings/oidc").status_code == 404

    response = harness.put("/api/v1/settings/oidc", oidc_body())

    assert response.status_code == 200, response.text
    assert response.json() == {
        "source": "database",
        "public_url": PUBLIC_URL,
        "issuer": ISSUER,
        "client_id": CLIENT_ID,
        "client_secret": "configured",
        "scopes": "openid profile email",
        "roles_claim": "groups",
        "admin_groups": ["baluarte-admins"],
        "analyst_groups": ["baluarte-analysts"],
        "auditor_groups": [],
        "manager_groups": [],
        "finance_groups": [],
        "redirect_uri": f"{PUBLIC_URL}/api/v1/auth/callback",
        "preset": "generic",
        "require_mfa": False,
        "mfa_amr": ["mfa"],
        "acr_values": None,
        "totp_fallback": False,
    }
    assert harness.client.get("/api/v1/settings/oidc").json() == response.json()
    # The secret is sealed, never stored or audited in the clear.
    assert CLIENT_SECRET not in harness.dump()
    with Session(harness.engine) as db:
        sealed = db.get_one(StoredSecret, "oidc_client_secret")
        assert sealed.updated_by == harness.actor
    actor, action, details = harness.audit()[-1]
    assert (actor, action) == (harness.actor, "settings.oidc_updated")
    assert details["via"] == "settings"
    assert details["client_secret_replaced"] is True
    assert details["admin_groups"] == ["baluarte-admins"]


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"issuer": "http://idp.example.test"}, "issuer must be an https URL"),
        ({"public_url": "http://baluarte.example.test"}, "public_url must use https"),
        ({"public_url": "https://baluarte.example.test/app"}, "public_url must be an origin"),
        ({"scopes": "profile email"}, "scopes must include openid"),
        ({"admin_groups": [" "]}, "admin_groups must name at least one group"),
        ({"client_id": "  "}, "client_id must not be empty"),
        ({"clear_client_secret": True}, "not both"),
    ],
)
def test_invalid_identity_provider_settings(
    harness: Harness, overrides: dict[str, Any], message: str
) -> None:
    harness.start()

    response = harness.put("/api/v1/settings/oidc", oidc_body(**overrides))

    assert response.status_code == 422
    assert message in response.json()["detail"]


def test_shape_errors_are_422(harness: Harness) -> None:
    harness.start()

    assert harness.put("/api/v1/settings/oidc", oidc_body(admin_groups=[])).status_code == 422
    assert harness.put("/api/v1/settings/oidc", oidc_body(client_secret="")).status_code == 422


def test_the_secret_must_be_entered_again_for_a_new_issuer(harness: Harness) -> None:
    harness.start()
    harness.put("/api/v1/settings/oidc", oidc_body())

    kept = harness.put("/api/v1/settings/oidc", oidc_body(client_secret=None, client_id="other"))
    moved = harness.put(
        "/api/v1/settings/oidc", oidc_body(client_secret=None, issuer="https://other.example.test")
    )
    cleared = harness.put(
        "/api/v1/settings/oidc",
        oidc_body(
            client_secret=None, issuer="https://other.example.test", clear_client_secret=True
        ),
    )

    assert kept.status_code == 200
    assert kept.json()["client_secret"] == "configured"
    assert moved.status_code == 422
    assert "client secret again" in moved.json()["detail"]
    assert cleared.status_code == 200
    assert cleared.json()["client_secret"] == "not_set"


def test_secrets_need_the_key(harness: Harness, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("BALUARTE_SECRET_KEY_FILE")
    harness.start()

    with_secret = harness.put("/api/v1/settings/oidc", oidc_body())
    public_client = harness.put("/api/v1/settings/oidc", oidc_body(client_secret=None))

    assert with_secret.status_code == 409
    assert "BALUARTE_SECRET_KEY_FILE" in with_secret.json()["detail"]
    assert public_client.status_code == 200
    assert public_client.json()["client_secret"] == "not_set"


def test_discovery_test(harness: Harness) -> None:
    harness.start()

    ok = harness.post("/api/v1/settings/oidc/test", {"issuer": ISSUER})
    harness.idp.discovery["issuer"] = "https://elsewhere.example.test"
    mismatch = harness.post("/api/v1/settings/oidc/test", {"issuer": ISSUER})
    harness.idp.fail_with = httpx.ConnectError("refused")
    unreachable = harness.post("/api/v1/settings/oidc/test", {"issuer": ISSUER})
    invalid = harness.post("/api/v1/settings/oidc/test", {"issuer": "http://idp.example.test"})

    assert ok.json() == {
        "ok": True,
        "issuer": ISSUER,
        "authorization_endpoint": f"{ISSUER}/authorize",
        "scopes_supported": [],
        "error": None,
    }
    assert mismatch.json()["ok"] is False
    assert "must match" in mismatch.json()["error"]
    assert unreachable.json()["ok"] is False
    assert unreachable.json()["error"] == "The identity provider could not be reached"
    assert invalid.status_code == 422


# GitLab


def test_saving_gitlab(harness: Harness) -> None:
    harness.start()
    assert harness.client.get("/api/v1/settings/gitlab").status_code == 404

    response = harness.put("/api/v1/settings/gitlab", gitlab_body())

    assert response.status_code == 200, response.text
    assert response.json() == {
        "source": "database",
        "url": GITLAB_URL,
        "token": "configured",
        "timeout_seconds": 15.0,
        "sync_interval_minutes": 60,
    }
    assert GITLAB_TOKEN not in harness.dump()
    # The API and worker use it at once in this process, and within seconds elsewhere.
    settings = load_gitlab_settings()
    assert settings is not None
    assert (settings.url, settings.token, settings.source) == (GITLAB_URL, GITLAB_TOKEN, "database")
    actor, action, details = harness.audit()[-1]
    assert (actor, action) == (harness.actor, "settings.gitlab_updated")
    assert details == {
        "via": "settings",
        "url": GITLAB_URL,
        "timeout_seconds": 15.0,
        "sync_interval_minutes": 60,
        "token_replaced": True,
    }


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"url": "http://gitlab.example.test"}, "url must be an https URL"),
        ({"url": "https://root:pw@gitlab.example.test"}, "must not contain credentials"),
        ({"timeout_seconds": 0}, "timeout_seconds must be between 1 and 120"),
        ({"sync_interval_minutes": 5}, "sync_interval_minutes must be 0 (off)"),
        ({"token": None}, "A read_api token is required"),
    ],
)
def test_invalid_gitlab_settings(harness: Harness, overrides: dict[str, Any], message: str) -> None:
    harness.start()

    response = harness.put("/api/v1/settings/gitlab", gitlab_body(**overrides))

    assert response.status_code == 422
    assert message in response.json()["detail"]


def test_the_token_must_be_entered_again_for_a_new_url(harness: Harness) -> None:
    harness.start()
    harness.put("/api/v1/settings/gitlab", gitlab_body())

    same = harness.put("/api/v1/settings/gitlab", gitlab_body(token=None, sync_interval_minutes=0))
    moved = harness.put(
        "/api/v1/settings/gitlab", gitlab_body(token=None, url="https://other.example.test")
    )

    assert same.status_code == 200
    assert same.json()["sync_interval_minutes"] == 0
    assert moved.status_code == 422


def test_connection_test(harness: Harness) -> None:
    harness.start()
    harness.gitlab.json(
        "/user", body={"id": 1, "username": "root", "state": "active", "is_admin": True}
    )

    response = harness.post(
        "/api/v1/settings/gitlab/test", {"url": GITLAB_URL, "token": GITLAB_TOKEN}
    )

    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is True
    assert body["version"] == "17.5.1-ee"
    assert body["user"] == {"username": "root", "is_admin": True}
    assert body["token_scopes"] == ["read_api"]
    assert body["token_expires_at"] == "2027-06-30"
    assert {check["name"]: check["status"] for check in body["checks"]} == {
        "connectivity": "pass",
        "token": "pass",
        "user": "pass",  # an administrator, but the token is read_api only
        "group_visibility": "pass",
    }
    assert body["error"] is None
    assert harness.gitlab.requests[0].headers["PRIVATE-TOKEN"] == GITLAB_TOKEN
    # Testing stores nothing.
    assert harness.client.get("/api/v1/settings/gitlab").status_code == 404


def test_a_failed_connection_test(harness: Harness) -> None:
    harness.start()
    harness.gitlab.json("/version", status=401, body={"message": "401 Unauthorized"})

    body = harness.post(
        "/api/v1/settings/gitlab/test", {"url": GITLAB_URL, "token": GITLAB_TOKEN}
    ).json()

    assert body["ok"] is False
    assert body["error"]
    assert body["checks"][0]["status"] == "fail"


def test_the_stored_token_is_only_tested_against_its_url(harness: Harness) -> None:
    harness.start()
    harness.put("/api/v1/settings/gitlab", gitlab_body())

    stored = harness.post("/api/v1/settings/gitlab/test", {"url": GITLAB_URL, "token": None})
    elsewhere = harness.post(
        "/api/v1/settings/gitlab/test", {"url": "https://evil.example.test", "token": None}
    )

    assert stored.json()["ok"] is True
    assert harness.gitlab.requests[-1].headers["PRIVATE-TOKEN"] == GITLAB_TOKEN
    assert elsewhere.status_code == 422
    assert all(request.url.host == "gitlab.example.test" for request in harness.gitlab.requests)


# Precedence


def test_the_deployment_wins(
    harness: Harness, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    token = tmp_path / "token"
    token.write_text("deployment-token-value")
    monkeypatch.setenv("BALUARTE_GITLAB_URL", "https://deployed.example.test")
    monkeypatch.setenv("BALUARTE_GITLAB_TOKEN_FILE", str(token))
    harness.start()

    assert harness.client.get("/api/v1/settings/gitlab").json()["source"] == "deployment"
    refused = harness.put("/api/v1/settings/gitlab", gitlab_body())
    assert refused.status_code == 409
    assert refused.json() == {"detail": "GitLab settings are managed by the deployment"}

    monkeypatch.setenv("BALUARTE_OIDC_ISSUER", ISSUER)
    monkeypatch.setenv("BALUARTE_OIDC_CLIENT_ID", CLIENT_ID)
    monkeypatch.setenv("BALUARTE_OIDC_ADMIN_GROUPS", "admins")
    effective.invalidate()
    # The identity provider set by the deployment cannot be changed here.
    assert harness.put("/api/v1/settings/oidc", oidc_body()).status_code == 409


# Operating profile


def test_choosing_the_operating_profile(harness: Harness) -> None:
    harness.start()
    defaults = harness.client.get("/api/v1/compliance/profile")
    assert defaults.status_code == 200
    assert defaults.json()["configured"] is False

    refused = harness.put(
        "/api/v1/compliance/profile", profile_body(session_idle_minutes=60, require_review=False)
    )
    assert refused.status_code == 409
    assert refused.json()["detail"]["code"] == "below_minimum"
    assert [v["control_id"] for v in refused.json()["detail"]["violations"]] == [
        "session-idle",
        "change-review",
    ]

    saved = harness.put("/api/v1/compliance/profile", profile_body())

    assert saved.status_code == 200, saved.text
    assert saved.json()["frameworks"] == ["soc2"]
    assert saved.json()["updated_by"] == harness.actor
    assert [a for _, a, _ in harness.audit()][-2:] == [
        "settings.governance_updated",
        "settings.compliance_updated",
    ]


def test_sign_in_uses_the_stored_settings(harness: Harness) -> None:
    harness.start()
    harness.put("/api/v1/settings/oidc", oidc_body())

    harness.sign_in("baluarte-admins")

    token_request = next(r for r in harness.idp.requests if r.url.path == "/token")
    expected = base64.b64encode(f"{CLIENT_ID}:{CLIENT_SECRET}".encode()).decode()
    assert token_request.headers["Authorization"] == f"Basic {expected}"
    me = harness.client.get("/api/v1/auth/me").json()
    assert me["roles"] == ["admin"]


# Admin Settings page


def admin_client(harness: Harness, *roles: Role) -> TestClient:
    # Signed in through settings already in force; GET /settings reports them.
    harness.app.dependency_overrides[auth_settings] = lambda: make_settings()
    harness.app.dependency_overrides[current_principal] = lambda: Principal(
        user_id=1,
        subject="user-1",
        email=None,
        display_name=None,
        roles=frozenset(roles),
        session_id=1,
        session_expires_at=datetime(2030, 1, 1, tzinfo=UTC),
        csrf_token="csrf",
    )
    return harness.client


@pytest.mark.parametrize("role", [Role.ANALYST, Role.AUDITOR])
def test_only_admins_change_settings(harness: Harness, role: Role) -> None:
    client = admin_client(harness, role)

    assert client.get("/api/v1/settings/gitlab").status_code == 403
    assert client.put("/api/v1/settings/gitlab", json=gitlab_body()).status_code == 403
    assert client.delete("/api/v1/settings/gitlab").status_code == 403
    assert client.put("/api/v1/settings/oidc", json=oidc_body()).status_code == 403


def test_admins_change_and_disconnect_gitlab(harness: Harness) -> None:
    client = admin_client(harness, Role.ADMIN)
    assert client.get("/api/v1/settings/gitlab").status_code == 404

    saved = client.put("/api/v1/settings/gitlab", json=gitlab_body())
    tested = client.post("/api/v1/settings/gitlab/test", json={"url": GITLAB_URL})
    info = client.get("/api/v1/settings")

    assert saved.status_code == 200
    assert tested.json()["ok"] is True
    assert info.json()["gitlab"] == {
        "source": "database",
        "url": GITLAB_URL,
        "token": "configured",
        "timeout_seconds": 15.0,
        "sync_interval_minutes": 60,
    }
    assert info.json()["secret_key"] == "configured"

    assert client.delete("/api/v1/settings/gitlab").status_code == 204
    assert client.delete("/api/v1/settings/gitlab").status_code == 404
    assert load_gitlab_settings() is None
    with Session(harness.engine) as db:
        assert db.get(StoredSecret, "gitlab_token") is None
    actions = [(actor, action) for actor, action, _ in harness.audit()]
    assert actions == [
        ("user:1", "settings.gitlab_updated"),
        ("user:1", "settings.gitlab_disconnected"),
    ]
    assert harness.audit()[0][2]["via"] == "settings"


def test_admins_change_the_identity_provider(harness: Harness) -> None:
    client = admin_client(harness, Role.ADMIN)

    saved = client.put(
        "/api/v1/settings/oidc", json=oidc_body(auditor_groups=["audit"], manager_groups=["leads"])
    )
    read = client.get("/api/v1/settings/oidc")
    tested = client.post("/api/v1/settings/oidc/test", json={"issuer": ISSUER})

    assert saved.status_code == 200
    assert read.json()["auditor_groups"] == ["audit"]
    assert read.json()["manager_groups"] == ["leads"]
    assert tested.json()["ok"] is True
    assert harness.audit()[-1][:2] == ("user:1", "settings.oidc_updated")


def test_the_identity_providers_mfa_settings_are_stored(harness: Harness) -> None:
    client = admin_client(harness, Role.ADMIN)

    default = client.put("/api/v1/settings/oidc", json=oidc_body())
    assert default.json()["preset"] == "generic"
    assert default.json()["require_mfa"] is False
    assert default.json()["acr_values"] is None

    saved = client.put("/api/v1/settings/oidc", json=oidc_body(preset="auth0", require_mfa=True))
    read = client.get("/api/v1/settings/oidc").json()

    assert saved.status_code == 200, saved.text
    assert read["preset"] == "auth0"
    assert read["require_mfa"] is True
    assert read["mfa_amr"] == ["mfa"]
    assert read["acr_values"] == "http://schemas.openid.net/pape/policies/2007/06/multi-factor"
    details = harness.audit()[-1][2]
    assert details["preset"] == "auth0" and details["require_mfa"] is True

    custom = client.put(
        "/api/v1/settings/oidc",
        json=oidc_body(preset="okta", mfa_amr=["hwk", " otp "], acr_values="phrh"),
    ).json()
    assert custom["mfa_amr"] == ["hwk", "otp"]
    assert custom["acr_values"] == "phrh"
    refused = client.put("/api/v1/settings/oidc", json=oidc_body(mfa_amr=["has space"]))
    assert refused.status_code == 422

    totp_on = client.put(
        "/api/v1/settings/oidc", json=oidc_body(require_mfa=True, totp_fallback=True)
    )
    assert totp_on.status_code == 200, totp_on.text
    assert client.get("/api/v1/settings/oidc").json()["totp_fallback"] is True
    assert harness.audit()[-1][2]["totp_fallback"] is True


def test_built_in_totp_needs_the_secret_key(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = admin_client(harness, Role.ADMIN)
    monkeypatch.delenv("BALUARTE_SECRET_KEY_FILE")

    refused = client.put(
        "/api/v1/settings/oidc", json=oidc_body(require_mfa=True, totp_fallback=True)
    )

    assert refused.status_code == 409
    assert "BALUARTE_SECRET_KEY_FILE" in refused.json()["detail"]


# Stored secrets


def test_a_stored_secret_needs_the_same_key(
    harness: Harness, secret_key: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    harness.start()
    harness.put("/api/v1/settings/gitlab", gitlab_body())
    write_key(secret_key)
    effective.invalidate()

    with pytest.raises(SecretUnavailable, match="key that is not configured"):
        load_gitlab_settings()


def test_rotating_the_key(
    harness: Harness,
    secret_key: Path,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    harness.start()
    harness.put("/api/v1/settings/gitlab", gitlab_body())
    with Session(harness.engine) as db:
        user = AppUser(issuer="https://idp.example.test", subject="ada")
        db.add(user)
        db.flush()
        box = load_secret_box()
        assert box is not None
        started = mfa.start_enrollment(db, box, user)
        assert started is not None
        db.commit()
    previous = tmp_path / "previous-key"
    previous.write_text(secret_key.read_text())
    write_key(secret_key)
    monkeypatch.setenv("BALUARTE_SECRET_KEY_PREVIOUS_FILE", str(previous))
    database_env(monkeypatch, harness.engine, tmp_path)

    assert cli.reencrypt_secrets([]) == 0
    assert "Re-encrypted 1 of 1 stored secrets and 1 authenticator secrets" in (
        capsys.readouterr().out
    )
    assert harness.audit()[-1][2]["authenticators"] == 1

    monkeypatch.delenv("BALUARTE_SECRET_KEY_PREVIOUS_FILE")
    effective.invalidate()
    settings = load_gitlab_settings()
    assert settings is not None
    assert settings.token == GITLAB_TOKEN
    current = load_secret_box()
    assert current is not None
    with Session(harness.engine) as db:
        row = db.scalars(select(UserTotp)).one()
        assert row.key_id == current.key_id
        assert mfa.reseal(db, current) == 0


def database_env(monkeypatch: pytest.MonkeyPatch, engine: Engine, tmp_path: Path) -> None:
    url = engine.url
    password = tmp_path / "db-password"
    password.write_text(url.password or "")
    monkeypatch.setenv(
        "BALUARTE_DATABASE_URL",
        f"postgresql://{url.username}@{url.host}:{url.port}/{url.database}",
    )
    monkeypatch.setenv("BALUARTE_DATABASE_PASSWORD_FILE", str(password))
