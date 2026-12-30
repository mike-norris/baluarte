"""Compensating controls (M32.3, ADR-0035, docs/OWN_CONTROLS.md).

Where a provider plan cannot report a setting, its rule's result is ``unsupported``. An own
control linked to the rule as its compensating control turns those results into ``compensated``
while the control is met (or recorded as met elsewhere), is not retired and has no overdue
review; otherwise they stay unknown. One open link per rule; a link is ended, never changed.
"""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from baluarte import audit
from baluarte.controls.own import in_force
from baluarte.db.models import CompensatingControl, OwnControl
from baluarte.policy.changes import Actor
from baluarte.policy.loader import parse_policy
from baluarte.policy.store import latest_version


class Refused(Exception):
    """The link cannot be made or ended; the message says why."""


def _details(row: CompensatingControl, key: str) -> dict[str, object]:
    return {
        "policy_name": row.policy_name,
        "rule_id": row.rule_id,
        "own_control_id": row.own_control_id,
        "own_control_key": key,
        "justification": row.justification,
    }


def link(
    db: Session,
    control_id: int,
    policy_name: str,
    rule_id: str,
    justification: str,
    by: Actor,
) -> CompensatingControl:
    """Link the control to the rule. The caller commits. Raises LookupError or Refused."""
    owned = db.get(OwnControl, control_id)
    if owned is None:
        raise LookupError(control_id)
    version = in_force(db, control_id)
    if version is None or version.retired:
        raise Refused("A retired control cannot compensate for a rule.")
    policy = latest_version(db, policy_name)
    if policy is None:
        raise Refused("No baseline has this name.")
    rules = parse_policy(policy.source_yaml).document.spec.rules
    if all(rule.id != rule_id for rule in rules):
        raise Refused("The baseline's latest version has no rule with this ID.")
    db.execute(
        select(func.pg_advisory_xact_lock(func.hashtext(f"compensating:{policy_name}:{rule_id}")))
    )
    taken = db.scalar(
        select(CompensatingControl.id).where(
            CompensatingControl.policy_name == policy_name,
            CompensatingControl.rule_id == rule_id,
            CompensatingControl.ended_at.is_(None),
        )
    )
    if taken is not None:
        raise Refused("The rule already has a compensating control; end that link first.")
    row = CompensatingControl(
        policy_name=policy_name,
        rule_id=rule_id,
        own_control_id=control_id,
        justification=justification.strip(),
        created_by=by.actor,
        created_by_user_id=by.user_id,
    )
    db.add(row)
    db.flush()
    audit.record(
        db,
        actor=by.actor,
        action="compensating_control.linked",
        resource_type="compensating_control",
        resource_id=str(row.id),
        details=_details(row, owned.key),
    )
    return row


def end(db: Session, link_id: int, by: Actor) -> CompensatingControl:
    """End a link; the rule's unsupported results are unknown again. The caller commits.

    Raises LookupError or Refused."""
    row = db.get(CompensatingControl, link_id, with_for_update=True)
    if row is None:
        raise LookupError(link_id)
    if row.ended_at is not None:
        raise Refused("The link has already ended.")
    row.ended_at = func.now()
    row.ended_by = by.actor
    row.ended_by_user_id = by.user_id
    db.flush()
    db.refresh(row)
    audit.record(
        db,
        actor=by.actor,
        action="compensating_control.ended",
        resource_type="compensating_control",
        resource_id=str(row.id),
        details=_details(row, db.get_one(OwnControl, row.own_control_id).key),
    )
    return row


def for_control(db: Session, control_id: int) -> list[CompensatingControl]:
    """The control's links, open ones first, newest first."""
    return list(
        db.scalars(
            select(CompensatingControl)
            .where(CompensatingControl.own_control_id == control_id)
            .order_by(
                CompensatingControl.ended_at.is_not(None),
                CompensatingControl.created_at.desc(),
                CompensatingControl.id.desc(),
            )
        )
    )
