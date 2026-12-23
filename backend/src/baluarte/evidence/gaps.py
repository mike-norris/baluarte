"""Evidence gaps (docs/EVIDENCE_MANAGEMENT.md#evidence-gaps-m154).

Computed from the records as they stand; nothing is stored. Controls decided not applicable are
listed without gaps. :func:`report` reads a framework version's controls, :func:`own_report` the
organization's own controls.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from typing import Any, Literal

from sqlalchemy import ColumnElement, Select, and_, or_, select
from sqlalchemy.orm import Session

from baluarte.controls import own, reviews, versions
from baluarte.controls.catalogue import control as catalogue_control
from baluarte.controls.posture import ControlStatus, posture
from baluarte.db.models import (
    AssessmentCitation,
    ControlAssessment,
    EvaluationRun,
    EvidenceItem,
    EvidenceItemControl,
    EvidenceItemOwnControl,
    FrameworkControl,
    FrameworkVersion,
    GitLabInstance,
)
from baluarte.evidence import assessments
from baluarte.evidence.items import EvidenceRefused
from baluarte.policy.deadlines import today as current_day
from baluarte.workspaces import current_connection_id

Gap = Literal["missing", "stale", "inaccessible", "incomplete"]
GAPS: tuple[Gap, ...] = ("missing", "stale", "inaccessible", "incomplete")
UNSCHEDULED_WINDOW = timedelta(hours=24)
MAX_PERIOD_DAYS = 3 * 366
# The ``framework`` of a report of the organization's own controls.
OWN = "own"


@dataclass
class ControlGaps:
    control_id: str
    title: str
    area: str
    status: ControlStatus | None
    gaps: list[Gap] = field(default_factory=list)
    accepted_items: int = 0
    fresh_items: int = 0
    collected_results: int = 0
    assessment_id: int | None = None
    conclusion: str | None = None
    reasons: list[str] = field(default_factory=list)
    # For an own control: the framework controls it maps to, as "framework:control_id".
    maps_to: list[str] = field(default_factory=list)
    own_id: int | None = None
    # For an own control reviewed on a schedule: its periods that ended in the report's period,
    # and how many of them were never reviewed.
    reviews_due: int = 0
    reviews_missed: int = 0


@dataclass(frozen=True)
class GapReport:
    framework: str
    version: str
    period_start: date
    period_end: date
    evaluation_run_id: int | None
    collected_at: datetime | None
    controls: list[ControlGaps]


@dataclass(frozen=True)
class _Cited:
    """What the assessments in force cite: citations per assessment, and cited items by ID."""

    citations: dict[int, list[AssessmentCitation]]
    items: dict[int, EvidenceItem]


def _overlaps(start: Any, end: Any, lo: date, hi: date) -> ColumnElement[bool]:
    """Whether a period (either end open when null) overlaps ``lo`` to ``hi``."""
    return and_(or_(start.is_(None), start <= hi), or_(end.is_(None), end >= lo))


def _window(db: Session, instance_id: int | None) -> timedelta:
    minutes = (
        db.scalar(
            select(GitLabInstance.sync_interval_minutes).where(GitLabInstance.id == instance_id)
        )
        if instance_id is not None
        else None
    )
    return timedelta(minutes=2 * minutes) if minutes else UNSCHEDULED_WINDOW


def _validate(period_start: date, period_end: date) -> None:
    if period_end < period_start:
        raise EvidenceRefused("period", "The period ends before it starts", invalid=True)
    if (period_end - period_start).days > MAX_PERIOD_DAYS:
        raise EvidenceRefused("period", "A period is at most three years", invalid=True)


def _end_of(period_end: date) -> datetime:
    return datetime.combine(period_end, time.max, tzinfo=UTC)


def _collected(
    db: Session, instance_id: int | None, run_id: int | None, period_end: date
) -> tuple[datetime | None, bool]:
    """When the evaluation run in force finished, and whether that is older than its window."""
    reference = min(_end_of(period_end), datetime.now(UTC))
    run = db.get(EvaluationRun, run_id) if run_id else None
    collected_at = run.finished_at if run is not None else None
    stale = collected_at is None or reference - collected_at > _window(db, instance_id)
    return collected_at, stale


def _accepted(period_start: date, period_end: date) -> Select[int, date | None]:
    """Accepted, unsuperseded items for the period, as (ID, valid until)."""
    superseding = select(EvidenceItem.supersedes_id).where(
        EvidenceItem.supersedes_id.is_not(None), EvidenceItem.state == "accepted"
    )
    return select(EvidenceItem.id, EvidenceItem.valid_until).where(
        EvidenceItem.state == "accepted",
        EvidenceItem.id.not_in(superseding),
        _overlaps(EvidenceItem.period_start, EvidenceItem.period_end, period_start, period_end),
    )


def _in_force(
    db: Session, which: ColumnElement[bool], period_start: date, period_end: date
) -> tuple[list[ControlAssessment], _Cited]:
    """Assessments for the period that are neither rejected nor superseded, latest period
    first, and what they cite."""
    found = list(
        db.scalars(
            select(ControlAssessment)
            .where(
                which,
                ControlAssessment.state != "rejected",
                _overlaps(
                    ControlAssessment.period_start,
                    ControlAssessment.period_end,
                    period_start,
                    period_end,
                ),
            )
            .order_by(ControlAssessment.period_end.desc(), ControlAssessment.id.desc())
        )
    )
    replaced = assessments.superseded_by(db, [a.id for a in found])
    in_force = [a for a in found if a.id not in replaced]
    cited = assessments.citations(db, [a.id for a in in_force])
    item_ids = {c.evidence_item_id for group in cited.values() for c in group if c.evidence_item_id}
    items = (
        {i.id: i for i in db.scalars(select(EvidenceItem).where(EvidenceItem.id.in_(item_ids)))}
        if item_ids
        else {}
    )
    return in_force, _Cited(cited, items)


def _judge(
    entry: ControlGaps,
    held: dict[int, date | None],
    collected_results: int,
    collected_stale: bool,
    mine: Sequence[ControlAssessment],
    cited: _Cited,
    period_end: date,
) -> None:
    """Fill in a control's counts and gaps from its accepted items (ID to valid until), its
    collected results and its assessments in force, latest first."""
    if entry.status == "not_applicable":
        return
    entry.accepted_items = len(held)
    entry.fresh_items = sum(1 for v in held.values() if v is None or v >= period_end)
    entry.collected_results = collected_results
    if not held and collected_results == 0:
        entry.gaps.append("missing")
        entry.reasons.append("No accepted evidence item and no collected result")
    stale_items = bool(held) and entry.fresh_items == 0
    stale_collected = collected_results > 0 and collected_stale
    if stale_items or stale_collected:
        entry.gaps.append("stale")
        if stale_items:
            entry.reasons.append("Every accepted item stopped being fresh before the end")
        if stale_collected:
            entry.reasons.append("Collected evidence is older than its freshness window")
    broken = [
        item
        for a in mine
        for c in cited.citations[a.id]
        if c.evidence_item_id is not None
        for item in [cited.items.get(c.evidence_item_id)]
        if item is not None
        and (item.file_removed_at is not None or item.check_status == "unreachable")
    ]
    if broken:
        entry.gaps.append("inaccessible")
        entry.reasons.append("A cited link failed its last check or a cited file was removed")
    approved = [a for a in mine if a.state == "approved"]
    if approved:
        entry.assessment_id = approved[0].id
        entry.conclusion = approved[0].conclusion
    if not approved or any(not cited.citations[a.id] for a in mine):
        entry.gaps.append("incomplete")
        entry.reasons.append(
            "No approved assessment covers the period"
            if not approved
            else "An assessment in force cites nothing"
        )


def ended_reviews(
    found: reviews.Standing, first: date, last: date, day: date
) -> list[reviews.PeriodStatus]:
    """The scheduled review periods that ended between ``first`` and ``last``, before ``day``."""
    return [s for s in found.periods if first <= s.period.end <= last and s.period.end < day]


def _judge_reviews(
    entry: ControlGaps, found: reviews.Standing, period_start: date, period_end: date, day: date
) -> None:
    """A missed review is missing evidence for its period (ADR-0031)."""
    ended = ended_reviews(found, period_start, period_end, day)
    entry.reviews_due = len(ended)
    entry.reviews_missed = sum(1 for status in ended if status.state == "overdue")
    if not entry.reviews_missed:
        return
    if "missing" not in entry.gaps:
        entry.gaps.insert(0, "missing")
        entry.reasons.insert(0, "")
    at = entry.gaps.index("missing")
    if entry.reviews_missed == 1:
        reason = "1 scheduled review was missed in the period"
    else:
        reason = f"{entry.reviews_missed} scheduled reviews were missed in the period"
    entry.reasons[at] = f"{entry.reasons[at]}; {reason}" if entry.reasons[at] else reason


def report(
    db: Session, framework: str, version: str | None, period_start: date, period_end: date
) -> GapReport:
    _validate(period_start, period_end)
    owner: FrameworkVersion | None = (
        versions.version(db, framework, version)
        if version is not None
        else versions.current(db, framework)
    )
    if owner is None:
        raise EvidenceRefused("version", "No such framework version", invalid=True)
    rows = versions.controls(db, owner.id)

    # Collected evidence: the evaluation run in force at the end of the period.
    instance_id = current_connection_id(db)
    catalogued = [c for c in (catalogue_control(framework, r.control_id) for r in rows) if c]
    found = posture(db, instance_id, controls=catalogued, as_of=_end_of(period_end))
    by_id = {state.control.id: state for state in found.controls}
    collected_at, collected_stale = _collected(db, instance_id, found.evaluation_run_id, period_end)

    # Accepted items for the period, per control row (by control ID, any version).
    same_control = (
        select(FrameworkControl.id, FrameworkControl.control_id)
        .join(FrameworkVersion, FrameworkVersion.id == FrameworkControl.framework_version_id)
        .where(FrameworkVersion.framework == framework)
        .subquery()
    )
    accepted = _accepted(period_start, period_end).subquery()
    items: dict[str, dict[int, date | None]] = {}
    for control_id, item_id, valid_until in db.execute(
        select(same_control.c.control_id, accepted.c.id, accepted.c.valid_until)
        .join(EvidenceItemControl, EvidenceItemControl.evidence_item_id == accepted.c.id)
        .join(same_control, same_control.c.id == EvidenceItemControl.framework_control_id)
    ).all():
        items.setdefault(control_id, {})[item_id] = valid_until

    # Assessments in force for the period, of this version's controls.
    in_force, cited = _in_force(
        db,
        ControlAssessment.framework_control_id.in_([row.id for row in rows]),
        period_start,
        period_end,
    )
    per_control: dict[int, list[ControlAssessment]] = {}
    for a in in_force:
        if a.framework_control_id is not None:
            per_control.setdefault(a.framework_control_id, []).append(a)

    out: list[ControlGaps] = []
    for row in rows:
        state = by_id.get(row.control_id)
        entry = ControlGaps(
            control_id=row.control_id,
            title=row.title,
            area=row.area,
            status=state.status if state is not None else None,
        )
        _judge(
            entry,
            items.get(row.control_id, {}),
            state.counts.results if state is not None else 0,
            collected_stale,
            per_control.get(row.id, []),
            cited,
            period_end,
        )
        out.append(entry)
    return GapReport(
        framework=framework,
        version=owner.version,
        period_start=period_start,
        period_end=period_end,
        evaluation_run_id=found.evaluation_run_id,
        collected_at=collected_at,
        controls=out,
    )


def own_report(
    db: Session,
    period_start: date,
    period_end: date,
    *,
    maps_to_framework: str | None = None,
) -> GapReport:
    """Each own control as it reads now, not retired, with its gaps for the period and the
    collected results in force at the period's end. Its items are those linked to it, and those
    linked to a framework control it maps to (any framework version). ``maps_to_framework``
    keeps only controls mapped to that framework."""
    _validate(period_start, period_end)
    instance_id = current_connection_id(db)
    found = own.posture(db, instance_id, results_as_of=_end_of(period_end))
    states = [
        state
        for state in found.controls
        if maps_to_framework is None
        or any(f == maps_to_framework for f, _ in state.version.framework_controls)
    ]
    collected_at, collected_stale = _collected(db, instance_id, found.evaluation_run_id, period_end)
    control_ids = [state.control.id for state in states]
    accepted = _accepted(period_start, period_end).subquery()

    # Items linked directly, by own control.
    direct: dict[int, dict[int, date | None]] = {}
    if control_ids:
        for control_id, item_id, valid_until in db.execute(
            select(EvidenceItemOwnControl.own_control_id, accepted.c.id, accepted.c.valid_until)
            .join(accepted, accepted.c.id == EvidenceItemOwnControl.evidence_item_id)
            .where(EvidenceItemOwnControl.own_control_id.in_(control_ids))
        ).all():
            direct.setdefault(control_id, {})[item_id] = valid_until

    # Items linked to a mapped framework control, by (framework, control ID).
    pairs = {(f, c) for state in states for f, c in state.version.framework_controls}
    crosswalk: dict[tuple[str, str], dict[int, date | None]] = {}
    if pairs:
        for framework, framework_control, item_id, valid_until in db.execute(
            select(
                FrameworkVersion.framework,
                FrameworkControl.control_id,
                accepted.c.id,
                accepted.c.valid_until,
            )
            .join(EvidenceItemControl, EvidenceItemControl.evidence_item_id == accepted.c.id)
            .join(FrameworkControl, FrameworkControl.id == EvidenceItemControl.framework_control_id)
            .join(FrameworkVersion, FrameworkVersion.id == FrameworkControl.framework_version_id)
            .where(
                or_(
                    *(
                        and_(FrameworkVersion.framework == f, FrameworkControl.control_id == c)
                        for f, c in sorted(pairs)
                    )
                )
            )
        ).all():
            crosswalk.setdefault((framework, framework_control), {})[item_id] = valid_until

    in_force, cited = _in_force(
        db, ControlAssessment.own_control_id.in_(control_ids), period_start, period_end
    )
    per_control: dict[int, list[ControlAssessment]] = {}
    for a in in_force:
        if a.own_control_id is not None:
            per_control.setdefault(a.own_control_id, []).append(a)

    day = current_day(db)
    out: list[ControlGaps] = []
    for state in states:
        version = state.version
        held = dict(direct.get(state.control.id, {}))
        for f, c in version.framework_controls:
            held.update(crosswalk.get((f, c), {}))
        entry = ControlGaps(
            control_id=state.control.key,
            title=version.name,
            area=version.owner or "",
            status=state.status,
            maps_to=[f"{f}:{c}" for f, c in version.framework_controls],
            own_id=state.control.id,
        )
        _judge(
            entry,
            held,
            state.counts.results,
            collected_stale,
            per_control.get(state.control.id, []),
            cited,
            period_end,
        )
        if entry.status != "not_applicable":
            schedule = reviews.standing(db, state.control.id, day)
            if schedule.unit is not None:
                _judge_reviews(entry, schedule, period_start, period_end, day)
        out.append(entry)
    return GapReport(
        framework=OWN,
        version="",
        period_start=period_start,
        period_end=period_end,
        evaluation_run_id=found.evaluation_run_id,
        collected_at=collected_at,
        controls=out,
    )


def summary(controls: Sequence[ControlGaps]) -> dict[str, int]:
    return {gap: sum(1 for c in controls if gap in c.gaps) for gap in GAPS}
