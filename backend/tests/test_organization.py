"""Organization and fiscal dimensions (roadmap M19.1): departments and cost centers kept by
administrators and set on people from dates; a fiscal year starting in a configurable month,
grouping whole months; both locked inside closed months."""

from datetime import date
from typing import Any

import pytest
from sqlalchemy import Engine, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session
from test_cost_classification import send
from test_exceptions import client_as
from test_people import HEADERS, admin, post, user
from test_period_closing import close

from baluarte import organization
from baluarte.auth.roles import Role
from baluarte.db.models import AuditEvent, FiscalCalendar

pytestmark = pytest.mark.db

ORG = "/api/v1/organization"


def org(api: Any, method: str, path: str, body: Any = None, expected: int = 200) -> Any:
    response = api.request(method, f"{ORG}{path}", json=body, headers=HEADERS)
    assert response.status_code == expected, response.text
    return response.json()


def test_administrators_keep_units_and_set_them_on_people_from_dates(
    migrated_engine: Engine,
) -> None:
    api = admin(migrated_engine, user(migrated_engine, "boss"))
    eng = org(api, "POST", "/units", {"kind": "department", "code": "ENG", "name": "Eng"}, 201)
    ops = org(api, "POST", "/units", {"kind": "department", "code": "ops", "name": "Ops"}, 201)
    cc = org(api, "POST", "/units", {"kind": "cost_center", "code": "CC-100", "name": "R&D"}, 201)
    # Codes are unique per kind in any case, and may repeat across kinds.
    dup = org(api, "POST", "/units", {"kind": "department", "code": "eng", "name": "X"}, 409)
    assert dup["detail"]["code"] == "code_taken"
    org(api, "POST", "/units", {"kind": "cost_center", "code": "ENG", "name": "Eng"}, 201)
    bad = org(api, "POST", "/units", {"kind": "department", "code": "a b", "name": "X"}, 422)
    assert bad["detail"]["code"] == "code"
    org(api, "PATCH", f"/units/{eng['id']}", {"name": "Engineering"})

    person = post(api, "", {"display_name": "Dev"})
    pid = person["id"]
    assert person["department"] is None and person["organization"] == []
    body = {"kind": "department", "org_unit_id": eng["id"], "effective_from": "2026-01-01"}
    post(api, f"/{pid}/organization", body)
    body = {"kind": "cost_center", "org_unit_id": cc["id"], "effective_from": "2026-01-01"}
    post(api, f"/{pid}/organization", body)
    move = {
        "kind": "department",
        "org_unit_id": ops["id"],
        "effective_from": "2026-06-01",
        "reason": "Moved",
    }
    person = post(api, f"/{pid}/organization", move)
    assert person["department"]["code"] == "ops"
    assert person["cost_center"]["name"] == "R&D"
    assert [(r["kind"], r["unit"]["code"]) for r in person["organization"]] == [
        ("department", "ENG"),
        ("cost_center", "CC-100"),
        ("department", "ops"),
    ]
    # The same unit again, a unit of the other kind, or an unknown one is refused.
    assert post(api, f"/{pid}/organization", move, 409)["detail"]["code"] == "unchanged"
    wrong = {"kind": "department", "org_unit_id": cc["id"], "effective_from": "2026-07-01"}
    assert post(api, f"/{pid}/organization", wrong, 422)["detail"]["code"] == "unit"

    # Past months keep the organization people had then.
    with Session(migrated_engine) as db:
        march = organization.units_on(db, [pid], date(2026, 3, 1))[pid]
        july = organization.units_on(db, [pid], date(2026, 7, 1))[pid]
        before = organization.units_on(db, [pid], date(2025, 12, 31))[pid]
    assert march == {"department": eng["id"], "cost_center": cc["id"]}
    assert july == {"department": ops["id"], "cost_center": cc["id"]}
    assert before == {"department": None, "cost_center": None}

    # A unit someone is in today cannot be archived; once nobody is, it can, and is then fixed.
    assert org(api, "POST", f"/units/{ops['id']}/archive", {}, 409)["detail"]["code"] == "in_use"
    leave = {"kind": "department", "org_unit_id": None, "effective_from": "2026-08-01"}
    person = post(api, f"/{pid}/organization", leave)
    archived = org(api, "POST", f"/units/{ops['id']}/archive", {})
    assert archived["archived_at"] is not None
    assert org(api, "GET", "/units?kind=department")["items"][0]["code"] == "ENG"
    assert len(org(api, "GET", "/units?state=all")["items"]) == 4
    back = {"kind": "department", "org_unit_id": ops["id"], "effective_from": "2026-09-01"}
    assert post(api, f"/{pid}/organization", back, 409)["detail"]["code"] == "archived"
    assert org(api, "PATCH", f"/units/{ops['id']}", {"name": "Y"}, 409)["detail"]["code"] == (
        "archived"
    )
    # History still names the archived unit.
    assert person["organization"][2]["unit"]["archived"] is False
    assert person["department"] is None

    with Session(migrated_engine) as db:
        actions = set(db.scalars(select(AuditEvent.action)).all())
    assert {
        "org_unit.created",
        "org_unit.renamed",
        "org_unit.archived",
        "person.department_set",
        "person.cost_center_set",
    } <= actions


def test_units_and_assignments_cannot_be_rewritten_or_deleted(migrated_engine: Engine) -> None:
    api = admin(migrated_engine, user(migrated_engine, "boss"))
    eng = org(api, "POST", "/units", {"kind": "department", "code": "ENG", "name": "Eng"}, 201)
    pid = post(api, "", {"display_name": "Dev"})["id"]
    body = {"kind": "department", "org_unit_id": eng["id"], "effective_from": "2026-01-01"}
    post(api, f"/{pid}/organization", body)
    for statement in (
        "UPDATE org_unit SET code = 'X'",
        "DELETE FROM org_unit",
        "UPDATE person_org_unit SET effective_from = '2025-01-01'",
        "DELETE FROM person_org_unit",
    ):
        with Session(migrated_engine) as db, pytest.raises(DBAPIError):
            db.execute(text(statement))
            db.flush()


def test_only_administrators_keep_units_and_anyone_signed_in_reads_them(
    migrated_engine: Engine,
) -> None:
    analyst = client_as(migrated_engine, user(migrated_engine, "analyst"), Role.ANALYST)
    unit = {"kind": "department", "code": "ENG", "name": "Eng"}
    assert analyst.post(f"{ORG}/units", json=unit, headers=HEADERS).status_code == 403
    assert analyst.get(f"{ORG}/units").status_code == 200
    money = client_as(migrated_engine, user(migrated_engine, "money"), Role.FINANCE)
    assert money.post(f"{ORG}/units", json=unit, headers=HEADERS).status_code == 403


def test_a_closed_month_keeps_its_organization(migrated_engine: Engine) -> None:
    boss = user(migrated_engine, "boss")
    api = admin(migrated_engine, boss)
    money = client_as(migrated_engine, user(migrated_engine, "money"), Role.FINANCE)
    send(money, "/currency", {"currency": "USD"})
    close(migrated_engine, date(2026, 1, 1), boss)
    eng = org(api, "POST", "/units", {"kind": "department", "code": "ENG", "name": "Eng"}, 201)
    pid = post(api, "", {"display_name": "Dev"})["id"]
    body = {"kind": "department", "org_unit_id": eng["id"], "effective_from": "2026-01-15"}
    refused = post(api, f"/{pid}/organization", body, 409)
    assert refused["detail"]["code"] == "closed_period"
    body["effective_from"] = "2026-02-01"
    post(api, f"/{pid}/organization", body)


def period(history: list[FiscalCalendar], month: date) -> tuple[str, str, date, date]:
    found = organization.fiscal_period(history, month)
    return found.year_label, found.quarter_label, found.year_start, found.year_end


def test_fiscal_periods_group_whole_months() -> None:
    # January by default: the calendar year.
    assert period([], date(2026, 5, 17)) == (
        "FY2026",
        "FY2026 Q2",
        date(2026, 1, 1),
        date(2026, 12, 1),
    )
    july = [FiscalCalendar(start_month=7, effective_from=date(2025, 7, 1))]
    # From July: named by the calendar year the fiscal year ends in.
    assert period(july, date(2026, 5, 1)) == (
        "FY2026",
        "FY2026 Q4",
        date(2025, 7, 1),
        date(2026, 6, 1),
    )
    assert period(july, date(2026, 7, 1)) == (
        "FY2027",
        "FY2027 Q1",
        date(2026, 7, 1),
        date(2027, 6, 1),
    )
    # Before the change, the January year is cut short at the change.
    cut = organization.fiscal_period(july, date(2025, 3, 1))
    assert (cut.year_label, cut.year_end, cut.short) == ("FY2025", date(2025, 6, 1), True)
    assert (cut.quarter, organization.fiscal_period(july, date(2025, 6, 1)).quarter) == (1, 2)


def test_finance_sets_the_fiscal_year_start(migrated_engine: Engine) -> None:
    boss = user(migrated_engine, "boss")
    money = client_as(migrated_engine, user(migrated_engine, "money"), Role.FINANCE)
    analyst = client_as(migrated_engine, user(migrated_engine, "analyst"), Role.ANALYST)
    current = org(analyst, "GET", "/fiscal-calendar?month=2026-05-01")
    assert (current["start_month"], current["period"]["year_label"]) == (1, "FY2026")

    change = {"start_month": 7, "effective_from": "2026-07-01", "reason": "Audit year"}
    assert analyst.post(f"{ORG}/fiscal-calendar", json=change, headers=HEADERS).status_code == 403
    boss_api = admin(migrated_engine, boss)
    assert boss_api.post(f"{ORG}/fiscal-calendar", json=change, headers=HEADERS).status_code == 403
    misaligned = {"start_month": 7, "effective_from": "2026-08-01"}
    refused = org(money, "POST", "/fiscal-calendar", misaligned, 422)
    assert refused["detail"]["code"] == "effective_from"
    made = org(money, "POST", "/fiscal-calendar", change, 201)
    assert (made["start_month"], made["period"]["quarter_label"]) == (7, "FY2027 Q1")
    assert org(analyst, "GET", "/fiscal-calendar?month=2026-03-01")["period"]["short"] is True
    # Changes go forward only, and differ from the start in force.
    earlier = {"start_month": 4, "effective_from": "2026-04-01"}
    assert org(money, "POST", "/fiscal-calendar", earlier, 409)["detail"]["code"] == "order"
    same = {"start_month": 7, "effective_from": "2027-07-01"}
    assert org(money, "POST", "/fiscal-calendar", same, 409)["detail"]["code"] == "unchanged"

    # A fiscal year cannot start inside a closed month.
    send(money, "/currency", {"currency": "USD"})
    close(migrated_engine, date(2026, 1, 1), boss)
    for month in range(2, 11):
        close(migrated_engine, date(2026, month, 1), boss)
    late = {"start_month": 10, "effective_from": "2026-10-01"}
    assert org(money, "POST", "/fiscal-calendar", late, 409)["detail"]["code"] == "closed_period"
    with Session(migrated_engine) as db, pytest.raises(DBAPIError):
        db.execute(text("UPDATE fiscal_calendar SET start_month = 1"))
        db.flush()
    with Session(migrated_engine) as db:
        actions = set(db.scalars(select(AuditEvent.action)).all())
    assert "fiscal_calendar.set" in actions
