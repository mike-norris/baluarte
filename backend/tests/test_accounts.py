"""Managing local accounts (docs/SIGN_IN.md), against PostgreSQL."""

from collections.abc import Iterator
from typing import Any

import httpx
import pytest
from oidc_fake import make_settings
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session
from test_local_accounts import NEW_PASSWORD, Harness

from baluarte.auth import local
from baluarte.auth.dependencies import CSRF_HEADER
from baluarte.auth.roles import Role, without_covered
from baluarte.db.models import AppUser, AuditEvent, LocalAccount, Workspace
from baluarte.workspaces import default_workspace_id

pytestmark = pytest.mark.db

TEMPORARY = "temporary-passphrase-1"


class Admin(Harness):
    """The built-in administrator, signed in, managing accounts."""

    def __init__(self, engine: Engine, admin_groups: bool = False) -> None:
        # Without an identity provider, its administrator groups do not count.
        settings = make_settings() if admin_groups else make_settings(issuer="", client_id="")
        super().__init__(engine, settings)
        self.admin()
        self.csrf = self.client.get("/api/v1/auth/me").json()["csrf_token"]
        with Session(engine) as db:
            self.admin_id = db.scalars(select(LocalAccount.user_id)).one()

    def call(self, method: str, path: str, body: Any = None) -> httpx.Response:
        return self.client.request(
            method, f"/api/v1/accounts{path}", json=body, headers={CSRF_HEADER: self.csrf}
        )

    def create(self, username: str, *roles: str, **extra: Any) -> httpx.Response:
        return self.call(
            "POST",
            "",
            {"username": username, "password": TEMPORARY, "roles": {"default": list(roles)}}
            | extra,
        )


@pytest.fixture
def admin(migrated_engine: Engine) -> Iterator[Admin]:
    harness = Admin(migrated_engine)
    yield harness
    harness.client.close()


def signed_in(engine: Engine, username: str, password: str) -> Harness:
    other = Harness(engine, make_settings(issuer="", client_id=""))
    assert other.login(username, password).status_code == 200
    return other


def test_an_administrator_creates_an_account_with_a_temporary_password(admin: Admin) -> None:
    created = admin.create("Ada", "analyst", "auditor", display_name="Ada L", email="ada@x.test")

    assert created.status_code == 201, created.text
    body = created.json()
    assert (body["username"], body["display_name"], body["email"]) == ("ada", "Ada L", "ada@x.test")
    assert body["roles"] == {"default": ["analyst", "auditor"]}
    assert (body["must_change_password"], body["disabled"], body["builtin"]) == (
        True,
        False,
        False,
    )
    action, details = admin.audit()[-1][1:]
    assert action == "accounts.created"
    assert details == {"username": "ada", "roles": {"default": ["analyst", "auditor"]}}
    with Session(admin.engine) as db:
        dumped = str([e.details for e in db.scalars(select(AuditEvent))])
        assert TEMPORARY not in dumped

    # The person chooses their own password at their first sign-in.
    other = Harness(admin.engine, make_settings(issuer="", client_id=""))
    assert other.login("ADA", TEMPORARY).json() == {"next": "/change-password"}
    other.client.close()

    listed = admin.call("GET", "").json()
    assert [row["username"] for row in listed["accounts"]] == ["ada", "admin"]
    assert listed["provider_admins"] is False


@pytest.mark.parametrize(
    ("body", "status"),
    [
        ({"password": "short"}, 422),
        ({"password": "my-ada-password-1"}, 422),
        ({"username": "has space"}, 422),
        ({"roles": {"nowhere": ["admin"]}}, 422),
        ({"roles": {"default": ["owner"]}}, 422),
        ({"username": "ADMIN"}, 409),
    ],
)
def test_creating_checks_the_request(admin: Admin, body: dict[str, Any], status: int) -> None:
    request = {"username": "ada", "password": TEMPORARY, "roles": {"default": ["analyst"]}}
    assert admin.call("POST", "", request | body).status_code == status


def test_only_deployment_administrators_manage_accounts(admin: Admin) -> None:
    admin.create("ada", "analyst")
    analyst = signed_in(admin.engine, "ada", TEMPORARY)
    analyst.choose(NEW_PASSWORD)

    assert analyst.client.get("/api/v1/accounts").status_code == 403
    analyst.client.close()


def test_new_roles_replace_the_old_and_end_the_accounts_sessions(admin: Admin) -> None:
    user_id = admin.create("ada", "analyst").json()["user_id"]
    with Session(admin.engine) as db:
        db.add(Workspace(slug="acme", name="Acme"))
        db.commit()
    other = signed_in(admin.engine, "ada", TEMPORARY)

    changed = admin.call(
        "PATCH", f"/{user_id}", {"roles": {"default": ["auditor"], "acme": ["manager"]}}
    )

    assert changed.status_code == 200, changed.text
    assert changed.json()["roles"] == {"acme": ["manager"], "default": ["auditor"]}
    assert other.client.get("/api/v1/auth/local/password").status_code == 401
    details = admin.audit()[-1][2]
    assert details["roles"]["before"] == {"default": ["analyst"]}
    assert details["sessions_ended"] == 1
    # Nothing changed: nothing recorded.
    count = len(admin.audit())
    admin.call("PATCH", f"/{user_id}", {"roles": {"acme": ["manager"], "default": ["auditor"]}})
    assert len(admin.audit()) == count
    other.client.close()


def test_administrator_includes_every_role_but_finance(admin: Admin) -> None:
    every = ["admin", "analyst", "auditor", "manager", "finance"]
    created = admin.call(
        "POST", "", {"username": "ada", "password": TEMPORARY, "roles": {"default": every}}
    )
    assert created.status_code == 201, created.text
    assert created.json()["roles"] == {"default": ["admin", "finance"]}
    assert admin.audit()[-1][2]["roles"] == {"default": ["admin", "finance"]}

    changed = admin.call(
        "PATCH", f"/{created.json()['user_id']}", {"roles": {"default": ["admin", "auditor"]}}
    )
    assert changed.json()["roles"] == {"default": ["admin"]}


def test_only_administrator_covers_other_roles() -> None:
    assert without_covered(Role) == [Role.ADMIN, Role.FINANCE]
    assert without_covered([Role.ANALYST, Role.AUDITOR, Role.MANAGER, Role.FINANCE]) == [
        Role.ANALYST,
        Role.AUDITOR,
        Role.FINANCE,
        Role.MANAGER,
    ]


def test_a_reset_sets_a_temporary_password_and_unlocks(admin: Admin) -> None:
    user_id = admin.create("ada", "analyst").json()["user_id"]
    for _ in range(local.MAX_FAILURES):
        admin.login("ada", "not-the-password")
    with Session(admin.engine) as db:
        assert db.get_one(LocalAccount, user_id).locked_until is not None

    assert admin.call("POST", f"/{user_id}/password", {"password": "short"}).status_code == 422
    reset = admin.call("POST", f"/{user_id}/password", {"password": "another-temporary-one"})

    assert reset.status_code == 204
    with Session(admin.engine) as db:
        account = db.get_one(LocalAccount, user_id)
        assert account.locked_until is None and account.must_change_password
    assert admin.audit()[-1][1] == "accounts.password_reset"
    own = admin.call("POST", f"/{admin.admin_id}/password", {"password": TEMPORARY})
    assert own.status_code == 403


def test_a_disabled_account_cannot_sign_in_until_enabled(admin: Admin) -> None:
    user_id = admin.create("ada", "analyst").json()["user_id"]
    other = signed_in(admin.engine, "ada", TEMPORARY)

    disabled = admin.call("POST", f"/{user_id}/disable")

    assert disabled.status_code == 200 and disabled.json()["disabled"] is True
    assert other.client.get("/api/v1/auth/local/password").status_code == 401
    assert admin.audit()[-1][1:] == ("accounts.disabled", {"sessions_ended": 1})
    assert other.login("ada", TEMPORARY).status_code == 401

    assert admin.call("POST", f"/{user_id}/enable").json()["disabled"] is False
    assert other.login("ada", TEMPORARY).status_code == 200
    other.client.close()


def test_nobody_disables_or_deletes_their_own_account(admin: Admin) -> None:
    assert admin.call("POST", f"/{admin.admin_id}/disable").status_code == 403
    assert admin.call("DELETE", f"/{admin.admin_id}").status_code == 403


def test_the_last_local_administrator_stays(admin: Admin) -> None:
    ada = admin.create("ada", "admin").json()["user_id"]
    assert admin.call("POST", f"/{ada}/disable").status_code == 200

    # The built-in admin is now the only enabled local administrator; ada, enabled again,
    # cannot take its role away from it, nor can it lose its own.
    assert admin.call("POST", f"/{ada}/enable").status_code == 200
    bea = admin.create("bea", "admin").json()["user_id"]
    assert admin.call("DELETE", f"/{bea}").status_code == 204
    assert admin.call("PATCH", f"/{admin.admin_id}", {"roles": {}}).status_code == 200
    refused = admin.call("PATCH", f"/{ada}", {"roles": {"default": ["analyst"]}})
    assert refused.status_code == 409
    assert "last enabled local administrator" in refused.json()["detail"]
    with Session(admin.engine) as db:
        assert local.workspace_roles(db, ada) == {default_workspace_id(db): frozenset({Role.ADMIN})}
    assert admin.call("POST", f"/{ada}/disable").status_code == 409
    assert admin.call("DELETE", f"/{ada}").status_code == 409


def test_a_provider_administrator_group_lifts_the_guard(migrated_engine: Engine) -> None:
    admin = Admin(migrated_engine, admin_groups=True)
    ada = admin.create("ada", "admin").json()["user_id"]
    assert admin.call("PATCH", f"/{admin.admin_id}", {"roles": {}}).status_code == 200

    assert admin.call("GET", "").json()["provider_admins"] is True
    assert admin.call("DELETE", f"/{ada}").status_code == 204
    admin.client.close()


def test_deleting_keeps_the_user_and_frees_the_username(admin: Admin) -> None:
    ada = admin.create("ada", "analyst").json()["user_id"]
    other = signed_in(admin.engine, "ada", TEMPORARY)

    assert admin.call("DELETE", f"/{ada}").status_code == 204

    assert other.client.get("/api/v1/auth/local/password").status_code == 401
    assert admin.call("DELETE", f"/{ada}").status_code == 404
    with Session(admin.engine) as db:
        assert db.get(AppUser, ada) is not None
    assert admin.audit()[-1][1:] == (
        "accounts.deleted",
        {"username": "ada", "builtin": False, "sessions_ended": 1},
    )
    again = admin.create("ada", "analyst").json()["user_id"]
    assert again != ada
    other.client.close()


def test_deleting_the_built_in_administrator(admin: Admin) -> None:
    admin.create("ada", "admin")
    other = signed_in(admin.engine, "ada", TEMPORARY)
    other.choose(NEW_PASSWORD)
    csrf = other.client.get("/api/v1/auth/me").json()["csrf_token"]

    deleted = other.client.delete(f"/api/v1/accounts/{admin.admin_id}", headers={CSRF_HEADER: csrf})

    assert deleted.status_code == 204
    with Session(admin.engine) as db:
        assert not local.builtin_admin_enabled(db)
        assert local.ensure_builtin_admin(db) is False
    assert other.client.get("/api/v1/auth/me").json()["builtin_admin_enabled"] is False
    other.client.close()


def test_the_sandbox_has_no_account_management(
    admin: Admin, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("BALUARTE_SANDBOX", "true")
    assert admin.call("GET", "").status_code in (401, 404)
