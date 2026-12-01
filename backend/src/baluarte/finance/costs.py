"""Cost calculation (roadmap M17.3, docs/LABOR_COST.md#cost-calculation-m173).

Only approved time is priced: the lines of each person's approved timesheet version, day by day.
Each line becomes a cost record: its hours, the person's rate in force on the work date, the
exchange rate to the reporting currency, the classification that applies, and the CapEx and
OpEx amounts.

Arithmetic is decimal throughout:

- hours are rounded minutes / 60, kept to 4 decimal places;
- the amount in the rate's currency is hours x hourly amount x loaded factor;
- the amount in the reporting currency is that, unrounded, x the exchange rate;
- each amount is rounded half-even to its currency's minor unit, once, at the line;
- CapEx is the reporting amount x the CapEx percentage, rounded the same way, and OpEx is the
  rest, so the two always add up to the line's amount, and totals are sums of lines.

A line is ``actual`` when it is priced and an approved classification applies, ``provisional``
when priced but its classification is pending, and ``unpriced`` when the person has no rate on
the day, or the rate's currency has no exchange rate (``reason`` says which). Leave is reported
as hours and never priced: a loaded rate already accounts for paid leave.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_EVEN, Decimal
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from baluarte.db.models import LaborRate, Person, Timesheet, TimesheetLine
from baluarte.finance import classification as cls
from baluarte.finance import rates

State = Literal["actual", "provisional", "unpriced"]
Reason = Literal["no_rate", "no_reporting_currency", "no_exchange_rate"]
HOURS = Decimal("0.0001")
# ISO 4217 minor units that are not 2.
_MINOR_UNITS = {
    **dict.fromkeys(
        ("BIF CLP DJF GNF ISK JPY KMF KRW PYG RWF UGX UYI VND VUV XAF XOF XPF".split()),
        0,
    ),
    **dict.fromkeys("BHD IQD JOD KWD LYD OMR TND".split(), 3),
    "CLF": 4,
    "UYW": 4,
}


def minor_units(currency: str) -> int:
    """Decimal places of ``currency``'s minor unit (ISO 4217); 2 unless known otherwise."""
    return _MINOR_UNITS.get(currency, 2)


def to_currency(amount: Decimal, currency: str) -> Decimal:
    """``amount`` rounded half-even to the currency's minor unit."""
    return amount.quantize(Decimal(1).scaleb(-minor_units(currency)), rounding=ROUND_HALF_EVEN)


def line_key(person_id: int, line: TimesheetLine) -> str:
    """Names a line's work across timesheet versions: a correction keeps the key of the entry it
    corrects, so a closed month's line and its later version can be compared."""
    source = line.record_id if line.kind == "native" else line.time_entry_id
    return f"{person_id}:{line.kind}:{source}:{line.work_date.isoformat()}"


def hours_of(minutes: int) -> Decimal:
    return (Decimal(minutes) / Decimal(60)).quantize(HOURS, rounding=ROUND_HALF_EVEN)


@dataclass(frozen=True)
class CostLine:
    """One approved timesheet line, priced and classified."""

    line_id: int
    # The same work across timesheet versions: person, source record and day.
    line_key: str
    timesheet_id: int
    timesheet_version: int
    line_digest: str
    person_id: int
    work_date: date
    minutes: int
    hours: Decimal
    category: str | None
    reference: str | None
    state: State
    reason: Reason | None
    rate_id: int | None
    rate_kind: str | None
    hourly_amount: Decimal | None
    rate_currency: str | None
    loaded_factor: Decimal | None
    amount: Decimal | None
    exchange_rate_id: int | None
    exchange_rate: Decimal | None
    reporting_currency: str | None
    reporting_amount: Decimal | None
    applied: cls.Applied
    capex: Decimal | None
    opex: Decimal | None


@dataclass
class Totals:
    """Sums of lines in the reporting currency; hours of every line, priced or not."""

    lines: int = 0
    hours: Decimal = Decimal(0)
    leave_hours: Decimal = Decimal(0)
    unpriced_hours: Decimal = Decimal(0)
    actual: Decimal = Decimal(0)
    provisional: Decimal = Decimal(0)
    capex: Decimal = Decimal(0)
    opex: Decimal = Decimal(0)
    reasons: dict[str, int] = field(default_factory=dict)

    def add(self, line: CostLine) -> None:
        self.lines += 1
        self.hours += line.hours
        if line.state == "unpriced":
            self.unpriced_hours += line.hours
            key = line.reason or "unknown"
            self.reasons[key] = self.reasons.get(key, 0) + 1
            return
        amount = line.reporting_amount or Decimal(0)
        if line.state == "actual":
            self.actual += amount
            self.capex += line.capex or Decimal(0)
            self.opex += line.opex or Decimal(0)
        else:
            self.provisional += amount


def _lines(
    db: Session, since: date, until: date, person_ids: Sequence[int] | None
) -> Sequence[tuple[TimesheetLine, Timesheet]]:
    query = (
        select(TimesheetLine, Timesheet)
        .join(Timesheet, Timesheet.id == TimesheetLine.timesheet_id)
        .where(
            Timesheet.state == "approved",
            TimesheetLine.work_date >= since,
            TimesheetLine.work_date <= until,
        )
        .order_by(Timesheet.person_id, TimesheetLine.work_date, TimesheetLine.id)
    )
    if person_ids is not None:
        query = query.where(Timesheet.person_id.in_(person_ids))
    return [(line, sheet) for line, sheet in db.execute(query).all()]


def calculate(
    db: Session, since: date, until: date, person_ids: Sequence[int] | None = None
) -> tuple[list[CostLine], Decimal]:
    """Cost lines for approved time worked from ``since`` to ``until``, and leave hours."""
    found = _lines(db, since, until, person_ids)
    work = [(line, sheet) for line, sheet in found if line.leave_type is None]
    leave = sum(
        (hours_of(line.rounded_minutes) for line, _ in found if line.leave_type), Decimal(0)
    )
    contexts = cls.contexts(db, [line for line, _ in work])
    target = rates.reporting_currency(db)
    # The same person, day, currency or work item recurs across lines: look each up once.
    applied_of: dict[tuple[cls.WorkContext, date], cls.Applied] = {}
    rate_of: dict[tuple[int, date], LaborRate | None] = {}
    conversion_of: dict[tuple[str, date], rates.Conversion | None] = {}
    out: list[CostLine] = []
    for line, sheet in work:
        hours = hours_of(line.rounded_minutes)
        key = (contexts[line.id], line.work_date)
        if key not in applied_of:
            applied_of[key] = cls.classify(db, *key)
        applied = applied_of[key]
        who = (sheet.person_id, line.work_date)
        if who not in rate_of:
            rate_of[who] = rates.rate_on(db, *who)
        rate = rate_of[who]
        conversion = None
        if rate is not None:
            pair = (rate.currency, line.work_date)
            if pair not in conversion_of:
                conversion_of[pair] = rates.conversion_on(db, *pair)
            conversion = conversion_of[pair]
        reason: Reason | None = None
        if rate is None:
            reason = "no_rate"
        elif target is None:
            reason = "no_reporting_currency"
        elif conversion is None:
            reason = "no_exchange_rate"
        amount = reporting = capex = opex = None
        if rate is not None:
            raw = hours * rate.hourly_amount * rate.loaded_factor
            amount = to_currency(raw, rate.currency)
            if conversion is not None and target is not None:
                reporting = to_currency(raw * conversion.rate, target)
                if applied.state == "approved":
                    capex = to_currency(reporting * applied.capex_percent / 100, target)
                    opex = reporting - capex
        state: State = (
            "unpriced"
            if reason is not None
            else "actual"
            if applied.state == "approved"
            else "provisional"
        )
        out.append(
            CostLine(
                line_id=line.id,
                line_key=line_key(sheet.person_id, line),
                timesheet_id=sheet.id,
                timesheet_version=sheet.version,
                line_digest=line.digest,
                person_id=sheet.person_id,
                work_date=line.work_date,
                minutes=line.rounded_minutes,
                hours=hours,
                category=line.category,
                reference=line.reference,
                state=state,
                reason=reason,
                rate_id=rate.id if rate else None,
                rate_kind=rate.kind if rate else None,
                hourly_amount=rate.hourly_amount if rate else None,
                rate_currency=rate.currency if rate else None,
                loaded_factor=rate.loaded_factor if rate else None,
                amount=amount,
                exchange_rate_id=conversion.exchange_rate_id if conversion else None,
                exchange_rate=conversion.rate if conversion else None,
                reporting_currency=target,
                reporting_amount=reporting,
                applied=applied,
                capex=capex,
                opex=opex,
            )
        )
    return out, leave


def totals(lines: Sequence[CostLine]) -> Totals:
    out = Totals()
    for line in lines:
        out.add(line)
    return out


def names(db: Session, person_ids: set[int]) -> dict[int, str]:
    if not person_ids:
        return {}
    return dict(
        db.execute(select(Person.id, Person.display_name).where(Person.id.in_(person_ids))).all()
    )
