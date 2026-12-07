"""Database-backed sign-in state, users and sessions.

Bearer values (session tokens, OIDC state) are random and only their SHA-256 digests are
stored, so a database read does not yield a usable cookie.
"""

import hashlib
import secrets
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from baluarte.auth.oidc import PendingLogin
from baluarte.auth.roles import Role
from baluarte.auth.settings import AuthSettings
from baluarte.db.models import AppUser, OidcLogin, UserSession

LOGIN_TTL = timedelta(minutes=10)
# How long a signed-in session may wait for its TOTP code.
MFA_TTL = timedelta(minutes=10)
# Avoid a write on every request; idle expiry is accurate to within this interval.
LAST_SEEN_RESOLUTION = timedelta(minutes=1)


def sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def csrf_token(session_token: str) -> str:
    """Per-session CSRF token, derived so it never needs storing and cannot reveal the cookie."""
    return sha256_hex("baluarte-csrf:" + session_token)


def utcnow() -> datetime:
    return datetime.now(UTC)


def save_pending_login(db: Session, pending: PendingLogin, return_to: str) -> None:
    now = utcnow()
    db.execute(delete(OidcLogin).where(OidcLogin.expires_at <= now))
    db.add(
        OidcLogin(
            state_digest=sha256_hex(pending.state),
            nonce=pending.nonce,
            code_verifier=pending.code_verifier,
            return_to=return_to,
            expires_at=now + LOGIN_TTL,
        )
    )


def take_pending_login(db: Session, state: str) -> OidcLogin | None:
    """Remove and return an unexpired pending sign-in, so each state is usable once."""
    return db.execute(
        delete(OidcLogin)
        .where(OidcLogin.state_digest == sha256_hex(state), OidcLogin.expires_at > utcnow())
        .returning(OidcLogin)
    ).scalar_one_or_none()


def upsert_user(
    db: Session,
    issuer: str,
    subject: str,
    email: str | None,
    display_name: str | None,
    username: str | None = None,
) -> AppUser:
    """The signed-in user, created or brought up to date. ``username`` is the provider's
    ``preferred_username``, kept only to suggest a link to a person (docs/TIME_CAPTURE.md)."""
    now = utcnow()
    values = {
        "email": email,
        "display_name": display_name,
        "username": username,
        "last_login_at": now,
    }
    statement = (
        insert(AppUser)
        .values(issuer=issuer, subject=subject, **values)
        .on_conflict_do_update(index_elements=["issuer", "subject"], set_=values)
        .returning(AppUser)
    )
    return db.execute(statement).scalar_one()


def _lifetime(settings: AuthSettings, pending: bool) -> timedelta:
    """A session waiting for a step of sign-in ends after ``MFA_TTL``."""
    return min(MFA_TTL, settings.session_lifetime) if pending else settings.session_lifetime


def create_session(
    db: Session,
    user: AppUser,
    roles: frozenset[Role],
    settings: AuthSettings,
    workspace_roles: Mapping[int, frozenset[Role]] | None = None,
    mfa_method: str | None = None,
    mfa_pending: bool = False,
    password_pending: bool = False,
) -> str:
    """Start a session. ``roles`` is the union of ``workspace_roles``, the roles per workspace;
    without them, the roles are held in the default workspace. ``mfa_method`` says how a second
    factor was proven, if one was. A session with ``mfa_pending`` grants nothing until a TOTP
    code completes it (``complete_mfa``), and ends after ``MFA_TTL`` if none does."""
    token = secrets.token_urlsafe(32)
    now = utcnow()
    db.add(
        UserSession(
            token_digest=sha256_hex(token),
            user_id=user.id,
            roles=sorted(roles),
            workspace_roles={
                str(workspace_id): sorted(held)
                for workspace_id, held in (workspace_roles or {}).items()
            },
            created_at=now,
            last_seen_at=now,
            expires_at=now + _lifetime(settings, mfa_pending or password_pending),
            mfa_method=mfa_method,
            mfa_pending=mfa_pending,
            password_pending=password_pending,
        )
    )
    return token


def complete_password_change(session: UserSession, settings: AuthSettings, mfa_next: bool) -> str:
    """Move a session past its new password: on to a TOTP code when ``mfa_next``, else signed
    in. The cookie value changes, as after a code."""
    token = secrets.token_urlsafe(32)
    now = utcnow()
    session.token_digest = sha256_hex(token)
    session.password_pending = False
    session.mfa_pending = mfa_next
    session.last_seen_at = now
    session.expires_at = now + _lifetime(settings, mfa_next)
    return token


def complete_mfa(session: UserSession, method: str, settings: AuthSettings) -> str:
    """Complete a pending session with a second factor. The cookie value changes, so a value
    seen before the code was entered is worthless; the session lifetime starts now."""
    token = secrets.token_urlsafe(32)
    now = utcnow()
    session.token_digest = sha256_hex(token)
    session.mfa_pending = False
    session.mfa_method = method
    session.last_seen_at = now
    session.expires_at = now + settings.session_lifetime
    return token


@dataclass(frozen=True)
class ActiveSession:
    session: UserSession
    user: AppUser


def resolve_session(
    db: Session,
    token: str,
    settings: AuthSettings,
    pending: bool = False,
    password_pending: bool = False,
) -> ActiveSession | None:
    """Return the live session for a cookie value, refreshing its idle timer. A session waiting
    for its TOTP code is found only with ``pending``, one waiting for a new password only with
    ``password_pending``, and a completed one only without either."""
    now = utcnow()
    row = db.execute(
        select(UserSession, AppUser)
        .join(AppUser, AppUser.id == UserSession.user_id)
        .where(
            UserSession.token_digest == sha256_hex(token),
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > now,
            UserSession.last_seen_at > now - settings.session_idle,
            UserSession.mfa_pending.is_(pending),
            UserSession.password_pending.is_(password_pending),
        )
    ).one_or_none()
    if row is None:
        return None
    session, user = row
    if now - session.last_seen_at > LAST_SEEN_RESOLUTION:
        session.last_seen_at = now
        db.commit()
    return ActiveSession(session=session, user=user)


def revoke_session(db: Session, session: UserSession) -> None:
    session.revoked_at = utcnow()


def end_sessions(db: Session, user_id: int, keep: int | None = None) -> int:
    """End a user's live sessions, except ``keep``; the number ended."""
    query = update(UserSession).where(
        UserSession.user_id == user_id,
        UserSession.revoked_at.is_(None),
        UserSession.expires_at > utcnow(),
    )
    if keep is not None:
        query = query.where(UserSession.id != keep)
    return len(db.execute(query.values(revoked_at=utcnow()).returning(UserSession.id)).all())


def revoke_token(db: Session, token: str) -> None:
    """Revoke the session behind a cookie value, if it is still live."""
    db.execute(
        update(UserSession)
        .where(UserSession.token_digest == sha256_hex(token), UserSession.revoked_at.is_(None))
        .values(revoked_at=utcnow())
    )
