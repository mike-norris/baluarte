"""Change requests opened as GitLab or GitHub issues (ADR-0030, M27.2).

GitLab: the label write token behind ``BALUARTE_ISSUE_WRITES``, on the primary GitLab connection,
which the token belongs to. GitHub: the connection's App behind ``BALUARTE_GITHUB_ISSUE_WRITES``,
with a token narrowed to Issues write on the one repository, once the App's Issues permission is
Read and write. The issue is the request's message; it is sent once, never retried, and audited as
``issues.write``. In the sandbox the fictional providers answer in-process, so nothing leaves it.
"""

from datetime import UTC, datetime

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from baluarte import audit, change_requests, remedies
from baluarte.configuration.crypto import load_secret_box
from baluarte.connections import ConnectionRefused, github_connection
from baluarte.db.models import ChangeRequest, GitLabInstance, GitLabProject
from baluarte.integrations.github import writer as github_writer
from baluarte.integrations.github.capabilities import LABEL_PROBE, fix_permission
from baluarte.integrations.github.client import AppAuth, TokenAuth
from baluarte.integrations.gitlab.label_writer import LabelWriter
from baluarte.integrations.gitlab.writer import WriteResult
from baluarte.labels import write_token
from baluarte.notifications.messages import public_url
from baluarte.sandbox import sandbox_mode
from baluarte.sandbox.providers import (
    GITHUB_TOKEN,
    GITLAB_TOKEN,
    FictionalGitHub,
    FictionalGitLab,
)
from baluarte.timetracking.issue_plans import ISSUE_WRITES, writes_enabled
from baluarte.workspaces import configured_settings, current_settings


def _github_unavailable(instance: GitLabInstance) -> str | None:
    if not github_writer.issue_writes_enabled():
        return f"Opening GitHub issues is switched off ({github_writer.GITHUB_ISSUE_WRITES})."
    if instance.auth_kind != "app":
        return "GitHub issues are opened through the GitHub App; this connection uses a token."
    if fix_permission(instance.capability_snapshot, LABEL_PROBE) != "write":
        return "The GitHub App's Issues permission is not Read and write yet."
    return None


def _gitlab_unavailable(db: Session, instance: GitLabInstance) -> str | None:
    if not writes_enabled():
        return f"Opening GitLab issues is switched off ({ISSUE_WRITES})."
    primary = configured_settings()
    if primary is None or primary.url.rstrip("/") != instance.base_url.rstrip("/"):
        return "Issues are opened only on the primary GitLab connection, which holds the token."
    if not write_token.status(db).set:
        return "No GitLab write token is stored. An administrator adds it in Admin."
    return None


def unavailable(db: Session, instance: GitLabInstance | None) -> str | None:
    """Why requests cannot be opened as issues here, or None when they can."""
    if instance is None:
        return "No connection is in use."
    if instance.provider == "bitbucket":
        return "Bitbucket connections are read only: requests cannot be opened as issues there."
    if sandbox_mode():
        return None
    if instance.provider == "github":
        return _github_unavailable(instance)
    return _gitlab_unavailable(db, instance)


def _now(db: Session) -> datetime:
    now: datetime = db.execute(select(func.now())).scalar_one()
    return now.astimezone(UTC)


def _issue_url(result: WriteResult, key: str) -> str | None:
    url = result.body.get(key) if isinstance(result.body, dict) else None
    return url if isinstance(url, str) else None


def _send_gitlab(
    db: Session,
    project: GitLabProject,
    title: str,
    body: str,
    transport: httpx.BaseTransport | None,
) -> WriteResult:
    settings = current_settings(db)
    if settings is None:
        raise change_requests.RequestConflict("No connection is in use.")
    if sandbox_mode():
        token: str | None = GITLAB_TOKEN
        transport = FictionalGitLab(_now(db)).transport
    else:
        token = write_token.load(db, load_secret_box())
    if token is None:
        raise change_requests.RequestConflict("No GitLab write token is stored.")
    with LabelWriter(settings, token, transport=transport) as writer:
        return writer.create_issue(project.gitlab_id, title, body)


def _send_github(
    db: Session,
    instance: GitLabInstance,
    project: GitLabProject,
    title: str,
    body: str,
    transport: httpx.BaseTransport | None,
) -> WriteResult:
    auth: AppAuth | TokenAuth
    if sandbox_mode():
        auth = TokenAuth(GITHUB_TOKEN)
        timeout = instance.timeout_seconds
        transport = FictionalGitHub(_now(db)).transport
    else:
        try:
            _, connection_auth, timeout = github_connection(db, instance.id, load_secret_box())
        except ConnectionRefused as exc:
            raise change_requests.RequestConflict(str(exc)) from exc
        if not isinstance(connection_auth, AppAuth):
            raise change_requests.RequestConflict("GitHub issues need the GitHub App.")
        auth = connection_auth.for_repository(project.gitlab_id, writes="issues")
    with github_writer.GitHubIssueWriter(auth, timeout, transport) as writer:
        return writer.create_issue(project.path_with_namespace, title, body)


def open_issue(
    db: Session,
    row: ChangeRequest,
    project: GitLabProject,
    user_id: int,
    actor: str,
    transport: httpx.BaseTransport | None = None,
) -> str:
    """Open the request as an issue in ``project`` and record it as sent; returns the issue's
    address. Raises RequestConflict when it cannot be opened or the provider refuses it."""
    if row.state not in change_requests.ACTIVE:
        raise change_requests.RequestConflict(f"Request {row.id} is {row.state}")
    instance = db.get_one(GitLabInstance, row.instance_id)
    reason = unavailable(db, instance)
    if reason is not None:
        raise change_requests.RequestConflict(reason)
    request = change_requests.as_request(row, change_requests.listed(db, [row.id])[row.id])
    title, body = remedies.message(request, public_url())
    github = instance.provider == "github"
    if github:
        result = _send_github(db, instance, project, title, body, transport)
        url = _issue_url(result, "html_url")
    else:
        result = _send_gitlab(db, project, title, body, transport)
        url = _issue_url(result, "web_url")
    audit.record(
        db,
        actor=actor,
        action="issues.write",
        resource_type="change_request",
        resource_id=str(row.id),
        details={
            "method": result.method,
            "path": result.path,
            "status": result.status,
            "project": project.path_with_namespace,
            "issue_url": url,
            "error": result.error,
        },
    )
    if not result.ok or url is None:
        db.commit()
        refused = result.error or f"{'GitHub' if github else 'GitLab'} answered {result.status}"
        raise change_requests.RequestConflict(f"The issue was not opened: {refused}.")
    channel: change_requests.Channel = "github_issue" if github else "gitlab_issue"
    change_requests.mark_sent(db, row, channel, user_id, actor, issue_url=url)
    return url
