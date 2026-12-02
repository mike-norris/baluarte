"""Planning structure (roadmap M18.1, docs/PORTFOLIO.md#planning-structure-m181).

Portfolios, programs, initiatives and milestones, at fixed levels, with product labels on
initiatives. ``portfolio:read`` (every role but auditor) lists them; ``portfolio:manage``
(administrators and managers) creates and changes them. Deployment-wide, so only from the default
workspace.
"""

from datetime import date, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Path, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from baluarte.api.v1.controls import Person as Actor
from baluarte.api.v1.people import _by, _refused, actors
from baluarte.auth.dependencies import Principal, database, require_deployment
from baluarte.auth.roles import Permission
from baluarte.db.models import PlanItem, PlanItemChange, Product
from baluarte.people import PeopleRefused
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
