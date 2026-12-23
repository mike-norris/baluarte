"""Portfolio planning acceptance (roadmap M18.6, docs/PORTFOLIO.md#acceptance-m186).

The requirements' portfolio workflow end to end: a cross-team initiative linked to GitLab and
GitHub work, with a dependency, a risk and an assumption; two teams allocated to it; developers
on both teams recording approved time on the linked work; finance budgeting it; a manager
reviewing delivery, time and budget versus actual as aggregates without seeing anyone's pay; and
the figures agreeing with the M17 reconciliation and tracing back to links and cost lines.
"""

from datetime import timedelta
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import Engine, select, text
from sqlalchemy.orm import Session
from test_cost_classification import get, send, world
from test_exceptions import client_as
from test_people import post, user
from test_plan_costs import worker
from test_planning_structure import call
from test_timesheets import send as raw

from baluarte.auth.roles import Role
from baluarte.db.models import AuditEvent, GitLabInstance, GitLabProject
from baluarte.workspaces import default_workspace_id

pytestmark = [pytest.mark.db, pytest.mark.usefixtures("project_time_recorded_before_m29_3")]


def github_repository(engine: Engine) -> None:
    """A GitHub connection with octo/api in the inventory (read-only, as M13 collects it)."""
    with Session(engine) as db:
        github = GitLabInstance(
            provider="github",
            base_url="https://api.github.com",
            workspace_id=default_workspace_id(db),
        )
        db.add(github)
        db.flush()
        db.add(
            GitLabProject(
                instance_id=github.id,
                gitlab_id=500,
                namespace_gitlab_id=50,
                path_with_namespace="octo/api",
                name="api",
            )
        )
        db.commit()


def test_portfolio_workflow_end_to_end(migrated_engine: Engine) -> None:
    # The world: Dev's approved week (120 min on acme/web#3, 60 on acme/ops, 30 in a meeting).
    w = world(migrated_engine)
    boss, monday = w["boss"], w["monday"]
    month = monday.replace(day=1)
    github_repository(migrated_engine)
    approver_id = user(migrated_engine, "approver")
    approver = (approver_id, client_as(migrated_engine, approver_id, Role.MANAGER))
    lead = client_as(migrated_engine, user(migrated_engine, "plan"), Role.MANAGER)
    money = client_as(migrated_engine, user(migrated_engine, "money"), Role.FINANCE)

    def make(level: str, name: str, parent: int | None = None, **extra: Any) -> Any:
        body = {"level": level, "name": name, "parent_id": parent, **extra}
        return call(lead, "POST", "/items", body, 201)

    # 1. A portfolio, a program and a cross-team initiative with a milestone, linked to GitLab
    #    and GitHub work.
    platform = make("portfolio", "Platform")
    payments = make("program", "Payments", platform["id"])
    checkout = make("initiative", "Checkout", payments["id"], state="active")
    ledger = make("initiative", "Ledger", payments["id"], target_on=str(monday))
    ops = make("initiative", "Ops", payments["id"])
    beta = make("milestone", "Beta", checkout["id"], target_on=str(monday + timedelta(days=60)))
    start = str(month - timedelta(days=31))

    def link(item: Any, reference: str) -> Any:
        body = {"reference": reference, "effective_from": start}
        return call(lead, "POST", f"/items/{item['id']}/links", body, 201)

    web, api = link(checkout, "acme/web"), link(checkout, "octo/api")
    link(ops, "acme/ops")
    link(beta, "acme/web#3")
    with Session(migrated_engine) as db:
        providers = dict(
            db.execute(
                text(
                    "SELECT l.id, i.provider FROM plan_link l "
                    "JOIN gitlab_instance i ON i.id = l.instance_id"
                )
            ).all()
        )
    assert (providers[web["id"]], providers[api["id"]]) == ("gitlab", "github")

    # 2. It depends on another initiative; a risk and an assumption are recorded.
    dependency = {"depends_on_id": ledger["id"], "kind": "blocks"}
    call(lead, "POST", f"/items/{checkout['id']}/dependencies", dependency, 201)
    risk = {"title": "PSP migration", "likelihood": "medium", "impact": "high"}
    call(lead, "POST", f"/items/{checkout['id']}/risks", risk, 201)
    assumption = {"statement": "The API stays stable", "check_by": str(monday)}
    call(lead, "POST", f"/items/{checkout['id']}/assumptions", assumption, 201)
    call(lead, "POST", f"/items/{checkout['id']}/status", {"status": "at_risk", "note": "PSP"}, 201)

    # 4. Developers on both teams record time on the linked work; engineering approves it.
    ann = worker(migrated_engine, boss, approver, "ann", monday, [(60, "acme/web#3")])
    bob = worker(migrated_engine, boss, approver, "bob", monday, [(90, "octo/api#7")])
    cat = worker(migrated_engine, boss, approver, "cat", monday, [(30, "octo/api")])
    with Session(migrated_engine) as db:
        dev = int(db.scalar(text("SELECT id FROM person WHERE display_name = 'Dev'")))

    # 3. Two teams are allocated to it; capacity and over-allocation are shown.
    schedule = raw(
        boss,
        "POST",
        "/api/v1/calendars/schedules",
        {"name": "Full", "minutes": [480, 480, 480, 480, 480, 0, 0]},
        201,
    )
    for person in (dev, ann, bob, cat):
        body = {"schedule_id": schedule["id"], "effective_from": str(month)}
        post(boss, f"/{person}/schedules", body)
    teams = {}
    for name, members in (("Web", (dev, ann)), ("API", (bob, cat))):
        team = call(lead, "POST", "/teams", {"name": name}, 201)
        for person in members:
            body = {"person_id": person, "start_on": str(month)}
            call(lead, "POST", f"/teams/{team['id']}/members", body, 201)
        teams[name] = team["id"]
    for name, percent in (("Web", 60), ("API", 50)):
        body = {"month": str(month), "team_id": teams[name], "percent": percent}
        call(lead, "POST", f"/items/{checkout['id']}/allocations", body, 201)
    body = {"month": str(month), "person_id": dev, "percent": 50}
    call(lead, "POST", f"/items/{ledger['id']}/allocations", body, 201)
    plan = call(lead, "GET", f"/capacity?month={month}")
    people = {p["person_id"]: p for p in plan["people"]}
    assert all(people[p]["capacity_minutes"] > 0 for p in (dev, ann, bob, cat))
    assert people[dev]["over_allocated"] is True
    assert people[ann]["over_allocated"] is False
    assert {t["name"]: t["members"] for t in plan["teams"]} == {"Web": 2, "API": 2}

    # 5. Finance sets the budget and costs are calculated (M17): everyone at 100 USD an hour.
    send(money, "/currency", {"currency": "USD"})
    for person in get(money, "/people")["people"]:
        rate = {
            "person_id": person["person_id"],
            "kind": "employee",
            "hourly_amount": "100",
            "currency": "USD",
            "loaded_factor": "1",
            "effective_from": start,
        }
        send(money, "/rates", rate)
    budget = {"start_month": str(month), "end_month": str(month), "hours": "8", "amount": "1000"}
    call(money, "POST", f"/items/{checkout['id']}/budgets", budget, 201)

    # 6. The manager reviews delivery status, approved time and budget versus actual as
    #    aggregates, without seeing anyone's pay; a total from too few people is withheld.
    standing = call(lead, "GET", f"/items/{checkout['id']}/standing")
    assert standing["statuses"][0]["status"] == "at_risk"
    assert standing["dependencies"][0]["depends_on_name"] == "Ledger"
    assert standing["dependencies"][0]["late"] is True
    assert standing["open_risks"] == 1
    assert [m["name"] for m in standing["milestones"]] == ["Beta"]
    assert "issues_open" in standing["delivery"]

    window = f"/costs?since={month}&until={month}"
    seen = call(lead, "GET", window)
    rows = {r["name"]: r for r in seen["rows"]}
    shown = rows["Checkout"]["total"]
    # Dev 2 h + Ann 1 h on acme/web, Bob 1.5 h + Cat 0.5 h on octo/api: four people.
    assert Decimal(shown["hours"]) == Decimal("5.00")
    assert Decimal(shown["provisional"]) == Decimal("500.00")
    assert shown["people"] is None and shown["line_keys"] == []
    assert rows["Ops"]["total"]["withheld"] is True  # Dev alone
    assert rows["Ops"]["total"]["provisional"] is None
    assert Decimal(rows["Ops"]["total"]["hours"]) == Decimal("1.00")
    [checked] = seen["budgets"]
    assert Decimal(checked["remaining_hours"]) == Decimal("3.00")
    assert Decimal(checked["remaining_amount"]) == Decimal("500.00")
    # Planned hours from the teams' allocations sit beside, never inside, the actuals.
    assert Decimal(shown["planned_hours"]) > 0
    # No rate, person or line is in anything the manager can read.
    for row in [*seen["rows"], seen["unassigned"], seen["total"]]:
        for cell in [row["total"], *row["months"]]:
            assert cell["people"] is None and cell["line_keys"] == []
    assert lead.get("/api/v1/finance/costs").status_code == 403
    assert lead.get(f"/api/v1/finance/reconciliation?month={month:%Y-%m}").status_code == 403

    # 7. The figures agree with the M17 reconciliation, and trace back to links, timesheet
    #    lines and cost lines.
    full = call(money, "GET", window)
    rec = get(money, "/reconciliation", month=f"{month:%Y-%m}")
    rows = {r["name"]: r for r in full["rows"]}
    total = full["total"]["total"]
    spent = Decimal(total["actual"]) + Decimal(total["provisional"])
    assert spent == Decimal(rec["totals"]["amount"])
    assert Decimal(total["hours"]) == Decimal(rec["totals"]["hours"])
    placed = [
        *rows["Checkout"]["total"]["line_keys"],
        *rows["Ops"]["total"]["line_keys"],
        *full["unassigned"]["total"]["line_keys"],
    ]
    assert sorted(placed) == sorted(line["line_key"] for line in rec["lines"])
    assert len(set(placed)) == len(placed)  # each line counted once
    assert rows["Checkout"]["total"]["people"] == 4
    by_work = {g["label"]: set(g["line_keys"]) for g in rec["by_work"]}
    checkout_keys = set(rows["Checkout"]["total"]["line_keys"])
    assert any(
        label.startswith("acme/web") and keys <= checkout_keys for label, keys in by_work.items()
    )
    assert any(
        label.startswith("octo/api") and keys <= checkout_keys for label, keys in by_work.items()
    )
    links = call(lead, "GET", f"/items/{checkout['id']}/links")
    assert {link["reference"] for link in links} == {"acme/web", "octo/api"}

    with Session(migrated_engine) as db:
        actions = set(db.scalars(select(AuditEvent.action)).all())
    assert {
        "plan_item.created",
        "plan_link.added",
        "plan_dependency.added",
        "plan_risk.created",
        "plan_assumption.created",
        "plan_status.reported",
        "team.created",
        "plan_allocation.set",
        "plan_budget.set",
        "portfolio.costs_viewed",
    } <= actions
