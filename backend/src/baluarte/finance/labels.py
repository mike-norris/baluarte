"""The label map: which of the organization's labels mean CapEx, OpEx or a mixed share
(M29.1, ADR-0032, docs/LABOR_COST.md#label-map-m29).

Finance proposes a version citing a capitalization policy version; another finance user approves
or rejects it (in development mode one may decide one's own, recorded as
``development_review``). Changes are audited as ``label_map.*``.

``resolve`` says how labels classify a work item: its own mapped label, else its epic's.
``coverage`` applies a map, approved or not, to approved time, so finance sees what it would
classify and what it leaves flagged before approving it.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from baluarte import audit
from baluarte.db.models import CapitalizationPolicyVersion, LabelMapEntry, LabelMapVersion
from baluarte.finance import locks
from baluarte.finance.classification import (
    ClassificationRefused,
    NotAllowed,
    UnknownRecord,
    approved_lines,
)
from baluarte.finance.work_items import (
    CLASSIFIED,
    EPIC_FLAGS,
    SOURCES,
    Entry,
    Map,
    Source,
    Treatment,
    items,
)
from baluarte.policy.changes import Actor
from baluarte.settings import development_mode

MAX_ENTRIES = 500
MAX_LABEL = 255
MAX_TEXT = 4000
# Flagged items and epics listed in a coverage report, most hours first.
LIST_LIMIT = 200

# --- versions -------------------------------------------------------------------------------


@dataclass(frozen=True)
class EntryIn:
    label: str
    treatment: Treatment
    capex_percent: int | None = None


def _record(db: Session, by: Actor, action: str, ident: int, **details: object) -> None:
    audit.record(
        db,
        actor=by.actor,
        action=action,
        resource_type="label_map_version",
        resource_id=str(ident),
        details=details,
    )


def _text(value: str | None, field_name: str, *, required: bool = False) -> str | None:
    cleaned = (value or "").strip()
    if required and not cleaned:
        raise ClassificationRefused(field_name, f"Give a {field_name}", invalid=True)
    if len(cleaned) > MAX_TEXT:
        raise ClassificationRefused(
            field_name, f"The {field_name} is at most {MAX_TEXT} characters", invalid=True
        )
    return cleaned or None


def _percent(treatment: Treatment, capex_percent: int | None, label: str) -> int:
    if treatment == "capex":
        return 100
    if treatment == "opex":
        return 0
    if capex_percent is None or not 1 <= capex_percent <= 99:
        raise ClassificationRefused(
            "capex_percent",
            f"{label}: a mixed share gives a CapEx percentage from 1 to 99",
            invalid=True,
        )
    return capex_percent


def entries_of(rows: Sequence[EntryIn]) -> dict[str, Entry]:
    """A map from what was typed: labels trimmed, unique ignoring case. Raises when invalid."""
    if not rows:
        raise ClassificationRefused("entries", "Map at least one label", invalid=True)
    if len(rows) > MAX_ENTRIES:
        raise ClassificationRefused(
            "entries", f"A map holds at most {MAX_ENTRIES} labels", invalid=True
        )
    out: dict[str, Entry] = {}
    for row in rows:
        label = row.label.strip()
        if not label or len(label) > MAX_LABEL:
            raise ClassificationRefused(
                "label", f"A label is 1 to {MAX_LABEL} characters", invalid=True
            )
        key = label.lower()
        if key in out:
            raise ClassificationRefused(
                "label", f"{label} is in the map twice (case is ignored)", invalid=True
            )
        out[key] = Entry(label, row.treatment, _percent(row.treatment, row.capex_percent, label))
    return out


def versions(db: Session, states: Sequence[str] | None = None) -> Sequence[LabelMapVersion]:
    """Label map versions, newest first."""
    query = select(LabelMapVersion).order_by(LabelMapVersion.version.desc())
    if states:
        query = query.where(LabelMapVersion.state.in_(states))
    return db.scalars(query).all()


def propose(
    db: Session,
    rows: Sequence[EntryIn],
    effective_from: date,
    policy_version_id: int,
    rationale: str,
    by: Actor,
) -> LabelMapVersion:
    mapped = entries_of(rows)
    cleaned = _text(rationale, "rationale", required=True)
    locks.check_open(db, effective_from, "A label map")
    if db.get(CapitalizationPolicyVersion, policy_version_id) is None:
        raise ClassificationRefused("policy_version_id", "No such policy version", invalid=True)
    if db.scalar(select(LabelMapVersion.id).where(LabelMapVersion.state == "proposed")):
        raise ClassificationRefused(
            "already_proposed", "A label map is waiting for finance; decide or withdraw it first"
        )
    number = (db.scalar(select(func.max(LabelMapVersion.version))) or 0) + 1
    version = LabelMapVersion(
        version=number,
        effective_from=effective_from,
        policy_version_id=policy_version_id,
        rationale=cleaned,
        proposed_by=by.actor,
        proposed_by_user_id=by.user_id,
    )
    db.add(version)
    db.flush()
    for key, entry in sorted(mapped.items()):
        db.add(
            LabelMapEntry(
                version_id=version.id,
                label=entry.label,
                label_key=key,
                treatment=entry.treatment,
                capex_percent=entry.capex_percent,
            )
        )
    db.flush()
    _record(
        db,
        by,
        "label_map.proposed",
        version.id,
        version=number,
        effective_from=effective_from.isoformat(),
        policy_version_id=policy_version_id,
        labels=len(mapped),
    )
    return version


def _open(db: Session, version_id: int) -> LabelMapVersion:
    row = db.get(LabelMapVersion, version_id, with_for_update=True)
    if row is None:
        raise UnknownRecord
    if row.state != "proposed":
        raise ClassificationRefused("not_proposed", "Only a map waiting for finance can change")
    return row


def _decided(row: LabelMapVersion, state: str, by: Actor, at: datetime) -> None:
    row.state = state
    row.decided_by = by.actor
    row.decided_by_user_id = by.user_id
    row.decided_at = at


def withdraw(db: Session, version_id: int, by: Actor) -> LabelMapVersion:
    row = _open(db, version_id)
    if row.proposed_by_user_id != by.user_id:
        raise NotAllowed("Only whoever proposed a label map withdraws it")
    _decided(row, "withdrawn", by, datetime.now(UTC))
    db.flush()
    _record(db, by, "label_map.withdrawn", row.id, version=row.version)
    return row


def decide(
    db: Session, version_id: int, approve: bool, note: str | None, by: Actor
) -> LabelMapVersion:
    row = _open(db, version_id)
    own = row.proposed_by_user_id == by.user_id
    if own and not development_mode():
        raise NotAllowed("Someone other than whoever proposed a label map decides it")
    cleaned = _text(note, "note")
    now = datetime.now(UTC)
    if approve:
        locks.check_open(db, row.effective_from, "A label map")
        for earlier in db.scalars(
            select(LabelMapVersion)
            .where(
                LabelMapVersion.effective_from == row.effective_from,
                LabelMapVersion.state == "approved",
            )
            .with_for_update()
        ):
            earlier.state = "superseded"
            earlier.superseded_at = now
            db.flush()
            _record(db, by, "label_map.superseded", earlier.id, by_version=row.version)
    elif cleaned is None:
        raise ClassificationRefused("note", "Say why the map is rejected", invalid=True)
    _decided(row, "approved" if approve else "rejected", by, now)
    row.decision_note = cleaned
    row.development_review = own
    db.flush()
    _record(
        db,
        by,
        "label_map.approved" if approve else "label_map.rejected",
        row.id,
        version=row.version,
        development_review=own,
    )
    return row


# --- coverage -------------------------------------------------------------------------------


@dataclass
class Flagged:
    """An item or epic the map leaves unclassified, with the time on it."""

    reference: str
    title: str | None
    source: Source
    labels: tuple[str, ...] = ()
    minutes: int = 0
    lines: int = 0


@dataclass
class Coverage:
    since: date
    until: date
    # Approved time on epics, issues and merge requests, which labels can classify.
    item_minutes: int = 0
    # Approved time on a project or a work category alone, which labels never classify.
    other_minutes: int = 0
    minutes: dict[str, int] = field(default_factory=lambda: dict.fromkeys(SOURCES, 0))
    items: list[Flagged] = field(default_factory=list)
    epics: list[Flagged] = field(default_factory=list)
    # Labels in the map that no item or epic with time carries.
    unused: list[str] = field(default_factory=list)


def _most_time(flags: Iterable[Flagged]) -> list[Flagged]:
    return sorted(flags, key=lambda f: (-f.minutes, f.reference))[:LIST_LIMIT]


def coverage(db: Session, mapped: Map, since: date, until: date) -> Coverage:
    """What ``mapped`` would classify of the approved time worked from ``since`` to ``until``."""
    lines = approved_lines(db, since, until)
    found = items(db, lines)
    report = Coverage(since, until)
    flagged: dict[str, Flagged] = {}
    flagged_epics: dict[str, Flagged] = {}
    seen: set[str] = set()
    for line in lines:
        item = found.get(line.id)
        if item is None:
            report.other_minutes += line.rounded_minutes
            continue
        for labels in (item.labels, item.epic_labels, item.via_labels):
            if isinstance(labels, tuple):
                seen.update(label.lower() for label in labels)
        result = item.resolve(mapped)
        report.item_minutes += line.rounded_minutes
        report.minutes[result.source] += line.rounded_minutes
        if result.source in CLASSIFIED:
            continue
        epic_reference = item.reference if item.is_epic else item.epic_reference
        epic_title = item.title if item.is_epic else item.epic_title
        if (item.is_epic or result.source in EPIC_FLAGS) and epic_reference is not None:
            epic_flag = flagged_epics.setdefault(
                epic_reference,
                Flagged(epic_reference, epic_title, result.source, result.labels),
            )
            epic_flag.minutes += line.rounded_minutes
            epic_flag.lines += 1
        flag = flagged.setdefault(
            item.reference, Flagged(item.reference, item.title, result.source, result.labels)
        )
        flag.minutes += line.rounded_minutes
        flag.lines += 1
    report.items = _most_time(flagged.values())
    report.epics = _most_time(flagged_epics.values())
    report.unused = sorted(e.label for key, e in mapped.items() if key not in seen)
    return report
