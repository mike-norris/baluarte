"""Change requests: changes asked of administrators, saved, sent and closed (ADR-0030, M27.2).

``current`` works out today's changes to request from the open findings (``baluarte.remedies``).
Saving one copies its change, who and where; saving the same change again adds the findings that
appeared since. A request is done once every finding it lists is resolved, which an evaluation
sets; an excepted finding keeps it open. Every step is audited as ``change_request.*``.
"""

from collections.abc import Sequence
from datetime import datetime
from typing import Any, Literal

from sqlalchemy import exists, func, select, update
from sqlalchemy.orm import Session

from baluarte import audit, remedies
from baluarte.db.models import (
    ChangeRecord,
    ChangeRequest,
    ChangeRequestFinding,
    Evaluation,
    Finding,
    GitLabInstance,
    GitLabProject,
)
from baluarte.workspaces import workspace_of

Channel = Literal["text", "export", "gitlab_issue", "github_issue"]
ACTIVE = ("open", "sent")
SYSTEM_ACTOR = "system:change-requests"


class RequestConflict(Exception):
    """The request cannot take this step in its state."""


def _record(
    db: Session, actor: str, action: str, request_id: int, details: dict[str, Any] | None = None
) -> None:
    audit.record(
        db,
        actor=actor,
        action=f"change_request.{action}",
        resource_type="change_request",
        resource_id=str(request_id),
        details=details,
    )


def _require_active(row: ChangeRequest) -> None:
    if row.state not in ACTIVE:
        raise RequestConflict(f"Request {row.id} is {row.state}")


def _failing_ids(observed: Any) -> list[int]:
    if not isinstance(observed, dict):
        return []
    return [int(item["id"]) for item in observed.get("failing", []) if isinstance(item, dict)]


def _newest_failures(db: Session, ids: set[int]) -> dict[int, datetime]:
    if not ids:
        return {}
    rows = db.execute(
        select(ChangeRecord.id, ChangeRecord.changed_at).where(ChangeRecord.id.in_(ids))
    ).all()
    return {row_id: changed for row_id, changed in rows if changed is not None}


def current(db: Session, instance_id: int | None) -> tuple[list[remedies.Request], int]:
    """The connection's open findings as changes to request, and how many cannot be judged."""
    rows = db.execute(
        select(Finding, Evaluation, GitLabProject, GitLabInstance)
        .join(Evaluation, Evaluation.id == Finding.latest_evaluation_id)
        .join(GitLabProject, GitLabProject.id == Finding.project_id)
        .join(GitLabInstance, GitLabInstance.id == GitLabProject.instance_id)
        .where(GitLabProject.instance_id == (instance_id or 0), Finding.state == "open")
        .order_by(Finding.id)
    ).all()
    failing = [
        _failing_ids(evaluation.observed) if evaluation.rule_type in remedies.PAST_ACTIVITY else []
        for _, evaluation, _, _ in rows
    ]
    changed = _newest_failures(db, {i for ids in failing for i in ids})
    facts = []
    for (finding, evaluation, project, instance), ids in zip(rows, failing, strict=True):
        dates = [changed[i] for i in ids if i in changed]
        facts.append(
            remedies.Facts(
                finding_id=finding.id,
                severity=finding.severity,
                rule_type=evaluation.rule_type,
                outcome=finding.latest_outcome,
                reason=evaluation.reason,
                expected=evaluation.expected,
                observed=evaluation.observed,
                provider=instance.provider,
                base_url=instance.base_url,
                project_path=project.path_with_namespace,
                project_state=project.state,
                newest_failure=max(dates) if dates else None,
            )
        )
    grouped = remedies.requests(facts)
    covered = {i for request in grouped for place in request.places for i in place.finding_ids}
    cannot_tell = sum(
        1 for fact in facts if fact.outcome == "unknown" and fact.finding_id not in covered
    )
    return grouped, cannot_tell


def active(db: Session, instance_id: int | None) -> dict[str, ChangeRequest]:
    """The connection's open and sent requests by change."""
    rows = db.scalars(
        select(ChangeRequest).where(
            ChangeRequest.instance_id == (instance_id or 0), ChangeRequest.state.in_(ACTIVE)
        )
    )
    return {row.key: row for row in rows}


def listed(db: Session, request_ids: Sequence[int]) -> dict[int, list[ChangeRequestFinding]]:
    """Each request's findings, by request."""
    found: dict[int, list[ChangeRequestFinding]] = {i: [] for i in request_ids}
    for row in db.scalars(
        select(ChangeRequestFinding)
        .where(ChangeRequestFinding.request_id.in_(request_ids))
        .order_by(ChangeRequestFinding.place, ChangeRequestFinding.finding_id)
    ):
        found[row.request_id].append(row)
    return found


def suggested_projects(db: Session, request_ids: Sequence[int]) -> dict[int, str]:
    """The project of all a request's findings, by request, where they share one."""
    paths: dict[int, set[str]] = {}
    for request_id, path in db.execute(
        select(ChangeRequestFinding.request_id, GitLabProject.path_with_namespace)
        .join(Finding, Finding.id == ChangeRequestFinding.finding_id)
        .join(GitLabProject, GitLabProject.id == Finding.project_id)
        .where(ChangeRequestFinding.request_id.in_(request_ids))
        .distinct()
    ).tuples():
        paths.setdefault(request_id, set()).add(path)
    return {request_id: found.pop() for request_id, found in paths.items() if len(found) == 1}


def save(
    db: Session, instance_id: int, request: remedies.Request, user_id: int, actor: str
) -> tuple[ChangeRequest, int]:
    """Save a change to request, or add the findings that appeared since to the one saved.
    Returns the request and how many findings were added."""
    if request.kind == "not_a_problem":
        raise RequestConflict("Nothing to ask for: this needs nobody")
    row = active(db, instance_id).get(request.key)
    created = row is None
    if row is None:
        row = ChangeRequest(
            workspace_id=workspace_of(db, instance_id),
            instance_id=instance_id,
            key=request.key,
            change=request.change,
            who=request.who,
            who_scope=request.who_scope,
            kind=request.kind,
            severity=request.severity,
            clears_on=request.clears_on,
            created_by_user_id=user_id,
        )
        db.add(row)
        db.flush()
        known: set[int] = set()
    else:
        known = set(
            db.scalars(
                select(ChangeRequestFinding.finding_id).where(
                    ChangeRequestFinding.request_id == row.id
                )
            )
        )
        rank = remedies.SEVERITY_RANK
        if rank.get(request.severity, 0) > rank.get(row.severity, 0):
            row.severity = request.severity
        if request.clears_on is not None and (
            row.clears_on is None or request.clears_on > row.clears_on
        ):
            row.clears_on = request.clears_on
    added = 0
    for place in request.places:
        for finding_id in place.finding_ids:
            if finding_id in known:
                continue
            db.add(
                ChangeRequestFinding(
                    request_id=row.id,
                    finding_id=finding_id,
                    place=place.label,
                    url=place.url,
                    detail=place.detail,
                    clears_on=place.clears_on,
                )
            )
            added += 1
    _record(
        db,
        actor,
        "saved" if created else "extended",
        row.id,
        {"key": row.key, "change": row.change, "findings_added": added},
    )
    db.flush()
    return row, added


def as_request(row: ChangeRequest, findings: Sequence[ChangeRequestFinding]) -> remedies.Request:
    """A saved request as it was saved, for its message."""
    places: dict[str, remedies.Place] = {}
    for item in findings:
        place = places.setdefault(
            item.place,
            remedies.Place(
                label=item.place, url=item.url, detail=item.detail, clears_on=item.clears_on
            ),
        )
        place.finding_ids.append(item.finding_id)
    return remedies.Request(
        key=row.key,
        change=row.change,
        who=row.who,  # type: ignore[arg-type]
        who_scope=row.who_scope,
        kind=row.kind,  # type: ignore[arg-type]
        severity=row.severity,
        baluarte_fix=False,
        places=list(places.values()),
        clears_on=row.clears_on,
    )


def mark_sent(
    db: Session,
    row: ChangeRequest,
    via: Channel,
    user_id: int,
    actor: str,
    issue_url: str | None = None,
) -> None:
    """Record that a request went out; sending again records the latest way."""
    _require_active(row)
    # Read the time first: the query flushes, and the row must change all at once.
    now = db.execute(select(func.now())).scalar_one()
    row.state = "sent"
    row.sent_via = via
    row.sent_by_user_id = user_id
    row.sent_at = now
    if issue_url is not None:
        row.issue_url = issue_url
    _record(db, actor, "sent", row.id, {"via": via, "issue_url": issue_url})


def withdraw(db: Session, row: ChangeRequest, note: str, user_id: int, actor: str) -> None:
    _require_active(row)
    # As in mark_sent, the time is read before the row changes.
    now = db.execute(select(func.now())).scalar_one()
    row.state = "withdrawn"
    row.withdrawn_by_user_id = user_id
    row.withdrawn_at = now
    row.withdraw_note = note
    _record(db, actor, "withdrawn", row.id, {"note": note})


def close_done(db: Session, instance_id: int) -> list[int]:
    """Mark done the connection's open and sent requests whose findings are all resolved."""
    unresolved = exists().where(
        ChangeRequestFinding.request_id == ChangeRequest.id,
        ChangeRequestFinding.finding_id == Finding.id,
        Finding.state != "resolved",
    )
    done = list(
        db.scalars(
            update(ChangeRequest)
            .where(
                ChangeRequest.instance_id == instance_id,
                ChangeRequest.state.in_(ACTIVE),
                ~unresolved,
            )
            .values(state="done", done_at=func.now())
            .returning(ChangeRequest.id)
            .execution_options(synchronize_session=False)
        )
    )
    for request_id in done:
        _record(db, SYSTEM_ACTOR, "done", request_id)
    return done
