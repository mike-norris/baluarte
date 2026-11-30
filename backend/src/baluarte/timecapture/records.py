"""Native time: entries, timers and work categories (roadmap M16.3, docs/TIME_CAPTURE.md).

- A person records time on a work date in their time zone, to the minute, in a work category,
  for a work item or nothing. Leave is recorded in the ``leave`` category with a leave type.
- Issue and merge request time is refused on a day the person's issue time comes from the
  provider, so the same work is never counted twice.
- A person has at most one running timer; starting another stops the first. Stopping a timer
  writes an entry for each local day it ran. A timer left running more than a day is stopped at
  the end of its first day and its entry flagged; this happens whenever the person's timer is
  read, started or stopped, so the result does not depend on when anyone looks.
- Entries are changed while open and removed by marking them. Locking submitted and approved
  periods comes with timesheets (M16.4).

Every change is audited as ``time_record.*``, ``time_timer.*`` or ``time_calendar.category_*``.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from baluarte import audit, people
from baluarte.db.models import (
    GitLabGroup,
    GitLabProject,
    LeaveType,
    Person,
    RegisterIssue,
    TimeRecord,
    Timesheet,
    TimeTimer,
    WorkCategory,
)
from baluarte.people import PeopleRefused
from baluarte.policy.changes import Actor

MAX_DESCRIPTION = 1000
MAX_DAY_MINUTES = 1440
# Leave can be planned up to a year ahead; work only up to today.
LEAVE_AHEAD_DAYS = 366
MAX_RANGE_DAYS = 3 * 366
KEY_FORMAT = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
# GitLab references: path, path#12 (issue), path!3 (merge request), path&5 (epic).
REFERENCE = re.compile(
    r"^(?P<path>[A-Za-z0-9_.][A-Za-z0-9_./-]*?)(?:(?P<sign>[#!&])(?P<iid>\d+))?$"
)
SIGNS = {"#": "issue", "!": "merge_request", "&": "epic"}
PROVIDER_KINDS = ("issue", "merge_request")


class TimeRefused(PeopleRefused):
    """A time change cannot be made; ``code`` says why."""


class UnknownRecord(Exception):
    pass


def _record(
    db: Session, by: Actor, action: str, kind: str, ident: object, **details: object
) -> None:
    audit.record(
        db,
        actor=by.actor,
        action=action,
        resource_type=kind,
        resource_id=str(ident),
        details=details,
    )


# --- work categories ------------------------------------------------------------------------


def categories(db: Session, *, archived: bool = False) -> list[WorkCategory]:
    statement = select(WorkCategory).order_by(WorkCategory.id)
    if not archived:
        statement = statement.where(WorkCategory.archived_at.is_(None))
    return list(db.scalars(statement))


def _category_name(name: str) -> str:
    cleaned = name.strip()
    if not 1 <= len(cleaned) <= 100:
        raise TimeRefused("name", "Give the category a name of up to 100 characters", invalid=True)
    return cleaned


def create_category(
    db: Session, key: str, name: str, needs_work_item: bool, by: Actor
) -> WorkCategory:
    if not KEY_FORMAT.match(key):
        raise TimeRefused(
            "key", "A key is lower-case letters, digits and underscores, up to 40", invalid=True
        )
    if db.scalar(select(WorkCategory.id).where(WorkCategory.key == key)) is not None:
        raise TimeRefused("key_taken", "That key is already a work category")
    row = WorkCategory(
        key=key,
        name=_category_name(name),
        needs_work_item=needs_work_item,
        created_by=by.actor,
        created_by_user_id=by.user_id,
    )
    db.add(row)
    db.flush()
    _record(
        db,
        by,
        "time_calendar.category_created",
        "work_category",
        key,
        needs_work_item=needs_work_item,
    )
    return row


def update_category(
    db: Session,
    key: str,
    by: Actor,
    *,
    name: str | None,
    needs_work_item: bool | None,
    archived: bool | None,
) -> WorkCategory:
    row = db.scalar(select(WorkCategory).where(WorkCategory.key == key).with_for_update())
    if row is None:
        raise UnknownRecord
    changed: dict[str, object] = {}
    if name is not None and _category_name(name) != row.name:
        row.name = _category_name(name)
        changed["name"] = True
    if needs_work_item is not None and needs_work_item != row.needs_work_item:
        if row.is_leave and needs_work_item:
            raise TimeRefused("leave_has_no_item", "Leave is never for a work item")
        row.needs_work_item = needs_work_item
        changed["needs_work_item"] = needs_work_item
    if archived is not None and archived != (row.archived_at is not None):
        row.archived_at = datetime.now(UTC) if archived else None
        changed["archived"] = archived
    if changed:
        db.flush()
        _record(db, by, "time_calendar.category_updated", "work_category", key, **changed)
    return row


# --- work items -----------------------------------------------------------------------------


@dataclass(frozen=True)
class Target:
    kind: str | None = None
    project_id: int | None = None
    group_id: int | None = None
    iid: int | None = None


NOTHING = Target()


def resolve(db: Session, reference: str | None, connection_id: int | None = None) -> Target:
    """A GitLab reference resolved against the inventory: ``group/project`` for a project,
    ``group/project#12`` for an issue, ``!3`` for a merge request, ``group&5`` for an epic."""
    text = (reference or "").strip()
    if not text:
        return NOTHING
    match = REFERENCE.match(text)
    if match is None:
        raise TimeRefused(
            "reference",
            "Name a work item as group/project, group/project#12, group/project!3 or group&5",
            invalid=True,
        )
    path, sign, iid = match["path"].strip("/"), match["sign"], match["iid"]
    kind = SIGNS[sign] if sign else "project"
    if kind == "epic":
        statement = select(GitLabGroup.id).where(func.lower(GitLabGroup.full_path) == path.lower())
        if connection_id is not None:
            statement = statement.where(GitLabGroup.instance_id == connection_id)
        found = list(db.scalars(statement.limit(2)))
    else:
        statement = select(GitLabProject.id).where(
            func.lower(GitLabProject.path_with_namespace) == path.lower()
        )
        if connection_id is not None:
            statement = statement.where(GitLabProject.instance_id == connection_id)
        found = list(db.scalars(statement.limit(2)))
    if not found:
        raise TimeRefused(
            "unknown_item", f"No {'group' if kind == 'epic' else 'project'} {path} in the inventory"
        )
    if len(found) > 1:
        raise TimeRefused("ambiguous", f"{path} is on more than one connection; choose one")
    if kind == "epic":
        return Target("epic", group_id=found[0], iid=int(iid))
    return Target(kind, project_id=found[0], iid=int(iid) if iid else None)


@dataclass(frozen=True)
class TargetView:
    kind: str
    reference: str
    title: str | None


def describe(db: Session, rows: Sequence[TimeRecord | TimeTimer]) -> dict[int, TargetView]:
    """Each row's work item as a reference, with the issue title when the register has it,
    keyed by ``id(row)``."""
    project_ids = {r.project_id for r in rows if r.project_id is not None}
    group_ids = {r.group_id for r in rows if r.group_id is not None}
    paths = (
        dict(
            db.execute(
                select(GitLabProject.id, GitLabProject.path_with_namespace).where(
                    GitLabProject.id.in_(project_ids)
                )
            ).all()
        )
        if project_ids
        else {}
    )
    groups = (
        dict(
            db.execute(
                select(GitLabGroup.id, GitLabGroup.full_path).where(GitLabGroup.id.in_(group_ids))
            ).all()
        )
        if group_ids
        else {}
    )
    issues = {(r.project_id, r.item_iid) for r in rows if r.target_kind == "issue"}
    titles: dict[tuple[int, int], str | None] = {}
    if issues:
        for project_id, iid, title in db.execute(
            select(RegisterIssue.project_id, RegisterIssue.issue_iid, RegisterIssue.title).where(
                RegisterIssue.project_id.in_({p for p, _ in issues})
            )
        ):
            if (project_id, iid) in issues:
                titles[(project_id, iid)] = title
    out: dict[int, TargetView] = {}
    for row in rows:
        if row.target_kind is None:
            continue
        if row.target_kind == "epic":
            reference = f"{groups.get(row.group_id or 0, '?')}&{row.item_iid}"
        else:
            path = paths.get(row.project_id or 0, "?")
            sign = {"issue": "#", "merge_request": "!"}.get(row.target_kind, "")
            reference = f"{path}{sign}{row.item_iid}" if sign else path
        title = (
            titles.get((row.project_id or 0, row.item_iid or 0))
            if row.target_kind == "issue"
            else None
        )
        out[id(row)] = TargetView(row.target_kind, reference, title)
    return out


# --- checks ---------------------------------------------------------------------------------


def _category(db: Session, key: str) -> WorkCategory:
    row = db.scalar(select(WorkCategory).where(WorkCategory.key == key))
    if row is None:
        raise TimeRefused("unknown_category", "No such work category", invalid=True)
    if row.archived_at is not None:
        raise TimeRefused("archived", "That work category is archived")
    return row


def _leave(db: Session, category: WorkCategory, key: str | None) -> int | None:
    if not category.is_leave:
        if key:
            raise TimeRefused("leave_type", "Only leave has a leave type", invalid=True)
        return None
    if not key:
        raise TimeRefused("leave_type", "Choose the type of leave", invalid=True)
    row = db.scalar(select(LeaveType).where(LeaveType.key == key))
    if row is None or row.archived_at is not None:
        raise TimeRefused("leave_type", "No such leave type", invalid=True)
    return row.id


def _check_target(
    db: Session, person: Person, category: WorkCategory, target: Target, day: date
) -> None:
    if category.is_leave and target.kind is not None:
        raise TimeRefused("leave_has_no_item", "Leave is never for a work item", invalid=True)
    if category.needs_work_item and target.kind is None:
        raise TimeRefused("needs_work_item", f"{category.name} needs a work item", invalid=True)
    if target.kind in PROVIDER_KINDS:
        history = people.sources(db, [person.id])[person.id]
        if people.source_on(history, day) == "provider":
            raise TimeRefused(
                "provider_source",
                f"Issue time on {day.isoformat()} comes from time logged in GitLab; log it there",
            )


def _check_day(category: WorkCategory, person: Person, day: date) -> None:
    today = people.today_in(person.time_zone)
    limit = today + timedelta(days=LEAVE_AHEAD_DAYS) if category.is_leave else today
    if day > limit:
        raise TimeRefused(
            "future",
            "Leave can be planned up to a year ahead"
            if category.is_leave
            else "Work can be recorded up to today",
            invalid=True,
        )


def _check_total(db: Session, person: Person, day: date, minutes: int, without: int | None) -> None:
    statement = select(func.coalesce(func.sum(TimeRecord.minutes), 0)).where(
        TimeRecord.person_id == person.id,
        TimeRecord.work_date == day,
        TimeRecord.removed_at.is_(None),
    )
    if without is not None:
        statement = statement.where(TimeRecord.id != without)
    if int(db.scalar(statement) or 0) + minutes > MAX_DAY_MINUTES:
        raise TimeRefused("day_full", f"More than 24 hours on {day.isoformat()}", invalid=True)


def _description(value: str | None) -> str | None:
    cleaned = (value or "").strip() or None
    if cleaned is not None and len(cleaned) > MAX_DESCRIPTION:
        raise TimeRefused(
            "description", f"Keep the description to {MAX_DESCRIPTION} characters", invalid=True
        )
    return cleaned


# --- locked periods -------------------------------------------------------------------------


def locked(db: Session, person_id: int, day: date) -> Timesheet | None:
    """The submitted or approved timesheet that fixes ``day`` for the person, if any: the latest
    version of the timesheet for the period holding it. A correction reopens the period."""
    latest = db.scalar(
        select(Timesheet)
        .where(
            Timesheet.person_id == person_id,
            Timesheet.period_start <= day,
            Timesheet.period_end >= day,
        )
        .order_by(Timesheet.version.desc())
        .limit(1)
    )
    if latest is not None and latest.state in ("submitted", "approved"):
        return latest
    return None


def _check_open(db: Session, person_id: int, day: date) -> None:
    sheet = locked(db, person_id, day)
    if sheet is not None:
        raise TimeRefused(
            "period_locked",
            f"The timesheet for {sheet.period_start.isoformat()} to {sheet.period_end.isoformat()} "
            f"is {sheet.state}; "
            + (
                "open a correction to change it"
                if sheet.state == "approved"
                else "wait for its decision"
            ),
        )


# --- entries --------------------------------------------------------------------------------


def records(db: Session, person_id: int, start: date, end: date) -> list[TimeRecord]:
    if end < start:
        raise TimeRefused("range", "The range ends before it starts", invalid=True)
    if (end - start).days > MAX_RANGE_DAYS:
        raise TimeRefused("range", "A range is at most three years", invalid=True)
    return list(
        db.scalars(
            select(TimeRecord)
            .where(
                TimeRecord.person_id == person_id,
                TimeRecord.work_date.between(start, end),
                TimeRecord.removed_at.is_(None),
            )
            .order_by(TimeRecord.work_date, TimeRecord.id)
        )
    )


@dataclass(frozen=True)
class Entry:
    work_date: date
    minutes: int
    category: str
    leave_type: str | None = None
    reference: str | None = None
    connection_id: int | None = None
    description: str | None = None


def create(db: Session, person: Person, entry: Entry, by: Actor) -> TimeRecord:
    if not 1 <= entry.minutes <= MAX_DAY_MINUTES:
        raise TimeRefused("minutes", "Record between 1 minute and 24 hours", invalid=True)
    category = _category(db, entry.category)
    leave_type_id = _leave(db, category, entry.leave_type)
    target = resolve(db, entry.reference, entry.connection_id)
    _check_day(category, person, entry.work_date)
    _check_target(db, person, category, target, entry.work_date)
    _check_open(db, person.id, entry.work_date)
    _check_total(db, person, entry.work_date, entry.minutes, None)
    row = TimeRecord(
        person_id=person.id,
        work_date=entry.work_date,
        minutes=entry.minutes,
        category_id=category.id,
        leave_type_id=leave_type_id,
        target_kind=target.kind,
        project_id=target.project_id,
        group_id=target.group_id,
        item_iid=target.iid,
        description=_description(entry.description),
        source="manual",
        created_by=by.actor,
        created_by_user_id=by.user_id,
        updated_by=by.actor,
        updated_by_user_id=by.user_id,
    )
    db.add(row)
    db.flush()
    _record(
        db,
        by,
        "time_record.created",
        "time_record",
        row.id,
        person_id=person.id,
        work_date=entry.work_date.isoformat(),
        minutes=entry.minutes,
        category=category.key,
    )
    return row


def _owned(db: Session, person: Person, record_id: int) -> TimeRecord:
    row = db.get(TimeRecord, record_id, with_for_update=True)
    if row is None or row.person_id != person.id or row.removed_at is not None:
        raise UnknownRecord
    return row


def update(db: Session, person: Person, record_id: int, entry: Entry, by: Actor) -> TimeRecord:
    """Replace an entry's details. A timer's entry keeps its source; the rest can change."""
    row = _owned(db, person, record_id)
    if not 1 <= entry.minutes <= MAX_DAY_MINUTES:
        raise TimeRefused("minutes", "Record between 1 minute and 24 hours", invalid=True)
    category = _category(db, entry.category)
    leave_type_id = _leave(db, category, entry.leave_type)
    target = resolve(db, entry.reference, entry.connection_id)
    _check_day(category, person, entry.work_date)
    _check_target(db, person, category, target, entry.work_date)
    _check_open(db, person.id, row.work_date)
    _check_open(db, person.id, entry.work_date)
    _check_total(db, person, entry.work_date, entry.minutes, row.id)
    before = {"work_date": row.work_date.isoformat(), "minutes": row.minutes}
    row.work_date = entry.work_date
    row.minutes = entry.minutes
    row.category_id = category.id
    row.leave_type_id = leave_type_id
    row.target_kind = target.kind
    row.project_id = target.project_id
    row.group_id = target.group_id
    row.item_iid = target.iid
    row.description = _description(entry.description)
    row.updated_by = by.actor
    row.updated_by_user_id = by.user_id
    row.updated_at = datetime.now(UTC)
    db.flush()
    _record(
        db,
        by,
        "time_record.updated",
        "time_record",
        row.id,
        person_id=person.id,
        before=before,
        work_date=entry.work_date.isoformat(),
        minutes=entry.minutes,
        category=category.key,
    )
    return row


def remove(db: Session, person: Person, record_id: int, by: Actor) -> TimeRecord:
    row = _owned(db, person, record_id)
    _check_open(db, person.id, row.work_date)
    row.removed_at = datetime.now(UTC)
    row.removed_by = by.actor
    row.removed_by_user_id = by.user_id
    db.flush()
    _record(
        db,
        by,
        "time_record.removed",
        "time_record",
        row.id,
        person_id=person.id,
        work_date=row.work_date.isoformat(),
        minutes=row.minutes,
    )
    return row


# --- timers ---------------------------------------------------------------------------------


def split(started: datetime, stopped: datetime, zone: str) -> list[tuple[date, int]]:
    """Minutes per local day from ``started`` to ``stopped``, rounded to the minute; days that
    round to nothing are left out."""
    tz = ZoneInfo(zone)
    out = []
    at = started.astimezone(tz)
    end = stopped.astimezone(tz)
    while at < end:
        midnight = datetime.combine(at.date() + timedelta(days=1), time(), tzinfo=tz)
        until = min(midnight, end)
        minutes = round((until - at).total_seconds() / 60)
        if minutes > 0:
            out.append((at.date(), min(minutes, MAX_DAY_MINUTES)))
        at = until
    return out


def end_of_first_day(started: datetime, zone: str) -> datetime:
    tz = ZoneInfo(zone)
    local = started.astimezone(tz)
    return datetime.combine(local.date() + timedelta(days=1), time(), tzinfo=tz)


def running(db: Session, person_id: int, *, lock: bool = False) -> TimeTimer | None:
    statement = select(TimeTimer).where(
        TimeTimer.person_id == person_id, TimeTimer.stopped_at.is_(None)
    )
    if lock:
        statement = statement.with_for_update()
    return db.scalar(statement)


def _stop(
    db: Session,
    person: Person,
    timer: TimeTimer,
    at: datetime,
    reason: str,
    by: Actor,
) -> list[TimeRecord]:
    flagged = reason == "expired"
    written: list[TimeRecord] = []
    # Days whose timesheet is submitted or approved: refused when the person stops the timer,
    # left out (and audited) when it is replaced or expires.
    dropped: list[str] = []
    if reason != "discarded":
        for day, minutes in split(timer.started_at, at, person.time_zone):
            if locked(db, person.id, day) is not None:
                if reason == "stopped":
                    _check_open(db, person.id, day)
                dropped.append(day.isoformat())
                continue
            row = TimeRecord(
                person_id=person.id,
                work_date=day,
                minutes=minutes,
                category_id=timer.category_id,
                target_kind=timer.target_kind,
                project_id=timer.project_id,
                group_id=timer.group_id,
                item_iid=timer.item_iid,
                description=timer.description,
                source="timer",
                timer_id=timer.id,
                flagged=flagged,
                created_by=by.actor,
                created_by_user_id=by.user_id,
                updated_by=by.actor,
                updated_by_user_id=by.user_id,
            )
            db.add(row)
            written.append(row)
    timer.stopped_at = at
    timer.stop_reason = reason
    timer.stopped_by_user_id = by.user_id
    db.flush()
    _record(
        db,
        by,
        f"time_timer.{reason}",
        "time_timer",
        timer.id,
        person_id=person.id,
        records=[r.id for r in written],
        minutes=sum(r.minutes for r in written),
        dropped_days=dropped,
    )
    return written


def expire(db: Session, person: Person, by: Actor, now: datetime | None = None) -> TimeTimer | None:
    """Stop the person's timer at the end of its first day if it has run more than a day.
    Returns the expired timer, if any. The caller commits."""
    timer = running(db, person.id, lock=True)
    current = now or datetime.now(UTC)
    if timer is None or current - timer.started_at <= timedelta(days=1):
        return None
    _stop(db, person, timer, end_of_first_day(timer.started_at, person.time_zone), "expired", by)
    return timer


def start(
    db: Session,
    person: Person,
    category_key: str,
    reference: str | None,
    connection_id: int | None,
    description: str | None,
    by: Actor,
    now: datetime | None = None,
) -> tuple[TimeTimer, list[TimeRecord]]:
    """Start a timer, stopping the running one (its entries are returned). The caller commits."""
    current = now or datetime.now(UTC)
    category = _category(db, category_key)
    if category.is_leave:
        raise TimeRefused("leave_timer", "Leave is recorded as an entry, not timed", invalid=True)
    target = resolve(db, reference, connection_id)
    _check_target(db, person, category, target, people.today_in(person.time_zone))
    text = _description(description)
    expire(db, person, by, current)
    replaced: list[TimeRecord] = []
    previous = running(db, person.id, lock=True)
    if previous is not None:
        replaced = _stop(db, person, previous, current, "replaced", by)
    timer = TimeTimer(
        person_id=person.id,
        started_at=current,
        category_id=category.id,
        target_kind=target.kind,
        project_id=target.project_id,
        group_id=target.group_id,
        item_iid=target.iid,
        description=text,
        started_by_user_id=by.user_id,
    )
    db.add(timer)
    db.flush()
    _record(
        db,
        by,
        "time_timer.started",
        "time_timer",
        timer.id,
        person_id=person.id,
        category=category.key,
    )
    return timer, replaced


def stop(
    db: Session, person: Person, by: Actor, *, discard: bool = False, now: datetime | None = None
) -> list[TimeRecord]:
    """Stop the running timer and write its entries (none when discarded). The caller commits."""
    current = now or datetime.now(UTC)
    timer = running(db, person.id, lock=True)
    if timer is None:
        raise TimeRefused("no_timer", "No timer is running")
    if current - timer.started_at > timedelta(days=1):
        # Left running more than a day: stopped at the end of its first day, flagged.
        at = end_of_first_day(timer.started_at, person.time_zone)
        return _stop(db, person, timer, at, "discarded" if discard else "expired", by)
    return _stop(db, person, timer, current, "discarded" if discard else "stopped", by)
