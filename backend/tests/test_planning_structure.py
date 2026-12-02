"""Planning structure (roadmap M18.1): portfolios, programs, initiatives and milestones at fixed
levels, products on initiatives, changes kept field by field, never deleted."""

from datetime import date
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session
from test_exceptions import client_as
from test_people import HEADERS, user

from baluarte.auth.roles import Role
from baluarte.db.models import AuditEvent

pytestmark = pytest.mark.db
BASE = "/api/v1/portfolio"


def call(api: TestClient, method: str, path: str, body: Any = None, expected: int = 200) -> Any:
    response = api.request(method, f"{BASE}{path}", json=body, headers=HEADERS)
    assert response.status_code == expected, response.text
    return response.json()


def test_managers_plan_at_fixed_levels_and_every_change_is_kept(migrated_engine: Engine) -> None:
    lead_id = user(migrated_engine, "lead")
    lead = client_as(migrated_engine, lead_id, Role.MANAGER)
    analyst = client_as(migrated_engine, user(migrated_engine, "ana"), Role.ANALYST)
    auditor = client_as(migrated_engine, user(migrated_engine, "audi"), Role.AUDITOR)
    finance = client_as(migrated_engine, user(migrated_engine, "money"), Role.FINANCE)

    # Reading is for every role but auditor; changing is for administrators and managers.
    assert auditor.get(f"{BASE}/items").status_code == 403
    assert finance.get(f"{BASE}/items").status_code == 200
    body = {"level": "portfolio", "name": "Platform"}
    assert analyst.post(f"{BASE}/items", json=body, headers=HEADERS).status_code == 403
    assert finance.post(f"{BASE}/items", json=body, headers=HEADERS).status_code == 403

    portfolio = call(lead, "POST", "/items", {**body, "owner_user_id": lead_id}, 201)
    assert portfolio["owner"]["user_id"] == lead_id
    program = call(
        lead,
        "POST",
        "/items",
        {"level": "program", "name": "Payments", "parent_id": portfolio["id"]},
        201,
    )
    initiative = call(
        lead,
        "POST",
        "/items",
        {
            "level": "initiative",
            "name": "Checkout rewrite",
            "parent_id": program["id"],
            "priority": "high",
            "start_on": "2026-12-01",
            "target_on": "2027-03-31",
        },
        201,
    )
    milestone = call(
        lead,
        "POST",
        "/items",
        {
            "level": "milestone",
            "name": "Beta",
            "parent_id": initiative["id"],
            "target_on": "2027-02-01",
        },
        201,
    )

    # Fixed levels: each item's parent is the level above.
    for wrong in (
        {"level": "portfolio", "name": "X", "parent_id": portfolio["id"]},
        {"level": "program", "name": "X"},
        {"level": "initiative", "name": "X", "parent_id": portfolio["id"]},
        {"level": "milestone", "name": "X", "parent_id": program["id"]},
    ):
        assert call(lead, "POST", "/items", wrong, 422)["detail"]["code"] == "parent"
    dates = {"level": "portfolio", "name": "X", "start_on": "2027-01-02", "target_on": "2027-01-01"}
    assert call(lead, "POST", "/items", dates, 422)["detail"]["code"] == "dates"

    # Changes are kept field by field; a target date that moves is seen to move.
    moved = call(
        lead,
        "PATCH",
        f"/items/{initiative['id']}",
        {"target_on": "2027-04-30", "state": "active", "reason": "Vendor delay"},
    )
    assert (moved["target_on"], moved["state"]) == ("2027-04-30", "active")
    assert [(c["field"], c["before"], c["after"], c["reason"]) for c in moved["history"]] == [
        ("state", "proposed", "active", "Vendor delay"),
        ("target_on", "2027-03-31", "2027-04-30", "Vendor delay"),
    ]
    assert moved["history"][0]["changed_by"]["user_id"] == lead_id
    assert [c["name"] for c in moved["children"]] == ["Beta"]
    same = {"target_on": "2027-04-30"}
    assert (
        call(lead, "PATCH", f"/items/{initiative['id']}", same, 409)["detail"]["code"]
        == "unchanged"
    )
    cleared = call(lead, "PATCH", f"/items/{milestone['id']}", {"target_on": None})
    assert cleared["target_on"] is None
    assert (
        call(lead, "PATCH", f"/items/{milestone['id']}", {"name": None}, 422)["detail"]["code"]
        == "name"
    )
    early = {"start_on": "2027-05-01"}
    assert (
        call(lead, "PATCH", f"/items/{initiative['id']}", early, 422)["detail"]["code"] == "dates"
    )
    # Moving keeps the level: an initiative moves only to another program.
    other = call(
        lead,
        "POST",
        "/items",
        {"level": "program", "name": "Risk", "parent_id": portfolio["id"]},
        201,
    )
    call(lead, "PATCH", f"/items/{initiative['id']}", {"parent_id": other["id"]})
    stray = {"parent_id": portfolio["id"]}
    assert (
        call(lead, "PATCH", f"/items/{initiative['id']}", stray, 422)["detail"]["code"] == "parent"
    )

    # Products label initiatives only, and changes to them are kept too.
    web = call(lead, "POST", "/products", {"name": "Web store"}, 201)
    app = call(lead, "POST", "/products", {"name": "Mobile app"}, 201)
    assert call(lead, "POST", "/products", {"name": "web store"}, 409)["detail"]["code"] == "taken"
    labeled = call(
        lead, "PUT", f"/items/{initiative['id']}/products", {"product_ids": [web["id"], app["id"]]}
    )
    assert [p["name"] for p in labeled["products"]] == ["Mobile app", "Web store"]
    assert labeled["history"][-1]["field"] == "products"
    assert (
        call(lead, "PUT", f"/items/{program['id']}/products", {"product_ids": [web["id"]]}, 422)[
            "detail"
        ]["code"]
        == "level"
    )
    call(lead, "POST", f"/products/{app['id']}/archive")
    assert [p["name"] for p in call(analyst, "GET", "/products")] == ["Web store"]
    call(lead, "PUT", f"/items/{initiative['id']}/products", {"product_ids": [web["id"]]})
    again = {"product_ids": [web["id"], app["id"]]}
    assert (
        call(lead, "PUT", f"/items/{initiative['id']}/products", again, 409)["detail"]["code"]
        == "archived"
    )

    listed = call(analyst, "GET", "/items")
    assert {i["level"] for i in listed} == {"portfolio", "program", "initiative", "milestone"}
    call(lead, "PATCH", f"/items/{milestone['id']}", {"state": "cancelled"})
    open_only = call(analyst, "GET", "/items?include_closed=false")
    assert milestone["id"] not in {i["id"] for i in open_only}
    assert lead.get(f"{BASE}/items/999999").status_code == 404

    # Never deleted, never re-leveled, and history never rewritten.
    with Session(migrated_engine) as db:
        for statement in (
            "DELETE FROM plan_item WHERE id = :id",
            "UPDATE plan_item SET level = 'program' WHERE id = :id",
            "UPDATE plan_item_change SET reason = 'x' WHERE item_id = :id",
            "DELETE FROM plan_item_change WHERE item_id = :id",
        ):
            with pytest.raises(DBAPIError):
                db.execute(text(statement), {"id": initiative["id"]})
            db.rollback()
        actions = set(
            db.scalars(
                select(AuditEvent.action).where(
                    AuditEvent.resource_type.in_(("plan_item", "product"))
                )
            ).all()
        )
    assert actions == {
        "plan_item.created",
        "plan_item.changed",
        "product.created",
        "product.archived",
    }
    assert date.fromisoformat(moved["start_on"]) == date(2026, 12, 1)
