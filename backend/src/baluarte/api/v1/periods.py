"""Period closing (roadmap M17.4, docs/LABOR_COST.md#period-closing-m174).

Finance closes calendar months in order (``periods:close``), freezing their cost lines; later
changes are posted as adjustments when the next month closes. Only the latest closed month
reopens, with a reason. Reading closes needs ``costs:read``. Deployment-wide, so only from the
default workspace.
"""

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Path, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from baluarte.api.v1.controls import Person as Actor
from baluarte.api.v1.people import _by, _refused, actors
from baluarte.auth.dependencies import Principal, database, require_deployment
from baluarte.auth.roles import Permission
from baluarte.db.models import CostAdjustment, PeriodClose, PeriodCostLine
from baluarte.finance import periods
from baluarte.people import PeopleRefused

router = APIRouter(prefix="/finance", tags=["finance"])

Reader = Annotated[Principal, Depends(require_deployment(Permission.COSTS_READ))]
Closer = Annotated[Principal, Depends(require_deployment(Permission.PERIODS_CLOSE))]
Db = Annotated[Session, Depends(database)]
Month = Annotated[str, Path(pattern=r"^\d{4}-\d{2}$")]


class CloseOut(BaseModel):
    id: int
    month: str
    reporting_currency: str | None
    totals: dict[str, Any]
    lines: int
    adjustments: int
    digest: str
    note: str | None
    closed_by: Actor
    closed_at: datetime
    reopened_by: Actor | None
    reopened_at: datetime | None
    reopen_reason: str | None


class FrozenLineOut(BaseModel):
    id: int
    line_key: str
    timesheet_line_id: int
    timesheet_id: int
    timesheet_version: int
    person_id: int
    work_date: date
    hours: Decimal
    category: str | None
    reference: str | None
    state: str
    reason: str | None
    rate_id: int | None
    exchange_rate_id: int | None
    reporting_amount: Decimal | None
    treatment: str | None
    capex_percent: int
    classification_id: int | None
    policy_version_id: int | None
    capex: Decimal | None
    opex: Decimal | None


class AdjustmentOut(BaseModel):
    id: int | None
    close_id: int | None
    month: str
    line_key: str
    kind: str
    person_id: int
    work_date: date
    reference: str | None
    category: str | None
    previous_line_id: int | None
    timesheet_line_id: int | None
    timesheet_version: int | None
    previous_state: str | None
    state: str | None
    hours_delta: Decimal
    amount_delta: Decimal
    capex_delta: Decimal
    opex_delta: Decimal
    provisional_delta: Decimal


class PeriodsOut(BaseModel):
    closes: list[CloseOut]
    # The next month that can close, and the adjustments closing it would post now.
    next_month: str | None
    pending_adjustments: list[AdjustmentOut]


class PeriodOut(BaseModel):
    close: CloseOut
    lines: list[FrozenLineOut]
    # Adjustments to this month posted by later closes in force.
    adjusted_by: list[AdjustmentOut]
    # Adjustments to earlier months this close posted.
    posted: list[AdjustmentOut]


class CloseIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    month: str = Field(pattern=r"^\d{4}-\d{2}$")
    note: str | None = Field(default=None, max_length=2000)


class ReopenIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=1, max_length=2000)


def _closes(db: Session, rows: list[PeriodClose]) -> list[CloseOut]:
    named = actors(
        db,
        [(r.closed_by, r.closed_by_user_id) for r in rows]
        + [(r.reopened_by, r.reopened_by_user_id) for r in rows],
    )
    return [
        CloseOut(
            id=r.id,
            month=f"{r.month:%Y-%m}",
            reporting_currency=r.reporting_currency,
            totals=r.totals,
            lines=r.lines,
            adjustments=r.adjustments,
            digest=r.digest,
            note=r.note,
            closed_by=named[(r.closed_by, r.closed_by_user_id)],
            closed_at=r.closed_at,
            reopened_by=named.get((r.reopened_by or "", r.reopened_by_user_id))
            if r.reopened_by
            else None,
            reopened_at=r.reopened_at,
            reopen_reason=r.reopen_reason,
        )
        for r in rows
    ]


def _adjustment(a: CostAdjustment | periods.Adjustment) -> AdjustmentOut:
    return AdjustmentOut(
        id=a.id if isinstance(a, CostAdjustment) else None,
        close_id=a.close_id if isinstance(a, CostAdjustment) else None,
        month=f"{a.month:%Y-%m}",
        line_key=a.line_key,
        kind=a.kind,
        person_id=a.person_id,
        work_date=a.work_date,
        reference=a.reference,
        category=a.category,
        previous_line_id=a.previous_line_id,
        timesheet_line_id=a.timesheet_line_id,
        timesheet_version=a.timesheet_version,
        previous_state=a.previous_state,
        state=a.state,
        hours_delta=a.hours_delta,
        amount_delta=a.amount_delta,
        capex_delta=a.capex_delta,
        opex_delta=a.opex_delta,
        provisional_delta=a.provisional_delta,
    )


def _line(r: PeriodCostLine) -> FrozenLineOut:
    return FrozenLineOut.model_validate(r, from_attributes=True)


def _month(value: str) -> date:
    try:
        return periods.month_of(value)
    except PeopleRefused as error:
        raise _refused(error) from error


@router.get("/periods", response_model=PeriodsOut, summary="Closed months and the next to close")
def list_periods(principal: Reader, db: Db) -> PeriodsOut:
    latest = periods.latest(db)
    upcoming = periods.next_month(latest.month) if latest is not None else None
    return PeriodsOut(
        closes=_closes(db, list(periods.closes(db))),
        next_month=f"{upcoming:%Y-%m}" if upcoming else None,
        pending_adjustments=[_adjustment(a) for a in periods.pending_adjustments(db)],
    )


@router.get("/periods/{month}", response_model=PeriodOut, summary="A closed month")
def get_period(principal: Reader, db: Db, month: Month) -> PeriodOut:
    row = periods.in_force(db, _month(month))
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This month is not closed")
    return PeriodOut(
        close=_closes(db, [row])[0],
        lines=[_line(r) for r in periods.frozen_lines(db, row.id)],
        adjusted_by=[_adjustment(a) for a in periods.posted_for(db, row.month)],
        posted=[_adjustment(a) for a in periods.posted_in(db, row.id)],
    )


@router.post(
    "/periods",
    response_model=CloseOut,
    status_code=status.HTTP_201_CREATED,
    summary="Close a month",
)
def close_period(principal: Closer, db: Db, body: CloseIn) -> CloseOut:
    try:
        row = periods.close(
            db, _month(body.month), body.note, _by(principal), datetime.now(UTC).date()
        )
    except PeopleRefused as error:
        db.rollback()
        raise _refused(error) from error
    db.commit()
    return _closes(db, [row])[0]


@router.post("/periods/{month}/reopen", response_model=CloseOut, summary="Reopen a closed month")
def reopen_period(principal: Closer, db: Db, month: Month, body: ReopenIn) -> CloseOut:
    try:
        row = periods.reopen(db, _month(month), body.reason, _by(principal))
    except PeopleRefused as error:
        db.rollback()
        raise _refused(error) from error
    db.commit()
    return _closes(db, [row])[0]
