"""Read the labels of epics that time sits under (M29.1, ADR-0032).

The epics wanted are the top-level ancestors of issues whose context was read, and the epics
time was recorded on in Baluarte, in groups Baluarte knows. Each is read again once its context
is a day old. Epics are read as group work items; on a GitLab without them, as legacy epics.

Read-only GET requests. A refused read leaves an epic's labels unknown, never empty. A 401 stops
the collection.
"""

import re
from collections import Counter, defaultdict
from collections.abc import Collection
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import Engine, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from baluarte.db.models import EpicContext, GitLabGroup, IssueContext, Observation, TimeRecord
from baluarte.evidence.observations import Observed, Provenance, payload_digest, record
from baluarte.integrations.gitlab.client import (
    Forbidden,
    GitLabClient,
    GitLabError,
    NotFound,
    Unauthorized,
    UnsupportedField,
)

SOURCE = "GET /api/graphql group.workItems"
BATCH = 50
# At most this many epics are read per collection; the rest follow later.
LIMIT = 500
MAX_AGE = timedelta(days=1)
# An epic reference as GitLab gives it: group&5, or group#5 for epics that are work items.
REFERENCE = re.compile(r"^(?P<path>[^#&!\s]+)[&#](?P<iid>\d+)$")

_LABELS = "labels { nodes { title } }"
WORK_ITEMS = (
    "query($path: ID!, $iids: [String!]) { group(fullPath: $path) {"
    f" workItems(iids: $iids, first: {BATCH}) {{ nodes {{ iid title webUrl"
    f" widgets {{ type ... on WorkItemWidgetLabels {{ {_LABELS} }} }} }} }} }} }}"
)
LEGACY = (
    "query($path: ID!, $iids: [ID!]) { group(fullPath: $path) {"
    f" epics(iids: $iids, first: {BATCH}) {{ nodes {{ iid title webUrl {_LABELS} }} }} }} }}"
)


def _titles(part: Any) -> list[str]:
    labels = part.get("labels") if isinstance(part, dict) else None
    nodes = labels.get("nodes") if isinstance(labels, dict) else None
    return sorted(
        {n["title"] for n in nodes or [] if isinstance(n, dict) and isinstance(n.get("title"), str)}
    )


def _text(value: Any) -> str | None:
    return value if isinstance(value, str) and value else None


def epic_entry(node: Any) -> dict[str, Any] | None:
    """An epic as recorded, from a work item or a legacy epic; None without an iid."""
    if not isinstance(node, dict):
        return None
    raw = node.get("iid")
    iid = int(raw) if isinstance(raw, int | str) and str(raw).isdigit() else None
    if iid is None:
        return None
    labels = _titles(node)
    for widget in node.get("widgets") or []:
        if isinstance(widget, dict) and "labels" in widget:
            labels = _titles(widget)
    return {
        "iid": iid,
        "title": _text(node.get("title")),
        "web_url": _text(node.get("webUrl")),
        "labels": labels,
    }


def _add(found: dict[int, dict[str, Any]], nodes: Any) -> None:
    for node in nodes or []:
        entry = epic_entry(node)
        if entry is not None:
            found[entry["iid"]] = entry


def read_group(client: GitLabClient, path: str, iids: list[int]) -> list[dict[str, Any]] | None:
    """The epics GitLab returns of ``iids`` in the group; None when it has no such group.

    Epics not found as work items are asked for as legacy epics, unless GitLab has none.
    Raises GitLabError.
    """
    found: dict[int, dict[str, Any]] = {}
    for start in range(0, len(iids), BATCH):
        batch = [str(i) for i in iids[start : start + BATCH]]
        try:
            group = client.graphql(WORK_ITEMS, {"path": path, "iids": batch}).get("group")
        except UnsupportedField:
            # No work items on this GitLab: legacy epics only.
            legacy = True
        else:
            legacy = False
            if not isinstance(group, dict):
                return None
            _add(found, (group.get("workItems") or {}).get("nodes"))
        missing = [i for i in batch if int(i) not in found]
        if not missing:
            continue
        try:
            group = client.graphql(LEGACY, {"path": path, "iids": missing}).get("group")
        except UnsupportedField:
            if legacy:
                raise
            continue
        if not isinstance(group, dict):
            if legacy:
                return None
            continue
        _add(found, (group.get("epics") or {}).get("nodes"))
    return [found[i] for i in sorted(found)]


def wanted(
    db: Session, instance_id: int, now: datetime, refresh: Collection[int] = ()
) -> dict[int, list[int]]:
    """Epic iids to read, by group id: those time sits under whose context is missing or old,
    and every epic above the issues of the ``refresh`` projects (by row ID)."""
    groups = {
        path.lower(): group_id
        for group_id, path in db.execute(
            select(GitLabGroup.id, GitLabGroup.full_path).where(
                GitLabGroup.instance_id == instance_id
            )
        )
    }
    epics: set[tuple[int, int]] = set()
    stale: set[tuple[int, int]] = set()
    for reference, project_id in db.execute(
        select(IssueContext.top_reference, IssueContext.project_id)
        .where(IssueContext.instance_id == instance_id, IssueContext.top_type.ilike("epic"))
        .distinct()
    ):
        match = REFERENCE.match((reference or "").strip())
        group_id = groups.get(match["path"].lower()) if match else None
        if match and group_id is not None:
            epics.add((group_id, int(match["iid"])))
            if project_id in refresh:
                stale.add((group_id, int(match["iid"])))
    known = set(groups.values())
    for group_id, iid in db.execute(
        select(TimeRecord.group_id, TimeRecord.item_iid)
        .where(
            TimeRecord.target_kind == "epic",
            TimeRecord.removed_at.is_(None),
            TimeRecord.group_id.is_not(None),
            TimeRecord.item_iid.is_not(None),
        )
        .distinct()
    ):
        if group_id in known and iid is not None:
            epics.add((group_id, iid))
    fresh = set(
        db.execute(
            select(EpicContext.group_id, EpicContext.epic_iid).where(
                EpicContext.instance_id == instance_id, EpicContext.read_at > now - MAX_AGE
            )
        ).all()
    )
    out: dict[int, list[int]] = defaultdict(list)
    for group_id, iid in sorted((epics - fresh) | stale)[:LIMIT]:
        out[group_id].append(iid)
    return dict(out)


def _status(error: GitLabError) -> str:
    if isinstance(error, UnsupportedField):
        return "unsupported"
    if isinstance(error, Forbidden):
        return "forbidden"
    if isinstance(error, NotFound):
        return "not_found"
    return "failed"


def write(
    db: Session,
    instance_id: int,
    group_id: int,
    path: str,
    iids: list[int],
    read: list[dict[str, Any]],
    provenance: Provenance,
) -> None:
    """Record what was read for one group. The caller commits."""
    payload = {"group": path, "iids": iids, "epics": read}
    observation = Observation(
        instance_id=instance_id,
        group_id=group_id,
        collection_run_id=provenance.collection_run_id,
        collection_job_id=provenance.collection_job_id,
        source=SOURCE,
        source_ref=path,
        collected_at=func.now(),
        collection_status="ok",
        payload=payload,
        payload_digest=payload_digest(payload),
    )
    db.add(observation)
    db.flush()
    for epic in read:
        values = {
            "group_id": group_id,
            "epic_iid": epic["iid"],
            "instance_id": instance_id,
            "title": epic["title"],
            "web_url": epic["web_url"],
            "labels": epic["labels"],
            "observation_id": observation.id,
        }
        db.execute(
            pg_insert(EpicContext)
            .values(**values)
            .on_conflict_do_update(
                index_elements=["group_id", "epic_iid"],
                set_={
                    **{k: v for k, v in values.items() if k not in ("group_id", "epic_iid")},
                    "read_at": func.now(),
                },
            )
        )


def collect(
    client: GitLabClient,
    engine: Engine,
    instance_id: int,
    provenance: Provenance,
    tally: Counter[str],
    refresh: Collection[int] = (),
) -> bool:
    """Read the wanted epics group by group; True when GitLab rejected the token."""
    with Session(engine) as db:
        now: datetime = db.execute(select(func.now())).scalar_one()
        todo = wanted(db, instance_id, now, refresh)
        paths = dict(
            db.execute(
                select(GitLabGroup.id, GitLabGroup.full_path).where(GitLabGroup.id.in_(todo))
            ).all()
        )
    for group_id, iids in sorted(todo.items()):
        path = paths[group_id]
        try:
            read = read_group(client, path, iids)
            status, error = ("ok", None) if read is not None else ("not_found", "no such group")
        except Unauthorized:
            return True
        except GitLabError as failure:
            read, status, error = None, _status(failure), str(failure)
        with Session(engine) as db:
            if read is not None:
                write(db, instance_id, group_id, path, iids, read, provenance)
            else:
                record(
                    db,
                    instance_id,
                    "group_id",
                    [Observed(group_id, SOURCE, path, status, error=error)],
                    provenance,
                )
            db.commit()
        tally[status] += 1
    return False
