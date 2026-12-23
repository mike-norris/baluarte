"""Capitalization policies, CapEx/OpEx classifications and project phases
(docs/LABOR_COST.md#classification-m172).

Nobody decides their own proposal, except in development mode, recorded as
``development_review``. Time with no approved classification is pending, never CapEx. Changes are
audited as ``capitalization_policy.*``, ``classification.*`` and ``phase.set``.
"""

from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime
from typing import Literal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from baluarte import audit
from baluarte.db.models import (
    CapitalizationPolicy,
    CapitalizationPolicyVersion,
    CostClassification,
    GitLabGroup,
    GitLabProject,
    IssueContext,
    ProjectPhase,
    TimeEntry,
    TimeRecord,
    Timesheet,
    TimesheetLine,
    WorkCategory,
)
from baluarte.finance import locks, work_items
from baluarte.finance.work_items import Item, Maps, epic_of
from baluarte.people import PeopleRefused
from baluarte.policy.changes import Actor
from baluarte.settings import development_mode
from baluarte.timecapture import records

Treatment = Literal["capex", "opex", "mixed"]
TargetKind = Literal["project", "epic", "issue", "category"]
Phase = Literal["preliminary", "development", "post_implementation"]
OPEX_PHASES = ("preliminary", "post_implementation")
MAX_NAME = 200
MAX_BODY = 20000
MAX_TEXT = 4000
MAX_REASON = 1000
Source = Literal[
    "always_opex", "phase", "issue", "label", "epic", "epic_label", "project", "category"
]  # fmt: skip
# Label results that decide time ahead of the phase and project: a mapped label on the item or its
# epic, or labels that conflict.
LABEL_PATH: frozenset[work_items.Source] = frozenset(
    {"label", "epic_label", "conflict", "epic_conflict"}
)


class ClassificationRefused(PeopleRefused):
    """A classification change cannot be made; ``code`` says why."""


class UnknownRecord(Exception):
    pass


class NotAllowed(Exception):
    """The actor may not make this decision."""


def _record(
    db: Session, by: Actor, action: str, resource: str, ident: object, **details: object
) -> None:
    audit.record(
        db,
        actor=by.actor,
        action=action,
        resource_type=resource,
        resource_id=str(ident),
        details=details,
    )


def _text(value: str | None, field: str, limit: int, *, required: bool = False) -> str | None:
    cleaned = (value or "").strip()
    if required and not cleaned:
        raise ClassificationRefused(field, f"Give a {field.replace('_', ' ')}", invalid=True)
    if len(cleaned) > limit:
        raise ClassificationRefused(
            field, f"Keep the {field.replace('_', ' ')} to {limit} characters", invalid=True
        )
    return cleaned or None


# --- policies -------------------------------------------------------------------------------


def policies(db: Session, *, archived: bool = False) -> Sequence[CapitalizationPolicy]:
    query = select(CapitalizationPolicy)
    if not archived:
        query = query.where(CapitalizationPolicy.archived_at.is_(None))
    return db.scalars(query.order_by(CapitalizationPolicy.name)).all()


def versions(
    db: Session, policy_ids: Iterable[int]
) -> dict[int, list[CapitalizationPolicyVersion]]:
    ids = list(policy_ids)
    out: dict[int, list[CapitalizationPolicyVersion]] = defaultdict(list)
    if not ids:
        return out
    for row in db.scalars(
        select(CapitalizationPolicyVersion)
        .where(CapitalizationPolicyVersion.policy_id.in_(ids))
        .order_by(CapitalizationPolicyVersion.version.desc())
    ):
        out[row.policy_id].append(row)
    return out


def create_policy(
    db: Session, name: str, body: str, effective_from: date, by: Actor
) -> CapitalizationPolicy:
    cleaned = _text(name, "name", MAX_NAME, required=True)
    if db.scalar(
        select(CapitalizationPolicy.id).where(
            func.lower(CapitalizationPolicy.name) == (cleaned or "").lower()
        )
    ):
        raise ClassificationRefused("name_taken", f"A policy called {cleaned} already exists")
    policy = CapitalizationPolicy(name=cleaned, created_by=by.actor, created_by_user_id=by.user_id)
    db.add(policy)
    db.flush()
    _record(
        db, by, "capitalization_policy.created", "capitalization_policy", policy.id, name=cleaned
    )
    add_version(db, policy.id, body, effective_from, by)
    return policy


def add_version(
    db: Session, policy_id: int, body: str, effective_from: date, by: Actor
) -> CapitalizationPolicyVersion:
    policy = db.get(CapitalizationPolicy, policy_id, with_for_update=True)
    if policy is None:
        raise UnknownRecord
    if policy.archived_at is not None:
        raise ClassificationRefused("archived", "This policy is archived")
    latest = db.scalar(
        select(func.max(CapitalizationPolicyVersion.version)).where(
            CapitalizationPolicyVersion.policy_id == policy_id
        )
    )
    row = CapitalizationPolicyVersion(
        policy_id=policy_id,
        version=(latest or 0) + 1,
        effective_from=effective_from,
        body=_text(body, "text", MAX_BODY, required=True),
        created_by=by.actor,
        created_by_user_id=by.user_id,
    )
    db.add(row)
    db.flush()
    _record(
        db,
        by,
        "capitalization_policy.version_added",
        "capitalization_policy",
        policy_id,
        version=row.version,
        effective_from=effective_from.isoformat(),
    )
    return row


def archive_policy(db: Session, policy_id: int, by: Actor) -> CapitalizationPolicy:
    policy = db.get(CapitalizationPolicy, policy_id, with_for_update=True)
    if policy is None:
        raise UnknownRecord
    if policy.archived_at is not None:
        raise ClassificationRefused("archived", "This policy is already archived")
    policy.archived_at = datetime.now(UTC)
    db.flush()
    _record(db, by, "capitalization_policy.archived", "capitalization_policy", policy_id)
    return policy


# --- phases ---------------------------------------------------------------------------------


def set_phase(
    db: Session, reference: str, phase: Phase, effective_from: date, reason: str | None, by: Actor
) -> ProjectPhase:
    target = records.resolve(db, reference)
    if target.kind != "project" or target.project_id is None:
        raise ClassificationRefused(
            "reference", "Name a project, such as group/project", invalid=True
        )
    locks.check_open(db, effective_from, "A phase")
    if db.scalar(
        select(ProjectPhase.id).where(
            ProjectPhase.project_id == target.project_id,
            ProjectPhase.effective_from == effective_from,
        )
    ):
        raise ClassificationRefused(
            "already_set", f"This project already has a phase from {effective_from}"
        )
    row = ProjectPhase(
        project_id=target.project_id,
        phase=phase,
        effective_from=effective_from,
        reason=_text(reason, "reason", MAX_REASON),
        set_by=by.actor,
        set_by_user_id=by.user_id,
    )
    db.add(row)
    db.flush()
    _record(
        db,
        by,
        "phase.set",
        "project_phase",
        row.id,
        project_id=target.project_id,
        phase=phase,
        effective_from=effective_from.isoformat(),
    )
    return row


def phases(db: Session) -> Sequence[ProjectPhase]:
    return db.scalars(
        select(ProjectPhase).order_by(ProjectPhase.project_id, ProjectPhase.effective_from.desc())
    ).all()


# --- targets --------------------------------------------------------------------------------


@dataclass(frozen=True)
class Target:
    kind: TargetKind
    key: str
    project_id: int | None = None
    group_id: int | None = None
    iid: int | None = None
    category_id: int | None = None


def target_of(db: Session, reference: str | None, category: str | None) -> Target:
    """A classification target: a work item reference (``group/project``,
    ``group/project#12``, ``group&5``) or a work category key, not both."""
    if bool((reference or "").strip()) == bool((category or "").strip()):
        raise ClassificationRefused(
            "target", "Name a project, epic or issue, or a work category", invalid=True
        )
    if category:
        row = db.scalar(select(WorkCategory).where(WorkCategory.key == category.strip()))
        if row is None:
            raise ClassificationRefused("unknown_category", "No such work category", invalid=True)
        return Target("category", f"category:{row.id}", category_id=row.id)
    found = records.resolve(db, reference)
    if found.kind == "project" and found.project_id is not None:
        return Target("project", f"project:{found.project_id}", project_id=found.project_id)
    if found.kind == "issue" and found.project_id is not None and found.iid is not None:
        return Target(
            "issue",
            f"issue:{found.project_id}:{found.iid}",
            project_id=found.project_id,
            iid=found.iid,
        )
    if found.kind == "epic" and found.group_id is not None and found.iid is not None:
        return Target(
            "epic", f"epic:{found.group_id}:{found.iid}", group_id=found.group_id, iid=found.iid
        )
    raise ClassificationRefused(
        "reference", "Classify a project, an epic or an issue, not a merge request", invalid=True
    )


def _percent(treatment: Treatment, capex_percent: int | None) -> int:
    if treatment == "capex":
        return 100
    if treatment == "opex":
        return 0
    if capex_percent is None or not 1 <= capex_percent <= 99:
        raise ClassificationRefused(
            "capex_percent", "A mixed treatment gives a CapEx percentage from 1 to 99", invalid=True
        )
    return capex_percent


# --- proposals and decisions ----------------------------------------------------------------


def propose(
    db: Session,
    target: Target,
    treatment: Treatment,
    capex_percent: int | None,
    effective_from: date,
    rationale: str,
    always_opex: bool,
    by: Actor,
) -> CostClassification:
    percent = _percent(treatment, capex_percent)
    locks.check_open(db, effective_from, "A classification")
    if always_opex and (target.kind != "category" or treatment != "opex"):
        raise ClassificationRefused(
            "always_opex", "Only a work category can be always OpEx", invalid=True
        )
    if db.scalar(
        select(CostClassification.id).where(
            CostClassification.target_key == target.key,
            CostClassification.effective_from == effective_from,
            CostClassification.state == "proposed",
        )
    ):
        raise ClassificationRefused(
            "already_proposed", f"A proposal for this from {effective_from} is waiting for finance"
        )
    row = CostClassification(
        target_kind=target.kind,
        target_key=target.key,
        project_id=target.project_id,
        group_id=target.group_id,
        item_iid=target.iid,
        category_id=target.category_id,
        effective_from=effective_from,
        treatment=treatment,
        capex_percent=percent,
        always_opex=always_opex,
        rationale=_text(rationale, "rationale", MAX_TEXT, required=True),
        proposed_treatment=treatment,
        proposed_capex_percent=percent,
        proposed_by=by.actor,
        proposed_by_user_id=by.user_id,
    )
    db.add(row)
    db.flush()
    _record(
        db,
        by,
        "classification.proposed",
        "cost_classification",
        row.id,
        target=target.key,
        treatment=treatment,
        capex_percent=percent,
        always_opex=always_opex,
        effective_from=effective_from.isoformat(),
    )
    return row


def _open(db: Session, classification_id: int) -> CostClassification:
    row = db.get(CostClassification, classification_id, with_for_update=True)
    if row is None:
        raise UnknownRecord
    if row.state != "proposed":
        raise ClassificationRefused(
            "not_proposed", "Only a proposal waiting for finance can change"
        )
    return row


def withdraw(db: Session, classification_id: int, by: Actor) -> CostClassification:
    row = _open(db, classification_id)
    if row.proposed_by_user_id != by.user_id:
        raise NotAllowed("Only whoever proposed a classification withdraws it")
    row.state = "withdrawn"
    row.decided_by = by.actor
    row.decided_by_user_id = by.user_id
    row.decided_at = datetime.now(UTC)
    db.flush()
    _record(
        db, by, "classification.withdrawn", "cost_classification", row.id, target=row.target_key
    )
    return row


def decide(
    db: Session,
    classification_id: int,
    approve: bool,
    note: str | None,
    policy_version_id: int | None,
    treatment: Treatment | None,
    capex_percent: int | None,
    by: Actor,
) -> CostClassification:
    row = _open(db, classification_id)
    own = row.proposed_by_user_id == by.user_id
    if own and not development_mode():
        raise NotAllowed("Someone other than whoever proposed a classification decides it")
    cleaned = _text(note, "note", MAX_TEXT)
    now = datetime.now(UTC)
    if approve:
        if policy_version_id is None:
            raise ClassificationRefused(
                "policy_version_id", "Cite the policy version this is approved under", invalid=True
            )
        version = db.get(CapitalizationPolicyVersion, policy_version_id)
        if version is None:
            raise ClassificationRefused("policy_version_id", "No such policy version", invalid=True)
        final = treatment or row.proposed_treatment
        percent = _percent(
            final,  # type: ignore[arg-type]
            capex_percent if treatment is not None else row.proposed_capex_percent,
        )
        if row.always_opex and final != "opex":
            raise ClassificationRefused(
                "always_opex",
                "A category proposed as always OpEx is approved as OpEx",
                invalid=True,
            )
        changed = (final, percent) != (row.proposed_treatment, row.proposed_capex_percent)
        if changed and cleaned is None:
            raise ClassificationRefused(
                "note", "Say why the treatment differs from the proposal", invalid=True
            )
        for earlier in db.scalars(
            select(CostClassification)
            .where(
                CostClassification.target_key == row.target_key,
                CostClassification.effective_from == row.effective_from,
                CostClassification.state == "approved",
            )
            .with_for_update()
        ):
            earlier.state = "superseded"
            earlier.superseded_at = now
            db.flush()
            _record(
                db,
                by,
                "classification.superseded",
                "cost_classification",
                earlier.id,
                by_classification=row.id,
            )
        row.treatment = final
        row.capex_percent = percent
        row.policy_version_id = policy_version_id
        row.state = "approved"
    else:
        if cleaned is None:
            raise ClassificationRefused("note", "Say why the proposal is rejected", invalid=True)
        row.state = "rejected"
    row.decision_note = cleaned
    row.decided_by = by.actor
    row.decided_by_user_id = by.user_id
    row.decided_at = now
    row.development_review = own
    db.flush()
    _record(
        db,
        by,
        "classification.approved" if approve else "classification.rejected",
        "cost_classification",
        row.id,
        target=row.target_key,
        treatment=row.treatment,
        capex_percent=row.capex_percent,
        policy_version_id=row.policy_version_id,
        changed_from_proposal=(row.treatment, row.capex_percent)
        != (row.proposed_treatment, row.proposed_capex_percent),
        development_review=own,
    )
    return row


def classifications(
    db: Session, states: Sequence[str] | None = None, target_key: str | None = None
) -> Sequence[CostClassification]:
    query = select(CostClassification)
    if states:
        query = query.where(CostClassification.state.in_(states))
    if target_key:
        query = query.where(CostClassification.target_key == target_key)
    return db.scalars(
        query.order_by(CostClassification.target_key, CostClassification.effective_from.desc())
    ).all()


# --- which classification applies ------------------------------------------------------------


@dataclass(frozen=True)
class WorkContext:
    """Where an hour of time sits: its project, issue, epic and work category, as known."""

    project_id: int | None = None
    issue_iid: int | None = None
    epic_group_id: int | None = None
    epic_iid: int | None = None
    category_id: int | None = None
    # The work item and its labels, for the label map (M29.2).
    item: Item | None = None

    def keys(self) -> list[tuple[TargetKind, str]]:
        """Candidate targets, most specific first."""
        out: list[tuple[TargetKind, str]] = []
        if self.project_id is not None and self.issue_iid is not None:
            out.append(("issue", f"issue:{self.project_id}:{self.issue_iid}"))
        if self.epic_group_id is not None and self.epic_iid is not None:
            out.append(("epic", f"epic:{self.epic_group_id}:{self.epic_iid}"))
        if self.project_id is not None:
            out.append(("project", f"project:{self.project_id}"))
        if self.category_id is not None:
            out.append(("category", f"category:{self.category_id}"))
        return out


@dataclass(frozen=True)
class Applied:
    """The treatment of a day's time and why. ``state`` is ``approved`` or ``pending``; pending
    time is never CapEx (``capex_percent`` 0, ``treatment`` None). ``proposed_id`` names the most
    specific proposal waiting for finance, if any.

    For time classified by labels (``source`` ``label`` or ``epic_label``), ``label_map_version_id``
    names the map version and ``policy_version_id`` the policy version it cites. ``label_source``
    is how the map in force saw the item's labels, classified or flagged, and ``labels`` the
    mapped labels behind it."""

    state: Literal["approved", "pending"]
    treatment: Treatment | None
    capex_percent: int
    source: Source | None
    classification_id: int | None
    policy_version_id: int | None
    phase: Phase | None
    phase_id: int | None
    proposed_id: int | None
    label_map_version_id: int | None = None
    label_source: work_items.Source | None = None
    labels: tuple[str, ...] = ()


def _latest(db: Session, key: str, day: date, state: str = "approved") -> CostClassification | None:
    return db.scalars(
        select(CostClassification)
        .where(
            CostClassification.target_key == key,
            CostClassification.state == state,
            CostClassification.effective_from <= day,
        )
        .order_by(CostClassification.effective_from.desc(), CostClassification.id.desc())
        .limit(1)
    ).first()


def phase_on(db: Session, project_id: int, day: date) -> ProjectPhase | None:
    return db.scalars(
        select(ProjectPhase)
        .where(ProjectPhase.project_id == project_id, ProjectPhase.effective_from <= day)
        .order_by(ProjectPhase.effective_from.desc())
        .limit(1)
    ).first()


def classify(db: Session, context: WorkContext, day: date, maps: Maps | None = None) -> Applied:
    """The classification that applies to time in ``context`` on ``day``: the first of a work
    category that is always OpEx; with a label map in force and a mapped label on the item or its
    epic, finance's issue classification, the item's label, finance's epic classification, the
    epic's label; otherwise the phase, then the most specific classification (ADR-0032). An item's
    conflicting labels leave its time pending unless finance classified the item; an epic's,
    unless finance classified the item or the epic."""
    phase = phase_on(db, context.project_id, day) if context.project_id is not None else None
    phase_name: Phase | None = phase.phase if phase else None  # type: ignore[assignment]
    phase_id = phase.id if phase else None
    in_force = (maps or Maps(db)).on(day) if context.item is not None else None
    resolved = context.item.resolve(in_force.entries) if context.item and in_force else None
    label_source = resolved.source if resolved else None
    labels = resolved.labels if resolved else ()

    def applied(row: CostClassification, source: Source) -> Applied:
        return Applied(
            "approved",
            row.treatment,  # type: ignore[arg-type]
            row.capex_percent,
            source,
            row.id,
            row.policy_version_id,
            phase_name,
            phase_id,
            None,
            label_source=label_source,
            labels=labels,
        )

    def pending(proposed_id: int | None) -> Applied:
        return Applied(
            "pending",
            None,
            0,
            None,
            None,
            None,
            phase_name,
            phase_id,
            proposed_id,
            label_source=label_source,
            labels=labels,
        )

    if context.category_id is not None:
        category = _latest(db, f"category:{context.category_id}", day)
        if category is not None and category.always_opex:
            return applied(category, "always_opex")
    if resolved is not None and in_force is not None and resolved.source in LABEL_PATH:
        candidates = [(k, key) for k, key in context.keys() if k in ("issue", "epic")]
        for candidate, key in candidates:
            row = _latest(db, key, day)
            if row is not None:
                return applied(row, candidate)
            # The item's own labels sit below finance's issue classification, above the epic.
            if candidate == "issue" and resolved.source in ("label", "conflict"):
                break
        if resolved.source in ("label", "epic_label"):
            return Applied(
                "approved",
                resolved.treatment,
                resolved.capex_percent or 0,
                resolved.source,
                None,
                in_force.policy_version_id,
                phase_name,
                phase_id,
                None,
                in_force.version_id,
                label_source,
                labels,
            )
        waiting = next(
            (w for _, key in candidates if (w := _latest(db, key, day, "proposed"))), None
        )
        return pending(waiting.id if waiting else None)
    if phase is not None and phase.phase in OPEX_PHASES:
        return Applied(
            "approved",
            "opex",
            0,
            "phase",
            None,
            None,
            phase_name,
            phase_id,
            None,
            label_source=label_source,
        )
    proposed_id: int | None = None
    for kind, key in context.keys():
        row = _latest(db, key, day)
        if row is not None:
            return applied(row, kind)
        if proposed_id is None:
            waiting = _latest(db, key, day, "proposed")
            proposed_id = waiting.id if waiting is not None else None
    return pending(proposed_id)


def context_of(db: Session, reference: str | None, category: str | None) -> WorkContext:
    """The work context of a reference and, or, a category key, as a line on it would have."""
    category_id: int | None = None
    key = (category or "").strip()
    if key:
        category_id = db.scalar(select(WorkCategory.id).where(WorkCategory.key == key))
        if category_id is None:
            raise ClassificationRefused("unknown_category", "No such work category", invalid=True)
    stripped = (reference or "").strip()
    if not stripped:
        return WorkContext(category_id=category_id)
    target = target_of(db, reference, None)
    if target.kind == "epic" and target.group_id is not None and target.iid is not None:
        return WorkContext(
            epic_group_id=target.group_id,
            epic_iid=target.iid,
            category_id=category_id,
            item=work_items.epic_item(db, stripped, target.group_id, target.iid),
        )
    epic = None
    item = None
    if target.kind == "issue":
        top = db.scalar(
            select(IssueContext.top_reference).where(
                IssueContext.project_id == target.project_id,
                IssueContext.issue_iid == target.iid,
                IssueContext.top_type.ilike("epic"),
            )
        )
        epic = epic_of(db, top)
        if target.project_id is not None and target.iid is not None:
            item = work_items.issue_item(db, stripped, target.project_id, target.iid)
    return WorkContext(
        project_id=target.project_id,
        issue_iid=target.iid if target.kind == "issue" else None,
        epic_group_id=epic[0] if epic else None,
        epic_iid=epic[1] if epic else None,
        category_id=category_id,
        item=item,
    )


def contexts(db: Session, lines: Sequence[TimesheetLine]) -> dict[int, WorkContext]:
    """Each timesheet line's work context, keyed by line id."""
    record_ids = [line.record_id for line in lines if line.record_id is not None]
    entry_ids = [line.time_entry_id for line in lines if line.time_entry_id is not None]
    rec = (
        {r.id: r for r in db.scalars(select(TimeRecord).where(TimeRecord.id.in_(record_ids)))}
        if record_ids
        else {}
    )
    ent = (
        {e.id: e for e in db.scalars(select(TimeEntry).where(TimeEntry.id.in_(entry_ids)))}
        if entry_ids
        else {}
    )
    categories = dict(db.execute(select(WorkCategory.key, WorkCategory.id)).all())
    issues: set[tuple[int, int]] = set()
    for r in rec.values():
        if r.target_kind == "issue" and r.project_id is not None and r.item_iid is not None:
            issues.add((r.project_id, r.item_iid))
    for e in ent.values():
        if e.issue_iid is not None:
            issues.add((e.project_id, e.issue_iid))
    epics: dict[tuple[int, int], tuple[int, int] | None] = {}
    if issues:
        for ctx in db.scalars(
            select(IssueContext).where(
                IssueContext.project_id.in_({p for p, _ in issues}),
                IssueContext.top_type.ilike("epic"),
            )
        ):
            if (ctx.project_id, ctx.issue_iid) in issues:
                epics[(ctx.project_id, ctx.issue_iid)] = epic_of(db, ctx.top_reference)
    out: dict[int, WorkContext] = {}
    for line in lines:
        category_id = categories.get(line.category) if line.category else None
        if line.record_id is not None and line.record_id in rec:
            r = rec[line.record_id]
            if r.target_kind == "epic":
                out[line.id] = WorkContext(
                    epic_group_id=r.group_id, epic_iid=r.item_iid, category_id=category_id
                )
                continue
            issue = r.item_iid if r.target_kind == "issue" else None
            epic = epics.get((r.project_id or 0, issue or 0)) if issue is not None else None
            out[line.id] = WorkContext(
                project_id=r.project_id,
                issue_iid=issue,
                epic_group_id=epic[0] if epic else None,
                epic_iid=epic[1] if epic else None,
                category_id=category_id,
            )
        elif line.time_entry_id is not None and line.time_entry_id in ent:
            e = ent[line.time_entry_id]
            epic = epics.get((e.project_id, e.issue_iid)) if e.issue_iid is not None else None
            out[line.id] = WorkContext(
                project_id=e.project_id,
                issue_iid=e.issue_iid,
                epic_group_id=epic[0] if epic else None,
                epic_iid=epic[1] if epic else None,
                category_id=category_id,
            )
        else:
            out[line.id] = WorkContext(category_id=category_id)
    for line_id, item in work_items.items(db, lines).items():
        out[line_id] = replace(out[line_id], item=item)
    return out


# --- review queue ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PendingTime:
    """Approved, unclassified time on one target: the most specific one it could be classified
    by. ``label`` is a reference or a category key."""

    target_key: str
    target_kind: TargetKind | None
    label: str
    minutes: int
    lines: int
    proposed_id: int | None


def approved_lines(db: Session, since: date, until: date) -> Sequence[TimesheetLine]:
    """Lines of approved timesheets worked from ``since`` to ``until``, leave excluded."""
    return db.scalars(
        select(TimesheetLine)
        .join(Timesheet, Timesheet.id == TimesheetLine.timesheet_id)
        .where(
            Timesheet.state == "approved",
            TimesheetLine.work_date >= since,
            TimesheetLine.work_date <= until,
            TimesheetLine.leave_type.is_(None),
        )
    ).all()


def pending_time(db: Session, since: date, until: date) -> list[PendingTime]:
    lines = approved_lines(db, since, until)
    found = contexts(db, lines)
    maps = Maps(db)
    totals: dict[str, list[object]] = {}
    for line in lines:
        context = found[line.id]
        result = classify(db, context, line.work_date, maps)
        if result.state != "pending":
            continue
        keys = context.keys()
        kind, key = keys[0] if keys else (None, "unknown")
        label = line.reference or line.category or "unknown"
        entry = totals.setdefault(key, [kind, label, 0, 0, result.proposed_id])
        entry[2] = int(entry[2]) + line.rounded_minutes  # type: ignore[call-overload]
        entry[3] = int(entry[3]) + 1  # type: ignore[call-overload]
    return sorted(
        (
            PendingTime(key, kind, label, minutes, count, proposed)  # type: ignore[arg-type]
            for key, (kind, label, minutes, count, proposed) in totals.items()
        ),
        key=lambda p: -p.minutes,
    )


def stale(db: Session) -> Sequence[CostClassification]:
    """Approved classifications citing a policy version that a later version has replaced."""
    cited = db.scalars(
        select(CostClassification).where(CostClassification.state == "approved")
    ).all()
    version_ids = {c.policy_version_id for c in cited if c.policy_version_id is not None}
    if not version_ids:
        return []
    rows = db.scalars(
        select(CapitalizationPolicyVersion).where(CapitalizationPolicyVersion.id.in_(version_ids))
    ).all()
    latest = dict(
        db.execute(
            select(
                CapitalizationPolicyVersion.policy_id, func.max(CapitalizationPolicyVersion.version)
            ).group_by(CapitalizationPolicyVersion.policy_id)
        ).all()
    )
    outdated = {v.id for v in rows if v.version < latest.get(v.policy_id, v.version)}
    return [c for c in cited if c.policy_version_id in outdated]


def labels(db: Session, rows: Sequence[CostClassification]) -> dict[int, str]:
    """Each classification's target as a reference or category key."""
    project_ids = {r.project_id for r in rows if r.project_id is not None}
    group_ids = {r.group_id for r in rows if r.group_id is not None}
    category_ids = {r.category_id for r in rows if r.category_id is not None}
    paths = (
        dict(
            db.execute(
                select(GitLabProject.id, GitLabProject.path_with_namespace).where(
                    GitLabProject.id.in_(project_ids)
                )
            ).all()
        )
        if project_ids
        else {}
    )
    groups = (
        dict(
            db.execute(
                select(GitLabGroup.id, GitLabGroup.full_path).where(GitLabGroup.id.in_(group_ids))
            ).all()
        )
        if group_ids
        else {}
    )
    keys = (
        dict(
            db.execute(
                select(WorkCategory.id, WorkCategory.key).where(WorkCategory.id.in_(category_ids))
            ).all()
        )
        if category_ids
        else {}
    )
    out: dict[int, str] = {}
    for r in rows:
        if r.target_kind == "project":
            out[r.id] = paths.get(r.project_id or 0, "?")
        elif r.target_kind == "issue":
            out[r.id] = f"{paths.get(r.project_id or 0, '?')}#{r.item_iid}"
        elif r.target_kind == "epic":
            out[r.id] = f"{groups.get(r.group_id or 0, '?')}&{r.item_iid}"
        else:
            out[r.id] = keys.get(r.category_id or 0, "?")
    return out
