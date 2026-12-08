"""Effective configuration for administrators, and changing what the web UI may change.

Secrets are reported only as set or not set. The identity provider and GitLab sections can be
changed here unless the deployment's environment sets them (ADR-0008).
"""

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated, Literal

import httpx
from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from baluarte import __version__
from baluarte.api.v1.compliance import compliance_errors
from baluarte.api.v1.gitlab import gitlab_transport
from baluarte.auth.dependencies import (
    Principal,
    auth_settings,
    database,
    require_deployment,
)
from baluarte.auth.roles import Permission, Role
from baluarte.auth.settings import AuthSettings
from baluarte.changes import settings as change_settings
from baluarte.changes.settings import ChangeEvidenceSettings
from baluarte.config import database_url
from baluarte.configuration import service
from baluarte.configuration.crypto import load_secret_box
from baluarte.configuration.schemas import (
    GitHubSignInConfig,
    GitHubSignInUpdate,
    GitLabConfig,
    GitLabTest,
    GitLabTestResult,
    GitLabUpdate,
    OidcConfig,
    OidcTest,
    OidcTestResult,
    OidcUpdate,
    Source,
)
from baluarte.configuration.service import CANNOT_STORE
from baluarte.configuration.write_tokens import TokenInvalid, TokenStatus, WriteToken
from baluarte.integrations.gitlab.settings import load_gitlab_settings
from baluarte.labels import write_token
from baluarte.policy import changes, deadlines
from baluarte.policy.deadlines import FindingDeadlines
from baluarte.remediation import write_token as remediation_token
from baluarte.settings import ConfigurationError, load_logging_settings
from baluarte.templates import write_token as template_token

router = APIRouter(prefix="/settings", tags=["settings"])

logger = logging.getLogger(__name__)


def oidc_transport() -> httpx.BaseTransport | None:
    """The HTTP transport for identity provider discovery tests; None uses the network."""
    return None


@contextmanager
def http_errors() -> Iterator[None]:
    try:
        yield
    except service.NotStored as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not configured") from exc
    except service.SettingsInvalid as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    except service.SettingsConflict as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except ConfigurationError as exc:
        logger.error("settings: %s", exc)
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc


SecretState = Literal["configured", "not_set"]
Admin = Annotated[Principal, Depends(require_deployment(Permission.SETTINGS_MANAGE))]
Database = Annotated[Session, Depends(database)]


class LoggingInfo(BaseModel):
    level: str
    format: str


class DatabaseInfo(BaseModel):
    host: str | None
    port: int | None
    name: str | None
    user: str | None
    ssl_mode: str | None
    password: SecretState


class AuthenticationInfo(BaseModel):
    source: Source
    public_url: str
    issuer: str
    client_id: str
    client_secret: SecretState
    scopes: str
    roles_claim: str
    group_roles: dict[Role, list[str]]
    session_idle_minutes: int
    session_lifetime_minutes: int


class GitLabInfo(BaseModel):
    source: Source
    url: str
    token: SecretState
    timeout_seconds: float
    sync_interval_minutes: int


class SettingsInfo(BaseModel):
    version: str
    # The key that seals secrets entered in the web UI (BALUARTE_SECRET_KEY_FILE).
    secret_key: SecretState
    logging: LoggingInfo | None
    database: DatabaseInfo | None
    gitlab: GitLabInfo | None
    authentication: AuthenticationInfo


def _state(value: object) -> SecretState:
    return "configured" if value else "not_set"


@router.get("", response_model=SettingsInfo, summary="Effective settings (no secret values)")
def read_settings(
    _: Admin,
    auth: Annotated[AuthSettings, Depends(auth_settings)],
) -> SettingsInfo:
    try:
        logging_settings = load_logging_settings()
        logging_info: LoggingInfo | None = LoggingInfo(
            level=logging_settings.level, format=logging_settings.format
        )
    except ConfigurationError:
        logging_info = None
    try:
        url = database_url()
        ssl_mode = url.query.get("sslmode")
        database: DatabaseInfo | None = DatabaseInfo(
            host=url.host,
            port=url.port,
            name=url.database,
            user=url.username,
            ssl_mode=ssl_mode if isinstance(ssl_mode, str) else None,
            password=_state(url.password),
        )
    except ConfigurationError:
        database = None
    try:
        gitlab_settings = load_gitlab_settings()
    except ConfigurationError:
        gitlab_settings = None
    gitlab = (
        GitLabInfo(
            source=gitlab_settings.source,
            url=gitlab_settings.url,
            token=_state(gitlab_settings.token),
            timeout_seconds=gitlab_settings.timeout_seconds,
            sync_interval_minutes=gitlab_settings.sync_interval_minutes,
        )
        if gitlab_settings
        else None
    )
    return SettingsInfo(
        version=__version__,
        secret_key="configured" if service.secret_key_configured() else "not_set",
        logging=logging_info,
        database=database,
        gitlab=gitlab,
        authentication=AuthenticationInfo(
            source=auth.source,
            public_url=auth.public_url,
            issuer=auth.issuer,
            client_id=auth.client_id,
            client_secret=_state(auth.client_secret),
            scopes=auth.scopes,
            roles_claim=auth.roles_claim,
            group_roles={role: sorted(groups) for role, groups in auth.group_roles.items()},
            session_idle_minutes=int(auth.session_idle.total_seconds() // 60),
            session_lifetime_minutes=int(auth.session_lifetime.total_seconds() // 60),
        ),
    )


Auth = Annotated[AuthSettings, Depends(auth_settings)]


@router.get(
    "/github-signin",
    response_model=GitHubSignInConfig,
    summary="GitHub sign-in settings",
    responses={404: {"description": "Not configured"}},
)
def read_github_signin(_: Admin, auth: Auth, db: Database) -> GitHubSignInConfig:
    with http_errors():
        return service.github_signin_config(db, auth.public_url)


@router.put(
    "/github-signin",
    response_model=GitHubSignInConfig,
    summary="Set up or change GitHub sign-in",
    description="409 when the deployment sets it. The client secret is required the first "
    "time and when the client ID changes; it is never returned. Requires the `X-CSRF-Token` "
    "header.",
)
def write_github_signin(
    body: GitHubSignInUpdate, principal: Admin, auth: Auth, db: Database
) -> GitHubSignInConfig:
    with http_errors():
        return service.update_github_signin(db, body, principal.actor, auth.public_url)


@router.delete(
    "/github-signin",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Turn GitHub sign-in off",
    description="409 when the deployment sets it, or when administrators could then no longer "
    "sign in. Requires the `X-CSRF-Token` header.",
)
def delete_github_signin(principal: Admin, auth: Auth, db: Database) -> Response:
    with http_errors():
        service.remove_github_signin(
            db,
            principal.actor,
            auth.provider_configured and bool(auth.group_roles.get(Role.ADMIN)),
        )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/oidc", response_model=OidcConfig, summary="Identity provider settings")
def read_oidc(_: Admin, db: Database) -> OidcConfig:
    with http_errors():
        return service.oidc_config(db)


@router.put(
    "/oidc",
    response_model=OidcConfig,
    summary="Change the identity provider settings",
    description="409 when the deployment sets them. Takes effect for new sign-ins; existing "
    "sessions keep their roles until they end.",
)
def write_oidc(body: OidcUpdate, principal: Admin, db: Database) -> OidcConfig:
    with http_errors():
        return service.update_oidc(db, body, principal.actor, "settings")


@router.post(
    "/oidc/test", response_model=OidcTestResult, summary="Check an issuer's discovery document"
)
def test_oidc(
    body: OidcTest,
    _: Admin,
    transport: Annotated[httpx.BaseTransport | None, Depends(oidc_transport)],
) -> OidcTestResult:
    with http_errors():
        return service.check_oidc_discovery(body.issuer, transport)


@router.get("/gitlab", response_model=GitLabConfig, summary="GitLab connection settings")
def read_gitlab(_: Admin, db: Database) -> GitLabConfig:
    with http_errors():
        return service.gitlab_config(db)


@router.put(
    "/gitlab",
    response_model=GitLabConfig,
    summary="Change the GitLab connection",
    description="409 when the deployment sets it. The token must be entered again when the "
    "URL changes.",
)
def write_gitlab(body: GitLabUpdate, principal: Admin, db: Database) -> GitLabConfig:
    with http_errors():
        return service.update_gitlab(db, body, principal.actor, "settings")


@router.delete(
    "/gitlab",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Disconnect GitLab",
    description="Removes the stored URL and token. Collected data is kept. 409 when the "
    "deployment sets the connection.",
)
def delete_gitlab(principal: Admin, db: Database) -> Response:
    with http_errors():
        service.disconnect_gitlab(db, principal.actor)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/gitlab/test",
    response_model=GitLabTestResult,
    summary="Test a GitLab URL and token without saving them",
)
def test_gitlab(
    body: GitLabTest,
    _: Admin,
    db: Database,
    transport: Annotated[httpx.BaseTransport | None, Depends(gitlab_transport)],
) -> GitLabTestResult:
    with http_errors():
        return service.check_gitlab_connection(db, body, transport)


class GovernanceSettings(BaseModel):
    # Baseline changes (new versions, assignments, unassignments) wait for someone other than
    # the proposer to approve them. Off by default, so a single-user install is not locked out.
    require_review: bool


@router.get(
    "/governance", response_model=GovernanceSettings, summary="Baseline change review setting"
)
def read_governance(_: Admin, db: Database) -> GovernanceSettings:
    return GovernanceSettings(require_review=changes.review_required(db))


@router.put(
    "/governance",
    response_model=GovernanceSettings,
    summary="Require a second person to approve baseline changes",
    description="Applies to changes made from now on; changes already in force stay. Turning "
    "it off leaves proposed changes waiting for a decision. 409 `below_minimum` when the "
    "operating profile requires review and no compliance exception for `change-review` is in "
    "force. Audited as `settings.governance_updated`.",
)
def write_governance(
    body: GovernanceSettings, principal: Admin, db: Database
) -> GovernanceSettings:
    with compliance_errors():
        changes.set_review_required(db, body.require_review, principal.actor)
    db.commit()
    return GovernanceSettings(require_review=changes.review_required(db))


@router.get(
    "/change-evidence",
    response_model=ChangeEvidenceSettings,
    summary="How change evidence is collected",
)
def read_change_evidence(_: Admin, db: Database) -> ChangeEvidenceSettings:
    return change_settings.load(db)


@router.put(
    "/change-evidence",
    response_model=ChangeEvidenceSettings,
    summary="Set the change look-back, re-read window and production environments",
    description="`lookback_days` (1-730) bounds a project's first change collection; "
    "`redeploy_days` (1-30) is how long merged merge requests are read again so that later "
    "deployments are recorded; `production_environments` names the deployment environments "
    "recorded. A shorter look-back keeps the history already collected. Audited as "
    "`settings.change_evidence_updated`.",
)
def write_change_evidence(
    body: ChangeEvidenceSettings, principal: Admin, db: Database
) -> ChangeEvidenceSettings:
    change_settings.save(db, body, principal.actor)
    db.commit()
    return change_settings.load(db)


@router.get(
    "/finding-deadlines",
    response_model=FindingDeadlines,
    summary="Default days from a finding opening to its deadline, per severity",
)
def read_finding_deadlines(_: Admin, db: Database) -> FindingDeadlines:
    return deadlines.load(db)


@router.put(
    "/finding-deadlines",
    response_model=FindingDeadlines,
    summary="Set the default finding deadlines",
    description="Days (1-730) per severity from the day a finding opens to its deadline. They "
    "apply to deadlines set from now on, and to default deadlines moved by a change of severity; "
    "deadlines already set stay. Audited as `settings.finding_deadlines_updated`.",
)
def write_finding_deadlines(
    body: FindingDeadlines, principal: Admin, db: Database
) -> FindingDeadlines:
    deadlines.save(db, body, principal.actor)
    db.commit()
    return deadlines.load(db)


class WriteTokenIn(BaseModel):
    # Checked by ``write_tokens.checked``, which answers 422 ``token_invalid``.
    token: str = Field(max_length=4096)


def _token_status(db: Session, kind: WriteToken) -> TokenStatus:
    try:
        return kind.status(db)
    except ConfigurationError as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc


def _save_token(
    kind: WriteToken,
    body: WriteTokenIn,
    principal: Principal,
    db: Session,
    transport: httpx.BaseTransport | None,
) -> TokenStatus:
    try:
        box = load_secret_box()
        gitlab = load_gitlab_settings()
    except ConfigurationError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    if box is None:
        raise HTTPException(status.HTTP_409_CONFLICT, CANNOT_STORE)
    try:
        kind.save(db, body.token, box, gitlab, principal.actor, transport)
    except TokenInvalid as exc:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            {"code": "token_invalid", "message": str(exc), "reasons": []},
        ) from None
    db.commit()
    return _token_status(db, kind)


def _remove_token(kind: WriteToken, principal: Principal, db: Session, missing: str) -> Response:
    if not kind.remove(db, principal.actor):
        raise HTTPException(status.HTTP_404_NOT_FOUND, missing)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/label-write-token",
    response_model=TokenStatus,
    summary="Whether a label write token is stored, and what GitLab reported about it",
    description="Never returns the token. `writes_enabled` is the deployment's "
    "`BALUARTE_LABEL_WRITES`; label plans are applied only while it is true and a token is "
    "stored. Issue plans use the same token behind `BALUARTE_ISSUE_WRITES`.",
)
def read_label_write_token(_: Admin, db: Database) -> TokenStatus:
    return _token_status(db, write_token.TOKEN)


@router.put(
    "/label-write-token",
    response_model=TokenStatus,
    summary="Store or replace the label write token",
    description="The token is sealed (ADR-0008) and used only to apply approved label and "
    "issue plans. "
    "It is checked with `GET /personal_access_tokens/self` and stored even when the check "
    "fails; `check_error` then says why. 422 `token_invalid` for an empty or overlong token; "
    "409 when secrets cannot be stored. Audited as `settings.label_write_token_set` or "
    "`_replaced`, without the token.",
)
def write_label_write_token(
    body: WriteTokenIn,
    principal: Admin,
    db: Database,
    transport: Annotated[httpx.BaseTransport | None, Depends(gitlab_transport)],
) -> TokenStatus:
    return _save_token(write_token.TOKEN, body, principal, db, transport)


@router.delete(
    "/label-write-token",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove the label write token",
    description="Label plans cannot be applied until a token is stored again. Audited as "
    "`settings.label_write_token_removed`; 404 when none is stored.",
)
def delete_label_write_token(principal: Admin, db: Database) -> Response:
    return _remove_token(write_token.TOKEN, principal, db, "No label write token is stored")


@router.get(
    "/remediation-write-token",
    response_model=TokenStatus,
    summary="Whether a remediation write token is stored, and what GitLab reported about it",
    description="Never returns the token. `writes_enabled` is the deployment's "
    "`BALUARTE_REMEDIATION_WRITES`; remediation plans are applied only while it is true and a "
    "token is stored.",
)
def read_remediation_write_token(_: Admin, db: Database) -> TokenStatus:
    return _token_status(db, remediation_token.TOKEN)


@router.put(
    "/remediation-write-token",
    response_model=TokenStatus,
    summary="Store or replace the remediation write token",
    description="Separate from the read token and the label write token. The token is sealed "
    "(ADR-0008) and used only to apply approved remediation plans (ADR-0012). It is checked "
    "with `GET /personal_access_tokens/self` and stored even when the check fails; "
    "`check_error` then says why. 422 `token_invalid` for an empty or overlong token; 409 when "
    "secrets cannot be stored. Audited as `settings.remediation_write_token_set` or "
    "`_replaced`, without the token.",
)
def write_remediation_write_token(
    body: WriteTokenIn,
    principal: Admin,
    db: Database,
    transport: Annotated[httpx.BaseTransport | None, Depends(gitlab_transport)],
) -> TokenStatus:
    return _save_token(remediation_token.TOKEN, body, principal, db, transport)


@router.delete(
    "/remediation-write-token",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove the remediation write token",
    description="Remediation plans cannot be applied until a token is stored again. Audited as "
    "`settings.remediation_write_token_removed`; 404 when none is stored.",
)
def delete_remediation_write_token(principal: Admin, db: Database) -> Response:
    return _remove_token(
        remediation_token.TOKEN, principal, db, "No remediation write token is stored"
    )


@router.get(
    "/template-write-token",
    response_model=TokenStatus,
    summary="Whether a template write token is stored, and what GitLab reported about it",
    description="Never returns the token. `writes_enabled` is the deployment's "
    "`BALUARTE_TEMPLATE_WRITES`; change sets are applied only while it is true and a token is "
    "stored.",
)
def read_template_write_token(_: Admin, db: Database) -> TokenStatus:
    return _token_status(db, template_token.TOKEN)


@router.put(
    "/template-write-token",
    response_model=TokenStatus,
    summary="Store or replace the template write token",
    description="Separate from the read token and the label and remediation write tokens. The "
    "token is sealed (ADR-0008) and used only to apply, continue and roll back approved change "
    "sets. It is checked with `GET /personal_access_tokens/self` and stored even when the check "
    "fails; `check_error` then says why. 422 `token_invalid` for an empty or overlong token; 409 "
    "when secrets cannot be stored. Audited as `settings.template_write_token_set` or "
    "`_replaced`, without the token.",
)
def write_template_write_token(
    body: WriteTokenIn,
    principal: Admin,
    db: Database,
    transport: Annotated[httpx.BaseTransport | None, Depends(gitlab_transport)],
) -> TokenStatus:
    return _save_token(template_token.TOKEN, body, principal, db, transport)


@router.delete(
    "/template-write-token",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove the template write token",
    description="Change sets cannot be applied until a token is stored again. Audited as "
    "`settings.template_write_token_removed`; 404 when none is stored.",
)
def delete_template_write_token(principal: Admin, db: Database) -> Response:
    return _remove_token(template_token.TOKEN, principal, db, "No template write token is stored")
