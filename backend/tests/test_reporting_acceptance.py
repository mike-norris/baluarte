"""Reporting acceptance (roadmap M19.6, docs/REPORTING.md#acceptance-m196).

The requirements' reporting workflow end to end: organization and fiscal dimensions set; time,
cost and plans reported by every dimension; every total drilling down to the lines it sums, each
recalculated from its rate, exchange rate and classification; the capitalization schedule and
department budgets agreeing with the reconciliation and closed months; CSV and .xlsx exports
holding the same figures with manifests that verify; DORA metrics only where their data exists,
never ranking an engineer; and a manager seeing aggregates only, with small totals withheld in
the report, its drill-down and its exports.
"""

import csv
import hashlib
import io
import json
import os
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session
from test_cost_classification import get, send
from test_dashboards import DASH, Seed, dashboard, metrics
from test_exceptions import client_as
from test_finance_reports import export, unzip
from test_manager_space import configure_gitlab
from test_people import HEADERS, post, user
from test_period_closing import close
from test_planning_structure import call
from test_reports import REPORTS, by, lines, report, setup

from baluarte.auth.roles import Role
from baluarte.db.models import AuditEvent

pytestmark = [pytest.mark.db, pytest.mark.usefixtures("project_time_recorded_before_m29_3")]

ORG = "/api/v1/organization"
CENT = Decimal("0.01")


@pytest.fixture(autouse=True)
def gitlab_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    configure_gitlab(monkeypatch, tmp_path)


def hours_of(result: Any) -> Decimal:
    return sum((Decimal(g["figures"]["measures"]["hours"]) for g in result["groups"]), Decimal(0))


def verified(files: dict[str, bytes]) -> dict[str, Any]:
    """The export's manifest, after checking every digest it and SHA256SUMS name."""
    manifest: dict[str, Any] = json.loads(files["manifest.json"])
    for entry in manifest["files"]:
        assert hashlib.sha256(files[entry["name"]]).hexdigest() == entry["sha256"]
    for line in files["SHA256SUMS"].decode().splitlines():
        digest, name = line.split("  ")
        assert hashlib.sha256(files[name]).hexdigest() == digest
    return manifest


def recalculated(line: dict[str, Any]) -> None:
    """A cost line's figure from its own rate, exchange rate and classification."""
    m = line["money"]
    amount = Decimal(line["hours"]) * Decimal(m["hourly_amount"]) * Decimal(m["loaded_factor"])
    assert amount.quantize(CENT) == Decimal(m["amount"]).quantize(CENT)
    rate = Decimal(m["exchange_rate"]) if m["exchange_rate"] is not None else Decimal(1)
    reporting = Decimal(m["amount"]) * rate
    assert reporting.quantize(CENT) == Decimal(m["reporting_amount"]).quantize(CENT)
    # Pending classifications are provisional: no CapEx or OpEx until approved.
    if m["capex"] is not None:
        assert m["capex_percent"] is not None
        capex = reporting * Decimal(m["capex_percent"]) / 100
        assert capex.quantize(CENT) == Decimal(m["capex"]).quantize(CENT)
        assert (Decimal(m["capex"]) + Decimal(m["opex"])).quantize(CENT) == reporting.quantize(CENT)


def test_reporting_workflow_end_to_end(migrated_engine: Engine) -> None:
    # The M16-M18 world: Dev (3.5 h), Ann (1 h) and Bob (1.5 h) in ENG, Cat (0.5 h, a
    # contractor) in OPS, all at 100 USD an hour, with time on acme/web, acme/ops and a meeting.
    s = setup(migrated_engine)
    boss, money, month, ids = s["boss"], s["money"], s["month"], s["ids"]
    start = str(month - timedelta(days=31))
    lead = client_as(migrated_engine, user(migrated_engine, "plan"), Role.MANAGER)

    # 1. Administrators set cost centers on people (departments came with the world); finance
    #    starts the fiscal year in February.
    centers = {}
    for code, name in (("CC-PLAT", "Platform"), ("CC-RUN", "Run")):
        made = boss.post(
            f"{ORG}/units",
            json={"kind": "cost_center", "code": code, "name": name},
            headers=HEADERS,
        )
        assert made.status_code == 201, made.text
        centers[code] = made.json()["id"]
    for person, code in (
        ("dev", "CC-PLAT"),
        ("ann", "CC-PLAT"),
        ("bob", "CC-RUN"),
        ("cat", "CC-RUN"),
    ):
        body = {"kind": "cost_center", "org_unit_id": centers[code], "effective_from": start}
        post(boss, f"/{ids[person]}/organization", body)
    year = month.year if month.month >= 2 else month.year - 1
    fiscal = {"start_month": 2, "effective_from": str(date(year, 2, 1)), "reason": "Audit year"}
    made = money.post(f"{ORG}/fiscal-calendar", json=fiscal, headers=HEADERS)
    assert made.status_code == 201, made.text
    period = boss.get(f"{ORG}/fiscal-calendar", params={"month": str(month)}).json()["period"]
    assert period["year_label"] != f"FY{month.year}" or month.month == 1

    # Plans: Dev and Ann form a team; acme/web counts towards the Checkout initiative.
    team = call(lead, "POST", "/teams", {"name": "Core"}, 201)
    for person in ("dev", "ann"):
        body = {"person_id": ids[person], "start_on": start}
        call(lead, "POST", f"/teams/{team['id']}/members", body, 201)
    portfolio = call(lead, "POST", "/items", {"level": "portfolio", "name": "Platform"}, 201)
    program = call(
        lead,
        "POST",
        "/items",
        {"level": "program", "name": "Payments", "parent_id": portfolio["id"]},
        201,
    )
    checkout = call(
        lead,
        "POST",
        "/items",
        {"level": "initiative", "name": "Checkout", "parent_id": program["id"]},
        201,
    )
    call(
        lead,
        "POST",
        f"/items/{checkout['id']}/links",
        {"reference": "acme/web", "effective_from": start},
        201,
    )

    # acme/web is capitalized, approved by a second finance user under a policy.
    books = client_as(migrated_engine, user(migrated_engine, "books"), Role.FINANCE)
    policy = send(money, "/policies", {"name": "P", "body": "ASC 350-40", "effective_from": start})
    web = send(
        s["lead"],
        "/classifications",
        {
            "reference": "acme/web",
            "treatment": "capex",
            "effective_from": start,
            "rationale": "Checkout build",
        },
    )
    send(
        books,
        f"/classifications/{web['id']}/approve",
        {"policy_version_id": policy["versions"][0]["id"]},
        200,
    )

    # 2. Time and cost by every dimension, in months and fiscal quarters.
    hours_total = report(money, "hours", month)["total"]["measures"]["hours"]
    cost_total = report(money, "cost", month)["total"]["measures"]
    assert Decimal(hours_total) == Decimal(cost_total["hours"]) == Decimal("6.5")
    shared = [
        "person",
        "team",
        "department",
        "cost_center",
        "project",
        "epic",
        "initiative",
        "program",
        "month",
        "fiscal_quarter",
        "fiscal_year",
    ]
    for key, own in (("hours", ["approval"]), ("cost", ["classification", "worker"])):
        for dimension in [*shared, *own]:
            result = report(money, key, month, dimension)
            summed = hours_of(result)
            # A person in two teams counts in both; every other dimension partitions the lines.
            assert summed >= Decimal("6.5") if dimension == "team" else summed == Decimal("6.5")
    assert by(report(money, "cost", month, "cost_center"), "hours") == {
        "CC-PLAT · Platform": "4.5000",
        "CC-RUN · Run": "2.0000",
    }
    assert by(report(money, "hours", month, "team"), "hours") == {
        "Core": "4.5000",
        "No team": "2.0000",
    }
    assert by(report(money, "cost", month, "initiative"), "hours") == {
        "Checkout": "4.5000",
        "Unassigned": "2.0000",
    }
    quarters = report(money, "cost", month, "fiscal_quarter")
    assert [g["keys"][0]["label"] for g in quarters["groups"]] == [period["quarter_label"]]
    assert by(report(money, "hours", month, "approval"), "hours") == {"Approved": "6.5000"}
    # Dev's 2 h, Ann's 1 h and Bob's 1.5 h on acme/web are CapEx at 100 USD an hour.
    assert (cost_total["capex"], cost_total["opex"]) == ("450.00", "0")

    # 3. Every total drills down to the lines it sums, each recalculated from its rate,
    #    exchange rate and classification.
    by_person = report(money, "cost", month, "person", "project")
    checked = 0
    for group in by_person["groups"]:
        found = lines(money, "cost", month, {k["dimension"]: k["key"] for k in group["keys"]})
        assert len(found["lines"]) == group["figures"]["lines"]
        assert sum(Decimal(x["hours"]) for x in found["lines"]) == Decimal(
            group["figures"]["measures"]["hours"]
        )
        spent = Decimal(group["figures"]["measures"]["actual"]) + Decimal(
            group["figures"]["measures"]["provisional"]
        )
        assert sum(Decimal(x["money"]["reporting_amount"]) for x in found["lines"]) == spent
        for line in found["lines"]:
            recalculated(line)
            checked += line["money"]["capex"] is not None
    assert checked == 3  # the acme/web lines, each with its CapEx recalculated
    everything = lines(money, "cost", month, {})
    assert len(everything["lines"]) == by_person["total"]["lines"]

    # 4. The capitalization schedule and department budgets agree with the reconciliation, and
    #    with the closed month once it is closed.
    rec = get(money, "/reconciliation", month=f"{month:%Y-%m}")
    schedule = report(money, "capitalization", month, "month")["total"]["measures"]
    spent = (
        Decimal(schedule["capex"]) + Decimal(schedule["opex"]) + Decimal(schedule["provisional"])
    )
    assert spent == Decimal(rec["totals"]["amount"])
    eng = s["units"]["ENG"]
    budget = {
        "org_unit_id": eng,
        "start_month": str(month),
        "end_month": str(month),
        "hours": "10",
        "amount": "1000",
    }
    assert money.post(f"{REPORTS}/budgets", json=budget, headers=HEADERS).status_code == 201
    window = {"since": str(month), "until": str(month)}
    eng_line = next(
        x
        for x in money.get(f"{REPORTS}/budgets", params=window).json()["lines"]
        if x["target_id"] == eng
    )
    departments = report(money, "cost", month, "department")
    eng_actual = Decimal(by(departments, "actual")["ENG · Eng"])
    eng_provisional = Decimal(by(departments, "provisional")["ENG · Eng"])
    assert (eng_actual, eng_provisional) == (Decimal(450), Decimal(150))
    assert Decimal(eng_line["actual"]) == eng_actual
    assert Decimal(eng_line["provisional"]) == eng_provisional
    assert Decimal(eng_line["remaining_amount"]) == Decimal(1000) - eng_actual - eng_provisional

    closer = user(migrated_engine, "closer")
    closed = close(migrated_engine, month, closer)
    after = report(money, "capitalization", month, "month")
    assert {c["source"] for c in after["coverage"]} == {"closed"}
    measures = after["total"]["measures"]
    frozen = (
        Decimal(measures["capex"]) + Decimal(measures["opex"]) + Decimal(measures["provisional"])
    )
    assert frozen == spent
    assert Decimal(measures["capex"]) == Decimal(closed.totals["capex"])
    assert Decimal(measures["provisional"]) == Decimal(closed.totals["provisional"])
    assert (
        get(money, "/reconciliation", month=f"{month:%Y-%m}")["totals"]["amount"]
        == rec["totals"]["amount"]
    )

    # 5. CSV and .xlsx exports hold the same figures, and their manifests verify.
    as_csv = export(money, "cost", month, month, "csv", "department")
    as_xlsx = export(money, "cost", month, month, "xlsx", "department")
    csv_manifest, xlsx_manifest = verified(as_csv), verified(as_xlsx)
    assert csv_manifest["total"] == xlsx_manifest["total"]
    summary = list(csv.DictReader(io.StringIO(as_csv["summary.csv"].decode())))
    assert Decimal(summary[-1]["hours"]) == Decimal("6.5")
    assert set(unzip(as_xlsx["report.xlsx"])) >= {"xl/workbook.xml"}

    # 6. DORA metrics where deployment data exists; unavailable, with the reason, where it does
    #    not; each drilling to its records; never by or ranking an engineer.
    seed = Seed(migrated_engine)
    t1 = datetime.combine(month + timedelta(days=7), time(10), UTC)
    sha = os.urandom(20).hex()
    seed.change(
        "merge_request",
        sha,
        t1,
        iid=1,
        review="pass",
        title="Checkout",
        created_at=(t1 - timedelta(hours=6)).isoformat(),
        pipeline={"status": "ok", "pipeline_status": "success"},
    )
    seed.change("deployment", sha, t1 + timedelta(hours=1), deployment=1, environment="production")
    since, until = month + timedelta(days=7), month + timedelta(days=13)
    delivery = dashboard(lead, "delivery", since, until, group_by="initiative")
    total = metrics(delivery["total"])
    assert total["deployment_frequency"]["available"] and total["lead_time"]["value"] == 7.0
    assert not total["time_to_restore"]["available"]
    assert "incident" in total["time_to_restore"]["reason"]
    assert [g["label"] for g in delivery["groups"]] == ["Checkout"]
    drilled = lead.get(
        f"{DASH}/delivery/items",
        params={"since": str(since), "until": str(until), "metric": "lead_time"},
    ).json()["items"]
    assert [i["kind"] for i in drilled] == ["change"]
    refused = lead.get(
        f"{DASH}/delivery", params={"since": str(since), "until": str(until), "group_by": "person"}
    )
    assert refused.status_code == 422

    # 7. A manager sees aggregates only: OPS (one person) is withheld, with ENG so it cannot be
    #    derived, in the report, its drill-down and its exports.
    seen = report(lead, "cost", month, "department")
    groups = {g["keys"][0]["label"]: g["figures"] for g in seen["groups"]}
    assert groups["OPS · Ops"]["withheld"] and groups["OPS · Ops"]["measures"]["opex"] is None
    assert groups["ENG · Eng"]["withheld"]
    assert report(lead, "cost", month, "person", expected=403)["detail"]["code"] == "forbidden"
    ops = lines(lead, "cost", month, {"department": f"department:{s['units']['OPS']}"})
    assert ops["lines"] and all(x["person"] is None and "money" not in x for x in ops["lines"])
    theirs = export(lead, "cost", month, month, "csv", "department")
    verified(theirs)
    rows = {r["department"]: r for r in csv.DictReader(io.StringIO(theirs["summary.csv"].decode()))}
    assert rows["OPS · Ops"]["provisional"] == "" and rows["OPS · Ops"]["withheld"] == "True"
    assert all(not r["person"] for r in csv.DictReader(io.StringIO(theirs["lines.csv"].decode())))
    budgets = lead.get(f"{REPORTS}/budgets", params=window).json()["lines"]
    assert all(x["actual"] is None for x in budgets if x["withheld"])

    with Session(migrated_engine) as db:
        actions = set(db.scalars(select(AuditEvent.action)).all())
    assert {
        "org_unit.created",
        "fiscal_calendar.set",
        "org_budget.set",
        "report.viewed",
        "report.lines_viewed",
        "report.exported",
    } <= actions


def test_every_report_and_dashboard_states_its_definitions(migrated_engine: Engine) -> None:
    """Help shows each report's and dashboard's definitions from these endpoints (M19.5)."""
    s = setup(migrated_engine)
    reports = {d["key"]: d for d in s["money"].get(REPORTS).json()}
    assert set(reports) == {"hours", "cost", "capitalization"}
    for definition in reports.values():
        assert definition["measures"] and all(m["formula"] for m in definition["measures"])
        assert definition["sources"] and definition["limitations"]
    reader: TestClient = client_as(migrated_engine, user(migrated_engine, "ana"), Role.ANALYST)
    dashboards = reader.get(DASH).json()
    assert {d["name"] for d in dashboards} == {"delivery", "security"}
    assert all(m["formula"] for d in dashboards for m in d["metrics"])
