"""Dependencies, risks, assumptions and delivery status (roadmap M18.3, docs/PORTFOLIO.md).

- **Dependencies** between initiatives and milestones are ``blocks`` or ``relates``. A ``blocks``
  cycle is refused. A ``blocks`` dependency on work not done or cancelled whose target date has
  passed is flagged (computed when read).
- **Risks** on initiatives and milestones and **assumptions** on initiatives are changed field by
  field; each change is kept with who, when and why. Accepting a risk needs a reason.
- **Delivery status** is a manager's own report on an initiative, kept beside what the
  providers report; it is never computed into a score.

Audited as ``plan_dependency.added``/``.ended``, ``plan_risk.created``/``.changed``,
``plan_assumption.created``/``.changed`` and ``plan_status.reported``.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any, Literal

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from baluarte import audit
from baluarte.db.models import (
    PlanAssumption,
    PlanDependency,
    PlanItem,
    PlanRecordChange,
    PlanRisk,
    PlanStatus,
)
from baluarte.planning.items import PlanRefused, UnknownItem, _owner
from baluarte.policy.changes import Actor

DependencyKind = Literal["blocks", "relates"]
RiskLevel = Literal["low", "medium", "high"]
RiskState = Literal["open", "mitigated", "accepted", "closed"]
AssumptionState = Literal["open", "held", "broken"]
Status = Literal["on_track", "at_risk", "off_track"]
LINKABLE = ("initiative", "milestone")
FINISHED = ("done", "cancelled")
MAX_REASON = 2000


class UnknownRecord(Exception):
    pass


def _text(value: str | None, field: str, limit: int, *, required: bool = False) -> str | None:
    cleaned = (value or "").strip()
    if required and not cleaned:
        raise PlanRefused(field, f"Give a {field.replace('_', ' ')}", invalid=True)
    if len(cleaned) > limit:
        raise PlanRefused(
            field, f"Keep the {field.replace('_', ' ')} to {limit} characters", invalid=True
        )
    return cleaned or None


def _item(db: Session, item_id: int, levels: Sequence[str], *, lock: bool = False) -> PlanItem:
    item = db.get(PlanItem, item_id, with_for_update=lock)
    if item is None:
        raise UnknownItem
    if item.level not in levels:
        raise PlanRefused("level", f"Only for {' or '.join(levels)}s", invalid=True)
    return item


def _json(value: Any) -> Any:
    return value.isoformat() if isinstance(value, date) else value


# Dependencies ---------------------------------------------------------------------------------


def _reaches(db: Session, start: int, goal: int) -> bool:
    """Whether open ``blocks`` dependencies lead from ``start`` to ``goal``."""
    edges: dict[int, list[int]] = {}
    for source, target in db.execute(
        select(PlanDependency.item_id, PlanDependency.depends_on_id).where(
            PlanDependency.kind == "blocks", PlanDependency.ended_at.is_(None)
        )
    ).all():
        edges.setdefault(source, []).append(target)
    seen, stack = {start}, [start]
    while stack:
        for nxt in edges.get(stack.pop(), []):
            if nxt == goal:
                return True
            if nxt not in seen:
                seen.add(nxt)
                stack.append(nxt)
    return False


def add_dependency(
    db: Session,
    item_id: int,
    depends_on_id: int,
    kind: DependencyKind,
    reason: str | None,
    by: Actor,
) -> PlanDependency:
    # One writer at a time, so two dependencies added together cannot form a cycle.
    db.execute(select(func.pg_advisory_xact_lock(func.hashtext("plan_dependency"))))
    item = _item(db, item_id, LINKABLE)
    other = db.get(PlanItem, depends_on_id)
    if other is None or other.level not in LINKABLE:
        raise PlanRefused("depends_on", "Depend on an initiative or a milestone", invalid=True)
    if other.id == item.id:
        raise PlanRefused("depends_on", "An item cannot depend on itself", invalid=True)
    existing = db.scalar(
        select(PlanDependency.id).where(
            PlanDependency.item_id == item.id,
            PlanDependency.depends_on_id == other.id,
            PlanDependency.ended_at.is_(None),
        )
    )
    if existing is not None:
        raise PlanRefused("exists", "This dependency is already recorded")
    if kind == "blocks" and _reaches(db, other.id, item.id):
        raise PlanRefused(
            "cycle", f"{other.name} already depends on {item.name}; that would be a cycle"
        )
    row = PlanDependency(
        item_id=item.id,
        depends_on_id=other.id,
        kind=kind,
        reason=_text(reason, "reason", MAX_REASON),
        created_by=by.actor,
        created_by_user_id=by.user_id,
    )
    db.add(row)
    db.flush()
    audit.record(
        db,
        actor=by.actor,
        action="plan_dependency.added",
        resource_type="plan_dependency",
        resource_id=str(row.id),
        details={"item_id": item.id, "depends_on_id": other.id, "kind": kind},
    )
    return row


def end_dependency(db: Session, dependency_id: int, reason: str, by: Actor) -> PlanDependency:
    row = db.get(PlanDependency, dependency_id, with_for_update=True)
    if row is None:
        raise UnknownRecord
    if row.ended_at is not None:
        raise PlanRefused("ended", "This dependency has already been ended")
    row.end_reason = _text(reason, "reason", MAX_REASON, required=True)
    row.ended_by = by.actor
    row.ended_by_user_id = by.user_id
    row.ended_at = datetime.now(UTC)
    db.flush()
    audit.record(
        db,
        actor=by.actor,
        action="plan_dependency.ended",
        resource_type="plan_dependency",
        resource_id=str(row.id),
        details={"item_id": row.item_id, "depends_on_id": row.depends_on_id},
    )
    return row


def dependencies(db: Session, item_id: int) -> Sequence[PlanDependency]:
    """Open dependencies of the item and on it."""
    return db.scalars(
        select(PlanDependency)
        .where(
            or_(PlanDependency.item_id == item_id, PlanDependency.depends_on_id == item_id),
            PlanDependency.ended_at.is_(None),
        )
        .order_by(PlanDependency.id)
    ).all()


def late(prerequisite: PlanItem, kind: str, today: date) -> bool:
    """A ``blocks`` dependency on work still unfinished past its target date."""
    return (
        kind == "blocks"
        and prerequisite.state not in FINISHED
        and prerequisite.target_on is not None
        and prerequisite.target_on < today
    )


# Risks and assumptions ------------------------------------------------------------------------


def _record(
    db: Session,
    kind: Literal["risk", "assumption"],
    row: PlanRisk | PlanAssumption,
    wanted: dict[str, Any],
    reason: str | None,
    by: Actor,
) -> list[str]:
    changed = []
    for name, value in wanted.items():
        before = getattr(row, name)
        if before == value:
            continue
        db.add(
            PlanRecordChange(
                record_type=kind,
                record_id=row.id,
                field=name,
                before=_json(before),
                after=_json(value),
                reason=reason,
                changed_by=by.actor,
                changed_by_user_id=by.user_id,
            )
        )
        setattr(row, name, value)
        changed.append(name)
    if changed:
        row.updated_at = datetime.now(UTC)
        db.flush()
        audit.record(
            db,
            actor=by.actor,
            action=f"plan_{kind}.changed",
            resource_type=f"plan_{kind}",
            resource_id=str(row.id),
            details={"item_id": row.item_id, "fields": changed},
        )
    return changed


@dataclass(frozen=True)
class RiskChanges:
    """Fields to change; ``None`` leaves a field as it is, except where ``clear`` names it."""

    title: str | None = None
    owner_user_id: int | None = None
    likelihood: RiskLevel | None = None
    impact: RiskLevel | None = None
    mitigation: str | None = None
    state: RiskState | None = None
    state_reason: str | None = None
    review_on: date | None = None
    clear: frozenset[str] = frozenset()


def add_risk(
    db: Session,
    item_id: int,
    title: str,
    likelihood: RiskLevel,
    impact: RiskLevel,
    by: Actor,
    *,
    owner_user_id: int | None = None,
    mitigation: str | None = None,
    review_on: date | None = None,
) -> PlanRisk:
    item = _item(db, item_id, LINKABLE)
    row = PlanRisk(
        item_id=item.id,
        title=_text(title, "title", 200, required=True),
        owner_user_id=_owner(db, owner_user_id),
        likelihood=likelihood,
        impact=impact,
        mitigation=_text(mitigation, "mitigation", 10000),
        review_on=review_on,
        created_by=by.actor,
        created_by_user_id=by.user_id,
    )
    db.add(row)
    db.flush()
    audit.record(
        db,
        actor=by.actor,
        action="plan_risk.created",
        resource_type="plan_risk",
        resource_id=str(row.id),
        details={"item_id": item.id, "likelihood": likelihood, "impact": impact},
    )
    return row


def change_risk(
    db: Session, risk_id: int, changes: RiskChanges, reason: str | None, by: Actor
) -> PlanRisk:
    row = db.get(PlanRisk, risk_id, with_for_update=True)
    if row is None:
        raise UnknownRecord
    wanted: dict[str, Any] = {}
    for name in RiskChanges.__dataclass_fields__:
        if name == "clear":
            continue
        value = getattr(changes, name)
        if value is not None:
            wanted[name] = value
        elif name in changes.clear:
            if name in ("title", "likelihood", "impact", "state"):
                raise PlanRefused(name, f"The {name} cannot be cleared", invalid=True)
            wanted[name] = None
    if "title" in wanted:
        wanted["title"] = _text(wanted["title"], "title", 200, required=True)
    if "mitigation" in wanted:
        wanted["mitigation"] = _text(wanted["mitigation"], "mitigation", 10000)
    if "state_reason" in wanted:
        wanted["state_reason"] = _text(wanted["state_reason"], "state_reason", MAX_REASON)
    if "owner_user_id" in wanted:
        _owner(db, wanted["owner_user_id"])
    accepting = wanted.get("state") == "accepted" and row.state != "accepted"
    if (accepting and not wanted.get("state_reason")) or (
        wanted.get("state", row.state) == "accepted"
        and wanted.get("state_reason", row.state_reason) is None
    ):
        raise PlanRefused("state_reason", "Say why the risk is accepted", invalid=True)
    _record(db, "risk", row, wanted, _text(reason, "reason", MAX_REASON), by)
    return row


@dataclass(frozen=True)
class AssumptionChanges:
    statement: str | None = None
    owner_user_id: int | None = None
    check_by: date | None = None
    state: AssumptionState | None = None
    clear: frozenset[str] = frozenset()


def add_assumption(
    db: Session,
    item_id: int,
    statement: str,
    by: Actor,
    *,
    owner_user_id: int | None = None,
    check_by: date | None = None,
) -> PlanAssumption:
    item = _item(db, item_id, ("initiative",))
    row = PlanAssumption(
        item_id=item.id,
        statement=_text(statement, "statement", MAX_REASON, required=True),
        owner_user_id=_owner(db, owner_user_id),
        check_by=check_by,
        created_by=by.actor,
        created_by_user_id=by.user_id,
    )
    db.add(row)
    db.flush()
    audit.record(
        db,
        actor=by.actor,
        action="plan_assumption.created",
        resource_type="plan_assumption",
        resource_id=str(row.id),
        details={"item_id": item.id},
    )
    return row


def change_assumption(
    db: Session, assumption_id: int, changes: AssumptionChanges, reason: str | None, by: Actor
) -> PlanAssumption:
    row = db.get(PlanAssumption, assumption_id, with_for_update=True)
    if row is None:
        raise UnknownRecord
    wanted: dict[str, Any] = {}
    for name in AssumptionChanges.__dataclass_fields__:
        if name == "clear":
            continue
        value = getattr(changes, name)
        if value is not None:
            wanted[name] = value
        elif name in changes.clear:
            if name in ("statement", "state"):
                raise PlanRefused(name, f"The {name} cannot be cleared", invalid=True)
            wanted[name] = None
    if "statement" in wanted:
        wanted["statement"] = _text(wanted["statement"], "statement", MAX_REASON, required=True)
    if "owner_user_id" in wanted:
        _owner(db, wanted["owner_user_id"])
    _record(db, "assumption", row, wanted, _text(reason, "reason", MAX_REASON), by)
    return row


def risks(db: Session, item_id: int) -> Sequence[PlanRisk]:
    return db.scalars(
        select(PlanRisk).where(PlanRisk.item_id == item_id).order_by(PlanRisk.id)
    ).all()


def assumptions(db: Session, item_id: int) -> Sequence[PlanAssumption]:
    return db.scalars(
        select(PlanAssumption).where(PlanAssumption.item_id == item_id).order_by(PlanAssumption.id)
    ).all()


def record_history(
    db: Session, kind: Literal["risk", "assumption"], record_id: int
) -> Sequence[PlanRecordChange]:
    return db.scalars(
        select(PlanRecordChange)
        .where(PlanRecordChange.record_type == kind, PlanRecordChange.record_id == record_id)
        .order_by(PlanRecordChange.id)
    ).all()


# Delivery status ------------------------------------------------------------------------------


def report_status(
    db: Session, item_id: int, status: Status, note: str | None, by: Actor
) -> PlanStatus:
    item = _item(db, item_id, ("initiative",))
    row = PlanStatus(
        item_id=item.id,
        status=status,
        note=_text(note, "note", MAX_REASON),
        reported_by=by.actor,
        reported_by_user_id=by.user_id,
    )
    db.add(row)
    db.flush()
    audit.record(
        db,
        actor=by.actor,
        action="plan_status.reported",
        resource_type="plan_status",
        resource_id=str(row.id),
        details={"item_id": item.id, "status": status},
    )
    return row


def statuses(db: Session, item_id: int, limit: int = 20) -> Sequence[PlanStatus]:
    """The item's status reports, latest first."""
    return db.scalars(
        select(PlanStatus)
        .where(PlanStatus.item_id == item_id)
        .order_by(PlanStatus.reported_at.desc(), PlanStatus.id.desc())
        .limit(limit)
    ).all()
