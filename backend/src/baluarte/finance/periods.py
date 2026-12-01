"""Period closing (roadmap M17.4, docs/LABOR_COST.md#period-closing-m174).

Finance closes calendar months, in order. Closing a month freezes its cost lines as calculated
(M17.3) with the timesheet versions, rates, exchange rates, classifications and policy versions
they used. Time not approved by then is left out.

A closed month never changes. What would change it later (time approved late, a correction, an
ended rate) is compared line by line, by ``line_key``, with what the month recorded: its frozen
lines plus adjustments already posted. Each difference is posted as an adjustment when the next
month closes, pointing back to the month and the frozen line it adjusts.

Only the latest closed month can be reopened, by finance with a reason. Its close stays readable;
closing it again records a new close, and the adjustments it posted are worked out afresh.

Audited as ``period.closed`` and ``period.reopened``.
"""

import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from baluarte import audit
from baluarte.db.models import CostAdjustment, PeriodClose, PeriodCostLine, Person
from baluarte.finance import costs, rates
from baluarte.finance.locks import month_end
from baluarte.people import PeopleRefused
from baluarte.policy.changes import Actor
from baluarte.timecapture import missing

ZERO = Decimal(0)
MAX_TEXT = 2000


class PeriodRefused(PeopleRefused):
    """A closing change cannot be made; ``code`` says why."""


@dataclass(frozen=True)
class Values:
    """What a line contributes to its month, in the reporting currency."""

    hours: Decimal
    amount: Decimal
    capex: Decimal
    opex: Decimal
    provisional: Decimal
    state: str | None
    person_id: int
    work_date: date
    reference: str | None
    category: str | None
    frozen_id: int | None = None


@dataclass(frozen=True)
class Adjustment:
    month: date
    line_key: str
    kind: str
    person_id: int
    work_date: date
    reference: str | None
    category: str | None
    previous_line_id: int | None
    timesheet_line_id: int | None
    timesheet_version: int | None
    previous_state: str | None
    state: str | None
    hours_delta: Decimal
    amount_delta: Decimal
    capex_delta: Decimal
    opex_delta: Decimal
    provisional_delta: Decimal


def month_of(value: str) -> date:
    """``YYYY-MM`` as the first day of that month."""
    try:
        return datetime.strptime(value, "%Y-%m").date()
    except ValueError as error:
        raise PeriodRefused("month", "Name a month as YYYY-MM", invalid=True) from error


def next_month(month: date) -> date:
    return month_end(month) + timedelta(days=1)


def _text(value: str | None, field: str, *, required: bool = False) -> str | None:
    cleaned = (value or "").strip()
    if required and not cleaned:
        raise PeriodRefused(field, f"Give a {field}", invalid=True)
    if len(cleaned) > MAX_TEXT:
        raise PeriodRefused(field, f"Keep the {field} to {MAX_TEXT} characters", invalid=True)
    return cleaned or None


def in_force(db: Session, month: date) -> PeriodClose | None:
    return db.scalar(
        select(PeriodClose).where(PeriodClose.month == month, PeriodClose.reopened_at.is_(None))
    )


def latest(db: Session) -> PeriodClose | None:
    return db.scalars(
        select(PeriodClose)
        .where(PeriodClose.reopened_at.is_(None))
        .order_by(PeriodClose.month.desc())
        .limit(1)
    ).first()


def closes(db: Session) -> Sequence[PeriodClose]:
    return db.scalars(
        select(PeriodClose).order_by(PeriodClose.month.desc(), PeriodClose.id.desc())
    ).all()


def _current(line: costs.CostLine) -> Values:
    priced = line.reporting_amount if line.state != "unpriced" else None
    return Values(
        hours=line.hours,
        amount=priced or ZERO,
        capex=line.capex or ZERO,
        opex=line.opex or ZERO,
        provisional=(priced or ZERO) if line.state == "provisional" else ZERO,
        state=line.state,
        person_id=line.person_id,
        work_date=line.work_date,
        reference=line.reference,
        category=line.category,
    )


def _frozen(row: PeriodCostLine) -> Values:
    priced = row.reporting_amount if row.state != "unpriced" else None
    return Values(
        hours=row.hours,
        amount=priced or ZERO,
        capex=row.capex or ZERO,
        opex=row.opex or ZERO,
        provisional=(priced or ZERO) if row.state == "provisional" else ZERO,
        state=row.state,
        person_id=row.person_id,
        work_date=row.work_date,
        reference=row.reference,
        category=row.category,
        frozen_id=row.id,
    )


def recorded(db: Session, month: date) -> dict[str, Values]:
    """What a closed month records per line: its frozen lines, plus adjustments posted for it by
    closes in force. Empty when the month has no close in force."""
    close = in_force(db, month)
    if close is None:
        return {}
    out = {
        row.line_key: _frozen(row)
        for row in db.scalars(select(PeriodCostLine).where(PeriodCostLine.close_id == close.id))
    }
    posted = db.scalars(
        select(CostAdjustment)
        .join(PeriodClose, PeriodClose.id == CostAdjustment.close_id)
        .where(CostAdjustment.month == month, PeriodClose.reopened_at.is_(None))
        .order_by(CostAdjustment.id)
    )
    for adj in posted:
        before = out.get(adj.line_key) or Values(
            ZERO,
            ZERO,
            ZERO,
            ZERO,
            ZERO,
            None,
            adj.person_id,
            adj.work_date,
            adj.reference,
            adj.category,
        )
        out[adj.line_key] = replace(
            before,
            hours=before.hours + adj.hours_delta,
            amount=before.amount + adj.amount_delta,
            capex=before.capex + adj.capex_delta,
            opex=before.opex + adj.opex_delta,
            provisional=before.provisional + adj.provisional_delta,
            state=adj.state,
        )
    return out


def _differences(
    month: date, was: dict[str, Values], now: list[costs.CostLine], currency: str | None
) -> list[Adjustment]:
    def money(value: Decimal) -> Decimal:
        return costs.to_currency(value, currency) if currency else value

    current = {line.line_key: line for line in now}
    out: list[Adjustment] = []
    for key in sorted(set(was) | set(current)):
        before = was.get(key)
        line = current.get(key)
        after = _current(line) if line is not None else None
        old = before or Values(ZERO, ZERO, ZERO, ZERO, ZERO, None, 0, month, None, None)
        new = after or Values(ZERO, ZERO, ZERO, ZERO, ZERO, None, 0, month, None, None)
        deltas = (
            new.hours - old.hours,
            money(new.amount - old.amount),
            money(new.capex - old.capex),
            money(new.opex - old.opex),
            money(new.provisional - old.provisional),
        )
        if not any(deltas) and old.state == new.state:
            continue
        source = after or before
        assert source is not None  # noqa: S101 - one of them exists
        out.append(
            Adjustment(
                month=month,
                line_key=key,
                kind="added"
                if before is None or before.state is None
                else "removed"
                if after is None
                else "changed",
                person_id=source.person_id,
                work_date=source.work_date,
                reference=source.reference,
                category=source.category,
                previous_line_id=before.frozen_id if before else None,
                timesheet_line_id=line.line_id if line else None,
                timesheet_version=line.timesheet_version if line else None,
                previous_state=before.state if before else None,
                state=after.state if after else None,
                hours_delta=deltas[0],
                amount_delta=deltas[1],
                capex_delta=deltas[2],
                opex_delta=deltas[3],
                provisional_delta=deltas[4],
            )
        )
    return out


def pending_adjustments(db: Session, before: date | None = None) -> list[Adjustment]:
    """Differences between what each closed month records and what it would be now, for closed
    months before ``before`` (all closed months when None)."""
    out: list[Adjustment] = []
    for close in sorted(
        (c for c in closes(db) if c.reopened_at is None and (before is None or c.month < before)),
        key=lambda c: c.month,
    ):
        lines, _ = costs.calculate(db, close.month, month_end(close.month))
        out.extend(
            _differences(close.month, recorded(db, close.month), lines, close.reporting_currency)
        )
    return out


def _digest(rows: Sequence[dict[str, Any]]) -> str:
    text = json.dumps(
        sorted(rows, key=lambda r: r["line_key"]),
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    return hashlib.sha256(text.encode()).hexdigest()


def _frozen_row(line: costs.CostLine) -> dict[str, Any]:
    a = line.applied
    return {
        "line_key": line.line_key,
        "timesheet_line_id": line.line_id,
        "timesheet_id": line.timesheet_id,
        "timesheet_version": line.timesheet_version,
        "line_digest": line.line_digest,
        "person_id": line.person_id,
        "work_date": line.work_date,
        "minutes": line.minutes,
        "hours": line.hours,
        "category": line.category,
        "reference": line.reference,
        "state": line.state,
        "reason": line.reason,
        "rate_id": line.rate_id,
        "hourly_amount": line.hourly_amount,
        "rate_currency": line.rate_currency,
        "loaded_factor": line.loaded_factor,
        "amount": line.amount,
        "exchange_rate_id": line.exchange_rate_id,
        "exchange_rate": line.exchange_rate,
        "reporting_amount": line.reporting_amount,
        "treatment": a.treatment,
        "capex_percent": a.capex_percent,
        "classified_by": a.source,
        "classification_id": a.classification_id,
        "policy_version_id": a.policy_version_id,
        "phase": a.phase,
        "capex": line.capex,
        "opex": line.opex,
    }


def adjustment_totals(adjustments: Sequence[Adjustment | CostAdjustment]) -> dict[str, str]:
    return {
        "hours": str(sum((a.hours_delta for a in adjustments), ZERO)),
        "amount": str(sum((a.amount_delta for a in adjustments), ZERO)),
        "capex": str(sum((a.capex_delta for a in adjustments), ZERO)),
        "opex": str(sum((a.opex_delta for a in adjustments), ZERO)),
        "provisional": str(sum((a.provisional_delta for a in adjustments), ZERO)),
    }


def totals_json(value: costs.Totals) -> dict[str, Any]:
    return {
        "lines": value.lines,
        "hours": str(value.hours),
        "unpriced_hours": str(value.unpriced_hours),
        "actual": str(value.actual),
        "capex": str(value.capex),
        "opex": str(value.opex),
        "provisional": str(value.provisional),
        "unpriced_reasons": value.reasons,
    }


def outstanding(db: Session, month: date, today: date) -> list[dict[str, Any]]:
    """Timesheet periods overlapping ``month`` that are not approved, for active people with
    time expected or recorded: left out of the close."""
    people = db.scalars(select(Person.id).where(Person.active.is_(True))).all()
    end = month_end(month)
    return [
        {
            "person_id": s.person_id,
            "person": s.person,
            "period_start": s.period_start.isoformat(),
            "period_end": s.period_end.isoformat(),
            "state": s.state,
            "worked_minutes": s.worked_minutes,
        }
        for s in missing.statuses(db, people, month, today, grace_days=0)
        if s.period_start <= end
        and s.state != "approved"
        and (s.worked_minutes > 0 or s.expected_minutes > 0)
    ]


def close(db: Session, month: date, note: str | None, by: Actor, today: date) -> PeriodClose:
    if month.day != 1:
        raise PeriodRefused("month", "Close a whole calendar month", invalid=True)
    if month_end(month) >= today:
        raise PeriodRefused("not_ended", f"{month:%Y-%m} has not ended yet")
    if in_force(db, month) is not None:
        raise PeriodRefused("already_closed", f"{month:%Y-%m} is already closed")
    last = latest(db)
    if last is not None and month != next_month(last.month):
        raise PeriodRefused(
            "out_of_order",
            f"Months close in order: close {next_month(last.month):%Y-%m} next"
            if month > last.month
            else f"{month:%Y-%m} is before the latest closed month; reopen months to change it",
        )
    lines, _ = costs.calculate(db, month, month_end(month))
    adjustments = pending_adjustments(db, month)
    frozen = [_frozen_row(line) for line in lines]
    totals = totals_json(costs.totals(lines))
    totals["adjustments"] = adjustment_totals(adjustments)
    totals["outstanding"] = outstanding(db, month, today)
    row = PeriodClose(
        month=month,
        reporting_currency=rates.reporting_currency(db),
        totals=totals,
        lines=len(frozen),
        adjustments=len(adjustments),
        digest=_digest(frozen),
        note=_text(note, "note"),
        closed_by=by.actor,
        closed_by_user_id=by.user_id,
    )
    db.add(row)
    db.flush()
    db.add_all(PeriodCostLine(close_id=row.id, **values) for values in frozen)
    db.add_all(
        CostAdjustment(
            close_id=row.id,
            month=a.month,
            line_key=a.line_key,
            kind=a.kind,
            person_id=a.person_id,
            work_date=a.work_date,
            reference=a.reference,
            category=a.category,
            previous_line_id=a.previous_line_id,
            timesheet_line_id=a.timesheet_line_id,
            timesheet_version=a.timesheet_version,
            previous_state=a.previous_state,
            state=a.state,
            hours_delta=a.hours_delta,
            amount_delta=a.amount_delta,
            capex_delta=a.capex_delta,
            opex_delta=a.opex_delta,
            provisional_delta=a.provisional_delta,
        )
        for a in adjustments
    )
    db.flush()
    for posted in posted_in(db, row.id):
        audit.record(
            db,
            actor=by.actor,
            action="period.adjustment_posted",
            resource_type="cost_adjustment",
            resource_id=str(posted.id),
            details={"month": f"{posted.month:%Y-%m}", "kind": posted.kind, "close_id": row.id},
        )
    audit.record(
        db,
        actor=by.actor,
        action="period.closed",
        resource_type="period_close",
        resource_id=str(row.id),
        details={
            "month": f"{month:%Y-%m}",
            "lines": row.lines,
            "adjustments": row.adjustments,
            "digest": row.digest,
        },
    )
    return row


def reopen(db: Session, month: date, reason: str, by: Actor) -> PeriodClose:
    row = in_force(db, month)
    if row is None:
        raise PeriodRefused("not_closed", f"{month:%Y-%m} is not closed")
    last = latest(db)
    if last is not None and last.id != row.id:
        raise PeriodRefused(
            "not_latest", f"Reopen {last.month:%Y-%m} first: only the latest closed month reopens"
        )
    row.reopen_reason = _text(reason, "reason", required=True)
    row.reopened_by = by.actor
    row.reopened_by_user_id = by.user_id
    row.reopened_at = datetime.now(UTC)
    db.flush()
    audit.record(
        db,
        actor=by.actor,
        action="period.reopened",
        resource_type="period_close",
        resource_id=str(row.id),
        details={"month": f"{month:%Y-%m}", "reason": row.reopen_reason},
    )
    return row


def frozen_lines(db: Session, close_id: int) -> Sequence[PeriodCostLine]:
    return db.scalars(
        select(PeriodCostLine)
        .where(PeriodCostLine.close_id == close_id)
        .order_by(PeriodCostLine.person_id, PeriodCostLine.work_date, PeriodCostLine.id)
    ).all()


def posted_in(db: Session, close_id: int) -> Sequence[CostAdjustment]:
    return db.scalars(
        select(CostAdjustment)
        .where(CostAdjustment.close_id == close_id)
        .order_by(CostAdjustment.id)
    ).all()


def posted_for(db: Session, month: date) -> Sequence[CostAdjustment]:
    """Adjustments to ``month`` posted by closes in force."""
    return db.scalars(
        select(CostAdjustment)
        .join(PeriodClose, PeriodClose.id == CostAdjustment.close_id)
        .where(CostAdjustment.month == month, PeriodClose.reopened_at.is_(None))
        .order_by(CostAdjustment.id)
    ).all()
