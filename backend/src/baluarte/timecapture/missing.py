"""Missing and unallocated time (roadmap M16.5, docs/TIME_CAPTURE.md).

Computed, never stored:

- **Periods**: for each person with expected time in a period that has ended, the time expected
  (their schedule less holidays), the leave and work recorded, how far short of the schedule
  they are, and the timesheet's state. A timesheet is **missing** when nothing has been
  submitted a grace period after the period ended.
- **Unallocated**: entries in a category that needs a work item but have none (possible when a
  category starts needing one after the entry was made), and GitLab time logs attributed to
  nobody.

Worked and leave minutes come from the latest submitted version's lines when there is one, else
from the entries as they stand.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from baluarte import people
from baluarte.db.models import (
    GitLabInstance,
    Person,
    PersonIdentity,
    TimeEntry,
    TimePeriod,
    TimeRecord,
    Timesheet,
    WorkCategory,
)
from baluarte.timecapture import calendars, timesheets

# How far back periods are reported, by default and at most.
DEFAULT_DAYS = 90
MAX_DAYS = 366
MAX_UNATTRIBUTED = 500


@dataclass(frozen=True)
class PeriodStatus:
    person_id: int
    person: str
    user_id: int | None
    period_start: date
    period_end: date
    # The latest version's state, or None while nothing was ever submitted.
    state: str | None
    timesheet_id: int | None
    expected_minutes: int
    leave_minutes: int
    worked_minutes: int
    # Expected less leave and work, never below zero.
    short_minutes: int
    missing: bool


@dataclass(frozen=True)
class Unallocated:
    record_id: int
    person_id: int
    person: str
    work_date: date
    minutes: int
    category: str


@dataclass(frozen=True)
class Unattributed:
    connection_id: int
    connection: str
    username: str
    time_entries: int
    minutes: int
    last_spent_on: date


def periods_in(history: Sequence[TimePeriod], since: date, until: date) -> list[tuple[date, date]]:
    """The periods overlapping ``since`` to ``until``, in order."""
    found = []
    day = since
    while day <= until:
        start, end = calendars.period_containing(history, day)
        found.append((start, end))
        day = end + timedelta(days=1)
    return found


def statuses(
    db: Session, person_ids: Sequence[int], since: date, today: date, grace_days: int = 2
) -> list[PeriodStatus]:
    """Each ended period from ``since`` for the active people, with expected time. A period
    has ended when its last day is before today in the person's time zone."""
    if not person_ids:
        return []
    history = calendars.period_history(db)
    out = []
    for person in db.scalars(
        select(Person)
        .where(Person.id.in_(person_ids), Person.active.is_(True))
        .order_by(Person.display_name, Person.id)
    ):
        local_today = min(today, people.today_in(person.time_zone))
        ended = [
            (start, end)
            for start, end in periods_in(history, since, local_today)
            if end < local_today
        ]
        if not ended:
            continue
        # A timesheet keeps the period it was submitted for.
        sheets: dict[date, Timesheet] = {}
        for sheet in db.scalars(
            select(Timesheet)
            .where(
                Timesheet.person_id == person.id,
                Timesheet.period_end >= ended[0][0],
                Timesheet.period_start <= ended[-1][1],
            )
            .order_by(Timesheet.period_start, Timesheet.version)
        ):
            sheets[sheet.period_start] = sheet
        latest: Timesheet | None
        days = {
            d.day: d.expected_minutes
            for d in calendars.expected(db, person.id, ended[0][0], ended[-1][1])
        }
        for start, end in ended:
            expected = sum(
                days.get(start + timedelta(days=i), 0) for i in range((end - start).days + 1)
            )
            latest = sheets.get(start)
            if latest is not None and latest.state != "open":
                lines = [timesheets.as_line(r) for r in timesheets.stored(db, latest.id)]
            else:
                lines = timesheets.counted(db, person, start, end)
            if expected == 0 and not lines:
                continue
            leave = sum(line.minutes for line in lines if line.leave_type is not None)
            worked = sum(line.minutes for line in lines if line.leave_type is None)
            submitted = latest is not None and latest.state in ("submitted", "approved")
            out.append(
                PeriodStatus(
                    person_id=person.id,
                    person=person.display_name,
                    user_id=person.user_id,
                    period_start=start,
                    period_end=end,
                    state=latest.state if latest is not None else None,
                    timesheet_id=latest.id if latest is not None else None,
                    expected_minutes=expected,
                    leave_minutes=leave,
                    worked_minutes=worked,
                    short_minutes=max(0, expected - leave - worked),
                    missing=expected > 0
                    and not submitted
                    and end + timedelta(days=grace_days) < local_today,
                )
            )
    return out


def unallocated(
    db: Session, person_ids: Sequence[int], since: date, until: date
) -> list[Unallocated]:
    """Entries whose category needs a work item but that have none."""
    if not person_ids:
        return []
    rows = db.execute(
        select(TimeRecord, Person.display_name, WorkCategory.key)
        .join(Person, Person.id == TimeRecord.person_id)
        .join(WorkCategory, WorkCategory.id == TimeRecord.category_id)
        .where(
            TimeRecord.person_id.in_(person_ids),
            TimeRecord.removed_at.is_(None),
            TimeRecord.target_kind.is_(None),
            WorkCategory.needs_work_item.is_(True),
            TimeRecord.work_date.between(since, until),
        )
        .order_by(TimeRecord.work_date, TimeRecord.id)
    ).all()
    return [
        Unallocated(r.id, r.person_id, name, r.work_date, r.minutes, key) for r, name, key in rows
    ]


def unattributed(db: Session, since: date) -> list[Unattributed]:
    """GitLab time logs since ``since`` under usernames no person is linked to."""
    linked = (
        select(PersonIdentity.id)
        .where(
            PersonIdentity.instance_id == TimeEntry.instance_id,
            func.lower(PersonIdentity.username) == func.lower(TimeEntry.username),
            PersonIdentity.ended_at.is_(None),
        )
        .exists()
    )
    rows = db.execute(
        select(
            TimeEntry.instance_id,
            func.coalesce(GitLabInstance.name, GitLabInstance.base_url),
            TimeEntry.username,
            func.count(),
            func.coalesce(func.sum(TimeEntry.seconds), 0),
            func.max(TimeEntry.spent_at),
        )
        .join(GitLabInstance, GitLabInstance.id == TimeEntry.instance_id)
        .where(
            TimeEntry.removed_at.is_(None),
            TimeEntry.username.is_not(None),
            TimeEntry.spent_at >= since,
            ~linked,
        )
        .group_by(
            TimeEntry.instance_id,
            func.coalesce(GitLabInstance.name, GitLabInstance.base_url),
            TimeEntry.username,
        )
        .order_by(func.sum(TimeEntry.seconds).desc(), TimeEntry.username)
        .limit(MAX_UNATTRIBUTED)
    ).all()
    return [
        Unattributed(
            connection_id=instance_id,
            connection=url,
            username=username or "",
            time_entries=count,
            minutes=round(int(seconds) / 60),
            last_spent_on=last.date(),
        )
        for instance_id, url, username, count, seconds, last in rows
    ]
