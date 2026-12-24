"""The "Fix in GitLab" list (M29.4, ADR-0032, docs/TIME_CAPTURE.md).

For people whose issue time comes from GitLab, what to change there: time missing from a period
not yet submitted, corrections an approver asked for, and items whose time no mapped finance label
classifies. Baluarte never writes the change. The person makes it in GitLab and says so (*Done in
GitLab*); the projects concerned are collected again at once, and the item is *Checking* until a
collection that read them settles it: confirmed when the change shows, reopened when it does not.
Every time collection settles what it read, so a change made without *Done* is confirmed too.

Missing time and label items are computed, never stored; only corrections and checks are.
"""

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from sqlalchemy import Engine, func, select, tuple_
from sqlalchemy.orm import Session

from baluarte import audit, people
from baluarte.db.models import (
    AppUser,
    CollectionRun,
    GitLabFixCheck,
    GitLabInstance,
    GitLabProject,
    GitLabTimeCorrection,
    Person,
    PersonIdentity,
    TimeEntry,
)
from baluarte.finance import periods
from baluarte.finance.work_items import CLASSIFIED, Maps, items
from baluarte.jobs import queue
from baluarte.people import PeopleRefused
from baluarte.policy.changes import Actor
from baluarte.timecapture import calendars, missing, records, timesheets

FixKind = Literal["missing_time", "correction", "label"]
FixState = Literal["open", "checking", "reopened"]

# Periods ended this recently, and not submitted, are checked for missing time.
MISSING_DAYS = 35
# Label items look at time in the open months, at most this far back.
LABEL_DAYS = 90
# Projects a person logged on this recently are collected again for missing time.
PROJECT_DAYS = 90
MAX_NOTE = 1000
COLLECT_TIME = "gitlab.collect_time"
# The job payload key naming the projects a check collects: {project row ID: first day}.
CHECK_PROJECTS = "check_projects"


class FixRefused(PeopleRefused):
    """A fix cannot be asked for or marked done; ``code`` says why."""


class UnknownFix(Exception):
    pass


@dataclass
class Fix:
    key: str
    kind: FixKind
    # What to change in GitLab, in a sentence.
    title: str
    state: FixState = "open"
    # The issue, merge request or epic, and its page in GitLab.
    reference: str | None = None
    url: str | None = None
    work_date: date | None = None
    period_start: date | None = None
    period_end: date | None = None
    # Missing: minutes short. Correction: what GitLab should show. Label: time on the item.
    minutes: int = 0
    # A correction: what GitLab shows now.
    shown_minutes: int | None = None
    # Missing time: the days short.
    short_days: list[date] = field(default_factory=list)
    # The labels behind a label item, and why it is flagged (a label source).
    labels: tuple[str, ...] = ()
    reason: str | None = None
    note: str | None = None
    requested_by: str | None = None
    correction_id: int | None = None
    marked_at: datetime | None = None
    settled_at: datetime | None = None
    # What a check collects again: {instance ID: {project row ID: first day}}.
    projects: dict[int, dict[int, date]] = field(default_factory=dict)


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


# --- what the person logged ----------------------------------------------------------------


def _identities(db: Session, person_id: int) -> list[tuple[int, str]]:
    return [
        (i.instance_id, i.username.lower())
        for i in db.scalars(
            select(PersonIdentity).where(
                PersonIdentity.person_id == person_id, PersonIdentity.ended_at.is_(None)
            )
        )
    ]


def _logs(db: Session, person: Person, since: date, until: date) -> list[TimeEntry]:
    """The person's GitLab time logs spent from ``since`` to ``until`` in their time zone."""
    links = _identities(db, person.id)
    if not links:
        return []
    zone = ZoneInfo(person.time_zone)
    return list(
        db.scalars(
            select(TimeEntry)
            .where(
                tuple_(TimeEntry.instance_id, func.lower(TimeEntry.username)).in_(links),
                TimeEntry.spent_at >= datetime.combine(since, time(), tzinfo=zone),
                TimeEntry.spent_at
                < datetime.combine(until + timedelta(days=1), time(), tzinfo=zone),
                TimeEntry.removed_at.is_(None),
            )
            .order_by(TimeEntry.spent_at, TimeEntry.id)
        )
    )


def _local_day(person: Person, moment: datetime) -> date:
    return moment.astimezone(ZoneInfo(person.time_zone)).date()


def _item(log: TimeEntry) -> tuple[str, int] | None:
    """The kind and iid of the issue or merge request a time log is on."""
    if log.issue_iid is not None:
        return "issue", log.issue_iid
    if log.merge_request_iid is not None:
        return "merge_request", log.merge_request_iid
    return None


def _days(since: date, until: date) -> set[date]:
    return {since + timedelta(days=i) for i in range((until - since).days + 1)}


@dataclass(frozen=True)
class _Where:
    """A project's path, connection and web address."""

    path: str
    instance_id: int
    base_url: str

    def url(self, kind: str, iid: int) -> str:
        part = "issues" if kind == "issue" else "merge_requests"
        return f"{self.base_url}/{self.path}/-/{part}/{iid}"


def _reference(place: _Where | None, kind: str, iid: int) -> str:
    sign = "#" if kind == "issue" else "!"
    return f"{place.path if place else '?'}{sign}{iid}"


def _where(db: Session, project_ids: Iterable[int]) -> dict[int, _Where]:
    wanted = set(project_ids)
    if not wanted:
        return {}
    return {
        project_id: _Where(path, instance_id, base_url.rstrip("/"))
        for project_id, path, instance_id, base_url in db.execute(
            select(
                GitLabProject.id,
                GitLabProject.path_with_namespace,
                GitLabProject.instance_id,
                GitLabInstance.base_url,
            )
            .join(GitLabInstance, GitLabInstance.id == GitLabProject.instance_id)
            .where(GitLabProject.id.in_(wanted))
        )
    }


def _provider_days(db: Session, person: Person, since: date, until: date) -> set[date]:
    history = people.sources(db, [person.id])[person.id]
    return {day for day in _days(since, until) if people.source_on(history, day) == "provider"}


# --- the list --------------------------------------------------------------------------------


def _missing(db: Session, person: Person, today: date) -> list[Fix]:
    since = today - timedelta(days=MISSING_DAYS)
    provider = _provider_days(db, person, since, today)
    if not provider:
        return []
    short = [
        status
        for status in missing.statuses(db, [person.id], since, today, grace_days=0)
        if status.short_minutes > 0
        and status.state not in ("submitted", "approved")
        and _days(status.period_start, status.period_end) & provider
    ]
    if not short:
        return []
    projects = _logged_projects(db, person, today)
    return [
        Fix(
            key=f"missing:{status.period_start.isoformat()}",
            kind="missing_time",
            title=f"Log the time missing from {status.period_start.isoformat()} to "
            f"{status.period_end.isoformat()} in GitLab",
            period_start=status.period_start,
            period_end=status.period_end,
            minutes=status.short_minutes,
            short_days=_short_days(db, person, status.period_start, status.period_end),
            projects={
                instance_id: dict.fromkeys(ids, status.period_start)
                for instance_id, ids in projects.items()
            },
        )
        for status in short
    ]


def _short_days(db: Session, person: Person, start: date, end: date) -> list[date]:
    """The days where less was recorded than the schedule expects."""
    expected = {d.day: d.expected_minutes for d in calendars.expected(db, person.id, start, end)}
    done: dict[date, int] = defaultdict(int)
    for line in timesheets.counted(db, person, start, end):
        done[line.work_date] += line.minutes
    return sorted(day for day, minutes in expected.items() if minutes > done[day])


def _logged_projects(db: Session, person: Person, today: date) -> dict[int, list[int]]:
    """Projects the person logged time on recently, by connection."""
    found: dict[int, set[int]] = defaultdict(set)
    for log in _logs(db, person, today - timedelta(days=PROJECT_DAYS), today):
        found[log.instance_id].add(log.project_id)
    return {instance_id: sorted(ids) for instance_id, ids in found.items()}


def _shown(db: Session, person: Person, rows: Sequence[GitLabTimeCorrection]) -> dict[int, int]:
    """What GitLab shows, as last collected, for each correction: the person's minutes on its
    item that day."""
    if not rows:
        return {}
    logs = _logs(db, person, min(r.work_date for r in rows), max(r.work_date for r in rows))
    totals: dict[tuple[int, str, int, date], int] = defaultdict(int)
    for log in logs:
        item = _item(log)
        if item is not None:
            totals[(log.project_id, *item, _local_day(person, log.spent_at))] += log.seconds
    return {
        r.id: round(totals[(r.project_id, r.item_kind, r.item_iid, r.work_date)] / 60) for r in rows
    }


def open_corrections(db: Session, person_id: int) -> list[GitLabTimeCorrection]:
    return list(
        db.scalars(
            select(GitLabTimeCorrection)
            .where(
                GitLabTimeCorrection.person_id == person_id,
                GitLabTimeCorrection.withdrawn_at.is_(None),
                GitLabTimeCorrection.confirmed_at.is_(None),
            )
            .order_by(GitLabTimeCorrection.work_date, GitLabTimeCorrection.id)
        )
    )


def _corrections(db: Session, person: Person) -> list[Fix]:
    rows = open_corrections(db, person.id)
    if not rows:
        return []
    shown = _shown(db, person, rows)
    where = _where(db, (r.project_id for r in rows))
    names = dict(
        db.execute(
            select(AppUser.id, AppUser.display_name).where(
                AppUser.id.in_({r.requested_by_user_id for r in rows if r.requested_by_user_id})
            )
        ).all()
    )
    out = []
    for row in rows:
        place = where.get(row.project_id)
        reference = _reference(place, row.item_kind, row.item_iid)
        on = f"{reference} on {row.work_date.isoformat()}"
        out.append(
            Fix(
                key=f"correction:{row.id}",
                kind="correction",
                title=(
                    f"Remove your time on {on}"
                    if row.minutes == 0
                    else f"Make your time on {on} {_hours(row.minutes)}"
                ),
                reference=reference,
                url=place.url(row.item_kind, row.item_iid) if place else None,
                work_date=row.work_date,
                minutes=row.minutes,
                shown_minutes=shown.get(row.id, 0),
                note=row.note,
                requested_by=names.get(row.requested_by_user_id or 0),
                correction_id=row.id,
                projects=(
                    {place.instance_id: {row.project_id: row.work_date}}
                    if place is not None
                    else {}
                ),
            )
        )
    return out


def _hours(minutes: int) -> str:
    whole, rest = divmod(minutes, 60)
    if not rest:
        return f"{whole} h"
    return f"{whole} h {rest} min" if whole else f"{rest} min"


@dataclass(frozen=True)
class _Logged:
    """A time log as work_items.items takes a line."""

    id: int
    reference: str
    time_entry_id: int
    record_id: None = None


LABEL_REASONS = {
    "conflict": "its labels mean different things",
    "epic_conflict": "its epic's labels mean different things",
    "epic_unclassified": "neither it nor its epic has a finance label",
    "epic_unknown": "it has no finance label and its epic cannot be read",
    "no_epic": "it has no finance label and no epic",
}


def _label_title(source: str, reference: str) -> str:
    if source == "conflict":
        return f"Leave {reference} one finance label"
    if source == "epic_conflict":
        return f"Leave the epic of {reference} one finance label"
    return f"Give {reference} a finance label, or its epic"


def _labels(db: Session, person: Person, today: date) -> list[Fix]:
    in_force = Maps(db).on(today)
    if in_force is None:
        return []
    latest = periods.latest(db)
    since = today - timedelta(days=LABEL_DAYS)
    if latest is not None:
        since = max(since, periods.next_month(latest.month))
    provider = _provider_days(db, person, since, today)
    logs = [
        log
        for log in _logs(db, person, since, today)
        if _local_day(person, log.spent_at) in provider
    ]
    if not logs:
        return []
    where = _where(db, (log.project_id for log in logs))
    lines = []
    logged: dict[int, tuple[TimeEntry, str, int]] = {}
    for log in logs:
        on = _item(log)
        if on is None:
            continue
        kind, iid = on
        lines.append(_Logged(log.id, _reference(where.get(log.project_id), kind, iid), log.id))
        logged[log.id] = (log, kind, iid)
    found = items(db, lines)
    out: dict[str, Fix] = {}
    for line in lines:
        item = found.get(line.id)
        if item is None:
            continue
        result = item.resolve(in_force.entries)
        if result.source in CLASSIFIED or result.source not in LABEL_REASONS:
            continue
        log, kind, iid = logged[line.id]
        day = _local_day(person, log.spent_at)
        place = where.get(log.project_id)
        fix = out.get(item.reference)
        if fix is None:
            fix = out[item.reference] = Fix(
                key=f"label:{log.project_id}:{kind}:{iid}",
                kind="label",
                title=_label_title(result.source, item.reference),
                reference=item.reference,
                url=place.url(kind, iid) if place is not None else None,
                labels=result.labels,
                reason=result.source,
                work_date=day,
            )
        fix.minutes += round(log.seconds / 60)
        if fix.work_date is None or day < fix.work_date:
            fix.work_date = day
        if place is not None:
            firsts = fix.projects.setdefault(place.instance_id, {})
            firsts[log.project_id] = min(day, firsts.get(log.project_id, day))
    return sorted(out.values(), key=lambda f: (-f.minutes, f.key))


def _checks(db: Session, person_id: int) -> dict[str, list[GitLabFixCheck]]:
    out: dict[str, list[GitLabFixCheck]] = defaultdict(list)
    for row in db.scalars(
        select(GitLabFixCheck)
        .where(GitLabFixCheck.person_id == person_id)
        .order_by(GitLabFixCheck.marked_at, GitLabFixCheck.id)
    ):
        out[row.fix_key].append(row)
    return out


def fixes(db: Session, person: Person, today: date | None = None) -> list[Fix]:
    """The person's "Fix in GitLab" list: corrections first, then missing time, then labels."""
    day = today or people.today_in(person.time_zone)
    found = _corrections(db, person) + _missing(db, person, day) + _labels(db, person, day)
    checks = _checks(db, person.id)
    for fix in found:
        rows = checks.get(fix.key, [])
        pending = [r for r in rows if r.outcome is None]
        if pending:
            fix.state = "checking"
            fix.marked_at = max(r.marked_at for r in pending)
        elif rows and rows[-1].outcome == "reopened":
            fix.state = "reopened"
            fix.marked_at = rows[-1].marked_at
            fix.settled_at = rows[-1].settled_at
    return found


# --- corrections ---------------------------------------------------------------------------


def request_correction(
    db: Session,
    person: Person,
    reference: str,
    work_date: date,
    minutes: int,
    note: str,
    by: Actor,
    connection_id: int | None = None,
) -> GitLabTimeCorrection:
    """An approver asks GitLab to show ``minutes`` for the person on an issue or merge request
    on ``work_date``. The caller commits."""
    text = (note or "").strip()
    if not text or len(text) > MAX_NOTE:
        raise FixRefused("note", f"Say why, in up to {MAX_NOTE} characters", invalid=True)
    if not 0 <= minutes <= records.MAX_DAY_MINUTES:
        raise FixRefused("minutes", "Ask for between 0 minutes and 24 hours", invalid=True)
    if work_date > people.today_in(person.time_zone):
        raise FixRefused("future", "Time can be corrected up to today", invalid=True)
    target = records.resolve(db, reference, connection_id)
    if (
        target.kind not in ("issue", "merge_request")
        or target.project_id is None
        or target.iid is None
    ):
        raise FixRefused(
            "not_an_item", "Name the issue or merge request the time is on", invalid=True
        )
    history = people.sources(db, [person.id])[person.id]
    if people.source_on(history, work_date) != "provider":
        raise FixRefused(
            "not_provider",
            f"{person.display_name}'s issue time on {work_date.isoformat()} is recorded in "
            "Baluarte; change it there",
        )
    row = GitLabTimeCorrection(
        person_id=person.id,
        project_id=target.project_id,
        item_kind=target.kind,
        item_iid=target.iid,
        work_date=work_date,
        minutes=minutes,
        note=text,
        requested_by_user_id=by.user_id,
    )
    db.add(row)
    db.flush()
    _record(
        db,
        by,
        "gitlab_fix.correction_requested",
        "gitlab_time_correction",
        row.id,
        person_id=person.id,
        work_date=work_date.isoformat(),
        minutes=minutes,
    )
    return row


def withdraw_correction(
    db: Session, person: Person, correction_id: int, by: Actor
) -> GitLabTimeCorrection:
    row = db.get(GitLabTimeCorrection, correction_id, with_for_update=True)
    if row is None or row.person_id != person.id:
        raise UnknownFix
    if row.withdrawn_at is not None or row.confirmed_at is not None:
        raise FixRefused("settled", "This correction is already withdrawn or confirmed")
    row.withdrawn_at = datetime.now(UTC)
    row.withdrawn_by_user_id = by.user_id
    db.flush()
    _record(
        db,
        by,
        "gitlab_fix.correction_withdrawn",
        "gitlab_time_correction",
        row.id,
        person_id=person.id,
    )
    return row


# --- done and checking ---------------------------------------------------------------------


def _payload(db: Session, instance_id: int) -> dict[str, object]:
    """The connection part of a job payload; the primary connection's jobs carry none."""
    from baluarte.connections import payload_for
    from baluarte.workspaces import configured_settings

    instance = db.get(GitLabInstance, instance_id)
    primary = configured_settings()
    if instance is None or (primary is not None and instance.base_url == primary.url):
        return {}
    return payload_for(instance.id) or {}


def mark_done(db: Session, person: Person, key: str, by: Actor) -> list[GitLabFixCheck]:
    """The person says an item is done in GitLab: collect its projects again. The caller
    commits."""
    fix = next((f for f in fixes(db, person) if f.key == key), None)
    if fix is None:
        raise UnknownFix
    if fix.state == "checking":
        raise FixRefused("checking", "This is already being checked")
    if not fix.projects:
        raise FixRefused(
            "nothing_to_collect",
            "No GitLab project to collect again for this; it is checked at the next collection",
        )
    made = []
    for instance_id, projects in sorted(fix.projects.items()):
        check = GitLabFixCheck(
            person_id=person.id,
            fix_key=key,
            instance_id=instance_id,
            project_ids=sorted(projects),
            read_from=min(projects.values()),
            marked_by_user_id=by.user_id,
        )
        db.add(check)
        db.flush()
        payload = {
            **_payload(db, instance_id),
            CHECK_PROJECTS: {str(p): d.isoformat() for p, d in sorted(projects.items())},
        }
        check.collection_job_id = queue.enqueue(
            db, COLLECT_TIME, f"{COLLECT_TIME}:check:{check.id}", payload, max_attempts=3
        )
        made.append(check)
    _record(
        db,
        by,
        "gitlab_fix.done",
        "gitlab_fix",
        key,
        person_id=person.id,
        checks=[c.id for c in made],
    )
    return made


def _covers(check: GitLabFixCheck, read: Mapping[int, datetime]) -> bool:
    """Whether a collection read every project of the check from its first day."""
    since = datetime.combine(check.read_from, time.min, UTC)
    return all(p in read and read[p] <= since for p in check.project_ids)


def settle(engine: Engine, instance_id: int, run_id: int, read: Mapping[int, datetime]) -> int:
    """Settle what a time collection of the connection read (project -> read from): confirm the
    corrections GitLab now shows, and confirm or reopen the checks marked before the run started
    that it covers. Returns how many were settled."""
    read_ids = set(read)
    if not read_ids:
        return 0
    settled = 0
    with Session(engine) as db:
        run = db.get(CollectionRun, run_id)
        if run is None:
            return 0
        now = datetime.now(UTC)
        checks = [
            c
            for c in db.scalars(
                select(GitLabFixCheck)
                .where(
                    GitLabFixCheck.instance_id == instance_id,
                    GitLabFixCheck.outcome.is_(None),
                    GitLabFixCheck.marked_at < run.started_at,
                )
                .with_for_update(skip_locked=True)
            )
            if _covers(c, read)
        ]
        corrections = list(
            db.scalars(
                select(GitLabTimeCorrection)
                .join(GitLabProject, GitLabProject.id == GitLabTimeCorrection.project_id)
                .where(
                    GitLabProject.instance_id == instance_id,
                    GitLabTimeCorrection.project_id.in_(read_ids),
                    GitLabTimeCorrection.withdrawn_at.is_(None),
                    GitLabTimeCorrection.confirmed_at.is_(None),
                )
                .with_for_update(skip_locked=True)
            )
        )
        person_ids = {c.person_id for c in checks} | {c.person_id for c in corrections}
        for person in db.scalars(select(Person).where(Person.id.in_(person_ids))):
            mine = [c for c in corrections if c.person_id == person.id]
            shown = _shown(db, person, mine)
            for row in mine:
                if shown.get(row.id) == row.minutes:
                    row.confirmed_at = now
                    row.confirmed_run_id = run_id
                    settled += 1
            pending = [c for c in checks if c.person_id == person.id]
            if not pending:
                continue
            db.flush()
            still = {f.key for f in fixes(db, person)}
            for check in pending:
                check.outcome = "reopened" if check.fix_key in still else "confirmed"
                check.settled_at = now
                check.settled_run_id = run_id
                settled += 1
        db.commit()
    return settled
