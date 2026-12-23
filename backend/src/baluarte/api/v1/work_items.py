"""Work item search for forms that name provider work (ADR-0024)."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from baluarte import workitems
from baluarte.auth.dependencies import Principal, database, require
from baluarte.auth.roles import Permission

router = APIRouter(tags=["inventory"])

Kind = Literal["project", "epic", "issue", "merge_request"]


class WorkItemOut(BaseModel):
    kind: Kind
    # What a form sends: group/project, group/project#12, group/project!3 or group&5.
    reference: str
    title: str | None
    # The project, or for an epic the group, the item is in.
    container: str
    # opened, closed, merged or archived, when known.
    state: str | None
    # The provider's type: Epic, or for an issue Issue, Task, Story, Incident and so on, when read.
    type: str | None


class WorkItemsPage(BaseModel):
    items: list[WorkItemOut]


@router.get(
    "/work-items",
    response_model=WorkItemsPage,
    summary="Find a project, epic, issue or merge request by its words",
    description="Searches what Baluarte has read in this workspace, never the provider: "
    "projects by path or name, issues and epics by title or reference, merge requests by "
    "reference. An exact reference comes first. `kind` (repeatable) limits the kinds. Each "
    "result's `reference` is what the forms that name work take.",
)
def search_work_items(
    _: Annotated[Principal, Depends(require(Permission.INVENTORY_READ))],
    db: Annotated[Session, Depends(database)],
    q: Annotated[str | None, Query(max_length=200)] = None,
    kind: Annotated[list[Kind] | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=workitems.MAX_RESULTS)] = 20,
) -> WorkItemsPage:
    kinds = tuple(k for k in workitems.KINDS if kind is None or k in kind)
    found = workitems.search(db, q, kinds, limit)
    return WorkItemsPage(
        items=[
            WorkItemOut(
                kind=item.kind,  # type: ignore[arg-type]
                reference=item.reference,
                title=item.title,
                container=item.container,
                state=item.state,
                type=item.type,
            )
            for item in found
        ]
    )
