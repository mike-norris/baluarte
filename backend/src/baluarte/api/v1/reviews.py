"""The review queue: everything waiting for a second person's decision, in one response.

Each kind is read through its own list endpoint's query, with that endpoint's read permission;
a kind the caller may not read is left out, as its list would refuse them. ``can_decide`` applies
the decide permission and the rule that nobody decides their own proposal outside development
mode; the decide endpoints still check both.
"""

from collections.abc import Callable, Iterable
from datetime import UTC, date, datetime, time
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from baluarte.api.v1 import assessments as assessments_api
from baluarte.api.v1 import change_sets as change_sets_api
from baluarte.api.v1 import classifications as classifications_api
from baluarte.api.v1 import controls as controls_api
from baluarte.api.v1 import evidence_items as evidence_items_api
from baluarte.api.v1 import exceptions as exceptions_api
from baluarte.api.v1 import issue_plans as issue_plans_api
from baluarte.api.v1 import labels as labels_api
from baluarte.api.v1 import policy_changes as policy_changes_api
from baluarte.api.v1 import register_mappings as register_mappings_api
from baluarte.api.v1 import remediation as remediation_api
from baluarte.api.v1 import scope as scope_api
from baluarte.api.v1 import template_drift as template_drift_api
from baluarte.api.v1 import timesheets as timesheets_api
from baluarte.auth.dependencies import Principal, current_principal, database
from baluarte.auth.roles import Permission
from baluarte.compliance import exceptions as compliance_exceptions
from baluarte.db.models import Person
from baluarte.finance import classification as cls
from baluarte.settings import own_decision_refused
from baluarte.timecapture import timesheets
from baluarte.users import display_names

router = APIRouter(prefix="/reviews", tags=["reviews"])

ReviewKind = Literal[
    "baseline_change",
    "taxonomy",
    "label_plan",
    "issue_plan",
    "remediation_plan",
    "exception",
    "scope_exclusion",
    "mapping_change",
    "control_exception",
    "issue_mapping",
    "change_set",
    "template_exception",
    "evidence_item",
    "assessment",
    "classification",
    "timesheet",
]

# One page per kind; a kind with more waiting is listed in ``partial``.
PAGE = 200

# None: any signed-in user; the source itself keeps to what the caller may decide.
READ: dict[ReviewKind, Permission | None] = {
    "baseline_change": Permission.FINDINGS_READ,
    "taxonomy": Permission.FINDINGS_READ,
    "label_plan": Permission.FINDINGS_READ,
    "issue_plan": Permission.FINDINGS_READ,
    "remediation_plan": Permission.FINDINGS_READ,
    "exception": Permission.FINDINGS_READ,
    "scope_exclusion": Permission.INVENTORY_READ,
    "mapping_change": Permission.FINDINGS_READ,
    "control_exception": Permission.COMPLIANCE_READ,
    "issue_mapping": Permission.EVIDENCE_READ,
    "change_set": Permission.FINDINGS_READ,
    "template_exception": Permission.FINDINGS_READ,
    "evidence_item": Permission.EVIDENCE_READ,
    "assessment": Permission.EVIDENCE_READ,
    "classification": Permission.CLASSIFICATIONS_PROPOSE,
    "timesheet": None,
}

DECIDE: dict[ReviewKind, Permission | None] = {
    "baseline_change": Permission.POLICY_WRITE,
    "taxonomy": Permission.POLICY_WRITE,
    "label_plan": Permission.REMEDIATION_APPROVE,
    "issue_plan": Permission.REMEDIATION_APPROVE,
    "remediation_plan": Permission.REMEDIATION_APPROVE,
    "exception": Permission.EXCEPTION_APPROVE,
    "scope_exclusion": Permission.POLICY_WRITE,
    "mapping_change": Permission.POLICY_WRITE,
    "control_exception": Permission.SETTINGS_MANAGE,
    "issue_mapping": Permission.POLICY_WRITE,
    "change_set": Permission.CHANGES_APPROVE,
    "template_exception": Permission.EXCEPTION_APPROVE,
    "evidence_item": Permission.EVIDENCE_REVIEW,
    "assessment": Permission.ASSESSMENTS_REVIEW,
    "classification": Permission.CLASSIFICATIONS_APPROVE,
    "timesheet": None,
}

# Kinds read and decided only from the default workspace, like their own pages.
DEPLOYMENT_WIDE: frozenset[ReviewKind] = frozenset({"classification"})


class Proposer(BaseModel):
    user_id: int | None
    # A display name where one is known; otherwise the client names the user by ID.
    display_name: str | None


class ReviewItem(BaseModel):
    kind: ReviewKind
    id: int
    title: str
    proposed_by: Proposer
    proposed_at: datetime
    expires_at: datetime | None
    can_decide: bool
    # Set for a control mapping change, whose page is the control's.
    framework: str | None = None
    control_id: str | None = None
    # Set for an issue-to-control mapping, whose page is the issue's.
    project_id: int | None = None
    iid: int | None = None


class ReviewQueue(BaseModel):
    items: list[ReviewItem]
    # Kinds with more waiting than one page; the queue is then a lower bound.
    partial: list[ReviewKind]


class _Draft(BaseModel):
    """An item before ``can_decide`` is worked out."""

    id: int
    title: str
    proposed_by: Proposer
    proposed_at: datetime
    expires_at: datetime | None
    framework: str | None = None
    control_id: str | None = None
    project_id: int | None = None
    iid: int | None = None
    # Someone who already gave a first approval (a sensitive change set) cannot give the second.
    approved_by: int | None = None


Reader = Callable[[Principal, Session], tuple[list[_Draft], bool]]


def _baseline_changes(principal: Principal, db: Session) -> tuple[list[_Draft], bool]:
    page = policy_changes_api.list_changes(
        principal, db, state="proposed", kind=None, policy_name=None, before_id=None, limit=PAGE
    )
    return [
        _Draft(
            id=change.id,
            title=f"{change.policy_name} on {change.target_path}"
            if change.target_path
            else change.policy_name,
            proposed_by=Proposer(
                user_id=change.proposed_by.user_id, display_name=change.proposed_by.display_name
            ),
            proposed_at=change.proposed_at,
            expires_at=None,
        )
        for change in page.items
    ], page.next_before_id is not None


def _taxonomies(principal: Principal, db: Session) -> tuple[list[_Draft], bool]:
    view = labels_api.read_taxonomy(principal, db, as_of=None)
    return [
        _Draft(
            id=version.id,
            title=f"{version.name} v{version.version}",
            proposed_by=Proposer(
                user_id=version.proposed_by.user_id,
                display_name=version.proposed_by.display_name,
            ),
            proposed_at=version.proposed_at,
            expires_at=None,
        )
        for version in view.versions
        if version.state == "proposed"
    ], False


def _label_plans(principal: Principal, db: Session) -> tuple[list[_Draft], bool]:
    page = labels_api.list_plans(principal, db, state="submitted", after_id=None, limit=PAGE)
    return [
        _Draft(
            id=plan.id,
            title=f"Label plan {plan.id}: {plan.steps} steps",
            proposed_by=Proposer(
                user_id=plan.created_by.user_id, display_name=plan.created_by.display_name
            ),
            proposed_at=plan.created_at,
            expires_at=plan.expires_at,
        )
        for plan in page.items
    ], page.next_after_id is not None


def _issue_plans(principal: Principal, db: Session) -> tuple[list[_Draft], bool]:
    page = issue_plans_api.list_plans(principal, db, state="submitted", after_id=None, limit=PAGE)
    return [
        _Draft(
            id=plan.id,
            title=f"Issue plan {plan.id}: {plan.steps} steps",
            proposed_by=Proposer(
                user_id=plan.created_by.user_id, display_name=plan.created_by.display_name
            ),
            proposed_at=plan.created_at,
            expires_at=plan.expires_at,
        )
        for plan in page.items
    ], page.next_after_id is not None


def _remediation_plans(principal: Principal, db: Session) -> tuple[list[_Draft], bool]:
    page = remediation_api.list_plans(principal, db, state="submitted", after_id=None, limit=PAGE)
    names = display_names(db, {plan.created_by_user_id for plan in page.items})
    return [
        _Draft(
            id=plan.id,
            title=f"Remediation plan {plan.id}: {plan.steps} steps",
            proposed_by=Proposer(
                user_id=plan.created_by_user_id, display_name=names.get(plan.created_by_user_id)
            ),
            proposed_at=plan.submitted_at or plan.created_at,
            expires_at=plan.expires_at,
        )
        for plan in page.items
    ], page.next_after_id is not None


def _exceptions(principal: Principal, db: Session) -> tuple[list[_Draft], bool]:
    page = exceptions_api.list_exceptions(
        principal,
        db,
        state="requested",
        project=None,
        policy=None,
        rule=None,
        after_id=None,
        limit=PAGE,
    )
    return [
        _Draft(
            id=item.id,
            title=f"{item.policy_name} {item.rule_id} on {item.project.path}",
            proposed_by=Proposer(
                user_id=item.requested_by.user_id, display_name=item.requested_by.display_name
            ),
            proposed_at=item.requested_at,
            expires_at=None,
        )
        for item in page.items
    ], page.next_after_id is not None


def _scope_exclusions(principal: Principal, db: Session) -> tuple[list[_Draft], bool]:
    page = scope_api.list_exclusions(principal, db, state="proposed")
    return [
        _Draft(
            id=item.id,
            title=f"Stop monitoring {item.target_path or item.target_type}",
            proposed_by=Proposer(
                user_id=item.proposed_by.user_id, display_name=item.proposed_by.display_name
            ),
            proposed_at=item.proposed_at,
            expires_at=None,
        )
        for item in page.items
    ], False


def _mapping_changes(principal: Principal, db: Session) -> tuple[list[_Draft], bool]:
    page = controls_api.list_changes(
        principal, db, state="proposed", framework=None, control_id=None, before_id=None, limit=PAGE
    )
    return [
        _Draft(
            id=change.id,
            title=f"{change.framework.upper()} {change.control_id}",
            proposed_by=Proposer(
                user_id=change.proposed_by.user_id, display_name=change.proposed_by.display_name
            ),
            proposed_at=change.proposed_at,
            expires_at=None,
            framework=change.framework,
            control_id=change.control_id,
        )
        for change in page.items
    ], page.next_before_id is not None


def _issue_mappings(principal: Principal, db: Session) -> tuple[list[_Draft], bool]:
    page = register_mappings_api.list_mappings(
        principal,
        db,
        state="proposed",
        framework=None,
        control_id=None,
        period_id=None,
        before_id=None,
        limit=PAGE,
    )
    return [
        _Draft(
            id=item.id,
            title=f"{item.project}#{item.iid} for {item.framework.upper()} {item.control_id}",
            proposed_by=Proposer(
                user_id=item.proposed_by.user_id, display_name=item.proposed_by.display_name
            ),
            proposed_at=item.proposed_at,
            expires_at=None,
            framework=item.framework,
            control_id=item.control_id,
            project_id=item.project_id,
            iid=item.iid,
        )
        for item in page.items
    ], page.next_before_id is not None


def _control_exceptions(principal: Principal, db: Session) -> tuple[list[_Draft], bool]:
    del principal  # the caller has checked compliance:read, which guards this list
    rows = [row for row in compliance_exceptions.listing(db) if row.state == "proposed"]
    names = display_names(db, {row.requested_by_user_id for row in rows})
    return [
        _Draft(
            id=row.id,
            title=f"Control {row.control_id}",
            proposed_by=Proposer(
                user_id=row.requested_by_user_id,
                display_name=names.get(row.requested_by_user_id)
                if row.requested_by_user_id is not None
                else None,
            ),
            proposed_at=row.requested_at,
            expires_at=None,
        )
        for row in rows
    ], False


def _change_sets(principal: Principal, db: Session) -> tuple[list[_Draft], bool]:
    found = change_sets_api.list_change_sets(principal, db, state="proposed").change_sets
    return [
        _Draft(
            id=item.id,
            title=item.title,
            proposed_by=Proposer(
                user_id=item.created_by.user_id if item.created_by else None,
                display_name=item.created_by.display_name
                if item.created_by
                else ("Baluarte" if item.created_by_system else None),
            ),
            proposed_at=item.created_at,
            expires_at=item.expires_at,
            approved_by=item.first_approved_by.user_id if item.first_approved_by else None,
        )
        for item in found
    ], len(found) >= PAGE


def _template_exceptions(principal: Principal, db: Session) -> tuple[list[_Draft], bool]:
    found = template_drift_api.list_exceptions(
        principal, db, state="requested", project_id=None
    ).exceptions
    return [
        _Draft(
            id=item.id,
            title=f"{item.setting} on {item.project_path}",
            proposed_by=Proposer(
                user_id=item.requested_by.user_id, display_name=item.requested_by.display_name
            ),
            proposed_at=item.requested_at,
            expires_at=None,
            project_id=item.project_id,
        )
        for item in found
    ], False


def _evidence_items(principal: Principal, db: Session) -> tuple[list[_Draft], bool]:
    found = evidence_items_api.list_items(principal, db, state="submitted", control=None).items
    return [
        _Draft(
            id=item.id,
            title=item.title,
            proposed_by=Proposer(
                user_id=item.added_by.user_id, display_name=item.added_by.display_name
            ),
            proposed_at=item.submitted_at or item.added_at,
            expires_at=None,
        )
        for item in found
    ], False


def _assessments(principal: Principal, db: Session) -> tuple[list[_Draft], bool]:
    found = assessments_api.list_assessments(principal, db, state="submitted", control=None).items
    return [
        _Draft(
            id=item.id,
            title=_assessed(item),
            proposed_by=Proposer(
                user_id=item.assessor.user_id, display_name=item.assessor.display_name
            ),
            proposed_at=item.submitted_at or item.created_at,
            expires_at=None,
            framework=item.control.framework if item.control else None,
            control_id=item.control.control_id if item.control else None,
        )
        for item in found
    ], False


def _assessed(item: assessments_api.AssessmentOut) -> str:
    """What an assessment is of: a framework control or an own control."""
    if item.control is not None:
        return f"{item.control.framework.upper()} {item.control.control_id}: {item.control.title}"
    if item.own_control is not None:
        return f"{item.own_control.key}: {item.own_control.name}"
    return f"Assessment {item.id}"


def _classifications(principal: Principal, db: Session) -> tuple[list[_Draft], bool]:
    del principal  # the caller holds classifications:propose in the default workspace
    found = classifications_api._classifications(db, list(cls.classifications(db, ["proposed"])))
    return [
        _Draft(
            id=item.id,
            title=f"{item.target}: {item.proposed_capex_percent}% capital",
            proposed_by=Proposer(
                user_id=item.proposed_by.user_id, display_name=item.proposed_by.display_name
            ),
            proposed_at=item.proposed_at,
            expires_at=None,
        )
        for item in found
    ], False


def _timesheets(principal: Principal, db: Session) -> tuple[list[_Draft], bool]:
    # As on the timesheets page: an approver's people, or everyone's for an administrator, and
    # their own for those who decide it.
    rows = timesheets.queue(
        db,
        principal.user_id,
        timesheets_api._admin(principal),
        timesheets_api._decides_own(db, principal),
    )
    people = {
        person.id: person
        for person in db.scalars(select(Person).where(Person.id.in_({r.person_id for r in rows})))
    }
    drafts = []
    for row in rows:
        person = people.get(row.person_id)
        drafts.append(
            _Draft(
                id=row.id,
                title=f"{person.display_name if person else 'Someone'}: "
                f"{row.period_start:%b} {row.period_start.day} to "
                f"{row.period_end:%b} {row.period_end.day}"
                + (" (correction)" if row.corrects_id else ""),
                proposed_by=Proposer(
                    user_id=person.user_id if person else None,
                    display_name=person.display_name if person else None,
                ),
                proposed_at=row.submitted_at or datetime.now(UTC),
                expires_at=None,
            )
        )
    return drafts, False


SOURCES: dict[ReviewKind, Reader] = {
    "baseline_change": _baseline_changes,
    "taxonomy": _taxonomies,
    "label_plan": _label_plans,
    "issue_plan": _issue_plans,
    "remediation_plan": _remediation_plans,
    "exception": _exceptions,
    "scope_exclusion": _scope_exclusions,
    "mapping_change": _mapping_changes,
    "control_exception": _control_exceptions,
    "issue_mapping": _issue_mappings,
    "change_set": _change_sets,
    "template_exception": _template_exceptions,
    "evidence_item": _evidence_items,
    "assessment": _assessments,
    "classification": _classifications,
    "timesheet": _timesheets,
}

# The kinds the "waiting for review" notification counts (docs/NOTIFICATIONS.md); the kinds added
# for Waiting for you have notifications of their own, or none yet.
NOTIFIED: tuple[ReviewKind, ...] = (
    "baseline_change",
    "taxonomy",
    "label_plan",
    "issue_plan",
    "remediation_plan",
    "exception",
    "scope_exclusion",
    "mapping_change",
    "control_exception",
    "issue_mapping",
)

# Unexpiring items sort after any that expire.
_NEVER = datetime.combine(date.max, time.min, tzinfo=UTC)


def _sort_key(item: ReviewItem) -> tuple[datetime, datetime]:
    return (item.expires_at or _NEVER, item.proposed_at)


def queue(principal: Principal, db: Session, kinds: Iterable[ReviewKind]) -> ReviewQueue:
    items: list[ReviewItem] = []
    partial: list[ReviewKind] = []
    for kind in kinds:
        read = READ[kind]
        if read is not None and read not in principal.permissions:
            continue
        if kind in DEPLOYMENT_WIDE and not principal.in_default_workspace:
            continue
        drafts, more = SOURCES[kind](principal, db)
        if more:
            partial.append(kind)
        decide = DECIDE[kind]
        allowed = decide is None or decide in principal.permissions
        items.extend(
            ReviewItem(
                kind=kind,
                can_decide=allowed
                and not own_decision_refused(draft.proposed_by.user_id, principal.user_id)
                and draft.approved_by != principal.user_id,
                **draft.model_dump(exclude={"approved_by"}),
            )
            for draft in drafts
        )
    items.sort(key=_sort_key)
    return ReviewQueue(items=items, partial=partial)


@router.get(
    "",
    response_model=ReviewQueue,
    summary="Everything waiting for a second person's decision",
    description="Baseline changes, label taxonomies, label, issue and remediation plans, "
    "exceptions, monitoring exclusions, control mapping changes, compliance exceptions, "
    "issue-to-control mappings, template change sets and exceptions, evidence items, control "
    "assessments, cost classifications and timesheets that wait for review, soonest to expire "
    "first, then oldest. "
    "Only kinds the caller may read are included. `mine=true` keeps the caller's own "
    "proposals; `can_decide` says whether the "
    "caller may decide each item. Kinds with more than one page waiting are listed in `partial`.",
)
def list_reviews(
    principal: Annotated[Principal, Depends(current_principal)],
    db: Annotated[Session, Depends(database)],
    mine: Annotated[bool, Query()] = False,
) -> ReviewQueue:
    result = queue(principal, db, SOURCES)
    if mine:
        result.items = [
            item for item in result.items if item.proposed_by.user_id == principal.user_id
        ]
    return result
