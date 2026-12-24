"""Read merge requests with time: the issues they close and their own labels (M29.2, M29.5,
ADR-0032).

Time on a merge request with no mapped label of its own is classified by the issue it closes.
The merge requests wanted are those with time logged in GitLab or recorded in Baluarte, in
monitored projects; each is read again once its context is a day old. Only issues of the merge
request's own project are kept. Their labels are read with issue context on the next collection.

Read-only GET requests. A refused read leaves a merge request's issues unknown, or only its labels
when the merge request itself is refused. A 401 stops the collection.
"""

from collections import Counter
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import Engine, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from baluarte.db.models import (
    GitLabProject,
    MergeRequestContext,
    Observation,
    TimeEntry,
    TimeRecord,
)
from baluarte.evidence.observations import Observed, Provenance, payload_digest, record
from baluarte.integrations.gitlab.client import (
    Forbidden,
    GitLabClient,
    GitLabError,
    NotFound,
    Unauthorized,
)

SOURCE = "GET /projects/:id/merge_requests/:iid/closes_issues"
# At most this many merge requests are read per collection; the rest follow later.
LIMIT = 200
MAX_AGE = timedelta(days=1)


def labels_of(merge_request: Any) -> list[str] | None:
    """The label names in GitLab's answer for a merge request; None when it has none to give."""
    found = merge_request.get("labels") if isinstance(merge_request, dict) else None
    if not isinstance(found, list):
        return None
    return sorted({label for label in found if isinstance(label, str) and label})


def closes(issues: Any, project_gitlab_id: int) -> list[int]:
    """The iids of the issues in ``project_gitlab_id`` among GitLab's answer."""
    found = set()
    for issue in issues if isinstance(issues, list) else []:
        if not isinstance(issue, dict) or issue.get("project_id") != project_gitlab_id:
            continue
        iid = issue.get("iid")
        if isinstance(iid, int) and not isinstance(iid, bool):
            found.add(iid)
    return sorted(found)


def wanted(db: Session, instance_id: int, now: datetime) -> list[tuple[int, int]]:
    """(project id, merge request iid) pairs with time whose context is missing or old."""
    projects = select(GitLabProject.id).where(
        GitLabProject.instance_id == instance_id, GitLabProject.archived.is_not(True)
    )
    logged = select(TimeEntry.project_id, TimeEntry.merge_request_iid).where(
        TimeEntry.instance_id == instance_id,
        TimeEntry.issue_iid.is_(None),
        TimeEntry.merge_request_iid.is_not(None),
        TimeEntry.removed_at.is_(None),
    )
    recorded = select(TimeRecord.project_id, TimeRecord.item_iid).where(
        TimeRecord.target_kind == "merge_request",
        TimeRecord.removed_at.is_(None),
        TimeRecord.project_id.in_(projects),
        TimeRecord.item_iid.is_not(None),
    )
    pairs = {(p, i) for p, i in db.execute(logged.union(recorded)).all() if p and i}
    fresh = set(
        db.execute(
            select(MergeRequestContext.project_id, MergeRequestContext.merge_request_iid).where(
                MergeRequestContext.instance_id == instance_id,
                MergeRequestContext.read_at > now - MAX_AGE,
            )
        ).all()
    )
    return sorted(pairs - fresh)[:LIMIT]


def _status(error: GitLabError) -> str:
    if isinstance(error, Forbidden):
        return "forbidden"
    if isinstance(error, NotFound):
        return "not_found"
    return "failed"


def write(
    db: Session,
    instance_id: int,
    project_id: int,
    iid: int,
    issue_iids: list[int],
    labels: list[str] | None,
    provenance: Provenance,
) -> None:
    """Record what was read for one merge request. The caller commits."""
    payload = {"merge_request_iid": iid, "closes_issue_iids": issue_iids, "labels": labels}
    observation = Observation(
        instance_id=instance_id,
        project_id=project_id,
        collection_run_id=provenance.collection_run_id,
        collection_job_id=provenance.collection_job_id,
        source=SOURCE,
        source_ref=f"!{iid}",
        collected_at=func.now(),
        collection_status="ok",
        payload=payload,
        payload_digest=payload_digest(payload),
    )
    db.add(observation)
    db.flush()
    values = {
        "project_id": project_id,
        "merge_request_iid": iid,
        "instance_id": instance_id,
        "closes_issue_iids": issue_iids,
        "labels": labels,
        "observation_id": observation.id,
    }
    db.execute(
        pg_insert(MergeRequestContext)
        .values(**values)
        .on_conflict_do_update(
            index_elements=["project_id", "merge_request_iid"],
            set_={
                "closes_issue_iids": issue_iids,
                "labels": labels,
                "observation_id": observation.id,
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
) -> bool:
    """Read the wanted merge requests; True when GitLab rejected the token."""
    with Session(engine) as db:
        now: datetime = db.execute(select(func.now())).scalar_one()
        todo = wanted(db, instance_id, now)
        gitlab_ids = dict(
            db.execute(
                select(GitLabProject.id, GitLabProject.gitlab_id).where(
                    GitLabProject.id.in_({p for p, _ in todo})
                )
            ).all()
        )
    for project_id, iid in todo:
        gitlab_id = gitlab_ids[project_id]
        path = f"/projects/{gitlab_id}/merge_requests/{iid}"
        try:
            answer = client.get_json(f"{path}/closes_issues")
            issue_iids: list[int] | None = closes(answer, gitlab_id)
            status, error = "ok", None
        except Unauthorized:
            return True
        except GitLabError as failure:
            issue_iids, status, error = None, _status(failure), str(failure)
        labels: list[str] | None = None
        if issue_iids is not None:
            try:
                labels = labels_of(client.get_json(path))
            except Unauthorized:
                return True
            except GitLabError:
                tally["labels_unread"] += 1
        with Session(engine) as db:
            if issue_iids is not None:
                write(db, instance_id, project_id, iid, issue_iids, labels, provenance)
            else:
                record(
                    db,
                    instance_id,
                    "project_id",
                    [Observed(project_id, SOURCE, f"!{iid}", status, error=error)],
                    provenance,
                )
            db.commit()
        tally[status] += 1
    return False
