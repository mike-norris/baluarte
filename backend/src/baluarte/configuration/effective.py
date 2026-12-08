"""The settings in force: the deployment's environment first, then the web UI (ADR-0008).

A section the environment configures at all comes only from the environment. Stored results are
cached for ``CACHE_SECONDS`` so every process picks up a UI change without a restart; the process
that made it calls ``invalidate``. Failures and environment settings are not cached.
"""

import logging
import threading
import time
from collections.abc import Callable
from dataclasses import replace
from datetime import timedelta

from sqlalchemy import Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from baluarte.auth.github_signin import (
    GitHubSignInSettings,
    deployment_github_signin_present,
    load_deployment_github_signin,
)
from baluarte.auth.settings import (
    AuthSettings,
    deployment_auth_present,
    load_auth_settings,
    local_auth_settings,
)
from baluarte.compliance.operations import session_policy
from baluarte.configuration.crypto import load_secret_box
from baluarte.configuration.store import (
    load_stored_auth,
    load_stored_github_signin,
    load_stored_gitlab,
)
from baluarte.db.session import get_engine
from baluarte.integrations.gitlab.settings import (
    GitLabSettings,
    deployment_gitlab_present,
    load_deployment_gitlab_settings,
)
from baluarte.sandbox import personas, sandbox_mode
from baluarte.settings import ConfigurationError

logger = logging.getLogger(__name__)

CACHE_SECONDS = 10.0


class SettingsUnavailable(ConfigurationError):
    """The stored settings could not be read, e.g. because the database is unreachable."""


def default_engine() -> Engine | None:
    try:
        return get_engine()
    except ConfigurationError:
        return None


# The database holding stored settings, or None when there is none. Tests replace it.
engine_provider: Callable[[], Engine | None] = default_engine

_lock = threading.Lock()
_cache: dict[str, tuple[float, object]] = {}


def invalidate() -> None:
    with _lock:
        _cache.clear()


def _cached[T](key: str, load: Callable[[], T]) -> T:
    now = time.monotonic()
    with _lock:
        hit = _cache.get(key)
        if hit is not None and now - hit[0] < CACHE_SECONDS:
            return hit[1]  # type: ignore[return-value]
    value = load()
    with _lock:
        _cache[key] = (now, value)
    return value


def _from_store[T](read: Callable[[Session], T | None]) -> T | None:
    engine = engine_provider()
    if engine is None:
        return None
    try:
        with Session(engine) as db:
            return read(db)
    except SQLAlchemyError as exc:
        raise SettingsUnavailable(
            f"Stored settings could not be read ({type(exc).__name__})"
        ) from exc


def _with_session_policy(settings: AuthSettings | None, mfa: bool = True) -> AuthSettings | None:
    """The compliance profile's session limits and Require MFA, which apply to every way of
    signing in. The sandbox's personas never give a second factor."""
    if settings is None:
        return None
    policy = _cached("sessions", lambda: _from_store(session_policy))
    if policy is None:
        return settings
    idle, lifetime, require_mfa = policy
    return replace(
        settings,
        # An idle limit longer than the lifetime could never apply.
        session_idle=timedelta(minutes=min(idle, lifetime)),
        session_lifetime=timedelta(minutes=lifetime),
        mfa=replace(settings.mfa, required=require_mfa) if mfa else settings.mfa,
    )


def effective_auth_settings() -> AuthSettings | None:
    """Sign-in settings in force. With no identity provider in the deployment or the UI, local
    accounts only (docs/SIGN_IN.md). The sandbox has its own: sessions without an identity
    provider (docs/SANDBOX.md)."""
    if sandbox_mode():
        return _with_session_policy(personas.auth_settings(), mfa=False)

    if deployment_auth_present():
        return _with_session_policy(load_auth_settings())

    def load() -> AuthSettings | None:
        box = load_secret_box()
        return _from_store(lambda db: load_stored_auth(db, box))

    return _with_session_policy(_cached("auth", load) or local_auth_settings())


def effective_github_signin() -> GitHubSignInSettings | None:
    """GitHub sign-in settings in force, or None when neither the deployment nor the UI sets
    them. The sandbox never offers it."""
    if sandbox_mode():
        return None
    if deployment_github_signin_present():
        return load_deployment_github_signin()

    def load() -> GitHubSignInSettings | None:
        box = load_secret_box()
        return _from_store(lambda db: load_stored_github_signin(db, box))

    return _cached("github_signin", load)


def effective_gitlab_settings() -> GitLabSettings | None:
    """GitLab settings in force, or None when neither the deployment nor the UI sets them."""

    if deployment_gitlab_present():
        return load_deployment_gitlab_settings()

    def load() -> GitLabSettings | None:
        box = load_secret_box()
        return _from_store(lambda db: load_stored_gitlab(db, box))

    return _cached("gitlab", load)
