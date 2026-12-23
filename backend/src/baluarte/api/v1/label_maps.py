"""The label map (docs/LABOR_COST.md#label-map-m29, ADR-0032).

Finance proposes and withdraws versions and previews a draft's coverage
(``capitalization:manage``); another finance user approves or rejects (``classifications:approve``).
Whoever may propose classifications sees the versions and their coverage. Deployment-wide, so
only from the default workspace.
"""

from datetime import date, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from baluarte.api.v1.classifications import Approver, Failure, Keeper, Proposer, _refuse
from baluarte.api.v1.controls import Person as Actor
from baluarte.api.v1.people import _by, actors
from baluarte.auth.dependencies import database
from baluarte.db.models import LabelMapVersion
from baluarte.finance import classification as cls
from baluarte.finance import labels, locks, work_items

router = APIRouter(prefix="/finance", tags=["finance"])

Db = Annotated[Session, Depends(database)]
Id = Annotated[int, Path(gt=0)]


class EntryIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str = Field(min_length=1, max_length=labels.MAX_LABEL)
    treatment: cls.Treatment
    capex_percent: int | None = Field(default=None, ge=0, le=100)


class EntryOut(BaseModel):
    label: str
    treatment: cls.Treatment
    capex_percent: int


class VersionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    entries: list[EntryIn] = Field(min_length=1, max_length=labels.MAX_ENTRIES)
    effective_from: date
    policy_version_id: int = Field(gt=0)
    rationale: str = Field(min_length=1, max_length=labels.MAX_TEXT)


class VersionOut(BaseModel):
    id: int
    version: int
    effective_from: date
    policy_version_id: int
    rationale: str
    state: str
    proposed_by: Actor
    proposed_at: datetime
    decided_by: Actor | None
    decided_at: datetime | None
    decision_note: str | None
    development_review: bool
    superseded_at: datetime | None
    entries: list[EntryOut]


class ApproveIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note: str | None = Field(default=None, max_length=labels.MAX_TEXT)


class RejectIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note: str = Field(min_length=1, max_length=labels.MAX_TEXT)


class PreviewIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    entries: list[EntryIn] = Field(min_length=1, max_length=labels.MAX_ENTRIES)
    since: date | None = None
    until: date | None = None


class FlaggedOut(BaseModel):
    reference: str
    title: str | None
    source: work_items.Source
    labels: list[str]
    minutes: int
    lines: int


class CoverageOut(BaseModel):
    since: date
    until: date
    # The version applied; None for a draft preview, or when no map is approved.
    version_id: int | None
    item_minutes: int
    other_minutes: int
    minutes: dict[str, int]
    items: list[FlaggedOut]
    epics: list[FlaggedOut]
    unused: list[str]


def _versions(db: Session, rows: list[LabelMapVersion]) -> list[VersionOut]:
    found = work_items.entries(db, [r.id for r in rows])
    pairs: list[tuple[str | None, int | None]] = []
    for r in rows:
        pairs += [(r.proposed_by, r.proposed_by_user_id), (r.decided_by, r.decided_by_user_id)]
    named = actors(db, pairs)
    return [
        VersionOut(
            id=r.id,
            version=r.version,
            effective_from=r.effective_from,
            policy_version_id=r.policy_version_id,
            rationale=r.rationale,
            state=r.state,
            proposed_by=named[(r.proposed_by, r.proposed_by_user_id)],
            proposed_at=r.proposed_at,
            decided_by=named[(r.decided_by, r.decided_by_user_id)] if r.decided_by else None,
            decided_at=r.decided_at,
            decision_note=r.decision_note,
            development_review=r.development_review,
            superseded_at=r.superseded_at,
            entries=[
                EntryOut(
                    label=e.label,
                    treatment=e.treatment,  # type: ignore[arg-type]
                    capex_percent=e.capex_percent,
                )
                for e in found[r.id]
            ],
        )
        for r in rows
    ]


def _window(db: Session, since: date | None, until: date | None) -> tuple[date, date]:
    """The open months by default: from the day after the last closed one, or the last three
    months when none is closed, to today."""
    end = until or date.today()
    closed = locks.closed_through(db)
    default = (
        closed + timedelta(days=1)
        if closed is not None and closed < end
        else (end.replace(day=1) - timedelta(days=62)).replace(day=1)
    )
    start = since or default
    if start > end or (end - start).days > 366:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={"code": "range", "message": "Choose up to a year, since before until"},
        )
    return start, end


def _coverage(report: labels.Coverage, version_id: int | None) -> CoverageOut:
    def flagged(rows: list[labels.Flagged]) -> list[FlaggedOut]:
        return [
            FlaggedOut(
                reference=f.reference,
                title=f.title,
                source=f.source,
                labels=list(f.labels),
                minutes=f.minutes,
                lines=f.lines,
            )
            for f in rows
        ]

    return CoverageOut(
        since=report.since,
        until=report.until,
        version_id=version_id,
        item_minutes=report.item_minutes,
        other_minutes=report.other_minutes,
        minutes=report.minutes,
        items=flagged(report.items),
        epics=flagged(report.epics),
        unused=report.unused,
    )


def _entries(body: list[EntryIn]) -> list[labels.EntryIn]:
    return [labels.EntryIn(e.label, e.treatment, e.capex_percent) for e in body]


@router.get("/label-maps", response_model=list[VersionOut], summary="Label map versions")
def list_versions(principal: Proposer, db: Db) -> list[VersionOut]:
    return _versions(db, list(labels.versions(db)))


@router.post(
    "/label-maps",
    response_model=VersionOut,
    status_code=status.HTTP_201_CREATED,
    summary="Propose a label map version from a date, citing a policy version",
)
def propose(body: VersionIn, principal: Keeper, db: Db) -> VersionOut:
    try:
        row = labels.propose(
            db,
            _entries(body.entries),
            body.effective_from,
            body.policy_version_id,
            body.rationale,
            _by(principal),
        )
    except Failure as error:
        raise _refuse(db, error) from error
    db.commit()
    return _versions(db, [row])[0]


@router.post(
    "/label-maps/{version_id}/approve",
    response_model=VersionOut,
    summary="Approve a proposed label map; never one's own",
)
def approve(version_id: Id, body: ApproveIn, principal: Approver, db: Db) -> VersionOut:
    try:
        row = labels.decide(db, version_id, True, body.note, _by(principal))
    except Failure as error:
        raise _refuse(db, error) from error
    db.commit()
    return _versions(db, [row])[0]


@router.post(
    "/label-maps/{version_id}/reject",
    response_model=VersionOut,
    summary="Reject a proposed label map with a reason; never one's own",
)
def reject(version_id: Id, body: RejectIn, principal: Approver, db: Db) -> VersionOut:
    try:
        row = labels.decide(db, version_id, False, body.note, _by(principal))
    except Failure as error:
        raise _refuse(db, error) from error
    db.commit()
    return _versions(db, [row])[0]


@router.post(
    "/label-maps/{version_id}/withdraw",
    response_model=VersionOut,
    summary="Withdraw one's own proposed label map",
)
def withdraw(version_id: Id, principal: Keeper, db: Db) -> VersionOut:
    try:
        row = labels.withdraw(db, version_id, _by(principal))
    except Failure as error:
        raise _refuse(db, error) from error
    db.commit()
    return _versions(db, [row])[0]


@router.post(
    "/label-maps/preview",
    response_model=CoverageOut,
    summary="What a draft map would classify of approved time; stores nothing",
)
def preview(body: PreviewIn, principal: Keeper, db: Db) -> CoverageOut:
    try:
        mapped = labels.entries_of(_entries(body.entries))
    except Failure as error:
        raise _refuse(db, error) from error
    start, end = _window(db, body.since, body.until)
    return _coverage(labels.coverage(db, mapped, start, end), None)


@router.get(
    "/label-maps/coverage",
    response_model=CoverageOut,
    summary="What a label map version (by default the one in force) classifies of approved time",
)
def coverage(
    principal: Proposer,
    db: Db,
    version_id: Annotated[int | None, Query(gt=0)] = None,
    since: Annotated[date | None, Query()] = None,
    until: Annotated[date | None, Query()] = None,
) -> CoverageOut:
    start, end = _window(db, since, until)
    if version_id is not None:
        version = db.get(LabelMapVersion, version_id)
        if version is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "No such label map version")
    else:
        version = work_items.in_force(db, end)
    mapped = work_items.as_map(work_items.entries(db, [version.id])[version.id]) if version else {}
    return _coverage(labels.coverage(db, mapped, start, end), version.id if version else None)
