"""Labor cost (docs/LABOR_COST.md#cost-calculation-m173).

Approved time priced at the rate in force and split by the classification that applies.
``costs:read`` is finance only: costs per person reveal rates. Deployment-wide, so only from the
default workspace. Reads are audited as ``costs.viewed`` with the filters only.
"""

from datetime import date, timedelta
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from baluarte import audit
from baluarte.auth.dependencies import Principal, database, require_deployment
from baluarte.auth.roles import Permission
from baluarte.finance import classification as cls
from baluarte.finance import costs, locks, rates

router = APIRouter(prefix="/finance", tags=["finance"])

Reader = Annotated[Principal, Depends(require_deployment(Permission.COSTS_READ))]
Db = Annotated[Session, Depends(database)]
MAX_DAYS = 366


class TotalsOut(BaseModel):
    lines: int
    hours: Decimal
    unpriced_hours: Decimal
    # Priced with an approved classification.
    actual: Decimal
    capex: Decimal
    opex: Decimal
    # Priced, classification pending: neither CapEx nor OpEx yet.
    provisional: Decimal
    # Unpriced lines by reason: no_rate, no_reporting_currency, no_exchange_rate.
    unpriced_reasons: dict[str, int]


class PersonTotals(BaseModel):
    person_id: int
    person: str
    totals: TotalsOut


class LineOut(BaseModel):
    line_id: int
    timesheet_id: int
    timesheet_version: int
    line_digest: str
    person_id: int
    work_date: date
    minutes: int
    hours: Decimal
    category: str | None
    reference: str | None
    state: costs.State
    reason: costs.Reason | None
    rate_id: int | None
    rate_kind: str | None
    hourly_amount: Decimal | None
    rate_currency: str | None
    loaded_factor: Decimal | None
    amount: Decimal | None
    exchange_rate_id: int | None
    exchange_rate: Decimal | None
    reporting_amount: Decimal | None
    classification: cls.Treatment | None
    capex_percent: int
    classified_by: cls.Source | None
    classification_id: int | None
    policy_version_id: int | None
    label_map_version_id: int | None
    # How the label map saw the item's labels: classified, or why not (docs/LABOR_COST.md).
    label_source: str | None
    labels: list[str]
    phase: cls.Phase | None
    capex: Decimal | None
    opex: Decimal | None


class CostsOut(BaseModel):
    since: date
    until: date
    reporting_currency: str | None
    # Months up to this day are closed: their frozen figures are under /finance/periods.
    closed_through: date | None
    leave_hours: Decimal
    totals: TotalsOut
    people: list[PersonTotals]
    lines: list[LineOut]


def _totals(value: costs.Totals) -> TotalsOut:
    return TotalsOut(
        lines=value.lines,
        hours=value.hours,
        unpriced_hours=value.unpriced_hours,
        actual=value.actual,
        capex=value.capex,
        opex=value.opex,
        provisional=value.provisional,
        unpriced_reasons=value.reasons,
    )


def _line(line: costs.CostLine) -> LineOut:
    a = line.applied
    return LineOut(
        line_id=line.line_id,
        timesheet_id=line.timesheet_id,
        timesheet_version=line.timesheet_version,
        line_digest=line.line_digest,
        person_id=line.person_id,
        work_date=line.work_date,
        minutes=line.minutes,
        hours=line.hours,
        category=line.category,
        reference=line.reference,
        state=line.state,
        reason=line.reason,
        rate_id=line.rate_id,
        rate_kind=line.rate_kind,
        hourly_amount=line.hourly_amount,
        rate_currency=line.rate_currency,
        loaded_factor=line.loaded_factor,
        amount=line.amount,
        exchange_rate_id=line.exchange_rate_id,
        exchange_rate=line.exchange_rate,
        reporting_amount=line.reporting_amount,
        classification=a.treatment,
        capex_percent=a.capex_percent,
        classified_by=a.source,
        classification_id=a.classification_id,
        policy_version_id=a.policy_version_id,
        label_map_version_id=a.label_map_version_id,
        label_source=a.label_source,
        labels=list(a.labels),
        phase=a.phase,
        capex=line.capex,
        opex=line.opex,
    )


@router.get(
    "/costs",
    response_model=CostsOut,
    summary="Approved time priced and classified, with totals by person",
)
def get_costs(
    principal: Reader,
    db: Db,
    since: Annotated[date | None, Query()] = None,
    until: Annotated[date | None, Query()] = None,
    person_id: Annotated[int | None, Query(gt=0)] = None,
    with_lines: bool = True,
) -> CostsOut:
    today = date.today()
    start = since or today.replace(day=1)
    end = until or ((start.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1))
    if start > end or (end - start).days >= MAX_DAYS:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={"code": "range", "message": "Choose up to a year, since before until"},
        )
    lines, leave = costs.calculate(db, start, end, [person_id] if person_id else None)
    by_person: dict[int, costs.Totals] = {}
    for line in lines:
        by_person.setdefault(line.person_id, costs.Totals()).add(line)
    named = costs.names(db, set(by_person))
    audit.record(
        db,
        actor=f"user:{principal.user_id}",
        action="costs.viewed",
        resource_type="costs",
        details={"since": start.isoformat(), "until": end.isoformat(), "person_id": person_id},
    )
    db.commit()
    return CostsOut(
        since=start,
        until=end,
        reporting_currency=rates.reporting_currency(db),
        closed_through=locks.closed_through(db),
        leave_hours=leave,
        totals=_totals(costs.totals(lines)),
        people=sorted(
            (
                PersonTotals(person_id=pid, person=named.get(pid, ""), totals=_totals(t))
                for pid, t in by_person.items()
            ),
            key=lambda p: p.person.lower(),
        ),
        lines=[_line(line) for line in lines] if with_lines else [],
    )
