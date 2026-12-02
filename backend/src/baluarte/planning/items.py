"""Planning structure (roadmap M18.1, docs/PORTFOLIO.md#planning-structure-m181).

Portfolios hold programs, programs hold initiatives and initiatives hold milestones: fixed
levels, one parent each, so roll-ups add up without double counting. Products are labels on
initiatives. Items are never deleted, only marked done or cancelled. Every change after creation
is kept, field by field, with who made it, when and an optional reason, so a target date that
moves is seen to move. Audited as ``plan_item.created`` and ``plan_item.changed``.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any, Literal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from baluarte import audit
from baluarte.db.models import (
    PLAN_ITEM_LEVELS,
    AppUser,
    PlanItem,
    PlanItemChange,
    PlanItemProduct,
    Product,
)
from baluarte.people import PeopleRefused
from baluarte.policy.changes import Actor

Level = Literal["portfolio", "program", "initiative", "milestone"]
State = Literal["proposed", "active", "on_hold", "done", "cancelled"]
Priority = Literal["critical", "high", "medium", "low"]
PARENT: dict[str, str | None] = {
    "portfolio": None,
    "program": "portfolio",
    "initiative": "program",
    "milestone": "initiative",
}
FIELDS = (
    "parent_id",
    "name",
    "description",
    "owner_user_id",
    "state",
    "priority",
    "start_on",
    "target_on",
)
MAX_NAME = 200
MAX_DESCRIPTION = 10000
MAX_REASON = 2000


class PlanRefused(PeopleRefused):
    """A planning change cannot be made; ``code`` says why."""


class UnknownItem(Exception):
    pass


@dataclass(frozen=True)
class Changes:
    """Fields to change; ``None`` leaves a field as it is, except where ``clear`` names it."""

    parent_id: int | None = None
    name: str | None = None
    description: str | None = None
    owner_user_id: int | None = None
    state: State | None = None
    priority: Priority | None = None
    start_on: date | None = None
    target_on: date | None = None
    clear: frozenset[str] = frozenset()


def _name(value: str) -> str:
    cleaned = value.strip()
    if not cleaned or len(cleaned) > MAX_NAME:
        raise PlanRefused("name", f"Give a name of 1 to {MAX_NAME} characters", invalid=True)
    return cleaned


def _text(value: str | None, field: str, limit: int) -> str | None:
    cleaned = (value or "").strip()
    if len(cleaned) > limit:
        raise PlanRefused(field, f"Keep the {field} to {limit} characters", invalid=True)
    return cleaned or None


def _parent(db: Session, level: str, parent_id: int | None) -> PlanItem | None:
    expected = PARENT[level]
    if expected is None:
        if parent_id is not None:
            raise PlanRefused("parent", "A portfolio has no parent", invalid=True)
        return None
    if parent_id is None:
        raise PlanRefused("parent", f"A {level} belongs to a {expected}", invalid=True)
    parent = db.get(PlanItem, parent_id)
    if parent is None or parent.level != expected:
        raise PlanRefused("parent", f"A {level} belongs to a {expected}", invalid=True)
    return parent


def _owner(db: Session, user_id: int | None) -> int | None:
    if user_id is not None and db.get(AppUser, user_id) is None:
        raise PlanRefused("owner", "No such user", invalid=True)
    return user_id


def _dates(start: date | None, target: date | None) -> None:
    if start is not None and target is not None and start > target:
        raise PlanRefused("dates", "The start date is after the target date", invalid=True)


def _json(value: Any) -> Any:
    return value.isoformat() if isinstance(value, date) else value


def create(
    db: Session,
    level: Level,
    name: str,
    by: Actor,
    *,
    parent_id: int | None = None,
    description: str | None = None,
    owner_user_id: int | None = None,
    state: State = "proposed",
    priority: Priority = "medium",
    start_on: date | None = None,
    target_on: date | None = None,
) -> PlanItem:
    if level not in PLAN_ITEM_LEVELS:
        raise PlanRefused(
            "level", "Choose portfolio, program, initiative or milestone", invalid=True
        )
    _parent(db, level, parent_id)
    _dates(start_on, target_on)
    row = PlanItem(
        level=level,
        parent_id=parent_id,
        name=_name(name),
        description=_text(description, "description", MAX_DESCRIPTION),
        owner_user_id=_owner(db, owner_user_id),
        state=state,
        priority=priority,
        start_on=start_on,
        target_on=target_on,
        created_by=by.actor,
        created_by_user_id=by.user_id,
    )
    db.add(row)
    db.flush()
    audit.record(
        db,
        actor=by.actor,
        action="plan_item.created",
        resource_type="plan_item",
        resource_id=str(row.id),
        details={"level": level, "parent_id": parent_id},
    )
    return row


def _record(
    db: Session, row: PlanItem, field: str, before: Any, after: Any, reason: str | None, by: Actor
) -> None:
    db.add(
        PlanItemChange(
            item_id=row.id,
            field=field,
            before=_json(before),
            after=_json(after),
            reason=reason,
            changed_by=by.actor,
            changed_by_user_id=by.user_id,
        )
    )


def update(db: Session, item_id: int, changes: Changes, reason: str | None, by: Actor) -> PlanItem:
    row = db.get(PlanItem, item_id, with_for_update=True)
    if row is None:
        raise UnknownItem
    note = _text(reason, "reason", MAX_REASON)
    wanted: dict[str, Any] = {}
    for field in FIELDS:
        value = getattr(changes, field)
        if field in changes.clear:
            if field in ("name", "state", "priority", "parent_id"):
                raise PlanRefused(field, f"The {field} cannot be cleared", invalid=True)
            wanted[field] = None
        elif value is not None:
            wanted[field] = value
    if "name" in wanted:
        wanted["name"] = _name(wanted["name"])
    if "description" in wanted:
        wanted["description"] = _text(wanted["description"], "description", MAX_DESCRIPTION)
    if "owner_user_id" in wanted:
        _owner(db, wanted["owner_user_id"])
    if "parent_id" in wanted:
        _parent(db, row.level, wanted["parent_id"])
    _dates(wanted.get("start_on", row.start_on), wanted.get("target_on", row.target_on))
    changed = [f for f, v in wanted.items() if getattr(row, f) != v]
    if not changed:
        raise PlanRefused("unchanged", "Nothing to change")
    for field in changed:
        _record(db, row, field, getattr(row, field), wanted[field], note, by)
        setattr(row, field, wanted[field])
    row.updated_at = datetime.now(UTC)
    db.flush()
    audit.record(
        db,
        actor=by.actor,
        action="plan_item.changed",
        resource_type="plan_item",
        resource_id=str(row.id),
        details={"fields": changed},
    )
    return row


def items(db: Session, *, include_closed: bool = True) -> Sequence[PlanItem]:
    query = select(PlanItem).order_by(PlanItem.level, func.lower(PlanItem.name), PlanItem.id)
    if not include_closed:
        query = query.where(PlanItem.state.not_in(("done", "cancelled")))
    return db.scalars(query).all()


def history(db: Session, item_id: int) -> Sequence[PlanItemChange]:
    return db.scalars(
        select(PlanItemChange).where(PlanItemChange.item_id == item_id).order_by(PlanItemChange.id)
    ).all()


def children(db: Session, item_id: int) -> Sequence[PlanItem]:
    return db.scalars(
        select(PlanItem).where(PlanItem.parent_id == item_id).order_by(func.lower(PlanItem.name))
    ).all()


# Products ------------------------------------------------------------------------------------


def products(db: Session, *, archived: bool = False) -> Sequence[Product]:
    query = select(Product).order_by(func.lower(Product.name))
    if not archived:
        query = query.where(Product.archived_at.is_(None))
    return db.scalars(query).all()


def add_product(db: Session, name: str, by: Actor) -> Product:
    cleaned = name.strip()
    if not cleaned or len(cleaned) > 100:
        raise PlanRefused("name", "Give a product name of 1 to 100 characters", invalid=True)
    if db.scalar(select(Product.id).where(func.lower(Product.name) == cleaned.lower())):
        raise PlanRefused("taken", f"A product named {cleaned} exists")
    row = Product(name=cleaned, created_by=by.actor, created_by_user_id=by.user_id)
    db.add(row)
    db.flush()
    audit.record(
        db,
        actor=by.actor,
        action="product.created",
        resource_type="product",
        resource_id=str(row.id),
    )
    return row


def archive_product(db: Session, product_id: int, by: Actor) -> Product:
    row = db.get(Product, product_id)
    if row is None:
        raise UnknownItem
    if row.archived_at is not None:
        raise PlanRefused("archived", "This product is already archived")
    row.archived_at = datetime.now(UTC)
    db.flush()
    audit.record(
        db,
        actor=by.actor,
        action="product.archived",
        resource_type="product",
        resource_id=str(row.id),
    )
    return row


def labels(db: Session, item_ids: Sequence[int]) -> dict[int, list[Product]]:
    if not item_ids:
        return {}
    out: dict[int, list[Product]] = {}
    for item_id, product in db.execute(
        select(PlanItemProduct.item_id, Product)
        .join(Product, Product.id == PlanItemProduct.product_id)
        .where(PlanItemProduct.item_id.in_(item_ids))
        .order_by(func.lower(Product.name))
    ).all():
        out.setdefault(item_id, []).append(product)
    return out


def set_products(
    db: Session, item_id: int, product_ids: Sequence[int], reason: str | None, by: Actor
) -> list[Product]:
    row = db.get(PlanItem, item_id, with_for_update=True)
    if row is None:
        raise UnknownItem
    if row.level != "initiative":
        raise PlanRefused("level", "Products label initiatives only", invalid=True)
    wanted = set(product_ids)
    found = (
        {p.id: p for p in db.scalars(select(Product).where(Product.id.in_(wanted))) if wanted}
        if wanted
        else {}
    )
    if set(found) != wanted:
        raise PlanRefused("product", "No such product", invalid=True)
    current = {p.id for p in labels(db, [item_id]).get(item_id, [])}
    added = wanted - current
    if any(found[p].archived_at is not None for p in added):
        raise PlanRefused("archived", "An archived product cannot be added")
    if wanted == current:
        raise PlanRefused("unchanged", "Nothing to change")
    db.query(PlanItemProduct).filter(
        PlanItemProduct.item_id == item_id, PlanItemProduct.product_id.in_(current - wanted)
    ).delete(synchronize_session=False)
    db.add_all(PlanItemProduct(item_id=item_id, product_id=p) for p in added)
    _record(
        db,
        row,
        "products",
        sorted(current),
        sorted(wanted),
        _text(reason, "reason", MAX_REASON),
        by,
    )
    row.updated_at = datetime.now(UTC)
    db.flush()
    audit.record(
        db,
        actor=by.actor,
        action="plan_item.changed",
        resource_type="plan_item",
        resource_id=str(row.id),
        details={"fields": ["products"]},
    )
    return labels(db, [item_id]).get(item_id, [])
