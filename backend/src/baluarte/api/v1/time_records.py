"""Native time: entries, timers and work categories (docs/TIME_CAPTURE.md).

A signed-in user records their own time once an administrator has made them a person. Their
approvers, and administrators of the deployment, read it. Administrators keep work categories.
"""

from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from baluarte import people
from baluarte.api.v1.people import Admin, Signed, _by, _refused, reads_time_of
from baluarte.auth.dependencies import Principal, database
from baluarte.db.models import LeaveType, Person, TimeRecord, TimeTimer, WorkCategory
from baluarte.people import PeopleRefused
from baluarte.timecapture import calendars, records
from baluarte.users import display_names

router = APIRouter(prefix="/time-capture", tags=["time capture"])

Db = Annotated[Session, Depends(database)]
RecordId = Annotated[int, Path(gt=0)]


class CategoryOut(BaseModel):
    key: str
    name: str
    needs_work_item: bool
    is_leave: bool
    archived_at: datetime | None


class CategoryIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=1, max_length=100)
    needs_work_item: bool = False


class CategoryPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(None, min_length=1, max_length=100)
    needs_work_item: bool | None = None
    archived: bool | None = None


class TargetOut(BaseModel):
    kind: str
    # A GitLab reference, such as group/project#12.
    reference: str
    # The issue's title, when the register has it.
    title: str | None


class RecordOut(BaseModel):
    id: int
    work_date: date
    minutes: int
    category: str
    leave_type: str | None
    target: TargetOut | None
    description: str | None
    source: str
    timer_id: int | None
    # The timer ran more than a day and was stopped at the end of its first day.
    flagged: bool
    # Who last entered or changed it, when not the person: their approver or an administrator.
    changed_by: str | None
    created_at: datetime
    updated_at: datetime


class RecordsOut(BaseModel):
    person_id: int
    start: date
    end: date
    minutes: int
    items: list[RecordOut]


class RecordIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    work_date: date
    minutes: int = Field(ge=1, le=records.MAX_DAY_MINUTES)
    category: str = Field(min_length=1, max_length=40)
    leave_type: str | None = Field(None, max_length=40)
    # A GitLab reference: group/project, group/project#12, group/project!3 or group&5.
    reference: str | None = Field(None, max_length=500)
    # Needed only when the path is on more than one connection.
    connection_id: int | None = Field(None, gt=0)
    description: str | None = Field(None, max_length=records.MAX_DESCRIPTION)


class TimerOut(BaseModel):
    id: int
    started_at: datetime
    category: str
    target: TargetOut | None
    description: str | None


class TimerState(BaseModel):
    timer: TimerOut | None
    # Entries written by this call: a replaced, stopped or expired timer's.
    written: list[RecordOut]


class TimerIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: str = Field(min_length=1, max_length=40)
    reference: str | None = Field(None, max_length=500)
    connection_id: int | None = Field(None, gt=0)
    description: str | None = Field(None, max_length=records.MAX_DESCRIPTION)


def _keys(db: Session) -> tuple[dict[int, str], dict[int, str]]:
    categories = dict(db.execute(select(WorkCategory.id, WorkCategory.key)).all())
    leave = dict(db.execute(select(LeaveType.id, LeaveType.key)).all())
    return categories, leave


def _target(view: records.TargetView | None) -> TargetOut | None:
    if view is None:
        return None
    return TargetOut(kind=view.kind, reference=view.reference, title=view.title)


def _records(db: Session, rows: list[TimeRecord]) -> list[RecordOut]:
    categories, leave = _keys(db)
    targets = records.describe(db, rows)
    owners = dict(
        db.execute(
            select(Person.id, Person.user_id).where(Person.id.in_({r.person_id for r in rows}))
        ).all()
    )
    others = {
        r.id: r.updated_by_user_id
        for r in rows
        if r.updated_by_user_id is not None and r.updated_by_user_id != owners[r.person_id]
    }
    names = display_names(db, others.values())
    return [
        RecordOut(
            id=r.id,
            work_date=r.work_date,
            minutes=r.minutes,
            category=categories[r.category_id],
            leave_type=leave.get(r.leave_type_id) if r.leave_type_id else None,
            target=_target(targets.get(id(r))),
            description=r.description,
            source=r.source,
            timer_id=r.timer_id,
            flagged=r.flagged,
            changed_by=(names.get(others[r.id]) or "someone else") if r.id in others else None,
            created_at=r.created_at,
            updated_at=r.updated_at,
        )
        for r in rows
    ]


def _timer(db: Session, timer: TimeTimer | None) -> TimerOut | None:
    if timer is None:
        return None
    categories, _ = _keys(db)
    target = records.describe(db, [timer]).get(id(timer))
    return TimerOut(
        id=timer.id,
        started_at=timer.started_at,
        category=categories[timer.category_id],
        target=_target(target),
        description=timer.description,
    )


def _category(row: WorkCategory) -> CategoryOut:
    return CategoryOut(
        key=row.key,
        name=row.name,
        needs_work_item=row.needs_work_item,
        is_leave=row.is_leave,
        archived_at=row.archived_at,
    )


def _me(db: Session, principal: Principal) -> Person:
    person = db.scalar(select(Person).where(Person.user_id == principal.user_id))
    if person is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail={
                "code": "no_person",
                "message": "You are not set up to record time; an administrator adds you on the "
                "People page",
            },
        )
    if not person.active:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail={"code": "inactive", "message": "Your person record is deactivated"},
        )
    return person


def _readable(db: Session, principal: Principal, person_id: int | None) -> Person:
    """The person whose time is read: the caller's own by default; another's for an
    administrator of the deployment or one of that person's approvers."""
    if person_id is None:
        person = db.scalar(select(Person).where(Person.user_id == principal.user_id))
        if person is None:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                detail={"code": "no_person", "message": "You are not set up to record time"},
            )
        return person
    try:
        person = people.get(db, person_id)
    except people.UnknownPerson as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such person") from error
    if not reads_time_of(db, principal, person):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such person")
    return person


def _writable(db: Session, principal: Principal, person_id: int | None) -> Person:
    """The person whose time is written: the caller's own by default; another active person's
    for one of their approvers or an administrator of the deployment, on their behalf."""
    if person_id is None:
        return _me(db, principal)
    person = _readable(db, principal, person_id)
    if person.user_id == principal.user_id:
        return _me(db, principal)
    if not person.active:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail={"code": "inactive", "message": f"{person.display_name} is deactivated"},
        )
    return person


ForPerson = Annotated[int | None, Query(gt=0, description="Someone else's, on their behalf")]


def _entry(body: RecordIn) -> records.Entry:
    return records.Entry(
        work_date=body.work_date,
        minutes=body.minutes,
        category=body.category,
        leave_type=body.leave_type,
        reference=body.reference,
        connection_id=body.connection_id,
        description=body.description,
    )


# --- categories -----------------------------------------------------------------------------


@router.get("/categories", response_model=list[CategoryOut], summary="Work categories")
def list_categories(principal: Signed, db: Db, archived: bool = False) -> list[CategoryOut]:
    return [_category(r) for r in records.categories(db, archived=archived)]


@router.post(
    "/categories",
    response_model=CategoryOut,
    status_code=status.HTTP_201_CREATED,
    summary="Add a work category",
)
def create_category(body: CategoryIn, principal: Admin, db: Db) -> CategoryOut:
    try:
        row = records.create_category(db, body.key, body.name, body.needs_work_item, _by(principal))
    except PeopleRefused as error:
        db.rollback()
        raise _refused(error) from error
    db.commit()
    return _category(row)


@router.patch("/categories/{key}", response_model=CategoryOut, summary="Change a work category")
def update_category(
    key: Annotated[str, Path(min_length=1, max_length=40)],
    body: CategoryPatch,
    principal: Admin,
    db: Db,
) -> CategoryOut:
    try:
        row = records.update_category(
            db,
            key,
            _by(principal),
            name=body.name,
            needs_work_item=body.needs_work_item,
            archived=body.archived,
        )
    except records.UnknownRecord as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such work category") from error
    except PeopleRefused as error:
        db.rollback()
        raise _refused(error) from error
    db.commit()
    return _category(row)


# --- entries --------------------------------------------------------------------------------


@router.get(
    "/records",
    response_model=RecordsOut,
    summary="A person's entries (the caller's own by default), the current period by default",
)
def list_records(
    principal: Signed,
    db: Db,
    person_id: Annotated[int | None, Query(gt=0)] = None,
    start: date | None = None,
    end: date | None = None,
) -> RecordsOut:
    person = _readable(db, principal, person_id)
    if start is None or end is None:
        start, end = calendars.period_containing(
            calendars.period_history(db), people.today_in(person.time_zone)
        )
    if person.user_id == principal.user_id and person.active:
        # Reading one's own time stops a timer left running more than a day.
        if records.expire(db, person, _by(principal)) is not None:
            db.commit()
    try:
        rows = records.records(db, person.id, start, end)
    except PeopleRefused as error:
        raise _refused(error) from error
    return RecordsOut(
        person_id=person.id,
        start=start,
        end=end,
        minutes=sum(r.minutes for r in rows),
        items=_records(db, rows),
    )


@router.post(
    "/records",
    response_model=RecordOut,
    status_code=status.HTTP_201_CREATED,
    summary="Record time",
)
def create_record(
    body: RecordIn, principal: Signed, db: Db, person_id: ForPerson = None
) -> RecordOut:
    person = _writable(db, principal, person_id)
    try:
        row = records.create(db, person, _entry(body), _by(principal))
    except PeopleRefused as error:
        db.rollback()
        raise _refused(error) from error
    db.commit()
    [out] = _records(db, [row])
    return out


@router.put("/records/{record_id}", response_model=RecordOut, summary="Change an entry")
def update_record(
    record_id: RecordId, body: RecordIn, principal: Signed, db: Db, person_id: ForPerson = None
) -> RecordOut:
    person = _writable(db, principal, person_id)
    try:
        row = records.update(db, person, record_id, _entry(body), _by(principal))
    except records.UnknownRecord as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such entry") from error
    except PeopleRefused as error:
        db.rollback()
        raise _refused(error) from error
    db.commit()
    [out] = _records(db, [row])
    return out


@router.post("/records/{record_id}/remove", response_model=RecordOut, summary="Remove an entry")
def remove_record(
    record_id: RecordId, principal: Signed, db: Db, person_id: ForPerson = None
) -> RecordOut:
    person = _writable(db, principal, person_id)
    try:
        row = records.remove(db, person, record_id, _by(principal))
    except records.UnknownRecord as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such entry") from error
    db.commit()
    [out] = _records(db, [row])
    return out


# --- the timer ------------------------------------------------------------------------------


@router.get("/timer", response_model=TimerState, summary="The caller's running timer")
def get_timer(principal: Signed, db: Db) -> TimerState:
    person = _me(db, principal)
    written: list[TimeRecord] = []
    expired = records.expire(db, person, _by(principal))
    if expired is not None:
        written = list(db.scalars(select(TimeRecord).where(TimeRecord.timer_id == expired.id)))
        db.commit()
    return TimerState(
        timer=_timer(db, records.running(db, person.id)), written=_records(db, written)
    )


@router.post("/timer/start", response_model=TimerState, summary="Start a timer")
def start_timer(body: TimerIn, principal: Signed, db: Db) -> TimerState:
    person = _me(db, principal)
    try:
        timer, written = records.start(
            db,
            person,
            body.category,
            body.reference,
            body.connection_id,
            body.description,
            _by(principal),
        )
    except PeopleRefused as error:
        db.rollback()
        raise _refused(error) from error
    db.commit()
    return TimerState(timer=_timer(db, timer), written=_records(db, written))


def _stop(principal: Principal, db: Session, discard: bool) -> TimerState:
    person = _me(db, principal)
    try:
        written = records.stop(db, person, _by(principal), discard=discard)
    except PeopleRefused as error:
        db.rollback()
        raise _refused(error) from error
    db.commit()
    return TimerState(timer=None, written=_records(db, written))


@router.post("/timer/stop", response_model=TimerState, summary="Stop the timer, recording it")
def stop_timer(principal: Signed, db: Db) -> TimerState:
    return _stop(principal, db, discard=False)


@router.post(
    "/timer/discard", response_model=TimerState, summary="Stop the timer, recording nothing"
)
def discard_timer(principal: Signed, db: Db) -> TimerState:
    return _stop(principal, db, discard=True)
