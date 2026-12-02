"""Facts for reports (roadmap M19.2): one per line a report sums, with its value on every
dimension as of its work date.

Hours come from the current version of each timesheet period, approved or submitted. Cost comes
from the month's cost lines as the reconciliation reads them: a closed month's frozen lines, or
an open month's lines calculated today (``planning.money.month_rows``), so report totals agree
with the M17 reconciliation.
"""

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from baluarte import organization
from baluarte.db.models import (
    CostAdjustment,
    GitLabGroup,
    GitLabProject,
    LaborRate,
    OrgUnit,
    PeriodClose,
    PeriodCostLine,
    PlanItem,
    Team,
    TeamMember,
    Timesheet,
    TimesheetLine,
)
from baluarte.finance import classification as cls
from baluarte.finance import costs, rates, reconcile
from baluarte.finance.locks import month_end
from baluarte.planning import links, money

ZERO = Decimal(0)
NONE = "none"
Value = tuple[str, str]  # (key, label)


@dataclass
class Fact:
    """One line: what it adds to each measure, and where it sits on each dimension."""

    line_key: str
    timesheet_line_id: int
    timesheet_id: int
    person_id: int
    work_date: date
    hours: Decimal
    measures: dict[str, Decimal]
    # Each dimension's values; a list since a person can be in several teams.
    values: dict[str, list[Value]] = field(default_factory=dict)
    # The line as read, for drilling down (money fields only for finance).
    detail: dict[str, Any] = field(default_factory=dict)


@dataclass
class MonthCoverage:
    month: date
    # closed: frozen lines; calculated: worked out today; timesheets: hours report.
    source: str
    lines: int
    # Timesheets overlapping the month waiting for a decision.
    submitted: int
    unpriced_lines: int = 0


@dataclass
class Read:
    facts: list[Fact]
    coverage: list[MonthCoverage]
    currency: str | None = None


# --- context shared by both reports -----------------------------------------------------------


class _Context:
    """Looks up each line's organization, work and plan, once per person, project or item."""

    def __init__(self, db: Session, person_ids: set[int], lines: Sequence[TimesheetLine]):
        self.db = db
        self.names = costs.names(db, person_ids)
        self.org = organization.assignments(db, sorted(person_ids))
        self.units = {u.id: u for u in db.scalars(select(OrgUnit))}
        self.memberships: dict[int, list[TeamMember]] = defaultdict(list)
        if person_ids:
            for m in db.scalars(select(TeamMember).where(TeamMember.person_id.in_(person_ids))):
                self.memberships[m.person_id].append(m)
        self.teams = dict(db.execute(select(Team.id, Team.name)).all())
        self.contexts = cls.contexts(db, list(lines))
        project_ids = {c.project_id for c in self.contexts.values() if c.project_id}
        group_ids = {c.epic_group_id for c in self.contexts.values() if c.epic_group_id}
        self.projects = (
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
        self.groups = (
            dict(
                db.execute(
                    select(GitLabGroup.id, GitLabGroup.full_path).where(
                        GitLabGroup.id.in_(group_ids)
                    )
                ).all()
            )
            if group_ids
            else {}
        )
        self.items = {i.id: i for i in db.scalars(select(PlanItem))}
        self.fiscal = organization.fiscal_history(db)
        self._placed: dict[tuple[tuple[str, ...], date], int | None] = {}

    def initiative(self, line: TimesheetLine) -> int | None:
        context = self.contexts.get(line.id, cls.WorkContext())
        keys = tuple(links.context_keys(context))
        key = (keys, line.work_date)
        if key not in self._placed:
            link = links.placed(self.db, keys, line.work_date)
            self._placed[key] = link.item_id if link is not None else None
        return self._placed[key]

    def _unit(self, person_id: int, kind: str, day: date) -> Value:
        found = organization.unit_on(self.org.get(person_id, []), kind, day)
        unit = self.units.get(found) if found is not None else None
        if unit is None:
            return (NONE, f"No {organization.NAMES[kind]}")
        return (f"{kind}:{unit.id}", f"{unit.code} · {unit.name}")

    def _plan(self, initiative_id: int | None) -> dict[str, list[Value]]:
        out: dict[str, list[Value]] = {
            "initiative": [(NONE, "Unassigned")],
            "program": [(NONE, "Unassigned")],
            "portfolio": [(NONE, "Unassigned")],
        }
        item = self.items.get(initiative_id) if initiative_id is not None else None
        while item is not None:
            if item.level in out:
                out[item.level] = [(f"item:{item.id}", item.name)]
            item = self.items.get(item.parent_id) if item.parent_id is not None else None
        return out

    def values(
        self, line: TimesheetLine, person_id: int, initiative_id: int | None
    ) -> dict[str, list[Value]]:
        day = line.work_date
        context = self.contexts.get(line.id, cls.WorkContext())
        teams = [
            (f"team:{m.team_id}", self.teams.get(m.team_id, f"team {m.team_id}"))
            for m in self.memberships.get(person_id, [])
            if m.start_on <= day and (m.end_on is None or day <= m.end_on)
        ]
        if context.project_id is not None:
            project: Value = (
                f"project:{context.project_id}",
                self.projects.get(context.project_id, f"project {context.project_id}"),
            )
        else:
            project = (NONE, "No project")
        if context.epic_group_id is not None and context.epic_iid is not None:
            path = self.groups.get(context.epic_group_id, str(context.epic_group_id))
            epic: Value = (
                f"epic:{context.epic_group_id}:{context.epic_iid}",
                f"{path}&{context.epic_iid}",
            )
        else:
            epic = (NONE, "No epic")
        if line.leave_type:
            category: Value = (f"leave:{line.leave_type}", f"Leave ({line.leave_type})")
        elif line.category:
            category = (f"category:{line.category}", line.category)
        else:
            category = (NONE, "Issue work")
        month = day.replace(day=1)
        fiscal = organization.fiscal_period(self.fiscal, month)
        return {
            "person": [(f"person:{person_id}", self.names.get(person_id, f"person {person_id}"))],
            "team": sorted(set(teams)) or [(NONE, "No team")],
            "department": [self._unit(person_id, "department", day)],
            "cost_center": [self._unit(person_id, "cost_center", day)],
            "project": [project],
            "epic": [epic],
            "category": [category],
            **self._plan(initiative_id),
            "month": [(f"{month:%Y-%m}", f"{month:%Y-%m}")],
            "fiscal_quarter": [
                (f"{fiscal.quarter_start:%Y-%m}", fiscal.quarter_label),
            ],
            "fiscal_year": [(f"{fiscal.year_start:%Y-%m}", fiscal.year_label)],
        }


def _work(values: dict[str, list[Value]]) -> dict[str, Any]:
    """The line's work and plan, as labels, for drilling down."""
    return {
        key: values[key][0][1]
        for key in ("project", "epic", "category", "initiative", "department", "cost_center")
    }


# --- hours ------------------------------------------------------------------------------------


def hours(db: Session, months: Sequence[date]) -> Read:
    since, until = months[0], month_end(months[-1])
    found = db.execute(
        select(TimesheetLine, Timesheet)
        .join(Timesheet, Timesheet.id == TimesheetLine.timesheet_id)
        .where(
            Timesheet.state.in_(("approved", "submitted")),
            TimesheetLine.work_date >= since,
            TimesheetLine.work_date <= until,
        )
        .order_by(Timesheet.person_id, TimesheetLine.work_date, TimesheetLine.id)
    ).all()
    context = _Context(db, {sheet.person_id for _, sheet in found}, [line for line, _ in found])
    facts = []
    lines_per_month: dict[date, int] = defaultdict(int)
    for line, sheet in found:
        values = context.values(line, sheet.person_id, context.initiative(line))
        values["approval"] = [
            ("approved", "Approved") if sheet.state == "approved" else ("submitted", "Submitted")
        ]
        hours_ = costs.hours_of(line.rounded_minutes)
        lines_per_month[line.work_date.replace(day=1)] += 1
        facts.append(
            Fact(
                line_key=costs.line_key(sheet.person_id, line),
                timesheet_line_id=line.id,
                timesheet_id=sheet.id,
                person_id=sheet.person_id,
                work_date=line.work_date,
                hours=hours_,
                measures={"hours": hours_, "lines": Decimal(1)},
                values=values,
                detail={
                    "timesheet_version": sheet.version,
                    "approval": sheet.state,
                    "minutes": line.minutes,
                    "rounded_minutes": line.rounded_minutes,
                    "reference": line.reference,
                    **_work(values),
                },
            )
        )
    coverage = [
        MonthCoverage(m, "timesheets", lines_per_month.get(m, 0), reconcile.submitted(db, m))
        for m in months
    ]
    return Read(facts, coverage)


# --- cost -------------------------------------------------------------------------------------


def _classification(row: dict[str, Any]) -> Value:
    if row["state"] == "unpriced":
        return ("unpriced", "Unpriced")
    if row["state"] == "provisional":
        return ("pending", "Pending")
    percent = int(row["capex_percent"] or 0)
    if percent == 100:
        return ("capex", "CapEx")
    if percent == 0:
        return ("opex", "OpEx")
    return (f"split:{percent}", f"{percent}% CapEx")


def cost(db: Session, months: Sequence[date]) -> Read:
    read = {m: money.month_rows(db, m) for m in months}
    rows = [row for found in read.values() for row in found.rows]
    ids = [r["timesheet_line_id"] for r in rows]
    lines = (
        {
            line.id: line
            for line in db.scalars(select(TimesheetLine).where(TimesheetLine.id.in_(ids)))
        }
        if ids
        else {}
    )
    context = _Context(db, {r["person_id"] for r in rows}, list(lines.values()))
    rate_ids = {r["rate_id"] for r in rows if r["rate_id"] is not None}
    kinds = (
        dict(
            db.execute(select(LaborRate.id, LaborRate.kind).where(LaborRate.id.in_(rate_ids))).all()
        )
        if rate_ids
        else {}
    )
    facts = []
    coverage = []
    for month, found in read.items():
        unpriced = 0
        for row in found.rows:
            line = lines[row["timesheet_line_id"]]
            values = context.values(line, row["person_id"], found.placed[row["line_key"]])
            values["classification"] = [_classification(row)]
            kind = kinds.get(row["rate_id"]) if row["rate_id"] is not None else None
            values["worker"] = [
                (kind, "Employee" if kind == "employee" else "Contractor")
                if kind
                else (NONE, "No rate")
            ]
            amount = row["reporting_amount"] or ZERO
            measures = {
                "hours": row["hours"],
                "unpriced_hours": row["hours"] if row["state"] == "unpriced" else ZERO,
                "actual": amount if row["state"] == "actual" else ZERO,
                "provisional": amount if row["state"] == "provisional" else ZERO,
                "capex": (row["capex"] or ZERO) if row["state"] == "actual" else ZERO,
                "opex": (row["opex"] or ZERO) if row["state"] == "actual" else ZERO,
                "lines": Decimal(1),
            }
            unpriced += row["state"] == "unpriced"
            facts.append(
                Fact(
                    line_key=row["line_key"],
                    timesheet_line_id=row["timesheet_line_id"],
                    timesheet_id=row["timesheet_id"],
                    person_id=row["person_id"],
                    work_date=row["work_date"],
                    hours=row["hours"],
                    measures=measures,
                    values=values,
                    detail={
                        "source": found.source,
                        "timesheet_version": row["timesheet_version"],
                        "state": row["state"],
                        "reason": row["reason"],
                        "reference": row["reference"],
                        **_work(values),
                        "money": {
                            "rate_id": row["rate_id"],
                            "hourly_amount": row["hourly_amount"],
                            "rate_currency": row["rate_currency"],
                            "loaded_factor": row["loaded_factor"],
                            "amount": row["amount"],
                            "exchange_rate_id": row["exchange_rate_id"],
                            "exchange_rate": row["exchange_rate"],
                            "reporting_amount": row["reporting_amount"],
                            "capex_percent": row["capex_percent"],
                            "classification_id": row["classification_id"],
                            "classified_by": row["classified_by"],
                            "capex": row["capex"],
                            "opex": row["opex"],
                        },
                    },
                )
            )
        coverage.append(
            MonthCoverage(
                month, found.source, len(found.rows), reconcile.submitted(db, month), unpriced
            )
        )
    return Read(facts, coverage, rates.reporting_currency(db))


# --- capitalization ---------------------------------------------------------------------------


def capitalization(db: Session, months: Sequence[date]) -> Read:
    """The cost report's lines, plus the adjustments posted by each month's close (to earlier,
    already closed months), counted in the month that posted them: a closed month never changes,
    so a late approval or a correction lands in the period that closes after it."""
    read = cost(db, months)
    for fact in read.facts:
        fact.values["entry"] = [("line", "Cost lines")]
    found = db.execute(
        select(CostAdjustment, PeriodClose.month)
        .join(PeriodClose, PeriodClose.id == CostAdjustment.close_id)
        .where(PeriodClose.month.in_(list(months)), PeriodClose.reopened_at.is_(None))
        .order_by(CostAdjustment.id)
    ).all()
    if not found:
        return read
    previous = {
        row.id: row.timesheet_line_id
        for row in db.scalars(
            select(PeriodCostLine).where(
                PeriodCostLine.id.in_(
                    [a.previous_line_id for a, _ in found if a.previous_line_id is not None]
                )
            )
        )
    }
    line_ids = {a.timesheet_line_id or previous.get(a.previous_line_id or 0) for a, _ in found} - {
        None
    }
    lines = {
        line.id: line
        for line in db.scalars(select(TimesheetLine).where(TimesheetLine.id.in_(line_ids)))
    }
    context = _Context(db, {a.person_id for a, _ in found}, list(lines.values()))
    for adjustment, posted in found:
        line = lines.get(
            adjustment.timesheet_line_id or previous.get(adjustment.previous_line_id or 0) or 0
        )
        if line is None:  # pragma: no cover - an adjustment always names a line
            continue
        values = context.values(line, adjustment.person_id, context.initiative(line))
        fiscal = organization.fiscal_period(context.fiscal, posted)
        values["month"] = [(f"{posted:%Y-%m}", f"{posted:%Y-%m}")]
        values["fiscal_quarter"] = [(f"{fiscal.quarter_start:%Y-%m}", fiscal.quarter_label)]
        values["fiscal_year"] = [(f"{fiscal.year_start:%Y-%m}", fiscal.year_label)]
        values["entry"] = [("adjustment", "Adjustments to earlier months")]
        read.facts.append(
            Fact(
                line_key=f"adjustment:{adjustment.id}",
                timesheet_line_id=line.id,
                timesheet_id=line.timesheet_id,
                person_id=adjustment.person_id,
                work_date=adjustment.work_date,
                hours=adjustment.hours_delta,
                measures={
                    "hours": adjustment.hours_delta,
                    "actual": adjustment.capex_delta + adjustment.opex_delta,
                    "provisional": adjustment.provisional_delta,
                    "capex": adjustment.capex_delta,
                    "opex": adjustment.opex_delta,
                    "lines": Decimal(1),
                },
                values=values,
                detail={
                    "adjustment_id": adjustment.id,
                    "adjusts": f"{adjustment.month:%Y-%m}",
                    "posted_in": f"{posted:%Y-%m}",
                    "kind": adjustment.kind,
                    "state": adjustment.state,
                    "previous_state": adjustment.previous_state,
                    "reference": adjustment.reference,
                    **_work(values),
                    "money": {
                        "amount_delta": adjustment.amount_delta,
                        "capex_delta": adjustment.capex_delta,
                        "opex_delta": adjustment.opex_delta,
                        "provisional_delta": adjustment.provisional_delta,
                    },
                },
            )
        )
    return read
