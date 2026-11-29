"""Finding owners and deadlines (roadmap M15.5, docs/EVIDENCE_MANAGEMENT.md).

- When a finding opens, or reopens, its deadline is that day (UTC) plus the default days for its
  severity, from the ``finding_deadlines`` setting (critical 7, high 30, medium 90, low 180).
  While the deadline is still the default, a change of severity moves it to the new severity's
  default from the same day. Changing the defaults applies to deadlines set from then on.
- A person may change the owner or the deadline with a reason: the owner, or someone with
  ``findings:manage`` (administrators everywhere, managers for the projects of their groups).
  Each change is a ``finding_assignment`` row and an audit event (``finding.assigned``); a
  deadline a person set is no longer moved by a change of severity.
- A finding is overdue when it reads as open (an excepted one whose exception ended counts) and
  its deadline has passed: the deadline is the last day to fix it.
"""

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import ColumnElement, and_, func, or_, select
from sqlalchemy.orm import Session

from baluarte import audit
from baluarte.auth.dependencies import Principal
from baluarte.auth.roles import Permission, Role
from baluarte.configuration.store import read_setting, write_setting
from baluarte.db.models import (
    MAX_ASSIGNMENT_REASON,
    AppUser,
    Finding,
    FindingAssignment,
    GitLabProject,
    PolicyException,
)
from baluarte.policy.exceptions import in_force

FINDING_DEADLINES = "finding_deadlines"
# How far ahead a person may set a deadline.
MAX_DAYS_AHEAD = 730

Days = Annotated[int, Field(ge=1, le=MAX_DAYS_AHEAD)]


class FindingDeadlines(BaseModel):
    """Days from opening to the deadline, per severity."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    critical: Days = 7
    high: Days = 30
    medium: Days = 90
    low: Days = 180

    def days(self, severity: str) -> int:
        return int(getattr(self, severity))


def load(db: Session) -> FindingDeadlines:
    """The stored defaults, or the built-in ones; a stored value that no longer validates is
    ignored."""
    stored = read_setting(db, FINDING_DEADLINES)
    if stored is None:
        return FindingDeadlines()
    try:
        return FindingDeadlines.model_validate(stored)
    except ValidationError:
        return FindingDeadlines()


def save(db: Session, value: FindingDeadlines, actor: str) -> None:
    """Store and audit the defaults. The caller commits."""
    previous = load(db)
    write_setting(db, FINDING_DEADLINES, value.model_dump(mode="json"), actor)
    audit.record(
        db,
        actor=actor,
        action="settings.finding_deadlines_updated",
        resource_type="setting",
        resource_id=FINDING_DEADLINES,
        details={"previous": previous.model_dump(mode="json"), **value.model_dump(mode="json")},
    )


def utc_day(moment: datetime) -> date:
    return moment.astimezone(UTC).date()


def default_due(opened_at: datetime, severity: str, defaults: FindingDeadlines) -> date:
    return utc_day(opened_at) + timedelta(days=defaults.days(severity))


def start(finding: Finding, opened_at: datetime, defaults: FindingDeadlines) -> None:
    """A finding opens (or reopens): a default deadline from that day. The owner is kept."""
    finding.opened_at = opened_at
    finding.due_on = default_due(opened_at, finding.severity, defaults)
    finding.due_source = "default"
    finding.overdue_notified_on = None


def severity_changed(finding: Finding, defaults: FindingDeadlines) -> None:
    """A default deadline follows the severity; one a person set stays."""
    if finding.due_source == "default" and finding.opened_at is not None:
        finding.due_on = default_due(finding.opened_at, finding.severity, defaults)


# Reading ---------------------------------------------------------------------------------------


def reads_open() -> ColumnElement[bool]:
    """SQL: the finding reads as open. Needs ``PolicyException`` outer-joined on its exception."""
    waived = and_(PolicyException.id.is_not(None), in_force())
    return or_(Finding.state == "open", and_(Finding.state == "excepted", ~waived))


def today(db: Session) -> date:
    return utc_day(db.execute(select(func.now())).scalar_one())


def overdue(day: date) -> ColumnElement[bool]:
    """SQL: open with a deadline before ``day``. Needs ``PolicyException`` as ``reads_open``."""
    return and_(reads_open(), Finding.due_on.is_not(None), Finding.due_on < day)


def is_overdue(state: str, due_on: date | None, day: date) -> bool:
    """For a finding already read: ``state`` as reported (an ended exception reads open)."""
    return state == "open" and due_on is not None and due_on < day


# Changing --------------------------------------------------------------------------------------


class AssignmentRefused(Exception):
    """The change cannot be made: ``code`` is ``forbidden`` (403), ``resolved`` or ``unchanged``
    (409), or ``invalid`` (422)."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def _managed_projects(db: Session, principal: Principal, instance_id: int) -> frozenset[int]:
    from baluarte.manager.scopes import people_scope

    scope = people_scope(db, instance_id, principal.user_id, frozenset())
    return scope.project_ids


def may_change(db: Session, principal: Principal, finding: Finding) -> bool:
    """The owner, an administrator, or a manager whose groups hold the project."""
    if principal.user_id and finding.owner_user_id == principal.user_id:
        return True
    if Permission.FINDINGS_MANAGE not in principal.permissions:
        return False
    if Role.ADMIN in principal.roles:
        return True
    instance_id = db.scalar(
        select(GitLabProject.instance_id).where(GitLabProject.id == finding.project_id)
    )
    if instance_id is None:
        return False
    return finding.project_id in _managed_projects(db, principal, instance_id)


@dataclass(frozen=True)
class Change:
    # Each is changed only when its ``set_`` flag is on; a None owner clears it.
    set_owner: bool
    owner_user_id: int | None
    set_due: bool
    due_on: date | None
    reason: str


def change(db: Session, principal: Principal, finding: Finding, wanted: Change) -> Finding:
    """Change a finding's owner, deadline or both, with a reason. Audited. The caller commits."""
    if not may_change(db, principal, finding):
        raise AssignmentRefused(
            "forbidden",
            "Only the owner, an administrator or a manager of the project's groups may change it",
        )
    if finding.state == "resolved":
        raise AssignmentRefused("resolved", "A resolved finding's owner and deadline are kept")
    reason = wanted.reason.strip()
    if not reason or len(reason) > MAX_ASSIGNMENT_REASON:
        raise AssignmentRefused(
            "invalid", f"Give a reason of 1 to {MAX_ASSIGNMENT_REASON} characters"
        )
    owner = finding.owner_user_id
    if wanted.set_owner:
        if wanted.owner_user_id is not None and db.get(AppUser, wanted.owner_user_id) is None:
            raise AssignmentRefused("invalid", "No such user")
        owner = wanted.owner_user_id
    due = finding.due_on
    if wanted.set_due:
        if wanted.due_on is None:
            raise AssignmentRefused("invalid", "A finding that is not resolved keeps a deadline")
        day = today(db)
        if wanted.due_on < day or wanted.due_on > day + timedelta(days=MAX_DAYS_AHEAD):
            raise AssignmentRefused(
                "invalid", f"Set a deadline from today to {MAX_DAYS_AHEAD} days ahead"
            )
        due = wanted.due_on
    if owner == finding.owner_user_id and due == finding.due_on:
        raise AssignmentRefused("unchanged", "Nothing would change")
    row = FindingAssignment(
        finding_id=finding.id,
        previous_owner_user_id=finding.owner_user_id,
        owner_user_id=owner,
        previous_due_on=finding.due_on,
        due_on=due,
        reason=reason,
        changed_by=principal.actor,
        changed_by_user_id=principal.user_id,
    )
    db.add(row)
    details: dict[str, Any] = {"reason": reason}
    if owner != finding.owner_user_id:
        details["owner"] = {"previous": finding.owner_user_id, "new": owner}
    if due != finding.due_on:
        details["due_on"] = {
            "previous": finding.due_on.isoformat() if finding.due_on else None,
            "new": due.isoformat() if due else None,
        }
        finding.due_source = "person"
    finding.owner_user_id = owner
    finding.due_on = due
    db.flush()
    audit.record(
        db,
        actor=principal.actor,
        action="finding.assigned",
        resource_type="finding",
        resource_id=str(finding.id),
        details=details,
    )
    return finding


def history(db: Session, finding_id: int) -> list[FindingAssignment]:
    return list(
        db.scalars(
            select(FindingAssignment)
            .where(FindingAssignment.finding_id == finding_id)
            .order_by(FindingAssignment.id.desc())
        )
    )


def names(db: Session, user_ids: set[int | None]) -> dict[int, str]:
    """Display names (else ``user <id>``) of the users named; no email addresses."""
    wanted = {user_id for user_id in user_ids if user_id is not None}
    if not wanted:
        return {}
    rows = db.execute(select(AppUser.id, AppUser.display_name).where(AppUser.id.in_(wanted)))
    return {user_id: name or f"user {user_id}" for user_id, name in rows}
