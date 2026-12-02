"""Planning structure (roadmap M18.1, docs/PORTFOLIO.md#planning-structure-m181).

Portfolios, programs, initiatives and milestones, at fixed levels, with product labels on
initiatives. ``portfolio:read`` (every role but auditor) lists them; ``portfolio:manage``
(administrators and managers) creates and changes them. Deployment-wide, so only from the default
workspace.
"""

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from baluarte.api.v1.controls import Person as Actor
from baluarte.api.v1.people import _by, _refused, actors
from baluarte.auth.dependencies import Principal, database, require_deployment
from baluarte.auth.roles import Permission
from baluarte.db.models import (
    Person,
    PlanAllocation,
    PlanAssumption,
    PlanBudget,
    PlanDependency,
    PlanItem,
    PlanItemChange,
    PlanLink,
    PlanRecordChange,
    PlanRisk,
    PlanStatus,
    Product,
    Team,
)
from baluarte.people import PeopleRefused
from baluarte.planning import capacity, links, money, risks
from baluarte.planning import items as plan

router = APIRouter(prefix="/portfolio", tags=["portfolio"])

Reader = Annotated[Principal, Depends(require_deployment(Permission.PORTFOLIO_READ))]
Manager = Annotated[Principal, Depends(require_deployment(Permission.PORTFOLIO_MANAGE))]
Db = Annotated[Session, Depends(database)]
Id = Annotated[int, Path(gt=0)]


class ProductOut(BaseModel):
    id: int
    name: str
    archived_at: datetime | None


class ItemOut(BaseModel):
    id: int
    level: plan.Level
    parent_id: int | None
    name: str
    description: str | None
    owner: Actor | None
    state: plan.State
    priority: plan.Priority
    start_on: date | None
    target_on: date | None
    products: list[ProductOut]
    created_by: Actor
    created_at: datetime
    updated_at: datetime


class ChangeOut(BaseModel):
    id: int
    field: str
    before: Any
    after: Any
    reason: str | None
    changed_by: Actor
    changed_at: datetime


class ItemDetail(ItemOut):
    children: list[ItemOut]
    history: list[ChangeOut]


class ItemIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    level: plan.Level
    parent_id: int | None = Field(default=None, gt=0)
    name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=10000)
    owner_user_id: int | None = Field(default=None, gt=0)
    state: plan.State = "proposed"
    priority: plan.Priority = "medium"
    start_on: date | None = None
    target_on: date | None = None


class ItemPatch(BaseModel):
    """Only the fields sent change; send ``null`` to clear a description, owner or date."""

    model_config = ConfigDict(extra="forbid")

    parent_id: int | None = Field(default=None, gt=0)
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=10000)
    owner_user_id: int | None = Field(default=None, gt=0)
    state: plan.State | None = None
    priority: plan.Priority | None = None
    start_on: date | None = None
    target_on: date | None = None
    reason: str | None = Field(default=None, max_length=2000)


class ProductsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_ids: list[int] = Field(max_length=50)
    reason: str | None = Field(default=None, max_length=2000)


class ProductIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=100)


def _product(p: Product) -> ProductOut:
    return ProductOut(id=p.id, name=p.name, archived_at=p.archived_at)


def _items(db: Session, rows: list[PlanItem]) -> list[ItemOut]:
    named = actors(
        db,
        [(r.created_by, r.created_by_user_id) for r in rows]
        + [(f"user:{r.owner_user_id}", r.owner_user_id) for r in rows if r.owner_user_id],
    )
    labels = plan.labels(db, [r.id for r in rows])
    return [
        ItemOut(
            id=r.id,
            level=r.level,  # type: ignore[arg-type]
            parent_id=r.parent_id,
            name=r.name,
            description=r.description,
            owner=named.get((f"user:{r.owner_user_id}", r.owner_user_id))
            if r.owner_user_id
            else None,
            state=r.state,  # type: ignore[arg-type]
            priority=r.priority,  # type: ignore[arg-type]
            start_on=r.start_on,
            target_on=r.target_on,
            products=[_product(p) for p in labels.get(r.id, [])],
            created_by=named[(r.created_by, r.created_by_user_id)],
            created_at=r.created_at,
            updated_at=r.updated_at,
        )
        for r in rows
    ]


def _history(db: Session, rows: list[PlanItemChange]) -> list[ChangeOut]:
    named = actors(db, [(r.changed_by, r.changed_by_user_id) for r in rows])
    return [
        ChangeOut(
            id=r.id,
            field=r.field,
            before=r.before,
            after=r.after,
            reason=r.reason,
            changed_by=named[(r.changed_by, r.changed_by_user_id)],
            changed_at=r.changed_at,
        )
        for r in rows
    ]


def _detail(db: Session, row: PlanItem) -> ItemDetail:
    base = _items(db, [row])[0]
    return ItemDetail(
        **base.model_dump(),
        children=_items(db, list(plan.children(db, row.id))),
        history=_history(db, list(plan.history(db, row.id))),
    )


def _not_found() -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, "No such plan item")


@router.get("/items", response_model=list[ItemOut], summary="Every plan item, for the tree")
def list_items(principal: Reader, db: Db, include_closed: bool = True) -> list[ItemOut]:
    return _items(db, list(plan.items(db, include_closed=include_closed)))


@router.get("/items/{item_id}", response_model=ItemDetail, summary="A plan item and its history")
def get_item(principal: Reader, db: Db, item_id: Id) -> ItemDetail:
    row = db.get(PlanItem, item_id)
    if row is None:
        raise _not_found()
    return _detail(db, row)


@router.post(
    "/items",
    response_model=ItemDetail,
    status_code=status.HTTP_201_CREATED,
    summary="Create a portfolio, program, initiative or milestone",
)
def create_item(principal: Manager, db: Db, body: ItemIn) -> ItemDetail:
    try:
        row = plan.create(
            db,
            body.level,
            body.name,
            _by(principal),
            parent_id=body.parent_id,
            description=body.description,
            owner_user_id=body.owner_user_id,
            state=body.state,
            priority=body.priority,
            start_on=body.start_on,
            target_on=body.target_on,
        )
    except PeopleRefused as error:
        db.rollback()
        raise _refused(error) from error
    db.commit()
    return _detail(db, row)


@router.patch("/items/{item_id}", response_model=ItemDetail, summary="Change a plan item")
def change_item(principal: Manager, db: Db, item_id: Id, body: ItemPatch) -> ItemDetail:
    sent = body.model_fields_set - {"reason"}
    values = {f: getattr(body, f) for f in sent}
    clear = frozenset(f for f, v in values.items() if v is None)
    try:
        row = plan.update(
            db,
            item_id,
            plan.Changes(**{f: v for f, v in values.items() if v is not None}, clear=clear),
            body.reason,
            _by(principal),
        )
    except plan.UnknownItem as error:
        raise _not_found() from error
    except PeopleRefused as error:
        db.rollback()
        raise _refused(error) from error
    db.commit()
    return _detail(db, row)


@router.put("/items/{item_id}/products", response_model=ItemDetail, summary="Label an initiative")
def label_item(principal: Manager, db: Db, item_id: Id, body: ProductsIn) -> ItemDetail:
    try:
        plan.set_products(db, item_id, body.product_ids, body.reason, _by(principal))
    except plan.UnknownItem as error:
        raise _not_found() from error
    except PeopleRefused as error:
        db.rollback()
        raise _refused(error) from error
    db.commit()
    row = db.get(PlanItem, item_id)
    assert row is not None  # noqa: S101 - just labeled
    return _detail(db, row)


@router.get("/products", response_model=list[ProductOut], summary="Product labels")
def list_products(principal: Reader, db: Db, archived: bool = False) -> list[ProductOut]:
    return [_product(p) for p in plan.products(db, archived=archived)]


@router.post(
    "/products",
    response_model=ProductOut,
    status_code=status.HTTP_201_CREATED,
    summary="Add a product label",
)
def add_product(principal: Manager, db: Db, body: ProductIn) -> ProductOut:
    try:
        row = plan.add_product(db, body.name, _by(principal))
    except PeopleRefused as error:
        db.rollback()
        raise _refused(error) from error
    db.commit()
    return _product(row)


@router.post(
    "/products/{product_id}/archive", response_model=ProductOut, summary="Archive a product label"
)
def archive_product(principal: Manager, db: Db, product_id: Id) -> ProductOut:
    try:
        row = plan.archive_product(db, product_id, _by(principal))
    except plan.UnknownItem as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such product") from error
    except PeopleRefused as error:
        db.rollback()
        raise _refused(error) from error
    db.commit()
    return _product(row)


# Links to provider work (M18.2) -------------------------------------------------------------


class LinkOut(BaseModel):
    id: int
    item_id: int
    scope: str
    target_kind: str
    target_key: str
    connection_id: int
    reference: str
    effective_from: date
    effective_to: date | None
    reason: str | None
    created_by: Actor
    created_at: datetime
    ended_by: Actor | None
    ended_at: datetime | None
    end_reason: str | None


class LinkIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reference: str = Field(min_length=1, max_length=500)
    # Needed only when the path exists on more than one connection.
    connection_id: int | None = Field(default=None, gt=0)
    effective_from: date | None = None
    reason: str | None = Field(default=None, max_length=2000)


class EndIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    effective_to: date
    reason: str = Field(min_length=1, max_length=2000)


class DeliveryOut(BaseModel):
    on: date
    issues_open: int
    issues_closed: int
    issues_unknown: int
    merged: int
    merge_requests_unknown: int
    read_at: datetime | None
    notes: list[str]


def _links(db: Session, rows: list[PlanLink]) -> list[LinkOut]:
    named = actors(
        db,
        [(r.created_by, r.created_by_user_id) for r in rows]
        + [(r.ended_by, r.ended_by_user_id) for r in rows],
    )
    return [
        LinkOut(
            id=r.id,
            item_id=r.item_id,
            scope=r.scope,
            target_kind=r.target_kind,
            target_key=r.target_key,
            connection_id=r.instance_id,
            reference=r.reference,
            effective_from=r.effective_from,
            effective_to=r.effective_to,
            reason=r.reason,
            created_by=named[(r.created_by, r.created_by_user_id)],
            created_at=r.created_at,
            ended_by=named.get((r.ended_by, r.ended_by_user_id)) if r.ended_by else None,
            ended_at=r.ended_at,
            end_reason=r.end_reason,
        )
        for r in rows
    ]


@router.get("/items/{item_id}/links", response_model=list[LinkOut], summary="An item's links")
def list_links(
    principal: Reader, db: Db, item_id: Id, include_ended: bool = False
) -> list[LinkOut]:
    if db.get(PlanItem, item_id) is None:
        raise _not_found()
    return _links(db, list(links.links(db, item_id, include_ended=include_ended)))


@router.post(
    "/items/{item_id}/links",
    response_model=LinkOut,
    status_code=status.HTTP_201_CREATED,
    summary="Link provider work to an initiative or milestone",
)
def add_link(principal: Manager, db: Db, item_id: Id, body: LinkIn) -> LinkOut:
    try:
        row = links.add(
            db,
            item_id,
            body.reference,
            body.effective_from or datetime.now(UTC).date(),
            body.reason,
            _by(principal),
            body.connection_id,
        )
    except plan.UnknownItem as error:
        raise _not_found() from error
    except PeopleRefused as error:
        db.rollback()
        raise _refused(error) from error
    db.commit()
    return _links(db, [row])[0]


@router.post("/links/{link_id}/end", response_model=LinkOut, summary="End a link")
def end_link(principal: Manager, db: Db, link_id: Id, body: EndIn) -> LinkOut:
    try:
        row = links.end(db, link_id, body.effective_to, body.reason, _by(principal))
    except links.UnknownLink as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such link") from error
    except PeopleRefused as error:
        db.rollback()
        raise _refused(error) from error
    db.commit()
    return _links(db, [row])[0]


@router.get(
    "/items/{item_id}/delivery",
    response_model=DeliveryOut,
    summary="What the providers report for an item's linked work",
)
def get_delivery(principal: Reader, db: Db, item_id: Id, on: date | None = None) -> DeliveryOut:
    day = on or datetime.now(UTC).date()
    try:
        found = links.delivery(db, item_id, day)
    except plan.UnknownItem as error:
        raise _not_found() from error
    return DeliveryOut(
        on=day,
        issues_open=found.issues_open,
        issues_closed=found.issues_closed,
        issues_unknown=found.issues_unknown,
        merged=found.merged,
        merge_requests_unknown=found.merge_requests_unknown,
        read_at=found.read_at,
        notes=found.notes,
    )


# Dependencies, risks, assumptions and delivery status (M18.3) --------------------------------


class DependencyOut(BaseModel):
    id: int
    item_id: int
    item_name: str
    depends_on_id: int
    depends_on_name: str
    depends_on_target_on: date | None
    kind: risks.DependencyKind
    late: bool
    reason: str | None
    created_by: Actor
    created_at: datetime


class DependencyIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    depends_on_id: int = Field(gt=0)
    kind: risks.DependencyKind = "blocks"
    reason: str | None = Field(default=None, max_length=2000)


class ReasonIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=1, max_length=2000)


class RecordChangeOut(BaseModel):
    field: str
    before: Any
    after: Any
    reason: str | None
    changed_by: Actor
    changed_at: datetime


class RiskOut(BaseModel):
    id: int
    item_id: int
    title: str
    owner: Actor | None
    likelihood: risks.RiskLevel
    impact: risks.RiskLevel
    mitigation: str | None
    state: risks.RiskState
    state_reason: str | None
    review_on: date | None
    review_due: bool
    created_by: Actor
    created_at: datetime
    updated_at: datetime
    history: list[RecordChangeOut]


class RiskIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=200)
    owner_user_id: int | None = Field(default=None, gt=0)
    likelihood: risks.RiskLevel
    impact: risks.RiskLevel
    mitigation: str | None = Field(default=None, max_length=10000)
    review_on: date | None = None


class RiskPatch(BaseModel):
    """Only the fields sent change; send ``null`` to clear an owner, mitigation or review date."""

    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=200)
    owner_user_id: int | None = Field(default=None, gt=0)
    likelihood: risks.RiskLevel | None = None
    impact: risks.RiskLevel | None = None
    mitigation: str | None = Field(default=None, max_length=10000)
    state: risks.RiskState | None = None
    state_reason: str | None = Field(default=None, max_length=2000)
    review_on: date | None = None
    reason: str | None = Field(default=None, max_length=2000)


class AssumptionOut(BaseModel):
    id: int
    item_id: int
    statement: str
    owner: Actor | None
    check_by: date | None
    check_due: bool
    state: risks.AssumptionState
    created_by: Actor
    created_at: datetime
    updated_at: datetime
    history: list[RecordChangeOut]


class AssumptionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    statement: str = Field(min_length=1, max_length=2000)
    owner_user_id: int | None = Field(default=None, gt=0)
    check_by: date | None = None


class AssumptionPatch(BaseModel):
    """Only the fields sent change; send ``null`` to clear an owner or check-by date."""

    model_config = ConfigDict(extra="forbid")

    statement: str | None = Field(default=None, min_length=1, max_length=2000)
    owner_user_id: int | None = Field(default=None, gt=0)
    check_by: date | None = None
    state: risks.AssumptionState | None = None
    reason: str | None = Field(default=None, max_length=2000)


class StatusOut(BaseModel):
    id: int
    status: risks.Status
    note: str | None
    reported_by: Actor
    reported_at: datetime


class StatusIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: risks.Status
    note: str | None = Field(default=None, max_length=2000)


class MilestoneDate(BaseModel):
    id: int
    name: str
    state: plan.State
    target_on: date | None
    late: bool


class StandingOut(BaseModel):
    """An initiative's standing: the manager's reports, what the providers report and its
    milestones' dates, side by side. Never combined into a score."""

    on: date
    statuses: list[StatusOut]
    delivery: DeliveryOut
    milestones: list[MilestoneDate]
    dependencies: list[DependencyOut]
    open_risks: int
    broken_assumptions: int


def _today() -> date:
    return datetime.now(UTC).date()


def _dependencies(db: Session, rows: list[PlanDependency]) -> list[DependencyOut]:
    named = actors(db, [(r.created_by, r.created_by_user_id) for r in rows])
    ids = {r.item_id for r in rows} | {r.depends_on_id for r in rows}
    found = {i.id: i for i in (db.get(PlanItem, i) for i in ids) if i is not None}
    today = _today()
    return [
        DependencyOut(
            id=r.id,
            item_id=r.item_id,
            item_name=found[r.item_id].name,
            depends_on_id=r.depends_on_id,
            depends_on_name=found[r.depends_on_id].name,
            depends_on_target_on=found[r.depends_on_id].target_on,
            kind=r.kind,  # type: ignore[arg-type]
            late=risks.late(found[r.depends_on_id], r.kind, today),
            reason=r.reason,
            created_by=named[(r.created_by, r.created_by_user_id)],
            created_at=r.created_at,
        )
        for r in rows
    ]


def _owners(
    db: Session, rows: list[Any], kind: Literal["risk", "assumption"]
) -> tuple[dict[tuple[str, int | None], Actor], dict[int, list[PlanRecordChange]]]:
    history = {r.id: list(risks.record_history(db, kind, r.id)) for r in rows}
    named = actors(
        db,
        [(r.created_by, r.created_by_user_id) for r in rows]
        + [(f"user:{r.owner_user_id}", r.owner_user_id) for r in rows if r.owner_user_id]
        + [(c.changed_by, c.changed_by_user_id) for cs in history.values() for c in cs],
    )
    return named, history


def _changes(
    named: dict[tuple[str, int | None], Actor], rows: list[PlanRecordChange]
) -> list[RecordChangeOut]:
    return [
        RecordChangeOut(
            field=c.field,
            before=c.before,
            after=c.after,
            reason=c.reason,
            changed_by=named[(c.changed_by, c.changed_by_user_id)],
            changed_at=c.changed_at,
        )
        for c in rows
    ]


def _owner_of(named: dict[tuple[str, int | None], Actor], user_id: int | None) -> Actor | None:
    return named.get((f"user:{user_id}", user_id)) if user_id else None


def _risks(db: Session, rows: list[PlanRisk]) -> list[RiskOut]:
    named, history = _owners(db, rows, "risk")
    today = _today()
    return [
        RiskOut(
            id=r.id,
            item_id=r.item_id,
            title=r.title,
            owner=_owner_of(named, r.owner_user_id),
            likelihood=r.likelihood,  # type: ignore[arg-type]
            impact=r.impact,  # type: ignore[arg-type]
            mitigation=r.mitigation,
            state=r.state,  # type: ignore[arg-type]
            state_reason=r.state_reason,
            review_on=r.review_on,
            review_due=r.state in ("open", "accepted")
            and r.review_on is not None
            and r.review_on <= today,
            created_by=named[(r.created_by, r.created_by_user_id)],
            created_at=r.created_at,
            updated_at=r.updated_at,
            history=_changes(named, history[r.id]),
        )
        for r in rows
    ]


def _assumptions(db: Session, rows: list[PlanAssumption]) -> list[AssumptionOut]:
    named, history = _owners(db, rows, "assumption")
    today = _today()
    return [
        AssumptionOut(
            id=r.id,
            item_id=r.item_id,
            statement=r.statement,
            owner=_owner_of(named, r.owner_user_id),
            check_by=r.check_by,
            check_due=r.state == "open" and r.check_by is not None and r.check_by <= today,
            state=r.state,  # type: ignore[arg-type]
            created_by=named[(r.created_by, r.created_by_user_id)],
            created_at=r.created_at,
            updated_at=r.updated_at,
            history=_changes(named, history[r.id]),
        )
        for r in rows
    ]


def _statuses(db: Session, rows: list[PlanStatus]) -> list[StatusOut]:
    named = actors(db, [(r.reported_by, r.reported_by_user_id) for r in rows])
    return [
        StatusOut(
            id=r.id,
            status=r.status,  # type: ignore[arg-type]
            note=r.note,
            reported_by=named[(r.reported_by, r.reported_by_user_id)],
            reported_at=r.reported_at,
        )
        for r in rows
    ]


def _patch(body: BaseModel) -> tuple[dict[str, Any], frozenset[str]]:
    sent = body.model_fields_set - {"reason"}
    values = {f: getattr(body, f) for f in sent}
    return (
        {f: v for f, v in values.items() if v is not None},
        frozenset(f for f, v in values.items() if v is None),
    )


def _write(db: Session, action: Any) -> Any:
    try:
        row = action()
    except (plan.UnknownItem, risks.UnknownRecord) as error:
        raise _not_found() from error
    except PeopleRefused as error:
        db.rollback()
        raise _refused(error) from error
    db.commit()
    return row


@router.get(
    "/items/{item_id}/dependencies",
    response_model=list[DependencyOut],
    summary="An item's open dependencies, both ways",
)
def list_dependencies(principal: Reader, db: Db, item_id: Id) -> list[DependencyOut]:
    if db.get(PlanItem, item_id) is None:
        raise _not_found()
    return _dependencies(db, list(risks.dependencies(db, item_id)))


@router.post(
    "/items/{item_id}/dependencies",
    response_model=DependencyOut,
    status_code=status.HTTP_201_CREATED,
    summary="Record that an item depends on another",
)
def add_dependency(principal: Manager, db: Db, item_id: Id, body: DependencyIn) -> DependencyOut:
    row = _write(
        db,
        lambda: risks.add_dependency(
            db, item_id, body.depends_on_id, body.kind, body.reason, _by(principal)
        ),
    )
    return _dependencies(db, [row])[0]


@router.post(
    "/dependencies/{dependency_id}/end", response_model=DependencyOut, summary="End a dependency"
)
def end_dependency(principal: Manager, db: Db, dependency_id: Id, body: ReasonIn) -> DependencyOut:
    row = _write(db, lambda: risks.end_dependency(db, dependency_id, body.reason, _by(principal)))
    return _dependencies(db, [row])[0]


@router.get("/items/{item_id}/risks", response_model=list[RiskOut], summary="An item's risks")
def list_risks(principal: Reader, db: Db, item_id: Id) -> list[RiskOut]:
    if db.get(PlanItem, item_id) is None:
        raise _not_found()
    return _risks(db, list(risks.risks(db, item_id)))


@router.post(
    "/items/{item_id}/risks",
    response_model=RiskOut,
    status_code=status.HTTP_201_CREATED,
    summary="Record a risk",
)
def add_risk(principal: Manager, db: Db, item_id: Id, body: RiskIn) -> RiskOut:
    row = _write(
        db,
        lambda: risks.add_risk(
            db,
            item_id,
            body.title,
            body.likelihood,
            body.impact,
            _by(principal),
            owner_user_id=body.owner_user_id,
            mitigation=body.mitigation,
            review_on=body.review_on,
        ),
    )
    return _risks(db, [row])[0]


@router.patch("/risks/{risk_id}", response_model=RiskOut, summary="Change a risk")
def change_risk(principal: Manager, db: Db, risk_id: Id, body: RiskPatch) -> RiskOut:
    values, clear = _patch(body)
    row = _write(
        db,
        lambda: risks.change_risk(
            db, risk_id, risks.RiskChanges(**values, clear=clear), body.reason, _by(principal)
        ),
    )
    return _risks(db, [row])[0]


@router.get(
    "/items/{item_id}/assumptions",
    response_model=list[AssumptionOut],
    summary="An initiative's assumptions",
)
def list_assumptions(principal: Reader, db: Db, item_id: Id) -> list[AssumptionOut]:
    if db.get(PlanItem, item_id) is None:
        raise _not_found()
    return _assumptions(db, list(risks.assumptions(db, item_id)))


@router.post(
    "/items/{item_id}/assumptions",
    response_model=AssumptionOut,
    status_code=status.HTTP_201_CREATED,
    summary="State an assumption",
)
def add_assumption(principal: Manager, db: Db, item_id: Id, body: AssumptionIn) -> AssumptionOut:
    row = _write(
        db,
        lambda: risks.add_assumption(
            db,
            item_id,
            body.statement,
            _by(principal),
            owner_user_id=body.owner_user_id,
            check_by=body.check_by,
        ),
    )
    return _assumptions(db, [row])[0]


@router.patch(
    "/assumptions/{assumption_id}", response_model=AssumptionOut, summary="Change an assumption"
)
def change_assumption(
    principal: Manager, db: Db, assumption_id: Id, body: AssumptionPatch
) -> AssumptionOut:
    values, clear = _patch(body)
    row = _write(
        db,
        lambda: risks.change_assumption(
            db,
            assumption_id,
            risks.AssumptionChanges(**values, clear=clear),
            body.reason,
            _by(principal),
        ),
    )
    return _assumptions(db, [row])[0]


@router.post(
    "/items/{item_id}/status",
    response_model=StatusOut,
    status_code=status.HTTP_201_CREATED,
    summary="Report an initiative's delivery status",
)
def report_status(principal: Manager, db: Db, item_id: Id, body: StatusIn) -> StatusOut:
    row = _write(
        db, lambda: risks.report_status(db, item_id, body.status, body.note, _by(principal))
    )
    return _statuses(db, [row])[0]


@router.get(
    "/items/{item_id}/standing",
    response_model=StandingOut,
    summary="An initiative's status reports, delivery, milestones and dependencies",
)
def get_standing(principal: Reader, db: Db, item_id: Id) -> StandingOut:
    item = db.get(PlanItem, item_id)
    if item is None or item.level != "initiative":
        raise _not_found()
    today = _today()
    milestones = [
        MilestoneDate(
            id=m.id,
            name=m.name,
            state=m.state,  # type: ignore[arg-type]
            target_on=m.target_on,
            late=m.state not in risks.FINISHED and m.target_on is not None and m.target_on < today,
        )
        for m in plan.children(db, item_id)
    ]
    return StandingOut(
        on=today,
        statuses=_statuses(db, list(risks.statuses(db, item_id))),
        delivery=get_delivery(principal, db, item_id, today),
        milestones=milestones,
        dependencies=_dependencies(db, list(risks.dependencies(db, item_id))),
        open_risks=sum(1 for r in risks.risks(db, item_id) if r.state == "open"),
        broken_assumptions=sum(1 for a in risks.assumptions(db, item_id) if a.state == "broken"),
    )


# Teams, capacity and allocations (M18.4) ------------------------------------------------------


class MemberOut(BaseModel):
    id: int
    person_id: int
    name: str
    start_on: date
    end_on: date | None


class TeamOut(BaseModel):
    id: int
    name: str
    lead_person_id: int | None
    lead_name: str | None
    archived_at: datetime | None
    members: list[MemberOut]


class TeamIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=100)
    lead_person_id: int | None = Field(default=None, gt=0)


class TeamPatch(BaseModel):
    """Only the fields sent change; send ``null`` to clear the lead."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=100)
    lead_person_id: int | None = Field(default=None, gt=0)


class MemberIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    person_id: int = Field(gt=0)
    start_on: date


class MemberEnd(BaseModel):
    model_config = ConfigDict(extra="forbid")

    end_on: date


class AllocationOut(BaseModel):
    id: int
    item_id: int
    month: date
    person_id: int | None
    team_id: int | None
    percent: int
    reason: str | None
    created_by: Actor
    created_at: datetime


class AllocationIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    month: date
    person_id: int | None = Field(default=None, gt=0)
    team_id: int | None = Field(default=None, gt=0)
    percent: int = Field(gt=0, le=100)
    reason: str | None = Field(default=None, max_length=2000)


class ShareOut(BaseModel):
    item_id: int
    item_name: str
    percent: int
    planned_minutes: int
    team_id: int | None


class PersonMonthOut(BaseModel):
    person_id: int
    name: str
    capacity_minutes: int
    planned_minutes: int
    over_allocated: bool
    approved_minutes: int
    shares: list[ShareOut]


class TeamMonthOut(BaseModel):
    team_id: int
    name: str
    members: int
    capacity_minutes: int
    planned_minutes: int


class InitiativeMonthOut(BaseModel):
    item_id: int
    name: str
    planned_minutes: int


class MonthPlanOut(BaseModel):
    """Planned minutes are estimates from allocations; approved minutes are the actuals."""

    month: date
    people: list[PersonMonthOut]
    teams: list[TeamMonthOut]
    initiatives: list[InitiativeMonthOut]


def _teams(db: Session, rows: list[Team]) -> list[TeamOut]:
    found = capacity.members(db, [t.id for t in rows])
    ids = {m.person_id for ms in found.values() for m in ms} | {
        t.lead_person_id for t in rows if t.lead_person_id is not None
    }
    names = dict(db.execute(select(Person.id, Person.display_name).where(Person.id.in_(ids))).all())
    return [
        TeamOut(
            id=t.id,
            name=t.name,
            lead_person_id=t.lead_person_id,
            lead_name=names.get(t.lead_person_id) if t.lead_person_id else None,
            archived_at=t.archived_at,
            members=[
                MemberOut(
                    id=m.id,
                    person_id=m.person_id,
                    name=names.get(m.person_id, ""),
                    start_on=m.start_on,
                    end_on=m.end_on,
                )
                for m in found[t.id]
            ],
        )
        for t in rows
    ]


def _allocations(db: Session, rows: list[PlanAllocation]) -> list[AllocationOut]:
    named = actors(db, [(r.created_by, r.created_by_user_id) for r in rows])
    return [
        AllocationOut(
            id=r.id,
            item_id=r.item_id,
            month=r.month,
            person_id=r.person_id,
            team_id=r.team_id,
            percent=r.percent,
            reason=r.reason,
            created_by=named[(r.created_by, r.created_by_user_id)],
            created_at=r.created_at,
        )
        for r in rows
    ]


def _team_write(db: Session, action: Any) -> Any:
    try:
        row = action()
    except capacity.UnknownTeam as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such team") from error
    except (capacity.UnknownRecord, plan.UnknownItem) as error:
        raise _not_found() from error
    except PeopleRefused as error:
        db.rollback()
        raise _refused(error) from error
    db.commit()
    return row


@router.get("/teams", response_model=list[TeamOut], summary="Teams and their members")
def list_teams(principal: Reader, db: Db, include_archived: bool = False) -> list[TeamOut]:
    return _teams(db, list(capacity.teams(db, archived=include_archived)))


@router.post(
    "/teams", response_model=TeamOut, status_code=status.HTTP_201_CREATED, summary="Add a team"
)
def create_team(principal: Manager, db: Db, body: TeamIn) -> TeamOut:
    row = _team_write(
        db, lambda: capacity.create_team(db, body.name, body.lead_person_id, _by(principal))
    )
    return _teams(db, [row])[0]


@router.patch(
    "/teams/{team_id}", response_model=TeamOut, summary="Rename a team or change its lead"
)
def change_team(principal: Manager, db: Db, team_id: Id, body: TeamPatch) -> TeamOut:
    sent = body.model_fields_set
    row = _team_write(
        db,
        lambda: capacity.change_team(
            db,
            team_id,
            _by(principal),
            name=body.name,
            lead_person_id=body.lead_person_id,
            clear_lead="lead_person_id" in sent and body.lead_person_id is None,
        ),
    )
    return _teams(db, [row])[0]


@router.post("/teams/{team_id}/archive", response_model=TeamOut, summary="Archive a team")
def archive_team(principal: Manager, db: Db, team_id: Id) -> TeamOut:
    row = _team_write(db, lambda: capacity.archive_team(db, team_id, _by(principal)))
    return _teams(db, [row])[0]


@router.post(
    "/teams/{team_id}/members",
    response_model=TeamOut,
    status_code=status.HTTP_201_CREATED,
    summary="Add a person to a team from a date",
)
def add_member(principal: Manager, db: Db, team_id: Id, body: MemberIn) -> TeamOut:
    _team_write(
        db,
        lambda: capacity.add_member(db, team_id, body.person_id, body.start_on, _by(principal)),
    )
    team = db.get(Team, team_id)
    assert team is not None  # noqa: S101 - just added to
    return _teams(db, [team])[0]


@router.post("/members/{member_id}/end", response_model=TeamOut, summary="End a membership")
def end_member(principal: Manager, db: Db, member_id: Id, body: MemberEnd) -> TeamOut:
    row = _team_write(db, lambda: capacity.end_member(db, member_id, body.end_on, _by(principal)))
    team = db.get(Team, row.team_id)
    assert team is not None  # noqa: S101 - membership's team
    return _teams(db, [team])[0]


@router.get(
    "/allocations", response_model=list[AllocationOut], summary="Current allocations (plans)"
)
def list_allocations(
    principal: Reader, db: Db, month: date | None = None, item_id: int | None = None
) -> list[AllocationOut]:
    return _allocations(db, list(capacity.allocations(db, month=month, item_id=item_id)))


@router.post(
    "/items/{item_id}/allocations",
    response_model=AllocationOut,
    status_code=status.HTTP_201_CREATED,
    summary="Set a person's or team's share of an initiative for a month",
)
def allocate(principal: Manager, db: Db, item_id: Id, body: AllocationIn) -> AllocationOut:
    row = _team_write(
        db,
        lambda: capacity.allocate(
            db,
            item_id,
            body.month,
            body.percent,
            _by(principal),
            person_id=body.person_id,
            team_id=body.team_id,
            reason=body.reason,
        ),
    )
    return _allocations(db, [row])[0]


@router.post(
    "/allocations/{allocation_id}/withdraw",
    response_model=AllocationOut,
    summary="Withdraw an allocation",
)
def withdraw_allocation(principal: Manager, db: Db, allocation_id: Id) -> AllocationOut:
    row = _team_write(db, lambda: capacity.withdraw(db, allocation_id, _by(principal)))
    return _allocations(db, [row])[0]


@router.get(
    "/capacity",
    response_model=MonthPlanOut,
    summary="Capacity, planned and approved minutes per person, team and initiative for a month",
)
def month_capacity(principal: Manager, db: Db, month: date) -> MonthPlanOut:
    found = capacity.month_plan(db, month)
    return MonthPlanOut(
        month=found.month,
        people=[
            PersonMonthOut(
                person_id=p.person_id,
                name=p.name,
                capacity_minutes=p.capacity_minutes,
                planned_minutes=p.planned_minutes,
                over_allocated=p.over_allocated,
                approved_minutes=p.approved_minutes,
                shares=[
                    ShareOut(
                        item_id=s.item_id,
                        item_name=s.item_name,
                        percent=s.percent,
                        planned_minutes=s.minutes,
                        team_id=s.team_id,
                    )
                    for s in p.shares
                ],
            )
            for p in found.people
        ],
        teams=[
            TeamMonthOut(
                team_id=t.team_id,
                name=t.name,
                members=t.members,
                capacity_minutes=t.capacity_minutes,
                planned_minutes=t.planned_minutes,
            )
            for t in found.teams
        ],
        initiatives=[
            InitiativeMonthOut(item_id=i.item_id, name=i.name, planned_minutes=i.planned_minutes)
            for i in found.initiatives
        ],
    )


class PersonRef(BaseModel):
    id: int
    name: str


@router.get(
    "/people", response_model=list[PersonRef], summary="Active people, to put on teams and allocate"
)
def list_people(principal: Manager, db: Db) -> list[PersonRef]:
    rows = db.execute(
        select(Person.id, Person.display_name)
        .where(Person.active.is_(True))
        .order_by(Person.display_name)
    ).all()
    return [PersonRef(id=i, name=n) for i, n in rows]


# Time, budgets and cost (M18.5) ---------------------------------------------------------------

CostReader = Annotated[Principal, Depends(require_deployment(Permission.PORTFOLIO_COSTS))]
BudgetSetter = Annotated[Principal, Depends(require_deployment(Permission.BUDGETS_MANAGE))]


class BudgetOut(BaseModel):
    id: int
    item_id: int
    start_month: date
    end_month: date
    version: int
    hours: Decimal | None
    amount: Decimal | None
    currency: str | None
    reason: str | None
    created_by: Actor
    created_at: datetime


class BudgetIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start_month: date
    end_month: date
    hours: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    amount: Decimal | None = Field(default=None, ge=0, max_digits=18, decimal_places=4)
    reason: str | None = Field(default=None, max_length=2000)


class CostCell(BaseModel):
    """Hours are always shown. Money is null where withheld: drawn from fewer than three people,
    or a total from which such a figure could be worked out. Planned hours and estimated cost
    are plans, never actuals."""

    month: date | None
    hours: Decimal
    unpriced_hours: Decimal
    actual: Decimal | None
    provisional: Decimal | None
    capex: Decimal | None
    opex: Decimal | None
    withheld: bool
    planned_hours: Decimal
    unpriced_planned_hours: Decimal
    estimated: Decimal | None
    estimate_withheld: bool
    # Finance only: how many people and which cost lines the figures come from.
    people: int | None
    line_keys: list[str]


class CostRow(BaseModel):
    item_id: int | None
    level: str | None
    name: str
    parent_id: int | None
    months: list[CostCell]
    total: CostCell


class BudgetActual(BaseModel):
    budget: BudgetOut
    actual: CostCell
    # False when the budget's period could not all be read (more than 36 months in all).
    covered: bool
    remaining_hours: Decimal | None
    remaining_amount: Decimal | None


class MonthSource(BaseModel):
    month: date
    source: str


class CostReport(BaseModel):
    since: date
    until: date
    currency: str | None
    months: list[MonthSource]
    rows: list[CostRow]
    unassigned: CostRow
    total: CostRow
    budgets: list[BudgetActual]


def _budgets(db: Session, rows: list[PlanBudget]) -> list[BudgetOut]:
    named = actors(db, [(r.created_by, r.created_by_user_id) for r in rows])
    return [
        BudgetOut(
            id=r.id,
            item_id=r.item_id,
            start_month=r.start_month,
            end_month=r.end_month,
            version=r.version,
            hours=r.hours,
            amount=r.amount,
            currency=r.currency,
            reason=r.reason,
            created_by=named[(r.created_by, r.created_by_user_id)],
            created_at=r.created_at,
        )
        for r in rows
    ]


def _cell(found: money.Report, key: Any, month: date | None, finance: bool) -> CostCell:
    cell = found.cells.get(key, money.Cell())
    shown = found.visible.get(key, True)
    planned = found.planned_visible.get(key, True)
    return CostCell(
        month=month,
        hours=cell.hours,
        unpriced_hours=cell.unpriced_hours,
        actual=cell.actual if shown else None,
        provisional=cell.provisional if shown else None,
        capex=cell.capex if shown else None,
        opex=cell.opex if shown else None,
        withheld=not shown,
        planned_hours=cell.planned_hours,
        unpriced_planned_hours=cell.unpriced_planned_hours,
        estimated=cell.estimated if planned else None,
        estimate_withheld=not planned,
        people=len(cell.people) if finance else None,
        line_keys=sorted(cell.line_keys) if finance else [],
    )


def _row(
    found: money.Report,
    key: int | str | None,
    name: str,
    finance: bool,
    item: PlanItem | None = None,
) -> CostRow:
    return CostRow(
        item_id=item.id if item else None,
        level=item.level if item else None,
        name=name,
        parent_id=item.parent_id if item else None,
        months=[_cell(found, (key, m), m, finance) for m in found.months],
        total=_cell(found, (key, None), None, finance),
    )


@router.get(
    "/items/{item_id}/budgets",
    response_model=list[BudgetOut],
    summary="An initiative's budgets, every version",
)
def list_budgets(principal: CostReader, db: Db, item_id: Id) -> list[BudgetOut]:
    if db.get(PlanItem, item_id) is None:
        raise _not_found()
    return _budgets(db, list(money.budget_history(db, item_id)))


@router.post(
    "/items/{item_id}/budgets",
    response_model=BudgetOut,
    status_code=status.HTTP_201_CREATED,
    summary="Set an initiative's budget for a period (finance)",
)
def set_budget(principal: BudgetSetter, db: Db, item_id: Id, body: BudgetIn) -> BudgetOut:
    row = _write(
        db,
        lambda: money.set_budget(
            db,
            item_id,
            body.start_month,
            body.end_month,
            _by(principal),
            hours=body.hours,
            amount=body.amount,
            reason=body.reason,
        ),
    )
    return _budgets(db, [row])[0]


@router.get(
    "/costs",
    response_model=CostReport,
    summary="Approved time, cost, estimates and budgets per initiative, rolled up",
)
def get_costs(principal: CostReader, db: Db, since: date, until: date) -> CostReport:
    finance = Permission.COSTS_READ in principal.permissions
    try:
        found = money.report(db, since, until, finance=finance)
    except PeopleRefused as error:
        raise _refused(error) from error
    money.record_view(db, _by(principal), since, until, finance)
    db.commit()
    present = {k[0] for k in found.cells}
    rows = [_row(found, i.id, i.name, finance, i) for i in found.items if i.id in present]
    budgets = []
    for b in found.budgets:
        actual = _cell(found, ("budget", b.id), None, finance)
        spent = (
            actual.actual + actual.provisional
            if actual.actual is not None and actual.provisional is not None
            else None
        )
        budgets.append(
            BudgetActual(
                budget=_budgets(db, [b])[0],
                actual=actual,
                covered=found.budget_covered[b.id],
                remaining_hours=b.hours - actual.hours if b.hours is not None else None,
                remaining_amount=b.amount - spent
                if b.amount is not None and spent is not None
                else None,
            )
        )
    return CostReport(
        since=found.months[0],
        until=found.months[-1],
        currency=found.currency,
        months=[MonthSource(month=m, source=found.sources[m]) for m in found.months],
        rows=rows,
        unassigned=_row(found, None, "Unassigned", finance),
        total=_row(found, "total", "Total", finance),
        budgets=budgets,
    )
