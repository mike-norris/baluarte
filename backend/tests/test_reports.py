"""The report engine (roadmap M19.2): hours and cost by any dimension, each figure with its
definition and coverage, drilling down to the lines it sums; people and pay under the reader's
access, with small groups' money withheld below finance."""

from datetime import timedelta
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select, text
from sqlalchemy.orm import Session
from test_cost_classification import get, send, world
from test_exceptions import client_as
from test_people import HEADERS, admin, post, user
from test_plan_costs import worker

from baluarte.auth.roles import Role
from baluarte.db.models import AuditEvent

pytestmark = [pytest.mark.db, pytest.mark.usefixtures("project_time_recorded_before_m29_3")]

REPORTS = "/api/v1/reports"


def report(
    api: TestClient,
    key: str,
    month: Any,
    *group_by: str,
    expected: int = 200,
    until: Any = None,
    **f: str,
) -> Any:
    params: dict[str, Any] = {
        "since": str(month),
        "until": str(until or month),
        "group_by": list(group_by),
        "filter": [f"{k}:{v}" for k, v in f.items()],
    }
    response = api.get(f"{REPORTS}/{key}", params=params)
    assert response.status_code == expected, response.text
    return response.json()


def lines(api: TestClient, key: str, month: Any, filters: dict[str, str]) -> Any:
    params = {
        "since": str(month),
        "until": str(month),
        "filter": [f"{k}:{v}" for k, v in filters.items()],
    }
    response = api.get(f"{REPORTS}/{key}/lines", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def setup(engine: Engine) -> dict[str, Any]:
    w = world(engine)
    boss, monday = w["boss"], w["monday"]
    month = monday.replace(day=1)
    approver_id = user(engine, "approver")
    approver = (approver_id, client_as(engine, approver_id, Role.MANAGER))
    ann = worker(engine, boss, approver, "ann", monday, [(60, "acme/web#3")])
    bob = worker(engine, boss, approver, "bob", monday, [(90, "acme/web")])
    cat = worker(engine, boss, approver, "cat", monday, [(30, "acme/ops")])
    with Session(engine) as db:
        dev = int(db.scalar(text("SELECT id FROM person WHERE display_name = 'Dev'")))
    money = client_as(engine, user(engine, "money"), Role.FINANCE)
    send(money, "/currency", {"currency": "USD"})
    start = str(month - timedelta(days=31))
    for person in get(money, "/people")["people"]:
        rate = {
            "person_id": person["person_id"],
            "kind": "contractor" if person["person_id"] == cat else "employee",
            "hourly_amount": "100",
            "currency": "USD",
            "loaded_factor": "1",
            "effective_from": start,
        }
        send(money, "/rates", rate)
    units = {}
    for code in ("ENG", "OPS"):
        response = boss.post(
            "/api/v1/organization/units",
            json={"kind": "department", "code": code, "name": code.title()},
            headers=HEADERS,
        )
        units[code] = response.json()["id"]
    for person, code in ((dev, "ENG"), (ann, "ENG"), (bob, "ENG"), (cat, "OPS")):
        body = {"kind": "department", "org_unit_id": units[code], "effective_from": start}
        post(boss, f"/{person}/organization", body)
    return {
        **w,
        "month": month,
        "money": money,
        "approver": approver[1],
        "ids": {"dev": dev, "ann": ann, "bob": bob, "cat": cat},
        "units": units,
    }


def by(result: Any, measure: str) -> dict[str, Any]:
    return {
        " / ".join(k["label"] for k in g["keys"]): g["figures"]["measures"][measure]
        for g in result["groups"]
    }


def test_finance_reports_cost_by_any_dimension_and_it_agrees_with_the_reconciliation(
    migrated_engine: Engine,
) -> None:
    s = setup(migrated_engine)
    money, month = s["money"], s["month"]
    result = report(money, "cost", month, "department")
    assert result["definition"]["key"] == "cost"
    assert any("frozen" in source for source in result["definition"]["sources"])
    assert {m["key"]: m["formula"] for m in result["definition"]["measures"]}["capex"]
    [coverage] = result["coverage"]
    assert (coverage["source"], coverage["lines"]) == ("calculated", 6)
    # Dev 3.5 h, Ann 1 h, Bob 1.5 h in ENG; Cat 0.5 h in OPS; all pending, so provisional.
    assert by(result, "provisional") == {"ENG · Eng": "600.00", "OPS · Ops": "50.00"}
    rec = get(money, "/reconciliation", month=f"{month:%Y-%m}")
    total = result["total"]["measures"]
    assert Decimal(total["provisional"]) + Decimal(total["actual"]) == Decimal(
        rec["totals"]["amount"]
    )
    assert Decimal(total["hours"]) == Decimal(rec["totals"]["hours"])

    # Two dimensions, including the worker kind and fiscal periods.
    two = report(money, "cost", month, "worker", "fiscal_year")
    assert {tuple(k["label"] for k in g["keys"]) for g in two["groups"]} == {
        ("Contractor", f"FY{month.year}"),
        ("Employee", f"FY{month.year}"),
    }
    # Every figure drills down to the lines it sums, with how each was priced.
    eng = next(g for g in result["groups"] if g["keys"][0]["label"] == "ENG · Eng")
    found = lines(money, "cost", month, {k["dimension"]: k["key"] for k in eng["keys"]})
    assert len(found["lines"]) == eng["figures"]["lines"] == 5
    assert sum(Decimal(x["money"]["reporting_amount"]) for x in found["lines"]) == Decimal("600")
    assert {x["person"] for x in found["lines"]} == {"Dev", "Ann", "Bob"}
    assert all(x["detail"]["department"] == "ENG · Eng" for x in found["lines"])
    by_person = report(money, "cost", month, "person")
    assert by(by_person, "hours")["Cat"] == "0.5000"


def test_managers_see_cost_aggregates_with_small_groups_withheld(migrated_engine: Engine) -> None:
    s = setup(migrated_engine)
    month = s["month"]
    lead = client_as(migrated_engine, user(migrated_engine, "plan"), Role.MANAGER)
    result = report(lead, "cost", month, "department")
    groups = {g["keys"][0]["label"]: g["figures"] for g in result["groups"]}
    # OPS is Cat alone: withheld. ENG (three people) would then reveal Cat as the total less
    # ENG, so it is withheld too; the total (four people) is shown.
    assert (
        groups["OPS · Ops"]["withheld"] and groups["OPS · Ops"]["measures"]["provisional"] is None
    )
    assert groups["ENG · Eng"]["withheld"]
    assert groups["ENG · Eng"]["measures"]["hours"] == "6.0000"
    assert result["total"]["measures"]["provisional"] == "650.00"
    # No person, by group, filter or drill-down; drill-downs carry work and hours only.
    assert report(lead, "cost", month, "person", expected=403)["detail"]["code"] == "forbidden"
    found = lines(lead, "cost", month, {"department": f"department:{s['units']['ENG']}"})
    assert found["lines"] and all(x["person"] is None and "money" not in x for x in found["lines"])
    assert all(x["line_key"] is None for x in found["lines"])
    analyst = client_as(migrated_engine, user(migrated_engine, "analyst"), Role.ANALYST)
    report(analyst, "cost", month, expected=403)
    assert [d["key"] for d in analyst.get(REPORTS).json()] == ["hours"]


def test_hours_by_person_name_only_the_people_one_approves(migrated_engine: Engine) -> None:
    s = setup(migrated_engine)
    month = s["month"]
    # Approver approves Ann, Bob and Cat; Dev is approved by someone else.
    result = report(s["approver"], "hours", month, "person")
    assert by(result, "hours") == {
        "Ann": "1.0000",
        "Bob": "1.5000",
        "Cat": "0.5000",
        "Other people": "3.5000",
    }
    other = lines(s["approver"], "hours", month, {"person": "others"})
    assert other["lines"] and all(x["person"] is None for x in other["lines"])
    assert report(s["boss"], "hours", month, "person")["total"]["measures"]["hours"] == "6.5000"
    # Summaries never name a person: time:read alone cannot group by person.
    analyst = client_as(migrated_engine, user(migrated_engine, "analyst"), Role.ANALYST)
    assert report(analyst, "hours", month, "person", expected=403)["detail"]["code"] == "forbidden"
    summary = report(analyst, "hours", month, "approval", "project")
    assert {tuple(k["label"] for k in g["keys"]) for g in summary["groups"]} >= {
        ("Approved", "acme/web"),
        ("Approved", "No project"),
    }
    assert summary["coverage"][0]["source"] == "timesheets"


def test_bad_requests_are_refused_and_views_are_audited(migrated_engine: Engine) -> None:
    api = admin(migrated_engine, user(migrated_engine, "boss"))
    month = "2026-11-01"
    assert report(api, "hours", month, "a", "b", "c", expected=422)["detail"]["code"] == "group_by"
    assert report(api, "hours", month, "colour", expected=422)["detail"]["code"] == "dimension"
    assert report(api, "hours", month, "month", "month", expected=422)
    response = api.get(f"{REPORTS}/hours", params={"since": month, "until": month, "filter": "x"})
    assert response.status_code == 422
    response = api.get(f"{REPORTS}/hours", params={"since": "2026-11-01", "until": "2023-01-01"})
    assert response.status_code == 422
    assert api.get(f"{REPORTS}/nope", params={"since": month, "until": month}).status_code == 404
    # Admins are not finance: cost as aggregates only, never by person.
    assert report(api, "cost", month, "person", expected=403)["detail"]["code"] == "forbidden"
    empty = report(api, "hours", month, "department")
    assert empty["groups"] == [] and empty["total"]["measures"]["hours"] == "0"
    with Session(migrated_engine) as db:
        actions = set(db.scalars(select(AuditEvent.action)).all())
    assert "report.viewed" in actions


def _fact(person: int, dept: str, project: str, amount: str) -> Any:
    from datetime import date

    from baluarte.reports.facts import Fact

    return Fact(
        line_key=f"{person}:{dept}:{project}",
        timesheet_line_id=person,
        timesheet_id=person,
        person_id=person,
        work_date=date(2026, 11, 2),
        hours=Decimal(1),
        measures={"hours": Decimal(1), "actual": Decimal(amount), "lines": Decimal(1)},
        values={"department": [(dept, dept)], "project": [(project, project)]},
    )


def test_withheld_siblings_always_cover_three_people() -> None:
    from baluarte.reports import engine
    from baluarte.reports.definitions import COST

    facts = [
        # ENG: five people on web, one on ops.
        *(_fact(p, "ENG", "web", "100") for p in range(1, 6)),
        _fact(6, "ENG", "ops", "70"),
        # OPS: three people on ops.
        *(_fact(p, "OPS", "ops", "50") for p in range(7, 10)),
    ]
    access = engine.Access(finance=False, people=False)
    result = engine.run(COST, facts, ["department", "project"], {}, access)
    shown = {tuple(v[0] for _, v in g.keys): not g.cell.withheld for g in result.groups}
    # ENG/ops (one person) is withheld, and so is ENG/web, else ENG less ENG/web reveals it.
    assert shown == {("ENG", "ops"): False, ("ENG", "web"): False, ("OPS", "ops"): True}
    one = engine.run(COST, facts, ["department"], {}, access)
    assert all(not g.cell.withheld for g in one.groups)
    assert not one.total.withheld
    everything = engine.run(COST, facts, ["department", "project"], {}, engine.Access(True, True))
    assert not any(g.cell.withheld for g in everything.groups)
