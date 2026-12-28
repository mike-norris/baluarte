"""Connections: the GitLab deployments a workspace collects from (ADR-0013, roadmap M11.3).

Reading the list needs inventory access; adding, changing, testing, collecting and removing need
settings management. Tokens are write-only: the API says whether one is stored, never what it is.
Nothing is ever written to GitLab.
"""

import secrets
from datetime import UTC, datetime
from typing import Annotated, Any, Literal

import httpx
from fastapi import APIRouter, Depends, HTTPException, Path, status
from pydantic import AwareDatetime, BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from baluarte import audit, connections
from baluarte.api.v1.gitlab import gitlab_transport
from baluarte.auth.dependencies import Principal, auth_settings, database, require
from baluarte.auth.roles import Permission
from baluarte.auth.settings import AuthSettings
from baluarte.configuration.crypto import SecretUnavailable, load_secret_box
from baluarte.configuration.store import (
    delete_secret,
    read_secret_value,
    secret_stored,
    write_secret,
)
from baluarte.connections import ConnectionConflict, ConnectionRefused
from baluarte.db.models import GitLabInstance, WebhookDelivery, WebhookRelay
from baluarte.integrations.bitbucket import webhooks as bitbucket_webhooks
from baluarte.integrations.github import app_setup, relay, webhooks
from baluarte.integrations.github import writer as github_writer
from baluarte.integrations.github.capabilities import (
    FIX_PROBE,
    LABEL_PROBE,
    FixPermission,
    fix_permission,
)
from baluarte.integrations.gitlab.client import GitLabClient, GitLabError
from baluarte.integrations.gitlab.diagnostics import DiagnosticsReport, run_diagnostics
from baluarte.integrations.gitlab.freshness import (
    Freshness,
    KindFreshness,
    connection_freshness,
)
from baluarte.integrations.gitlab.jobs import collection_kinds
from baluarte.integrations.gitlab.settings import GitLabSettings
from baluarte.jobs import queue
from baluarte.policy.evaluation.runner import request_connection_evaluation
from baluarte.settings import ConfigurationError
from baluarte.workspaces import configured_settings

router = APIRouter(prefix="/connections", tags=["connections"])

ConnectionId = Annotated[int, Path(ge=1)]


class GitHubFixes(BaseModel):
    """Whether approved fixes (ADR-0027) or change sets (ADR-0028) can be applied."""

    # BALUARTE_GITHUB_WRITES for fixes, BALUARTE_GITHUB_TEMPLATE_WRITES for change sets,
    # BALUARTE_GITHUB_LABEL_WRITES for label plans.
    writes_enabled: bool
    # Only GitHub App connections are written to, never token ones.
    app: bool
    # The App's Administration (Issues for label plans) permission as the last collection read it.
    permission: FixPermission
    allowed: bool


def _write_access(row: GitLabInstance, enabled: bool, probe: str = FIX_PROBE) -> GitHubFixes:
    permission = fix_permission(row.capability_snapshot, probe)
    app = row.auth_kind == "app"
    return GitHubFixes(
        writes_enabled=enabled,
        app=app,
        permission=permission,
        allowed=enabled and app and permission == "write",
    )


class ConnectionOut(BaseModel):
    id: int
    provider: str
    name: str | None
    url: str
    # The primary connection is set in the deployment or on the Settings page.
    primary: bool
    source: Literal["deployment", "settings_page", "connections_page"]
    paused: bool
    token: Literal["configured", "not_set"]
    timeout_seconds: float
    sync_interval_minutes: int
    allow_private_network: bool
    # Bitbucket only: an administrator acknowledged the workspace is on a paid plan.
    paid_plan: bool = False
    # How the connection authenticates: ``token``, or for GitHub ``app`` (an App installation).
    auth_kind: Literal["token", "app"] = "token"
    app_id: int | None = None
    installation_id: int | None = None
    version: str | None
    edition: str | None
    created_at: AwareDatetime
    health: Freshness
    collections: dict[str, KindFreshness]
    # GitHub connections only.
    fixes: GitHubFixes | None = None
    change_sets: GitHubFixes | None = None
    label_plans: GitHubFixes | None = None


class ConnectionList(BaseModel):
    connections: list[ConnectionOut]


def _out(db: Session, row: GitLabInstance, primary: GitLabSettings | None) -> ConnectionOut:
    is_primary = connections.is_primary(row, primary)
    if is_primary and primary is not None:
        source: Literal["deployment", "settings_page", "connections_page"] = (
            "deployment" if primary.source == "deployment" else "settings_page"
        )
        timeout, interval, token = primary.timeout_seconds, primary.sync_interval_minutes, True
    else:
        source = "connections_page"
        timeout, interval = row.timeout_seconds, row.sync_interval_minutes
        token = secret_stored(db, connections.token_name(row.id))
    health, kinds = connection_freshness(db, row.id, interval)
    github = row.provider == "github"
    return ConnectionOut(
        id=row.id,
        provider=row.provider,
        name=row.name,
        url=row.base_url,
        primary=is_primary,
        source=source,
        paused=row.paused,
        token="configured" if token else "not_set",
        timeout_seconds=timeout,
        sync_interval_minutes=interval,
        allow_private_network=row.allow_private_network,
        paid_plan=row.paid_plan,
        auth_kind=row.auth_kind,  # type: ignore[arg-type]
        app_id=row.app_id,
        installation_id=row.installation_id,
        version=row.version,
        edition=row.edition,
        created_at=row.created_at,
        health=health,
        collections=kinds,
        fixes=_write_access(row, github_writer.writes_enabled()) if github else None,
        change_sets=_write_access(row, github_writer.template_writes_enabled()) if github else None,
        label_plans=(
            _write_access(row, github_writer.label_writes_enabled(), LABEL_PROBE)
            if github
            else None
        ),
    )


@router.get(
    "",
    response_model=ConnectionList,
    summary="List connections and their health",
    description="Connections not removed, oldest first. `health` is the worst freshness of the "
    "connection's inventory collections.",
)
def list_connections(
    _: Annotated[Principal, Depends(require(Permission.INVENTORY_READ))],
    db: Annotated[Session, Depends(database)],
) -> ConnectionList:
    primary = configured_settings()
    return ConnectionList(connections=[_out(db, row, primary) for row in connections.active(db)])


class ConnectionCreate(BaseModel):
    name: str = Field(default="", max_length=200)
    url: str = Field(max_length=2000)
    token: str = Field(min_length=1, max_length=1000, repr=False)
    timeout_seconds: float = 15
    sync_interval_minutes: int = 360
    allow_private_network: bool = False


class GitHubConnectionCreate(BaseModel):
    """A GitHub.com organization, read with a fine-grained token or a GitHub App installation."""

    name: str = Field(default="", max_length=200)
    organization: str = Field(min_length=1, max_length=39)
    auth_kind: Literal["token", "app"] = "token"
    # The fine-grained token, or the App's private key (PEM).
    secret: str = Field(min_length=1, max_length=10000, repr=False)
    app_id: int | None = Field(default=None, ge=1)
    installation_id: int | None = Field(default=None, ge=1)
    timeout_seconds: float = 15
    sync_interval_minutes: int = 360


class BitbucketConnectionCreate(BaseModel):
    """A Bitbucket Cloud workspace, read with an Atlassian API token and its account's e-mail."""

    name: str = Field(default="", max_length=200)
    workspace: str = Field(min_length=1, max_length=62)
    email: str = Field(min_length=3, max_length=320)
    token: str = Field(min_length=1, max_length=1000, repr=False)
    timeout_seconds: float = 15
    sync_interval_minutes: int = 360


class ConnectionUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=200)
    token: str | None = Field(default=None, min_length=1, max_length=1000, repr=False)
    # A Bitbucket connection's account e-mail address, given with a new token.
    email: str | None = Field(default=None, min_length=3, max_length=320)
    timeout_seconds: float | None = None
    sync_interval_minutes: int | None = None
    allow_private_network: bool | None = None
    paused: bool | None = None
    # Bitbucket only: acknowledge (or withdraw) that the workspace is on a paid plan.
    paid_plan: bool | None = None


_ERRORS: dict[int | str, dict[str, Any]] = {
    404: {"description": "No such connection, or it was removed"},
    409: {"description": "Not allowed for this connection, or no key to seal its token"},
    422: {"description": "Invalid settings, or the URL resolves to a refused address"},
}


def _refused(exc: Exception) -> HTTPException:
    if isinstance(exc, ConnectionConflict):
        return HTTPException(status.HTTP_409_CONFLICT, str(exc))
    if isinstance(exc, LookupError):
        return HTTPException(status.HTTP_404_NOT_FOUND, "No such connection")
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc))


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=ConnectionOut,
    summary="Add a GitLab connection",
    description="The URL must be https and its host must resolve only to public addresses, "
    "unless `allow_private_network` is set; loopback, link-local and metadata addresses are "
    "always refused. The token is sealed and never returned. Adding the URL of a removed "
    "connection restores it with its data. Requires the `X-CSRF-Token` header.",
    responses=_ERRORS,
)
def add_connection(
    body: ConnectionCreate,
    principal: Annotated[Principal, Depends(require(Permission.SETTINGS_MANAGE))],
    db: Annotated[Session, Depends(database)],
) -> ConnectionOut:
    try:
        row = connections.add(
            db,
            name=body.name,
            url=body.url,
            token=body.token,
            timeout_seconds=body.timeout_seconds,
            sync_interval_minutes=body.sync_interval_minutes,
            allow_private_network=body.allow_private_network,
            actor=principal.actor,
        )
    except (ConnectionRefused, ConnectionConflict) as exc:
        raise _refused(exc) from exc
    db.commit()
    return _out(db, row, configured_settings())


@router.post(
    "/github",
    status_code=status.HTTP_201_CREATED,
    response_model=ConnectionOut,
    summary="Add a GitHub.com organization",
    description="Its URL is `https://github.com/<organization>`. `auth_kind` `token` takes a "
    "fine-grained personal access token as `secret`; `app` takes the GitHub App's private key "
    "with `app_id` and `installation_id`. The credential is sealed and never returned. Only "
    "read permissions are needed (docs/GITHUB_INTEGRATION.md). Requires the `X-CSRF-Token` "
    "header.",
    responses=_ERRORS,
)
def add_github_connection(
    body: GitHubConnectionCreate,
    principal: Annotated[Principal, Depends(require(Permission.SETTINGS_MANAGE))],
    db: Annotated[Session, Depends(database)],
) -> ConnectionOut:
    try:
        row = connections.add_github(
            db,
            name=body.name,
            organization=body.organization,
            auth_kind=body.auth_kind,
            secret=body.secret,
            app_id=body.app_id,
            installation_id=body.installation_id,
            timeout_seconds=body.timeout_seconds,
            sync_interval_minutes=body.sync_interval_minutes,
            actor=principal.actor,
        )
    except (ConnectionRefused, ConnectionConflict) as exc:
        raise _refused(exc) from exc
    db.commit()
    return _out(db, row, configured_settings())


@router.post(
    "/bitbucket",
    status_code=status.HTTP_201_CREATED,
    response_model=ConnectionOut,
    summary="Add a Bitbucket Cloud workspace",
    description="Its URL is `https://bitbucket.org/<workspace>`. `token` is an Atlassian API "
    "token created with Bitbucket scopes, and `email` the address of the account it belongs to; "
    "both are sealed and never returned. Baluarte only reads, so read scopes are enough "
    "(docs/BITBUCKET_INTEGRATION.md). Requires the `X-CSRF-Token` header.",
    responses=_ERRORS,
)
def add_bitbucket_connection(
    body: BitbucketConnectionCreate,
    principal: Annotated[Principal, Depends(require(Permission.SETTINGS_MANAGE))],
    db: Annotated[Session, Depends(database)],
) -> ConnectionOut:
    try:
        row = connections.add_bitbucket(
            db,
            name=body.name,
            workspace=body.workspace,
            email=body.email,
            token=body.token,
            timeout_seconds=body.timeout_seconds,
            sync_interval_minutes=body.sync_interval_minutes,
            actor=principal.actor,
        )
    except (ConnectionRefused, ConnectionConflict) as exc:
        raise _refused(exc) from exc
    db.commit()
    return _out(db, row, configured_settings())


# Creating and installing the GitHub App from here (roadmap M22.3) -------------------------------


def github_transport() -> httpx.BaseTransport | None:
    """The HTTP transport for GitHub App setup calls; None uses the network. Overridden in
    tests."""
    return None


class GitHubAppStart(BaseModel):
    organization: str = Field(min_length=1, max_length=39)
    # Empty gives "Baluarte <organization>"; GitHub needs it unique and at most 34 characters.
    name: str = Field(default="", max_length=34)


class GitHubAppStarted(BaseModel):
    # The page on github.com to post the manifest to, as a form field named ``manifest``.
    action: str
    manifest: str


class GitHubAppCode(BaseModel):
    code: str = Field(min_length=1, max_length=200)
    state: str = Field(min_length=1, max_length=200)


class GitHubAppOut(BaseModel):
    id: int
    organization: str
    app_id: int
    slug: str
    created_at: AwareDatetime
    install_url: str


class GitHubAppInstallation(BaseModel):
    installation_id: int = Field(ge=1)


def _app_out(row: Any) -> GitHubAppOut:
    return GitHubAppOut(
        id=row.id,
        organization=row.organization,
        app_id=row.app_id,
        slug=row.slug,
        created_at=row.created_at,
        install_url=app_setup.install_url(row.slug),
    )


def _github_failed(exc: GitLabError) -> HTTPException:
    return HTTPException(status.HTTP_502_BAD_GATEWAY, f"GitHub: {exc}")


@router.post(
    "/github/app",
    response_model=GitHubAppStarted,
    summary="Start creating the GitHub App for an organization",
    description="Gives the github.com page to post the App's manifest to. The App asks for read "
    "permissions only and has no webhook. GitHub sends the browser back to "
    "`/connections/github-app` with a one-time code. Requires the `X-CSRF-Token` header.",
    responses=_ERRORS,
)
def start_github_app(
    body: GitHubAppStart,
    principal: Annotated[Principal, Depends(require(Permission.SETTINGS_MANAGE))],
    db: Annotated[Session, Depends(database)],
    settings: Annotated[AuthSettings, Depends(auth_settings)],
) -> GitHubAppStarted:
    try:
        started = app_setup.start(
            db,
            organization=body.organization,
            name=body.name,
            public_url=settings.public_url,
            actor=principal.actor,
        )
    except (ConnectionRefused, ConnectionConflict) as exc:
        raise _refused(exc) from exc
    db.commit()
    return GitHubAppStarted(action=started.action, manifest=started.manifest)


@router.post(
    "/github/app/conversion",
    response_model=GitHubAppOut,
    summary="Exchange GitHub's code for the App just created",
    description="Only the admin who started the setup, within an hour. The App's private key "
    "and webhook secret are sealed and never returned. Requires the `X-CSRF-Token` header.",
    responses=_ERRORS,
)
def convert_github_app(
    body: GitHubAppCode,
    principal: Annotated[Principal, Depends(require(Permission.SETTINGS_MANAGE))],
    db: Annotated[Session, Depends(database)],
    transport: Annotated[httpx.BaseTransport | None, Depends(github_transport)],
) -> GitHubAppOut:
    try:
        created = app_setup.convert(
            db, code=body.code, state=body.state, actor=principal.actor, transport=transport
        )
    except (ConnectionRefused, ConnectionConflict) as exc:
        raise _refused(exc) from exc
    except GitLabError as exc:
        raise _github_failed(exc) from exc
    db.commit()
    return _app_out(created.setup)


@router.get(
    "/github/app",
    response_model=list[GitHubAppOut],
    summary="GitHub Apps created here and waiting to be installed",
    responses=_ERRORS,
)
def list_github_apps(
    _: Annotated[Principal, Depends(require(Permission.SETTINGS_MANAGE))],
    db: Annotated[Session, Depends(database)],
) -> list[GitHubAppOut]:
    return [_app_out(row) for row in app_setup.waiting(db)]


@router.post(
    "/github/app/installation",
    status_code=status.HTTP_201_CREATED,
    response_model=ConnectionOut,
    summary="Connect the organization through the App's installation",
    description="GitHub sends the browser back with `installation_id`, which anyone could "
    "change, so it is checked with GitHub as the App: it must be an installation of an App "
    "created here, on the organization it was created for. Requires the `X-CSRF-Token` header.",
    responses=_ERRORS,
)
def install_github_app(
    body: GitHubAppInstallation,
    principal: Annotated[Principal, Depends(require(Permission.SETTINGS_MANAGE))],
    db: Annotated[Session, Depends(database)],
    transport: Annotated[httpx.BaseTransport | None, Depends(github_transport)],
) -> ConnectionOut:
    defaults = GitHubConnectionCreate.model_fields
    try:
        row = app_setup.install(
            db,
            installation_id=body.installation_id,
            actor=principal.actor,
            timeout_seconds=defaults["timeout_seconds"].default,
            sync_interval_minutes=defaults["sync_interval_minutes"].default,
            transport=transport,
        )
    except (ConnectionRefused, ConnectionConflict) as exc:
        raise _refused(exc) from exc
    except GitLabError as exc:
        raise _github_failed(exc) from exc
    db.commit()
    return _out(db, row, configured_settings())


@router.delete(
    "/github/app/{setup_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Forget a GitHub App created here but never installed",
    description="Its sealed key is deleted. The App stays on GitHub until someone deletes it "
    "there. Requires the `X-CSRF-Token` header.",
    responses=_ERRORS,
)
def forget_github_app(
    setup_id: Annotated[int, Path(ge=1)],
    principal: Annotated[Principal, Depends(require(Permission.SETTINGS_MANAGE))],
    db: Annotated[Session, Depends(database)],
) -> None:
    try:
        app_setup.forget(db, setup_id, principal.actor)
    except (ConnectionRefused, ConnectionConflict) as exc:
        raise _refused(exc) from exc
    db.commit()


@router.patch(
    "/{connection_id}",
    response_model=ConnectionOut,
    summary="Change a connection",
    description="Fields left out stay as they are. The primary connection's token and timing "
    "are changed on the Settings page; here only its name and pause. Requires the "
    "`X-CSRF-Token` header.",
    responses=_ERRORS,
)
def change_connection(
    connection_id: ConnectionId,
    body: ConnectionUpdate,
    principal: Annotated[Principal, Depends(require(Permission.SETTINGS_MANAGE))],
    db: Annotated[Session, Depends(database)],
) -> ConnectionOut:
    before = db.get(GitLabInstance, connection_id)
    plan_changed = (
        body.paid_plan is not None and before is not None and before.paid_plan != body.paid_plan
    )
    try:
        row = connections.change(
            db,
            connection_id,
            actor=principal.actor,
            name=body.name,
            token=body.token,
            email=body.email,
            timeout_seconds=body.timeout_seconds,
            sync_interval_minutes=body.sync_interval_minutes,
            allow_private_network=body.allow_private_network,
            paid_plan=body.paid_plan,
            paused=body.paused,
        )
    except (ConnectionRefused, ConnectionConflict, LookupError) as exc:
        raise _refused(exc) from exc
    if plan_changed:
        # The approval rule is judged differently on a paid plan: judge it again now.
        request_connection_evaluation(db, "connection_plan", connection_id)
    db.commit()
    return _out(db, row, configured_settings())


@router.delete(
    "/{connection_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove a connection",
    description="Stops collecting it and forgets its token. Its inventory, findings and evidence "
    "stay. Requires the `X-CSRF-Token` header.",
    responses=_ERRORS,
)
def remove_connection(
    connection_id: ConnectionId,
    principal: Annotated[Principal, Depends(require(Permission.SETTINGS_MANAGE))],
    db: Annotated[Session, Depends(database)],
) -> None:
    try:
        connections.remove(db, connection_id, principal.actor)
    except (ConnectionConflict, LookupError) as exc:
        raise _refused(exc) from exc
    db.commit()


@router.post(
    "/{connection_id}/diagnostics",
    response_model=DiagnosticsReport,
    summary="Test a connection and its token's permissions",
    description="The same checks as the Settings page's test. Always 200 when the checks ran; "
    "read `status`. Requires the `X-CSRF-Token` header.",
    responses=_ERRORS,
)
def diagnose_connection(
    connection_id: ConnectionId,
    principal: Annotated[Principal, Depends(require(Permission.SETTINGS_MANAGE))],
    db: Annotated[Session, Depends(database)],
    transport: Annotated[httpx.BaseTransport | None, Depends(gitlab_transport)],
) -> DiagnosticsReport:
    try:
        settings = connections.settings_for(db, connection_id, load_secret_box()).settings
    except (ConnectionRefused, ConfigurationError, SecretUnavailable) as exc:
        raise _refused(exc) from exc
    db.rollback()  # no transaction stays open while GitLab is called
    with GitLabClient(settings, transport=transport) as client:
        report = run_diagnostics(client, settings.url)
    audit.record(
        db,
        actor=principal.actor,
        action="connection.diagnostics_run",
        resource_type="gitlab_instance",
        resource_id=str(connection_id),
        details={
            "url": report.gitlab_url,
            "status": report.status,
            "checks": {check.id: check.status for check in report.checks},
        },
    )
    db.commit()
    return report


class CollectionQueued(BaseModel):
    job_ids: list[int]


@router.post(
    "/{connection_id}/collect",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=CollectionQueued,
    summary="Collect a connection now",
    description="Queues capability detection and group and project discovery for this "
    "connection; evaluation and the other collections follow. Requests within the same minute "
    "share the jobs. Requires the `X-CSRF-Token` header.",
    responses=_ERRORS,
)
def collect_connection(
    connection_id: ConnectionId,
    principal: Annotated[Principal, Depends(require(Permission.SETTINGS_MANAGE))],
    db: Annotated[Session, Depends(database)],
) -> CollectionQueued:
    row = db.get(GitLabInstance, connection_id)
    if row is None or row.removed_at is not None:
        raise _refused(LookupError(connection_id))
    if row.paused:
        raise _refused(ConnectionConflict("The connection is paused"))
    minute = datetime.now(UTC).strftime("%Y%m%dT%H%M")
    kinds = collection_kinds(row.provider)
    job_ids = [
        queue.enqueue(
            db,
            kind,
            f"{kind}:connection-{row.id}:{minute}",
            connections.payload_for(row.id),
            max_attempts=3,
        )
        for kind in kinds
    ]
    audit.record(
        db,
        actor=principal.actor,
        action="connection.collect_requested",
        resource_type="gitlab_instance",
        resource_id=str(row.id),
        details={"url": row.base_url, "job_ids": job_ids},
    )
    db.commit()
    return CollectionQueued(job_ids=job_ids)


# Webhooks (GitHub; roadmap M13.4b) ------------------------------------------------------------

WEBHOOK_EVENTS = sorted(webhooks.READS)
RECENT_DELIVERIES = 20


class WebhookDeliveryOut(BaseModel):
    delivery_id: str
    event: str
    action: str | None
    repository_id: int | None
    status: Literal["queued", "processed", "ignored", "failed"]
    received_at: AwareDatetime
    processed_at: AwareDatetime | None
    error: str | None
    # ``direct`` from GitHub, or pulled from the relay (M22.5).
    via: Literal["direct", "relay"]


class RelayOut(BaseModel):
    """Where deliveries wait outside the network, and how the last pulls went (M22.5)."""

    url: str
    created_by: str
    created_at: AwareDatetime
    last_pulled_at: AwareDatetime | None
    last_success_at: AwareDatetime | None
    last_error: str | None
    # How many deliveries the relay still held after the last pull, when it says.
    waiting: int | None
    pulled: int
    refused: int
    # Why the latest refused delivery was refused, and when.
    last_refused_at: AwareDatetime | None
    last_refusal: str | None


class WebhookOut(BaseModel):
    configured: bool
    # The address to give GitHub as the webhook's payload URL.
    url: str
    # The events Baluarte acts on; subscribe the webhook to these.
    events: list[str]
    deliveries: list[WebhookDeliveryOut]
    # Set when deliveries are pulled from a relay instead of sent to ``url``.
    relay: RelayOut | None = None


class RelayIn(BaseModel):
    url: str = Field(min_length=9, max_length=2000, description="The relay's HTTPS address")
    new_token: bool = Field(
        default=False, description="Generate a new pull token; the old one stops working at once"
    )


class RelaySetOut(BaseModel):
    url: str
    # Shown once, when generated: the relay needs it as its pull token. Sealed, never returned
    # again.
    pull_token: str | None
    contract: str


class RelayTestOut(BaseModel):
    ok: bool
    waiting: int | None
    error: str | None


class WebhookSecretOut(BaseModel):
    url: str
    # Shown once: GitHub needs it as the webhook's secret. It is sealed and never returned again.
    secret: str
    events: list[str]


def _hooked(db: Session, connection_id: int) -> GitLabInstance:
    """A GitHub or Bitbucket connection, which can take webhooks."""
    row = db.get(GitLabInstance, connection_id)
    if row is None or row.removed_at is not None:
        raise _refused(LookupError(connection_id))
    if row.provider not in ("github", "bitbucket"):
        raise _refused(
            ConnectionConflict("Webhooks are set up for GitHub and Bitbucket connections only")
        )
    return row


def _webhook_url(settings: AuthSettings, row: GitLabInstance) -> str:
    return f"{settings.public_url.rstrip('/')}/api/v1/webhooks/{row.provider}/{row.id}"


def _webhook_events(row: GitLabInstance) -> list[str]:
    return bitbucket_webhooks.EVENTS if row.provider == "bitbucket" else WEBHOOK_EVENTS


@router.get(
    "/{connection_id}/webhook",
    response_model=WebhookOut,
    summary="A GitHub or Bitbucket connection's webhook",
    description="Whether a webhook secret is set, the payload URL to give GitHub, the events to "
    f"subscribe and the latest {RECENT_DELIVERIES} deliveries.",
    responses=_ERRORS,
)
def read_webhook(
    connection_id: ConnectionId,
    _: Annotated[Principal, Depends(require(Permission.SETTINGS_MANAGE))],
    db: Annotated[Session, Depends(database)],
    settings: Annotated[AuthSettings, Depends(auth_settings)],
) -> WebhookOut:
    row = _hooked(db, connection_id)
    recent = db.scalars(
        select(WebhookDelivery)
        .where(WebhookDelivery.instance_id == row.id)
        .order_by(WebhookDelivery.received_at.desc(), WebhookDelivery.id.desc())
        .limit(RECENT_DELIVERIES)
    ).all()
    return WebhookOut(
        configured=secret_stored(db, webhooks.secret_name(row.id)),
        url=_webhook_url(settings, row),
        events=_webhook_events(row),
        deliveries=[
            WebhookDeliveryOut(
                delivery_id=item.delivery_id,
                event=item.event,
                action=item.action,
                repository_id=item.repository_id,
                status=item.status,  # type: ignore[arg-type]
                received_at=item.received_at,
                processed_at=item.processed_at,
                error=item.error,
                via=item.via,  # type: ignore[arg-type]
            )
            for item in recent
        ],
        relay=_relay_out(db.scalar(select(WebhookRelay).where(WebhookRelay.instance_id == row.id))),
    )


def _relay_out(row: WebhookRelay | None) -> RelayOut | None:
    if row is None:
        return None
    return RelayOut(
        url=row.url,
        created_by=row.created_by,
        created_at=row.created_at,
        last_pulled_at=row.last_pulled_at,
        last_success_at=row.last_success_at,
        last_error=row.last_error,
        waiting=row.waiting,
        pulled=row.pulled,
        refused=row.refused,
        last_refused_at=row.last_refused_at,
        last_refusal=row.last_refusal,
    )


def relay_resolver() -> connections.Resolver | None:
    """The DNS lookup for relay addresses; None uses the system's. Overridden in tests."""
    return None


@router.put(
    "/{connection_id}/webhook/relay",
    response_model=RelaySetOut,
    summary="Pull a connection's webhook deliveries from a relay",
    description="For a deployment GitHub cannot reach (docs/WEBHOOK_RELAY.md). Saves the relay's "
    "HTTPS address; the worker pulls its deliveries every few seconds and verifies each as a "
    "direct delivery. A pull token is generated the first time, or with `new_token`, and "
    "returned once; give it to the relay. Requires the `X-CSRF-Token` header. Audited (never the "
    "token).",
    responses=_ERRORS,
)
def set_relay(
    connection_id: ConnectionId,
    body: RelayIn,
    principal: Annotated[Principal, Depends(require(Permission.SETTINGS_MANAGE))],
    db: Annotated[Session, Depends(database)],
    resolve: Annotated[connections.Resolver | None, Depends(relay_resolver)],
) -> RelaySetOut:
    row = _hooked(db, connection_id)
    box = load_secret_box()
    if box is None:
        raise _refused(ConnectionRefused("A relay needs BALUARTE_SECRET_KEY_FILE to be set"))
    try:
        url = relay.check_relay_url(body.url, resolve)
    except ConnectionRefused as error:
        raise _refused(error) from error
    found = db.scalar(select(WebhookRelay).where(WebhookRelay.instance_id == row.id))
    token_name = connections.relay_token_name(row.id)
    token: str | None = None
    if found is None or body.new_token or not secret_stored(db, token_name):
        token = secrets.token_urlsafe(32)
        write_secret(db, token_name, token, box, principal.actor)
    if found is None:
        found = WebhookRelay(instance_id=row.id, url=url, created_by=principal.actor)
        db.add(found)
    previous = found.url
    found.url = url
    found.last_error = None
    found.next_pull_at = db.execute(select(func.now())).scalar_one()
    audit.record(
        db,
        actor=principal.actor,
        action="connection.webhook_relay_set",
        resource_type="gitlab_instance",
        resource_id=str(row.id),
        details={
            "url": row.base_url,
            "relay": url,
            "previous_relay": previous if previous != url else None,
            "new_token": token is not None,
        },
    )
    db.commit()
    return RelaySetOut(url=url, pull_token=token, contract=relay.CONTRACT)


@router.post(
    "/{connection_id}/webhook/relay/test",
    response_model=RelayTestOut,
    summary="Test a connection's relay",
    description="Asks the relay for one delivery with the pull token, without accepting or "
    "acknowledging it, and says whether that worked and how many deliveries wait. Requires the "
    "`X-CSRF-Token` header.",
    responses=_ERRORS,
)
def test_relay(
    connection_id: ConnectionId,
    _: Annotated[Principal, Depends(require(Permission.SETTINGS_MANAGE))],
    db: Annotated[Session, Depends(database)],
    transport: Annotated[httpx.BaseTransport | None, Depends(github_transport)],
    resolve: Annotated[connections.Resolver | None, Depends(relay_resolver)],
) -> RelayTestOut:
    row = _hooked(db, connection_id)
    found = db.scalar(select(WebhookRelay).where(WebhookRelay.instance_id == row.id))
    if found is None:
        raise _refused(LookupError(connection_id))
    try:
        token = read_secret_value(db, connections.relay_token_name(row.id), load_secret_box())
    except SecretUnavailable:
        token = None
    if token is None:
        return RelayTestOut(ok=False, waiting=None, error="The pull token cannot be read")
    url = found.url
    db.rollback()  # no transaction open while the relay is asked
    try:
        waiting = relay.test(url, token, transport, resolve)
    except (relay.RelayError, ConnectionRefused) as error:
        return RelayTestOut(ok=False, waiting=None, error=str(error))
    return RelayTestOut(ok=True, waiting=waiting, error=None)


@router.delete(
    "/{connection_id}/webhook/relay",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Stop pulling a connection's relay",
    description="Forgets the relay and its pull token; what is still stored there stays until "
    "the relay deletes it (7 days). Requires the `X-CSRF-Token` header. Audited.",
    responses=_ERRORS,
)
def remove_relay(
    connection_id: ConnectionId,
    principal: Annotated[Principal, Depends(require(Permission.SETTINGS_MANAGE))],
    db: Annotated[Session, Depends(database)],
) -> None:
    row = _hooked(db, connection_id)
    found = db.scalar(select(WebhookRelay).where(WebhookRelay.instance_id == row.id))
    if found is None:
        return
    db.delete(found)
    delete_secret(db, connections.relay_token_name(row.id))
    audit.record(
        db,
        actor=principal.actor,
        action="connection.webhook_relay_removed",
        resource_type="gitlab_instance",
        resource_id=str(row.id),
        details={"url": row.base_url, "relay": found.url},
    )
    db.commit()


@router.post(
    "/{connection_id}/webhook",
    status_code=status.HTTP_201_CREATED,
    response_model=WebhookSecretOut,
    summary="Set up or rotate a connection's webhook secret",
    description="Generates a new secret, seals it and returns it once; a previous secret stops "
    "working at once. Give GitHub the URL and the secret, with content type `application/json`. "
    "Requires the `X-CSRF-Token` header. Audited (never the secret).",
    responses=_ERRORS,
)
def set_webhook(
    connection_id: ConnectionId,
    principal: Annotated[Principal, Depends(require(Permission.SETTINGS_MANAGE))],
    db: Annotated[Session, Depends(database)],
    settings: Annotated[AuthSettings, Depends(auth_settings)],
) -> WebhookSecretOut:
    row = _hooked(db, connection_id)
    box = load_secret_box()
    if box is None:
        raise _refused(ConnectionRefused("Webhook secrets need BALUARTE_SECRET_KEY_FILE to be set"))
    rotated = secret_stored(db, webhooks.secret_name(row.id))
    secret = secrets.token_urlsafe(32)
    write_secret(db, webhooks.secret_name(row.id), secret, box, principal.actor)
    audit.record(
        db,
        actor=principal.actor,
        action="connection.webhook_secret_set",
        resource_type="gitlab_instance",
        resource_id=str(row.id),
        details={"url": row.base_url, "rotated": rotated},
    )
    db.commit()
    return WebhookSecretOut(
        url=_webhook_url(settings, row), secret=secret, events=_webhook_events(row)
    )


@router.delete(
    "/{connection_id}/webhook",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Turn off a connection's webhook",
    description="Forgets the secret, so deliveries are refused; scheduled collection goes on. "
    "Requires the `X-CSRF-Token` header. Audited.",
    responses=_ERRORS,
)
def remove_webhook(
    connection_id: ConnectionId,
    principal: Annotated[Principal, Depends(require(Permission.SETTINGS_MANAGE))],
    db: Annotated[Session, Depends(database)],
) -> None:
    row = _hooked(db, connection_id)
    if not secret_stored(db, webhooks.secret_name(row.id)):
        return
    delete_secret(db, webhooks.secret_name(row.id))
    audit.record(
        db,
        actor=principal.actor,
        action="connection.webhook_removed",
        resource_type="gitlab_instance",
        resource_id=str(row.id),
        details={"url": row.base_url},
    )
    db.commit()
