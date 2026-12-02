"""Reconciliation (roadmap M17.5, docs/LABOR_COST.md#reconciliation-and-exports-m175).

A month's cost lines summed two ways, by person and by project and epic, over the same lines, so
both views add up to the same total: every line belongs to exactly one person and one work group.
A closed month uses its frozen lines (M17.4), with the adjustments posted for it beside them; an
open month is calculated from today's records (M17.3).

Each view also shows what is not settled: provisional (classification pending) and unpriced
amounts, timesheet periods not approved, and missing time (M16.5).
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from baluarte.db.models import (
    GitLabGroup,
    GitLabProject,
    Person,
    Timesheet,
    TimesheetLine,
)
from baluarte.finance import classification as cls
from baluarte.finance import costs, periods, rates
from baluarte.finance.locks import month_end
from baluarte.timecapture import missing

ZERO = Decimal(0)
Source = Literal["closed", "calculated"]


@dataclass
class Sums:
    lines: int = 0
    hours: Decimal = ZERO
    amount: Decimal = ZERO
    capex: Decimal = ZERO
    opex: Decimal = ZERO
    provisional: Decimal = ZERO
    unpriced_hours: Decimal = ZERO

    def add(self, row: dict[str, Any]) -> None:
        self.lines += 1
        self.hours += row["hours"]
        if row["state"] == "unpriced":
            self.unpriced_hours += row["hours"]
            return
        amount = row["reporting_amount"] or ZERO
        self.amount += amount
        if row["state"] == "provisional":
            self.provisional += amount
        else:
            self.capex += row["capex"] or ZERO
            self.opex += row["opex"] or ZERO

    def json(self) -> dict[str, Any]:
        return {
            "lines": self.lines,
            "hours": self.hours,
            "amount": self.amount,
            "capex": self.capex,
            "opex": self.opex,
            "provisional": self.provisional,
            "unpriced_hours": self.unpriced_hours,
        }


@dataclass
class Group:
    key: str
    label: str
    sums: Sums = field(default_factory=Sums)
    line_keys: list[str] = field(default_factory=list)


@dataclass
class Reconciliation:
    month: date
    source: Source
    close_id: int | None
    reporting_currency: str | None
    lines: list[dict[str, Any]]
    by_person: list[Group]
    by_work: list[Group]
    total: Sums
    adjustments: list[dict[str, Any]]
    outstanding: list[dict[str, Any]]
    missing: list[dict[str, Any]]

    @property
    def difference(self) -> dict[str, Decimal]:
        """By person less by work, per measure: zero unless a line were counted twice or lost."""
        people = Sums()
        work = Sums()
        for g in self.by_person:
            _merge(people, g.sums)
        for g in self.by_work:
            _merge(work, g.sums)
        a, b = people.json(), work.json()
        return {k: Decimal(a[k]) - Decimal(b[k]) for k in a}


def _merge(into: Sums, other: Sums) -> None:
    into.lines += other.lines
    into.hours += other.hours
    into.amount += other.amount
    into.capex += other.capex
    into.opex += other.opex
    into.provisional += other.provisional
    into.unpriced_hours += other.unpriced_hours


def _frozen(db: Session, close_id: int, currency: str | None) -> list[dict[str, Any]]:
    """The close's frozen lines, amounts shown to their currency's minor unit as calculated."""
    columns = [
        "line_key", "timesheet_line_id", "timesheet_id", "timesheet_version", "line_digest",
        "person_id", "work_date", "minutes", "hours", "category", "reference", "state", "reason",
        "rate_id", "hourly_amount", "rate_currency", "loaded_factor", "amount",
        "exchange_rate_id", "exchange_rate", "reporting_amount", "treatment", "capex_percent",
        "classified_by", "classification_id", "policy_version_id", "phase", "capex", "opex",
    ]  # fmt: skip
    out = []
    for r in periods.frozen_lines(db, close_id):
        row = {"frozen_line_id": r.id, **{c: getattr(r, c) for c in columns}}
        if row["amount"] is not None and row["rate_currency"]:
            row["amount"] = costs.to_currency(row["amount"], row["rate_currency"])
        for name in ("reporting_amount", "capex", "opex"):
            if row[name] is not None and currency:
                row[name] = costs.to_currency(row[name], currency)
        out.append(row)
    return out


def frozen_rows(db: Session, close_id: int, currency: str | None) -> list[dict[str, Any]]:
    """A close's frozen lines as rows, as the reconciliation reads them."""
    return _frozen(db, close_id, currency)


def _work_labels(db: Session, rows: Sequence[dict[str, Any]]) -> dict[str, tuple[str, str]]:
    """Each line's work group (key, label): its project and epic, or its category when the time
    names no project."""
    ids = [r["timesheet_line_id"] for r in rows]
    found = db.scalars(select(TimesheetLine).where(TimesheetLine.id.in_(ids))).all() if ids else []
    context = cls.contexts(db, found)
    project_ids = {c.project_id for c in context.values() if c.project_id is not None}
    group_ids = {c.epic_group_id for c in context.values() if c.epic_group_id is not None}
    projects = (
        dict(
            db.execute(
                select(GitLabProject.id, GitLabProject.path_with_namespace).where(
                    GitLabProject.id.in_(project_ids)
                )
            ).all()
        )
        if project_ids
        else {}
    )
    groups = (
        dict(
            db.execute(
                select(GitLabGroup.id, GitLabGroup.full_path).where(GitLabGroup.id.in_(group_ids))
            ).all()
        )
        if group_ids
        else {}
    )
    out: dict[str, tuple[str, str]] = {}
    for row in rows:
        c = context.get(row["timesheet_line_id"], cls.WorkContext())
        if c.project_id is None:
            category = row["category"] or "uncategorized"
            out[row["line_key"]] = (f"category:{category}", f"No project ({category})")
            continue
        project = projects.get(c.project_id, f"project {c.project_id}")
        if c.epic_group_id is not None and c.epic_iid is not None:
            epic = f"{groups.get(c.epic_group_id, c.epic_group_id)}&{c.epic_iid}"
            out[row["line_key"]] = (
                f"project:{c.project_id}:epic:{c.epic_group_id}:{c.epic_iid}",
                f"{project}, epic {epic}",
            )
        else:
            out[row["line_key"]] = (f"project:{c.project_id}", f"{project}, no epic")
    return out


def _group(rows: Sequence[dict[str, Any]], key_of: dict[str, tuple[str, str]]) -> list[Group]:
    groups: dict[str, Group] = {}
    for row in rows:
        key, label = key_of[row["line_key"]]
        group = groups.setdefault(key, Group(key=key, label=label))
        group.sums.add(row)
        group.line_keys.append(row["line_key"])
    return sorted(groups.values(), key=lambda g: g.label.lower())


def _adjustment(a: Any, currency: str | None) -> dict[str, Any]:
    def money(value: Decimal) -> Decimal:
        return costs.to_currency(value, currency) if currency else value

    return {
        "id": a.id,
        "close_id": a.close_id,
        "line_key": a.line_key,
        "kind": a.kind,
        "person_id": a.person_id,
        "work_date": a.work_date,
        "reference": a.reference,
        "category": a.category,
        "previous_line_id": a.previous_line_id,
        "timesheet_line_id": a.timesheet_line_id,
        "timesheet_version": a.timesheet_version,
        "previous_state": a.previous_state,
        "state": a.state,
        "hours_delta": a.hours_delta,
        "amount_delta": money(a.amount_delta),
        "capex_delta": money(a.capex_delta),
        "opex_delta": money(a.opex_delta),
        "provisional_delta": money(a.provisional_delta),
    }


def reconcile(db: Session, month: date, today: date) -> Reconciliation:
    close = periods.in_force(db, month)
    if close is not None:
        rows = _frozen(db, close.id, close.reporting_currency)
        currency = close.reporting_currency
        outstanding = list(close.totals.get("outstanding") or [])
        adjustments = [_adjustment(a, currency) for a in periods.posted_for(db, month)]
    else:
        lines, _ = costs.calculate(db, month, month_end(month))
        rows = [periods.frozen_row(line) for line in lines]
        currency = rates.reporting_currency(db)
        outstanding = periods.outstanding(db, month, today)
        adjustments = []
    people = dict(
        db.execute(
            select(Person.id, Person.display_name).where(
                Person.id.in_({r["person_id"] for r in rows})
            )
        ).all()
    )
    by_person = _group(
        rows,
        {r["line_key"]: (f"person:{r['person_id']}", people.get(r["person_id"], "")) for r in rows},
    )
    by_work = _group(rows, _work_labels(db, rows))
    total = Sums()
    for row in rows:
        total.add(row)
    active = db.scalars(select(Person.id).where(Person.active.is_(True))).all()
    end = month_end(month)
    gaps = [
        {
            "person_id": s.person_id,
            "person": s.person,
            "period_start": s.period_start.isoformat(),
            "period_end": s.period_end.isoformat(),
            "short_minutes": s.short_minutes,
        }
        for s in missing.statuses(db, active, month, today)
        if s.period_start <= end and s.missing
    ]
    return Reconciliation(
        month=month,
        source="closed" if close is not None else "calculated",
        close_id=close.id if close is not None else None,
        reporting_currency=currency,
        lines=rows,
        by_person=by_person,
        by_work=by_work,
        total=total,
        adjustments=adjustments,
        outstanding=outstanding,
        missing=gaps,
    )


def submitted(db: Session, month: date) -> int:
    """Timesheets overlapping ``month`` waiting for approval."""
    return len(
        db.scalars(
            select(Timesheet.id).where(
                Timesheet.state == "submitted",
                Timesheet.period_start <= month_end(month),
                Timesheet.period_end >= month,
            )
        ).all()
    )
