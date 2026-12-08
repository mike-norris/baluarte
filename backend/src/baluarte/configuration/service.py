"""Viewing, changing and testing the identity provider and GitLab settings (ADR-0008).

Used by the admin Settings page. Secret values are accepted but never returned. A stored secret
is only ever sent to the host it was entered for: changing the issuer or the GitLab URL requires
entering the secret again.
"""

import logging
from typing import Any, Literal

import httpx
from sqlalchemy.orm import Session

from baluarte import audit
from baluarte.auth import local
from baluarte.auth.github_signin import (
    FIELD_NAMES,
    GitHubSignInSettings,
    checked_settings,
    deployment_github_signin_present,
    load_deployment_github_signin,
    redirect_uri,
)
from baluarte.auth.roles import Role
from baluarte.auth.settings import (
    AuthSettings,
    deployment_auth_present,
    issuer_url,
    load_auth_settings,
    mfa_policy,
    stored_auth_settings,
)
from baluarte.configuration import effective
from baluarte.configuration.crypto import SecretBox, load_secret_box
from baluarte.configuration.schemas import (
    CheckResult,
    GitHubSignInConfig,
    GitHubSignInUpdate,
    GitLabConfig,
    GitLabTest,
    GitLabTestResult,
    GitLabUpdate,
    GitLabUser,
    OidcConfig,
    OidcTestResult,
    OidcUpdate,
)
from baluarte.configuration.store import (
    GITHUB_SIGNIN,
    GITHUB_SIGNIN_CLIENT_SECRET,
    GITLAB,
    GITLAB_TOKEN,
    OIDC,
    OIDC_CLIENT_SECRET,
    auth_from_value,
    delete_secret,
    delete_setting,
    github_signin_from_value,
    read_secret_value,
    read_setting,
    secret_stored,
    write_secret,
    write_setting,
)
from baluarte.integrations.gitlab.client import GitLabClient
from baluarte.integrations.gitlab.diagnostics import Check, run_diagnostics
from baluarte.integrations.gitlab.settings import (
    GitLabSettings,
    checked_interval,
    checked_timeout,
    deployment_gitlab_present,
    gitlab_url,
    load_deployment_gitlab_settings,
)
from baluarte.logs import register_secret
from baluarte.sandbox import refuse
from baluarte.settings import ConfigurationError

logger = logging.getLogger(__name__)

Via = Literal["setup", "settings"]

DISCOVERY_TIMEOUT = httpx.Timeout(10.0)
MAX_SCOPES_REPORTED = 100
CANNOT_STORE = (
    "BALUARTE_SECRET_KEY_FILE is not configured, so secrets cannot be stored; see docs/SECURITY.md"
)


class SettingsConflict(Exception):
    """The change is not allowed in the current state (HTTP 409)."""


class SettingsInvalid(Exception):
    """The values are invalid (HTTP 422)."""


class NotStored(Exception):
    """Nothing is stored for this section (HTTP 404)."""


def _secret_box() -> SecretBox | None:
    try:
        return load_secret_box()
    except ConfigurationError as exc:
        raise SettingsConflict(str(exc)) from exc


def secret_key_configured() -> bool:
    try:
        return load_secret_box() is not None
    except ConfigurationError:
        return False


def _finish(db: Session) -> None:
    db.commit()
    effective.invalidate()


def _oidc_out(settings: AuthSettings, secret: bool) -> OidcConfig:
    return OidcConfig(
        source=settings.source,
        public_url=settings.public_url,
        issuer=settings.issuer,
        client_id=settings.client_id,
        client_secret="configured" if secret else "not_set",
        scopes=settings.scopes,
        roles_claim=settings.roles_claim,
        admin_groups=sorted(settings.group_roles.get(Role.ADMIN, ())),
        analyst_groups=sorted(settings.group_roles.get(Role.ANALYST, ())),
        auditor_groups=sorted(settings.group_roles.get(Role.AUDITOR, ())),
        manager_groups=sorted(settings.group_roles.get(Role.MANAGER, ())),
        finance_groups=sorted(settings.group_roles.get(Role.FINANCE, ())),
        redirect_uri=settings.redirect_uri,
        preset=settings.mfa.preset,
        mfa_amr=sorted(settings.mfa.amr),
        acr_values=settings.mfa.acr_values,
        totp_fallback=settings.mfa.totp,
    )


def oidc_config(db: Session) -> OidcConfig:
    """The identity provider settings in force; NotStored when there are none."""
    if deployment_auth_present():
        settings = load_auth_settings()
        if settings is None:  # pragma: no cover - present means configured or an error
            raise NotStored
        return _oidc_out(settings, settings.client_secret is not None)
    value = read_setting(db, OIDC)
    if value is None:
        raise NotStored
    return _oidc_out(auth_from_value(value, None), secret_stored(db, OIDC_CLIENT_SECRET))


def update_oidc(db: Session, update: OidcUpdate, actor: str, via: Via) -> OidcConfig:
    if deployment_auth_present():
        raise SettingsConflict("Identity provider settings are managed by the deployment")
    if update.client_secret is not None and update.clear_client_secret:
        raise SettingsInvalid("Send client_secret or clear_client_secret, not both")
    box = _secret_box()
    if update.client_secret is not None and box is None:
        raise SettingsConflict(CANNOT_STORE)
    if update.totp_fallback and box is None:
        raise SettingsConflict(
            "Built-in TOTP needs BALUARTE_SECRET_KEY_FILE, which seals each authenticator's secret"
        )

    groups = {
        "admin": sorted({group.strip() for group in update.admin_groups if group.strip()}),
        "analyst": sorted({group.strip() for group in update.analyst_groups if group.strip()}),
        "auditor": sorted({group.strip() for group in update.auditor_groups if group.strip()}),
        "manager": sorted({group.strip() for group in update.manager_groups if group.strip()}),
        "finance": sorted({group.strip() for group in update.finance_groups if group.strip()}),
    }
    try:
        checked = stored_auth_settings(
            public_url_value=update.public_url.strip(),
            issuer=update.issuer.strip(),
            client_id=update.client_id,
            client_secret=None,
            scopes=update.scopes,
            roles_claim=update.roles_claim,
            groups=groups,
            mfa=mfa_policy(
                update.preset,
                False,
                update.mfa_amr,
                update.acr_values,
                totp=update.totp_fallback,
            ),
        )
    except ConfigurationError as exc:
        raise SettingsInvalid(str(exc)) from exc

    previous = read_setting(db, OIDC)
    keeps_secret = update.client_secret is None and not update.clear_client_secret
    if (
        keeps_secret
        and secret_stored(db, OIDC_CLIENT_SECRET)
        and (previous is None or previous.get("issuer") != checked.issuer)
    ):
        raise SettingsInvalid("Enter the client secret again when changing the issuer, or clear it")

    write_setting(
        db,
        OIDC,
        {
            "public_url": checked.public_url,
            "issuer": checked.issuer,
            "client_id": checked.client_id,
            "scopes": checked.scopes,
            "roles_claim": checked.roles_claim,
            "groups": groups,
            "preset": checked.mfa.preset,
            # Stored as entered, so an empty value keeps following the preset.
            "mfa_amr": sorted({value.strip() for value in update.mfa_amr if value.strip()}),
            "acr_values": " ".join(update.acr_values.split()),
            "totp_fallback": checked.mfa.totp,
        },
        actor,
    )
    if update.client_secret is not None and box is not None:
        write_secret(db, OIDC_CLIENT_SECRET, update.client_secret, box, actor)
    elif update.clear_client_secret:
        delete_secret(db, OIDC_CLIENT_SECRET)
    audit.record(
        db,
        actor=actor,
        action="settings.oidc_updated",
        resource_type="settings",
        resource_id=OIDC,
        details={
            "via": via,
            "public_url": checked.public_url,
            "issuer": checked.issuer,
            "client_id": checked.client_id,
            "scopes": checked.scopes,
            "roles_claim": checked.roles_claim,
            "preset": checked.mfa.preset,
            "mfa_amr": sorted(checked.mfa.amr),
            "acr_values": checked.mfa.acr_values,
            "totp_fallback": checked.mfa.totp,
            "admin_groups": groups["admin"],
            "analyst_groups": groups["analyst"],
            "auditor_groups": groups["auditor"],
            "manager_groups": groups["manager"],
            "finance_groups": groups["finance"],
            "client_secret_replaced": update.client_secret is not None,
            "client_secret_cleared": update.clear_client_secret,
        },
    )
    _finish(db)
    return oidc_config(db)


def check_oidc_discovery(issuer: str, transport: httpx.BaseTransport | None) -> OidcTestResult:
    refuse("Checking an identity provider")
    """Fetch the issuer's discovery document. Nothing is stored."""
    try:
        expected = issuer_url(issuer.strip(), "issuer")
    except ConfigurationError as exc:
        raise SettingsInvalid(str(exc)) from exc

    def failed(error: str, reported: str | None = None) -> OidcTestResult:
        return OidcTestResult(
            ok=False,
            issuer=reported,
            authorization_endpoint=None,
            scopes_supported=[],
            error=error,
        )

    url = expected + "/.well-known/openid-configuration"
    # Certificate verification stays on; trust_env lets SSL_CERT_FILE add a private CA.
    with httpx.Client(
        transport=transport, timeout=DISCOVERY_TIMEOUT, follow_redirects=False
    ) as client:
        try:
            response = client.get(url, headers={"Accept": "application/json"})
        except httpx.ConnectError as exc:
            if "CERTIFICATE_VERIFY_FAILED" in str(exc):
                return failed(
                    "TLS certificate verification failed; for a private CA set SSL_CERT_FILE"
                )
            return failed("The identity provider could not be reached")
        except httpx.TimeoutException:
            return failed("The identity provider did not answer in time")
        except httpx.HTTPError as exc:
            return failed(f"Discovery failed ({type(exc).__name__})")
    if response.status_code != 200:
        return failed(f"Discovery returned HTTP {response.status_code} for {url}")
    try:
        document = response.json()
    except ValueError:
        return failed("Discovery did not return JSON")
    if not isinstance(document, dict):
        return failed("Discovery did not return a JSON object")
    reported = document.get("issuer")
    reported_issuer = reported if isinstance(reported, str) else None
    if reported_issuer != expected:
        return failed(
            f"The provider reports issuer {reported_issuer!r}; it must match {expected!r} exactly",
            reported_issuer,
        )
    endpoint = document.get("authorization_endpoint")
    if not isinstance(endpoint, str) or not endpoint.startswith("https://"):
        return failed("Discovery has no https authorization_endpoint", reported_issuer)
    scopes = document.get("scopes_supported")
    supported = (
        [scope for scope in scopes if isinstance(scope, str)][:MAX_SCOPES_REPORTED]
        if isinstance(scopes, list)
        else []
    )
    return OidcTestResult(
        ok=True,
        issuer=reported_issuer,
        authorization_endpoint=endpoint,
        scopes_supported=supported,
        error=None,
    )


# GitLab


def _gitlab_out(settings: GitLabSettings, token: bool) -> GitLabConfig:
    return GitLabConfig(
        source=settings.source,
        url=settings.url,
        token="configured" if token else "not_set",
        timeout_seconds=settings.timeout_seconds,
        sync_interval_minutes=settings.sync_interval_minutes,
    )


def gitlab_config(db: Session) -> GitLabConfig:
    """The GitLab settings in force; NotStored when there are none."""
    if deployment_gitlab_present():
        settings = load_deployment_gitlab_settings()
        if settings is None:  # pragma: no cover - present means configured or an error
            raise NotStored
        return _gitlab_out(settings, True)
    value = read_setting(db, GITLAB)
    if value is None:
        raise NotStored
    return GitLabConfig(
        source="database",
        url=str(value.get("url", "")),
        token="configured" if secret_stored(db, GITLAB_TOKEN) else "not_set",
        timeout_seconds=float(value.get("timeout_seconds", 15)),
        sync_interval_minutes=int(value.get("sync_interval_minutes", 360)),
    )


def update_gitlab(db: Session, update: GitLabUpdate, actor: str, via: Via) -> GitLabConfig:
    refuse("Connecting GitLab")
    if deployment_gitlab_present():
        raise SettingsConflict("GitLab settings are managed by the deployment")
    try:
        url = gitlab_url(update.url.strip(), "url")
        timeout = checked_timeout(update.timeout_seconds, "timeout_seconds")
        interval = checked_interval(update.sync_interval_minutes, "sync_interval_minutes")
    except ConfigurationError as exc:
        raise SettingsInvalid(str(exc)) from exc
    box = _secret_box()
    previous = read_setting(db, GITLAB)
    if update.token is None:
        if not secret_stored(db, GITLAB_TOKEN):
            raise SettingsInvalid("A read_api token is required")
        if previous is None or previous.get("url") != url:
            raise SettingsInvalid("Enter the token again when changing the GitLab URL")
    elif box is None:
        raise SettingsConflict(CANNOT_STORE)

    write_setting(
        db,
        GITLAB,
        {"url": url, "timeout_seconds": timeout, "sync_interval_minutes": interval},
        actor,
    )
    if update.token is not None and box is not None:
        write_secret(db, GITLAB_TOKEN, update.token, box, actor)
    audit.record(
        db,
        actor=actor,
        action="settings.gitlab_updated",
        resource_type="settings",
        resource_id=GITLAB,
        details={
            "via": via,
            "url": url,
            "timeout_seconds": timeout,
            "sync_interval_minutes": interval,
            "token_replaced": update.token is not None,
        },
    )
    _finish(db)
    return gitlab_config(db)


def disconnect_gitlab(db: Session, actor: str) -> None:
    if deployment_gitlab_present():
        raise SettingsConflict("GitLab settings are managed by the deployment")
    previous = read_setting(db, GITLAB)
    if previous is None:
        raise NotStored
    delete_setting(db, GITLAB)
    delete_secret(db, GITLAB_TOKEN)
    audit.record(
        db,
        actor=actor,
        action="settings.gitlab_disconnected",
        resource_type="settings",
        resource_id=GITLAB,
        details={"url": previous.get("url")},
    )
    _finish(db)


_CHECK_STATUS: dict[str, Literal["pass", "warn", "fail"]] = {
    "ok": "pass",
    "warning": "warn",
    "unknown": "warn",
    "failed": "fail",
}


def _token_to_test(db: Session, url: str, token: str | None) -> str:
    if token is not None:
        register_secret(token)
        return token
    if deployment_gitlab_present():
        settings = load_deployment_gitlab_settings()
        stored_url, stored_token = (settings.url, settings.token) if settings else (None, None)
    else:
        value = read_setting(db, GITLAB)
        stored_url = str(value.get("url")) if value else None
        stored_token = read_secret_value(db, GITLAB_TOKEN, _secret_box()) if value else None
    if stored_token is None or stored_url != url:
        raise SettingsInvalid("Enter a token to test this URL")
    return stored_token


def _detail(check: Check | None, key: str) -> Any:
    return check.details.get(key) if check is not None else None


def check_gitlab_connection(
    db: Session, body: GitLabTest, transport: httpx.BaseTransport | None
) -> GitLabTestResult:
    """Run the connection diagnostics with these values. Nothing is stored."""
    try:
        url = gitlab_url(body.url.strip(), "url")
    except ConfigurationError as exc:
        raise SettingsInvalid(str(exc)) from exc
    try:
        token = _token_to_test(db, url, body.token)
    except ConfigurationError as exc:
        raise SettingsConflict(str(exc)) from exc
    # No database transaction stays open while GitLab is called.
    db.rollback()
    settings = GitLabSettings(url=url, token=token)
    with GitLabClient(settings, transport=transport) as client:
        report = run_diagnostics(client, url)

    checks = {check.id: check for check in report.checks}
    user_check = checks.get("user")
    username = _detail(user_check, "username")
    token_check = checks.get("token")
    scopes = _detail(token_check, "scopes")
    expires_at = _detail(token_check, "expires_at")
    failed = next((check for check in report.checks if check.status == "failed"), None)
    return GitLabTestResult(
        ok=report.status != "failed",
        version=report.version,
        user=GitLabUser(username=username, is_admin=bool(_detail(user_check, "is_admin")))
        if isinstance(username, str)
        else None,
        token_scopes=[str(scope) for scope in scopes] if isinstance(scopes, list) else None,
        token_expires_at=expires_at if isinstance(expires_at, str) else None,
        checks=[
            CheckResult(name=check.id, status=_CHECK_STATUS[check.status], message=check.summary)
            for check in report.checks
        ],
        error=failed.summary if failed is not None else None,
    )


# GitHub sign-in (docs/SIGN_IN.md)


def _github_out(
    settings: GitHubSignInSettings, secret: bool, public_url: str
) -> GitHubSignInConfig:
    teams = settings.team_roles
    return GitHubSignInConfig(
        source=settings.source,
        client_id=settings.client_id,
        client_secret="configured" if secret else "not_set",
        organization=settings.organization,
        admin_teams=sorted(teams.get(Role.ADMIN, ())),
        analyst_teams=sorted(teams.get(Role.ANALYST, ())),
        auditor_teams=sorted(teams.get(Role.AUDITOR, ())),
        manager_teams=sorted(teams.get(Role.MANAGER, ())),
        finance_teams=sorted(teams.get(Role.FINANCE, ())),
        redirect_uri=redirect_uri(public_url),
    )


def github_signin_config(db: Session, public_url: str) -> GitHubSignInConfig:
    """The GitHub sign-in settings in force; NotStored when there are none."""
    if deployment_github_signin_present():
        settings = load_deployment_github_signin()
        if settings is None:  # pragma: no cover - present means configured or an error
            raise NotStored
        return _github_out(settings, True, public_url)
    value = read_setting(db, GITHUB_SIGNIN)
    if value is None:
        raise NotStored
    return _github_out(
        github_signin_from_value(value, None),
        secret_stored(db, GITHUB_SIGNIN_CLIENT_SECRET),
        public_url,
    )


def update_github_signin(
    db: Session, update: GitHubSignInUpdate, actor: str, public_url: str
) -> GitHubSignInConfig:
    if deployment_github_signin_present():
        raise SettingsConflict("GitHub sign-in is managed by the deployment")
    box = _secret_box()
    if update.client_secret is not None and box is None:
        raise SettingsConflict(CANNOT_STORE)
    try:
        checked = checked_settings(
            client_id=update.client_id,
            client_secret=None,
            organization=update.organization,
            teams={
                Role.ADMIN: update.admin_teams,
                Role.ANALYST: update.analyst_teams,
                Role.AUDITOR: update.auditor_teams,
                Role.MANAGER: update.manager_teams,
                Role.FINANCE: update.finance_teams,
            },
            names=FIELD_NAMES,
            source="database",
        )
    except ConfigurationError as exc:
        raise SettingsInvalid(str(exc)) from exc

    previous = read_setting(db, GITHUB_SIGNIN)
    stored = secret_stored(db, GITHUB_SIGNIN_CLIENT_SECRET)
    if update.client_secret is None:
        if not stored:
            raise SettingsInvalid("Enter the OAuth App's client secret")
        if previous is None or previous.get("client_id") != checked.client_id:
            raise SettingsInvalid("Enter the client secret again when changing the client ID")

    teams = {role.value: sorted(checked.team_roles[role]) for role in Role}
    write_setting(
        db,
        GITHUB_SIGNIN,
        {"client_id": checked.client_id, "organization": checked.organization, "teams": teams},
        actor,
    )
    if update.client_secret is not None and box is not None:
        write_secret(db, GITHUB_SIGNIN_CLIENT_SECRET, update.client_secret, box, actor)
    audit.record(
        db,
        actor=actor,
        action="settings.github_signin_updated",
        resource_type="settings",
        resource_id=GITHUB_SIGNIN,
        details={
            "client_id": checked.client_id,
            "organization": checked.organization,
            "teams": teams,
            "client_secret_replaced": update.client_secret is not None,
        },
    )
    _finish(db)
    return github_signin_config(db, public_url)


def remove_github_signin(db: Session, actor: str, provider_admins: bool) -> None:
    """Turn GitHub sign-in off. Refused when it is the only way an administrator can sign in;
    ``provider_admins`` says whether the identity provider maps a group to administrators."""
    if deployment_github_signin_present():
        raise SettingsConflict("GitHub sign-in is managed by the deployment")
    if read_setting(db, GITHUB_SIGNIN) is None:
        raise NotStored
    delete_setting(db, GITHUB_SIGNIN)
    delete_secret(db, GITHUB_SIGNIN_CLIENT_SECRET)
    db.flush()
    try:
        local.check_admin_remains(db, provider_admins)
    except local.LastAdministrator as exc:
        db.rollback()
        raise SettingsConflict(
            "Administrators could not sign in without GitHub: give a local account or an "
            "identity provider group the administrator role first"
        ) from exc
    audit.record(
        db,
        actor=actor,
        action="settings.github_signin_removed",
        resource_type="settings",
        resource_id=GITHUB_SIGNIN,
    )
    _finish(db)
