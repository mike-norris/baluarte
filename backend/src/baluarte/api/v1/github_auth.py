"""Sign-in with GitHub (docs/SIGN_IN.md).

``/auth/github/login`` and ``/auth/github/callback`` are browser navigations, like the identity
provider's: failures redirect to the web app's ``/sign-in`` page with a coarse error code, and
the detailed reason goes to the audit trail and logs.
"""

import hmac
import logging
import threading
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import RedirectResponse

from baluarte.api.v1.auth import (
    _PROVIDER_ERROR,
    Database,
    Settings,
    _failed,
    _sandbox_sign_in,
    _to_sign_in_page,
    cookie_options,
    finish_sign_in,
    safe_return_to,
    secret_box,
)
from baluarte.auth.github_signin import (
    ISSUER,
    TIMEOUT,
    GitHubSignInClient,
    GitHubSignInError,
    GitHubSignInSettings,
    redirect_uri,
)
from baluarte.auth.oidc import new_pending_login
from baluarte.auth.sessions import LOGIN_TTL, save_pending_login, take_pending_login, upsert_user
from baluarte.configuration.effective import effective_github_signin
from baluarte.settings import ConfigurationError
from baluarte.workspaces import roles_by_workspace

logger = logging.getLogger(__name__)

public_router = APIRouter(prefix="/auth/github", tags=["auth"])


def github_signin_settings() -> GitHubSignInSettings:
    try:
        settings = effective_github_signin()
    except ConfigurationError as exc:
        logger.error("auth: GitHub sign-in: %s", exc)
        settings = None
    if settings is None or not settings.ready:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "GitHub sign-in is not configured")
    return settings


_client_lock = threading.Lock()
_client: tuple[GitHubSignInSettings, GitHubSignInClient, httpx.Client] | None = None


def github_signin_client(
    settings: Annotated[GitHubSignInSettings, Depends(github_signin_settings)],
) -> GitHubSignInClient:
    """One client per process, rebuilt when the settings change. Overridden in tests."""
    global _client
    with _client_lock:
        if _client is not None and _client[0] == settings:
            return _client[1]
        if _client is not None:
            _client[2].close()
        http = httpx.Client(timeout=TIMEOUT, follow_redirects=False)
        _client = (settings, GitHubSignInClient(settings, http), http)
        return _client[1]


GitHub = Annotated[GitHubSignInSettings, Depends(github_signin_settings)]
Client = Annotated[GitHubSignInClient, Depends(github_signin_client)]


@public_router.get(
    "/login",
    status_code=status.HTTP_302_FOUND,
    response_class=RedirectResponse,
    dependencies=[Depends(_sandbox_sign_in)],
    summary="Start sign-in with GitHub",
    responses={status.HTTP_503_SERVICE_UNAVAILABLE: {"description": "Not configured"}},
)
def login(
    settings: Settings,
    db: Database,
    client: Client,
    return_to: Annotated[str | None, Query(max_length=2048)] = None,
) -> RedirectResponse:
    pending = new_pending_login()
    location = client.authorization_url(
        pending.state, pending.code_verifier, redirect_uri(settings.public_url)
    )
    save_pending_login(db, pending, safe_return_to(return_to))
    db.commit()
    response = RedirectResponse(location, status.HTTP_302_FOUND)
    # Binds the callback to the browser that started sign-in (login CSRF protection).
    response.set_cookie(
        settings.login_cookie,
        pending.state,
        max_age=int(LOGIN_TTL.total_seconds()),
        **cookie_options(settings),
    )
    return response


@public_router.get(
    "/callback",
    status_code=status.HTTP_303_SEE_OTHER,
    response_class=RedirectResponse,
    dependencies=[Depends(_sandbox_sign_in)],
    summary="Complete sign-in with GitHub (GitHub's redirect target)",
)
def callback(
    request: Request,
    settings: Settings,
    github: GitHub,
    db: Database,
    client: Client,
    state: Annotated[str | None, Query(max_length=512)] = None,
    code: Annotated[str | None, Query(max_length=4096)] = None,
    error: Annotated[str | None, Query(max_length=256)] = None,
) -> RedirectResponse:
    browser_state = request.cookies.get(settings.login_cookie)
    if not state or not browser_state or not hmac.compare_digest(state, browser_state):
        logger.warning("auth: GitHub callback without a matching sign-in")
        return _to_sign_in_page(settings, "expired")
    pending = take_pending_login(db, state)
    if pending is None:
        db.rollback()
        logger.warning("auth: GitHub callback for an unknown or expired sign-in")
        return _to_sign_in_page(settings, "expired")

    def failed(error_code: str, reason: str, subject: str | None = None) -> RedirectResponse:
        return _failed(db, settings, error_code, reason, subject, method="github")

    if error is not None:
        code_name = error if _PROVIDER_ERROR.match(error) else "unrecognised"
        return failed("provider_denied", f"provider_error:{code_name}")
    if not code:
        return failed("sign_in_failed", "missing_code")

    try:
        token = client.exchange_code(code, pending.code_verifier, redirect_uri(settings.public_url))
    except GitHubSignInError as exc:
        return failed("sign_in_failed", exc.reason)
    try:
        person = client.user(token)
        subject = str(person.id)
        member = client.member(token)
        teams = client.teams(token) if member else frozenset()
    except GitHubSignInError as exc:
        return failed("sign_in_failed", exc.reason)
    finally:
        client.revoke(token)

    if not member:
        return failed("not_authorized", "not_an_organization_member", subject)
    workspace_roles = roles_by_workspace(db, sorted(teams), github.team_roles, github_teams=True)
    if not workspace_roles:
        return failed("not_authorized", "no_mapped_team", subject)
    # GitHub does not say how the person signed in, so a second factor is never proven here.
    needs_totp = settings.mfa.required
    if needs_totp and secret_box() is None:
        return failed("mfa_required", "totp_without_secret_key", subject)

    user = upsert_user(
        db,
        ISSUER,
        subject,
        email=person.email,
        display_name=person.name or person.login,
        username=person.login,
    )
    return finish_sign_in(
        request,
        db,
        settings,
        user,
        workspace_roles,
        pending.return_to,
        mfa_method=None,
        needs_totp=needs_totp,
        details={"method": "github", "teams": sorted(teams)},
    )
