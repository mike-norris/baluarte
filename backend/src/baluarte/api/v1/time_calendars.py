"""Calendars for time capture (roadmap M16.2, docs/TIME_CAPTURE.md#calendars-m162).

The timesheet period, work schedules, holiday calendars and leave types. Anyone signed in reads
the period and leave types (they record time against them); administrators of the deployment
change everything and read schedules and calendars. Audited as ``time_calendar.*``.
"""

from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from baluarte.api.v1.controls import Person as Actor
from baluarte.api.v1.people import Admin, Signed, _by, _refused, actors
from baluarte.auth.dependencies import database
from baluarte.db.models import Holiday, HolidayCalendar, LeaveType, TimePeriod, WorkSchedule
from baluarte.people import PeopleRefused
from baluarte.timecapture import calendars

router = APIRouter(prefix="/calendars", tags=["time capture"])

Db = Annotated[Session, Depends(database)]


class PeriodRow(BaseModel):
    id: int
    kind: calendars.PeriodKind
    # ISO weekday, 1 Monday to 7 Sunday; null for monthly.
    week_starts_on: int | None
    effective_from: date
    reason: str | None
    set_by: Actor
    set_at: datetime


class PeriodRange(BaseModel):
    start: date
    end: date


class PeriodOut(BaseModel):
    kind: calendars.PeriodKind
    week_starts_on: int | None
    # Null while the default (weekly from Monday) is in force.
    effective_from: date | None
    # The period holding ``on`` (today when not given), and the one after it.
    current: PeriodRange
    next: PeriodRange
    history: list[PeriodRow]


class PeriodIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: calendars.PeriodKind
    week_starts_on: int | None = Field(None, ge=1, le=7)
    effective_from: date
    reason: str | None = Field(None, max_length=calendars.MAX_REASON)


class ScheduleOut(BaseModel):
    id: int
    name: str
    # Minutes Monday to Sunday.
    minutes: list[int]
    weekly_minutes: int
    archived_at: datetime | None
    created_by: Actor
    created_at: datetime


class ScheduleIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=calendars.MAX_NAME)
    minutes: list[Annotated[int, Field(ge=0, le=1440)]] = Field(min_length=7, max_length=7)


class HolidayOut(BaseModel):
    id: int
    day: date
    name: str
    added_by: Actor
    added_at: datetime


class CalendarOut(BaseModel):
    id: int
    name: str
    archived_at: datetime | None
    created_by: Actor
    created_at: datetime
    holidays: list[HolidayOut]


class CalendarIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=calendars.MAX_NAME)


class CalendarPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(None, min_length=1, max_length=calendars.MAX_NAME)
    archived: bool | None = None


class HolidayIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    day: date
    name: str = Field(min_length=1, max_length=calendars.MAX_NAME)


class LeaveTypeOut(BaseModel):
    key: str
    name: str
    paid: bool
    archived_at: datetime | None


class LeaveTypeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=1, max_length=calendars.MAX_NAME)
    paid: bool = True


class LeaveTypePatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(None, min_length=1, max_length=calendars.MAX_NAME)
    paid: bool | None = None
    archived: bool | None = None


def _not_found(what: str) -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, f"No such {what}")


def _period(db: Session, on: date) -> PeriodOut:
    history = calendars.period_history(db)
    setting = calendars.setting_on(history, on)
    start, end = calendars.period_containing(history, on)
    after = calendars.period_containing(history, end.fromordinal(end.toordinal() + 1))
    named = actors(db, [(r.set_by, r.set_by_user_id) for r in history])
    return PeriodOut(
        kind=setting.kind,
        week_starts_on=setting.week_starts_on,
        effective_from=setting.effective_from,
        current=PeriodRange(start=start, end=end),
        next=PeriodRange(start=after[0], end=after[1]),
        history=[_period_row(r, named) for r in history],
    )


def _period_row(row: TimePeriod, named: dict[tuple[str, int | None], Actor]) -> PeriodRow:
    return PeriodRow(
        id=row.id,
        kind="monthly" if row.kind == "monthly" else "weekly",
        week_starts_on=row.week_starts_on,
        effective_from=row.effective_from,
        reason=row.reason,
        set_by=named[(row.set_by, row.set_by_user_id)],
        set_at=row.set_at,
    )


def _schedule(row: WorkSchedule, named: dict[tuple[str, int | None], Actor]) -> ScheduleOut:
    minutes = list(row.minutes())
    return ScheduleOut(
        id=row.id,
        name=row.name,
        minutes=minutes,
        weekly_minutes=sum(minutes),
        archived_at=row.archived_at,
        created_by=named[(row.created_by, row.created_by_user_id)],
        created_at=row.created_at,
    )


def _calendars(db: Session, rows: list[HolidayCalendar]) -> list[CalendarOut]:
    days = calendars.holidays(db, [r.id for r in rows])
    named = actors(
        db,
        [(r.created_by, r.created_by_user_id) for r in rows]
        + [(h.added_by, h.added_by_user_id) for group in days.values() for h in group],
    )

    def holiday(h: Holiday) -> HolidayOut:
        return HolidayOut(
            id=h.id,
            day=h.day,
            name=h.name,
            added_by=named[(h.added_by, h.added_by_user_id)],
            added_at=h.added_at,
        )

    return [
        CalendarOut(
            id=r.id,
            name=r.name,
            archived_at=r.archived_at,
            created_by=named[(r.created_by, r.created_by_user_id)],
            created_at=r.created_at,
            holidays=[holiday(h) for h in days[r.id]],
        )
        for r in rows
    ]


def _leave(row: LeaveType) -> LeaveTypeOut:
    return LeaveTypeOut(key=row.key, name=row.name, paid=row.paid, archived_at=row.archived_at)


# --- the period -----------------------------------------------------------------------------


@router.get("/period", response_model=PeriodOut, summary="The timesheet period")
def get_period(principal: Signed, db: Db, on: Annotated[date | None, Query()] = None) -> PeriodOut:
    return _period(db, on or date.today())


@router.post(
    "/period",
    response_model=PeriodOut,
    status_code=status.HTTP_201_CREATED,
    summary="Change the timesheet period from the first day of a later period",
)
def set_period(body: PeriodIn, principal: Admin, db: Db) -> PeriodOut:
    today = date.today()
    try:
        calendars.set_period(
            db,
            body.kind,
            body.week_starts_on,
            body.effective_from,
            body.reason,
            _by(principal),
            today,
        )
    except PeopleRefused as error:
        db.rollback()
        raise _refused(error) from error
    db.commit()
    return _period(db, today)


# --- schedules ------------------------------------------------------------------------------


@router.get("/schedules", response_model=list[ScheduleOut], summary="Work schedules")
def list_schedules(principal: Admin, db: Db, archived: bool = False) -> list[ScheduleOut]:
    rows = calendars.schedules(db, archived=archived)
    named = actors(db, [(r.created_by, r.created_by_user_id) for r in rows])
    return [_schedule(r, named) for r in rows]


@router.post(
    "/schedules",
    response_model=ScheduleOut,
    status_code=status.HTTP_201_CREATED,
    summary="Add a work schedule",
)
def create_schedule(body: ScheduleIn, principal: Admin, db: Db) -> ScheduleOut:
    try:
        row = calendars.create_schedule(db, body.name, body.minutes, _by(principal))
    except PeopleRefused as error:
        db.rollback()
        raise _refused(error) from error
    db.commit()
    return _schedule(row, actors(db, [(row.created_by, row.created_by_user_id)]))


@router.post(
    "/schedules/{schedule_id}/archive", response_model=ScheduleOut, summary="Archive a schedule"
)
def archive_schedule(
    schedule_id: Annotated[int, Path(gt=0)], principal: Admin, db: Db
) -> ScheduleOut:
    try:
        row = calendars.archive_schedule(db, schedule_id, _by(principal))
    except calendars.UnknownCalendarRecord as error:
        raise _not_found("schedule") from error
    except PeopleRefused as error:
        db.rollback()
        raise _refused(error) from error
    db.commit()
    return _schedule(row, actors(db, [(row.created_by, row.created_by_user_id)]))


# --- holiday calendars ----------------------------------------------------------------------


@router.get("/holidays", response_model=list[CalendarOut], summary="Holiday calendars")
def list_calendars(principal: Admin, db: Db, archived: bool = False) -> list[CalendarOut]:
    return _calendars(db, calendars.holiday_calendars(db, archived=archived))


@router.post(
    "/holidays",
    response_model=CalendarOut,
    status_code=status.HTTP_201_CREATED,
    summary="Add a holiday calendar",
)
def create_calendar(body: CalendarIn, principal: Admin, db: Db) -> CalendarOut:
    try:
        row = calendars.create_calendar(db, body.name, _by(principal))
    except PeopleRefused as error:
        db.rollback()
        raise _refused(error) from error
    db.commit()
    [out] = _calendars(db, [row])
    return out


@router.patch(
    "/holidays/{calendar_id}", response_model=CalendarOut, summary="Rename or archive a calendar"
)
def update_calendar(
    calendar_id: Annotated[int, Path(gt=0)], body: CalendarPatch, principal: Admin, db: Db
) -> CalendarOut:
    try:
        row = calendars.update_calendar(
            db, calendar_id, _by(principal), name=body.name, archived=body.archived
        )
    except calendars.UnknownCalendarRecord as error:
        raise _not_found("calendar") from error
    except PeopleRefused as error:
        db.rollback()
        raise _refused(error) from error
    db.commit()
    [out] = _calendars(db, [row])
    return out


@router.post(
    "/holidays/{calendar_id}/days",
    response_model=CalendarOut,
    status_code=status.HTTP_201_CREATED,
    summary="Add a holiday",
)
def add_holiday(
    calendar_id: Annotated[int, Path(gt=0)], body: HolidayIn, principal: Admin, db: Db
) -> CalendarOut:
    try:
        calendars.add_holiday(db, calendar_id, body.day, body.name, _by(principal))
    except calendars.UnknownCalendarRecord as error:
        raise _not_found("calendar") from error
    except PeopleRefused as error:
        db.rollback()
        raise _refused(error) from error
    db.commit()
    [out] = _calendars(db, [db.get_one(HolidayCalendar, calendar_id)])
    return out


@router.post(
    "/holidays/{calendar_id}/days/{holiday_id}/remove",
    response_model=CalendarOut,
    summary="Remove a holiday",
)
def remove_holiday(
    calendar_id: Annotated[int, Path(gt=0)],
    holiday_id: Annotated[int, Path(gt=0)],
    principal: Admin,
    db: Db,
) -> CalendarOut:
    try:
        calendars.remove_holiday(db, calendar_id, holiday_id, _by(principal))
    except calendars.UnknownCalendarRecord as error:
        raise _not_found("holiday") from error
    except PeopleRefused as error:
        db.rollback()
        raise _refused(error) from error
    db.commit()
    [out] = _calendars(db, [db.get_one(HolidayCalendar, calendar_id)])
    return out


# --- leave types ----------------------------------------------------------------------------


@router.get("/leave-types", response_model=list[LeaveTypeOut], summary="Leave types")
def list_leave_types(principal: Signed, db: Db, archived: bool = False) -> list[LeaveTypeOut]:
    return [_leave(r) for r in calendars.leave_types(db, archived=archived)]


@router.post(
    "/leave-types",
    response_model=LeaveTypeOut,
    status_code=status.HTTP_201_CREATED,
    summary="Add a leave type",
)
def create_leave_type(body: LeaveTypeIn, principal: Admin, db: Db) -> LeaveTypeOut:
    try:
        row = calendars.create_leave_type(db, body.key, body.name, body.paid, _by(principal))
    except PeopleRefused as error:
        db.rollback()
        raise _refused(error) from error
    db.commit()
    return _leave(row)


@router.patch("/leave-types/{key}", response_model=LeaveTypeOut, summary="Change a leave type")
def update_leave_type(
    key: Annotated[str, Path(min_length=1, max_length=40)],
    body: LeaveTypePatch,
    principal: Admin,
    db: Db,
) -> LeaveTypeOut:
    try:
        row = calendars.update_leave_type(
            db, key, _by(principal), name=body.name, paid=body.paid, archived=body.archived
        )
    except calendars.UnknownCalendarRecord as error:
        raise _not_found("leave type") from error
    except PeopleRefused as error:
        db.rollback()
        raise _refused(error) from error
    db.commit()
    return _leave(row)
