"""Template exceptions: time-limited waivers of one template setting for one project (M14.2).

The same lifecycle as policy exceptions (``baluarte.policy.exceptions``), enforced again by a
database trigger:

- ``requested`` -> ``approved`` or ``rejected``, by a user holding ``exception:approve`` who is
  not the requester (in development mode, the requester may decide their own);
- ``requested`` or ``approved`` -> ``revoked`` by such a user, or ``expired`` once
  ``expires_at`` has passed (database clock);
- ``approved`` -> ``replaced`` when a reassessment of it is approved (M15.5b): a new request
  citing it (``reassesses_id``), decided afresh, as for policy exceptions.

An approved, unexpired exception turns ``drift`` for its project and setting into ``excepted``.
``unknown`` and ``unsupported`` are never excepted: an exception does not stand in for missing
evidence. Expiry takes effect at ``expires_at`` whether or not the row is marked yet.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Literal

from sqlalchemy import ColumnElement, and_, case, func, select, update
from sqlalchemy.orm import Session

from baluarte import audit
from baluarte.db.models import TemplateException
from baluarte.policy.exceptions import ExceptionConflict
from baluarte.settings import own_decision_refused
from baluarte.workspaces import workspace_of

SYSTEM_ACTOR = "system:template-exceptions"
MAX_JUSTIFICATION = 4000
MAX_NOTE = 2000
# An approved exception this close to its end is flagged as expiring.
EXPIRING_WITHIN = timedelta(days=14)

__all__ = ["ExceptionConflict"]


def in_force() -> ColumnElement[bool]:
    """SQL: the exception currently waives drift."""
    return and_(TemplateException.state == "approved", TemplateException.expires_at > func.now())


def open_for_project(db: Session, project_id: int) -> dict[str, TemplateException]:
    """Requested or approved, unexpired exceptions of a project, by setting. Where one is
    approved and its reassessment waits, the approved one (it is the one in force)."""
    rows = db.scalars(
        select(TemplateException)
        .where(
            TemplateException.project_id == project_id,
            TemplateException.state.in_(("requested", "approved")),
            TemplateException.expires_at > func.now(),
        )
        .order_by(TemplateException.id)
    )
    found: dict[str, TemplateException] = {}
    for row in rows:
        if found.get(row.setting) is None or row.state == "approved":
            found[row.setting] = row
    return found


def expire_due(db: Session) -> list[int]:
    """Mark exceptions past ``expires_at`` expired. The caller commits."""
    expired = list(
        db.scalars(
            update(TemplateException)
            .where(
                TemplateException.state.in_(("requested", "approved")),
                TemplateException.expires_at <= func.now(),
            )
            .values(state="expired", ended_at=func.now())
            .returning(TemplateException.id)
        )
    )
    for exception_id in expired:
        audit.record(
            db,
            actor=SYSTEM_ACTOR,
            action="template_exception.expired",
            resource_type="template_exception",
            resource_id=str(exception_id),
        )
    return expired


@dataclass(frozen=True)
class Requested:
    instance_id: int
    project_id: int
    setting: str
    justification: str
    expires_at: datetime
    reassesses_id: int | None = None


def _details(row: TemplateException, **extra: Any) -> dict[str, Any]:
    return {
        "project_id": row.project_id,
        "setting": row.setting,
        "expires_at": row.expires_at.isoformat(),
        **({"development_decision": True} if row.development_decision else {}),
        **({"reassesses_id": row.reassesses_id} if row.reassesses_id is not None else {}),
        **extra,
    }


def request(
    db: Session,
    requested: Requested,
    user_id: int,
    actor: str,
    reassessing: bool = False,
) -> TemplateException:
    """Store a request. Raises ExceptionConflict when one is already requested or approved
    (for a reassessment, when another request is waiting)."""
    expire_due(db)
    statement = select(TemplateException.id).where(
        TemplateException.project_id == requested.project_id,
        TemplateException.setting == requested.setting,
    )
    existing = db.scalars(
        statement.where(TemplateException.state == "requested")
        if reassessing
        else statement.where(TemplateException.state.in_(("requested", "approved")))
    ).first()
    if existing is not None:
        raise ExceptionConflict(
            f"Exception {existing} is already requested or approved for this project and setting"
        )
    row = TemplateException(
        workspace_id=workspace_of(db, requested.instance_id),
        instance_id=requested.instance_id,
        project_id=requested.project_id,
        setting=requested.setting,
        justification=requested.justification,
        expires_at=requested.expires_at,
        requested_by_user_id=user_id,
        reassesses_id=requested.reassesses_id,
    )
    db.add(row)
    db.flush()
    db.refresh(row)
    audit.record(
        db,
        actor=actor,
        action="template_exception.reassessment_requested"
        if requested.reassesses_id is not None
        else "template_exception.requested",
        resource_type="template_exception",
        resource_id=str(row.id),
        details=_details(row),
    )
    return row


def reassessments(db: Session, exception_ids: Sequence[int]) -> dict[int, tuple[int, str]]:
    """For each exception, the latest request reassessing it that waits for a decision or was
    approved, as (ID, state counting a past expiry)."""
    if not exception_ids:
        return {}
    state = case(
        (
            and_(
                TemplateException.state.in_(("requested", "approved")),
                TemplateException.expires_at <= func.now(),
            ),
            "expired",
        ),
        else_=TemplateException.state,
    )
    rows = db.execute(
        select(TemplateException.reassesses_id, TemplateException.id, state)
        .where(
            TemplateException.reassesses_id.in_(exception_ids),
            TemplateException.state != "rejected",
            (TemplateException.state == "requested") | TemplateException.decided_at.is_not(None),
        )
        .order_by(TemplateException.id)
    ).all()
    return {int(old or 0): (int(new), str(now_state)) for old, new, now_state in rows}


def pending_reassessment(db: Session, exception_id: int) -> int | None:
    """The ID of the reassessment of this exception waiting for a decision, if any."""
    return db.scalars(
        select(TemplateException.id).where(
            TemplateException.reassesses_id == exception_id,
            TemplateException.state == "requested",
            TemplateException.expires_at > func.now(),
        )
    ).first()


def reassess(
    db: Session,
    row: TemplateException,
    justification: str,
    expires_at: datetime,
    user_id: int,
    actor: str,
) -> TemplateException:
    """Request a reassessment of an approved exception: a new request citing it. ``row`` is
    locked. Raises ExceptionConflict unless it is in force with no reassessment waiting."""
    state = current_state(db, row)
    if state != "approved":
        raise ExceptionConflict(
            f"Only an approved exception can be reassessed; this one is {state}"
        )
    waiting = pending_reassessment(db, row.id)
    if waiting is not None:
        raise ExceptionConflict(f"Exception {waiting} already reassesses this one")
    return request(
        db,
        Requested(
            instance_id=row.instance_id,
            project_id=row.project_id,
            setting=row.setting,
            justification=justification,
            expires_at=expires_at,
            reassesses_id=row.id,
        ),
        user_id,
        actor,
        reassessing=True,
    )


def _replace(db: Session, row: TemplateException, actor: str) -> None:
    """Before ``row`` (a reassessment) is approved, end the exception it cites as replaced."""
    if row.reassesses_id is None:
        return
    expire_due(db)
    old = locked(db, row.reassesses_id)
    if old is None or current_state(db, old) != "approved":
        return
    now = db.execute(select(func.now())).scalar_one()
    old.state = "replaced"
    old.ended_at = now
    old.end_note = f"Replaced by exception {row.id} after reassessment"
    db.flush()
    audit.record(
        db,
        actor=actor,
        action="template_exception.replaced",
        resource_type="template_exception",
        resource_id=str(old.id),
        details=_details(old, replaced_by_id=row.id),
    )


def current_state(db: Session, row: TemplateException) -> str:
    """The state, counting a past ``expires_at`` as expired."""
    expired = db.execute(select(func.now() >= row.expires_at)).scalar_one()
    if row.state in ("requested", "approved") and expired:
        return "expired"
    return row.state


def decide(
    db: Session,
    row: TemplateException,
    decision: Literal["approved", "rejected"],
    user_id: int,
    actor: str,
    note: str | None,
) -> TemplateException:
    """Approve or reject a request. The decider must not be the requester."""
    state = current_state(db, row)
    if state != "requested":
        raise ExceptionConflict(f"Only a requested exception can be decided; this one is {state}")
    if own_decision_refused(row.requested_by_user_id, user_id):
        raise PermissionError("An exception must be approved or rejected by someone else")
    if decision == "approved":
        _replace(db, row, actor)
    now = db.execute(select(func.now())).scalar_one()
    row.state = decision
    row.decided_by_user_id = user_id
    row.development_decision = user_id == row.requested_by_user_id
    row.decided_at = now
    row.decision_note = note
    db.flush()
    audit.record(
        db,
        actor=actor,
        action=f"template_exception.{decision}",
        resource_type="template_exception",
        resource_id=str(row.id),
        details=_details(row, requested_by_user_id=row.requested_by_user_id),
    )
    return row


def revoke(
    db: Session, row: TemplateException, user_id: int, actor: str, note: str
) -> TemplateException:
    """End a requested or approved exception now."""
    state = current_state(db, row)
    if state not in ("requested", "approved"):
        raise ExceptionConflict(
            f"Only a requested or approved exception can be revoked; this one is {state}"
        )
    now = db.execute(select(func.now())).scalar_one()
    row.state = "revoked"
    row.ended_by_user_id = user_id
    row.ended_at = now
    row.end_note = note
    db.flush()
    audit.record(
        db,
        actor=actor,
        action="template_exception.revoked",
        resource_type="template_exception",
        resource_id=str(row.id),
        details=_details(row, previous_state=state),
    )
    return row


def locked(db: Session, exception_id: int) -> TemplateException | None:
    return db.get(TemplateException, exception_id, with_for_update=True, populate_existing=True)
