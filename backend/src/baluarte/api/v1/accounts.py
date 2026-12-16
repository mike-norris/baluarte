"""Managing local accounts: create, roles per workspace, password reset, disable, enable and delete
(docs/SIGN_IN.md).

Deployment administrators manage them from the default workspace. Nobody disables, deletes or
resets the password of their own account, and the last enabled local administrator stays while
no sign-in provider maps a group to the administrator role. Disabling, deleting, a reset and a
role change end the account's sessions, so the change applies at once. Deleting keeps the user,
so their audit events and records keep their name.
"""

from collections.abc import Mapping
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from baluarte import audit
from baluarte.api.v1.auth import Settings
from baluarte.auth import local, mfa
from baluarte.auth.dependencies import Principal, database, require_deployment
from baluarte.auth.passwords import MAX_LENGTH, password_problem
from baluarte.auth.roles import Permission, Role, without_covered
from baluarte.auth.sessions import end_sessions, utcnow
from baluarte.auth.settings import AuthSettings
from baluarte.configuration.effective import effective_github_signin
from baluarte.db.models import AppUser, LocalAccount, Workspace
from baluarte.sandbox import sandbox_mode
from baluarte.settings import ConfigurationError

router = APIRouter(prefix="/accounts", tags=["accounts"])

Admin = Annotated[Principal, Depends(require_deployment(Permission.USERS_MANAGE))]
Database = Annotated[Session, Depends(database)]

USERNAME = r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$"
EMAIL = r"^[^@\s]+@[^@\s]+$"
# Roles by workspace slug.
RoleMap = dict[str, list[Role]]


class AccountOut(BaseModel):
    user_id: int
    username: str
    display_name: str | None
    email: str | None
    builtin: bool
    disabled: bool
    # Still to choose their own password: new, or reset by an administrator.
    must_change_password: bool
    locked: bool
    mfa_enrolled: bool
    roles: RoleMap
    created_at: datetime
    last_login_at: datetime | None


class AccountList(BaseModel):
    accounts: list[AccountOut]
    # Whether a sign-in provider maps a group to the administrator role; while none does, the
    # last enabled local administrator cannot be disabled, deleted or lose the role.
    provider_admins: bool


class AccountCreate(BaseModel):
    username: str = Field(pattern=USERNAME)
    display_name: str | None = Field(default=None, max_length=200)
    email: str | None = Field(default=None, max_length=254, pattern=EMAIL)
    # Temporary: the person chooses their own at their first sign-in.
    password: str = Field(min_length=1, max_length=MAX_LENGTH)
    roles: RoleMap


class AccountUpdate(BaseModel):
    display_name: str | None = Field(default=None, max_length=200)
    email: str | None = Field(default=None, max_length=254, pattern=EMAIL)
    roles: RoleMap | None = None


class PasswordReset(BaseModel):
    password: str = Field(min_length=1, max_length=MAX_LENGTH)


def _not_in_sandbox() -> None:
    if sandbox_mode():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not available in the sandbox")


router.dependencies.append(Depends(_not_in_sandbox))


def provider_admins(settings: AuthSettings) -> bool:
    """Whether administrators can sign in another way: an identity provider group or a GitHub
    team mapped to administrators."""
    if settings.provider_configured and settings.group_roles.get(Role.ADMIN):
        return True
    try:
        github = effective_github_signin()
    except ConfigurationError:
        return False
    return github is not None and github.ready and github.admin_teams


def _simplified(roles: RoleMap) -> RoleMap:
    return {slug: without_covered(held) for slug, held in roles.items() if held}


def _workspace_ids(db: Session, roles: RoleMap) -> dict[int, list[Role]]:
    slugs = dict(db.execute(select(Workspace.slug, Workspace.id)).tuples().all())
    unknown = sorted(set(roles) - set(slugs))
    if unknown:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "Unknown workspace: " + ", ".join(unknown)
        )
    return {slugs[slug]: held for slug, held in roles.items() if held}


def _role_map(db: Session, held: Mapping[int, frozenset[Role]]) -> RoleMap:
    slugs = dict(db.execute(select(Workspace.id, Workspace.slug)).tuples().all())
    return {slugs[workspace_id]: sorted(roles) for workspace_id, roles in held.items()}


def _out(db: Session, account: LocalAccount, user: AppUser) -> AccountOut:
    return AccountOut(
        user_id=user.id,
        username=account.username,
        display_name=user.display_name,
        email=user.email,
        builtin=account.builtin,
        disabled=account.disabled_at is not None,
        must_change_password=account.must_change_password,
        locked=account.locked_until is not None and account.locked_until > utcnow(),
        mfa_enrolled=mfa.enrolled(db, user.id),
        roles=_role_map(db, local.workspace_roles(db, user.id)),
        created_at=account.created_at,
        last_login_at=user.last_login_at,
    )


def _found(db: Session, user_id: int) -> tuple[LocalAccount, AppUser]:
    account = db.get(LocalAccount, user_id, with_for_update=True)
    user = db.get(AppUser, user_id)
    if account is None or user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such local account")
    return account, user


def _not_self(principal: Principal, user_id: int, what: str) -> None:
    if user_id == principal.user_id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, f"Another administrator must {what}")


def _password(password: str, username: str) -> None:
    problem = password_problem(password, username)
    if problem is not None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, problem)


def _guard(db: Session, settings: AuthSettings) -> None:
    db.flush()
    try:
        local.check_admin_remains(db, provider_admins(settings))
    except local.LastAdministrator as exc:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc


def _audit(
    db: Session, principal: Principal, action: str, user_id: int, details: dict[str, Any]
) -> None:
    audit.record(
        db,
        actor=principal.actor,
        action=f"accounts.{action}",
        resource_type="user",
        resource_id=str(user_id),
        details=details,
    )


@router.get("", response_model=AccountList, summary="List local accounts")
def list_accounts(principal: Admin, db: Database, settings: Settings) -> AccountList:
    rows = db.execute(
        select(LocalAccount, AppUser)
        .join(AppUser, AppUser.id == LocalAccount.user_id)
        .order_by(LocalAccount.username)
    ).tuples()
    return AccountList(
        accounts=[_out(db, account, user) for account, user in rows],
        provider_admins=provider_admins(settings),
    )


@router.post(
    "",
    response_model=AccountOut,
    status_code=status.HTTP_201_CREATED,
    summary="Create a local account",
    description="The password is temporary: the person chooses their own at their first "
    "sign-in. Analyst, auditor and manager are dropped beside administrator, which includes "
    "them. 409 when the username is taken.",
)
def create_account(body: AccountCreate, principal: Admin, db: Database) -> AccountOut:
    username = local.normalise(body.username)
    _password(body.password, username)
    if local.find(db, username) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "That username is taken")
    requested = _simplified(body.roles)
    roles = _workspace_ids(db, requested)
    account, user = local.create_account(
        db,
        username,
        body.password,
        roles,
        display_name=body.display_name,
        email=body.email,
    )
    _audit(
        db,
        principal,
        "created",
        user.id,
        {"username": username, "roles": requested},
    )
    db.commit()
    return _out(db, account, user)


@router.patch(
    "/{user_id}",
    response_model=AccountOut,
    summary="Change a local account's name, e-mail or roles",
    description="New roles replace the old in every workspace and end the account's other "
    "sessions, so they apply at once. Analyst, auditor and manager are dropped beside "
    "administrator, which includes them; finance is kept.",
)
def update_account(
    user_id: int, body: AccountUpdate, principal: Admin, db: Database, settings: Settings
) -> AccountOut:
    account, user = _found(db, user_id)
    changed: dict[str, Any] = {}
    fields = body.model_fields_set
    if "display_name" in fields and body.display_name != user.display_name:
        user.display_name = body.display_name or account.username
        changed["display_name"] = user.display_name
    if "email" in fields and body.email != user.email:
        user.email = body.email
        changed["email"] = body.email
    if body.roles is not None:
        before = _role_map(db, local.workspace_roles(db, user_id))
        after = _simplified(body.roles)
        if before != after:
            local.set_roles(db, user_id, _workspace_ids(db, after))
            _guard(db, settings)
            changed["roles"] = {"before": before, "after": after}
            changed["sessions_ended"] = end_sessions(db, user_id, keep=principal.session_id)
    if changed:
        _audit(db, principal, "updated", user_id, changed)
        db.commit()
    return _out(db, account, user)


@router.post(
    "/{user_id}/password",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Reset a local account's password",
    description="Sets a temporary password, unlocks the account and ends its sessions; the "
    "person chooses their own at their next sign-in. Not your own: change it from your account "
    "menu.",
)
def reset_password(user_id: int, body: PasswordReset, principal: Admin, db: Database) -> Response:
    _not_self(principal, user_id, "reset your password; change it from your account menu")
    account, _ = _found(db, user_id)
    _password(body.password, account.username)
    local.set_password(account, body.password, must_change=True)
    _audit(db, principal, "password_reset", user_id, {"sessions_ended": end_sessions(db, user_id)})
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{user_id}/disable",
    response_model=AccountOut,
    summary="Disable a local account",
    description="Ends its sessions; it cannot sign in until enabled. Not your own, and not the "
    "last enabled local administrator while no sign-in provider maps an administrator group.",
)
def disable_account(user_id: int, principal: Admin, db: Database, settings: Settings) -> AccountOut:
    _not_self(principal, user_id, "disable your account")
    account, user = _found(db, user_id)
    if account.disabled_at is None:
        account.disabled_at = utcnow()
        _guard(db, settings)
        _audit(db, principal, "disabled", user_id, {"sessions_ended": end_sessions(db, user_id)})
        db.commit()
    return _out(db, account, user)


@router.post("/{user_id}/enable", response_model=AccountOut, summary="Enable a local account")
def enable_account(user_id: int, principal: Admin, db: Database) -> AccountOut:
    account, user = _found(db, user_id)
    if account.disabled_at is not None:
        account.disabled_at = None
        account.failed_attempts = 0
        account.locked_until = None
        _audit(db, principal, "enabled", user_id, {})
        db.commit()
    return _out(db, account, user)


@router.delete(
    "/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a local account",
    description="Removes its password and roles and ends its sessions. The user stays, so their "
    "audit events and records keep their name. The username can be used again.",
)
def delete_account(user_id: int, principal: Admin, db: Database, settings: Settings) -> Response:
    _not_self(principal, user_id, "delete your account")
    account, _ = _found(db, user_id)
    username, builtin = account.username, account.builtin
    db.delete(account)
    _guard(db, settings)
    _audit(
        db,
        principal,
        "deleted",
        user_id,
        {"username": username, "builtin": builtin, "sessions_ended": end_sessions(db, user_id)},
    )
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
