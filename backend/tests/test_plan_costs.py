"""Time, budgets and cost per initiative (roadmap M18.5): time placed by links, cost as the
reconciliation reads it, estimates kept apart, versioned budgets set by finance, and money from
fewer than three people withheld from everyone but finance."""

from datetime import timedelta
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session
from test_cost_classification import get, send, world
from test_exceptions import client_as
from test_people import post, user
from test_planning_structure import call
from test_timesheets import SHEETS, TIME
from test_timesheets import send as raw

from baluarte.auth.roles import Role
from baluarte.db.models import AuditEvent

pytestmark = [pytest.mark.db, pytest.mark.usefixtures("project_time_recorded_before_m29_3")]


def worker(
    engine: Engine,
    boss: TestClient,
    approver: tuple[int, TestClient],
    name: str,
    monday: Any,
    entries: list[tuple[int, str]],
) -> int:
    """A person with an approved week of development time on the references given."""
    user_id = user(engine, name)
    pid = post(boss, "", {"display_name": name.title(), "time_zone": "UTC", "user_id": user_id})[
        "id"
    ]
    post(boss, f"/{pid}/approvers", {"user_id": approver[0], "role": "primary"})
    post(boss, f"/{pid}/sources", {"source": "baluarte", "effective_from": str(monday)})
    api = client_as(engine, user_id, Role.ANALYST)
    for minutes, reference in entries:
        body = {
            "work_date": str(monday),
            "minutes": minutes,
            "category": "development",
            "reference": reference,
        }
        raw(api, "POST", f"{TIME}/records", body, 201)
    sheet = raw(api, "POST", f"{SHEETS}/submit", {"on": str(monday)}, 200)["current"]
    raw(approver[1], "POST", f"{SHEETS}/{sheet['id']}/approve", {}, 200)
    return int(pid)


def amount(value: Any) -> Decimal | None:
    return None if value is None else Decimal(value)


def test_initiative_time_cost_budgets_and_withheld_totals(migrated_engine: Engine) -> None:
    # The world: Dev with 120 min on acme/web#3, 60 on acme/ops and 30 in a meeting.
    w = world(migrated_engine)
    boss, monday = w["boss"], w["monday"]
    approver_id = user(migrated_engine, "approver")
    approver = (approver_id, client_as(migrated_engine, approver_id, Role.MANAGER))
    worker(migrated_engine, boss, approver, "ann", monday, [(60, "acme/web#3")])
    worker(migrated_engine, boss, approver, "bob", monday, [(60, "acme/web")])
    money = client_as(migrated_engine, user(migrated_engine, "money"), Role.FINANCE)
    lead = client_as(migrated_engine, user(migrated_engine, "plan"), Role.MANAGER)
    reader = client_as(migrated_engine, user(migrated_engine, "ana"), Role.ANALYST)
    start = str(monday - timedelta(days=30))

    # Everyone paid 100 USD an hour.
    send(money, "/currency", {"currency": "USD"})
    for person in get(money, "/people")["people"]:
        body = {
            "person_id": person["person_id"],
            "kind": "employee",
            "hourly_amount": "100",
            "currency": "USD",
            "loaded_factor": "1",
            "effective_from": start,
        }
        send(money, "/rates", body)

    def make(level: str, name: str, parent: int | None = None) -> Any:
        return call(
            lead, "POST", "/items", {"level": level, "name": name, "parent_id": parent}, 201
        )

    platform = make("portfolio", "Platform")
    payments = make("program", "Payments", platform["id"])
    checkout = make("initiative", "Checkout", payments["id"])
    ops = make("initiative", "Ops", payments["id"])
    for item, reference in ((checkout, "acme/web"), (ops, "acme/ops")):
        call(
            lead,
            "POST",
            f"/items/{item['id']}/links",
            {"reference": reference, "effective_from": start},
            201,
        )
    month = str(monday.replace(day=1))
    window = f"/costs?since={monday}&until={monday}"

    # Access: finance and managers; budgets are finance's.
    assert reader.get(f"/api/v1/portfolio{window}").status_code == 403
    budget = {"start_month": month, "end_month": month, "hours": "10", "amount": "2000"}
    assert (
        lead.post(f"/api/v1/portfolio/items/{checkout['id']}/budgets", json=budget).status_code
        == 403
    )
    first = call(money, "POST", f"/items/{checkout['id']}/budgets", budget, 201)
    assert (first["version"], first["currency"], Decimal(first["amount"])) == (
        1,
        "USD",
        Decimal("2000.00"),
    )
    again = call(money, "POST", f"/items/{checkout['id']}/budgets", budget, 422)
    assert again["detail"]["code"] == "reason"
    second = call(
        money,
        "POST",
        f"/items/{checkout['id']}/budgets",
        {**budget, "amount": "2500", "reason": "Scope"},
        201,
    )
    assert second["version"] == 2
    overlap = {
        "start_month": month,
        "end_month": str((monday + timedelta(days=40)).replace(day=1)),
        "hours": "1",
    }
    assert (
        call(money, "POST", f"/items/{checkout['id']}/budgets", overlap, 409)["detail"]["code"]
        == "overlap"
    )
    assert (
        call(money, "POST", f"/items/{payments['id']}/budgets", budget, 422)["detail"]["code"]
        == "level"
    )
    assert [b["version"] for b in call(lead, "GET", f"/items/{checkout['id']}/budgets")] == [1, 2]

    # Finance sees every figure and the lines behind it.
    found = call(money, "GET", window)
    rows = {r["name"]: r for r in found["rows"]}
    web = rows["Checkout"]["total"]
    assert (Decimal(web["hours"]), web["people"]) == (Decimal("4.00"), 3)
    assert amount(web["provisional"]) == Decimal("400.00")
    assert len(web["line_keys"]) == 3
    assert amount(rows["Ops"]["total"]["provisional"]) == Decimal("100.00")
    assert Decimal(found["unassigned"]["total"]["hours"]) == Decimal("0.50")
    # Every line is placed once: initiatives and unassigned add up to the total.
    total = found["total"]["total"]
    assert Decimal(total["hours"]) == Decimal("5.50")
    assert amount(total["provisional"]) == Decimal("550.00")
    assert amount(rows["Payments"]["total"]["provisional"]) == Decimal("500.00")
    [checked] = found["budgets"]
    assert checked["budget"]["version"] == 2
    assert Decimal(checked["remaining_hours"]) == Decimal("6.00")
    assert Decimal(checked["remaining_amount"]) == Decimal("2100.00")

    # A manager sees aggregates: three people's Checkout, never Ops (one person), and neither
    # anything from which Ops could be worked out (Payments, Platform less Checkout).
    seen = call(lead, "GET", window)
    rows = {r["name"]: r for r in seen["rows"]}
    shown = rows["Checkout"]["total"]
    assert amount(shown["provisional"]) == Decimal("400.00") and shown["withheld"] is False
    assert shown["people"] is None and shown["line_keys"] == []
    for name in ("Ops", "Payments", "Platform"):
        cell = rows[name]["total"]
        assert cell["withheld"] is True and cell["provisional"] is None, name
        assert cell["hours"] is not None
    # Unassigned is one person; the total less Checkout would show Ops and the meeting: Dev alone.
    assert seen["unassigned"]["total"]["withheld"] is True
    assert seen["total"]["total"]["withheld"] is True
    # A month equals the whole range here, so it is withheld or shown alike.
    assert rows["Ops"]["months"][0]["withheld"] is True
    assert rows["Checkout"]["months"][0]["withheld"] is False
    assert amount(seen["budgets"][0]["remaining_amount"]) == Decimal("2100.00")

    # Estimates: an allocation priced at the rates in force, kept apart from actuals.
    with Session(migrated_engine) as db:
        dev = db.scalar(text("SELECT id FROM person WHERE display_name = 'Dev'"))
    schedule = raw(
        boss,
        "POST",
        "/api/v1/calendars/schedules",
        {"name": "Full", "minutes": [480, 480, 480, 480, 480, 0, 0]},
        201,
    )
    post(boss, f"/{dev}/schedules", {"schedule_id": schedule["id"], "effective_from": month})
    allocation = {"month": month, "person_id": dev, "percent": 50}
    call(lead, "POST", f"/items/{checkout['id']}/allocations", allocation, 201)
    planned = {r["name"]: r for r in call(money, "GET", window)["rows"]}["Checkout"]["total"]
    hours = Decimal(planned["planned_hours"])
    assert hours > 0
    assert amount(planned["estimated"]) == hours * 100
    assert amount(planned["provisional"]) == Decimal("400.00")
    managed = {r["name"]: r for r in call(lead, "GET", window)["rows"]}["Checkout"]["total"]
    assert Decimal(managed["planned_hours"]) == hours
    assert managed["estimate_withheld"] is True and managed["estimated"] is None
    assert amount(managed["provisional"]) == Decimal("400.00")

    # Viewing aggregates is audited; budget versions are never rewritten.
    with Session(migrated_engine) as db:
        viewed = db.scalars(
            select(AuditEvent.details).where(AuditEvent.action == "portfolio.costs_viewed")
        ).all()
        assert {d["finance"] for d in viewed} == {True, False}
        assert db.scalar(
            select(AuditEvent.id).where(AuditEvent.action == "plan_budget.set").limit(1)
        )
        for statement in ("UPDATE plan_budget SET hours = 1", "DELETE FROM plan_budget"):
            with pytest.raises(DBAPIError):
                db.execute(text(statement))
            db.rollback()
    assert (
        call(lead, "GET", "/costs?since=2020-01-01&until=2026-01-01", None, 422)["detail"]["code"]
        == "range"
    )
