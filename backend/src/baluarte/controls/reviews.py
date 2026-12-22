"""Control reviews (M28.2, ADR-0031, docs/CONTROL_REVIEWS.md).

The accountable person attests that an own control works, or does not, once per period of its
frequency. Periods are fixed: weekly ones run Monday to Sunday, monthly ones are calendar months,
and quarters, halves and years follow the fiscal calendar; continuous controls are reviewed
quarterly. A missed period stays due until reviewed, and a late review never moves later periods.
Reviews are append-only; an approved assessment of the control also counts for the period it was
approved in.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from baluarte import audit
from baluarte.db.models import (
    ControlAssessment,
    EvidenceItem,
    FiscalCalendar,
    OwnControl,
    OwnControlReview,
    OwnControlReviewEvidence,
    OwnControlVersion,
)
from baluarte.organization import _shift, fiscal_history, fiscal_period
from baluarte.policy.changes import Actor

Outcome = Literal["works", "does_not_work"]
PeriodState = Literal["reviewed", "overdue", "due", "upcoming"]
Unit = Literal["weekly", "monthly", "quarterly", "semiannual", "annual"]

# Continuous controls, decided by rules all the time, are still reviewed quarterly.
UNITS: dict[str, Unit] = {
    "continuous": "quarterly",
    "weekly": "weekly",
    "monthly": "monthly",
    "quarterly": "quarterly",
    "semiannual": "semiannual",
    "annual": "annual",
}
MAX_EVIDENCE = 20

Reason = Literal[
    "not_accountable",
    "not_scheduled",
    "period_unknown",
    "period_not_started",
    "note_required",
    "evidence_unknown",
]

MESSAGES: dict[Reason, str] = {
    "not_accountable": "Only the control's accountable person can review it.",
    "not_scheduled": "The control is not reviewed on a schedule: it is retired, not applicable, "
    "or has no frequency.",
    "period_unknown": "That is not one of the control's review periods.",
    "period_not_started": "That period has not started yet.",
    "note_required": "Say what does not work.",
    "evidence_unknown": "An evidence item does not exist, or is a draft or rejected.",
}


class ReviewRefused(Exception):
    def __init__(self, reason: Reason) -> None:
        super().__init__(MESSAGES[reason])
        self.reason = reason


@dataclass(frozen=True)
class Period:
    start: date
    end: date
    unit: Unit


def _month_end(month: date) -> date:
    return _shift(month, 1) - timedelta(days=1)


def period_of(unit: Unit, day: date, history: Sequence[FiscalCalendar]) -> Period:
    """The fixed period of ``unit`` that ``day`` falls in."""
    if unit == "weekly":
        start = day - timedelta(days=day.weekday())
        return Period(start, start + timedelta(days=6), unit)
    if unit == "monthly":
        start = day.replace(day=1)
        return Period(start, _month_end(start), unit)
    fiscal = fiscal_period(history, day)
    if unit == "quarterly":
        return Period(fiscal.quarter_start, _month_end(fiscal.quarter_end), unit)
    if unit == "annual":
        return Period(fiscal.year_start, _month_end(fiscal.year_end), unit)
    # Halves: quarters 1 and 2, then 3 and 4, of the fiscal year (a short year may lack the second).
    second = _shift(fiscal.year_start, 6)
    if fiscal.quarter <= 2:
        end = min(_shift(second, -1), fiscal.year_end)
        return Period(fiscal.year_start, _month_end(end), unit)
    return Period(second, _month_end(fiscal.year_end), unit)


@dataclass(frozen=True)
class Terms:
    """What a version says about the schedule, from the day it took effect."""

    since: date
    unit: Unit | None


def unit_of(version: OwnControlVersion) -> Unit | None:
    """How often the version is reviewed; None when retired, not applicable or without frequency."""
    if version.retired or version.status_kind == "not_applicable" or version.frequency is None:
        return None
    return UNITS[version.frequency]


def schedule(
    terms: Sequence[Terms], today: date, history: Sequence[FiscalCalendar], limit: int = 400
) -> list[Period]:
    """Every period from the first one a control was scheduled in, through the one after today.

    The terms in force on a period's first day decide it; a change takes effect from the next
    period. A period starts no earlier than the terms that scheduled it, so a control is never
    due for time before it was given a person and a frequency.
    """
    ordered = sorted(terms, key=lambda t: t.since)
    periods: list[Period] = []
    day = ordered[0].since if ordered else today
    while ordered and day <= today:
        current = [t for t in ordered if t.since <= day]
        unit = current[-1].unit if current else None
        if unit is None:
            later = [t.since for t in ordered if t.since > day]
            if not later:
                break
            day = later[0]
            continue
        period = period_of(unit, day, history)
        periods.append(Period(max(period.start, day), period.end, unit))
        day = period.end + timedelta(days=1)
    if periods and periods[-1].end >= today:
        last = periods[-1]
        periods.append(period_of(last.unit, last.end + timedelta(days=1), history))
    return periods[-limit:]


def _versions(db: Session, control_id: int) -> list[OwnControlVersion]:
    return list(
        db.scalars(
            select(OwnControlVersion)
            .where(
                OwnControlVersion.control_id == control_id,
                OwnControlVersion.state.in_(("active", "superseded")),
            )
            .order_by(OwnControlVersion.decided_at, OwnControlVersion.id)
        )
    )


def _day(moment: datetime | None) -> date:
    return moment.date() if moment else date.min


def control_terms(versions: Sequence[OwnControlVersion]) -> list[Terms]:
    """Each in-force version's schedule terms; a control is scheduled only while someone is
    accountable for it."""
    return [
        Terms(_day(v.decided_at), unit_of(v) if v.accountable_user_id is not None else None)
        for v in versions
    ]


@dataclass(frozen=True)
class PeriodStatus:
    period: Period
    state: PeriodState
    review_ids: tuple[int, ...]
    assessment_ids: tuple[int, ...]


@dataclass(frozen=True)
class Standing:
    """A control's schedule as of a day, with its reviews."""

    unit: Unit | None
    accountable_user_id: int | None
    periods: list[PeriodStatus]
    reviews: list[OwnControlReview]
    problem: OwnControlReview | None  # the latest review, when it said the control does not work

    @property
    def overdue(self) -> list[PeriodStatus]:
        return [p for p in self.periods if p.state == "overdue"]

    @property
    def due(self) -> PeriodStatus | None:
        return next((p for p in self.periods if p.state == "due"), None)


def standing(db: Session, control_id: int, today: date) -> Standing:
    versions = _versions(db, control_id)
    periods = schedule(control_terms(versions), today, fiscal_history(db))
    reviews = list(
        db.scalars(
            select(OwnControlReview)
            .where(OwnControlReview.control_id == control_id)
            .order_by(OwnControlReview.created_at.desc(), OwnControlReview.id.desc())
        )
    )
    approved = db.execute(
        select(ControlAssessment.id, ControlAssessment.reviewed_at).where(
            ControlAssessment.own_control_id == control_id,
            ControlAssessment.state == "approved",
        )
    ).all()
    statuses = []
    for period in periods:
        review_ids = tuple(r.id for r in reviews if r.period_start == period.start)
        assessment_ids = tuple(
            a for a, at in approved if at and period.start <= at.date() <= period.end
        )
        state: PeriodState
        if review_ids or assessment_ids:
            state = "reviewed"
        elif period.start > today:
            state = "upcoming"
        elif period.end < today:
            state = "overdue"
        else:
            state = "due"
        statuses.append(PeriodStatus(period, state, review_ids, assessment_ids))
    current = versions[-1] if versions else None
    latest = reviews[0] if reviews else None
    return Standing(
        unit=unit_of(current) if current else None,
        accountable_user_id=current.accountable_user_id if current else None,
        periods=statuses,
        reviews=reviews,
        problem=latest if latest and latest.outcome == "does_not_work" else None,
    )


@dataclass(frozen=True)
class ControlStanding:
    control: OwnControl
    version: OwnControlVersion
    standing: Standing

    @property
    def owed(self) -> bool:
        """Someone is accountable and a review is due or missed."""
        return (
            self.standing.unit is not None
            and self.standing.accountable_user_id is not None
            and (self.standing.due is not None or bool(self.standing.overdue))
        )

    @property
    def no_one_to_ask(self) -> bool:
        return self.standing.unit is not None and self.standing.accountable_user_id is None


def standings(db: Session, today: date, user_id: int | None = None) -> list[ControlStanding]:
    """Every control in force and not retired, by key; optionally only those ``user_id`` owns."""
    found = []
    for owned in db.scalars(select(OwnControl).order_by(OwnControl.key)):
        versions = _versions(db, owned.id)
        current = versions[-1] if versions else None
        if current is None or current.retired:
            continue
        if user_id is not None and current.accountable_user_id != user_id:
            continue
        found.append(ControlStanding(owned, current, standing(db, owned.id, today)))
    return found


def record(
    db: Session,
    control_id: int,
    period_start: date,
    outcome: Outcome,
    note: str | None,
    evidence_item_ids: Sequence[int],
    by: Actor,
    today: date,
) -> OwnControlReview:
    """Record a review of one period. The caller commits. Raises LookupError or ReviewRefused."""
    owned = db.get(OwnControl, control_id)
    if owned is None:
        raise LookupError(control_id)
    versions = _versions(db, control_id)
    current = versions[-1] if versions else None
    if current is None or unit_of(current) is None:
        raise ReviewRefused("not_scheduled")
    if by.user_id is None or current.accountable_user_id != by.user_id:
        raise ReviewRefused("not_accountable")
    periods = schedule(control_terms(versions), today, fiscal_history(db))
    period = next((p for p in periods if p.start == period_start), None)
    if period is None:
        raise ReviewRefused("period_unknown")
    if period.start > today:
        raise ReviewRefused("period_not_started")
    note = (note or "").strip() or None
    if outcome == "does_not_work" and note is None:
        raise ReviewRefused("note_required")
    wanted = sorted(set(evidence_item_ids))
    found = db.scalars(
        select(EvidenceItem.id).where(
            EvidenceItem.id.in_(wanted), EvidenceItem.state.in_(("submitted", "accepted"))
        )
    ).all()
    if len(found) != len(wanted):
        raise ReviewRefused("evidence_unknown")
    row = OwnControlReview(
        control_id=control_id,
        own_control_version_id=current.id,
        period_start=period.start,
        period_end=period.end,
        outcome=outcome,
        note=note,
        reviewed_by=by.actor,
        reviewed_by_user_id=by.user_id,
    )
    db.add(row)
    db.flush()
    for item_id in wanted:
        db.add(OwnControlReviewEvidence(review_id=row.id, evidence_item_id=item_id))
    db.flush()
    audit.record(
        db,
        actor=by.actor,
        action="own_control.reviewed",
        resource_type="own_control",
        resource_id=str(control_id),
        details={
            "key": owned.key,
            "version": current.version,
            "period_start": period.start.isoformat(),
            "period_end": period.end.isoformat(),
            "outcome": outcome,
            "late": period.end < today,
            "evidence_item_ids": wanted,
        },
    )
    return row


def evidence_of(db: Session, review_ids: Sequence[int]) -> dict[int, list[int]]:
    found: dict[int, list[int]] = {}
    if not review_ids:
        return found
    rows = db.execute(
        select(OwnControlReviewEvidence.review_id, OwnControlReviewEvidence.evidence_item_id)
        .where(OwnControlReviewEvidence.review_id.in_(review_ids))
        .order_by(OwnControlReviewEvidence.evidence_item_id)
    ).all()
    for review_id, item_id in rows:
        found.setdefault(review_id, []).append(item_id)
    return found
