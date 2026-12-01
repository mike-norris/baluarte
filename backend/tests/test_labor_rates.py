"""Rates for labor cost (roadmap M17.1): the finance role, the reporting currency, exchange rates
and rates per person, with pay hidden from administrators and kept as history."""

from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session
from test_exceptions import client_as
from test_people import HEADERS, PEOPLE, admin, post, user

from baluarte.auth.roles import ROLE_PERMISSIONS, Permission, Role, permissions_for
from baluarte.db.models import AuditEvent
from baluarte.finance import rates

pytestmark = pytest.mark.db

FIN = "/api/v1/finance"


def finance(engine: Engine, user_id: int) -> TestClient:
    return client_as(engine, user_id, Role.FINANCE)


def send(api: TestClient, path: str, body: dict[str, Any], expected: int = 201) -> Any:
    response = api.post(f"{FIN}{path}", json=body, headers=HEADERS)
    assert response.status_code == expected, response.text
    return response.json()


def test_pay_is_finance_only() -> None:
    assert Permission.RATES_READ not in ROLE_PERMISSIONS[Role.ADMIN]
    assert Permission.RATES_MANAGE not in ROLE_PERMISSIONS[Role.ADMIN]
    for role in (Role.ANALYST, Role.AUDITOR, Role.MANAGER):
        assert not {Permission.RATES_READ, Permission.RATES_MANAGE} & ROLE_PERMISSIONS[role]
    assert {Permission.RATES_READ, Permission.RATES_MANAGE} <= ROLE_PERMISSIONS[Role.FINANCE]
    # An administrator who is also in a finance group sees pay.
    assert Permission.RATES_READ in permissions_for([Role.ADMIN, Role.FINANCE])


def test_finance_keeps_currency_exchange_rates_and_rates(migrated_engine: Engine) -> None:
    boss = user(migrated_engine, "boss")
    money = user(migrated_engine, "money")
    people_api = admin(migrated_engine, boss)
    ana = post(people_api, "", {"display_name": "Ana", "time_zone": "UTC"})["id"]
    ben = post(people_api, "", {"display_name": "Ben", "time_zone": "UTC"})["id"]
    api = finance(migrated_engine, money)

    # Administrators never see pay; finance cannot manage people.
    assert people_api.get(f"{FIN}/rates").status_code == 403
    assert people_api.get(f"{FIN}/people").status_code == 403
    assert api.get(PEOPLE).status_code == 403

    # No reporting currency yet: exchange rates wait for it.
    assert api.get(f"{FIN}/currency").json() == {"currency": None, "history": []}
    refused = send(
        api,
        "/exchange-rates",
        {"currency": "EUR", "rate": "1.08", "effective_from": "2026-01-01", "source": "ECB"},
        409,
    )
    assert refused["detail"]["code"] == "no_reporting_currency"
    assert send(api, "/currency", {"currency": "usd"})["currency"] == "USD"
    assert send(api, "/currency", {"currency": "USD"}, 409)["detail"]["code"] == "unchanged"
    assert send(api, "/currency", {"currency": "US1"}, 422)["detail"]["code"] == "currency"

    eur = send(
        api,
        "/exchange-rates",
        {"currency": "eur", "rate": "1.0800", "effective_from": "2026-01-01", "source": "ECB"},
    )
    assert eur["reporting_currency"] == "USD"
    assert Decimal(eur["rate"]) == Decimal("1.08")
    assert (
        send(
            api,
            "/exchange-rates",
            {"currency": "USD", "rate": "1", "effective_from": "2026-01-01", "source": "x"},
            409,
        )["detail"]["code"]
        == "same_currency"
    )
    assert (
        send(
            api,
            "/exchange-rates",
            {"currency": "EUR", "rate": "1.1", "effective_from": "2026-01-01", "source": "x"},
            409,
        )["detail"]["code"]
        == "already_set"
    )
    send(
        api,
        "/exchange-rates",
        {"currency": "EUR", "rate": "1.1", "effective_from": "2026-07-01", "source": "ECB"},
    )
    # The reporting currency stays while exchange rates to it are open.
    assert send(api, "/currency", {"currency": "EUR"}, 409)["detail"]["code"] == (
        "exchange_rates_open"
    )

    # Rates per person, effective-dated; a later one supersedes from its date.
    first = send(
        api,
        "/rates",
        {
            "person_id": ana,
            "kind": "employee",
            "hourly_amount": "50",
            "currency": "USD",
            "loaded_factor": "1.3",
            "effective_from": "2026-01-01",
        },
    )
    assert Decimal(first["loaded_hourly"]) == Decimal("65")
    send(
        api,
        "/rates",
        {
            "person_id": ana,
            "kind": "employee",
            "hourly_amount": "55",
            "currency": "USD",
            "effective_from": "2026-07-01",
            "note": "Annual review",
        },
    )
    contractor = send(
        api,
        "/rates",
        {
            "person_id": ben,
            "kind": "contractor",
            "hourly_amount": "80",
            "currency": "EUR",
            "effective_from": "2026-03-01",
        },
    )
    assert (
        send(
            api,
            "/rates",
            {
                "person_id": ana,
                "kind": "employee",
                "hourly_amount": "1",
                "currency": "USD",
                "effective_from": "2026-07-01",
            },
            409,
        )["detail"]["code"]
        == "already_set"
    )
    bad = {"person_id": ana, "kind": "employee", "hourly_amount": "1", "currency": "USD"}
    send(api, "/rates", {**bad, "effective_from": "2026-01-02", "loaded_factor": "0.5"}, 422)
    send(api, "/rates", {**bad, "effective_from": "2026-01-02", "hourly_amount": "0"}, 422)
    assert (
        send(api, "/rates", {**bad, "person_id": 999999, "effective_from": "2026-01-02"}, 422)[
            "detail"
        ]["code"]
        == "unknown_person"
    )

    with Session(migrated_engine) as db:
        assert Decimal(rates.rate_on(db, ana, date(2026, 6, 30)).hourly_amount) == 50  # type: ignore[union-attr]
        assert Decimal(rates.rate_on(db, ana, date(2026, 7, 1)).hourly_amount) == 55  # type: ignore[union-attr]
        assert rates.rate_on(db, ben, date(2026, 2, 28)) is None
        assert rates.conversion_on(db, "EUR", date(2025, 12, 31)) is None
        assert rates.conversion_on(db, "EUR", date(2026, 3, 1)).rate == Decimal("1.08")  # type: ignore[union-attr]
        assert rates.conversion_on(db, "EUR", date(2026, 8, 1)).rate == Decimal("1.1")  # type: ignore[union-attr]
        assert rates.conversion_on(db, "USD", date(2020, 1, 1)).rate == 1  # type: ignore[union-attr]

    # Who has a rate on a day, and whose rate cannot be converted.
    early = api.get(f"{FIN}/people", params={"on": "2026-02-01"}).json()
    assert early["reporting_currency"] == "USD"
    assert early["missing_rates"] == 1
    by_name = {p["display_name"]: p for p in early["people"]}
    assert by_name["Ben"]["rate"] is None
    assert Decimal(by_name["Ana"]["rate"]["hourly_amount"]) == 50
    later = api.get(f"{FIN}/people", params={"on": "2026-08-01"}).json()
    assert later["missing_rates"] == 0
    assert later["missing_conversions"] == 0

    # Ending a rate entered in error; the earlier one applies again.
    ended = send(api, f"/rates/{contractor['id']}/end", {"reason": "Wrong currency"}, 200)
    assert ended["end_reason"] == "Wrong currency"
    assert send(api, f"/rates/{contractor['id']}/end", {"reason": "again"}, 409)["detail"][
        "code"
    ] == ("already_ended")
    assert api.post(
        f"{FIN}/rates/999999/end", json={"reason": "x"}, headers=HEADERS
    ).status_code == (404)
    assert [r["person"] for r in api.get(f"{FIN}/rates").json()] == ["Ana", "Ana"]
    assert len(api.get(f"{FIN}/rates", params={"include_ended": "true"}).json()) == 3
    assert len(api.get(f"{FIN}/rates", params={"person_id": ben}).json()) == 0

    # Audited, without amounts for pay.
    with Session(migrated_engine) as db:
        events = db.scalars(
            select(AuditEvent).where(AuditEvent.resource_type == "labor_rate")
        ).all()
        assert {e.action for e in events} == {"rate.added", "rate.ended"}
        for event in events:
            assert "hourly_amount" not in event.details
            assert "50" not in str(event.details)
        assert db.scalar(select(AuditEvent.id).where(AuditEvent.action == "reporting_currency.set"))


def test_rates_are_never_rewritten_or_deleted(migrated_engine: Engine) -> None:
    boss = user(migrated_engine, "boss")
    ana = post(admin(migrated_engine, boss), "", {"display_name": "Ana", "time_zone": "UTC"})["id"]
    api = finance(migrated_engine, user(migrated_engine, "money"))
    send(api, "/currency", {"currency": "USD"})
    send(
        api,
        "/rates",
        {
            "person_id": ana,
            "kind": "employee",
            "hourly_amount": "50",
            "currency": "USD",
            "effective_from": "2026-01-01",
        },
    )
    for statement in (
        "UPDATE labor_rate SET hourly_amount = 1",
        "DELETE FROM labor_rate",
        "UPDATE reporting_currency SET currency = 'EUR'",
        "DELETE FROM reporting_currency",
    ):
        with migrated_engine.connect() as connection, pytest.raises(DBAPIError):
            connection.execute(text(statement))


def test_finance_is_deployment_wide_and_needs_the_role(migrated_engine: Engine) -> None:
    for role in (Role.ADMIN, Role.ANALYST, Role.AUDITOR, Role.MANAGER):
        api = client_as(migrated_engine, user(migrated_engine, f"u-{role.value}"), role)
        assert api.get(f"{FIN}/currency").status_code == 403
        assert (
            api.post(f"{FIN}/currency", json={"currency": "USD"}, headers=HEADERS).status_code
            == 403
        )
