"""Waiting for you (docs/FORMS_AND_ACTIONS.md, ADR-0024).

Everything waiting on the signed-in person, computed from the states each area already holds:
the decisions they may make (the review queue, kept to what they may decide) and their own tasks
(a rejected or missing timesheet, a month ready to close, a finding they own that is due soon,
something to fix in GitLab).
Nothing is stored. Each source applies the permission of the page where the item is acted on.
"""

from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from baluarte.api.v1 import evaluations as evaluations_api
from baluarte.api.v1 import reviews
from baluarte.auth.dependencies import Principal, current_principal, database
from baluarte.auth.roles import Permission
from baluarte.controls import reviews as control_reviews
from baluarte.db.models import Person, Timesheet
from baluarte.finance import periods
from baluarte.finance.locks import month_end
from baluarte.timecapture import gitlab_fixes, missing

router = APIRouter(prefix="/waiting", tags=["waiting"])

# A finding counts once its deadline is this close.
FINDING_DAYS = 7
# How far back missing and rejected timesheets are looked for.
TIMESHEET_DAYS = 35

TaskKind = Literal[
    "timesheet_rejected",
    "timesheet_missing",
    "period_close",
    "finding_due",
    "control_review",
    "gitlab_fix",
]


class Task(BaseModel):
    kind: TaskKind
    # The timesheet, finding or own control; null for a month to close.
    id: int | None
    title: str
    # When it started waiting.
    since: date
    # The last day it should be done by, where there is one.
    due_on: date | None
    overdue: bool
    # The period of a timesheet task, or the month of a close (its first day).
    period_start: date | None = None
    # Unique among the tasks of its kind, for those with no id.
    key: str | None = None


class Counts(BaseModel):
    total: int
    overdue: int


class Waiting(BaseModel):
    # Decisions the caller may make, soonest to expire first, then oldest.
    decisions: list[reviews.ReviewItem]
    # The caller's own tasks, overdue first, then by deadline.
    tasks: list[Task]
    # Decision kinds with more waiting than one page; the counts are then lower bounds.
    partial: list[reviews.ReviewKind]
    counts: Counts


def _own_person(db: Session, principal: Principal) -> Person | None:
    person = db.scalar(select(Person).where(Person.user_id == principal.user_id))
    return person if person is not None and person.active else None


def _timesheet_tasks(db: Session, person: Person, today: date) -> list[Task]:
    from baluarte.notifications.settings import load as load_notifications

    since = today - timedelta(days=TIMESHEET_DAYS)
    tasks: list[Task] = []
    latest: dict[date, Timesheet] = {}
    for row in db.scalars(
        select(Timesheet)
        .where(Timesheet.person_id == person.id, Timesheet.period_start >= since)
        .order_by(Timesheet.period_start, Timesheet.version)
    ):
        latest[row.period_start] = row
    for start, row in sorted(latest.items()):
        if row.state == "rejected":
            tasks.append(
                Task(
                    kind="timesheet_rejected",
                    id=row.id,
                    title=f"Fix and resubmit your timesheet for {_span(start, row.period_end)}",
                    since=(row.decided_at or datetime.now(UTC)).date(),
                    due_on=None,
                    overdue=False,
                    period_start=start,
                )
            )
    grace = load_notifications(db).events.timesheets_missing.grace_days
    for status in missing.statuses(db, [person.id], since, today, grace_days=grace):
        if status.missing and status.state is None:
            due = status.period_end + timedelta(days=grace)
            span = _span(status.period_start, status.period_end)
            tasks.append(
                Task(
                    kind="timesheet_missing",
                    id=None,
                    title=f"Submit your timesheet for {span}",
                    since=status.period_end + timedelta(days=1),
                    due_on=due,
                    overdue=due < today,
                    period_start=status.period_start,
                )
            )
    return tasks


def _close_task(db: Session, today: date) -> Task | None:
    latest = periods.latest(db)
    if latest is None:
        return None
    month = periods.next_month(latest.month)
    ended = month_end(month)
    if ended >= today:
        return None
    return Task(
        kind="period_close",
        id=None,
        title=f"Close {month:%B %Y}",
        since=ended + timedelta(days=1),
        due_on=None,
        overdue=False,
        period_start=month,
    )


def _finding_tasks(db: Session, principal: Principal, today: date) -> list[Task]:
    page = evaluations_api.list_findings(
        principal,
        db,
        state="open",
        outcome=None,
        severity=None,
        project=None,
        policy=None,
        rule=None,
        monitoring="included",
        after_id=None,
        limit=200,
        as_of=None,
        rule_type=None,
        tag=None,
        overdue=None,
        owner="me",
    )
    horizon = today + timedelta(days=FINDING_DAYS)
    return [
        Task(
            kind="finding_due",
            id=item.id,
            title=f"{item.rule_id} on {item.project.path}",
            since=item.first_seen_at.date(),
            due_on=item.due_on,
            overdue=item.overdue,
        )
        for item in page.items
        if item.due_on is not None and item.due_on <= horizon
    ]


def _review_tasks(db: Session, principal: Principal, today: date) -> list[Task]:
    """One task per control the caller owes a review, due by the end of its oldest open period."""
    tasks = []
    for row in control_reviews.standings(db, today, principal.user_id):
        if not row.owed:
            continue
        missed = row.standing.overdue
        oldest = missed[0] if missed else row.standing.due
        if oldest is None:
            continue
        extra = f" ({len(missed)} missed)" if len(missed) > 1 else ""
        tasks.append(
            Task(
                kind="control_review",
                id=row.control.id,
                title=f"Review {row.control.key}: {row.version.name}{extra}",
                since=oldest.period.start,
                due_on=oldest.period.end,
                overdue=bool(missed),
                period_start=oldest.period.start,
            )
        )
    return tasks


def _gitlab_fix_tasks(db: Session, person: Person, today: date) -> list[Task]:
    """One task per item on the person's "Fix in GitLab" list, except those being checked."""
    return [
        Task(
            kind="gitlab_fix",
            id=fix.correction_id,
            key=fix.key,
            title=fix.title,
            since=fix.period_start or fix.work_date or today,
            due_on=None,
            overdue=False,
            period_start=fix.period_start,
        )
        for fix in gitlab_fixes.fixes(db, person, today)
        if fix.state != "checking"
    ]


def _span(start: date, end: date) -> str:
    return f"{start:%b} {start.day} to {end:%b} {end.day}"


def collect(principal: Principal, db: Session, today: date | None = None) -> Waiting:
    day = today or date.today()
    queue = reviews.queue(principal, db, reviews.SOURCES)
    decisions = [item for item in queue.items if item.can_decide]
    tasks: list[Task] = []
    person = _own_person(db, principal)
    if person is not None:
        tasks.extend(_timesheet_tasks(db, person, day))
        tasks.extend(_gitlab_fix_tasks(db, person, day))
    if Permission.PERIODS_CLOSE in principal.permissions and principal.in_default_workspace:
        close = _close_task(db, day)
        if close is not None:
            tasks.append(close)
    if Permission.FINDINGS_READ in principal.permissions:
        tasks.extend(_finding_tasks(db, principal, day))
        tasks.extend(_review_tasks(db, principal, day))
    tasks.sort(key=lambda task: (not task.overdue, task.due_on or date.max, task.since))
    return Waiting(
        decisions=decisions,
        tasks=tasks,
        partial=queue.partial,
        counts=Counts(
            total=len(decisions) + len(tasks),
            overdue=sum(1 for task in tasks if task.overdue),
        ),
    )


@router.get(
    "",
    response_model=Waiting,
    summary="Everything waiting for you",
    description="The decisions the caller may make (the review queue's items with `can_decide`) "
    "and their own tasks: a timesheet rejected or not submitted in the last "
    f"{TIMESHEET_DAYS} days, the next month to close (finance), and open findings they own "
    f"that are due within {FINDING_DAYS} days or overdue, and own controls they are accountable "
    "for with a review due or missed. Computed on each request.",
)
def list_waiting(
    principal: Annotated[Principal, Depends(current_principal)],
    db: Annotated[Session, Depends(database)],
) -> Waiting:
    return collect(principal, db)


@router.get(
    "/counts",
    response_model=Counts,
    summary="How many things wait for you, and how many are overdue",
)
def count_waiting(
    principal: Annotated[Principal, Depends(current_principal)],
    db: Annotated[Session, Depends(database)],
) -> Counts:
    return collect(principal, db).counts
