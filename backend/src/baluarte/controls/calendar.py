"""The evidence calendar (M28.4, ADR-0031): one list, for the next days and anything overdue, of
what is due when: control reviews, evidence whose freshness ends, controls met outside Baluarte
or out of scope that reach their review date, and exceptions ending."""

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from baluarte.controls import own, reviews
from baluarte.db.models import (
    ComplianceException,
    ControlMappingChange,
    EvidenceItem,
    GitLabProject,
    OwnControl,
    PolicyException,
    TemplateException,
)

Kind = Literal["review", "evidence", "met_outside", "out_of_scope", "exception"]
KINDS: tuple[Kind, ...] = ("review", "evidence", "met_outside", "out_of_scope", "exception")
DEFAULT_DAYS = 90
MAX_DAYS = 366
# Stale evidence is listed for this long after its freshness ended, not forever.
STALE_DAYS = 90


@dataclass(frozen=True)
class Entry:
    kind: Kind
    on: date
    title: str
    detail: str
    path: str
    overdue: bool


@dataclass(frozen=True)
class Visible:
    evidence: bool = False
    evidence_reviewer: bool = False
    user_id: int | None = None
    compliance: bool = False


def _review_entries(db: Session, today: date, until: date) -> list[Entry]:
    found = []
    for row in reviews.standings(db, today):
        if row.standing.unit is None:
            continue
        open_periods = [*row.standing.overdue]
        if row.standing.due is not None:
            open_periods.append(row.standing.due)
        upcoming = next((p for p in row.standing.periods if p.state == "upcoming"), None)
        if upcoming is not None and upcoming.period.end <= until:
            open_periods.append(upcoming)
        who = "no one to ask" if row.standing.accountable_user_id is None else "accountable person"
        for status in open_periods:
            period = f"{status.period.start.isoformat()} to {status.period.end.isoformat()}"
            found.append(
                Entry(
                    kind="review",
                    on=status.period.end,
                    title=f"Review {row.control.key}: {row.version.name}",
                    detail=f"For {period}; {who}",
                    path=f"/own-controls/{row.control.id}",
                    overdue=status.state == "overdue",
                )
            )
    return found


def _evidence_entries(db: Session, today: date, until: date, seen: Visible) -> list[Entry]:
    newer = select(EvidenceItem.supersedes_id).where(
        EvidenceItem.supersedes_id.is_not(None), EvidenceItem.state == "accepted"
    )
    query = select(EvidenceItem).where(
        EvidenceItem.state == "accepted",
        EvidenceItem.valid_until.is_not(None),
        EvidenceItem.valid_until >= today - timedelta(days=STALE_DAYS),
        EvidenceItem.valid_until <= until,
        EvidenceItem.id.not_in(newer),
    )
    if not seen.evidence_reviewer:
        query = query.where(
            EvidenceItem.restricted.is_(False)
            | (EvidenceItem.added_by_user_id == (seen.user_id or 0))
        )
    found = []
    for item in db.scalars(query):
        if item.valid_until is None:
            continue
        stale = item.valid_until < today
        found.append(
            Entry(
                kind="evidence",
                on=item.valid_until,
                title=item.title,
                detail="Stale since then" if stale else "Fresh until then",
                path="/evidence-items",
                overdue=stale,
            )
        )
    return found


def _record_entries(db: Session, today: date, until: date) -> list[Entry]:
    found = []
    for owned in db.scalars(select(OwnControl).order_by(OwnControl.key)):
        version = own.in_force(db, owned.id)
        if version is None or version.retired or version.status_kind is None:
            continue
        if version.review_by is None or version.review_by > until:
            continue
        found.append(
            _record_entry(
                version.status_kind == "manual",
                version.review_by,
                f"{owned.key}: {version.name}",
                f"/own-controls/{owned.id}",
                today,
            )
        )
    changes = db.scalars(
        select(ControlMappingChange).where(
            ControlMappingChange.state == "active",
            ControlMappingChange.kind.in_(("manual", "not_applicable")),
            ControlMappingChange.review_by.is_not(None),
            ControlMappingChange.review_by <= until,
        )
    )
    for change in changes:
        if change.review_by is None:
            continue
        found.append(
            _record_entry(
                change.kind == "manual",
                change.review_by,
                f"{change.framework} {change.control_id}",
                f"/controls/{change.framework}/{change.control_id}",
                today,
            )
        )
    return found


def _record_entry(met_outside: bool, on: date, title: str, path: str, today: date) -> Entry:
    what = "Met outside Baluarte" if met_outside else "Out of scope"
    return Entry(
        kind="met_outside" if met_outside else "out_of_scope",
        on=on,
        title=title,
        detail=f"{what}; review the record by then",
        path=path,
        overdue=on < today,
    )


def _exception_entries(db: Session, today: date, until: date, compliance: bool) -> list[Entry]:
    start = datetime.combine(today, time.min, UTC)
    end = datetime.combine(until + timedelta(days=1), time.min, UTC)
    found = []
    policies = db.execute(
        select(PolicyException, GitLabProject.path_with_namespace)
        .join(GitLabProject, GitLabProject.id == PolicyException.project_id)
        .where(
            PolicyException.state == "approved",
            PolicyException.expires_at >= start,
            PolicyException.expires_at < end,
        )
    ).all()
    for policy, project in policies:
        found.append(
            _exception_entry(
                policy.expires_at.astimezone(UTC).date(),
                f"Policy exception: {policy.rule_id}",
                f"On {project}",
                f"/exceptions/{policy.id}",
            )
        )
    templates = db.execute(
        select(TemplateException, GitLabProject.path_with_namespace)
        .join(GitLabProject, GitLabProject.id == TemplateException.project_id)
        .where(
            TemplateException.state == "approved",
            TemplateException.expires_at >= start,
            TemplateException.expires_at < end,
        )
    ).all()
    for template, project in templates:
        found.append(
            _exception_entry(
                template.expires_at.astimezone(UTC).date(),
                f"Template exception: {template.setting}",
                f"On {project}",
                "/templates",
            )
        )
    if compliance:
        for exception in db.scalars(
            select(ComplianceException).where(
                ComplianceException.state == "approved",
                ComplianceException.expires_on >= today,
                ComplianceException.expires_on <= until,
            )
        ):
            found.append(
                _exception_entry(
                    exception.expires_on,
                    f"Operating profile exception: {exception.control_id}",
                    "",
                    "/own-security",
                )
            )
    return found


def _exception_entry(on: date, title: str, where: str, path: str) -> Entry:
    detail = f"{where}; ends then" if where else "Ends then"
    return Entry(kind="exception", on=on, title=title, detail=detail, path=path, overdue=False)


def entries(db: Session, today: date, days: int, seen: Visible) -> list[Entry]:
    """Everything due within ``days`` of ``today``, and overdue, by date (overdue first)."""
    until = today + timedelta(days=days)
    found = [
        *_review_entries(db, today, until),
        *_record_entries(db, today, until),
        *_exception_entries(db, today, until, seen.compliance),
    ]
    if seen.evidence:
        found.extend(_evidence_entries(db, today, until, seen))
    return sorted(found, key=lambda e: (e.on, KINDS.index(e.kind), e.title))
