"""Local accounts: password sign-in, lockout, password changes and the built-in administrator
(docs/SIGN_IN.md)."""

import secrets
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import timedelta
from typing import Literal

from sqlalchemy import delete, exists, select
from sqlalchemy.orm import Session

from baluarte.auth.passwords import hash_password, verify_password
from baluarte.auth.roles import Role
from baluarte.auth.sessions import utcnow
from baluarte.db.models import (
    LOCAL_ISSUER,
    AppUser,
    LocalAccount,
    LocalRole,
    SetupState,
)
from baluarte.workspaces import ALL_WORKSPACES, default_workspace_id

# Local roles span workspaces; read and replaced whole, whichever workspace a request acts in.
EVERY_WORKSPACE = {ALL_WORKSPACES: True}

MAX_FAILURES = 5
LOCKOUT = timedelta(minutes=15)

BUILTIN_USERNAME = "admin"
# Documented, and accepted only until it is changed at the first sign-in.
BUILTIN_PASSWORD = "adminO123"  # noqa: S105 - the documented first-sign-in password

Outcome = Literal["ok", "unknown", "wrong_password", "locked", "disabled"]


@dataclass(frozen=True)
class Attempt:
    outcome: Outcome
    account: LocalAccount | None = None
    user: AppUser | None = None


def normalise(username: str) -> str:
    return username.strip().lower()


def find(db: Session, username: str, lock: bool = False) -> tuple[LocalAccount, AppUser] | None:
    query = (
        select(LocalAccount, AppUser)
        .join(AppUser, AppUser.id == LocalAccount.user_id)
        .where(LocalAccount.username == normalise(username))
    )
    row = db.execute(query.with_for_update(of=LocalAccount) if lock else query).one_or_none()
    return None if row is None else (row[0], row[1])


def authenticate(db: Session, username: str, password: str) -> Attempt:
    """Check a password, counting failures towards the lockout. Every outcome but ``ok`` gets
    the same answer from the API, so it never tells which part was wrong."""
    found = find(db, username, lock=True)
    if found is None:
        verify_password(password, None)
        return Attempt("unknown")
    account, user = found
    now = utcnow()
    if account.locked_until is not None and account.locked_until > now:
        verify_password(password, None)
        return Attempt("locked", account, user)
    if not verify_password(password, account.password_hash):
        account.failed_attempts += 1
        if account.failed_attempts >= MAX_FAILURES:
            account.failed_attempts = 0
            account.locked_until = now + LOCKOUT
            return Attempt("locked", account, user)
        return Attempt("wrong_password", account, user)
    if account.disabled_at is not None:
        return Attempt("disabled", account, user)
    account.failed_attempts = 0
    account.locked_until = None
    # A sign-in that must first choose a password counts once it has (``choose_password``).
    if not account.must_change_password:
        user.last_login_at = now
    return Attempt("ok", account, user)


def set_password(account: LocalAccount, password: str, *, must_change: bool) -> None:
    account.password_hash = hash_password(password)
    account.must_change_password = must_change
    account.password_changed_at = utcnow()
    account.failed_attempts = 0
    account.locked_until = None


def workspace_roles(db: Session, user_id: int) -> dict[int, frozenset[Role]]:
    held: dict[int, set[Role]] = {}
    for workspace_id, role in db.execute(
        select(LocalRole.workspace_id, LocalRole.role)
        .where(LocalRole.user_id == user_id)
        .execution_options(**EVERY_WORKSPACE)
    ):
        held.setdefault(workspace_id, set()).add(Role(role))
    return {workspace_id: frozenset(roles) for workspace_id, roles in held.items()}


def create_account(
    db: Session,
    username: str,
    password: str,
    roles: Mapping[int, Iterable[Role]],
    *,
    display_name: str | None = None,
    email: str | None = None,
    must_change: bool = True,
    builtin: bool = False,
) -> tuple[LocalAccount, AppUser]:
    """A new local account. Its subject is random and permanent, so a rename never changes whose
    records are whose."""
    name = normalise(username)
    user = AppUser(
        issuer=LOCAL_ISSUER,
        subject=secrets.token_hex(16),
        email=email,
        display_name=display_name or name,
        username=name,
    )
    db.add(user)
    db.flush()
    account = LocalAccount(
        user_id=user.id,
        username=name,
        password_hash=hash_password(password),
        must_change_password=must_change,
        builtin=builtin,
    )
    db.add(account)
    db.flush()
    set_roles(db, user.id, roles)
    return account, user


def any_enabled(db: Session) -> bool:
    return bool(db.scalar(select(exists().where(LocalAccount.disabled_at.is_(None)))))


def builtin_admin_enabled(db: Session) -> bool:
    return bool(
        db.scalar(
            select(
                exists().where(LocalAccount.builtin.is_(True), LocalAccount.disabled_at.is_(None))
            )
        )
    )


def ensure_builtin_admin(db: Session) -> bool:
    """Create the built-in administrator on a fresh install: once, and only while the database
    has no users. True when it was created now."""
    state = db.get(SetupState, 1, with_for_update=True)
    if state is None or state.builtin_admin_created_at is not None:
        return False
    if db.scalar(select(exists().where(AppUser.id.is_not(None)))):
        return False
    create_account(
        db,
        BUILTIN_USERNAME,
        BUILTIN_PASSWORD,
        {default_workspace_id(db): [Role.ADMIN]},
        display_name="Built-in administrator",
        builtin=True,
    )
    state.builtin_admin_created_at = utcnow()
    return True


class LastAdministrator(Exception):
    """The change would leave no way for an administrator to sign in (HTTP 409)."""


def set_roles(db: Session, user_id: int, roles: Mapping[int, Iterable[Role]]) -> None:
    """Replace an account's roles in every workspace."""
    db.execute(
        delete(LocalRole).where(LocalRole.user_id == user_id).execution_options(**EVERY_WORKSPACE)
    )
    for workspace_id, held in roles.items():
        for role in sorted(set(held)):
            db.add(LocalRole(user_id=user_id, workspace_id=workspace_id, role=role.value))
    db.flush()


def check_admin_remains(db: Session, provider_admins: bool) -> None:
    """Refuse a change that leaves no enabled local administrator in the default workspace,
    unless a sign-in provider maps a group or team to the administrator role. Call it after the
    change is flushed."""
    if provider_admins:
        return
    remaining = db.scalar(
        select(
            exists().where(
                LocalRole.user_id == LocalAccount.user_id,
                LocalRole.workspace_id == default_workspace_id(db),
                LocalRole.role == Role.ADMIN.value,
                LocalAccount.disabled_at.is_(None),
            )
        )
    )
    if not remaining:
        raise LastAdministrator(
            "This is the last enabled local administrator, and no sign-in provider maps a group "
            "to the administrator role. Give another account the administrator role first."
        )
