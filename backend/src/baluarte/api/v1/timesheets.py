"""Timesheets (docs/TIME_CAPTURE.md#timesheets-m164).

A person submits their own timesheet and opens corrections of it. Their approver or backup,
or an administrator of the deployment, approves or rejects it; nobody decides their own.
Each step is audited as ``timesheet.*``.
"""

from datetime import date, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from baluarte import people
from baluarte.api.v1.controls import Person as Actor
from baluarte.api.v1.people import Signed, _by, _refused, actors
from baluarte.api.v1.time_records import ForPerson, _readable, _writable
from baluarte.auth.dependencies import Principal, database
from baluarte.auth.roles import Permission, Role
from baluarte.db.models import Person, Timesheet
from baluarte.people import PeopleRefused
from baluarte.timecapture import calendars, missing, timesheets
from baluarte.timetracking import settings as time_settings
from baluarte.users import display_names

router = APIRouter(prefix="/time-capture/timesheets", tags=["time capture"])

Db = Annotated[Session, Depends(database)]
SheetId = Annotated[int, Path(gt=0)]


class LineOut(BaseModel):
    kind: str
    # The time record's or GitLab time entry's ID.
    source_id: int
    work_date: date
    minutes: int
    rounded_minutes: int
    category: str | None
    leave_type: str | None
    target_kind: str | None
    reference: str | None
    description: str | None


class DifferenceOut(BaseModel):
    change: str
    before: LineOut | None
    after: LineOut | None


class DecisionOut(BaseModel):
    timesheet_id: int
    version: int
    action: str
    by: Actor
    acting_as: str | None
    reason: str | None
    digest: str | None
    # An approval by someone who also entered, changed or removed the person's entries.
    changed_by_decider: bool
    decided_at: datetime


class VersionOut(BaseModel):
    id: int
    version: int
    state: str
    corrects_id: int | None
    correction_reason: str | None
    round_minutes: int | None
    minutes: int | None
    digest: str | None
    submitted_at: datetime | None
    decided_at: datetime | None
    decided_as: str | None
    decision_reason: str | None


class TimesheetOut(BaseModel):
    person_id: int
    person: str
    period_start: date
    period_end: date
    # The latest version, or null while nothing has been submitted.
    current: VersionOut | None
    versions: list[VersionOut]
    # The version whose lines are listed: the current one unless another was asked for.
    shown: VersionOut | None
    # The shown version's lines: fixed once submitted, else the entries as they stand, with
    # the rounding that submitting would apply.
    lines: list[LineOut]
    minutes: int
    rounded_minutes: int
    expected_minutes: int
    # For an approved version: what changed since (to correct). For a submitted correction: what
    # it changes in the version it corrects.
    differences: list[DifferenceOut]
    # For a submitted version that corrects another (any state, the shown one): what it changed
    # in the version it corrects. Kept after approval, so a correction stays explained.
    corrections: list[DifferenceOut]
    decisions: list[DecisionOut]
    # Others (approvers, administrators) who entered, changed or removed entries in the period.
    changed_by: list[str]
    can_submit: bool
    can_correct: bool
    # As what the caller may decide the submitted version, or null.
    can_decide_as: str | None


class QueueItem(BaseModel):
    id: int
    person_id: int
    person: str
    period_start: date
    period_end: date
    version: int
    corrects_id: int | None
    minutes: int | None
    submitted_at: datetime | None
    # Others who entered, changed or removed the person's entries in the period.
    changed_by: list[str]
    # The caller's own timesheet, decided as themselves.
    own: bool


class DayIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Any day in the period; today in the person's time zone by default.
    on: date | None = None


class ReasonIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str | None = Field(None, max_length=timesheets.MAX_REASON)


def _admin(principal: Principal) -> bool:
    return Permission.SETTINGS_MANAGE in principal.permissions and principal.in_default_workspace


def _decides_own(db: Session, principal: Principal) -> bool:
    return timesheets.may_decide_own(
        db, principal.user_id, _admin(principal), Role.MANAGER in principal.roles
    )


def _changed_by(db: Session, person: Person, start: date, end: date) -> list[str]:
    names = display_names(db, timesheets.changed_by(db, person, start, end))
    return sorted(name or "someone else" for name in names.values())


def _line(line: timesheets.Line, rounded: int) -> LineOut:
    return LineOut(
        kind=line.kind,
        source_id=line.source_id,
        work_date=line.work_date,
        minutes=line.minutes,
        rounded_minutes=rounded,
        category=line.category,
        leave_type=line.leave_type,
        target_kind=line.target_kind,
        reference=line.reference,
        description=line.description,
    )


def _plain(line: timesheets.Line | None) -> LineOut | None:
    return _line(line, line.minutes) if line is not None else None


def _version(row: Timesheet) -> VersionOut:
    return VersionOut(
        id=row.id,
        version=row.version,
        state=row.state,
        corrects_id=row.corrects_id,
        correction_reason=row.correction_reason,
        round_minutes=row.round_minutes,
        minutes=row.minutes,
        digest=row.digest,
        submitted_at=row.submitted_at,
        decided_at=row.decided_at,
        decided_as=row.decided_as,
        decision_reason=row.decision_reason,
    )


def _view(
    db: Session, principal: Principal, person: Person, day: date, version: int | None = None
) -> TimesheetOut:
    start, end = timesheets.period_of(db, person, day)
    all_versions = timesheets.versions(db, person.id, start)
    current = all_versions[-1] if all_versions else None
    shown = current
    if version is not None:
        shown = next((v for v in all_versions if v.version == version), None)
        if shown is None:
            raise HTTPException(
                status.HTTP_404_NOT_FOUND,
                detail={"code": "no_version", "message": "No such version of this timesheet"},
            )
    lines: list[LineOut] = []
    differences: list[timesheets.Difference] = []
    corrections: list[timesheets.Difference] = []
    if shown is not None and shown.state != "open":
        rows = timesheets.stored(db, shown.id)
        lines = [_line(timesheets.as_line(r), r.rounded_minutes) for r in rows]
        mine = [timesheets.as_line(r) for r in rows]
        if shown.corrects_id is not None:
            before = [timesheets.as_line(r) for r in timesheets.stored(db, shown.corrects_id)]
            corrections = timesheets.differences(before, mine)
        if shown is current and shown.state == "approved":
            differences = timesheets.differences(mine, timesheets.counted(db, person, start, end))
        elif shown is current and shown.state == "submitted":
            differences = corrections
    else:
        # Nothing submitted yet, or the open version (only the latest can be open).
        unit = time_settings.load(db).timesheet_round_minutes
        lines = [
            _line(line, timesheets.round_minutes(line.minutes, unit))
            for line in timesheets.counted(db, person, start, end)
        ]
        if current is not None and current.corrects_id is not None:
            before = [timesheets.as_line(r) for r in timesheets.stored(db, current.corrects_id)]
            differences = timesheets.differences(before, timesheets.counted(db, person, start, end))
    expected = calendars.expected(db, person.id, start, end)
    steps = timesheets.decisions(db, [v.id for v in all_versions])
    named = actors(db, [(d.actor, d.user_id) for d in steps])
    number = {v.id: v.version for v in all_versions}
    decide_as: str | None = None
    if current is not None and current.state == "submitted":
        try:
            decide_as = timesheets.acting_as(
                db, current, principal.user_id, _admin(principal), _decides_own(db, principal)
            )
        except timesheets.NotYourDecision:
            decide_as = None
    return TimesheetOut(
        person_id=person.id,
        person=person.display_name,
        period_start=start,
        period_end=end,
        current=_version(current) if current else None,
        shown=_version(shown) if shown else None,
        versions=[_version(v) for v in all_versions],
        lines=lines,
        minutes=sum(line.minutes for line in lines),
        rounded_minutes=sum(line.rounded_minutes for line in lines),
        expected_minutes=sum(d.expected_minutes for d in expected),
        differences=[
            DifferenceOut(change=d.change, before=_plain(d.before), after=_plain(d.after))
            for d in differences
        ],
        corrections=[
            DifferenceOut(change=d.change, before=_plain(d.before), after=_plain(d.after))
            for d in corrections
        ],
        decisions=[
            DecisionOut(
                timesheet_id=d.timesheet_id,
                version=number[d.timesheet_id],
                action=d.action,
                by=named[(d.actor, d.user_id)],
                acting_as=d.acting_as,
                reason=d.reason,
                digest=d.digest,
                changed_by_decider=d.changed_by_decider,
                decided_at=d.decided_at,
            )
            for d in steps
        ],
        changed_by=_changed_by(db, person, start, end),
        # Whoever reads it (the person, their approvers, administrators) may submit or correct it.
        can_submit=person.active
        and (current is None or current.state == "open")
        and people.today_in(person.time_zone) >= end,
        can_correct=person.active and current is not None and current.state == "approved",
        can_decide_as=decide_as,
    )


@router.get("", response_model=TimesheetOut, summary="A person's timesheet for a period")
def get_timesheet(
    principal: Signed,
    db: Db,
    person_id: Annotated[int | None, Query(gt=0)] = None,
    on: date | None = None,
    version: Annotated[int | None, Query(gt=0)] = None,
) -> TimesheetOut:
    person = _readable(db, principal, person_id)
    return _view(db, principal, person, on or people.today_in(person.time_zone), version)


@router.get("/queue", response_model=list[QueueItem], summary="Timesheets waiting for you")
def get_queue(principal: Signed, db: Db) -> list[QueueItem]:
    rows = timesheets.queue(db, principal.user_id, _admin(principal), _decides_own(db, principal))
    persons = {
        p.id: p
        for p in db.scalars(select(Person).where(Person.id.in_({r.person_id for r in rows})))
    }
    return [
        QueueItem(
            id=r.id,
            person_id=r.person_id,
            person=persons[r.person_id].display_name,
            period_start=r.period_start,
            period_end=r.period_end,
            version=r.version,
            corrects_id=r.corrects_id,
            minutes=r.minutes,
            submitted_at=r.submitted_at,
            changed_by=_changed_by(db, persons[r.person_id], r.period_start, r.period_end),
            own=persons[r.person_id].user_id == principal.user_id,
        )
        for r in rows
    ]


@router.post("/submit", response_model=TimesheetOut, summary="Submit a timesheet")
def submit(body: DayIn, principal: Signed, db: Db, person_id: ForPerson = None) -> TimesheetOut:
    person = _writable(db, principal, person_id)
    day = body.on or people.today_in(person.time_zone)
    try:
        timesheets.submit(db, person, day, _by(principal))
    except PeopleRefused as error:
        db.rollback()
        raise _refused(error) from error
    db.commit()
    return _view(db, principal, person, day)


def _decided(
    principal: Principal, db: Session, timesheet_id: int, body: ReasonIn, approve: bool
) -> TimesheetOut:
    step = timesheets.approve if approve else timesheets.reject
    try:
        sheet = step(
            db,
            timesheet_id,
            principal.user_id,
            _admin(principal),
            _by(principal),
            body.reason,
            _decides_own(db, principal),
        )
    except timesheets.UnknownTimesheet as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such timesheet") from error
    except timesheets.NotYourDecision as error:
        db.rollback()
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            detail={
                "code": "not_your_decision",
                "message": "Only the person's approver, their backup or an administrator decides "
                "this timesheet; only approvers, managers and administrators decide their own",
            },
        ) from error
    except PeopleRefused as error:
        db.rollback()
        raise _refused(error) from error
    db.commit()
    person = db.get_one(Person, sheet.person_id)
    return _view(db, principal, person, sheet.period_start)


@router.post("/{timesheet_id}/approve", response_model=TimesheetOut, summary="Approve")
def approve(timesheet_id: SheetId, body: ReasonIn, principal: Signed, db: Db) -> TimesheetOut:
    return _decided(principal, db, timesheet_id, body, approve=True)


@router.post(
    "/{timesheet_id}/reject",
    response_model=TimesheetOut,
    summary="Reject, with a reason; a new open version follows",
)
def reject(timesheet_id: SheetId, body: ReasonIn, principal: Signed, db: Db) -> TimesheetOut:
    return _decided(principal, db, timesheet_id, body, approve=False)


@router.post(
    "/{timesheet_id}/correct",
    response_model=TimesheetOut,
    status_code=status.HTTP_201_CREATED,
    summary="Open a correction of an approved timesheet",
)
def correct(timesheet_id: SheetId, body: ReasonIn, principal: Signed, db: Db) -> TimesheetOut:
    sheet_row = db.get(Timesheet, timesheet_id)
    if sheet_row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such timesheet")
    try:
        person = _writable(db, principal, sheet_row.person_id)
    except HTTPException as error:
        if error.status_code == status.HTTP_404_NOT_FOUND:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "No such timesheet") from error
        raise
    try:
        sheet = timesheets.correct(db, person, timesheet_id, body.reason, _by(principal))
    except timesheets.UnknownTimesheet as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such timesheet") from error
    except PeopleRefused as error:
        db.rollback()
        raise _refused(error) from error
    db.commit()
    return _view(db, principal, person, sheet.period_start)


class PeriodStatusOut(BaseModel):
    person_id: int
    person: str
    period_start: date
    period_end: date
    state: str | None
    timesheet_id: int | None
    expected_minutes: int
    leave_minutes: int
    worked_minutes: int
    short_minutes: int
    missing: bool


class UnallocatedOut(BaseModel):
    record_id: int
    person_id: int
    person: str
    work_date: date
    minutes: int
    category: str


class UnattributedOut(BaseModel):
    connection_id: int
    connection: str
    username: str
    time_entries: int
    minutes: int
    last_spent_on: date


class MissingOut(BaseModel):
    since: date
    until: date
    grace_days: int
    # Ended periods with expected or recorded time, for the people the caller approves (every
    # active person for an administrator).
    periods: list[PeriodStatusOut]
    unallocated: list[UnallocatedOut]
    # GitLab time logs attributed to nobody; for administrators only, else empty.
    unattributed: list[UnattributedOut]


@router.get(
    "/missing",
    response_model=MissingOut,
    summary="Missing timesheets, time short of schedule and unallocated time",
)
def get_missing(
    principal: Signed,
    db: Db,
    since: date | None = None,
    person_id: Annotated[int | None, Query(gt=0)] = None,
) -> MissingOut:
    from baluarte.notifications.settings import load as load_notifications

    today = date.today()
    start = since or today - timedelta(days=missing.DEFAULT_DAYS)
    if start > today or (today - start).days > missing.MAX_DAYS:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={"code": "since", "message": "Look back between 0 and 366 days"},
        )
    admin = _admin(principal)
    if admin:
        ids = list(db.scalars(select(Person.id).where(Person.active.is_(True))))
    else:
        ids = people.approves(db, principal.user_id)
    if person_id is not None:
        ids = [i for i in ids if i == person_id]
    grace = load_notifications(db).events.timesheets_missing.grace_days
    periods = missing.statuses(db, ids, start, today, grace_days=grace)
    return MissingOut(
        since=start,
        until=today,
        grace_days=grace,
        periods=[PeriodStatusOut(**vars(p)) for p in periods],
        unallocated=[UnallocatedOut(**vars(u)) for u in missing.unallocated(db, ids, start, today)],
        unattributed=[UnattributedOut(**vars(u)) for u in missing.unattributed(db, start)]
        if admin
        else [],
    )
