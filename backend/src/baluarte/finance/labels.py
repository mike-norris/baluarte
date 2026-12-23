"""The label map: which of the organization's labels mean CapEx, OpEx or a mixed share
(M29.1, ADR-0032, docs/LABOR_COST.md#label-map-m29).

Finance proposes a version citing a capitalization policy version; another finance user approves
or rejects it (in development mode one may decide one's own, recorded as
``development_review``). Changes are audited as ``label_map.*``.

``resolve`` says how labels classify a work item: its own mapped label, else its epic's.
``coverage`` applies a map, approved or not, to approved time, so finance sees what it would
classify and what it leaves flagged before approving it.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Literal, get_args

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from baluarte import audit
from baluarte.db.models import (
    CapitalizationPolicyVersion,
    EpicContext,
    IssueContext,
    LabelMapEntry,
    LabelMapVersion,
    TimeEntry,
    TimeRecord,
    TimesheetLine,
)
from baluarte.finance import locks
from baluarte.finance.classification import (
    ClassificationRefused,
    NotAllowed,
    Treatment,
    UnknownRecord,
    approved_lines,
    epic_of,
)
from baluarte.policy.changes import Actor
from baluarte.settings import development_mode

MAX_ENTRIES = 500
MAX_LABEL = 255
MAX_TEXT = 4000
# Flagged items and epics listed in a coverage report, most hours first.
LIST_LIMIT = 200

# How labels classify a work item's time:
# - label: the item's own mapped label;
# - epic_label: the item has none, its epic's mapped label;
# - conflict: the item's labels map to different treatments;
# - epic_conflict: the item has none, its epic's labels conflict;
# - epic_unclassified: neither the item nor its epic has a mapped label;
# - epic_unknown: the item has none, and its epic's labels have not been read;
# - no_epic: the item has none and sits under no epic;
# - not_read: the item's own labels have not been read yet.
Source = Literal[
    "label",
    "epic_label",
    "conflict",
    "epic_conflict",
    "epic_unclassified",
    "epic_unknown",
    "no_epic",
    "not_read",
]
SOURCES: tuple[Source, ...] = get_args(Source)
CLASSIFIED: frozenset[Source] = frozenset({"label", "epic_label"})
EPIC_FLAGS: frozenset[Source] = frozenset({"epic_conflict", "epic_unclassified", "epic_unknown"})


@dataclass(frozen=True)
class Entry:
    label: str
    treatment: Treatment
    capex_percent: int


# A map, keyed by the label in lower case.
Map = Mapping[str, Entry]


@dataclass(frozen=True)
class Match:
    """What a set of labels says: ``mapped`` with the treatment, ``conflict``, or ``none``."""

    kind: Literal["mapped", "conflict", "none"]
    treatment: Treatment | None = None
    capex_percent: int | None = None
    labels: tuple[str, ...] = ()


def match(entries: Map, labels: Iterable[str]) -> Match:
    """The treatment ``labels`` map to. Labels the map does not name are ignored; labels mapping
    to different treatments (or different mixed shares) conflict."""
    found = sorted(
        (entries[key] for key in {lbl.lower() for lbl in labels} & entries.keys()),
        key=lambda e: e.label,
    )
    if not found:
        return Match("none")
    kinds = {(e.treatment, e.capex_percent) for e in found}
    names = tuple(e.label for e in found)
    if len(kinds) > 1:
        return Match("conflict", labels=names)
    treatment, percent = kinds.pop()
    return Match("mapped", treatment, percent, names)


class Unread:
    """Labels that have not been read."""


UNREAD = Unread()


@dataclass(frozen=True)
class Resolved:
    source: Source
    treatment: Treatment | None = None
    capex_percent: int | None = None
    labels: tuple[str, ...] = ()


def resolve(
    entries: Map,
    item_labels: Sequence[str] | Unread,
    epic_labels: Sequence[str] | Unread | None,
) -> Resolved:
    """How labels classify a work item. ``epic_labels`` is None when the item sits under no epic,
    and ``UNREAD`` when the epic is known but its labels are not."""
    if isinstance(item_labels, Unread):
        return Resolved("not_read")
    own = match(entries, item_labels)
    if own.kind == "mapped":
        return Resolved("label", own.treatment, own.capex_percent, own.labels)
    if own.kind == "conflict":
        return Resolved("conflict", labels=own.labels)
    if epic_labels is None:
        return Resolved("no_epic")
    if isinstance(epic_labels, Unread):
        return Resolved("epic_unknown")
    epic = match(entries, epic_labels)
    if epic.kind == "mapped":
        return Resolved("epic_label", epic.treatment, epic.capex_percent, epic.labels)
    if epic.kind == "conflict":
        return Resolved("epic_conflict", labels=epic.labels)
    return Resolved("epic_unclassified")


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


def entries(db: Session, version_ids: Sequence[int]) -> dict[int, list[LabelMapEntry]]:
    """Each version's entries, by label."""
    out: dict[int, list[LabelMapEntry]] = {i: [] for i in version_ids}
    if version_ids:
        for row in db.scalars(
            select(LabelMapEntry)
            .where(LabelMapEntry.version_id.in_(version_ids))
            .order_by(LabelMapEntry.label_key)
        ):
            out[row.version_id].append(row)
    return out


def as_map(rows: Sequence[LabelMapEntry]) -> dict[str, Entry]:
    return {
        r.label_key: Entry(r.label, r.treatment, r.capex_percent)  # type: ignore[arg-type]
        for r in rows
    }


def in_force(db: Session, day: date) -> LabelMapVersion | None:
    """The approved version in force on ``day``."""
    return db.scalars(
        select(LabelMapVersion)
        .where(LabelMapVersion.state == "approved", LabelMapVersion.effective_from <= day)
        .order_by(LabelMapVersion.effective_from.desc())
        .limit(1)
    ).first()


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


@dataclass(frozen=True)
class _Item:
    reference: str
    title: str | None
    labels: tuple[str, ...] | Unread
    epic_reference: str | None
    epic_key: tuple[int, int] | None
    # Time recorded on the epic itself.
    is_epic: bool = False


def _epic_reference(ctx: IssueContext | None) -> str | None:
    """The epic an issue sits under, as GitLab gives it."""
    if ctx is None or (ctx.top_type or "").lower() != "epic":
        return None
    return ctx.top_reference or None


def _items(db: Session, lines: Sequence[TimesheetLine]) -> dict[int, _Item]:
    """The work item of each line with one (an epic, issue or merge request), by line id."""
    record_ids = [ln.record_id for ln in lines if ln.record_id is not None]
    entry_ids = [ln.time_entry_id for ln in lines if ln.time_entry_id is not None]
    records = (
        {r.id: r for r in db.scalars(select(TimeRecord).where(TimeRecord.id.in_(record_ids)))}
        if record_ids
        else {}
    )
    logs = (
        {e.id: e for e in db.scalars(select(TimeEntry).where(TimeEntry.id.in_(entry_ids)))}
        if entry_ids
        else {}
    )
    issues: set[tuple[int, int]] = set()
    epic_keys: set[tuple[int, int]] = set()
    for r in records.values():
        if r.target_kind == "issue" and r.project_id is not None and r.item_iid is not None:
            issues.add((r.project_id, r.item_iid))
        if r.target_kind == "epic" and r.group_id is not None and r.item_iid is not None:
            epic_keys.add((r.group_id, r.item_iid))
    for e in logs.values():
        if e.issue_iid is not None:
            issues.add((e.project_id, e.issue_iid))
    contexts: dict[tuple[int, int], IssueContext] = {}
    if issues:
        for row in db.scalars(
            select(IssueContext).where(IssueContext.project_id.in_({p for p, _ in issues}))
        ):
            if (row.project_id, row.issue_iid) in issues:
                contexts[(row.project_id, row.issue_iid)] = row
    tops: dict[str, tuple[int, int] | None] = {}
    for row in contexts.values():
        top = _epic_reference(row)
        if top is not None:
            if top not in tops:
                tops[top] = epic_of(db, top)
            key = tops[top]
            if key is not None:
                epic_keys.add(key)
    epics = _epics(db, epic_keys)

    def under(ctx: IssueContext | None) -> tuple[str | None, tuple[int, int] | None]:
        top = _epic_reference(ctx)
        return (top, tops.get(top)) if top is not None else (None, None)

    out: dict[int, _Item] = {}
    for line in lines:
        reference = line.reference or "?"
        if line.record_id in records:
            r = records[line.record_id]
            if r.target_kind == "epic" and r.group_id is not None and r.item_iid is not None:
                epic = epics.get((r.group_id, r.item_iid))
                out[line.id] = _Item(
                    reference,
                    epic.title if epic else None,
                    tuple(epic.labels) if epic else UNREAD,
                    None,
                    None,
                    is_epic=True,
                )
            elif r.target_kind == "issue" and r.project_id is not None and r.item_iid is not None:
                ctx = contexts.get((r.project_id, r.item_iid))
                top, key = under(ctx)
                out[line.id] = _Item(
                    reference,
                    ctx.title if ctx else None,
                    tuple(ctx.labels) if ctx else UNREAD,
                    top,
                    key,
                )
            elif r.target_kind == "merge_request":
                out[line.id] = _Item(reference, None, UNREAD, None, None)
        elif line.time_entry_id in logs:
            e = logs[line.time_entry_id]
            if e.issue_iid is not None:
                ctx = contexts.get((e.project_id, e.issue_iid))
                top, key = under(ctx)
                labels = tuple(ctx.labels) if ctx else tuple(e.labels)
                out[line.id] = _Item(reference, ctx.title if ctx else None, labels, top, key)
            elif e.merge_request_iid is not None:
                out[line.id] = _Item(reference, None, tuple(e.labels), None, None)
    return out


def _epics(db: Session, keys: set[tuple[int, int]]) -> dict[tuple[int, int], EpicContext]:
    if not keys:
        return {}
    return {
        (row.group_id, row.epic_iid): row
        for row in db.scalars(
            select(EpicContext).where(EpicContext.group_id.in_({g for g, _ in keys}))
        )
        if (row.group_id, row.epic_iid) in keys
    }


def _most_time(flags: Iterable[Flagged]) -> list[Flagged]:
    return sorted(flags, key=lambda f: (-f.minutes, f.reference))[:LIST_LIMIT]


def coverage(db: Session, mapped: Map, since: date, until: date) -> Coverage:
    """What ``mapped`` would classify of the approved time worked from ``since`` to ``until``."""
    lines = approved_lines(db, since, until)
    items = _items(db, lines)
    epic_rows = _epics(db, {i.epic_key for i in items.values() if i.epic_key is not None})
    report = Coverage(since, until)
    flagged: dict[str, Flagged] = {}
    flagged_epics: dict[str, Flagged] = {}
    seen: set[str] = set()
    for line in lines:
        item = items.get(line.id)
        if item is None:
            report.other_minutes += line.rounded_minutes
            continue
        epic_labels: Sequence[str] | Unread | None = None
        epic_title: str | None = None
        if item.epic_reference is not None:
            epic = epic_rows.get(item.epic_key) if item.epic_key else None
            epic_labels = tuple(epic.labels) if epic else UNREAD
            epic_title = epic.title if epic else None
        if not isinstance(item.labels, Unread):
            seen.update(label.lower() for label in item.labels)
        if isinstance(epic_labels, tuple):
            seen.update(label.lower() for label in epic_labels)
        result = resolve(mapped, item.labels, epic_labels)
        if item.is_epic and result.source in ("no_epic", "not_read"):
            # An epic's own labels: unmapped, or not read yet.
            source: Source = "epic_unclassified" if result.source == "no_epic" else "epic_unknown"
            result = Resolved(source)
        report.item_minutes += line.rounded_minutes
        report.minutes[result.source] += line.rounded_minutes
        if result.source in CLASSIFIED:
            continue
        epic_reference = item.reference if item.is_epic else item.epic_reference
        if item.is_epic:
            epic_title = item.title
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
