"""Changes to request: open findings grouped by the one change that clears them, and the requests
saved from them (ADR-0030)."""

import csv
import io
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict
from datetime import UTC, date, datetime, time, timedelta
from typing import Annotated, Literal

import httpx
from fastapi import APIRouter, Depends, HTTPException, Path, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from baluarte import audit, change_request_issues, change_requests, remedies
from baluarte.api.v1.connections import github_transport
from baluarte.api.v1.gitlab import gitlab_transport
from baluarte.auth.dependencies import Principal, database, require
from baluarte.auth.roles import Permission
from baluarte.db.models import (
    MAX_EXCEPTION_DAYS,
    ChangeRequest,
    ChangeRequestFinding,
    Finding,
    GitLabInstance,
    GitLabProject,
)
from baluarte.evidence.export import cell
from baluarte.notifications.messages import public_url
from baluarte.policy import exceptions
from baluarte.policy.exceptions import ExceptionConflict, Requested
from baluarte.sandbox import SANDBOX_ENVIRONMENT, collect, database_environment, sandbox_mode
from baluarte.users import display_names
from baluarte.workspaces import current_connection_id, current_settings

router = APIRouter(tags=["findings"])

SavedState = Literal["open", "sent", "done", "withdrawn"]


class PlaceOut(BaseModel):
    label: str
    url: str | None
    finding_ids: list[int]
    detail: str | None
    clears_on: date | None


class SavedRef(BaseModel):
    id: int
    state: SavedState
    sent_via: change_requests.Channel | None
    sent_at: datetime | None
    issue_url: str | None
    new_findings: int = Field(description="Open findings of this change not yet in the request")
    suggested_project: str | None


class ChangeRequestOut(BaseModel):
    key: str
    change: str
    who: remedies.Who
    who_scope: str
    who_text: str
    kind: remedies.Kind
    severity: str
    baluarte_fix: bool
    finding_count: int
    clears_on: date | None
    places: list[PlaceOut]
    saved: SavedRef | None


class ChangeRequestPage(BaseModel):
    items: list[ChangeRequestOut]
    cannot_tell: int


class SavedOut(BaseModel):
    id: int
    key: str
    change: str
    who: remedies.Who
    who_scope: str
    who_text: str
    kind: Literal["setting", "past_activity"]
    severity: str
    clears_on: date | None
    state: SavedState
    created_at: datetime
    created_by: str | None
    sent_via: change_requests.Channel | None
    sent_at: datetime | None
    sent_by: str | None
    issue_url: str | None
    done_at: datetime | None
    withdrawn_at: datetime | None
    withdrawn_by: str | None
    withdraw_note: str | None
    places: list[PlaceOut]
    open_findings: int
    resolved_findings: int
    suggested_project: str | None = Field(
        description="The project of all its findings, when they share one: where an issue goes "
        "by default"
    )


class SavedPage(BaseModel):
    items: list[SavedOut]


class SaveIn(BaseModel):
    key: Annotated[str, Field(min_length=1, max_length=2000)]


class IssueIn(BaseModel):
    project: Annotated[
        str, Field(min_length=1, max_length=1000, description="Project or repository path")
    ]


class IssueWritesOut(BaseModel):
    available: bool
    reason: str | None
    provider: Literal["gitlab", "github", "bitbucket"] | None = Field(
        description="Where issues are opened: the provider of the connection in use"
    )


class SentIn(BaseModel):
    via: Literal["text"]


class WithdrawIn(BaseModel):
    note: Annotated[str, Field(min_length=10, max_length=2000)]


class ExportIn(BaseModel):
    ids: Annotated[list[int], Field(min_length=1, max_length=500)]


class MessageOut(BaseModel):
    subject: str
    body: str


class ExceptionsIn(BaseModel):
    justification: Annotated[str, Field(min_length=10, max_length=exceptions.MAX_JUSTIFICATION)]


class ExceptionSkipped(BaseModel):
    project: str
    rule_id: str
    reason: str


class ExceptionsOut(BaseModel):
    requested: list[int]
    skipped: list[ExceptionSkipped]


def _connection(db: Session) -> int | None:
    settings = current_settings(db)
    return current_connection_id(db, settings) if settings is not None else None


@router.get(
    "/change-requests",
    response_model=ChangeRequestPage,
    summary="Changes to request: open findings grouped by the change that clears them",
    description="For the current connection's open findings, the one change that clears each, "
    "grouped: what to change (`change`), who makes it (`who`, and `who_scope` naming the group, "
    "organization or project when there is one; `who_text` in words), where (`places`, each with "
    "a provider link and the findings it clears) and its `kind`: `setting` clears when the next "
    "collection shows it changed; `past_activity` clears when the failing changes leave the "
    "rule's window, on `clears_on`; `not_a_problem` needs nobody, such as projects that no "
    "longer exist. `baluarte_fix` is true when a fix plan can make the change. `saved` is the "
    "open or sent request for the change, if any. `cannot_tell` counts open findings whose "
    "latest result is unknown for another reason. Worked out on each read.",
)
def list_change_requests(
    _: Annotated[Principal, Depends(require(Permission.FINDINGS_READ))],
    db: Annotated[Session, Depends(database)],
) -> ChangeRequestPage:
    instance_id = _connection(db)
    grouped, cannot_tell = change_requests.current(db, instance_id)
    saved = change_requests.active(db, instance_id)
    listed = change_requests.listed(db, [row.id for row in saved.values()])
    suggested = change_requests.suggested_projects(db, [row.id for row in saved.values()])
    items = []
    for request in grouped:
        row = saved.get(request.key)
        ref = None
        if row is not None:
            known = {item.finding_id for item in listed[row.id]}
            ids = {i for place in request.places for i in place.finding_ids}
            ref = SavedRef(
                id=row.id,
                state=row.state,  # type: ignore[arg-type]
                sent_via=row.sent_via,  # type: ignore[arg-type]
                sent_at=row.sent_at,
                issue_url=row.issue_url,
                new_findings=len(ids - known),
                suggested_project=suggested.get(row.id),
            )
        items.append(
            ChangeRequestOut.model_validate(
                {
                    **asdict(request),
                    "finding_count": request.finding_count,
                    "who_text": remedies.who_text(request.who, request.who_scope),
                    "saved": ref,
                }
            )
        )
    return ChangeRequestPage(items=items, cannot_tell=cannot_tell)


def _saved_outs(db: Session, rows: list[ChangeRequest]) -> list[SavedOut]:
    listed = change_requests.listed(db, [row.id for row in rows])
    finding_ids = {item.finding_id for items in listed.values() for item in items}
    states = dict(
        db.execute(select(Finding.id, Finding.state).where(Finding.id.in_(finding_ids))).all()
    )
    suggested = change_requests.suggested_projects(db, [row.id for row in rows])
    names = display_names(
        db,
        [
            user
            for row in rows
            for user in (row.created_by_user_id, row.sent_by_user_id, row.withdrawn_by_user_id)
        ],
    )
    outs = []
    for row in rows:
        request = change_requests.as_request(row, listed[row.id])
        ids = [item.finding_id for item in listed[row.id]]
        resolved = sum(1 for i in ids if states.get(i) == "resolved")
        outs.append(
            SavedOut(
                id=row.id,
                key=row.key,
                change=row.change,
                who=request.who,
                who_scope=row.who_scope,
                who_text=remedies.who_text(request.who, row.who_scope),
                kind=row.kind,  # type: ignore[arg-type]
                severity=row.severity,
                clears_on=row.clears_on,
                state=row.state,  # type: ignore[arg-type]
                created_at=row.created_at,
                created_by=names.get(row.created_by_user_id),
                sent_via=row.sent_via,  # type: ignore[arg-type]
                sent_at=row.sent_at,
                sent_by=names.get(row.sent_by_user_id) if row.sent_by_user_id else None,
                issue_url=row.issue_url,
                done_at=row.done_at,
                withdrawn_at=row.withdrawn_at,
                withdrawn_by=names.get(row.withdrawn_by_user_id)
                if row.withdrawn_by_user_id
                else None,
                withdraw_note=row.withdraw_note,
                places=[PlaceOut.model_validate(asdict(place)) for place in request.places],
                open_findings=len(ids) - resolved,
                resolved_findings=resolved,
                suggested_project=suggested.get(row.id),
            )
        )
    return outs


def _one(db: Session, request_id: int) -> ChangeRequest:
    row = db.get(ChangeRequest, request_id)
    if row is None or row.instance_id != _connection(db):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such change request")
    return row


@contextmanager
def _conflict_as_409() -> Iterator[None]:
    try:
        yield
    except change_requests.RequestConflict as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc


def _committed(db: Session, row: ChangeRequest) -> SavedOut:
    db.commit()
    return _saved_outs(db, [row])[0]


@router.get(
    "/change-requests/saved",
    response_model=SavedPage,
    summary="Saved change requests",
    description="The current connection's saved requests: `active` (open or sent, the default), "
    "`done` (set by an evaluation once every listed finding is resolved) or `withdrawn`. Newest "
    "first, at most 200.",
)
def list_saved(
    _: Annotated[Principal, Depends(require(Permission.FINDINGS_READ))],
    db: Annotated[Session, Depends(database)],
    state: Literal["active", "done", "withdrawn"] = "active",
) -> SavedPage:
    states = change_requests.ACTIVE if state == "active" else (state,)
    rows = list(
        db.scalars(
            select(ChangeRequest)
            .where(
                ChangeRequest.instance_id == (_connection(db) or 0),
                ChangeRequest.state.in_(states),
            )
            .order_by(ChangeRequest.id.desc())
            .limit(200)
        )
    )
    return SavedPage(items=_saved_outs(db, rows))


@router.post(
    "/change-requests/saved",
    response_model=SavedOut,
    summary="Save a change to request",
    description="Saves the change `key` names as it stands now: what, who and where, with its "
    "findings. If it is already saved and open or sent, adds the findings that appeared since. "
    "Requires the `X-CSRF-Token` header.",
    responses={
        404: {"description": "No open finding has this change"},
        409: {"description": "The change needs nobody (not a problem)"},
    },
)
def save_request(
    body: SaveIn,
    principal: Annotated[Principal, Depends(require(Permission.REMEDIATION_PLAN))],
    db: Annotated[Session, Depends(database)],
) -> SavedOut:
    instance_id = _connection(db)
    grouped, _ = change_requests.current(db, instance_id)
    request = next((r for r in grouped if r.key == body.key), None)
    if instance_id is None or request is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No open finding has this change")
    with _conflict_as_409():
        row, _ = change_requests.save(db, instance_id, request, principal.user_id, principal.actor)
    return _committed(db, row)


@router.get(
    "/change-requests/saved/{request_id}/message",
    response_model=MessageOut,
    summary="A saved request as a message",
    description="A subject and plain-text body asking for the change, for email or chat. Links "
    "to the findings need Baluarte's public address to be set.",
    responses={404: {"description": "No such change request"}},
)
def read_message(
    request_id: Annotated[int, Path(gt=0)],
    _: Annotated[Principal, Depends(require(Permission.FINDINGS_READ))],
    db: Annotated[Session, Depends(database)],
) -> MessageOut:
    row = _one(db, request_id)
    request = change_requests.as_request(row, change_requests.listed(db, [row.id])[row.id])
    subject, body = remedies.message(request, public_url())
    return MessageOut(subject=subject, body=body)


@router.get(
    "/change-requests/issues",
    response_model=IssueWritesOut,
    summary="Whether requests can be opened as issues",
    description="False with the reason when issue writes are not available on the connection in "
    "use. GitLab: `BALUARTE_ISSUE_WRITES` is off, no write token is stored, or it is not the "
    "primary GitLab connection. GitHub: `BALUARTE_GITHUB_ISSUE_WRITES` is off, the connection "
    "does not use the GitHub App, or the App's Issues permission is not Read and write.",
)
def issue_writes(
    _: Annotated[Principal, Depends(require(Permission.FINDINGS_READ))],
    db: Annotated[Session, Depends(database)],
) -> IssueWritesOut:
    instance_id = _connection(db)
    instance = db.get(GitLabInstance, instance_id) if instance_id else None
    reason = change_request_issues.unavailable(db, instance)
    return IssueWritesOut(
        available=reason is None,
        reason=reason,
        provider=instance.provider if instance else None,  # type: ignore[arg-type]
    )


@router.post(
    "/change-requests/saved/{request_id}/issue",
    response_model=SavedOut,
    summary="Open a request as a GitLab or GitHub issue",
    description="Opens an issue in `project` (a monitored project or repository of the "
    "connection) whose title is the change and whose description is the request's message, then "
    "records the request as sent with the issue's address. Sent once, never retried, and audited "
    "as `issues.write`. See `GET /change-requests/issues` for when it is available. Requires the "
    "`X-CSRF-Token` header.",
    responses={
        404: {"description": "No such change request, or no such project"},
        409: {
            "description": "The request is done or withdrawn, issue writes are not available, "
            "or the provider refused the issue"
        },
    },
)
def open_issue(
    request_id: Annotated[int, Path(gt=0)],
    body: IssueIn,
    principal: Annotated[Principal, Depends(require(Permission.REMEDIATION_PLAN))],
    db: Annotated[Session, Depends(database)],
    gitlab: Annotated[httpx.BaseTransport | None, Depends(gitlab_transport)],
    github: Annotated[httpx.BaseTransport | None, Depends(github_transport)],
) -> SavedOut:
    row = _one(db, request_id)
    on_github = db.get_one(GitLabInstance, row.instance_id).provider == "github"
    project = db.scalars(
        select(GitLabProject).where(
            GitLabProject.instance_id == row.instance_id,
            GitLabProject.path_with_namespace == body.project,
            GitLabProject.state != "missing",
        )
    ).first()
    if project is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such project in the inventory")
    with _conflict_as_409():
        change_request_issues.open_issue(
            db, row, project, principal.user_id, principal.actor, github if on_github else gitlab
        )
    return _committed(db, row)


@router.post(
    "/change-requests/saved/{request_id}/sent",
    response_model=SavedOut,
    summary="Record that a request was sent",
    description="For a request sent outside Baluarte, such as its message copied into an email "
    "or chat (`via: text`). Requires the `X-CSRF-Token` header.",
    responses={
        404: {"description": "No such change request"},
        409: {"description": "The request is done or withdrawn"},
    },
)
def record_sent(
    request_id: Annotated[int, Path(gt=0)],
    body: SentIn,
    principal: Annotated[Principal, Depends(require(Permission.REMEDIATION_PLAN))],
    db: Annotated[Session, Depends(database)],
) -> SavedOut:
    row = _one(db, request_id)
    with _conflict_as_409():
        change_requests.mark_sent(db, row, body.via, principal.user_id, principal.actor)
    return _committed(db, row)


@router.post(
    "/change-requests/saved/{request_id}/withdraw",
    response_model=SavedOut,
    summary="Withdraw a request",
    description="With a note of 10 to 2,000 characters. Requires the `X-CSRF-Token` header.",
    responses={
        404: {"description": "No such change request"},
        409: {"description": "The request is done or withdrawn"},
    },
)
def withdraw_request(
    request_id: Annotated[int, Path(gt=0)],
    body: WithdrawIn,
    principal: Annotated[Principal, Depends(require(Permission.REMEDIATION_PLAN))],
    db: Annotated[Session, Depends(database)],
) -> SavedOut:
    row = _one(db, request_id)
    with _conflict_as_409():
        change_requests.withdraw(db, row, body.note, principal.user_id, principal.actor)
    return _committed(db, row)


EXPORT_COLUMNS = (
    "request",
    "change",
    "who",
    "kind",
    "severity",
    "clears_on",
    "state",
    "place",
    "link",
    "detail",
    "findings",
)


@router.post(
    "/change-requests/saved/export",
    summary="Export saved requests as CSV",
    description="One row per request and place, for sending to a team. Open requests among "
    "them are recorded as sent by export; sent ones keep how they were sent. Done and "
    "withdrawn requests are left out. Requires the `X-CSRF-Token` header.",
    responses={200: {"content": {"text/csv": {}}}},
)
def export_requests(
    body: ExportIn,
    principal: Annotated[Principal, Depends(require(Permission.REMEDIATION_PLAN))],
    db: Annotated[Session, Depends(database)],
) -> Response:
    rows = list(
        db.scalars(
            select(ChangeRequest)
            .where(
                ChangeRequest.id.in_(body.ids),
                ChangeRequest.instance_id == (_connection(db) or 0),
                ChangeRequest.state.in_(change_requests.ACTIVE),
            )
            .order_by(ChangeRequest.id)
        )
    )
    listed = change_requests.listed(db, [row.id for row in rows])
    base = public_url()
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(EXPORT_COLUMNS)
    for row in rows:
        request = change_requests.as_request(row, listed[row.id])
        for place in request.places:
            writer.writerow(
                cell(value)
                for value in (
                    row.id,
                    row.change,
                    remedies.who_text(request.who, row.who_scope),
                    row.kind,
                    row.severity,
                    str(place.clears_on or row.clears_on or "")
                    if row.kind == "past_activity"
                    else "",
                    row.state,
                    place.label,
                    place.url,
                    place.detail,
                    " ".join(remedies.finding_ref(i, base) for i in place.finding_ids),
                )
            )
        if row.state == "open":
            change_requests.mark_sent(db, row, "export", principal.user_id, principal.actor)
    db.commit()
    return Response(
        content=out.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="change-requests.csv"',
            "Cache-Control": "no-store",
        },
    )


@router.post(
    "/change-requests/saved/{request_id}/exceptions",
    response_model=ExceptionsOut,
    summary="Request exceptions until past activity clears",
    description="For a past-activity request: asks for an exception to each rule and project of "
    "its open findings, ending the day after the findings clear by themselves. Each needs "
    "someone else's approval, as any exception. A project and rule that already has one "
    "requested or approved, or whose clearing date is unknown or more than "
    f"{MAX_EXCEPTION_DAYS} days ahead, is skipped with the reason. Requires the "
    "`X-CSRF-Token` header.",
    responses={
        404: {"description": "No such change request"},
        409: {"description": "Not a past-activity request, or it is done or withdrawn"},
    },
)
def request_exceptions(
    request_id: Annotated[int, Path(gt=0)],
    body: ExceptionsIn,
    principal: Annotated[Principal, Depends(require(Permission.EXCEPTION_REQUEST))],
    db: Annotated[Session, Depends(database)],
) -> ExceptionsOut:
    row = _one(db, request_id)
    if row.kind != "past_activity" or row.state not in change_requests.ACTIVE:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Only an open or sent past-activity request can do this"
        )
    now: datetime = db.execute(select(func.now())).scalar_one()
    targets: dict[tuple[int, str, str], tuple[str, date | None]] = {}
    for item, finding, project in db.execute(
        select(ChangeRequestFinding, Finding, GitLabProject)
        .join(Finding, Finding.id == ChangeRequestFinding.finding_id)
        .join(GitLabProject, GitLabProject.id == Finding.project_id)
        .where(ChangeRequestFinding.request_id == row.id, Finding.state == "open")
        .order_by(GitLabProject.path_with_namespace, Finding.rule_id)
    ).tuples():
        target = (project.id, finding.policy_name, finding.rule_id)
        clears = item.clears_on or row.clears_on
        previous = targets.get(target)
        if previous is None or (clears and (previous[1] is None or clears > previous[1])):
            targets[target] = (project.path_with_namespace, clears)
    requested: list[int] = []
    skipped: list[ExceptionSkipped] = []
    for (project_id, policy_name, rule_id), (path, clears) in targets.items():
        if clears is None:
            reason = "When these findings clear is not known"
            skipped.append(ExceptionSkipped(project=path, rule_id=rule_id, reason=reason))
            continue
        expires = datetime.combine(clears + timedelta(days=1), time(), UTC)
        if not now < expires <= now + timedelta(days=MAX_EXCEPTION_DAYS):
            reason = f"They clear more than {MAX_EXCEPTION_DAYS} days ahead, or already have"
            skipped.append(ExceptionSkipped(project=path, rule_id=rule_id, reason=reason))
            continue
        try:
            exception = exceptions.request(
                db,
                Requested(
                    instance_id=row.instance_id,
                    project_id=project_id,
                    policy_name=policy_name,
                    rule_id=rule_id,
                    justification=body.justification,
                    expires_at=expires,
                ),
                principal.user_id,
                principal.actor,
            )
        except ExceptionConflict as exc:
            skipped.append(ExceptionSkipped(project=path, rule_id=rule_id, reason=str(exc)))
            continue
        requested.append(exception.id)
    db.commit()
    return ExceptionsOut(requested=requested, skipped=skipped)


class SandboxCollectOut(BaseModel):
    job_ids: list[int]


@router.post(
    "/change-requests/sandbox-collect",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=SandboxCollectOut,
    summary="Collect again (sandbox only)",
    description="Queues collection from the sandbox's fictional GitLab and GitHub, read as if "
    "the people asked made each sent change; evaluation follows and marks the requests whose "
    "findings resolve done. Requests within the same minute share the jobs. Answers 404 "
    "outside the sandbox. Requires the `X-CSRF-Token` header.",
    responses={404: {"description": "Not the sandbox"}},
)
def sandbox_collect(
    principal: Annotated[Principal, Depends(require(Permission.REMEDIATION_PLAN))],
    db: Annotated[Session, Depends(database)],
) -> SandboxCollectOut:
    if not sandbox_mode() or database_environment(db) != SANDBOX_ENVIRONMENT:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not Found")
    job_ids = collect.collect(db, datetime.now(UTC).strftime("%Y%m%dT%H%M"))
    audit.record(
        db,
        actor=principal.actor,
        action="sandbox.collect_requested",
        resource_type="change_request",
        resource_id="sandbox",
        details={"job_ids": job_ids},
    )
    db.commit()
    return SandboxCollectOut(job_ids=job_ids)
