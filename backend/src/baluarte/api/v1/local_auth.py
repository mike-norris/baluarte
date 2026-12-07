"""Local accounts: password sign-in, the forced password change, and changing one's own password
(docs/SIGN_IN.md).

Sign-in answers 401 with the same message for an unknown username, a wrong password, a locked
and a disabled account. Failures on an existing account are audited; failures for an unknown
username are only logged, so anonymous requests cannot grow the audit trail.
"""

import logging
from collections.abc import Mapping
from typing import Annotated, Any
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from baluarte import audit
from baluarte.api.v1 import auth as auth_api
from baluarte.api.v1.auth import (
    MFA_PAGE,
    Database,
    Settings,
    SignedIn,
    cookie_options,
    record_sign_in,
    safe_return_to,
)
from baluarte.auth import local, mfa
from baluarte.auth.dependencies import check_csrf
from baluarte.auth.passwords import MAX_LENGTH, password_problem, verify_password
from baluarte.auth.roles import Role
from baluarte.auth.sessions import (
    MFA_TTL,
    ActiveSession,
    complete_password_change,
    create_session,
    csrf_token,
    resolve_session,
    revoke_token,
)
from baluarte.auth.settings import AuthSettings
from baluarte.db.models import LocalAccount, UserSession
from baluarte.sandbox import sandbox_mode

logger = logging.getLogger(__name__)

public_router = APIRouter(prefix="/auth/local", tags=["auth"])
router = APIRouter(prefix="/auth", tags=["auth"])

# Sent by the web app on sign-in. A cross-site form cannot set it, so another site cannot sign a
# browser in to an account of its choosing.
SIGN_IN_HEADER = "X-Baluarte-Sign-In"
PASSWORD_PAGE = "/change-password"  # noqa: S105 - a page path
REFUSED = "The username or password is not right, or the account cannot sign in."


class LocalSignIn(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=MAX_LENGTH)
    return_to: str | None = Field(default=None, max_length=2048)


class Next(BaseModel):
    # Where the web app goes next: the requested page, the new password page or the code page.
    next: str


class PasswordStatus(BaseModel):
    username: str
    csrf_token: str


class NewPassword(BaseModel):
    new_password: str = Field(min_length=1, max_length=MAX_LENGTH)
    return_to: str | None = Field(default=None, max_length=2048)


class PasswordChange(BaseModel):
    current_password: str = Field(min_length=1, max_length=MAX_LENGTH)
    new_password: str = Field(min_length=1, max_length=MAX_LENGTH)


def _not_in_sandbox() -> None:
    if sandbox_mode():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not available in the sandbox")


def _with_cookie(body: BaseModel, token: str, settings: AuthSettings, pending: bool) -> Response:
    response = JSONResponse(body.model_dump())
    lifetime = settings.session_lifetime.total_seconds()
    response.set_cookie(
        settings.session_cookie,
        token,
        max_age=int(min(lifetime, MFA_TTL.total_seconds()) if pending else lifetime),
        **cookie_options(settings),
    )
    return response


def _audit_failure(db: Session, user_id: int, reason: str) -> None:
    audit.record(
        db,
        actor=f"user:{user_id}",
        action="auth.login_failed",
        resource_type="session",
        details={"reason": reason, "method": "local"},
    )


def _mfa_next(settings: AuthSettings) -> bool:
    """Local accounts never prove a second factor elsewhere: with Require MFA on they always
    give a code from the built-in authenticator."""
    if not settings.mfa.required:
        return False
    # Looked up on the module, so one override serves both sign-in paths in tests.
    if auth_api.secret_box() is None:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Multi-factor authentication is required, but the built-in authenticator needs "
            "BALUARTE_SECRET_KEY_FILE",
        )
    return True


def _page(path: str, return_to: str) -> str:
    return f"{path}?{urlencode({'return_to': return_to})}" if return_to != "/" else path


def _after_password(
    db: Session,
    user_id: int,
    roles: frozenset[Role] | frozenset[str],
    workspace_roles: Mapping[Any, Any],
    mfa_next: bool,
    return_to: str,
) -> str:
    """Audit the step after a good password, the code or a completed sign-in; where to go next."""
    if mfa_next:
        audit.record(
            db,
            actor=f"user:{user_id}",
            action="auth.mfa_challenged",
            resource_type="session",
            details={"method": "local", "enrolled": mfa.enrolled(db, user_id)},
        )
        return _page(MFA_PAGE, return_to)
    record_sign_in(
        db, user_id, roles, workspace_roles, {"mfa": False, "amr": [], "method": "local"}
    )
    return return_to


@public_router.post(
    "/login",
    response_model=Next,
    summary="Sign in with a local account",
    description=f"Requires the `{SIGN_IN_HEADER}: 1` header. Sets the session cookie. After 5 "
    "wrong passwords in a row the account is locked for 15 minutes.",
    responses={
        status.HTTP_401_UNAUTHORIZED: {"description": "Refused (one answer for every reason)"},
        status.HTTP_403_FORBIDDEN: {"description": "No role in any workspace"},
    },
    dependencies=[Depends(_not_in_sandbox)],
)
def login(
    body: LocalSignIn,
    request: Request,
    settings: Settings,
    db: Database,
    marker: Annotated[str | None, Header(alias=SIGN_IN_HEADER)] = None,
) -> Response:
    origin = request.headers.get("Origin")
    if marker != "1" or (origin is not None and origin != settings.public_url):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Cross-origin sign-in rejected")

    attempt = local.authenticate(db, body.username, body.password)
    if attempt.outcome != "ok" or attempt.user is None or attempt.account is None:
        if attempt.user is not None:
            _audit_failure(db, attempt.user.id, attempt.outcome)
        db.commit()
        logger.warning("auth: local sign-in refused (%s)", attempt.outcome)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, REFUSED)

    user, account = attempt.user, attempt.account
    workspace_roles = local.workspace_roles(db, user.id)
    roles = frozenset().union(*workspace_roles.values())
    if not roles:
        _audit_failure(db, user.id, "no_mapped_role")
        db.commit()
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "This account has no role yet. Ask an administrator."
        )

    return_to = safe_return_to(body.return_to)
    must_change = account.must_change_password
    mfa_next = not must_change and _mfa_next(settings)
    previous = request.cookies.get(settings.session_cookie)
    if previous:
        revoke_token(db, previous)
    token = create_session(
        db,
        user,
        roles,
        settings,
        workspace_roles,
        mfa_pending=mfa_next,
        password_pending=must_change,
    )
    db.flush()
    if must_change:
        audit.record(
            db,
            actor=f"user:{user.id}",
            action="auth.password_change_required",
            resource_type="session",
            details={"method": "local"},
        )
        destination = _page(PASSWORD_PAGE, return_to)
    else:
        destination = _after_password(db, user.id, roles, workspace_roles, mfa_next, return_to)
    db.commit()
    return _with_cookie(Next(next=destination), token, settings, must_change or mfa_next)


def pending_password(request: Request, settings: Settings, db: Database) -> ActiveSession:
    token = request.cookies.get(settings.session_cookie)
    active = resolve_session(db, token, settings, password_pending=True) if token else None
    if active is None or token is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "No sign-in is waiting for a password")
    if request.method != "GET":
        check_csrf(request, settings, csrf_token(token))
    return active


Pending = Annotated[ActiveSession, Depends(pending_password)]


def _account(db: Session, user_id: int) -> LocalAccount:
    account = db.get(LocalAccount, user_id, with_for_update=True)
    if account is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Not a local account")
    return account


def _checked(account: LocalAccount, password: str) -> None:
    problem = password_problem(password, account.username)
    if problem is None and verify_password(password, account.password_hash):
        problem = "Choose a password different from the current one."
    if problem is not None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, problem)


def _audit_change(db: Session, user_id: int, details: dict[str, Any]) -> None:
    audit.record(
        db,
        actor=f"user:{user_id}",
        action="auth.password_changed",
        resource_type="user",
        resource_id=str(user_id),
        details=details,
    )


@public_router.get(
    "/password",
    response_model=PasswordStatus,
    summary="The sign-in waiting for a new password",
)
def password_status(
    active: Pending, request: Request, settings: Settings, db: Database
) -> PasswordStatus:
    account = _account(db, active.user.id)
    token = request.cookies.get(settings.session_cookie) or ""
    return PasswordStatus(username=account.username, csrf_token=csrf_token(token))


@public_router.post(
    "/password",
    response_model=Next,
    summary="Choose a new password to complete sign-in",
    description="At least 12 characters, not a common password and not containing the "
    "username. Requires the CSRF token from `GET /auth/local/password`.",
    responses={status.HTTP_422_UNPROCESSABLE_CONTENT: {"description": "Password refused"}},
)
def choose_password(
    body: NewPassword, active: Pending, settings: Settings, db: Database
) -> Response:
    session, user = active.session, active.user
    account = _account(db, user.id)
    _checked(account, body.new_password)
    local.set_password(account, body.new_password, must_change=False)
    _audit_change(db, user.id, {"forced": True, "builtin": account.builtin})
    mfa_next = _mfa_next(settings)
    token = complete_password_change(session, settings, mfa_next)
    destination = _after_password(
        db,
        user.id,
        frozenset(session.roles),
        session.workspace_roles,
        mfa_next,
        safe_return_to(body.return_to),
    )
    db.commit()
    return _with_cookie(Next(next=destination), token, settings, mfa_next)


@router.post(
    "/password",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Change your own password (local accounts)",
    description="Ends your other sessions. 403 for an account that signs in through a provider.",
    responses={
        status.HTTP_400_BAD_REQUEST: {"description": "Current password is wrong"},
        status.HTTP_422_UNPROCESSABLE_CONTENT: {"description": "New password refused"},
    },
)
def change_password(body: PasswordChange, principal: SignedIn, db: Database) -> Response:
    account = _account(db, principal.user_id)
    if not verify_password(body.current_password, account.password_hash):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "The current password is not right.")
    _checked(account, body.new_password)
    local.set_password(account, body.new_password, must_change=False)
    for other in db.scalars(
        select(UserSession).where(
            UserSession.user_id == principal.user_id,
            UserSession.id != principal.session_id,
            UserSession.revoked_at.is_(None),
        )
    ):
        other.revoked_at = account.password_changed_at
    _audit_change(db, principal.user_id, {"forced": False, "builtin": account.builtin})
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
