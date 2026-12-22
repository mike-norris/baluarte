"""Control reviews (M28.2, ADR-0031, docs/CONTROL_REVIEWS.md): each own control's review schedule,
the accountable person's reviews, and every control's standing for the compliance officer."""

from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from baluarte.api.v1.own_controls import AccountableOut
from baluarte.auth.dependencies import Principal, database, require
from baluarte.auth.roles import Permission
from baluarte.controls import own, reviews
from baluarte.controls.reviews import Outcome, PeriodState, ReviewRefused, Unit
from baluarte.db.models import (
    MAX_OWN_CONTROL_REVIEW_NOTE,
    OwnControl,
    OwnControlReview,
    OwnControlVersion,
)
from baluarte.policy.changes import Actor
from baluarte.policy.deadlines import today
from baluarte.users import display_names

router = APIRouter(tags=["control reviews"])

# Periods shown on a control's page: the latest ones, and every one still open.
SHOWN_PERIODS = 12


class PeriodOut(BaseModel):
    start: date
    end: date = Field(description="The last day to review it by")
    state: PeriodState
    review_ids: list[int]
    assessment_ids: list[int] = Field(description="Approved assessments that count for it")


class ReviewOut(BaseModel):
    id: int
    period_start: date
    period_end: date
    outcome: Outcome
    note: str | None
    version: int
    evidence_item_ids: list[int]
    reviewed_by: AccountableOut
    reviewed_at: datetime
    late: bool = Field(description="Recorded after its period ended")


class ScheduleOut(BaseModel):
    control_id: int
    key: str
    name: str
    reviewed: Unit | None = Field(
        description="How often it is reviewed; null while it is not reviewed on a schedule"
    )
    accountable: AccountableOut | None
    can_review: bool = Field(description="Whether you are the accountable person")
    periods: list[PeriodOut] = Field(
        description="Open periods and the latest ones, oldest first, with the next one"
    )
    overdue: int
    problem: ReviewOut | None = Field(
        description="The latest review, when it said the control does not work"
    )
    reviews: list[ReviewOut] = Field(description="Every review, newest first")


class ReviewIn(BaseModel):
    period_start: date = Field(description="The first day of the period reviewed")
    outcome: Outcome
    note: Annotated[str, Field(max_length=MAX_OWN_CONTROL_REVIEW_NOTE)] | None = Field(
        None, description="Required when it does not work"
    )
    evidence_item_ids: list[Annotated[int, Field(gt=0)]] = Field(
        default=[], max_length=reviews.MAX_EVIDENCE
    )


class StandingOut(BaseModel):
    control_id: int
    key: str
    name: str
    reviewed: Unit | None
    accountable: AccountableOut | None
    due: PeriodOut | None = Field(description="The current period, while not yet reviewed")
    overdue: list[PeriodOut]
    next: PeriodOut | None = Field(description="The next period to review")
    last_review: ReviewOut | None
    problem: ReviewOut | None


class StandingsOut(BaseModel):
    today: date
    controls: list[StandingOut]


def _person(user_id: int | None, names: dict[int, str | None]) -> AccountableOut | None:
    return AccountableOut(user_id=user_id, display_name=names.get(user_id)) if user_id else None


def _period(period: reviews.PeriodStatus) -> PeriodOut:
    return PeriodOut(
        start=period.period.start,
        end=period.period.end,
        state=period.state,
        review_ids=list(period.review_ids),
        assessment_ids=list(period.assessment_ids),
    )


def _review_outs(db: Session, rows: list[OwnControlReview]) -> list[ReviewOut]:
    names = display_names(db, [r.reviewed_by_user_id for r in rows])
    versions = dict(
        db.execute(
            select(OwnControlVersion.id, OwnControlVersion.version).where(
                OwnControlVersion.id.in_({r.own_control_version_id for r in rows})
            )
        ).all()
    )
    evidence = reviews.evidence_of(db, [r.id for r in rows])
    return [
        ReviewOut(
            id=r.id,
            period_start=r.period_start,
            period_end=r.period_end,
            outcome=r.outcome,  # type: ignore[arg-type]
            note=r.note,
            version=versions[r.own_control_version_id],
            evidence_item_ids=evidence.get(r.id, []),
            reviewed_by=AccountableOut(
                user_id=r.reviewed_by_user_id or 0,
                display_name=names.get(r.reviewed_by_user_id or 0),
            ),
            reviewed_at=r.created_at,
            late=r.created_at.date() > r.period_end,
        )
        for r in rows
    ]


def _control(db: Session, control_id: int) -> tuple[OwnControl, OwnControlVersion]:
    owned = db.get(OwnControl, control_id)
    current = own.in_force(db, control_id) if owned else None
    if owned is None or current is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such control")
    return owned, current


def _shown(periods: list[reviews.PeriodStatus]) -> list[reviews.PeriodStatus]:
    keep = {id(p) for p in periods[-SHOWN_PERIODS:]}
    return [p for p in periods if id(p) in keep or p.state == "overdue"]


def _schedule(db: Session, control_id: int, principal: Principal) -> ScheduleOut:
    owned, current = _control(db, control_id)
    found = reviews.standing(db, control_id, today(db))
    names = display_names(db, [found.accountable_user_id])
    outs = _review_outs(db, found.reviews)
    by_id = {r.id: r for r in outs}
    return ScheduleOut(
        control_id=owned.id,
        key=owned.key,
        name=current.name,
        reviewed=found.unit,
        accountable=_person(found.accountable_user_id, names),
        can_review=found.unit is not None and found.accountable_user_id == principal.user_id,
        periods=[_period(p) for p in _shown(found.periods)],
        overdue=len(found.overdue),
        problem=by_id[found.problem.id] if found.problem else None,
        reviews=outs,
    )


@router.get(
    "/own-controls/{control_id}/reviews",
    response_model=ScheduleOut,
    summary="An own control's review schedule and reviews",
    description="Periods follow the control's frequency (continuous controls quarterly) and the "
    "fiscal calendar. A period is `reviewed` by a review or an assessment approved in it, "
    "`overdue` once it has ended without one, `due` while it runs, and `upcoming` after today.",
    responses={404: {"description": "No such control"}},
)
def control_reviews(
    control_id: Annotated[int, Path(gt=0)],
    principal: Annotated[Principal, Depends(require(Permission.FINDINGS_READ))],
    db: Annotated[Session, Depends(database)],
) -> ScheduleOut:
    return _schedule(db, control_id, principal)


@router.post(
    "/own-controls/{control_id}/reviews",
    response_model=ScheduleOut,
    status_code=status.HTTP_201_CREATED,
    summary="Review an own control for one period",
    description="Only the control's accountable person. Any period that has started can be "
    "reviewed, missed ones included; reviewing late never moves later periods. A review is never "
    "changed: review the period again to correct it.",
    responses={
        404: {"description": "No such control"},
        409: {"description": "Refused; `code` says why"},
    },
)
def review_control(
    control_id: Annotated[int, Path(gt=0)],
    body: ReviewIn,
    principal: Annotated[Principal, Depends(require(Permission.FINDINGS_READ))],
    db: Annotated[Session, Depends(database)],
) -> ScheduleOut:
    _control(db, control_id)
    try:
        reviews.record(
            db,
            control_id,
            body.period_start,
            body.outcome,
            body.note,
            body.evidence_item_ids,
            Actor(principal.user_id, principal.actor),
            today(db),
        )
    except ReviewRefused as refused:
        code = (
            status.HTTP_403_FORBIDDEN
            if refused.reason == "not_accountable"
            else status.HTTP_409_CONFLICT
        )
        reason = {"code": refused.reason, "message": str(refused)}
        raise HTTPException(code, detail={**reason, "reasons": [reason]}) from refused
    db.commit()
    return _schedule(db, control_id, principal)


@router.get(
    "/control-reviews",
    response_model=StandingsOut,
    summary="Every own control's review standing",
    description="For the compliance officer: each control that is not retired, with its current "
    "period while unreviewed, its missed periods, the next period, its latest review and whether "
    "the owner reports a problem.",
)
def control_review_standings(
    _: Annotated[Principal, Depends(require(Permission.FINDINGS_READ))],
    db: Annotated[Session, Depends(database)],
) -> StandingsOut:
    day = today(db)
    rows = []
    for owned in db.scalars(select(OwnControl).order_by(OwnControl.key)):
        current = own.in_force(db, owned.id)
        if current is None or current.retired:
            continue
        rows.append((owned, current, reviews.standing(db, owned.id, day)))
    names = display_names(db, [s.accountable_user_id for _, _, s in rows])
    out = []
    for owned, current, found in rows:
        latest = _review_outs(db, found.reviews[:1])
        last = latest[0] if latest else None
        upcoming = next((p for p in found.periods if p.state in ("due", "upcoming")), None)
        out.append(
            StandingOut(
                control_id=owned.id,
                key=owned.key,
                name=current.name,
                reviewed=found.unit,
                accountable=_person(found.accountable_user_id, names),
                due=_period(found.due) if found.due else None,
                overdue=[_period(p) for p in found.overdue],
                next=_period(upcoming) if upcoming else None,
                last_review=last,
                problem=last if found.problem else None,
            )
        )
    return StandingsOut(today=day, controls=out)
