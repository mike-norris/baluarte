"""Finding a work item by its words (roadmap M21.3, docs/FORMS_AND_ACTIONS.md).

Forms that name provider work (classifications, portfolio links, time records) take a reference:
``group/project``, ``group/project#12``, ``group/project!3`` or ``group&5``. This search finds
those references from what Baluarte has already read, so a person can type a title instead:

- projects from the inventory;
- issues from the issue context of logged time, the register and closed issues, with titles;
- epics from issues' parents and top-level ancestors, with titles;
- merge requests from code changes, by reference only (their titles are not stored).

Nothing is read from the provider. Every source is filtered to the request's workspace by the
session (``baluarte.workspaces``), so a search never shows another workspace's work. A reference
from the result resolves with ``baluarte.timecapture.records.resolve`` like a typed one.
"""

import re
from dataclasses import dataclass

from sqlalchemy import String, cast, func, literal, or_, select
from sqlalchemy.orm import Session

from baluarte.db.models import (
    ChangeRecord,
    ClosedIssue,
    GitLabProject,
    IssueContext,
    IssueEstimate,
    RegisterIssue,
)

KINDS = ("project", "epic", "issue", "merge_request")
MAX_RESULTS = 50

# GitLab gives an epic's reference as group&5, or group#5 when the epic is a work item.
_EPIC = re.compile(r"^(?P<path>[^#&!\s]+)[&#](?P<iid>\d+)$")


@dataclass(frozen=True)
class WorkItem:
    kind: str
    reference: str
    title: str | None
    # The project or group the item is in.
    container: str
    state: str | None


def _contains(text: str) -> str:
    return "%" + text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def _issues(db: Session, pattern: str | None, limit: int) -> list[WorkItem]:
    path = GitLabProject.path_with_namespace
    found: dict[str, WorkItem] = {}
    # (project, iid, title, state) from each source; a state of None is filled in below.
    context = select(path, IssueContext.issue_iid, IssueContext.title, literal(None)).where(
        # Epics as work items appear among issues' contexts; they are listed as epics.
        func.coalesce(IssueContext.work_item_type, "Issue").not_ilike("epic")
    )
    register = select(path, RegisterIssue.issue_iid, RegisterIssue.title, RegisterIssue.state)
    closed = select(path, ClosedIssue.issue_iid, ClosedIssue.title, literal("closed"))
    sources = (
        (context.join(GitLabProject, GitLabProject.id == IssueContext.project_id), IssueContext),
        (register.join(GitLabProject, GitLabProject.id == RegisterIssue.project_id), RegisterIssue),
        (closed.join(GitLabProject, GitLabProject.id == ClosedIssue.project_id), ClosedIssue),
    )
    for statement, model in sources:
        if pattern is not None:
            reference = func.concat(path, "#", cast(model.issue_iid, String))
            statement = statement.where(
                or_(model.title.ilike(pattern, escape="\\"), reference.ilike(pattern, escape="\\"))
            )
        for container, iid, title, state in db.execute(statement.limit(limit)).all():
            ref = f"{container}#{iid}"
            known = found.get(ref)
            found[ref] = WorkItem(
                "issue",
                ref,
                title or (known.title if known else None),
                container,
                state or (known.state if known else None),
            )
    states = _estimate_states(db, [item for item in found.values() if item.state is None])
    return [
        WorkItem(i.kind, i.reference, i.title, i.container, i.state or states.get(i.reference))
        for i in found.values()
    ]


def _estimate_states(db: Session, items: list[WorkItem]) -> dict[str, str]:
    """``opened``/``closed`` from the time estimates read for issues with logged time."""
    if not items:
        return {}
    path = GitLabProject.path_with_namespace
    wanted = {item.reference for item in items}
    rows = db.execute(
        select(path, IssueEstimate.issue_iid, IssueEstimate.state)
        .join(GitLabProject, GitLabProject.id == IssueEstimate.project_id)
        .where(
            func.concat(path, "#", cast(IssueEstimate.issue_iid, String)).in_(wanted),
            IssueEstimate.state.is_not(None),
        )
    ).all()
    return {f"{p}#{iid}": state for p, iid, state in rows if state is not None}


def _epics(db: Session, pattern: str | None, limit: int) -> list[WorkItem]:
    found: dict[str, WorkItem] = {}
    pairs = (
        (IssueContext.parent_type, IssueContext.parent_reference, IssueContext.parent_title),
        (IssueContext.top_type, IssueContext.top_reference, IssueContext.top_title),
    )
    for kind, reference, title in pairs:
        statement = (
            select(reference, title).distinct().where(kind.ilike("epic"), reference.is_not(None))
        )
        if pattern is not None:
            statement = statement.where(
                or_(title.ilike(pattern, escape="\\"), reference.ilike(pattern, escape="\\"))
            )
        for ref, name in db.execute(statement.limit(limit)).all():
            match = _EPIC.match(ref or "")
            if match is None:
                continue
            normal = f"{match['path']}&{match['iid']}"
            if normal not in found or (found[normal].title is None and name):
                found[normal] = WorkItem("epic", normal, name, match["path"], None)
    return list(found.values())


def _merge_requests(db: Session, pattern: str | None, limit: int) -> list[WorkItem]:
    path = GitLabProject.path_with_namespace
    reference = func.concat(path, "!", cast(ChangeRecord.iid, String))
    statement = (
        select(path, ChangeRecord.iid)
        .distinct()
        .join(GitLabProject, GitLabProject.id == ChangeRecord.project_id)
        .where(ChangeRecord.kind == "merge_request", ChangeRecord.iid.is_not(None))
    )
    if pattern is not None:
        statement = statement.where(reference.ilike(pattern, escape="\\"))
    rows = db.execute(statement.order_by(path, ChangeRecord.iid.desc()).limit(limit)).all()
    return [WorkItem("merge_request", f"{p}!{iid}", None, p, "merged") for p, iid in rows]


def _projects(db: Session, pattern: str | None, limit: int) -> list[WorkItem]:
    statement = select(GitLabProject).where(GitLabProject.state == "active")
    if pattern is not None:
        statement = statement.where(
            or_(
                GitLabProject.path_with_namespace.ilike(pattern, escape="\\"),
                GitLabProject.name.ilike(pattern, escape="\\"),
            )
        )
    rows = db.scalars(statement.order_by(GitLabProject.path_with_namespace).limit(limit))
    return [
        WorkItem(
            "project",
            row.path_with_namespace,
            row.name,
            row.path_with_namespace,
            "archived" if row.archived else None,
        )
        for row in rows
    ]


_SOURCES = {
    "project": _projects,
    "epic": _epics,
    "issue": _issues,
    "merge_request": _merge_requests,
}


def search(
    db: Session, q: str | None, kinds: tuple[str, ...] = KINDS, limit: int = 20
) -> list[WorkItem]:
    """Work items whose title or reference contains ``q`` (any case): an exact reference first,
    then references that start with it, then titles that start with it, then the rest."""
    text = (q or "").strip()
    pattern = _contains(text) if text else None
    limit = max(1, min(limit, MAX_RESULTS))
    found = [item for kind in kinds for item in _SOURCES[kind](db, pattern, limit)]
    lowered = text.lower()

    def rank(item: WorkItem) -> tuple[int, int, str]:
        reference, title = item.reference.lower(), (item.title or "").lower()
        if lowered and reference == lowered:
            first = 0
        elif lowered and reference.startswith(lowered):
            first = 1
        elif lowered and title.startswith(lowered):
            first = 2
        else:
            first = 3
        return (first, KINDS.index(item.kind), reference)

    return sorted(found, key=rank)[:limit]
