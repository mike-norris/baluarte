"""Local accounts and the built-in administrator (docs/SIGN_IN.md), against PostgreSQL."""

from collections.abc import Iterator
from datetime import datetime, timedelta
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from oidc_fake import PUBLIC_URL, make_settings
from sqlalchemy import Engine, select, update
from sqlalchemy.orm import Session

from baluarte.api.v1 import auth as auth_api
from baluarte.api.v1.local_auth import REFUSED, SIGN_IN_HEADER
from baluarte.auth import local, passwords
from baluarte.auth.dependencies import CSRF_HEADER, auth_settings, database_engine
from baluarte.auth.roles import Role
from baluarte.auth.sessions import utcnow
from baluarte.auth.settings import AuthSettings, mfa_policy
from baluarte.compliance.posture import CHECKS
from baluarte.configuration.crypto import SecretBox
from baluarte.configuration.setup import setup_complete
from baluarte.db.models import AppUser, AuditEvent, LocalAccount, SetupState, UserSession
from baluarte.main import create_app
from baluarte.workspaces import default_workspace_id

pytestmark = pytest.mark.db

NEW_PASSWORD = "correct-horse-battery-staple"


class Harness:
    def __init__(self, engine: Engine, settings: AuthSettings) -> None:
        self.engine = engine
        app = create_app()
        app.dependency_overrides[auth_settings] = lambda: settings
        app.dependency_overrides[database_engine] = lambda: engine
        self.client = TestClient(app, base_url=PUBLIC_URL, follow_redirects=False)

    def login(self, username: str, password: str, **headers: str) -> httpx.Response:
        return self.client.post(
            "/api/v1/auth/local/login",
            json={"username": username, "password": password},
            headers={SIGN_IN_HEADER: "1"} | headers,
        )

    def choose(self, password: str) -> httpx.Response:
        csrf = self.client.get("/api/v1/auth/local/password").json()["csrf_token"]
        return self.client.post(
            "/api/v1/auth/local/password",
            json={"new_password": password},
            headers={CSRF_HEADER: csrf},
        )

    def admin(self) -> None:
        """The built-in administrator, signed in with its new password."""
        with Session(self.engine) as db:
            local.ensure_builtin_admin(db)
            db.commit()
        assert self.login("admin", local.BUILTIN_PASSWORD).status_code == 200
        assert self.choose(NEW_PASSWORD).status_code == 200

    def account(self, username: str, *roles: Role, must_change: bool = False) -> int:
        with Session(self.engine) as db:
            _, user = local.create_account(
                db,
                username,
                NEW_PASSWORD,
                {default_workspace_id(db): roles} if roles else {},
                must_change=must_change,
            )
            db.commit()
            return user.id

    def audit(self) -> list[tuple[str, str, dict[str, Any]]]:
        with Session(self.engine) as db:
            rows = db.scalars(select(AuditEvent).order_by(AuditEvent.id))
            return [(row.actor, row.action, row.details) for row in rows]


@pytest.fixture
def harness(migrated_engine: Engine) -> Iterator[Harness]:
    harness = Harness(migrated_engine, make_settings(issuer="", client_id=""))
    yield harness
    harness.client.close()


# Passwords


def test_passwords_are_hashed_and_verified() -> None:
    stored = passwords.hash_password(NEW_PASSWORD)

    assert stored.startswith("scrypt$")
    assert NEW_PASSWORD not in stored
    assert passwords.verify_password(NEW_PASSWORD, stored)
    assert not passwords.verify_password("wrong-password-here", stored)
    assert not passwords.verify_password(NEW_PASSWORD, None)
    assert not passwords.verify_password(NEW_PASSWORD, "md5$abc")
    assert passwords.hash_password(NEW_PASSWORD) != stored


@pytest.mark.parametrize(
    ("password", "problem"),
    [
        ("short-one", "at least 12"),
        ("password1234", "too common"),
        ("aaaaaaaaaaaaaaa", "too common"),
        ("my-ada-password", "username"),
        (NEW_PASSWORD, None),
    ],
)
def test_password_rules(password: str, problem: str | None) -> None:
    found = passwords.password_problem(password, "ada")
    assert (found is None) if problem is None else (problem in (found or ""))


# The built-in administrator


def test_the_built_in_administrator_is_created_once_on_a_fresh_install(
    migrated_engine: Engine,
) -> None:
    with Session(migrated_engine) as db:
        assert local.ensure_builtin_admin(db) is True
        db.commit()
        account = db.scalars(select(LocalAccount)).one()
        assert (account.username, account.builtin, account.must_change_password) == (
            "admin",
            True,
            True,
        )
        assert local.workspace_roles(db, account.user_id) == {
            default_workspace_id(db): frozenset({Role.ADMIN})
        }
        assert local.ensure_builtin_admin(db) is False
        # Deleted, it never comes back.
        db.delete(account)
        db.commit()
        assert local.ensure_builtin_admin(db) is False
        assert db.get_one(SetupState, 1).builtin_admin_created_at is not None


def test_an_upgraded_deployment_with_users_gets_no_built_in_administrator(
    migrated_engine: Engine,
) -> None:
    with Session(migrated_engine) as db:
        db.add(AppUser(issuer="https://idp.example.test", subject="ada"))
        db.commit()
        assert local.ensure_builtin_admin(db) is False
        assert db.scalars(select(LocalAccount)).all() == []


def test_the_default_password_only_leads_to_choosing_a_new_one(harness: Harness) -> None:
    with Session(harness.engine) as db:
        local.ensure_builtin_admin(db)
        db.commit()
    assert harness.client.get("/api/v1/auth/methods").json() == {
        "provider": False,
        "local": True,
        "github": False,
    }

    signed = harness.login("Admin", local.BUILTIN_PASSWORD)

    assert signed.status_code == 200
    assert signed.json() == {"next": "/change-password"}

    def last_login() -> datetime | None:
        with Session(harness.engine) as db:
            return db.scalars(select(AppUser.last_login_at)).one()

    # Not signed in yet: the sign-in counts once a new password is chosen.
    assert last_login() is None
    # Nothing else is reachable until a new password is chosen.
    assert harness.client.get("/api/v1/auth/me").status_code == 401
    assert harness.client.get("/api/v1/auth/local/password").json()["username"] == "admin"
    assert harness.choose(local.BUILTIN_PASSWORD).status_code == 422
    assert harness.choose("admin-password-2026").status_code == 422

    chosen = harness.choose(NEW_PASSWORD)

    assert chosen.status_code == 200
    assert chosen.json() == {"next": "/"}
    assert last_login() is not None
    me = harness.client.get("/api/v1/auth/me").json()
    assert me["roles"] == ["admin"]
    assert me["local_account"] is True
    assert me["builtin_admin_enabled"] is True
    actions = [action for _, action, _ in harness.audit()]
    assert actions == [
        "auth.password_change_required",
        "auth.password_changed",
        "auth.login",
        "setup.completed",
    ]
    with Session(harness.engine) as db:
        assert setup_complete(db)
        assert db.scalars(select(LocalAccount)).one().must_change_password is False
    # The old password no longer works; the new one signs straight in.
    harness.client.cookies.clear()
    assert harness.login("admin", local.BUILTIN_PASSWORD).status_code == 401
    assert harness.login("admin", NEW_PASSWORD).json() == {"next": "/"}


def test_the_compliance_profile_flags_the_built_in_administrator(harness: Harness) -> None:
    harness.admin()
    with Session(harness.engine) as db:
        assert CHECKS["builtin-admin"](db, None).status == "not_met"  # type: ignore[arg-type]
        db.execute(update(LocalAccount).values(disabled_at=utcnow()))
        db.commit()
        assert CHECKS["builtin-admin"](db, None).status == "met"  # type: ignore[arg-type]


# Signing in


def test_every_refusal_gets_the_same_answer(harness: Harness) -> None:
    ada = harness.account("ada", Role.ANALYST)
    harness.account("bea", Role.ANALYST)
    with Session(harness.engine) as db:
        db.execute(
            update(LocalAccount).where(LocalAccount.username == "bea").values(disabled_at=utcnow())
        )
        db.commit()

    refusals = [
        harness.login("nobody", NEW_PASSWORD),
        harness.login("ada", "not-the-password"),
        harness.login("bea", NEW_PASSWORD),
    ]

    assert {(r.status_code, r.json()["detail"]) for r in refusals} == {(401, REFUSED)}
    # An unknown username is logged, never audited.
    assert [(actor, details["reason"]) for actor, _, details in harness.audit()] == [
        (f"user:{ada}", "wrong_password"),
        (f"user:{ada + 1}", "disabled"),
    ]


def test_five_wrong_passwords_lock_the_account(harness: Harness) -> None:
    harness.account("ada", Role.ANALYST)

    for _ in range(local.MAX_FAILURES):
        assert harness.login("ada", "not-the-password").status_code == 401
    assert harness.login("ada", NEW_PASSWORD).status_code == 401

    with Session(harness.engine) as db:
        account = db.scalars(select(LocalAccount)).one()
        assert account.locked_until is not None
        account.locked_until = utcnow() - timedelta(seconds=1)
        db.commit()
    assert harness.login("ada", NEW_PASSWORD).status_code == 200
    reasons = [details["reason"] for _, _, details in harness.audit()[:-1]]
    assert reasons == ["wrong_password"] * 4 + ["locked", "locked"]


def test_sign_in_needs_the_header_and_the_same_origin(harness: Harness) -> None:
    harness.account("ada", Role.ANALYST)

    no_header = harness.client.post(
        "/api/v1/auth/local/login", json={"username": "ada", "password": NEW_PASSWORD}
    )
    elsewhere = harness.login("ada", NEW_PASSWORD, Origin="https://evil.example.test")

    assert no_header.status_code == 403
    assert elsewhere.status_code == 403
    assert harness.login("ada", NEW_PASSWORD, Origin=PUBLIC_URL).status_code == 200


def test_an_account_without_a_role_cannot_sign_in(harness: Harness) -> None:
    harness.account("ada")

    refused = harness.login("ada", NEW_PASSWORD)

    assert refused.status_code == 403
    assert harness.audit()[-1][2]["reason"] == "no_mapped_role"


def test_a_session_is_like_any_other(harness: Harness) -> None:
    harness.account("ada", Role.ANALYST, Role.AUDITOR)

    assert harness.login(
        "ada",
        NEW_PASSWORD,
    ).json() == {"next": "/"}

    me = harness.client.get("/api/v1/auth/me").json()
    assert me["roles"] == ["analyst", "auditor"]
    assert me["local_account"] is True
    assert me["builtin_admin_enabled"] is None
    login = harness.audit()[-1]
    assert login[1] == "auth.login"
    assert login[2]["method"] == "local"
    # Not an administrator: setup stays open.
    with Session(harness.engine) as db:
        assert not setup_complete(db)


def test_require_mfa_sends_local_accounts_to_the_authenticator(
    migrated_engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    box = SecretBox(bytes(range(32)))
    monkeypatch.setattr(auth_api, "secret_box", lambda: box)
    settings = make_settings(issuer="", client_id="", mfa=mfa_policy("generic", True))
    harness = Harness(migrated_engine, settings)
    harness.account("ada", Role.ANALYST)
    harness.account("bea", Role.ANALYST, must_change=True)

    assert harness.login("ada", NEW_PASSWORD).json() == {"next": "/mfa"}
    assert harness.client.get("/api/v1/auth/me").status_code == 401
    assert harness.client.get("/api/v1/auth/mfa").json()["enrolled"] is False

    harness.client.cookies.clear()
    assert harness.login("bea", NEW_PASSWORD).json() == {"next": "/change-password"}
    assert harness.choose("another-long-passphrase").json() == {"next": "/mfa"}
    with Session(migrated_engine) as db:
        pending = db.scalars(select(UserSession).where(UserSession.revoked_at.is_(None))).all()
        assert {(s.mfa_pending, s.password_pending) for s in pending} == {(True, False)}

    monkeypatch.setattr(auth_api, "secret_box", lambda: None)
    harness.client.cookies.clear()
    assert harness.login("ada", NEW_PASSWORD).status_code == 503
    harness.client.close()


def test_return_to_is_kept_through_the_password_change(harness: Harness) -> None:
    harness.account("ada", Role.ANALYST, must_change=True)

    signed = harness.client.post(
        "/api/v1/auth/local/login",
        json={"username": "ada", "password": NEW_PASSWORD, "return_to": "/findings?open=1"},
        headers={SIGN_IN_HEADER: "1"},
    )
    assert signed.json() == {"next": "/change-password?return_to=%2Ffindings%3Fopen%3D1"}
    csrf = harness.client.get("/api/v1/auth/local/password").json()["csrf_token"]
    chosen = harness.client.post(
        "/api/v1/auth/local/password",
        json={"new_password": "another-long-passphrase", "return_to": "https://evil.test/"},
        headers={CSRF_HEADER: csrf},
    )
    assert chosen.json() == {"next": "/"}


# Changing one's own password


def test_changing_your_own_password_ends_your_other_sessions(
    migrated_engine: Engine, harness: Harness
) -> None:
    harness.account("ada", Role.ANALYST)
    other = Harness(migrated_engine, make_settings(issuer="", client_id=""))
    assert other.login("ada", NEW_PASSWORD).status_code == 200
    assert harness.login("ada", NEW_PASSWORD).status_code == 200
    csrf = harness.client.get("/api/v1/auth/me").json()["csrf_token"]

    def change(current: str, new: str) -> httpx.Response:
        return harness.client.post(
            "/api/v1/auth/password",
            json={"current_password": current, "new_password": new},
            headers={CSRF_HEADER: csrf},
        )

    assert change("not-the-password", "another-long-passphrase").status_code == 400
    assert change(NEW_PASSWORD, "short").status_code == 422
    assert change(NEW_PASSWORD, "another-long-passphrase").status_code == 204

    assert harness.client.get("/api/v1/auth/me").status_code == 200
    assert other.client.get("/api/v1/auth/me").status_code == 401
    assert harness.audit()[-1][1:] == (
        "auth.password_changed",
        {"forced": False, "builtin": False},
    )
    other.client.close()


def test_the_sandbox_has_no_local_sign_in(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    harness.account("ada", Role.ANALYST)
    monkeypatch.setenv("BALUARTE_SANDBOX", "true")

    assert harness.login("ada", NEW_PASSWORD).status_code == 404
    assert harness.client.get("/api/v1/auth/methods").json() == {
        "provider": False,
        "local": False,
        "github": False,
    }
