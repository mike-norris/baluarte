"""Departments, cost centers and the fiscal calendar (roadmap M19.1, docs/REPORTING.md).

Administrators keep departments and cost centers, and set them on people (``/people``).
Finance sets the month the fiscal year starts in. Anyone signed in can read both, since reports
group by them.
"""

from datetime import UTC, date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from baluarte import organization, people
from baluarte.api.v1.controls import Person as Actor
from baluarte.api.v1.people import actors
from baluarte.auth.dependencies import Principal, current_principal, database, require_deployment
from baluarte.auth.roles import Permission
from baluarte.db.models import FiscalCalendar, OrgUnit
from baluarte.policy.changes import Actor as By

router = APIRouter(prefix="/organization", tags=["organization"])

Admin = Annotated[Principal, Depends(require_deployment(Permission.SETTINGS_MANAGE))]
Finance = Annotated[Principal, Depends(require_deployment(Permission.RATES_MANAGE))]
Signed = Annotated[Principal, Depends(current_principal)]
Db = Annotated[Session, Depends(database)]
UnitId = Annotated[int, Path(gt=0)]


class UnitOut(BaseModel):
    id: int
    kind: organization.Kind
    code: str
    name: str
    created_by: Actor
    created_at: datetime
    archived_by: Actor | None
    archived_at: datetime | None


class UnitsOut(BaseModel):
    items: list[UnitOut]


class UnitIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: organization.Kind
    code: str = Field(min_length=1, max_length=32)
    name: str = Field(min_length=1, max_length=organization.MAX_NAME)


class RenameIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=organization.MAX_NAME)


class FiscalChangeOut(BaseModel):
    id: int
    start_month: int
    effective_from: date
    reason: str | None
    set_by: Actor
    set_at: datetime


class FiscalPeriodOut(BaseModel):
    month: date
    year: int
    year_label: str
    year_start: date
    year_end: date
    quarter: int
    quarter_label: str
    quarter_start: date
    quarter_end: date
    short: bool


class FiscalOut(BaseModel):
    # The start month in force for ``period.month``; January before any change.
    start_month: int
    period: FiscalPeriodOut
    history: list[FiscalChangeOut]


class FiscalIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start_month: int = Field(ge=1, le=12)
    # The first day of the first fiscal year under the new start.
    effective_from: date
    reason: str | None = Field(None, max_length=organization.MAX_REASON)


def _by(principal: Principal) -> By:
    return By(user_id=principal.user_id, actor=f"user:{principal.user_id}")


def _refused(error: people.PeopleRefused) -> HTTPException:
    return HTTPException(
        status.HTTP_422_UNPROCESSABLE_CONTENT if error.invalid else status.HTTP_409_CONFLICT,
        detail={"code": error.code, "message": error.message},
    )


def _not_found() -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, "No such department or cost center")


def _units(db: Session, rows: list[OrgUnit]) -> list[UnitOut]:
    named = actors(
        db,
        [(u.created_by, u.created_by_user_id) for u in rows]
        + [(u.archived_by, u.archived_by_user_id) for u in rows],
    )
    return [
        UnitOut(
            id=u.id,
            kind="department" if u.kind == "department" else "cost_center",
            code=u.code,
            name=u.name,
            created_by=named[(u.created_by, u.created_by_user_id)],
            created_at=u.created_at,
            archived_by=named.get((u.archived_by, u.archived_by_user_id))
            if u.archived_by
            else None,
            archived_at=u.archived_at,
        )
        for u in rows
    ]


@router.get("/units", response_model=UnitsOut, summary="List departments and cost centers")
def list_units(
    principal: Signed,
    db: Db,
    kind: organization.Kind | None = None,
    state: Literal["active", "all"] = "active",
) -> UnitsOut:
    rows = list(organization.units(db, kind, archived=state == "all"))
    return UnitsOut(items=_units(db, rows))


@router.post(
    "/units",
    response_model=UnitOut,
    status_code=status.HTTP_201_CREATED,
    summary="Add a department or cost center",
)
def create_unit(body: UnitIn, principal: Admin, db: Db) -> UnitOut:
    try:
        unit = organization.create_unit(db, body.kind, body.code, body.name, _by(principal))
    except people.PeopleRefused as error:
        db.rollback()
        raise _refused(error) from error
    db.commit()
    return _units(db, [unit])[0]


@router.patch("/units/{unit_id}", response_model=UnitOut, summary="Rename a unit")
def rename_unit(unit_id: UnitId, body: RenameIn, principal: Admin, db: Db) -> UnitOut:
    try:
        unit = organization.get_unit(db, unit_id, lock=True)
        organization.rename_unit(db, unit, body.name, _by(principal))
    except organization.UnknownUnit as error:
        raise _not_found() from error
    except people.PeopleRefused as error:
        db.rollback()
        raise _refused(error) from error
    db.commit()
    return _units(db, [unit])[0]


@router.post(
    "/units/{unit_id}/archive",
    response_model=UnitOut,
    summary="Archive a unit nobody is in today or later",
)
def archive_unit(unit_id: UnitId, principal: Admin, db: Db) -> UnitOut:
    try:
        unit = organization.get_unit(db, unit_id, lock=True)
        organization.archive_unit(db, unit, datetime.now(UTC).date(), _by(principal))
    except organization.UnknownUnit as error:
        raise _not_found() from error
    except people.PeopleRefused as error:
        db.rollback()
        raise _refused(error) from error
    db.commit()
    return _units(db, [unit])[0]


def _fiscal(db: Session, month: date) -> FiscalOut:
    history = list(organization.fiscal_history(db))
    period = organization.fiscal_period(history, month)
    named = actors(db, [(r.set_by, r.set_by_user_id) for r in history])
    return FiscalOut(
        start_month=organization.start_month_on(history, period.month),
        period=FiscalPeriodOut(
            month=period.month,
            year=period.year,
            year_label=period.year_label,
            year_start=period.year_start,
            year_end=period.year_end,
            quarter=period.quarter,
            quarter_label=period.quarter_label,
            quarter_start=period.quarter_start,
            quarter_end=period.quarter_end,
            short=period.short,
        ),
        history=[_change(r, named) for r in history],
    )


def _change(row: FiscalCalendar, named: dict[tuple[str, int | None], Actor]) -> FiscalChangeOut:
    return FiscalChangeOut(
        id=row.id,
        start_month=row.start_month,
        effective_from=row.effective_from,
        reason=row.reason,
        set_by=named[(row.set_by, row.set_by_user_id)],
        set_at=row.set_at,
    )


@router.get(
    "/fiscal-calendar",
    response_model=FiscalOut,
    summary="The fiscal calendar, and the fiscal year and quarter of a month (this month by "
    "default)",
)
def fiscal_calendar(principal: Signed, db: Db, month: date | None = None) -> FiscalOut:
    return _fiscal(db, month or datetime.now(UTC).date())


@router.post(
    "/fiscal-calendar",
    response_model=FiscalOut,
    status_code=status.HTTP_201_CREATED,
    summary="Start fiscal years in another month, from the first such year",
)
def set_fiscal_calendar(body: FiscalIn, principal: Finance, db: Db) -> FiscalOut:
    try:
        organization.set_fiscal_start(
            db, body.start_month, body.effective_from, body.reason, _by(principal)
        )
    except people.PeopleRefused as error:
        db.rollback()
        raise _refused(error) from error
    db.commit()
    return _fiscal(db, body.effective_from)
