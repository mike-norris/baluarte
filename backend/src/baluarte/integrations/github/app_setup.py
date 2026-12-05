"""Create and install the GitHub App from Baluarte (roadmap M22.3, docs/GITHUB_INTEGRATION.md).

Three steps, each started by an admin in their browser:

1. ``start``: Baluarte writes the App's manifest (read permissions only, its webhook off) and a
   one-time ``state``, keeping only the state's SHA-256. The browser posts the manifest to the
   organization's *new App* page on github.com, where the admin creates the App.
2. ``convert``: GitHub sends the browser back with a one-time code and the state. Baluarte checks
   the state belongs to this admin and is less than an hour old, then exchanges the code
   (``POST /app-manifests/{code}/conversions``) for the App's ID, private key and webhook secret,
   and seals the key and secret at once. Nobody sees or copies the key.
3. ``install``: after the admin installs the App, GitHub sends the browser back with an
   installation ID. Anyone can edit that URL, so the ID is not trusted: Baluarte asks GitHub,
   signed as the App, for the installation (``GET /app/installations/{id}``), and connects only
   when it belongs to this App and the organization the App was created for.

The App's webhook is created switched off: most deployments sit on a private network that GitHub
cannot reach, and scheduled collection reads everything anyway.

Requests: the code exchange and the installation lookup. With the installation token exchange in
``client.AppAuth`` they are the only requests to GitHub that are not reads of the organization.
"""

import hashlib
import json
import re
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from baluarte import __version__, audit
from baluarte.configuration.store import delete_secret, read_secret_value, write_secret
from baluarte.connections import (
    ConnectionConflict,
    ConnectionRefused,
    _box,
    add_github,
)
from baluarte.db.models import GitHubAppSetup, GitLabInstance
from baluarte.integrations.github.client import (
    API_URL,
    API_VERSION,
    WEB_HOST,
    AppAuth,
    _json,
    _raise_for,
    connection_url,
    organization_of,
)
from baluarte.integrations.gitlab.client import InvalidResponse, NotFound, Unreachable
from baluarte.sandbox import refuse, refuse_network
from baluarte.workspaces import ALL_WORKSPACES, current_workspace_id

# GitHub's limit for the whole manifest flow.
CODE_LIFETIME = timedelta(hours=1)
NAME_LIMIT = 34
# The repository and organization permissions collection reads with (docs/GITHUB_INTEGRATION.md,
# Authentication), all read only.
PERMISSIONS: dict[str, str] = {
    "actions": "read",
    "administration": "read",
    "contents": "read",
    "deployments": "read",
    "issues": "read",
    "metadata": "read",
    "pull_requests": "read",
    "secret_scanning_alerts": "read",
    "security_events": "read",
    "members": "read",
    "organization_administration": "read",
}
CODE = re.compile(r"^[A-Za-z0-9_-]{1,200}$")
SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{0,99}$")


def key_name(setup_id: int) -> str:
    return f"github_app_key:{setup_id}"


def webhook_name(setup_id: int) -> str:
    return f"github_app_webhook_secret:{setup_id}"


def _sha256(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _now() -> datetime:
    return datetime.now(UTC)


def install_url(slug: str) -> str:
    return f"https://{WEB_HOST}/apps/{slug}/installations/new"


def default_name(organization: str) -> str:
    return f"Baluarte {organization}"[:NAME_LIMIT].rstrip()


def manifest(organization: str, name: str, public_url: str, events: list[str]) -> dict[str, Any]:
    """The App GitHub is asked to create: private to the organization, read only, webhook off.

    ``events`` are listed so turning the webhook on later needs no change to the App; GitHub
    delivers nothing while it is off. The webhook URL is Baluarte's, though GitHub may never
    reach it.
    """
    base = public_url.rstrip("/")
    return {
        "name": name,
        "url": connection_url(organization),
        "description": "Baluarte reads this organization's settings and change history. Read only.",
        "public": False,
        "redirect_url": f"{base}/connections/github-app",
        "setup_url": f"{base}/connections/github-app",
        "setup_on_update": False,
        "request_oauth_on_install": False,
        "hook_attributes": {"url": f"{base}/api/v1/webhooks/github", "active": False},
        "default_permissions": dict(PERMISSIONS),
        "default_events": sorted(events),
    }


@dataclass(frozen=True)
class Started:
    action: str
    manifest: str
    state: str


@dataclass(frozen=True)
class Created:
    setup: GitHubAppSetup
    install_url: str


def _connected(db: Session, organization: str) -> bool:
    url = connection_url(organization)
    found = db.scalars(
        select(GitLabInstance)
        .where(GitLabInstance.base_url == url, GitLabInstance.removed_at.is_(None))
        .execution_options(**{ALL_WORKSPACES: True})
    ).first()
    return found is not None


def start(
    db: Session,
    *,
    organization: str,
    name: str,
    public_url: str,
    events: list[str],
    actor: str,
) -> Started:
    """Begin creating the App for ``organization``; the caller commits."""
    refuse("Creating a GitHub App")
    try:
        login = organization_of(f"https://{WEB_HOST}/{organization.strip()}")
    except ValueError as exc:
        raise ConnectionRefused(str(exc)) from exc
    chosen = name.strip() or default_name(login)
    if len(chosen) > NAME_LIMIT:
        raise ConnectionRefused(f"GitHub allows App names of at most {NAME_LIMIT} characters")
    if _connected(db, login):
        raise ConnectionConflict("A connection to this organization already exists")
    _box()  # The key must be sealable before GitHub creates anything.
    state = secrets.token_urlsafe(32)
    db.add(
        GitHubAppSetup(
            workspace_id=current_workspace_id(db),
            organization=login,
            state_sha256=_sha256(state),
            requested_by=actor,
        )
    )
    db.flush()
    action = f"https://{WEB_HOST}/organizations/{login}/settings/apps/new?state={state}"
    body = json.dumps(manifest(login, chosen, public_url, events), separators=(",", ":"))
    return Started(action=action, manifest=body, state=state)


def _http(transport: httpx.BaseTransport | None) -> httpx.Client:
    refuse_network("GitHub App setup", transport)
    return httpx.Client(
        base_url=API_URL,
        headers={
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": API_VERSION,
            "User-Agent": f"baluarte/{__version__}",
        },
        timeout=httpx.Timeout(15.0),
        follow_redirects=False,
        transport=transport,
    )


def _pending(db: Session, state: str, actor: str) -> GitHubAppSetup:
    row = db.scalars(
        select(GitHubAppSetup).where(GitHubAppSetup.state_sha256 == _sha256(state))
    ).first()
    if row is None or row.requested_by != actor:
        raise ConnectionRefused("This GitHub App setup was not started here, or by you")
    if row.app_id is not None:
        raise ConnectionConflict("This GitHub App was already created")
    if _now() - row.requested_at > CODE_LIFETIME:
        raise ConnectionRefused("This GitHub App setup is more than an hour old; start again")
    return row


def convert(
    db: Session,
    *,
    code: str,
    state: str,
    actor: str,
    transport: httpx.BaseTransport | None = None,
) -> Created:
    """Exchange GitHub's one-time code for the App and seal its key; the caller commits."""
    refuse("Creating a GitHub App")
    if not CODE.match(code):
        raise ConnectionRefused("GitHub's code is not in the expected form")
    row = _pending(db, state, actor)
    box = _box()
    path = f"/app-manifests/{code}/conversions"
    try:
        with _http(transport) as http:
            response = http.post(path)
    except httpx.TransportError as error:
        raise Unreachable(f"could not reach GitHub ({type(error).__name__})") from error
    if response.status_code == 404:
        raise ConnectionRefused(
            "GitHub did not recognise the code: it is used once and expires after an hour"
        )
    _raise_for(response, "/app-manifests/{code}/conversions")
    body = _json(response, "/app-manifests/{code}/conversions")
    if not isinstance(body, dict):
        raise InvalidResponse("GitHub's App conversion is not an object")
    app_id, slug, pem = body.get("id"), body.get("slug"), body.get("pem")
    hook = body.get("webhook_secret")
    owner = body.get("owner")
    owner_login = owner.get("login") if isinstance(owner, dict) else None
    if (
        not isinstance(app_id, int)
        or isinstance(app_id, bool)
        or app_id < 1
        or not isinstance(slug, str)
        or not SLUG.match(slug)
        or not isinstance(pem, str)
        or "PRIVATE KEY" not in pem
        or (hook is not None and not isinstance(hook, str))
    ):
        raise InvalidResponse("GitHub's App conversion is missing the App's ID, slug or key")
    if not isinstance(owner_login, str) or owner_login.lower() != row.organization.lower():
        raise ConnectionRefused(
            f"GitHub created the App for {owner_login!s}, not {row.organization}; delete it on "
            "GitHub and start again"
        )
    row.app_id, row.slug, row.created_at = app_id, slug, _now()
    db.flush()
    write_secret(db, key_name(row.id), pem, box, actor)
    if hook:
        write_secret(db, webhook_name(row.id), hook, box, actor)
    audit.record(
        db,
        actor=actor,
        action="connection.github_app_created",
        resource_type="github_app_setup",
        resource_id=str(row.id),
        details={"organization": row.organization, "app_id": app_id, "slug": slug},
    )
    return Created(setup=row, install_url=install_url(slug))


def _installation(
    http: httpx.Client, row: GitHubAppSetup, pem: str, installation_id: int
) -> dict[str, Any] | None:
    """The installation, read as the App; None when it is not this App's."""
    if row.app_id is None:
        return None
    signed = AppAuth(row.app_id, installation_id, pem).app_jwt()
    path = f"/app/installations/{installation_id}"
    try:
        response = http.get(path, headers={"Authorization": f"Bearer {signed}"})
    except httpx.TransportError as error:
        raise Unreachable(f"could not reach GitHub ({type(error).__name__})") from error
    try:
        _raise_for(response, "/app/installations/{id}")
    except NotFound:
        return None
    body = _json(response, "/app/installations/{id}")
    return body if isinstance(body, dict) else None


def install(
    db: Session,
    *,
    installation_id: int,
    actor: str,
    timeout_seconds: float,
    sync_interval_minutes: int,
    transport: httpx.BaseTransport | None = None,
) -> GitLabInstance:
    """Connect the organization through an installation of an App created here; the caller
    commits. The installation must belong to one of this workspace's Apps waiting to be
    installed, and to the organization that App was created for."""
    refuse("Installing a GitHub App")
    if installation_id < 1:
        raise ConnectionRefused("Not a GitHub installation ID")
    waiting = db.scalars(
        select(GitHubAppSetup)
        .where(GitHubAppSetup.app_id.is_not(None), GitHubAppSetup.instance_id.is_(None))
        .order_by(GitHubAppSetup.created_at.desc())
    ).all()
    if not waiting:
        raise ConnectionRefused("No GitHub App created here is waiting to be installed")
    box = _box()
    with _http(transport) as http:
        for row in waiting:
            pem = read_secret_value(db, key_name(row.id), box)
            if pem is None:
                continue
            found = _installation(http, row, pem, installation_id)
            if found is None:
                continue
            account = found.get("account")
            login = account.get("login") if isinstance(account, dict) else None
            if found.get("app_id") != row.app_id:
                continue
            if not isinstance(login, str) or login.lower() != row.organization.lower():
                raise ConnectionRefused(
                    f"The App was installed on {login!s}, not {row.organization}; install it on "
                    f"{row.organization}"
                )
            connection = add_github(
                db,
                name="",
                organization=row.organization,
                auth_kind="app",
                secret=pem,
                app_id=row.app_id,
                installation_id=installation_id,
                timeout_seconds=timeout_seconds,
                sync_interval_minutes=sync_interval_minutes,
                actor=actor,
            )
            # The key now lives as the connection's credential only.
            delete_secret(db, key_name(row.id))
            row.instance_id, row.installation_id, row.installed_at = (
                connection.id,
                installation_id,
                _now(),
            )
            audit.record(
                db,
                actor=actor,
                action="connection.github_app_installed",
                resource_type="gitlab_instance",
                resource_id=str(connection.id),
                details={
                    "organization": row.organization,
                    "app_id": row.app_id,
                    "installation_id": installation_id,
                },
            )
            return connection
    raise ConnectionRefused(
        "That installation does not belong to a GitHub App created here; install the App "
        "from the Connections page"
    )


def waiting(db: Session) -> list[GitHubAppSetup]:
    """The workspace's Apps created but not yet installed, newest first."""
    return list(
        db.scalars(
            select(GitHubAppSetup)
            .where(GitHubAppSetup.app_id.is_not(None), GitHubAppSetup.instance_id.is_(None))
            .order_by(GitHubAppSetup.created_at.desc())
        )
    )


def forget(db: Session, setup_id: int, actor: str) -> GitHubAppSetup:
    """Forget an App created here but never installed; the caller commits. The App itself stays
    on GitHub until someone deletes it there."""
    row = db.get(GitHubAppSetup, setup_id)
    if row is None or row.workspace_id != current_workspace_id(db) or row.app_id is None:
        raise ConnectionRefused("No such GitHub App waiting to be installed")
    if row.instance_id is not None:
        raise ConnectionConflict("This App is installed; remove its connection instead")
    delete_secret(db, key_name(row.id))
    delete_secret(db, webhook_name(row.id))
    audit.record(
        db,
        actor=actor,
        action="connection.github_app_forgotten",
        resource_type="github_app_setup",
        resource_id=str(row.id),
        details={"organization": row.organization, "app_id": row.app_id, "slug": row.slug},
    )
    db.delete(row)
    return row
