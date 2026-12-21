"""Timesheets (docs/TIME_CAPTURE.md#timesheets-m164).

Submitted lines are fixed with a digest. Only approvers, managers and administrators decide
their own timesheet, recorded as ``self``. Rejected and corrected versions are kept, never
overwritten. A GitLab log that changes or disappears after approval is listed as a difference
to correct, never applied. Every step is audited as ``timesheet.*``.
"""

import hashlib
import json
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from sqlalchemy import func, select, tuple_
from sqlalchemy.orm import Session

from baluarte import audit, people
from baluarte.db.models import (
    GitLabProject,
    LeaveType,
    Person,
    PersonIdentity,
    TimeEntry,
    TimeRecord,
    Timesheet,
    TimesheetDecision,
    TimesheetLine,
    WorkCategory,
)
from baluarte.people import PeopleRefused
from baluarte.policy.changes import Actor
from baluarte.timecapture import calendars, records
from baluarte.timetracking import settings as time_settings

MAX_REASON = 2000
ActingAs = Literal["primary", "backup", "administrator", "self"]


class TimesheetRefused(PeopleRefused):
    """A timesheet step cannot be taken; ``code`` says why."""


class UnknownTimesheet(Exception):
    pass


class NotYourDecision(Exception):
    """The caller may not decide this timesheet."""


def _reason(value: str | None, required: bool, what: str) -> str | None:
    cleaned = (value or "").strip() or None
    if cleaned is None and required:
        raise TimesheetRefused("reason", f"Give a reason for the {what}", invalid=True)
    if cleaned is not None and len(cleaned) > MAX_REASON:
        raise TimesheetRefused(
            "reason", f"Keep the reason to {MAX_REASON} characters", invalid=True
        )
    return cleaned


def _sha(value: object) -> str:
    text = json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(text.encode()).hexdigest()


def round_minutes(minutes: int, unit: int) -> int:
    """To the nearest ``unit``, halves up; recorded time never rounds to nothing."""
    if unit <= 0 or minutes == 0:
        return minutes
    sign = -1 if minutes < 0 else 1
    whole, rest = divmod(abs(minutes), unit)
    rounded = unit * (whole + (1 if rest * 2 >= unit else 0))
    return sign * max(rounded, unit)


# --- counted lines --------------------------------------------------------------------------


@dataclass(frozen=True)
class Line:
    kind: Literal["native", "imported"]
    source_id: int
    work_date: date
    minutes: int
    category: str | None
    leave_type: str | None
    target_kind: str | None
    reference: str | None
    description: str | None
    timelog_id: str | None
    summary_sha256: str | None

    @property
    def key(self) -> tuple[str, int]:
        return (self.kind, self.source_id)

    def content(self) -> dict[str, object]:
        return asdict(self)

    def digest(self, rounded: int) -> str:
        return _sha({**self.content(), "rounded_minutes": rounded})


def _imported(db: Session, person: Person, start: date, end: date) -> list[Line]:
    links = [
        (i.instance_id, i.username.lower())
        for i in db.scalars(
            select(PersonIdentity).where(
                PersonIdentity.person_id == person.id, PersonIdentity.ended_at.is_(None)
            )
        )
    ]
    if not links:
        return []
    zone = ZoneInfo(person.time_zone)
    since = datetime.combine(start, time(), tzinfo=zone)
    until = datetime.combine(end + timedelta(days=1), time(), tzinfo=zone)
    rows = list(
        db.scalars(
            select(TimeEntry)
            .where(
                tuple_(TimeEntry.instance_id, func.lower(TimeEntry.username)).in_(links),
                TimeEntry.spent_at >= since,
                TimeEntry.spent_at < until,
                TimeEntry.removed_at.is_(None),
            )
            .order_by(TimeEntry.spent_at, TimeEntry.id)
        )
    )
    paths = dict(
        db.execute(
            select(GitLabProject.id, GitLabProject.path_with_namespace).where(
                GitLabProject.id.in_({r.project_id for r in rows})
            )
        ).all()
    )
    history = people.sources(db, [person.id])[person.id]
    out = []
    for row in rows:
        day = row.spent_at.astimezone(zone).date()
        if people.source_on(history, day) != "provider":
            continue
        path = paths.get(row.project_id, "?")
        if row.issue_iid is not None:
            kind, reference = "issue", f"{path}#{row.issue_iid}"
        elif row.merge_request_iid is not None:
            kind, reference = "merge_request", f"{path}!{row.merge_request_iid}"
        else:
            kind, reference = "project", path
        out.append(
            Line(
                kind="imported",
                source_id=row.id,
                work_date=day,
                minutes=round(row.seconds / 60),
                category=None,
                leave_type=None,
                target_kind=kind,
                reference=reference,
                description=None,
                timelog_id=row.timelog_id,
                summary_sha256=row.summary_sha256,
            )
        )
    return out


def counted(db: Session, person: Person, start: date, end: date) -> list[Line]:
    """Every entry that counts for the person in the period, as it stands now."""
    rows = records.records(db, person.id, start, end)
    categories = dict(db.execute(select(WorkCategory.id, WorkCategory.key)).all())
    leave = dict(db.execute(select(LeaveType.id, LeaveType.key)).all())
    targets = records.describe(db, rows)
    native = [
        Line(
            kind="native",
            source_id=r.id,
            work_date=r.work_date,
            minutes=r.minutes,
            category=categories[r.category_id],
            leave_type=leave.get(r.leave_type_id) if r.leave_type_id else None,
            target_kind=r.target_kind,
            reference=targets[id(r)].reference if id(r) in targets else None,
            description=r.description,
            timelog_id=None,
            summary_sha256=None,
        )
        for r in rows
    ]
    lines = native + _imported(db, person, start, end)
    return sorted(lines, key=lambda line: (line.work_date, line.kind, line.source_id))


def stored(db: Session, timesheet_id: int) -> list[TimesheetLine]:
    return list(
        db.scalars(
            select(TimesheetLine)
            .where(TimesheetLine.timesheet_id == timesheet_id)
            .order_by(TimesheetLine.work_date, TimesheetLine.kind, TimesheetLine.id)
        )
    )


def as_line(row: TimesheetLine) -> Line:
    return Line(
        kind="native" if row.kind == "native" else "imported",
        source_id=row.record_id if row.kind == "native" else row.time_entry_id,  # type: ignore[arg-type]
        work_date=row.work_date,
        minutes=row.minutes,
        category=row.category,
        leave_type=row.leave_type,
        target_kind=row.target_kind,
        reference=row.reference,
        description=row.description,
        timelog_id=row.timelog_id,
        summary_sha256=row.summary_sha256,
    )


@dataclass(frozen=True)
class Difference:
    change: Literal["added", "removed", "changed"]
    before: Line | None
    after: Line | None


def differences(before: Sequence[Line], after: Sequence[Line]) -> list[Difference]:
    """What changed from ``before`` to ``after``, matched by source."""
    old = {line.key: line for line in before}
    new = {line.key: line for line in after}
    out = []
    for key in sorted(old.keys() | new.keys(), key=lambda k: (k[0], k[1])):
        a, b = old.get(key), new.get(key)
        if a is None:
            out.append(Difference("added", None, b))
        elif b is None:
            out.append(Difference("removed", a, None))
        elif a.content() != b.content():
            out.append(Difference("changed", a, b))
    return sorted(
        out,
        key=lambda d: ((d.after or d.before).work_date, d.change),  # type: ignore[union-attr]
    )


# --- versions -------------------------------------------------------------------------------


def period_of(db: Session, person: Person, day: date) -> tuple[date, date]:
    """The period holding ``day``: a timesheet's own when one exists, else the setting's."""
    sheet = db.scalar(
        select(Timesheet)
        .where(
            Timesheet.person_id == person.id,
            Timesheet.period_start <= day,
            Timesheet.period_end >= day,
        )
        .limit(1)
    )
    if sheet is not None:
        return sheet.period_start, sheet.period_end
    return calendars.period_containing(calendars.period_history(db), day)


def versions(db: Session, person_id: int, start: date) -> list[Timesheet]:
    return list(
        db.scalars(
            select(Timesheet)
            .where(Timesheet.person_id == person_id, Timesheet.period_start == start)
            .order_by(Timesheet.version)
        )
    )


def decisions(db: Session, timesheet_ids: Sequence[int]) -> list[TimesheetDecision]:
    if not timesheet_ids:
        return []
    return list(
        db.scalars(
            select(TimesheetDecision)
            .where(TimesheetDecision.timesheet_id.in_(timesheet_ids))
            .order_by(TimesheetDecision.decided_at, TimesheetDecision.id)
        )
    )


def _decide(
    db: Session,
    sheet: Timesheet,
    action: str,
    by: Actor,
    *,
    acting_as: str | None = None,
    reason: str | None = None,
    changed_by_decider: bool = False,
) -> None:
    db.add(
        TimesheetDecision(
            timesheet_id=sheet.id,
            action=action,
            actor=by.actor,
            user_id=by.user_id,
            acting_as=acting_as,
            reason=reason,
            digest=sheet.digest,
            changed_by_decider=changed_by_decider,
        )
    )
    db.flush()
    audit.record(
        db,
        actor=by.actor,
        action=f"timesheet.{action}",
        resource_type="timesheet",
        resource_id=str(sheet.id),
        details={
            "person_id": sheet.person_id,
            "period_start": sheet.period_start.isoformat(),
            "period_end": sheet.period_end.isoformat(),
            "version": sheet.version,
            "digest": sheet.digest,
            "minutes": sheet.minutes,
            "acting_as": acting_as,
            "changed_by_decider": changed_by_decider,
            "corrects_id": sheet.corrects_id,
        },
    )


def _new_version(
    db: Session,
    person: Person,
    start: date,
    end: date,
    by: Actor,
    corrects: Timesheet | None = None,
    reason: str | None = None,
) -> Timesheet:
    latest = db.scalar(
        select(func.max(Timesheet.version)).where(
            Timesheet.person_id == person.id, Timesheet.period_start == start
        )
    )
    sheet = Timesheet(
        person_id=person.id,
        period_start=start,
        period_end=end,
        version=(latest or 0) + 1,
        state="open",
        corrects_id=corrects.id if corrects else None,
        correction_reason=reason if corrects else None,
        created_by=by.actor,
    )
    db.add(sheet)
    db.flush()
    return sheet


def submit(db: Session, person: Person, day: date, by: Actor) -> Timesheet:
    """Submit the person's timesheet for the period holding ``day``. The caller commits."""
    start, end = period_of(db, person, day)
    if people.today_in(person.time_zone) < end:
        raise TimesheetRefused(
            "too_early", f"This timesheet can be submitted from {end.isoformat()}, its last day"
        )
    existing = versions(db, person.id, start)
    latest = existing[-1] if existing else None
    if latest is not None and latest.state == "submitted":
        raise TimesheetRefused("already_submitted", "This timesheet is waiting for a decision")
    if latest is not None and latest.state == "approved":
        raise TimesheetRefused(
            "approved", "This timesheet is approved; open a correction to change it"
        )
    sheet = latest if latest is not None and latest.state == "open" else None
    if sheet is None:
        sheet = _new_version(db, person, start, end, by)
    sheet = db.get_one(Timesheet, sheet.id, with_for_update=True)
    unit = time_settings.load(db).timesheet_round_minutes
    lines = counted(db, person, start, end)
    digests = []
    total = 0
    for line in lines:
        rounded = round_minutes(line.minutes, unit)
        digest = line.digest(rounded)
        digests.append(digest)
        total += rounded
        db.add(
            TimesheetLine(
                timesheet_id=sheet.id,
                kind=line.kind,
                record_id=line.source_id if line.kind == "native" else None,
                time_entry_id=line.source_id if line.kind == "imported" else None,
                work_date=line.work_date,
                minutes=line.minutes,
                rounded_minutes=rounded,
                category=line.category,
                leave_type=line.leave_type,
                target_kind=line.target_kind,
                reference=line.reference,
                description=line.description,
                timelog_id=line.timelog_id,
                summary_sha256=line.summary_sha256,
                digest=digest,
            )
        )
    db.flush()
    sheet.state = "submitted"
    sheet.round_minutes = unit
    sheet.minutes = total
    sheet.digest = _sha(
        {
            "person_id": person.id,
            "period_start": start.isoformat(),
            "period_end": end.isoformat(),
            "version": sheet.version,
            "round_minutes": unit,
            "lines": digests,
        }
    )
    sheet.submitted_at = datetime.now(UTC)
    db.flush()
    _decide(db, sheet, "submitted", by)
    return sheet


def may_decide_own(db: Session, user_id: int, admin: bool, manager: bool) -> bool:
    """Administrators, managers and anyone who approves someone's time decide their own."""
    return admin or manager or bool(people.approves(db, user_id))


def acting_as(
    db: Session, sheet: Timesheet, user_id: int, admin: bool, own: bool = False
) -> ActingAs:
    """As what the user may decide the timesheet, or NotYourDecision (``own``: may_decide_own)."""
    person = db.get_one(Person, sheet.person_id)
    if person.user_id == user_id:
        if own:
            return "self"
        raise NotYourDecision
    for row in people.approvers(db, [person.id])[person.id]:
        if row.ended_at is None and row.approver_user_id == user_id:
            return "primary" if row.role == "primary" else "backup"
    if admin:
        return "administrator"
    raise NotYourDecision


def _submitted(db: Session, timesheet_id: int) -> Timesheet:
    sheet = db.get(Timesheet, timesheet_id, with_for_update=True)
    if sheet is None:
        raise UnknownTimesheet
    if sheet.state != "submitted":
        raise TimesheetRefused("not_submitted", f"This timesheet is {sheet.state}")
    return sheet


def changed_by(db: Session, person: Person, start: date, end: date) -> set[int]:
    """Users other than the person who entered, changed or removed their entries in the period."""
    rows = db.execute(
        select(
            TimeRecord.created_by_user_id,
            TimeRecord.updated_by_user_id,
            TimeRecord.removed_by_user_id,
        )
        .where(TimeRecord.person_id == person.id, TimeRecord.work_date.between(start, end))
        .distinct()
    ).all()
    return {user for row in rows for user in row if user is not None and user != person.user_id}


def approve(
    db: Session,
    timesheet_id: int,
    user_id: int,
    admin: bool,
    by: Actor,
    reason: str | None,
    own: bool = False,
) -> Timesheet:
    sheet = _submitted(db, timesheet_id)
    role = acting_as(db, sheet, user_id, admin, own)
    person = db.get_one(Person, sheet.person_id)
    edited = user_id in changed_by(db, person, sheet.period_start, sheet.period_end)
    now = datetime.now(UTC)
    if sheet.corrects_id is not None:
        old = db.get_one(Timesheet, sheet.corrects_id, with_for_update=True)
        if old.state == "approved":
            old.state = "superseded"
            old.superseded_at = now
            db.flush()
    sheet.state = "approved"
    sheet.decided_at = now
    sheet.decided_by_user_id = user_id
    sheet.decided_as = role
    sheet.decision_reason = _reason(reason, False, "approval")
    db.flush()
    _decide(
        db,
        sheet,
        "approved",
        by,
        acting_as=role,
        reason=sheet.decision_reason,
        changed_by_decider=edited,
    )
    return sheet


def reject(
    db: Session,
    timesheet_id: int,
    user_id: int,
    admin: bool,
    by: Actor,
    reason: str | None,
    own: bool = False,
) -> Timesheet:
    """Reject a submitted version, with a reason; a new open version follows it."""
    sheet = _submitted(db, timesheet_id)
    role = acting_as(db, sheet, user_id, admin, own)
    sheet.state = "rejected"
    sheet.decided_at = datetime.now(UTC)
    sheet.decided_by_user_id = user_id
    sheet.decided_as = role
    sheet.decision_reason = _reason(reason, True, "rejection")
    db.flush()
    _decide(db, sheet, "rejected", by, acting_as=role, reason=sheet.decision_reason)
    person = db.get_one(Person, sheet.person_id)
    corrects = db.get(Timesheet, sheet.corrects_id) if sheet.corrects_id else None
    return _new_version(
        db,
        person,
        sheet.period_start,
        sheet.period_end,
        by,
        corrects=corrects,
        reason=sheet.correction_reason,
    )


def correct(
    db: Session, person: Person, timesheet_id: int, reason: str | None, by: Actor
) -> Timesheet:
    """Open a correction of the person's approved timesheet. The caller commits."""
    sheet = db.get(Timesheet, timesheet_id, with_for_update=True)
    if sheet is None or sheet.person_id != person.id:
        raise UnknownTimesheet
    if sheet.state != "approved":
        raise TimesheetRefused("not_approved", "Only an approved timesheet is corrected")
    why = _reason(reason, True, "correction")
    opened = _new_version(
        db, person, sheet.period_start, sheet.period_end, by, corrects=sheet, reason=why
    )
    _decide(db, opened, "correction_opened", by, reason=why)
    return opened


def queue(db: Session, user_id: int, admin: bool, own: bool = False) -> list[Timesheet]:
    """Submitted timesheets the user may decide: their people's, or everyone's for an
    administrator, and their own if ``own``."""
    statement = select(Timesheet).where(Timesheet.state == "submitted")
    mine = db.scalar(select(Person.id).where(Person.user_id == user_id))
    if mine is not None and not own:
        statement = statement.where(Timesheet.person_id != mine)
    if not admin:
        allowed = people.approves(db, user_id)
        if own and mine is not None:
            allowed.append(mine)
        statement = statement.where(Timesheet.person_id.in_(allowed or [0]))
    return list(db.scalars(statement.order_by(Timesheet.submitted_at, Timesheet.id)))
