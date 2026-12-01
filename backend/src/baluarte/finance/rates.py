"""The reporting currency, exchange rates and rates per person (roadmap M17.1,
docs/LABOR_COST.md#finance-role-and-rates-m171).

- One reporting currency for the deployment, set by finance before any exchange rate. It changes
  only while no exchange rate to it is open, so no conversion is reinterpreted.
- An exchange rate gives one unit of a currency in the reporting currency from a date. The rate
  in force on a day is the latest open one on or before it; with none, a cost is unpriced, never
  converted at a guess.
- A rate gives a person's hourly amount from a date, ``employee`` or ``contractor``, in a
  currency, with a loaded-cost factor. The rate in force on a day is the latest open one on or
  before it. A rate is never edited: a later one supersedes it, or it is ended with a reason when
  it was entered in error.

Changes are audited as ``reporting_currency.set``, ``exchange_rate.*`` and ``rate.*``. Pay is
personal: a rate's audit entry names the person, kind, currency and date, never the amount, which
only ``rates:read`` reads from ``labor_rate`` itself.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from baluarte import audit
from baluarte.db.models import ExchangeRate, LaborRate, Person, ReportingCurrency
from baluarte.finance import locks
from baluarte.people import PeopleRefused
from baluarte.policy.changes import Actor

RateKind = Literal["employee", "contractor"]
CURRENCY = re.compile(r"^[A-Z]{3}$")
MAX_REASON = 1000
MAX_SOURCE = 500
MIN_FACTOR = Decimal(1)
MAX_FACTOR = Decimal(10)


class RatesRefused(PeopleRefused):
    """A rate change cannot be made; ``code`` says why."""


class UnknownRate(Exception):
    pass


def _record(
    db: Session, by: Actor, action: str, resource: str, ident: object, **details: object
) -> None:
    audit.record(
        db,
        actor=by.actor,
        action=action,
        resource_type=resource,
        resource_id=str(ident),
        details=details,
    )


def _currency(value: str, field: str = "currency") -> str:
    code = value.strip().upper()
    if not CURRENCY.match(code):
        raise RatesRefused(field, "Give a three-letter ISO 4217 currency code", invalid=True)
    return code


def _text(value: str | None, field: str, limit: int, *, required: bool = False) -> str | None:
    cleaned = (value or "").strip()
    if required and not cleaned:
        raise RatesRefused(field, f"Give a {field}", invalid=True)
    if len(cleaned) > limit:
        raise RatesRefused(field, f"Keep the {field} to {limit} characters", invalid=True)
    return cleaned or None


# --- reporting currency ---------------------------------------------------------------------


def reporting_history(db: Session) -> Sequence[ReportingCurrency]:
    return db.scalars(select(ReportingCurrency).order_by(ReportingCurrency.id.desc())).all()


def reporting_currency(db: Session) -> str | None:
    """The currency costs are reported in; None until finance sets one."""
    return db.scalar(
        select(ReportingCurrency.currency).order_by(ReportingCurrency.id.desc()).limit(1)
    )


def set_reporting_currency(
    db: Session, currency: str, reason: str | None, by: Actor
) -> ReportingCurrency:
    code = _currency(currency)
    current = reporting_currency(db)
    if current == code:
        raise RatesRefused("unchanged", f"Costs are already reported in {code}")
    if locks.any_closed(db):
        raise RatesRefused(
            "periods_closed", "The reporting currency cannot change once a month is closed"
        )
    if current is not None:
        open_rates = db.scalar(
            select(ExchangeRate.id)
            .where(ExchangeRate.reporting_currency == current, ExchangeRate.ended_at.is_(None))
            .limit(1)
        )
        if open_rates is not None:
            raise RatesRefused(
                "exchange_rates_open",
                f"End the exchange rates to {current} before reporting in another currency",
            )
    row = ReportingCurrency(
        currency=code,
        reason=_text(reason, "reason", MAX_REASON),
        set_by=by.actor,
        set_by_user_id=by.user_id,
    )
    db.add(row)
    db.flush()
    _record(
        db, by, "reporting_currency.set", "reporting_currency", row.id, currency=code, was=current
    )
    return row


# --- exchange rates -------------------------------------------------------------------------


def exchange_rates(
    db: Session, currency: str | None = None, *, include_ended: bool = False
) -> Sequence[ExchangeRate]:
    query = select(ExchangeRate)
    if currency:
        query = query.where(ExchangeRate.currency == _currency(currency))
    if not include_ended:
        query = query.where(ExchangeRate.ended_at.is_(None))
    return db.scalars(
        query.order_by(
            ExchangeRate.currency, ExchangeRate.effective_from.desc(), ExchangeRate.id.desc()
        )
    ).all()


def add_exchange_rate(
    db: Session, currency: str, rate: Decimal, effective_from: date, source: str, by: Actor
) -> ExchangeRate:
    target = reporting_currency(db)
    if target is None:
        raise RatesRefused(
            "no_reporting_currency", "Set the reporting currency before adding exchange rates"
        )
    code = _currency(currency)
    if code == target:
        raise RatesRefused(
            "same_currency", f"{code} is the reporting currency; it needs no exchange rate"
        )
    if rate <= 0:
        raise RatesRefused("rate", "An exchange rate is more than zero", invalid=True)
    locks.check_open(db, effective_from, "An exchange rate")
    taken = db.scalar(
        select(ExchangeRate.id).where(
            ExchangeRate.currency == code,
            ExchangeRate.reporting_currency == target,
            ExchangeRate.effective_from == effective_from,
            ExchangeRate.ended_at.is_(None),
        )
    )
    if taken is not None:
        raise RatesRefused(
            "already_set",
            f"{code} already has a rate from {effective_from}; end it to replace it",
        )
    row = ExchangeRate(
        currency=code,
        reporting_currency=target,
        rate=rate,
        effective_from=effective_from,
        source=_text(source, "source", MAX_SOURCE, required=True),
        created_by=by.actor,
        created_by_user_id=by.user_id,
    )
    db.add(row)
    db.flush()
    _record(
        db,
        by,
        "exchange_rate.added",
        "exchange_rate",
        row.id,
        currency=code,
        reporting_currency=target,
        rate=str(rate),
        effective_from=effective_from.isoformat(),
    )
    return row


def end_exchange_rate(db: Session, rate_id: int, reason: str, by: Actor) -> ExchangeRate:
    row = db.get(ExchangeRate, rate_id, with_for_update=True)
    if row is None:
        raise UnknownRate
    if row.ended_at is not None:
        raise RatesRefused("already_ended", "This exchange rate has already been ended")
    row.end_reason = _text(reason, "reason", MAX_REASON, required=True)
    row.ended_by = by.actor
    row.ended_by_user_id = by.user_id
    row.ended_at = datetime.now(UTC)
    db.flush()
    _record(
        db,
        by,
        "exchange_rate.ended",
        "exchange_rate",
        row.id,
        currency=row.currency,
        effective_from=row.effective_from.isoformat(),
        reason=row.end_reason,
    )
    return row


@dataclass(frozen=True)
class Conversion:
    """How an amount in ``currency`` becomes the reporting currency on a day."""

    currency: str
    reporting_currency: str
    rate: Decimal
    exchange_rate_id: int | None


def conversion_on(db: Session, currency: str, day: date) -> Conversion | None:
    """The conversion in force on ``day``; None with no reporting currency or no rate."""
    target = reporting_currency(db)
    if target is None:
        return None
    if currency == target:
        return Conversion(currency, target, Decimal(1), None)
    row = db.scalars(
        select(ExchangeRate)
        .where(
            ExchangeRate.currency == currency,
            ExchangeRate.reporting_currency == target,
            ExchangeRate.effective_from <= day,
            ExchangeRate.ended_at.is_(None),
        )
        .order_by(ExchangeRate.effective_from.desc())
        .limit(1)
    ).first()
    if row is None:
        return None
    return Conversion(currency, target, row.rate, row.id)


# --- rates per person -----------------------------------------------------------------------


def rates(
    db: Session, person_id: int | None = None, *, include_ended: bool = False
) -> Sequence[LaborRate]:
    query = select(LaborRate)
    if person_id is not None:
        query = query.where(LaborRate.person_id == person_id)
    if not include_ended:
        query = query.where(LaborRate.ended_at.is_(None))
    return db.scalars(
        query.order_by(LaborRate.person_id, LaborRate.effective_from.desc(), LaborRate.id.desc())
    ).all()


def add_rate(
    db: Session,
    person_id: int,
    kind: RateKind,
    hourly_amount: Decimal,
    currency: str,
    loaded_factor: Decimal,
    effective_from: date,
    note: str | None,
    by: Actor,
) -> LaborRate:
    if db.get(Person, person_id) is None:
        raise RatesRefused("unknown_person", "No such person", invalid=True)
    if hourly_amount <= 0:
        raise RatesRefused("hourly_amount", "An hourly amount is more than zero", invalid=True)
    if not MIN_FACTOR <= loaded_factor <= MAX_FACTOR:
        raise RatesRefused(
            "loaded_factor",
            f"A loaded-cost factor is from {MIN_FACTOR} to {MAX_FACTOR}",
            invalid=True,
        )
    code = _currency(currency)
    locks.check_open(db, effective_from, "A rate")
    taken = db.scalar(
        select(LaborRate.id).where(
            LaborRate.person_id == person_id,
            LaborRate.effective_from == effective_from,
            LaborRate.ended_at.is_(None),
        )
    )
    if taken is not None:
        raise RatesRefused(
            "already_set", f"This person already has a rate from {effective_from}; end it first"
        )
    row = LaborRate(
        person_id=person_id,
        kind=kind,
        hourly_amount=hourly_amount,
        currency=code,
        loaded_factor=loaded_factor,
        effective_from=effective_from,
        note=_text(note, "note", MAX_REASON),
        created_by=by.actor,
        created_by_user_id=by.user_id,
    )
    db.add(row)
    db.flush()
    _record(
        db,
        by,
        "rate.added",
        "labor_rate",
        row.id,
        person_id=person_id,
        kind=kind,
        currency=code,
        effective_from=effective_from.isoformat(),
    )
    return row


def end_rate(db: Session, rate_id: int, reason: str, by: Actor) -> LaborRate:
    row = db.get(LaborRate, rate_id, with_for_update=True)
    if row is None:
        raise UnknownRate
    if row.ended_at is not None:
        raise RatesRefused("already_ended", "This rate has already been ended")
    row.end_reason = _text(reason, "reason", MAX_REASON, required=True)
    row.ended_by = by.actor
    row.ended_by_user_id = by.user_id
    row.ended_at = datetime.now(UTC)
    db.flush()
    _record(
        db,
        by,
        "rate.ended",
        "labor_rate",
        row.id,
        person_id=row.person_id,
        effective_from=row.effective_from.isoformat(),
        reason=row.end_reason,
    )
    return row


def rate_on(db: Session, person_id: int, day: date) -> LaborRate | None:
    """The person's rate in force on ``day``: the latest open one on or before it."""
    return db.scalars(
        select(LaborRate)
        .where(
            LaborRate.person_id == person_id,
            LaborRate.effective_from <= day,
            LaborRate.ended_at.is_(None),
        )
        .order_by(LaborRate.effective_from.desc())
        .limit(1)
    ).first()
