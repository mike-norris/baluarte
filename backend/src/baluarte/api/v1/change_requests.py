"""Changes to request: open findings grouped by the one change that clears them (ADR-0030)."""

from datetime import date, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from baluarte import remedies
from baluarte.auth.dependencies import Principal, database, require
from baluarte.auth.roles import Permission
from baluarte.db.models import ChangeRecord, Evaluation, Finding, GitLabInstance, GitLabProject
from baluarte.workspaces import current_connection_id, current_settings

router = APIRouter(tags=["findings"])


class PlaceOut(BaseModel):
    label: str
    url: str | None
    finding_ids: list[int]
    detail: str | None
    clears_on: date | None


class ChangeRequestOut(BaseModel):
    key: str
    change: str
    who: remedies.Who
    who_scope: str
    kind: remedies.Kind
    severity: str
    baluarte_fix: bool
    finding_count: int
    clears_on: date | None
    places: list[PlaceOut]


class ChangeRequestPage(BaseModel):
    items: list[ChangeRequestOut]
    cannot_tell: int


def _failing_ids(observed: Any) -> list[int]:
    if not isinstance(observed, dict):
        return []
    return [int(item["id"]) for item in observed.get("failing", []) if isinstance(item, dict)]


def _newest_failures(db: Session, ids: set[int]) -> dict[int, datetime]:
    if not ids:
        return {}
    rows = db.execute(
        select(ChangeRecord.id, ChangeRecord.changed_at).where(ChangeRecord.id.in_(ids))
    ).all()
    return {row_id: changed for row_id, changed in rows if changed is not None}


@router.get(
    "/change-requests",
    response_model=ChangeRequestPage,
    summary="Changes to request: open findings grouped by the change that clears them",
    description="For the current connection's open findings, the one change that clears each, "
    "grouped: what to change (`change`), who makes it (`who`, and `who_scope` naming the group, "
    "organization or project when there is one), where (`places`, each with a provider link and "
    "the findings it clears) and its `kind`: `setting` clears when the next collection shows it "
    "changed; `past_activity` clears when the failing changes leave the rule's window, on "
    "`clears_on`; `not_a_problem` needs nobody, such as projects that no longer exist. "
    "`baluarte_fix` is true when a fix plan can make the change. `cannot_tell` counts open "
    "findings whose latest result is unknown for another reason. Worked out on each read; "
    "nothing is stored.",
)
def list_change_requests(
    principal: Annotated[Principal, Depends(require(Permission.FINDINGS_READ))],
    db: Annotated[Session, Depends(database)],
) -> ChangeRequestPage:
    settings = current_settings(db)
    instance_id = current_connection_id(db, settings) if settings is not None else None
    rows = db.execute(
        select(Finding, Evaluation, GitLabProject, GitLabInstance)
        .join(Evaluation, Evaluation.id == Finding.latest_evaluation_id)
        .join(GitLabProject, GitLabProject.id == Finding.project_id)
        .join(GitLabInstance, GitLabInstance.id == GitLabProject.instance_id)
        .where(GitLabProject.instance_id == (instance_id or 0), Finding.state == "open")
        .order_by(Finding.id)
    ).all()
    failing = [
        _failing_ids(evaluation.observed) if evaluation.rule_type in remedies.PAST_ACTIVITY else []
        for _, evaluation, _, _ in rows
    ]
    changed = _newest_failures(db, {i for ids in failing for i in ids})
    facts = []
    for (finding, evaluation, project, instance), ids in zip(rows, failing, strict=True):
        dates = [changed[i] for i in ids if i in changed]
        facts.append(
            remedies.Facts(
                finding_id=finding.id,
                severity=finding.severity,
                rule_type=evaluation.rule_type,
                outcome=finding.latest_outcome,
                reason=evaluation.reason,
                expected=evaluation.expected,
                observed=evaluation.observed,
                provider=instance.provider,
                base_url=instance.base_url,
                project_path=project.path_with_namespace,
                project_state=project.state,
                newest_failure=max(dates) if dates else None,
            )
        )
    grouped = remedies.requests(facts)
    covered = {i for request in grouped for place in request.places for i in place.finding_ids}
    cannot_tell = sum(
        1 for fact in facts if fact.outcome == "unknown" and fact.finding_id not in covered
    )
    return ChangeRequestPage(
        items=[
            ChangeRequestOut.model_validate(request, from_attributes=True) for request in grouped
        ],
        cannot_tell=cannot_tell,
    )
