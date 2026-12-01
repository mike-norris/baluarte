"""Rates for labor cost (roadmap M17.1, docs/LABOR_COST.md#finance-role-and-rates-m171).

Finance keeps the reporting currency, exchange rates and each person's rate. Pay is read only
with ``rates:read`` and changed only with ``rates:manage``, held by the ``finance`` role and never
by administrators as such (ADR-0020). Deployment-wide, so only from the default workspace.
"""

from collections.abc import Sequence
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from baluarte.api.v1.controls import Person as Actor
from baluarte.api.v1.people import _by, _refused, actors
from baluarte.auth.dependencies import Principal, database, require_deployment
from baluarte.auth.roles import Permission
from baluarte.db.models import ExchangeRate, LaborRate, Person
from baluarte.finance import rates
from baluarte.people import PeopleRefused

router = APIRouter(prefix="/finance", tags=["finance"])

Reader = Annotated[Principal, Depends(require_deployment(Permission.RATES_READ))]
Manager = Annotated[Principal, Depends(require_deployment(Permission.RATES_MANAGE))]
Db = Annotated[Session, Depends(database)]
RateId = Annotated[int, Path(gt=0)]
Currency = Annotated[str, Field(min_length=3, max_length=3)]


class CurrencyRow(BaseModel):
    id: int
    currency: str
    reason: str | None
    set_by: Actor
    set_at: datetime


class CurrencyOut(BaseModel):
    """Null until finance sets one; costs cannot be priced without it."""

    currency: str | None
    history: list[CurrencyRow]


class CurrencyIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    currency: Currency
    reason: str | None = Field(default=None, max_length=1000)


class ExchangeRateOut(BaseModel):
    id: int
    currency: str
    reporting_currency: str
    # One unit of ``currency`` in ``reporting_currency``.
    rate: Decimal
    effective_from: date
    source: str
    created_by: Actor
    created_at: datetime
    ended_by: Actor | None
    ended_at: datetime | None
    end_reason: str | None


class ExchangeRateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    currency: Currency
    rate: Decimal = Field(gt=0, max_digits=20, decimal_places=10)
    effective_from: date
    source: str = Field(min_length=1, max_length=500)


class EndIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=1, max_length=1000)


class RateOut(BaseModel):
    id: int
    person_id: int
    person: str
    kind: rates.RateKind
    hourly_amount: Decimal
    currency: str
    loaded_factor: Decimal
    # hourly_amount times loaded_factor, unrounded.
    loaded_hourly: Decimal
    effective_from: date
    note: str | None
    created_by: Actor
    created_at: datetime
    ended_by: Actor | None
    ended_at: datetime | None
    end_reason: str | None


class RateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    person_id: int = Field(gt=0)
    kind: rates.RateKind
    hourly_amount: Decimal = Field(gt=0, max_digits=14, decimal_places=4)
    currency: Currency
    loaded_factor: Decimal = Field(default=Decimal(1), ge=1, le=10, max_digits=6, decimal_places=4)
    effective_from: date
    note: str | None = Field(default=None, max_length=1000)


class PersonRate(BaseModel):
    """A person and the rate in force on ``on``, or null: flagged as missing."""

    person_id: int
    display_name: str
    active: bool
    rate: RateOut | None
    # The rate's currency has no exchange rate to the reporting currency on ``on``.
    conversion_missing: bool


class PeopleOut(BaseModel):
    on: date
    reporting_currency: str | None
    people: list[PersonRate]
    missing_rates: int
    missing_conversions: int


def _not_found(what: str) -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, f"No such {what}")


def _currency_out(db: Session) -> CurrencyOut:
    history = rates.reporting_history(db)
    named = actors(db, [(r.set_by, r.set_by_user_id) for r in history])
    return CurrencyOut(
        currency=history[0].currency if history else None,
        history=[
            CurrencyRow(
                id=r.id,
                currency=r.currency,
                reason=r.reason,
                set_by=named[(r.set_by, r.set_by_user_id)],
                set_at=r.set_at,
            )
            for r in history
        ],
    )


def _ended_pairs(
    rows: Sequence[ExchangeRate | LaborRate],
) -> list[tuple[str | None, int | None]]:
    pairs: list[tuple[str | None, int | None]] = []
    for r in rows:
        pairs.append((r.created_by, r.created_by_user_id))
        pairs.append((r.ended_by, r.ended_by_user_id))
    return pairs


def _exchange_out(row: ExchangeRate, named: dict[tuple[str, int | None], Actor]) -> ExchangeRateOut:
    return ExchangeRateOut(
        id=row.id,
        currency=row.currency,
        reporting_currency=row.reporting_currency,
        rate=row.rate,
        effective_from=row.effective_from,
        source=row.source,
        created_by=named[(row.created_by, row.created_by_user_id)],
        created_at=row.created_at,
        ended_by=named[(row.ended_by, row.ended_by_user_id)] if row.ended_by else None,
        ended_at=row.ended_at,
        end_reason=row.end_reason,
    )


def _rate_out(row: LaborRate, person: str, named: dict[tuple[str, int | None], Actor]) -> RateOut:
    return RateOut(
        id=row.id,
        person_id=row.person_id,
        person=person,
        kind=row.kind,  # type: ignore[arg-type]
        hourly_amount=row.hourly_amount,
        currency=row.currency,
        loaded_factor=row.loaded_factor,
        loaded_hourly=row.hourly_amount * row.loaded_factor,
        effective_from=row.effective_from,
        note=row.note,
        created_by=named[(row.created_by, row.created_by_user_id)],
        created_at=row.created_at,
        ended_by=named[(row.ended_by, row.ended_by_user_id)] if row.ended_by else None,
        ended_at=row.ended_at,
        end_reason=row.end_reason,
    )


def _names(db: Session, ids: set[int]) -> dict[int, str]:
    if not ids:
        return {}
    return dict(db.execute(select(Person.id, Person.display_name).where(Person.id.in_(ids))).all())


def _rates_out(db: Session, rows: Sequence[LaborRate]) -> list[RateOut]:
    names = _names(db, {r.person_id for r in rows})
    named = actors(db, _ended_pairs(rows))
    return [_rate_out(r, names.get(r.person_id, ""), named) for r in rows]


# --- reporting currency ---------------------------------------------------------------------


@router.get("/currency", response_model=CurrencyOut, summary="The reporting currency")
def get_currency(principal: Reader, db: Db) -> CurrencyOut:
    return _currency_out(db)


@router.post(
    "/currency",
    response_model=CurrencyOut,
    status_code=status.HTTP_201_CREATED,
    summary="Set the reporting currency",
)
def set_currency(body: CurrencyIn, principal: Manager, db: Db) -> CurrencyOut:
    try:
        rates.set_reporting_currency(db, body.currency, body.reason, _by(principal))
    except PeopleRefused as error:
        db.rollback()
        raise _refused(error) from error
    db.commit()
    return _currency_out(db)


# --- exchange rates -------------------------------------------------------------------------


@router.get("/exchange-rates", response_model=list[ExchangeRateOut], summary="Exchange rates")
def list_exchange_rates(
    principal: Reader,
    db: Db,
    currency: Annotated[str | None, Query(min_length=3, max_length=3)] = None,
    include_ended: bool = False,
) -> list[ExchangeRateOut]:
    try:
        rows = rates.exchange_rates(db, currency, include_ended=include_ended)
    except PeopleRefused as error:
        raise _refused(error) from error
    named = actors(db, _ended_pairs(rows))
    return [_exchange_out(r, named) for r in rows]


@router.post(
    "/exchange-rates",
    response_model=ExchangeRateOut,
    status_code=status.HTTP_201_CREATED,
    summary="Add an exchange rate from a date",
)
def add_exchange_rate(body: ExchangeRateIn, principal: Manager, db: Db) -> ExchangeRateOut:
    try:
        row = rates.add_exchange_rate(
            db, body.currency, body.rate, body.effective_from, body.source, _by(principal)
        )
    except PeopleRefused as error:
        db.rollback()
        raise _refused(error) from error
    db.commit()
    return _exchange_out(row, actors(db, _ended_pairs([row])))


@router.post(
    "/exchange-rates/{rate_id}/end",
    response_model=ExchangeRateOut,
    summary="End an exchange rate entered in error",
)
def end_exchange_rate(rate_id: RateId, body: EndIn, principal: Manager, db: Db) -> ExchangeRateOut:
    try:
        row = rates.end_exchange_rate(db, rate_id, body.reason, _by(principal))
    except rates.UnknownRate as error:
        raise _not_found("exchange rate") from error
    except PeopleRefused as error:
        db.rollback()
        raise _refused(error) from error
    db.commit()
    return _exchange_out(row, actors(db, _ended_pairs([row])))


# --- rates per person -----------------------------------------------------------------------


@router.get("/rates", response_model=list[RateOut], summary="Rates per person, newest first")
def list_rates(
    principal: Reader,
    db: Db,
    person_id: Annotated[int | None, Query(gt=0)] = None,
    include_ended: bool = False,
) -> list[RateOut]:
    return _rates_out(db, rates.rates(db, person_id, include_ended=include_ended))


@router.post(
    "/rates",
    response_model=RateOut,
    status_code=status.HTTP_201_CREATED,
    summary="Add a person's rate from a date",
)
def add_rate(body: RateIn, principal: Manager, db: Db) -> RateOut:
    try:
        row = rates.add_rate(
            db,
            body.person_id,
            body.kind,
            body.hourly_amount,
            body.currency,
            body.loaded_factor,
            body.effective_from,
            body.note,
            _by(principal),
        )
    except PeopleRefused as error:
        db.rollback()
        raise _refused(error) from error
    db.commit()
    return _rates_out(db, [row])[0]


@router.post("/rates/{rate_id}/end", response_model=RateOut, summary="End a rate entered in error")
def end_rate(rate_id: RateId, body: EndIn, principal: Manager, db: Db) -> RateOut:
    try:
        row = rates.end_rate(db, rate_id, body.reason, _by(principal))
    except rates.UnknownRate as error:
        raise _not_found("rate") from error
    except PeopleRefused as error:
        db.rollback()
        raise _refused(error) from error
    db.commit()
    return _rates_out(db, [row])[0]


@router.get(
    "/people",
    response_model=PeopleOut,
    summary="Everyone with the rate in force on a day, and who has none",
)
def people_rates(
    principal: Reader, db: Db, on: Annotated[date | None, Query()] = None
) -> PeopleOut:
    day = on or date.today()
    people = db.scalars(select(Person).order_by(Person.display_name, Person.id)).all()
    current = {p.id: rates.rate_on(db, p.id, day) for p in people}
    found = [r for r in current.values() if r is not None]
    named = actors(db, _ended_pairs(found))
    target = rates.reporting_currency(db)
    rows: list[PersonRate] = []
    for p in people:
        rate = current[p.id]
        missing_conversion = rate is not None and (
            target is None or rates.conversion_on(db, rate.currency, day) is None
        )
        rows.append(
            PersonRate(
                person_id=p.id,
                display_name=p.display_name,
                active=p.active,
                rate=_rate_out(rate, p.display_name, named) if rate else None,
                conversion_missing=missing_conversion,
            )
        )
    active = [r for r in rows if r.active]
    return PeopleOut(
        on=day,
        reporting_currency=target,
        people=rows,
        missing_rates=sum(1 for r in active if r.rate is None),
        missing_conversions=sum(1 for r in active if r.conversion_missing),
    )
