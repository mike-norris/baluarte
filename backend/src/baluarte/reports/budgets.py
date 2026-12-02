"""Department and cost center budgets, and budget versus actual (roadmap M19.3).

Finance budgets departments and cost centers for periods of whole months, usually a fiscal
quarter or year, as it budgets initiatives (M18.5): versioned, with a reason for each change, and
periods of one unit never overlapping. Budget versus actual compares each current budget, for
departments, cost centers and initiatives alike, with the cost report's figures over the
budget's whole period, so the actual is the same figure the cost report shows, withheld the same
way below finance.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from baluarte import audit, organization
from baluarte.db.models import OrgBudget, OrgUnit, PlanBudget, PlanItem
from baluarte.finance import costs, rates
from baluarte.planning import money
from baluarte.planning.items import PlanRefused
from baluarte.policy.changes import Actor
from baluarte.reports import engine, facts
from baluarte.reports.definitions import COST

ZERO = Decimal(0)
MAX_REASON = 2000


class UnknownUnit(LookupError):
    pass


def current(db: Session, unit_ids: Iterable[int] | None = None) -> list[OrgBudget]:
    """The latest version of each unit's budget periods."""
    statement = select(OrgBudget).order_by(
        OrgBudget.org_unit_id, OrgBudget.start_month, OrgBudget.version.desc()
    )
    if unit_ids is not None:
        statement = statement.where(OrgBudget.org_unit_id.in_(list(unit_ids)))
    seen: set[tuple[int, date, date]] = set()
    out = []
    for row in db.scalars(statement):
        key = (row.org_unit_id, row.start_month, row.end_month)
        if key not in seen:
            seen.add(key)
            out.append(row)
    return out


def history(db: Session, unit_id: int) -> Sequence[OrgBudget]:
    return db.scalars(
        select(OrgBudget)
        .where(OrgBudget.org_unit_id == unit_id)
        .order_by(OrgBudget.start_month, OrgBudget.version)
    ).all()


def set_budget(
    db: Session,
    unit_id: int,
    start_month: date,
    end_month: date,
    by: Actor,
    *,
    hours: Decimal | None = None,
    amount: Decimal | None = None,
    reason: str | None = None,
) -> OrgBudget:
    """Set a department's or cost center's budget for a period: a new period, or a new version
    of one. Periods of one unit never overlap."""
    unit = db.get(OrgUnit, unit_id, with_for_update=True)
    if unit is None:
        raise UnknownUnit(unit_id)
    if unit.archived_at is not None:
        raise PlanRefused("archived", f"{unit.code} is archived")
    if hours is None and amount is None:
        raise PlanRefused("budget", "Give hours, an amount or both", invalid=True)
    if (hours is not None and hours < 0) or (amount is not None and amount < 0):
        raise PlanRefused("budget", "A budget is not negative", invalid=True)
    first, last = start_month.replace(day=1), end_month.replace(day=1)
    money.months_between(first, last)
    currency = rates.reporting_currency(db) if amount is not None else None
    if amount is not None and currency is None:
        raise PlanRefused("currency", "Set the reporting currency before budgeting amounts")
    cleaned = (reason or "").strip() or None
    if cleaned is not None and len(cleaned) > MAX_REASON:
        raise PlanRefused("reason", f"Keep the reason to {MAX_REASON} characters", invalid=True)
    latest = db.scalar(
        select(func.max(OrgBudget.version)).where(
            OrgBudget.org_unit_id == unit.id,
            OrgBudget.start_month == first,
            OrgBudget.end_month == last,
        )
    )
    if latest is None:
        for other in current(db, [unit.id]):
            if other.start_month <= last and first <= other.end_month:
                raise PlanRefused(
                    "overlap",
                    f"A budget for {other.start_month:%Y-%m} to {other.end_month:%Y-%m} overlaps",
                )
    elif cleaned is None:
        raise PlanRefused("reason", "Say why the budget changes", invalid=True)
    row = OrgBudget(
        org_unit_id=unit.id,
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
        action="org_budget.set",
        resource_type=unit.kind,
        resource_id=str(unit.id),
        details={
            "budget_id": row.id,
            "start_month": first.isoformat(),
            "end_month": last.isoformat(),
            "version": row.version,
        },
    )
    return row


@dataclass
class Line:
    """One current budget beside its actual over the budget's whole period."""

    kind: str  # department, cost_center or initiative
    target_id: int
    label: str
    budget: OrgBudget | PlanBudget
    period: str  # a fiscal quarter or year when the period is one, else its months
    hours: Decimal
    actual: Decimal
    provisional: Decimal
    people: int
    withheld: bool

    @property
    def spent(self) -> Decimal:
        return self.actual + self.provisional


def _period(history_: Sequence[object], first: date, last: date) -> str:
    calendar = list(history_)
    start = organization.fiscal_period(calendar, first)  # type: ignore[arg-type]
    end = organization.fiscal_period(calendar, last)  # type: ignore[arg-type]
    if first == start.year_start and last == start.year_end:
        return start.year_label
    if first == start.quarter_start and last == end.quarter_end and start.quarter == end.quarter:
        return start.quarter_label
    return f"{first:%Y-%m} to {last:%Y-%m}"


def versus_actual(db: Session, since: date, until: date, access: engine.Access) -> list[Line]:
    """Every current budget whose period overlaps ``since`` to ``until``, with the cost report's
    figures for its unit or initiative over the budget's whole period."""
    months = money.months_between(since, until)
    first, last = months[0], months[-1]
    units = {u.id: u for u in db.scalars(select(OrgUnit))}
    items = {i.id: i for i in db.scalars(select(PlanItem).where(PlanItem.level == "initiative"))}
    wanted: list[tuple[str, int, str, OrgBudget | PlanBudget]] = []
    for b in current(db):
        unit = units[b.org_unit_id]
        wanted.append((unit.kind, unit.id, f"{unit.kind}:{unit.id}", b))
    for p in money.current_budgets(db, items):
        wanted.append(("initiative", p.item_id, f"item:{p.item_id}", p))
    calendar = organization.fiscal_history(db)
    read: dict[tuple[date, date], facts.Read] = {}
    results: dict[tuple[date, date, str], engine.Result] = {}
    out = []
    for kind, target, key, budget in wanted:
        if budget.end_month < first or last < budget.start_month:
            continue
        span = (budget.start_month, budget.end_month)
        if span not in read:
            read[span] = facts.cost(db, money.months_between(*span))
        if (*span, kind) not in results:
            results[(*span, kind)] = engine.run(COST, read[span].facts, [kind], {}, access)
        group = next((g for g in results[(*span, kind)].groups if g.keys[0][1][0] == key), None)
        cell = group.cell if group is not None else engine.Cell()
        label = (
            f"{units[target].code} · {units[target].name}"
            if kind != "initiative"
            else items[target].name
        )
        out.append(
            Line(
                kind=kind,
                target_id=target,
                label=label,
                budget=budget,
                period=_period(calendar, *span),
                hours=cell.measures.get("hours", ZERO),
                actual=cell.measures.get("actual", ZERO),
                provisional=cell.measures.get("provisional", ZERO),
                people=len(cell.people),
                withheld=cell.withheld,
            )
        )
    order = {"department": 0, "cost_center": 1, "initiative": 2}
    out.sort(key=lambda x: (order[x.kind], x.label.lower(), x.budget.start_month))
    return out
