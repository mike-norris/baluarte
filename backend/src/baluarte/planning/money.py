"""Time, budgets and cost per initiative (roadmap M18.5, docs/PORTFOLIO.md).

- **Time per initiative:** approved timesheet lines whose work is linked to the initiative on the
  work date (the most specific link wins, M18.2), so each line counts towards one initiative at
  most. Lines on unlinked work are unassigned.
- **Actual cost** sums the M17 cost lines of that time, read exactly as the M17.5 reconciliation
  reads them: a closed month's frozen lines, an open month's calculated lines. So an initiative's
  figures add up, with the unassigned ones, to the reconciliation's total.
- **Estimated cost** prices the hours planned by allocations (M18.4) at the rates in force on the
  first of the month. It is kept apart and never added to actual totals.
- **Budgets** are set by finance per initiative and period of months, versioned.
- **Who sees money:** finance (``costs:read``) sees every figure and the line keys behind it.
  Everyone else with ``portfolio:costs`` sees aggregates, and a money figure drawn from fewer
  than three people is withheld. So is any figure from which a withheld one could be worked
  out: a total whose withheld parts come from one or two people.

Audited as ``plan_budget.set`` and ``portfolio.costs_viewed``.
"""

from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from baluarte import audit
from baluarte.db.models import PlanBudget, PlanItem, TimesheetLine
from baluarte.finance import classification as cls
from baluarte.finance import costs, periods, rates, reconcile
from baluarte.finance.locks import month_end
from baluarte.planning import capacity, links
from baluarte.planning.items import PlanRefused, UnknownItem
from baluarte.policy.changes import Actor

ZERO = Decimal(0)
MIN_PEOPLE = 3
MAX_MONTHS = 36
MAX_REASON = 2000


def months_between(since: date, until: date) -> list[date]:
    first, last = since.replace(day=1), until.replace(day=1)
    if last < first:
        raise PlanRefused("range", "The range ends before it starts", invalid=True)
    out = []
    month = first
    while month <= last:
        out.append(month)
        month = periods.next_month(month)
    if len(out) > MAX_MONTHS:
        raise PlanRefused("range", f"A range is at most {MAX_MONTHS} months", invalid=True)
    return out


# Budgets --------------------------------------------------------------------------------------


def current_budgets(db: Session, item_ids: Iterable[int]) -> list[PlanBudget]:
    """The latest version of each budget period of the initiatives."""
    ids = list(item_ids)
    if not ids:
        return []
    rows = db.scalars(
        select(PlanBudget)
        .where(PlanBudget.item_id.in_(ids))
        .order_by(PlanBudget.item_id, PlanBudget.start_month, PlanBudget.version.desc())
    ).all()
    seen: set[tuple[int, date, date]] = set()
    out = []
    for row in rows:
        key = (row.item_id, row.start_month, row.end_month)
        if key not in seen:
            seen.add(key)
            out.append(row)
    return out


def budget_history(db: Session, item_id: int) -> Sequence[PlanBudget]:
    return db.scalars(
        select(PlanBudget)
        .where(PlanBudget.item_id == item_id)
        .order_by(PlanBudget.start_month, PlanBudget.version)
    ).all()


def set_budget(
    db: Session,
    item_id: int,
    start_month: date,
    end_month: date,
    by: Actor,
    *,
    hours: Decimal | None = None,
    amount: Decimal | None = None,
    reason: str | None = None,
) -> PlanBudget:
    """Set an initiative's budget for a period: a new period, or a new version of one. Periods of
    one initiative never overlap."""
    item = db.get(PlanItem, item_id, with_for_update=True)
    if item is None:
        raise UnknownItem
    if item.level != "initiative":
        raise PlanRefused("level", "Budgets are set on initiatives", invalid=True)
    if hours is None and amount is None:
        raise PlanRefused("budget", "Give hours, an amount or both", invalid=True)
    if (hours is not None and hours < 0) or (amount is not None and amount < 0):
        raise PlanRefused("budget", "A budget is not negative", invalid=True)
    first, last = start_month.replace(day=1), end_month.replace(day=1)
    months_between(first, last)
    currency = rates.reporting_currency(db) if amount is not None else None
    if amount is not None and currency is None:
        raise PlanRefused("currency", "Set the reporting currency before budgeting amounts")
    cleaned = (reason or "").strip() or None
    if cleaned is not None and len(cleaned) > MAX_REASON:
        raise PlanRefused("reason", f"Keep the reason to {MAX_REASON} characters", invalid=True)
    latest = db.scalar(
        select(func.max(PlanBudget.version)).where(
            PlanBudget.item_id == item.id,
            PlanBudget.start_month == first,
            PlanBudget.end_month == last,
        )
    )
    if latest is None:
        for other in current_budgets(db, [item.id]):
            if other.start_month <= last and first <= other.end_month:
                raise PlanRefused(
                    "overlap",
                    f"A budget for {other.start_month:%Y-%m} to {other.end_month:%Y-%m} overlaps",
                )
    elif cleaned is None:
        raise PlanRefused("reason", "Say why the budget changes", invalid=True)
    row = PlanBudget(
        item_id=item.id,
        start_month=first,
        end_month=last,
        version=(latest or 0) + 1,
        hours=hours,
        amount=costs.to_currency(amount, currency) if amount is not None and currency else None,
        currency=currency,
        reason=cleaned,
        created_by=by.actor,
        created_by_user_id=by.user_id,
    )
    db.add(row)
    db.flush()
    audit.record(
        db,
        actor=by.actor,
        action="plan_budget.set",
        resource_type="plan_budget",
        resource_id=str(row.id),
        details={
            "item_id": item.id,
            "start_month": first.isoformat(),
            "end_month": last.isoformat(),
            "version": row.version,
        },
    )
    return row


# Cost per initiative --------------------------------------------------------------------------


@dataclass
class Cell:
    """Sums of cost lines (and planned hours, for estimates) in one place of the report."""

    hours: Decimal = ZERO
    unpriced_hours: Decimal = ZERO
    actual: Decimal = ZERO
    provisional: Decimal = ZERO
    capex: Decimal = ZERO
    opex: Decimal = ZERO
    people: set[int] = field(default_factory=set)
    line_keys: list[str] = field(default_factory=list)
    planned_hours: Decimal = ZERO
    estimated: Decimal = ZERO
    unpriced_planned_hours: Decimal = ZERO
    planned_people: set[int] = field(default_factory=set)

    def add_row(self, row: dict[str, Any]) -> None:
        self.hours += row["hours"]
        self.people.add(row["person_id"])
        self.line_keys.append(row["line_key"])
        amount = row["reporting_amount"] or ZERO
        if row["state"] == "unpriced":
            self.unpriced_hours += row["hours"]
        elif row["state"] == "actual":
            self.actual += amount
            self.capex += row["capex"] or ZERO
            self.opex += row["opex"] or ZERO
        else:
            self.provisional += amount

    def add_plan(self, person_id: int, hours: Decimal, amount: Decimal | None) -> None:
        self.planned_hours += hours
        self.planned_people.add(person_id)
        if amount is None:
            self.unpriced_planned_hours += hours
        else:
            self.estimated += amount

    def merge(self, other: "Cell") -> None:
        for name in (
            "hours",
            "unpriced_hours",
            "actual",
            "provisional",
            "capex",
            "opex",
            "planned_hours",
            "estimated",
            "unpriced_planned_hours",
        ):
            setattr(self, name, getattr(self, name) + getattr(other, name))
        self.people |= other.people
        self.planned_people |= other.planned_people
        self.line_keys.extend(other.line_keys)


@dataclass
class MonthRows:
    source: str
    rows: list[dict[str, Any]]
    placed: dict[str, int | None]


def month_rows(db: Session, month: date) -> MonthRows:
    """A month's cost lines as the reconciliation reads them, each placed on an initiative (or
    none) by the links in force on its work date."""
    close = periods.in_force(db, month)
    if close is not None:
        rows = reconcile.frozen_rows(db, close.id, close.reporting_currency)
        source = "closed"
    else:
        lines, _ = costs.calculate(db, month, month_end(month))
        rows = [periods.frozen_row(line) for line in lines]
        source = "calculated"
    ids = [r["timesheet_line_id"] for r in rows]
    found = db.scalars(select(TimesheetLine).where(TimesheetLine.id.in_(ids))).all() if ids else []
    contexts = cls.contexts(db, found)
    cache: dict[tuple[tuple[str, ...], date], int | None] = {}
    placed: dict[str, int | None] = {}
    for row in rows:
        keys = tuple(links.context_keys(contexts.get(row["timesheet_line_id"], cls.WorkContext())))
        key = (keys, row["work_date"])
        if key not in cache:
            link = links.placed(db, keys, row["work_date"])
            cache[key] = link.item_id if link is not None else None
        placed[row["line_key"]] = cache[key]
    return MonthRows(source, rows, placed)


def _planned(db: Session, month: date) -> list[tuple[int, int, Decimal, Decimal | None]]:
    """(initiative, person, planned hours, estimated amount or None when unpriced) for a month."""
    plan = capacity.month_plan(db, month)
    target = rates.reporting_currency(db)
    out = []
    for person in plan.people:
        rate = rates.rate_on(db, person.person_id, month)
        conversion = rates.conversion_on(db, rate.currency, month) if rate else None
        for share in person.shares:
            hours = costs.hours_of(share.minutes)
            amount = None
            if rate is not None and conversion is not None and target is not None:
                amount = costs.to_currency(
                    hours * rate.hourly_amount * rate.loaded_factor * conversion.rate, target
                )
            out.append((share.item_id, person.person_id, hours, amount))
    return out


@dataclass
class Report:
    months: list[date]
    sources: dict[date, str]
    currency: str | None
    # (item id or None for unassigned or "total", month or None for the whole range) → cell.
    cells: dict[tuple[int | str | None, date | None], Cell]
    items: list[PlanItem]
    budgets: list[PlanBudget]
    budget_cells: dict[int, Cell]
    budget_covered: dict[int, bool]
    visible: dict[Any, bool]
    planned_visible: dict[Any, bool]


def _ancestors(items: dict[int, PlanItem], item_id: int) -> list[int]:
    out = []
    current = items.get(item_id)
    while current is not None and current.parent_id is not None:
        out.append(current.parent_id)
        current = items.get(current.parent_id)
    return out


Place = int | str | None


@dataclass
class _Shape:
    """Where each figure sits: the leaves (initiatives, and None for unassigned) under each place
    of the plan, the months of the range, and each budget's months."""

    leaves: dict[Place, frozenset[Place]]
    months: list[date]
    budgets: dict[int, tuple[int, list[date]]]


def _people(cells: dict[Any, Cell], key: Any, people: str) -> set[int]:
    cell = cells.get(key)
    return set(getattr(cell, people)) if cell is not None else set()


def _remainders(
    key: Any, cells: dict[Any, Cell], visible: dict[Any, bool], shape: _Shape, people: str
) -> list[set[int]]:
    """For a shown figure, the people behind each part of it that its shown parts do not cover,
    one set per way of splitting it: by the plan and, for a whole range, by month."""
    out = []
    if key[0] == "budget":
        item_id, span = shape.budgets[key[1]]
        hidden = {("outside", key[1])} | {
            (item_id, m) for m in span if m in shape.months and not visible.get((item_id, m), True)
        }
        found: set[int] = set()
        for part in hidden:
            found |= _people(cells, part, people)
        return [found]
    place, month = key
    leaves = shape.leaves.get(place, frozenset())
    # By the plan: the largest shown places inside this one are disjoint (the plan is a tree);
    # the leaves they leave out are what this figure less theirs would show.
    inside = [
        other
        for other, under in shape.leaves.items()
        if other != place
        and under < leaves
        and visible.get((other, month), False)
        and (other, month) in cells
    ]
    covered: set[Place] = set()
    for other in sorted(inside, key=lambda o: -len(shape.leaves[o])):
        if not shape.leaves[other] & covered:
            covered |= shape.leaves[other]
    found = set()
    for leaf in leaves - covered:
        found |= _people(cells, (leaf, month), people)
    out.append(found)
    if month is None:
        found = set()
        for m in shape.months:
            if not visible.get((place, m), True):
                found |= _people(cells, (place, m), people)
        out.append(found)
    return out


def _suppress(
    cells: dict[Any, Cell], shape: _Shape, people: str, finance: bool, never_shown: set[Any]
) -> dict[Any, bool]:
    """Which figures may show money. Finance sees all. Otherwise a figure from one or two people
    is withheld, and so is any figure that, less the shown figures inside it, would show the
    money of one or two people."""
    visible = {
        k: k not in never_shown and (finance or not 0 < len(getattr(c, people)) < MIN_PEOPLE)
        for k, c in cells.items()
    }
    if finance:
        return visible
    changed = True
    while changed:
        changed = False
        for key in cells:
            if not visible.get(key, False) or key[0] == "outside":
                continue
            if any(
                0 < len(r) < MIN_PEOPLE for r in _remainders(key, cells, visible, shape, people)
            ):
                visible[key] = False
                changed = True
    return visible


def report(db: Session, since: date, until: date, *, finance: bool) -> Report:
    """Time, actual and estimated cost and budgets per initiative, rolled up to programs and
    portfolios, per month of the range and in total."""
    months = months_between(since, until)
    items = {i.id: i for i in db.scalars(select(PlanItem)).all()}
    initiatives = [i for i in items.values() if i.level == "initiative"]
    budgets = [
        b
        for b in current_budgets(db, [i.id for i in initiatives])
        if b.start_month <= months[-1] and months[0] <= b.end_month
    ]
    # Months to read: the range, and the whole period of each budget shown (at most 36 months).
    needed = set(months)
    for b in budgets:
        needed |= set(months_between(b.start_month, b.end_month))
    if len(needed) > MAX_MONTHS:
        needed = set(months)
    read = {m: month_rows(db, m) for m in sorted(needed)}
    planned = {m: _planned(db, m) for m in months}

    by_item_month: dict[tuple[int | None, date], Cell] = defaultdict(Cell)
    for month, found in read.items():
        for row in found.rows:
            by_item_month[(found.placed[row["line_key"]], month)].add_row(row)
    for month, shares in planned.items():
        for item_id, person_id, hours, amount in shares:
            by_item_month[(item_id, month)].add_plan(person_id, hours, amount)

    cells: dict[Any, Cell] = defaultdict(Cell)
    for (placed_on, month), cell in list(by_item_month.items()):
        if month not in months:
            continue
        targets: list[Place] = [placed_on, "total"]
        if placed_on is not None:
            targets += _ancestors(items, placed_on)
        for target in targets:
            cells[(target, month)].merge(cell)
            cells[(target, None)].merge(cell)

    leaves: dict[Place, set[Place]] = defaultdict(set)
    for item in initiatives:
        places: list[Place] = [item.id, *_ancestors(items, item.id), "total"]
        for place in places:
            leaves[place].add(item.id)
    leaves[None].add(None)
    leaves["total"].add(None)
    shape = _Shape(
        leaves={k: frozenset(v) for k, v in leaves.items()},
        months=months,
        budgets={b.id: (b.item_id, months_between(b.start_month, b.end_month)) for b in budgets},
    )

    budget_cells: dict[int, Cell] = {}
    covered: dict[int, bool] = {}
    # Months of a budget's period outside the range are summed into the budget's actual but never
    # shown on their own, so they count as withheld parts of it.
    never_shown: set[Any] = set()
    for b in budgets:
        _, span = shape.budgets[b.id]
        covered[b.id] = all(m in read for m in span)
        cell, outside = Cell(), Cell()
        for m in span:
            part = by_item_month.get((b.item_id, m))
            if m in read and part is not None:
                cell.merge(part)
                if m not in months:
                    outside.merge(part)
        budget_cells[b.id] = cell
        cells[("budget", b.id)] = cell
        cells[("outside", b.id)] = outside
        never_shown.add(("outside", b.id))
    if finance:
        never_shown = set()
    visible = _suppress(cells, shape, "people", finance, never_shown)
    planned_visible = _suppress(cells, shape, "planned_people", finance, never_shown)
    return Report(
        months=months,
        sources={m: read[m].source for m in months},
        currency=rates.reporting_currency(db),
        cells=dict(cells),
        items=sorted(items.values(), key=lambda i: i.id),
        budgets=budgets,
        budget_cells=budget_cells,
        budget_covered=covered,
        visible=visible,
        planned_visible=planned_visible,
    )


def record_view(db: Session, by: Actor, since: date, until: date, finance: bool) -> None:
    audit.record(
        db,
        actor=by.actor,
        action="portfolio.costs_viewed",
        resource_type="portfolio",
        resource_id="costs",
        details={"since": since.isoformat(), "until": until.isoformat(), "finance": finance},
    )
