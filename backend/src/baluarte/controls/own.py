"""The organization's own controls (ADR-0030, M27.3, docs/OWN_CONTROLS.md).

Each control keeps the organization's own ID and a version per change. A control is met when
every baseline rule of its rule types passes, like a framework control; the framework controls it
maps to are a crosswalk for reports and never change its status. A version that changes what
counts as met (its rule types, its record of being met elsewhere or out of scope, or retiring it)
waits for a second person while review is required; names, descriptions, owners and how often it
is checked take effect at once.
"""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from typing import Any, Literal

from sqlalchemy import ColumnElement, func, or_, select
from sqlalchemy.orm import Session

from baluarte import audit
from baluarte.controls import reviews
from baluarte.controls.catalogue import control, known_rule_type
from baluarte.controls.changes import review_by_conflicts
from baluarte.controls.posture import (
    Compensation,
    ControlStatus,
    Counts,
    RuleCounts,
    RuleKey,
    _rule_counts,
    latest_run,
    status_of,
)
from baluarte.db.models import (
    AppUser,
    CompensatingControl,
    EvaluationRun,
    OwnControl,
    OwnControlVersion,
)
from baluarte.policy.changes import Actor, ChangeConflict, NotAllowed, review_required
from baluarte.settings import own_decision_refused

__all__ = ["Actor", "ChangeConflict", "Draft", "NotAllowed", "OwnConflict"]

Frequency = Literal["continuous", "weekly", "monthly", "quarterly", "semiannual", "annual"]
StatusKind = Literal["manual", "not_applicable"]
VersionState = Literal["proposed", "active", "rejected", "superseded"]

Reason = Literal[
    "key_taken",
    "key_repeated",
    "rule_type_unknown",
    "framework_control_unknown",
    "accountable_unknown",
    "justification_required",
    "evidence_ref_required",
    "review_by_required",
    "review_by_past",
    "review_by_too_far",
    "pending",
    "unchanged",
    "retired",
]

MESSAGES: dict[Reason, str] = {
    "key_taken": "Another control already has this ID.",
    "key_repeated": "The ID is on more than one row.",
    "rule_type_unknown": "A rule type is not in the baseline schema.",
    "framework_control_unknown": "A framework control is not in the catalogue.",
    "accountable_unknown": "The accountable person has no Baluarte account.",
    "justification_required": "A change to what counts as met needs a justification.",
    "evidence_ref_required": "A control met outside Baluarte needs where its evidence is.",
    "review_by_required": "A control recorded as met elsewhere or not applicable needs a review "
    "date.",
    "review_by_past": "The review date must be after today.",
    "review_by_too_far": "The review date must be at most 365 days ahead.",
    "pending": "A change to this control is waiting for review; decide it first.",
    "unchanged": "The new version says the same as the one in force.",
    "retired": "The control is retired.",
}


class OwnConflict(ChangeConflict):
    def __init__(self, reasons: Sequence[Reason]) -> None:
        super().__init__(" ".join(MESSAGES[reason] for reason in reasons))
        self.reasons = list(reasons)


@dataclass(frozen=True)
class Draft:
    """What a version says."""

    name: str
    description: str | None = None
    owner: str | None = None
    accountable_user_id: int | None = None
    frequency: Frequency | None = None
    rule_types: tuple[str, ...] = ()
    framework_controls: tuple[tuple[str, str], ...] = ()
    status_kind: StatusKind | None = None
    evidence_ref: str | None = None
    review_by: date | None = None
    retired: bool = False
    justification: str | None = None

    def normalized(self) -> "Draft":
        return Draft(
            name=self.name.strip(),
            description=(self.description or "").strip() or None,
            owner=(self.owner or "").strip() or None,
            accountable_user_id=self.accountable_user_id,
            frequency=self.frequency,
            rule_types=tuple(sorted(set(self.rule_types))),
            framework_controls=tuple(sorted(set(self.framework_controls))),
            status_kind=self.status_kind,
            evidence_ref=(self.evidence_ref or "").strip() or None,
            review_by=self.review_by if self.status_kind else None,
            retired=self.retired,
            justification=(self.justification or "").strip() or None,
        )


def _met_terms(version: OwnControlVersion | Draft | None) -> tuple[Any, ...]:
    """What decides whether the control is met."""
    if version is None:
        return ((), None, None, None, False)
    return (
        tuple(sorted(version.rule_types)),
        version.status_kind,
        version.evidence_ref,
        version.review_by,
        version.retired,
    )


def _all_terms(version: OwnControlVersion | Draft) -> tuple[Any, ...]:
    return (
        version.name,
        version.description,
        version.owner,
        version.accountable_user_id,
        version.frequency,
        tuple(sorted(tuple(pair) for pair in version.framework_controls)),
        *_met_terms(version),
    )


def changes_met(draft: Draft, current: OwnControlVersion | None) -> bool:
    return _met_terms(draft) != _met_terms(current)


def conflicts(db: Session, draft: Draft, current: OwnControlVersion | None) -> list[Reason]:
    reasons: list[Reason] = []
    if any(not known_rule_type(rule_type) for rule_type in draft.rule_types):
        reasons.append("rule_type_unknown")
    if any(control(framework, cid) is None for framework, cid in draft.framework_controls):
        reasons.append("framework_control_unknown")
    if draft.accountable_user_id is not None and db.get(AppUser, draft.accountable_user_id) is None:
        reasons.append("accountable_unknown")
    if draft.status_kind == "manual" and draft.evidence_ref is None:
        reasons.append("evidence_ref_required")
    record = (draft.status_kind, draft.evidence_ref, draft.review_by)
    unchanged_record = current is not None and record == (
        current.status_kind,
        current.evidence_ref,
        current.review_by,
    )
    if draft.status_kind is not None and not unchanged_record:
        reasons.extend(review_by_conflicts(db, draft.review_by))
    if changes_met(draft, current) and draft.justification is None:
        reasons.append("justification_required")
    if current is not None and _all_terms(draft) == _all_terms(current):
        reasons.append("unchanged")
    return reasons


def _lock(db: Session, key: str) -> None:
    db.execute(select(func.pg_advisory_xact_lock(func.hashtext(f"own_control:{key}"))))


def _version_in(db: Session, control_id: int, state: VersionState) -> OwnControlVersion | None:
    return db.scalars(
        select(OwnControlVersion).where(
            OwnControlVersion.control_id == control_id, OwnControlVersion.state == state
        )
    ).first()


def in_force(db: Session, control_id: int) -> OwnControlVersion | None:
    return _version_in(db, control_id, "active")


def pending(db: Session, control_id: int) -> OwnControlVersion | None:
    return _version_in(db, control_id, "proposed")


def version_details(row: OwnControlVersion, key: str) -> dict[str, Any]:
    return {
        "key": key,
        "version": row.version,
        "name": row.name,
        "description": row.description,
        "owner": row.owner,
        "accountable_user_id": row.accountable_user_id,
        "frequency": row.frequency,
        "rule_types": list(row.rule_types),
        "framework_controls": [list(pair) for pair in row.framework_controls],
        "status_kind": row.status_kind,
        "evidence_ref": row.evidence_ref,
        "review_by": row.review_by.isoformat() if row.review_by else None,
        "retired": row.retired,
        "justification": row.justification,
        **({"development_decision": True} if row.development_decision else {}),
    }


def _supersede(db: Session, row: OwnControlVersion) -> None:
    db.execute(
        OwnControlVersion.__table__.update()  # type: ignore[attr-defined]
        .where(
            OwnControlVersion.control_id == row.control_id,
            OwnControlVersion.state == "active",
            OwnControlVersion.id != row.id,
        )
        .values(state="superseded")
    )


def _add(
    db: Session, owned: OwnControl, draft: Draft, current: OwnControlVersion | None, by: Actor
) -> OwnControlVersion:
    met = changes_met(draft, current)
    required = met and review_required(db)
    number = db.scalar(
        select(func.coalesce(func.max(OwnControlVersion.version), 0)).where(
            OwnControlVersion.control_id == owned.id
        )
    )
    row = OwnControlVersion(
        control_id=owned.id,
        version=int(number or 0) + 1,
        name=draft.name,
        description=draft.description,
        owner=draft.owner,
        accountable_user_id=draft.accountable_user_id,
        frequency=draft.frequency,
        rule_types=list(draft.rule_types),
        framework_controls=[list(pair) for pair in draft.framework_controls],
        status_kind=draft.status_kind,
        evidence_ref=draft.evidence_ref,
        review_by=draft.review_by,
        retired=draft.retired,
        justification=draft.justification,
        state="proposed" if required else "active",
        review_required=required,
        self_approved=met and not required,
        proposed_by=by.actor,
        proposed_by_user_id=by.user_id,
    )
    if not required:
        row.decided_by = by.actor
        row.decided_by_user_id = by.user_id
        row.decided_at = func.now()
    db.add(row)
    db.flush()
    if not required:
        _supersede(db, row)
    audit.record(
        db,
        actor=by.actor,
        action="own_control.changed",
        resource_type="own_control",
        resource_id=str(owned.id),
        details={
            **version_details(row, owned.key),
            "state": row.state,
            "changes_met": met,
            "self_approved": row.self_approved,
        },
    )
    return row


def create(db: Session, key: str, draft: Draft, by: Actor) -> OwnControlVersion:
    """Add a control with its first version. The caller commits. Raises OwnConflict."""
    key = key.strip()
    draft = draft.normalized()
    _lock(db, key)
    reasons = conflicts(db, draft, None)
    if db.scalar(select(OwnControl.id).where(OwnControl.key == key)) is not None:
        reasons.insert(0, "key_taken")
    if reasons:
        raise OwnConflict(reasons)
    owned = OwnControl(key=key)
    db.add(owned)
    db.flush()
    if changes_met(draft, None) and review_required(db):
        # What it says takes effect now; what counts as met waits for review as version 2.
        described = replace(
            draft,
            rule_types=(),
            status_kind=None,
            evidence_ref=None,
            review_by=None,
            justification=None,
        )
        return _add(db, owned, draft, _add(db, owned, described, None, by), by)
    return _add(db, owned, draft, None, by)


def revise(db: Session, control_id: int, draft: Draft, by: Actor) -> OwnControlVersion:
    """Add a version. The caller commits. Raises LookupError or OwnConflict."""
    owned = db.get(OwnControl, control_id)
    if owned is None:
        raise LookupError(control_id)
    draft = draft.normalized()
    _lock(db, owned.key)
    if pending(db, control_id) is not None:
        raise OwnConflict(["pending"])
    current = in_force(db, control_id)
    reasons = conflicts(db, draft, current)
    if current is not None and current.retired and draft.retired:
        reasons.insert(0, "retired")
    if reasons:
        raise OwnConflict(reasons)
    return _add(db, owned, draft, current, by)


@dataclass(frozen=True)
class Imported:
    """What importing one row did, or why it could not."""

    key: str
    action: Literal["add", "change", "unchanged"]
    changes_met: bool = False
    state: VersionState | None = None
    reasons: Sequence[Reason] = ()


def import_rows(
    db: Session, rows: Sequence[tuple[str, Draft]], justification: str | None, by: Actor
) -> list[Imported]:
    """Add or revise each row's control; a row equal to the version in force is left alone.

    ``justification`` goes on every version that changes what counts as met. The caller commits
    only when no row has reasons, so an import is all or nothing.
    """
    counts = Counter(key.strip() for key, _ in rows)
    results = []
    for raw_key, raw in rows:
        key = raw_key.strip()
        draft = raw.normalized()
        owned = db.scalars(select(OwnControl).where(OwnControl.key == key)).first()
        current = in_force(db, owned.id) if owned else None
        action: Literal["add", "change"] = "change" if owned else "add"
        if counts[key] > 1:
            results.append(Imported(key, action, reasons=["key_repeated"]))
            continue
        if current is not None and _all_terms(draft) == _all_terms(current):
            results.append(Imported(key, "unchanged"))
            continue
        met = changes_met(draft, current)
        draft = replace(draft, justification=justification if met else None)
        try:
            row = create(db, key, draft, by) if owned is None else revise(db, owned.id, draft, by)
        except OwnConflict as conflict:
            results.append(Imported(key, action, met, reasons=conflict.reasons))
            continue
        results.append(Imported(key, action, met, row.state))  # type: ignore[arg-type]
    return results


def _decidable(db: Session, version_id: int, by: Actor) -> OwnControlVersion:
    row = db.get(OwnControlVersion, version_id, with_for_update=True)
    if row is None:
        raise LookupError(version_id)
    if row.state != "proposed":
        raise ChangeConflict(f"The version is already {row.state}")
    if own_decision_refused(row.proposed_by_user_id, by.user_id):
        raise NotAllowed("A change must be approved or rejected by someone other than its proposer")
    return row


def _decide(
    db: Session, row: OwnControlVersion, state: VersionState, by: Actor, note: str | None
) -> None:
    row.state = state
    row.decided_by = by.actor
    row.decided_by_user_id = by.user_id
    row.development_decision = by.user_id == row.proposed_by_user_id
    row.decided_at = func.now()
    row.decision_note = note or None
    db.flush()
    key = db.get_one(OwnControl, row.control_id).key
    audit.record(
        db,
        actor=by.actor,
        action=f"own_control.{'approved' if state == 'active' else 'rejected'}",
        resource_type="own_control",
        resource_id=str(row.control_id),
        details={**version_details(row, key), "proposed_by": row.proposed_by, "note": note},
    )


def approve(db: Session, version_id: int, by: Actor, note: str | None) -> OwnControlVersion:
    """Put a proposed version in force. The caller commits.

    Raises LookupError, NotAllowed (own change), ChangeConflict (already decided) or OwnConflict
    (it can no longer be made, for example its review date has passed)."""
    row = _decidable(db, version_id, by)
    draft = Draft(
        name=row.name,
        rule_types=tuple(row.rule_types),
        framework_controls=tuple((f, c) for f, c in row.framework_controls),
        status_kind=row.status_kind,  # type: ignore[arg-type]
        evidence_ref=row.evidence_ref,
        review_by=row.review_by,
        retired=row.retired,
        justification=row.justification,
    )
    reasons = [r for r in conflicts(db, draft, None) if r != "justification_required"]
    if reasons:
        raise OwnConflict(reasons)
    _decide(db, row, "active", by, note)
    _supersede(db, row)
    return row


def reject(db: Session, version_id: int, by: Actor, note: str) -> OwnControlVersion:
    """Reject a proposed version; the one in force stays. The caller commits."""
    row = _decidable(db, version_id, by)
    _decide(db, row, "rejected", by, note)
    return row


def _in_force_at(as_of: datetime | None) -> Sequence[ColumnElement[bool]]:
    if as_of is None:
        return (OwnControlVersion.state == "active",)
    return (
        OwnControlVersion.state.in_(("active", "superseded")),
        OwnControlVersion.decided_at <= as_of,
    )


def versions_in_force(
    db: Session, as_of: datetime | None = None
) -> list[tuple[OwnControl, OwnControlVersion]]:
    """Each control with the version in force now, or at ``as_of``, by the organization's ID."""
    rows = db.execute(
        select(OwnControl, OwnControlVersion)
        .join(OwnControlVersion, OwnControlVersion.control_id == OwnControl.id)
        .where(*_in_force_at(as_of))
        .order_by(OwnControl.id, OwnControlVersion.version.desc())
    ).tuples()
    latest: dict[int, tuple[OwnControl, OwnControlVersion]] = {}
    for owned, version in rows:
        latest.setdefault(owned.id, (owned, version))
    return sorted(latest.values(), key=lambda pair: pair[0].key)


@dataclass(frozen=True)
class _Record:
    kind: str
    review_by: date | None


@dataclass(frozen=True)
class OwnPosture:
    control: OwnControl
    version: OwnControlVersion
    status: ControlStatus
    counts: Counts
    rules: list[RuleCounts] = field(default_factory=list)


@dataclass(frozen=True)
class OwnPostures:
    evaluation_run_id: int | None
    controls: list[OwnPosture]


def posture(
    db: Session,
    instance_id: int | None,
    as_of: datetime | None = None,
    run: EvaluationRun | None = None,
    where: Sequence[ColumnElement[bool]] = (),
    include_retired: bool = False,
    results_as_of: datetime | None = None,
    compensate: bool = True,
) -> OwnPostures:
    """Each own control's status from the latest evaluation run (or ``run``), with the version
    and monitoring scope in force then. ``where`` narrows the projects (``GitLabProject``).
    ``results_as_of`` reads the run and monitoring scope at that time instead, keeping the
    versions of ``as_of``. Without ``compensate``, unsupported results stay unknown even where a
    compensating control covers them."""
    results_at = results_as_of or as_of
    if run is None:
        run = latest_run(db, instance_id, results_at)
    found = compensations(db, instance_id, run, as_of) if compensate else None
    by_type = _rule_counts(db, run, results_at, where, found)
    today: date = (
        as_of.date() if as_of is not None else db.execute(select(func.current_date())).scalar_one()
    )
    out: list[OwnPosture] = []
    for owned, version in versions_in_force(db, as_of):
        if version.retired and not include_retired:
            continue
        rules = [rule for t in version.rule_types for rule in by_type.get(t, [])]
        counts = Counts()
        for rule in rules:
            counts.merge(rule.counts)
        record = _Record(version.status_kind, version.review_by) if version.status_kind else None
        out.append(
            OwnPosture(
                control=owned,
                version=version,
                status=status_of(version.rule_types, counts, record, today),
                counts=counts,
                rules=rules,
            )
        )
    return OwnPostures(evaluation_run_id=run.id if run else None, controls=out)


def links_in_force(db: Session, as_of: datetime | None = None) -> list[CompensatingControl]:
    """Compensating control links open now, or at ``as_of``."""
    statement = select(CompensatingControl)
    if as_of is None:
        statement = statement.where(CompensatingControl.ended_at.is_(None))
    else:
        statement = statement.where(
            CompensatingControl.created_at <= as_of,
            or_(CompensatingControl.ended_at.is_(None), CompensatingControl.ended_at > as_of),
        )
    return list(db.scalars(statement.order_by(CompensatingControl.id)))


UNCOVERED: dict[str, str] = {
    "not_met": "it is not met",
    "unknown": "its own results are unknown",
    "no_results": "it has no results",
    "not_covered": "no rule types or record decide it",
    "not_applicable": "it is recorded as not applicable",
    "review_overdue": "its record is past its review date",
}


def uncovered(db: Session, item: OwnPosture | None, today: date) -> str | None:
    """Why an own control does not cover a rule it compensates for; None when it does."""
    if item is None:
        return "it was not in force"
    if item.version.retired:
        return "it is retired"
    if item.status not in ("met", "manual"):
        return UNCOVERED[item.status]
    overdue = reviews.standing(db, item.control.id, today).overdue
    if overdue:
        return f"its review for the period ending {overdue[0].period.end.isoformat()} is overdue"
    return None


def compensations(
    db: Session, instance_id: int | None, run: EvaluationRun | None, as_of: datetime | None = None
) -> dict[RuleKey, Compensation]:
    """Each rule's compensating control in force, and whether it covers the rule's unsupported
    results. The control's own status is judged without compensation, so links cannot prop each
    other up."""
    links = links_in_force(db, as_of)
    if not links:
        return {}
    found = posture(db, instance_id, as_of, run, include_retired=True, compensate=False)
    by_id = {item.control.id: item for item in found.controls}
    today: date = (
        as_of.date() if as_of is not None else db.execute(select(func.current_date())).scalar_one()
    )
    out: dict[RuleKey, Compensation] = {}
    for link in links:
        item = by_id.get(link.own_control_id)
        reason = uncovered(db, item, today)
        out[(link.policy_name, link.rule_id)] = Compensation(
            link_id=link.id,
            own_control_id=link.own_control_id,
            key=item.control.key if item else db.get_one(OwnControl, link.own_control_id).key,
            name=item.version.name if item else "",
            covered=reason is None,
            reason=reason,
        )
    return out
