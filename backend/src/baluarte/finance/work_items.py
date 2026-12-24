"""The work item behind each timesheet line, its labels and its epic's, and how a label map
classifies them (ADR-0032, docs/LABOR_COST.md#label-map-m29).

``items`` gathers, for each line on an epic, issue or merge request, the labels last read for it
and for its epic. A merge request with no mapped label follows the lowest-numbered issue of its
project it closes. ``resolve`` applies a map to those labels.
"""

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date
from typing import Literal, Protocol, get_args

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from baluarte.db.models import (
    EpicContext,
    GitLabGroup,
    IssueContext,
    LabelMapEntry,
    LabelMapVersion,
    MergeRequestContext,
    TimeEntry,
    TimeRecord,
)

Treatment = Literal["capex", "opex", "mixed"]

# An epic reference as GitLab gives it for an issue's top-level ancestor: group&5, or group#5 for
# epics that are work items.
_EPIC_REFERENCE = re.compile(r"^(?P<path>[^#&!\s]+)[&#](?P<iid>\d+)$")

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

    def __repr__(self) -> str:
        return "UNREAD"


UNREAD = Unread()
Labels = tuple[str, ...] | Unread


@dataclass(frozen=True)
class Resolved:
    source: Source
    treatment: Treatment | None = None
    capex_percent: int | None = None
    labels: tuple[str, ...] = ()


def _own(entries: Map, labels: Sequence[str]) -> Resolved | None:
    """What an item's own labels decide: a mapped label, a conflict, or nothing."""
    own = match(entries, labels)
    if own.kind == "mapped":
        return Resolved("label", own.treatment, own.capex_percent, own.labels)
    if own.kind == "conflict":
        return Resolved("conflict", labels=own.labels)
    return None


def resolve(
    entries: Map,
    item_labels: Sequence[str] | Unread,
    epic_labels: Sequence[str] | Unread | None,
    *,
    via_labels: Sequence[str] | Unread | None = None,
    is_epic: bool = False,
) -> Resolved:
    """How labels classify a work item. ``epic_labels`` is None when the item sits under no epic,
    and ``UNREAD`` when the epic is known but its labels are not. ``via_labels``, for a merge
    request, are the labels of the issue it closes, which stand in when it has no mapped label of
    its own; the epic is then that issue's. ``is_epic`` marks time recorded on an epic itself."""
    if via_labels is not None:
        own = None if isinstance(item_labels, Unread) else _own(entries, item_labels)
        return own or resolve(entries, via_labels, epic_labels)
    if isinstance(item_labels, Unread):
        return Resolved("epic_unknown" if is_epic else "not_read")
    own = _own(entries, item_labels)
    if own is not None:
        return own
    if is_epic:
        return Resolved("epic_unclassified")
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


# --- the map in force -----------------------------------------------------------------------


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


@dataclass(frozen=True)
class InForce:
    """An approved map version and its entries."""

    version_id: int
    policy_version_id: int
    entries: Mapping[str, Entry]


class Maps:
    """The map in force on each day, looked up once per version."""

    def __init__(self, db: Session) -> None:
        self._db = db
        self._versions: list[LabelMapVersion] | None = None
        self._loaded: dict[int, InForce] = {}

    def on(self, day: date) -> InForce | None:
        if self._versions is None:
            self._versions = list(
                self._db.scalars(
                    select(LabelMapVersion)
                    .where(LabelMapVersion.state == "approved")
                    .order_by(LabelMapVersion.effective_from.desc())
                )
            )
        version = next((v for v in self._versions if v.effective_from <= day), None)
        if version is None:
            return None
        if version.id not in self._loaded:
            self._loaded[version.id] = InForce(
                version.id,
                version.policy_version_id,
                as_map(entries(self._db, [version.id])[version.id]),
            )
        return self._loaded[version.id]


# --- work items -----------------------------------------------------------------------------


def epic_of(db: Session, reference: str | None) -> tuple[int, int] | None:
    """The (group id, iid) of an epic reference such as ``group&5``, when the group is known."""
    found = _EPIC_REFERENCE.match((reference or "").strip())
    if found is None:
        return None
    group = db.scalar(
        select(GitLabGroup.id)
        .where(func.lower(GitLabGroup.full_path) == found["path"].lower())
        .limit(1)
    )
    return (group, int(found["iid"])) if group is not None else None


@dataclass(frozen=True)
class Item:
    """The work item of a line and what is known of its labels.

    For a merge request, ``issue_iid`` and ``via_labels`` name the issue it closes, when known,
    and the epic is that issue's."""

    reference: str
    title: str | None
    project_id: int | None
    issue_iid: int | None
    labels: Labels
    epic_reference: str | None = None
    epic_key: tuple[int, int] | None = None
    epic_title: str | None = None
    epic_labels: Labels | None = None
    via_labels: Labels | None = None
    is_epic: bool = False

    def resolve(self, mapped: Map) -> Resolved:
        return resolve(
            mapped,
            self.labels,
            self.epic_labels,
            via_labels=self.via_labels,
            is_epic=self.is_epic,
        )


def _epic_reference(ctx: IssueContext | None) -> str | None:
    """The epic an issue sits under, as GitLab gives it."""
    if ctx is None or (ctx.top_type or "").lower() != "epic":
        return None
    return ctx.top_reference or None


class Sourced(Protocol):
    """A line of time as ``items`` reads it: a timesheet line, or a time log standing in."""

    @property
    def id(self) -> int: ...
    @property
    def reference(self) -> str | None: ...
    @property
    def record_id(self) -> int | None: ...
    @property
    def time_entry_id(self) -> int | None: ...


def items(db: Session, lines: Sequence[Sourced]) -> dict[int, Item]:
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
    merge_requests: set[tuple[int, int]] = set()
    for r in records.values():
        if r.target_kind == "merge_request" and r.project_id is not None and r.item_iid:
            merge_requests.add((r.project_id, r.item_iid))
    for e in logs.values():
        if e.issue_iid is None and e.merge_request_iid is not None:
            merge_requests.add((e.project_id, e.merge_request_iid))
    closes: dict[tuple[int, int], int] = {}
    mr_labels: dict[tuple[int, int], tuple[str, ...]] = {}
    if merge_requests:
        for row in db.scalars(
            select(MergeRequestContext).where(
                MergeRequestContext.project_id.in_({p for p, _ in merge_requests})
            )
        ):
            key = (row.project_id, row.merge_request_iid)
            if key not in merge_requests:
                continue
            if row.closes_issue_iids:
                closes[key] = min(row.closes_issue_iids)
            if row.labels is not None:
                mr_labels[key] = tuple(row.labels)
    issues: set[tuple[int, int]] = {(p, i) for (p, _), i in closes.items()}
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
        for issue in db.scalars(
            select(IssueContext).where(IssueContext.project_id.in_({p for p, _ in issues}))
        ):
            if (issue.project_id, issue.issue_iid) in issues:
                contexts[(issue.project_id, issue.issue_iid)] = issue
    tops: dict[str, tuple[int, int] | None] = {}
    for ctx in contexts.values():
        top = _epic_reference(ctx)
        if top is not None and top not in tops:
            found = epic_of(db, top)
            tops[top] = found
            if found is not None:
                epic_keys.add(found)
    epics: dict[tuple[int, int], EpicContext] = {}
    if epic_keys:
        for epic_row in db.scalars(
            select(EpicContext).where(EpicContext.group_id.in_({g for g, _ in epic_keys}))
        ):
            if (epic_row.group_id, epic_row.epic_iid) in epic_keys:
                epics[(epic_row.group_id, epic_row.epic_iid)] = epic_row

    def issue_of(reference: str, project_id: int, iid: int, fallback: Sequence[str] | None) -> Item:
        """An issue, with its labels as last read (or as logged, ``fallback``) and its epic."""
        ctx = contexts.get((project_id, iid))
        labels: Labels
        if ctx is not None:
            labels = tuple(ctx.labels)
        elif fallback is not None:
            labels = tuple(fallback)
        else:
            labels = UNREAD
        top = _epic_reference(ctx)
        key = tops.get(top) if top is not None else None
        epic = epics.get(key) if key is not None else None
        return _issue(reference, project_id, iid, ctx, labels, key, epic)

    def merge_request_of(reference: str, project_id: int, iid: int, logged: Labels) -> Item:
        """A merge request, labelled as last read else as logged; with no mapped label, the issue
        it closes stands in."""
        labels = mr_labels.get((project_id, iid), logged)
        issue = closes.get((project_id, iid))
        if issue is None:
            return Item(reference, None, project_id, None, labels)
        closed = issue_of(reference, project_id, issue, None)
        return replace(closed, title=None, labels=labels, via_labels=closed.labels)

    out: dict[int, Item] = {}
    for line in lines:
        reference = line.reference or "?"
        if line.record_id is not None and line.record_id in records:
            r = records[line.record_id]
            if r.target_kind == "epic" and r.group_id is not None and r.item_iid is not None:
                epic_key = (r.group_id, r.item_iid)
                out[line.id] = _epic(reference, epic_key, epics.get(epic_key))
            elif r.target_kind == "issue" and r.project_id is not None and r.item_iid is not None:
                out[line.id] = issue_of(reference, r.project_id, r.item_iid, None)
            elif r.target_kind == "merge_request" and r.project_id is not None and r.item_iid:
                out[line.id] = merge_request_of(reference, r.project_id, r.item_iid, UNREAD)
        elif line.time_entry_id is not None and line.time_entry_id in logs:
            e = logs[line.time_entry_id]
            if e.issue_iid is not None:
                out[line.id] = issue_of(reference, e.project_id, e.issue_iid, e.labels)
            elif e.merge_request_iid is not None:
                out[line.id] = merge_request_of(
                    reference, e.project_id, e.merge_request_iid, tuple(e.labels)
                )
    return out


def _issue(
    reference: str,
    project_id: int,
    iid: int,
    ctx: IssueContext | None,
    labels: Labels,
    epic_key: tuple[int, int] | None,
    epic: EpicContext | None,
) -> Item:
    top = _epic_reference(ctx)
    epic_labels: Labels | None = None
    if top is not None:
        epic_labels = tuple(epic.labels) if epic else UNREAD
    return Item(
        reference,
        ctx.title if ctx else None,
        project_id,
        iid,
        labels,
        epic_reference=top,
        epic_key=epic_key,
        epic_title=epic.title if epic else None,
        epic_labels=epic_labels,
    )


def _epic(reference: str, key: tuple[int, int], epic: EpicContext | None) -> Item:
    return Item(
        reference,
        epic.title if epic else None,
        None,
        None,
        tuple(epic.labels) if epic else UNREAD,
        epic_key=key,
        is_epic=True,
    )


def issue_item(db: Session, reference: str, project_id: int, iid: int) -> Item:
    """One issue as a line on it would see it: its labels as last read and its epic's."""
    ctx = db.get(IssueContext, (project_id, iid))
    top = _epic_reference(ctx)
    key = epic_of(db, top) if top is not None else None
    epic = db.get(EpicContext, key) if key is not None else None
    return _issue(reference, project_id, iid, ctx, tuple(ctx.labels) if ctx else UNREAD, key, epic)


def epic_item(db: Session, reference: str, group_id: int, iid: int) -> Item:
    """One epic, for time recorded on it."""
    return _epic(reference, (group_id, iid), db.get(EpicContext, (group_id, iid)))
