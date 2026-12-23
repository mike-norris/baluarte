"""CapEx/OpEx classification (docs/LABOR_COST.md#classification-m172).

Engineering proposes (``classifications:propose``: administrators, managers and finance); finance
approves or rejects (``classifications:approve``) citing a capitalization policy version, and
keeps policies and project phases (``capitalization:manage``). Deployment-wide, so only from the
default workspace.
"""

from datetime import date, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from baluarte.api.v1.controls import Person as Actor
from baluarte.api.v1.people import _by, _refused, actors
from baluarte.auth.dependencies import Principal, database, require_deployment
from baluarte.auth.roles import Permission
from baluarte.db.models import (
    CapitalizationPolicy,
    CostClassification,
    GitLabProject,
    ProjectPhase,
)
from baluarte.finance import classification as cls
from baluarte.people import PeopleRefused

router = APIRouter(prefix="/finance", tags=["finance"])

Proposer = Annotated[Principal, Depends(require_deployment(Permission.CLASSIFICATIONS_PROPOSE))]
Approver = Annotated[Principal, Depends(require_deployment(Permission.CLASSIFICATIONS_APPROVE))]
Keeper = Annotated[Principal, Depends(require_deployment(Permission.CAPITALIZATION_MANAGE))]
Db = Annotated[Session, Depends(database)]
Id = Annotated[int, Path(gt=0)]
State = Literal["proposed", "approved", "rejected", "withdrawn", "superseded"]


class VersionOut(BaseModel):
    id: int
    version: int
    effective_from: date
    body: str
    created_by: Actor
    created_at: datetime


class PolicyOut(BaseModel):
    id: int
    name: str
    archived_at: datetime | None
    created_by: Actor
    created_at: datetime
    versions: list[VersionOut]


class PolicyIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=20000)
    effective_from: date


class VersionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    body: str = Field(min_length=1, max_length=20000)
    effective_from: date


class PhaseOut(BaseModel):
    id: int
    project_id: int
    project: str
    phase: cls.Phase
    effective_from: date
    reason: str | None
    set_by: Actor
    set_at: datetime


class PhaseIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    project: str = Field(min_length=1, max_length=500)
    phase: cls.Phase
    effective_from: date
    reason: str | None = Field(default=None, max_length=1000)


class ClassificationOut(BaseModel):
    id: int
    target_kind: cls.TargetKind
    target: str
    effective_from: date
    treatment: cls.Treatment
    capex_percent: int
    always_opex: bool
    rationale: str
    proposed_treatment: cls.Treatment
    proposed_capex_percent: int
    state: State
    proposed_by: Actor
    proposed_at: datetime
    decided_by: Actor | None
    decided_at: datetime | None
    decision_note: str | None
    policy_version_id: int | None
    development_review: bool
    superseded_at: datetime | None


class ProposalIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # A work item reference (group/project, group/project#12, group&5) or a category key.
    reference: str | None = Field(default=None, max_length=500)
    category: str | None = Field(default=None, max_length=40)
    treatment: cls.Treatment
    capex_percent: int | None = Field(default=None, ge=0, le=100)
    effective_from: date
    rationale: str = Field(min_length=1, max_length=4000)
    always_opex: bool = False


class ApproveIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    policy_version_id: int = Field(gt=0)
    # Leave out to approve the proposal as it stands.
    treatment: cls.Treatment | None = None
    capex_percent: int | None = Field(default=None, ge=0, le=100)
    note: str | None = Field(default=None, max_length=4000)


class RejectIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note: str = Field(min_length=1, max_length=4000)


class AppliedOut(BaseModel):
    on: date
    state: Literal["approved", "pending"]
    treatment: cls.Treatment | None
    capex_percent: int
    source: cls.Source | None
    classification_id: int | None
    policy_version_id: int | None
    phase: cls.Phase | None
    proposed_id: int | None
    label_map_version_id: int | None
    # How the label map in force saw the item's labels: classified, or why not.
    label_source: str | None
    labels: list[str]


class PendingOut(BaseModel):
    target_key: str
    target_kind: cls.TargetKind | None
    label: str
    minutes: int
    lines: int
    proposed_id: int | None


class QueueOut(BaseModel):
    since: date
    until: date
    proposals: list[ClassificationOut]
    stale: list[ClassificationOut]
    pending: list[PendingOut]


def _not_found(what: str) -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, f"No such {what}")


def _policies(db: Session, rows: list[CapitalizationPolicy]) -> list[PolicyOut]:
    found = cls.versions(db, [p.id for p in rows])
    pairs: list[tuple[str | None, int | None]] = [
        (p.created_by, p.created_by_user_id) for p in rows
    ]
    pairs += [(v.created_by, v.created_by_user_id) for vs in found.values() for v in vs]
    named = actors(db, pairs)
    return [
        PolicyOut(
            id=p.id,
            name=p.name,
            archived_at=p.archived_at,
            created_by=named[(p.created_by, p.created_by_user_id)],
            created_at=p.created_at,
            versions=[
                VersionOut(
                    id=v.id,
                    version=v.version,
                    effective_from=v.effective_from,
                    body=v.body,
                    created_by=named[(v.created_by, v.created_by_user_id)],
                    created_at=v.created_at,
                )
                for v in found.get(p.id, [])
            ],
        )
        for p in rows
    ]


def _classifications(db: Session, rows: list[CostClassification]) -> list[ClassificationOut]:
    labels = cls.labels(db, rows)
    pairs: list[tuple[str | None, int | None]] = []
    for r in rows:
        pairs += [(r.proposed_by, r.proposed_by_user_id), (r.decided_by, r.decided_by_user_id)]
    named = actors(db, pairs)
    return [
        ClassificationOut(
            id=r.id,
            target_kind=r.target_kind,  # type: ignore[arg-type]
            target=labels[r.id],
            effective_from=r.effective_from,
            treatment=r.treatment,  # type: ignore[arg-type]
            capex_percent=r.capex_percent,
            always_opex=r.always_opex,
            rationale=r.rationale,
            proposed_treatment=r.proposed_treatment,  # type: ignore[arg-type]
            proposed_capex_percent=r.proposed_capex_percent,
            state=r.state,  # type: ignore[arg-type]
            proposed_by=named[(r.proposed_by, r.proposed_by_user_id)],
            proposed_at=r.proposed_at,
            decided_by=named[(r.decided_by, r.decided_by_user_id)] if r.decided_by else None,
            decided_at=r.decided_at,
            decision_note=r.decision_note,
            policy_version_id=r.policy_version_id,
            development_review=r.development_review,
            superseded_at=r.superseded_at,
        )
        for r in rows
    ]


def _refuse(db: Session, error: Exception) -> HTTPException:
    db.rollback()
    if isinstance(error, cls.UnknownRecord):
        return _not_found("record")
    if isinstance(error, cls.NotAllowed):
        return HTTPException(status.HTTP_403_FORBIDDEN, str(error))
    if isinstance(error, PeopleRefused):
        return _refused(error)
    raise error


Failure = (cls.UnknownRecord, cls.NotAllowed, PeopleRefused)


# --- policies -------------------------------------------------------------------------------


@router.get("/policies", response_model=list[PolicyOut], summary="Capitalization policies")
def list_policies(principal: Proposer, db: Db, archived: bool = False) -> list[PolicyOut]:
    return _policies(db, list(cls.policies(db, archived=archived)))


@router.post(
    "/policies",
    response_model=PolicyOut,
    status_code=status.HTTP_201_CREATED,
    summary="Add a capitalization policy with its first version",
)
def create_policy(body: PolicyIn, principal: Keeper, db: Db) -> PolicyOut:
    try:
        row = cls.create_policy(db, body.name, body.body, body.effective_from, _by(principal))
    except Failure as error:
        raise _refuse(db, error) from error
    db.commit()
    return _policies(db, [row])[0]


@router.post(
    "/policies/{policy_id}/versions",
    response_model=PolicyOut,
    status_code=status.HTTP_201_CREATED,
    summary="Add a new version of a policy's text",
)
def add_version(policy_id: Id, body: VersionIn, principal: Keeper, db: Db) -> PolicyOut:
    try:
        cls.add_version(db, policy_id, body.body, body.effective_from, _by(principal))
    except Failure as error:
        raise _refuse(db, error) from error
    db.commit()
    policy = db.get(CapitalizationPolicy, policy_id)
    if policy is None:  # pragma: no cover - added to above
        raise _not_found("policy")
    return _policies(db, [policy])[0]


@router.post("/policies/{policy_id}/archive", response_model=PolicyOut, summary="Archive a policy")
def archive_policy(policy_id: Id, principal: Keeper, db: Db) -> PolicyOut:
    try:
        row = cls.archive_policy(db, policy_id, _by(principal))
    except Failure as error:
        raise _refuse(db, error) from error
    db.commit()
    return _policies(db, [row])[0]


# --- phases ---------------------------------------------------------------------------------


def _phases(db: Session, rows: list[ProjectPhase]) -> list[PhaseOut]:
    ids = {r.project_id for r in rows}
    paths = (
        dict(
            db.execute(
                select(GitLabProject.id, GitLabProject.path_with_namespace).where(
                    GitLabProject.id.in_(ids)
                )
            ).all()
        )
        if ids
        else {}
    )
    named = actors(db, [(r.set_by, r.set_by_user_id) for r in rows])
    return [
        PhaseOut(
            id=r.id,
            project_id=r.project_id,
            project=paths.get(r.project_id, "?"),
            phase=r.phase,  # type: ignore[arg-type]
            effective_from=r.effective_from,
            reason=r.reason,
            set_by=named[(r.set_by, r.set_by_user_id)],
            set_at=r.set_at,
        )
        for r in rows
    ]


@router.get("/phases", response_model=list[PhaseOut], summary="Project phases, newest first")
def list_phases(principal: Proposer, db: Db) -> list[PhaseOut]:
    return _phases(db, list(cls.phases(db)))


@router.post(
    "/phases",
    response_model=PhaseOut,
    status_code=status.HTTP_201_CREATED,
    summary="Set a project's phase from a date",
)
def set_phase(body: PhaseIn, principal: Keeper, db: Db) -> PhaseOut:
    try:
        row = cls.set_phase(
            db, body.project, body.phase, body.effective_from, body.reason, _by(principal)
        )
    except Failure as error:
        raise _refuse(db, error) from error
    db.commit()
    return _phases(db, [row])[0]


# --- classifications ------------------------------------------------------------------------


@router.get("/classifications", response_model=list[ClassificationOut], summary="Classifications")
def list_classifications(
    principal: Proposer,
    db: Db,
    state: Annotated[list[State] | None, Query()] = None,
) -> list[ClassificationOut]:
    return _classifications(db, list(cls.classifications(db, state)))


@router.post(
    "/classifications",
    response_model=ClassificationOut,
    status_code=status.HTTP_201_CREATED,
    summary="Propose a classification from a date",
)
def propose(body: ProposalIn, principal: Proposer, db: Db) -> ClassificationOut:
    try:
        target = cls.target_of(db, body.reference, body.category)
        row = cls.propose(
            db,
            target,
            body.treatment,
            body.capex_percent,
            body.effective_from,
            body.rationale,
            body.always_opex,
            _by(principal),
        )
    except Failure as error:
        raise _refuse(db, error) from error
    db.commit()
    return _classifications(db, [row])[0]


@router.post(
    "/classifications/{classification_id}/approve",
    response_model=ClassificationOut,
    summary="Approve a proposal, citing a policy version; never one's own",
)
def approve(
    classification_id: Id, body: ApproveIn, principal: Approver, db: Db
) -> ClassificationOut:
    try:
        row = cls.decide(
            db,
            classification_id,
            True,
            body.note,
            body.policy_version_id,
            body.treatment,
            body.capex_percent,
            _by(principal),
        )
    except Failure as error:
        raise _refuse(db, error) from error
    db.commit()
    return _classifications(db, [row])[0]


@router.post(
    "/classifications/{classification_id}/reject",
    response_model=ClassificationOut,
    summary="Reject a proposal with a reason; never one's own",
)
def reject(classification_id: Id, body: RejectIn, principal: Approver, db: Db) -> ClassificationOut:
    try:
        row = cls.decide(db, classification_id, False, body.note, None, None, None, _by(principal))
    except Failure as error:
        raise _refuse(db, error) from error
    db.commit()
    return _classifications(db, [row])[0]


@router.post(
    "/classifications/{classification_id}/withdraw",
    response_model=ClassificationOut,
    summary="Withdraw one's own proposal",
)
def withdraw(classification_id: Id, principal: Proposer, db: Db) -> ClassificationOut:
    try:
        row = cls.withdraw(db, classification_id, _by(principal))
    except Failure as error:
        raise _refuse(db, error) from error
    db.commit()
    return _classifications(db, [row])[0]


@router.get(
    "/classifications/applies",
    response_model=AppliedOut,
    summary="Which classification applies to time on a work item or category on a day",
)
def applies(
    principal: Proposer,
    db: Db,
    reference: Annotated[str | None, Query(max_length=500)] = None,
    category: Annotated[str | None, Query(max_length=40)] = None,
    on: Annotated[date | None, Query()] = None,
) -> AppliedOut:
    day = on or date.today()
    try:
        context = cls.context_of(db, reference, category)
    except Failure as error:
        raise _refuse(db, error) from error
    result = cls.classify(db, context, day)
    return AppliedOut(
        on=day,
        state=result.state,
        treatment=result.treatment,
        capex_percent=result.capex_percent,
        source=result.source,
        classification_id=result.classification_id,
        policy_version_id=result.policy_version_id,
        phase=result.phase,
        proposed_id=result.proposed_id,
        label_map_version_id=result.label_map_version_id,
        label_source=result.label_source,
        labels=list(result.labels),
    )


@router.get(
    "/classifications/queue",
    response_model=QueueOut,
    summary="Proposals to decide, approvals citing a replaced policy version, and pending time",
)
def queue(
    principal: Proposer,
    db: Db,
    since: Annotated[date | None, Query()] = None,
    until: Annotated[date | None, Query()] = None,
) -> QueueOut:
    end = until or date.today()
    start = since or (end.replace(day=1) - timedelta(days=62)).replace(day=1)
    if start > end or (end - start).days > 366:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={"code": "range", "message": "Choose up to a year, since before until"},
        )
    proposals = list(cls.classifications(db, ["proposed"]))
    return QueueOut(
        since=start,
        until=end,
        proposals=_classifications(db, proposals),
        stale=_classifications(db, list(cls.stale(db))),
        pending=[
            PendingOut(
                target_key=p.target_key,
                target_kind=p.target_kind,
                label=p.label,
                minutes=p.minutes,
                lines=p.lines,
                proposed_id=p.proposed_id,
            )
            for p in cls.pending_time(db, start, end)
        ],
    )
