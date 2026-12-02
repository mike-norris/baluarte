"""Links from plans to provider work (roadmap M18.2, docs/PORTFOLIO.md#links-to-provider-work-m182).

Initiatives and milestones link to GitLab and GitHub projects, epics, issues and merge or pull
requests, named by reference (``group/project``, ``group&5``, ``group/project#12``,
``group/project!3``). Nothing is written to the providers.

A work item has at most one open link per scope (initiative or milestone), so it belongs to one
initiative at a time. The most specific link wins: an issue linked directly belongs there even
when its epic or project is linked elsewhere; then the issue's epic; then its project. Links are
effective-dated and ended, never deleted, so the links in force on a past day can be read back.
A milestone's links stay within its initiative's work.

Audited as ``plan_link.added`` and ``plan_link.ended``.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from baluarte import audit
from baluarte.db.models import (
    ChangeRecord,
    GitLabGroup,
    GitLabProject,
    IssueContext,
    PlanItem,
    PlanLink,
    RegisterIssue,
)
from baluarte.finance import classification as cls
from baluarte.people import PeopleRefused
from baluarte.planning.items import PlanRefused, UnknownItem
from baluarte.policy.changes import Actor
from baluarte.timecapture import records

MAX_REASON = 2000


class UnknownLink(Exception):
    pass


@dataclass(frozen=True)
class LinkTarget:
    kind: str
    key: str
    instance_id: int
    project_id: int | None = None
    group_id: int | None = None
    iid: int | None = None


def target_of(db: Session, reference: str, connection_id: int | None = None) -> LinkTarget:
    """A reference resolved against the inventory."""
    found = records.resolve(db, reference, connection_id)
    if found.kind == "epic" and found.group_id is not None and found.iid is not None:
        group = db.get(GitLabGroup, found.group_id)
        assert group is not None  # noqa: S101 - just resolved
        return LinkTarget(
            "epic",
            f"epic:{found.group_id}:{found.iid}",
            group.instance_id,
            group_id=found.group_id,
            iid=found.iid,
        )
    if found.project_id is None:
        raise PlanRefused("reference", "Name a project, epic, issue or merge request", invalid=True)
    project = db.get(GitLabProject, found.project_id)
    assert project is not None  # noqa: S101 - just resolved
    if found.kind == "project":
        return LinkTarget(
            "project", f"project:{project.id}", project.instance_id, project_id=project.id
        )
    if found.kind not in ("issue", "merge_request") or found.iid is None:
        raise PlanRefused("reference", "Name a project, epic, issue or merge request", invalid=True)
    return LinkTarget(
        found.kind,
        f"{found.kind}:{project.id}:{found.iid}",
        project.instance_id,
        project_id=project.id,
        iid=found.iid,
    )


def _issue_epic(db: Session, project_id: int, iid: int) -> tuple[int, int] | None:
    context = db.get(IssueContext, (project_id, iid))
    if context is None or (context.top_type or "").lower() != "epic":
        return None
    return cls.epic_of(db, context.top_reference)


def keys_of(db: Session, target: LinkTarget) -> list[str]:
    """The keys that could place a work item, most specific first."""
    out = [target.key]
    if target.kind == "issue" and target.project_id is not None and target.iid is not None:
        epic = _issue_epic(db, target.project_id, target.iid)
        if epic is not None:
            out.append(f"epic:{epic[0]}:{epic[1]}")
    if target.kind in ("issue", "merge_request") and target.project_id is not None:
        out.append(f"project:{target.project_id}")
    return out


def context_keys(context: cls.WorkContext) -> list[str]:
    """A time line's work context as link keys, most specific first."""
    out = []
    if context.project_id is not None and context.issue_iid is not None:
        out.append(f"issue:{context.project_id}:{context.issue_iid}")
    if context.epic_group_id is not None and context.epic_iid is not None:
        out.append(f"epic:{context.epic_group_id}:{context.epic_iid}")
    if context.project_id is not None:
        out.append(f"project:{context.project_id}")
    return out


def in_force(db: Session, scope: str, keys: Sequence[str], day: date) -> dict[str, PlanLink]:
    """The links of ``scope`` in force on ``day`` for each of ``keys``."""
    if not keys:
        return {}
    rows = db.scalars(
        select(PlanLink).where(
            PlanLink.scope == scope,
            PlanLink.target_key.in_(keys),
            PlanLink.effective_from <= day,
            or_(PlanLink.effective_to.is_(None), PlanLink.effective_to >= day),
        )
    ).all()
    return {r.target_key: r for r in rows}


def placed(
    db: Session, keys: Sequence[str], day: date, scope: str = "initiative"
) -> PlanLink | None:
    """The most specific link in force on ``day`` among ``keys`` (most specific first)."""
    found = in_force(db, scope, keys, day)
    return next((found[k] for k in keys if k in found), None)


def initiative_for(db: Session, context: cls.WorkContext, day: date) -> PlanLink | None:
    """The initiative link that work in ``context`` counts towards on ``day``, if any."""
    return placed(db, context_keys(context), day)


def _text(value: str | None, field_name: str, *, required: bool = False) -> str | None:
    cleaned = (value or "").strip()
    if required and not cleaned:
        raise PlanRefused(field_name, f"Give a {field_name}", invalid=True)
    if len(cleaned) > MAX_REASON:
        raise PlanRefused(
            field_name, f"Keep the {field_name} to {MAX_REASON} characters", invalid=True
        )
    return cleaned or None


def add(
    db: Session,
    item_id: int,
    reference: str,
    effective_from: date,
    reason: str | None,
    by: Actor,
    connection_id: int | None = None,
) -> PlanLink:
    item = db.get(PlanItem, item_id, with_for_update=True)
    if item is None:
        raise UnknownItem
    if item.level not in ("initiative", "milestone"):
        raise PlanRefused("level", "Link work to an initiative or a milestone", invalid=True)
    try:
        target = target_of(db, reference, connection_id)
    except PeopleRefused as error:
        raise PlanRefused(error.code, error.message, invalid=error.invalid) from error
    scope = item.level
    taken = db.scalar(
        select(PlanLink).where(
            PlanLink.scope == scope, PlanLink.target_key == target.key, PlanLink.ended_at.is_(None)
        )
    )
    if taken is not None:
        owner = db.get(PlanItem, taken.item_id)
        raise PlanRefused(
            "linked",
            f"{reference.strip()} is already linked to {owner.name if owner else 'another item'}; "
            "end that link first",
        )
    overlap = db.scalar(
        select(PlanLink.id).where(
            PlanLink.scope == scope,
            PlanLink.target_key == target.key,
            PlanLink.effective_to >= effective_from,
        )
    )
    if overlap is not None:
        raise PlanRefused(
            "overlap", "An earlier link covers that date; start the new link after it ended"
        )
    if scope == "milestone":
        home = placed(db, keys_of(db, target), effective_from)
        if home is None or home.item_id != item.parent_id:
            raise PlanRefused(
                "outside_initiative",
                "A milestone links only work that its initiative has linked on that date",
            )
    row = PlanLink(
        item_id=item.id,
        scope=scope,
        target_kind=target.kind,
        target_key=target.key,
        instance_id=target.instance_id,
        project_id=target.project_id,
        group_id=target.group_id,
        iid=target.iid,
        reference=reference.strip(),
        effective_from=effective_from,
        reason=_text(reason, "reason"),
        created_by=by.actor,
        created_by_user_id=by.user_id,
    )
    db.add(row)
    db.flush()
    audit.record(
        db,
        actor=by.actor,
        action="plan_link.added",
        resource_type="plan_link",
        resource_id=str(row.id),
        details={
            "item_id": item.id,
            "target": target.key,
            "effective_from": effective_from.isoformat(),
        },
    )
    return row


def end(db: Session, link_id: int, effective_to: date, reason: str, by: Actor) -> PlanLink:
    """End a link: in force through ``effective_to``. The day before it started withdraws it."""
    row = db.get(PlanLink, link_id, with_for_update=True)
    if row is None:
        raise UnknownLink
    if row.ended_at is not None:
        raise PlanRefused("ended", "This link has already been ended")
    if effective_to < row.effective_from - timedelta(days=1):
        raise PlanRefused(
            "dates", "A link ends on or after the day before it started", invalid=True
        )
    row.end_reason = _text(reason, "reason", required=True)
    row.effective_to = effective_to
    row.ended_by = by.actor
    row.ended_by_user_id = by.user_id
    row.ended_at = datetime.now(UTC)
    db.flush()
    audit.record(
        db,
        actor=by.actor,
        action="plan_link.ended",
        resource_type="plan_link",
        resource_id=str(row.id),
        details={"item_id": row.item_id, "effective_to": effective_to.isoformat()},
    )
    return row


def links(db: Session, item_id: int, *, include_ended: bool = False) -> Sequence[PlanLink]:
    query = select(PlanLink).where(PlanLink.item_id == item_id).order_by(PlanLink.id)
    if not include_ended:
        query = query.where(PlanLink.ended_at.is_(None))
    return db.scalars(query).all()


# Delivery -------------------------------------------------------------------------------------


@dataclass
class Delivery:
    """What the providers report for an item's linked work, as last read. Issues come from the
    issue register; merged merge or pull requests from change evidence. Work whose state was
    never read is counted as unknown, never as open or done."""

    issues_open: int = 0
    issues_closed: int = 0
    issues_unknown: int = 0
    merged: int = 0
    merge_requests_unknown: int = 0
    read_at: datetime | None = None
    notes: list[str] = field(default_factory=list)

    def seen(self, when: datetime | None) -> None:
        if when is not None and (self.read_at is None or when > self.read_at):
            self.read_at = when


def delivery(db: Session, item_id: int, day: date) -> Delivery:
    """Delivery of the work linked to an initiative or milestone on ``day``. Each issue and merge
    request counts here only when this item's link is the most specific one for it."""
    item = db.get(PlanItem, item_id)
    if item is None:
        raise UnknownItem
    scope = item.level
    own = [link for link in links(db, item_id, include_ended=True) if _covers(link, day)]
    out = Delivery()
    issues: dict[tuple[int, int], RegisterIssue | None] = {}
    merged: set[tuple[int, int]] = set()
    unknown_mrs: set[tuple[int, int]] = set()
    for link in own:
        if link.target_kind == "issue" and link.project_id and link.iid:
            issues[(link.project_id, link.iid)] = db.get(RegisterIssue, (link.project_id, link.iid))
        elif link.target_kind == "merge_request" and link.project_id and link.iid:
            change = db.scalar(
                select(ChangeRecord).where(
                    ChangeRecord.kind == "merge_request",
                    ChangeRecord.project_id == link.project_id,
                    ChangeRecord.iid == link.iid,
                )
            )
            (merged if change is not None else unknown_mrs).add((link.project_id, link.iid))
            if change is not None:
                out.seen(change.updated_at)
        elif link.target_kind == "project" and link.project_id:
            read = db.scalars(
                select(RegisterIssue).where(RegisterIssue.project_id == link.project_id)
            ).all()
            if not read:
                out.notes.append(f"No issues have been read for {link.reference}.")
            for issue in read:
                issues.setdefault((issue.project_id, issue.issue_iid), issue)
            for project_id, iid, updated in db.execute(
                select(ChangeRecord.project_id, ChangeRecord.iid, ChangeRecord.updated_at).where(
                    ChangeRecord.kind == "merge_request",
                    ChangeRecord.project_id == link.project_id,
                    ChangeRecord.changed_at
                    >= datetime.combine(link.effective_from, datetime.min.time(), UTC),
                )
            ).all():
                if iid is not None:
                    merged.add((project_id, iid))
                    out.seen(updated)
        elif link.target_kind == "epic" and link.group_id and link.iid:
            group = db.get(GitLabGroup, link.group_id)
            reference = f"{group.full_path}&{link.iid}" if group else None
            under = db.execute(
                select(IssueContext.project_id, IssueContext.issue_iid).where(
                    and_(IssueContext.top_reference == reference)
                )
            ).all()
            out.notes.append(
                f"Issues under {link.reference} are known only once time has been logged on them."
            )
            for project_id, iid in under:
                issues.setdefault((project_id, iid), db.get(RegisterIssue, (project_id, iid)))
    for (project_id, iid), found in issues.items():
        target = LinkTarget("issue", f"issue:{project_id}:{iid}", 0, project_id=project_id, iid=iid)
        home = placed(db, keys_of(db, target), day, scope)
        if home is None or home.item_id != item_id:
            continue
        if found is None or found.state is None:
            out.issues_unknown += 1
            continue
        out.seen(found.read_at)
        if found.state == "closed":
            out.issues_closed += 1
        else:
            out.issues_open += 1
    for project_id, iid in merged:
        target = LinkTarget(
            "merge_request", f"merge_request:{project_id}:{iid}", 0, project_id=project_id, iid=iid
        )
        home = placed(db, keys_of(db, target), day, scope)
        if home is not None and home.item_id == item_id:
            out.merged += 1
    out.merge_requests_unknown = len(unknown_mrs)
    return out


def _covers(link: PlanLink, day: date) -> bool:
    return link.effective_from <= day and (link.effective_to is None or link.effective_to >= day)
