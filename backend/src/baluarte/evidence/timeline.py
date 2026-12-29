"""A repository's settings timeline (roadmap M32.2, ADR-0035).

Observations are stored only when what was read changes, so each successful read of a setting
that differs from the one before it is a change Baluarte saw. It happened after the last
collection that still read the old value and before the read that saw the new one; webhook
deliveries received in between narrow that further. Who made the change is not known: GitHub
Free and Bitbucket Free have no audit log Baluarte can read.
"""

import json
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from baluarte.db.models import CollectionRun, GitLabProject, Observation, WebhookDelivery
from baluarte.evidence.snapshots import SETTINGS_SOURCES, SOURCE_FAMILIES

# Differences listed per change; the rest are counted.
MAX_DIFFERENCES = 20
# Characters of one value shown.
MAX_VALUE = 200
# Changes returned, newest first.
MAX_CHANGES = 100
# Webhook deliveries listed per change.
MAX_DELIVERIES = 20
_FINISHED = ("succeeded", "partial")


@dataclass(frozen=True)
class Difference:
    path: str
    before: str | None
    after: str | None


@dataclass(frozen=True)
class Delivery:
    event: str
    action: str | None
    received_at: datetime


@dataclass(frozen=True)
class SettingChange:
    source: str
    before_id: int
    after_id: int
    before_digest: str | None
    after_digest: str | None
    # The change happened after ``last_seen_at`` and no later than ``seen_at``.
    last_seen_at: datetime
    seen_at: datetime
    differences: list[Difference]
    more: int
    deliveries: list[Delivery]


def _flatten(value: Any, path: str = "") -> Iterator[tuple[str, Any]]:
    if isinstance(value, dict) and value:
        for key, item in value.items():
            yield from _flatten(item, f"{path}.{key}" if path else str(key))
    else:
        yield path or "(whole)", value


def _shown(value: Any) -> str:
    text = json.dumps(value, sort_keys=True, default=str)
    return text if len(text) <= MAX_VALUE else text[: MAX_VALUE - 1] + "…"


def differences(before: Any, after: Any) -> list[Difference]:
    """Every leaf that was added, removed or changed, by dotted path; lists compare whole."""
    old, new = dict(_flatten(before)), dict(_flatten(after))
    return [
        Difference(
            path,
            _shown(old[path]) if path in old else None,
            _shown(new[path]) if path in new else None,
        )
        for path in sorted(old.keys() | new.keys())
        if old.get(path, ...) != new.get(path, ...)
    ]


def _last_seen(
    db: Session, before: Observation, after: Observation, failed_runs: set[int]
) -> datetime:
    """When the old value was last read: the start of the last finished run of the same kind
    before ``after``'s that read this setting, or ``before`` itself."""
    run = db.get(CollectionRun, after.collection_run_id) if after.collection_run_id else None
    if run is None:
        return before.collected_at
    earlier = db.scalars(
        select(CollectionRun.started_at)
        .where(
            CollectionRun.instance_id == run.instance_id,
            CollectionRun.kind == run.kind,
            CollectionRun.status.in_(_FINISHED),
            CollectionRun.started_at > before.collected_at,
            CollectionRun.started_at < run.started_at,
            CollectionRun.id.not_in(failed_runs or {0}),
        )
        .order_by(CollectionRun.started_at.desc())
        .limit(1)
    ).first()
    return earlier or before.collected_at


def timeline(db: Session, project: GitLabProject) -> list[SettingChange]:
    """The project's setting changes, newest first."""
    family = {source: names[0] for names in SOURCE_FAMILIES for source in names}
    rows = db.scalars(
        select(Observation)
        .where(
            Observation.project_id == project.id,
            Observation.source.in_(SETTINGS_SOURCES),
        )
        .order_by(Observation.id)
    ).all()
    by_family: dict[str, list[Observation]] = {}
    for row in rows:
        by_family.setdefault(family.get(row.source, row.source), []).append(row)
    changes = [change for series in by_family.values() for change in _changes(db, project, series)]
    changes.sort(key=lambda change: (change.seen_at, change.after_id), reverse=True)
    return changes[:MAX_CHANGES]


def _changes(
    db: Session, project: GitLabProject, series: Sequence[Observation]
) -> Iterator[SettingChange]:
    before: Observation | None = None
    failed_runs: set[int] = set()
    for row in series:
        if row.collection_status != "ok":
            if row.collection_run_id is not None:
                failed_runs.add(row.collection_run_id)
            continue
        if before is not None and row.payload_digest != before.payload_digest:
            changed = differences(before.payload, row.payload)
            last_seen = _last_seen(db, before, row, failed_runs)
            yield SettingChange(
                source=row.source,
                before_id=before.id,
                after_id=row.id,
                before_digest=before.payload_digest,
                after_digest=row.payload_digest,
                last_seen_at=last_seen,
                seen_at=row.collected_at,
                differences=changed[:MAX_DIFFERENCES],
                more=max(0, len(changed) - MAX_DIFFERENCES),
                deliveries=_deliveries(db, project, last_seen, row.collected_at),
            )
        before = row
        failed_runs = set()


def _deliveries(
    db: Session, project: GitLabProject, after: datetime, until: datetime
) -> list[Delivery]:
    """Webhook deliveries about the repository received while the change could have happened."""
    rows = db.scalars(
        select(WebhookDelivery)
        .where(
            WebhookDelivery.instance_id == project.instance_id,
            WebhookDelivery.repository_id == project.gitlab_id,
            WebhookDelivery.received_at > after,
            WebhookDelivery.received_at <= until,
        )
        .order_by(WebhookDelivery.received_at)
        .limit(MAX_DELIVERIES)
    ).all()
    return [Delivery(row.event, row.action, row.received_at) for row in rows]
