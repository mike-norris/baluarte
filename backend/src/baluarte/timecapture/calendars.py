"""Calendars for time capture (roadmap M16.2, docs/TIME_CAPTURE.md#calendars-m162).

- The timesheet period is deployment-wide: ``weekly`` from an ISO weekday, or ``monthly``, from a
  date. Its history is kept; a period never crosses a change of setting, so the period before a
  change ends the day before it.
- Work schedules give expected minutes per weekday; holiday calendars give dated days off. A
  person follows a schedule and a calendar from a date. A person with no schedule has no expected
  time.
- Leave types name the kinds of leave a person records (M16.3).

Every change is audited as ``time_calendar.*``, or ``person.*`` for a person's assignments.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from baluarte import audit
from baluarte.db.models import (
    WEEKDAYS,
    Holiday,
    HolidayCalendar,
    LeaveType,
    Person,
    PersonCalendar,
    PersonSchedule,
    TimePeriod,
    WorkSchedule,
)
from baluarte.people import PeopleRefused
from baluarte.policy.changes import Actor

PeriodKind = Literal["weekly", "monthly"]
# Weekly from Monday until an administrator chooses otherwise.
DEFAULT_KIND: PeriodKind = "weekly"
DEFAULT_WEEK_START = 1
MAX_NAME = 100
MAX_REASON = 1000
MAX_RANGE_DAYS = 3 * 366
KEY_FORMAT = re.compile(r"^[a-z][a-z0-9_]{0,39}$")


class CalendarRefused(PeopleRefused):
    """A calendar change cannot be made; ``code`` says why."""


class UnknownCalendarRecord(Exception):
    pass


def _record(
    db: Session, by: Actor, action: str, resource: str, ident: object, **details: object
) -> None:
    audit.record(
        db,
        actor=by.actor,
        action=action,
        resource_type=resource,
        resource_id=str(ident),
        details=details,
    )


def _name(value: str, what: str) -> str:
    cleaned = value.strip()
    if not 1 <= len(cleaned) <= MAX_NAME:
        raise CalendarRefused(
            "name", f"Give {what} a name of up to {MAX_NAME} characters", invalid=True
        )
    return cleaned


# --- the timesheet period -------------------------------------------------------------------


@dataclass(frozen=True)
class PeriodSetting:
    kind: PeriodKind
    week_starts_on: int | None
    effective_from: date | None


def period_history(db: Session) -> list[TimePeriod]:
    return list(db.scalars(select(TimePeriod).order_by(TimePeriod.effective_from, TimePeriod.id)))


def _setting(row: TimePeriod) -> PeriodSetting:
    kind: PeriodKind = "monthly" if row.kind == "monthly" else "weekly"
    return PeriodSetting(kind, row.week_starts_on, row.effective_from)


def setting_on(history: Sequence[TimePeriod], day: date) -> PeriodSetting:
    """The setting in force on ``day``: the latest on or before it, else weekly from Monday."""
    found = PeriodSetting(DEFAULT_KIND, DEFAULT_WEEK_START, None)
    for row in sorted(history, key=lambda r: (r.effective_from, r.id)):
        if row.effective_from <= day:
            found = _setting(row)
    return found


def _bounds(setting: PeriodSetting, day: date) -> tuple[date, date]:
    if setting.kind == "monthly":
        start = day.replace(day=1)
        following = (start + timedelta(days=32)).replace(day=1)
        return start, following - timedelta(days=1)
    first = setting.week_starts_on or DEFAULT_WEEK_START
    start = day - timedelta(days=(day.isoweekday() - first) % 7)
    return start, start + timedelta(days=6)


def period_containing(history: Sequence[TimePeriod], day: date) -> tuple[date, date]:
    """The first and last day of the period holding ``day``. A period starts no earlier than the
    setting it follows, and ends before the next setting takes effect."""
    setting = setting_on(history, day)
    start, end = _bounds(setting, day)
    if setting.effective_from is not None and start < setting.effective_from:
        start = setting.effective_from
    later = [r.effective_from for r in history if r.effective_from > day]
    if later and min(later) <= end:
        end = min(later) - timedelta(days=1)
    return start, end


def starts_a_period(kind: PeriodKind, week_starts_on: int | None, day: date) -> bool:
    if kind == "monthly":
        return day.day == 1
    return week_starts_on is not None and day.isoweekday() == week_starts_on


def set_period(
    db: Session,
    kind: PeriodKind,
    week_starts_on: int | None,
    effective_from: date,
    reason: str | None,
    by: Actor,
    today: date,
) -> TimePeriod:
    """The timesheet period from ``effective_from``, the first day of a period of the new kind
    after the current period ends, so no period already begun changes. The caller commits."""
    if kind not in ("weekly", "monthly"):
        raise CalendarRefused("kind", "Choose weekly or monthly", invalid=True)
    if kind == "monthly":
        week_starts_on = None
    elif week_starts_on is None or not 1 <= week_starts_on <= 7:
        raise CalendarRefused("week_starts_on", "Choose the weekday a week starts on", invalid=True)
    if not starts_a_period(kind, week_starts_on, effective_from):
        raise CalendarRefused(
            "effective_from",
            "The new period must start on the first day of a month"
            if kind == "monthly"
            else "The new period must start on the weekday a week starts on",
            invalid=True,
        )
    history = period_history(db)
    _, current_end = period_containing(history, today)
    if effective_from <= current_end:
        raise CalendarRefused(
            "too_soon",
            f"A change takes effect after the current period ends on {current_end.isoformat()}",
        )
    why = (reason or "").strip() or None
    if why is not None and len(why) > MAX_REASON:
        raise CalendarRefused(
            "reason", f"Give a reason of up to {MAX_REASON} characters", invalid=True
        )
    row = TimePeriod(
        kind=kind,
        week_starts_on=week_starts_on,
        effective_from=effective_from,
        reason=why,
        set_by=by.actor,
        set_by_user_id=by.user_id,
    )
    db.add(row)
    db.flush()
    _record(
        db,
        by,
        "time_calendar.period_set",
        "time_period",
        row.id,
        kind=kind,
        week_starts_on=week_starts_on,
        effective_from=effective_from.isoformat(),
    )
    return row


# --- work schedules -------------------------------------------------------------------------


def schedules(db: Session, *, archived: bool = False) -> list[WorkSchedule]:
    statement = select(WorkSchedule).order_by(WorkSchedule.name, WorkSchedule.id)
    if not archived:
        statement = statement.where(WorkSchedule.archived_at.is_(None))
    return list(db.scalars(statement))


def create_schedule(db: Session, name: str, minutes: Sequence[int], by: Actor) -> WorkSchedule:
    if len(minutes) != 7 or any(not 0 <= m <= 1440 for m in minutes):
        raise CalendarRefused(
            "minutes", "Give minutes for each day, Monday to Sunday, 0 to 1,440", invalid=True
        )
    row = WorkSchedule(
        name=_name(name, "the schedule"),
        created_by=by.actor,
        created_by_user_id=by.user_id,
        **{f"{d}_minutes": m for d, m in zip(WEEKDAYS, minutes, strict=True)},
    )
    db.add(row)
    db.flush()
    _record(
        db, by, "time_calendar.schedule_created", "work_schedule", row.id, minutes=list(minutes)
    )
    return row


def archive_schedule(db: Session, schedule_id: int, by: Actor) -> WorkSchedule:
    row = db.get(WorkSchedule, schedule_id, with_for_update=True)
    if row is None:
        raise UnknownCalendarRecord
    if row.archived_at is not None:
        raise CalendarRefused("archived", "This schedule is already archived")
    # Archived schedules can no longer be assigned; people following one keep it.
    row.archived_at = datetime.now(UTC)
    db.flush()
    _record(db, by, "time_calendar.schedule_archived", "work_schedule", row.id)
    return row


# --- holiday calendars ----------------------------------------------------------------------


def holiday_calendars(db: Session, *, archived: bool = False) -> list[HolidayCalendar]:
    statement = select(HolidayCalendar).order_by(HolidayCalendar.name, HolidayCalendar.id)
    if not archived:
        statement = statement.where(HolidayCalendar.archived_at.is_(None))
    return list(db.scalars(statement))


def holidays(
    db: Session, calendar_ids: Sequence[int], start: date | None = None, end: date | None = None
) -> dict[int, list[Holiday]]:
    out: dict[int, list[Holiday]] = {i: [] for i in calendar_ids}
    if not calendar_ids:
        return out
    statement = select(Holiday).where(
        Holiday.calendar_id.in_(calendar_ids), Holiday.removed_at.is_(None)
    )
    if start is not None:
        statement = statement.where(Holiday.day >= start)
    if end is not None:
        statement = statement.where(Holiday.day <= end)
    for row in db.scalars(statement.order_by(Holiday.day)):
        out[row.calendar_id].append(row)
    return out


def create_calendar(db: Session, name: str, by: Actor) -> HolidayCalendar:
    row = HolidayCalendar(
        name=_name(name, "the calendar"), created_by=by.actor, created_by_user_id=by.user_id
    )
    db.add(row)
    db.flush()
    _record(db, by, "time_calendar.calendar_created", "holiday_calendar", row.id)
    return row


def update_calendar(
    db: Session, calendar_id: int, by: Actor, *, name: str | None, archived: bool | None
) -> HolidayCalendar:
    row = db.get(HolidayCalendar, calendar_id, with_for_update=True)
    if row is None:
        raise UnknownCalendarRecord
    changed: dict[str, object] = {}
    if name is not None and _name(name, "the calendar") != row.name:
        row.name = _name(name, "the calendar")
        changed["name"] = True
    if archived is not None and archived != (row.archived_at is not None):
        row.archived_at = datetime.now(UTC) if archived else None
        changed["archived"] = archived
    if changed:
        db.flush()
        _record(db, by, "time_calendar.calendar_updated", "holiday_calendar", row.id, **changed)
    return row


def add_holiday(db: Session, calendar_id: int, day: date, name: str, by: Actor) -> Holiday:
    calendar = db.get(HolidayCalendar, calendar_id)
    if calendar is None:
        raise UnknownCalendarRecord
    taken = db.scalar(
        select(Holiday.id).where(
            Holiday.calendar_id == calendar_id, Holiday.day == day, Holiday.removed_at.is_(None)
        )
    )
    if taken is not None:
        raise CalendarRefused("taken", "That day is already a holiday in this calendar")
    row = Holiday(
        calendar_id=calendar_id,
        day=day,
        name=_name(name, "the holiday"),
        added_by=by.actor,
        added_by_user_id=by.user_id,
    )
    db.add(row)
    db.flush()
    _record(
        db, by, "time_calendar.holiday_added", "holiday_calendar", calendar_id, day=day.isoformat()
    )
    return row


def remove_holiday(db: Session, calendar_id: int, holiday_id: int, by: Actor) -> Holiday:
    row = db.get(Holiday, holiday_id, with_for_update=True)
    if row is None or row.calendar_id != calendar_id:
        raise UnknownCalendarRecord
    if row.removed_at is not None:
        raise CalendarRefused("already_removed", "This holiday was already removed")
    row.removed_at = datetime.now(UTC)
    row.removed_by = by.actor
    row.removed_by_user_id = by.user_id
    db.flush()
    _record(
        db,
        by,
        "time_calendar.holiday_removed",
        "holiday_calendar",
        calendar_id,
        day=row.day.isoformat(),
    )
    return row


# --- leave types ----------------------------------------------------------------------------


def leave_types(db: Session, *, archived: bool = False) -> list[LeaveType]:
    statement = select(LeaveType).order_by(LeaveType.name, LeaveType.id)
    if not archived:
        statement = statement.where(LeaveType.archived_at.is_(None))
    return list(db.scalars(statement))


def create_leave_type(db: Session, key: str, name: str, paid: bool, by: Actor) -> LeaveType:
    if not KEY_FORMAT.match(key):
        raise CalendarRefused(
            "key", "A key is lower-case letters, digits and underscores, up to 40", invalid=True
        )
    if db.scalar(select(LeaveType.id).where(LeaveType.key == key)) is not None:
        raise CalendarRefused("key_taken", "That key is already a leave type")
    row = LeaveType(
        key=key,
        name=_name(name, "the leave type"),
        paid=paid,
        created_by=by.actor,
        created_by_user_id=by.user_id,
    )
    db.add(row)
    db.flush()
    _record(db, by, "time_calendar.leave_type_created", "leave_type", row.key, paid=paid)
    return row


def update_leave_type(
    db: Session,
    key: str,
    by: Actor,
    *,
    name: str | None,
    paid: bool | None,
    archived: bool | None,
) -> LeaveType:
    row = db.scalar(select(LeaveType).where(LeaveType.key == key).with_for_update())
    if row is None:
        raise UnknownCalendarRecord
    changed: dict[str, object] = {}
    if name is not None and _name(name, "the leave type") != row.name:
        row.name = _name(name, "the leave type")
        changed["name"] = True
    if paid is not None and paid != row.paid:
        row.paid = paid
        changed["paid"] = paid
    if archived is not None and archived != (row.archived_at is not None):
        row.archived_at = datetime.now(UTC) if archived else None
        changed["archived"] = archived
    if changed:
        db.flush()
        _record(db, by, "time_calendar.leave_type_updated", "leave_type", row.key, **changed)
    return row


# --- a person's schedule and calendar -------------------------------------------------------


def schedule_history(db: Session, person_ids: Sequence[int]) -> dict[int, list[PersonSchedule]]:
    out: dict[int, list[PersonSchedule]] = {i: [] for i in person_ids}
    if person_ids:
        for row in db.scalars(
            select(PersonSchedule)
            .where(PersonSchedule.person_id.in_(person_ids))
            .order_by(PersonSchedule.effective_from, PersonSchedule.id)
        ):
            out[row.person_id].append(row)
    return out


def calendar_history(db: Session, person_ids: Sequence[int]) -> dict[int, list[PersonCalendar]]:
    out: dict[int, list[PersonCalendar]] = {i: [] for i in person_ids}
    if person_ids:
        for row in db.scalars(
            select(PersonCalendar)
            .where(PersonCalendar.person_id.in_(person_ids))
            .order_by(PersonCalendar.effective_from, PersonCalendar.id)
        ):
            out[row.person_id].append(row)
    return out


def latest_on[T: (PersonSchedule, PersonCalendar)](history: Sequence[T], day: date) -> T | None:
    """The assignment in force on ``day``: the latest on or before it."""
    found: T | None = None
    for row in sorted(history, key=lambda r: (r.effective_from, r.id)):
        if row.effective_from <= day:
            found = row
    return found


def assign_schedule(
    db: Session, person: Person, schedule_id: int, effective_from: date, by: Actor
) -> PersonSchedule:
    schedule = db.get(WorkSchedule, schedule_id)
    if schedule is None:
        raise CalendarRefused("unknown_schedule", "No such work schedule")
    if schedule.archived_at is not None:
        raise CalendarRefused("archived", "An archived schedule cannot be assigned")
    row = PersonSchedule(
        person_id=person.id,
        schedule_id=schedule_id,
        effective_from=effective_from,
        set_by=by.actor,
        set_by_user_id=by.user_id,
    )
    db.add(row)
    db.flush()
    _record(
        db,
        by,
        "person.schedule_set",
        "person",
        person.id,
        schedule_id=schedule_id,
        effective_from=effective_from.isoformat(),
    )
    return row


def assign_calendar(
    db: Session, person: Person, calendar_id: int | None, effective_from: date, by: Actor
) -> PersonCalendar:
    if calendar_id is not None:
        calendar = db.get(HolidayCalendar, calendar_id)
        if calendar is None:
            raise CalendarRefused("unknown_calendar", "No such holiday calendar")
        if calendar.archived_at is not None:
            raise CalendarRefused("archived", "An archived calendar cannot be assigned")
    row = PersonCalendar(
        person_id=person.id,
        calendar_id=calendar_id,
        effective_from=effective_from,
        set_by=by.actor,
        set_by_user_id=by.user_id,
    )
    db.add(row)
    db.flush()
    _record(
        db,
        by,
        "person.calendar_set",
        "person",
        person.id,
        calendar_id=calendar_id,
        effective_from=effective_from.isoformat(),
    )
    return row


# --- expected time --------------------------------------------------------------------------


@dataclass(frozen=True)
class ExpectedDay:
    day: date
    schedule_id: int | None
    # The schedule's minutes for the weekday; 0 without a schedule.
    scheduled_minutes: int
    holiday: str | None
    # Scheduled minutes, or 0 on a holiday. Approved leave is subtracted in M16.5.
    expected_minutes: int


def expected(db: Session, person_id: int, start: date, end: date) -> list[ExpectedDay]:
    """Each day from ``start`` to ``end`` with the minutes the person's schedule expects, less
    holidays of the calendar they follow that day."""
    if end < start:
        raise CalendarRefused("range", "The range ends before it starts", invalid=True)
    if (end - start).days > MAX_RANGE_DAYS:
        raise CalendarRefused("range", "A range is at most three years", invalid=True)
    assigned = schedule_history(db, [person_id])[person_id]
    followed = calendar_history(db, [person_id])[person_id]
    schedule_rows = {
        s.id: s
        for s in db.scalars(
            select(WorkSchedule).where(WorkSchedule.id.in_({a.schedule_id for a in assigned}))
        )
    }
    calendar_ids = sorted({c.calendar_id for c in followed if c.calendar_id is not None})
    days_off = {
        (h.calendar_id, h.day): h.name
        for group in holidays(db, calendar_ids, start, end).values()
        for h in group
    }
    out = []
    day = start
    while day <= end:
        schedule = latest_on(assigned, day)
        calendar = latest_on(followed, day)
        minutes = schedule_rows[schedule.schedule_id].minutes()[day.weekday()] if schedule else 0
        holiday = (
            days_off.get((calendar.calendar_id, day))
            if calendar is not None and calendar.calendar_id is not None
            else None
        )
        out.append(
            ExpectedDay(
                day=day,
                schedule_id=schedule.schedule_id if schedule else None,
                scheduled_minutes=minutes,
                holiday=holiday,
                expected_minutes=0 if holiday else minutes,
            )
        )
        day += timedelta(days=1)
    return out
