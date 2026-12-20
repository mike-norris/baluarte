"""Change requests opened as GitLab issues (ADR-0030, M27.2).

Uses the label write token behind ``BALUARTE_ISSUE_WRITES`` (``baluarte.timetracking.issue_plans``),
on the primary GitLab connection, which the token belongs to. The issue is the request's message;
it is sent once, never retried, and audited as ``issues.write``. In the sandbox the fictional
GitLab answers in-process, so nothing leaves it.
"""

from datetime import UTC, datetime

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from baluarte import audit, change_requests, remedies
from baluarte.configuration.crypto import load_secret_box
from baluarte.db.models import ChangeRequest, GitLabInstance, GitLabProject
from baluarte.integrations.gitlab.label_writer import LabelWriter
from baluarte.labels import write_token
from baluarte.notifications.messages import public_url
from baluarte.sandbox import sandbox_mode
from baluarte.sandbox.providers import GITLAB_TOKEN, FictionalGitLab
from baluarte.timetracking.issue_plans import ISSUE_WRITES, writes_enabled
from baluarte.workspaces import configured_settings, current_settings


def unavailable(db: Session, instance: GitLabInstance | None) -> str | None:
    """Why requests cannot be opened as GitLab issues here, or None when they can."""
    if instance is None:
        return "No connection is in use."
    if instance.provider != "gitlab":
        return "Requests open GitLab issues; GitHub issues come later."
    if sandbox_mode():
        return None
    if not writes_enabled():
        return f"Opening GitLab issues is switched off ({ISSUE_WRITES})."
    primary = configured_settings()
    if primary is None or primary.url.rstrip("/") != instance.base_url.rstrip("/"):
        return "Issues are opened only on the primary GitLab connection, which holds the token."
    if not write_token.status(db).set:
        return "No GitLab write token is stored. An administrator adds it in Admin."
    return None


def open_issue(
    db: Session,
    row: ChangeRequest,
    project: GitLabProject,
    user_id: int,
    actor: str,
    transport: httpx.BaseTransport | None = None,
) -> str:
    """Open the request as an issue in ``project`` and record it as sent; returns the issue's
    address. Raises RequestConflict when it cannot be opened or GitLab refuses it."""
    if row.state not in change_requests.ACTIVE:
        raise change_requests.RequestConflict(f"Request {row.id} is {row.state}")
    instance = db.get(GitLabInstance, row.instance_id)
    reason = unavailable(db, instance)
    settings = current_settings(db)
    if reason is not None or settings is None:
        raise change_requests.RequestConflict(reason or "No connection is in use.")
    token: str | None
    if sandbox_mode():
        token = GITLAB_TOKEN
        now: datetime = db.execute(select(func.now())).scalar_one()
        transport = FictionalGitLab(now.astimezone(UTC)).transport
    else:
        token = write_token.load(db, load_secret_box())
    if token is None:
        raise change_requests.RequestConflict("No GitLab write token is stored.")
    request = change_requests.as_request(row, change_requests.listed(db, [row.id])[row.id])
    title, body = remedies.message(request, public_url())
    with LabelWriter(settings, token, transport=transport) as writer:
        result = writer.create_issue(project.gitlab_id, title, body)
    web_url = result.body.get("web_url") if isinstance(result.body, dict) else None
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
            "issue_url": web_url,
            "error": result.error,
        },
    )
    if not result.ok or not isinstance(web_url, str):
        db.commit()
        refused = result.error or f"GitLab answered {result.status}"
        raise change_requests.RequestConflict(f"The issue was not opened: {refused}.")
    change_requests.mark_sent(db, row, "gitlab_issue", user_id, actor, issue_url=web_url)
    return web_url
