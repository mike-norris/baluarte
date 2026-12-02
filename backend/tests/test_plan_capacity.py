"""Teams, capacity and allocations (roadmap M18.4): dated membership, capacity from schedules
less holidays and approved leave, allocations as plans with over-allocation shown, approved time
beside them as the only actual."""

from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import Engine, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session
from test_exceptions import client_as
from test_missing_time import TIME, monday_weeks_ago, send, setup
from test_people import user
from test_planning_structure import call

from baluarte.auth.roles import Role
from baluarte.db.models import AuditEvent
from baluarte.planning.capacity import month_end, month_start
from baluarte.timecapture import calendars

pytestmark = pytest.mark.db


def test_teams_capacity_and_allocations(migrated_engine: Engine) -> None:
    world = setup(migrated_engine)
    dev, lead, person = world["dev"], world["lead"], world["person_id"]
    manager = client_as(migrated_engine, user(migrated_engine, "plan"), Role.MANAGER)
    reader = client_as(migrated_engine, user(migrated_engine, "ana"), Role.ANALYST)
    two = monday_weeks_ago(2)
    first, last = month_start(two), month_end(two)

    # A week of approved time: four days of work and a day of leave.
    for offset in range(4):
        body = {
            "work_date": str(two + timedelta(days=offset)),
            "minutes": 450,
            "category": "meeting",
        }
        send(dev, "POST", f"{TIME}/records", body, 201)
    leave_day = two + timedelta(days=4)
    leave = {
        "work_date": str(leave_day),
        "minutes": 480,
        "category": "leave",
        "leave_type": "vacation",
    }
    send(dev, "POST", f"{TIME}/records", leave, 201)
    sheet = send(dev, "POST", f"{TIME}/timesheets/submit", {"on": str(two)}, 200)["current"]
    send(lead, "POST", f"{TIME}/timesheets/{sheet['id']}/approve", {}, 200)

    with Session(migrated_engine) as db:
        expected = sum(e.expected_minutes for e in calendars.expected(db, person, first, last))
    capacity = expected - (480 if first <= leave_day <= last else 0)
    worked = 450 * sum(1 for o in range(4) if first <= two + timedelta(days=o) <= last)

    # Teams: unique names, dated membership without overlaps.
    team = call(manager, "POST", "/teams", {"name": "Core", "lead_person_id": person}, 201)
    assert team["lead_name"] == "Dev"
    assert call(manager, "POST", "/teams", {"name": "core"}, 409)["detail"]["code"] == "name"
    joined = call(
        manager,
        "POST",
        f"/teams/{team['id']}/members",
        {"person_id": person, "start_on": str(first)},
        201,
    )
    member = joined["members"][0]
    late = {"person_id": person, "start_on": str(last)}
    assert (
        call(manager, "POST", f"/teams/{team['id']}/members", late, 409)["detail"]["code"]
        == "member"
    )
    assert call(reader, "GET", "/teams")[0]["members"][0]["name"] == "Dev"
    assert {"id": person, "name": "Dev"} in call(manager, "GET", "/people")
    assert reader.get("/api/v1/portfolio/people").status_code == 403
    assert reader.post("/api/v1/portfolio/teams", json={"name": "x"}).status_code in (403, 422)

    # Allocations: initiatives only, a person or a team, replaced not rewritten.
    portfolio = call(manager, "POST", "/items", {"level": "portfolio", "name": "P"}, 201)
    program = call(
        manager,
        "POST",
        "/items",
        {"level": "program", "name": "G", "parent_id": portfolio["id"]},
        201,
    )
    initiative = call(
        manager,
        "POST",
        "/items",
        {"level": "initiative", "name": "Checkout", "parent_id": program["id"]},
        201,
    )
    other = call(
        manager,
        "POST",
        "/items",
        {"level": "initiative", "name": "Ledger", "parent_id": program["id"]},
        201,
    )

    def allocate(item: dict[str, Any], expected_status: int = 201, **body: Any) -> Any:
        payload = {"month": str(two), **body}
        return call(manager, "POST", f"/items/{item['id']}/allocations", payload, expected_status)

    assert allocate(program, 422, person_id=person, percent=50)["detail"]["code"] == "level"
    assert allocate(initiative, 422, percent=50)["detail"]["code"] == "whom"
    assert (
        allocate(initiative, 422, person_id=person, team_id=team["id"], percent=5)["detail"]["code"]
        == "whom"
    )
    allocate(initiative, 422, person_id=person, percent=0)
    by_team = allocate(initiative, team_id=team["id"], percent=50)
    assert by_team["month"] == str(first)
    first_share = allocate(other, person_id=person, percent=40)
    replaced = allocate(other, person_id=person, percent=60, reason="Ledger needs more")
    current = call(reader, "GET", f"/allocations?month={first}")
    assert {a["id"] for a in current} == {by_team["id"], replaced["id"]}
    assert first_share["id"] not in {a["id"] for a in current}

    # Capacity: the schedule less holidays and approved leave; 110 % planned is over-allocated,
    # shown, not refused. Approved time sits beside the plan.
    assert reader.get(f"/api/v1/portfolio/capacity?month={first}").status_code == 403
    found = call(manager, "GET", f"/capacity?month={two}")
    dev_month = next(p for p in found["people"] if p["person_id"] == person)
    assert dev_month["capacity_minutes"] == capacity
    assert dev_month["planned_minutes"] == capacity * 50 // 100 + capacity * 60 // 100
    assert dev_month["over_allocated"] is (capacity > 0)
    assert dev_month["approved_minutes"] == worked
    assert {(s["item_name"], s["percent"]) for s in dev_month["shares"]} == {
        ("Checkout", 50),
        ("Ledger", 60),
    }
    assert found["teams"] == [
        {
            "team_id": team["id"],
            "name": "Core",
            "members": 1,
            "capacity_minutes": capacity,
            "planned_minutes": capacity * 50 // 100,
        }
    ]
    assert {i["name"]: i["planned_minutes"] for i in found["initiatives"]} == {
        "Checkout": capacity * 50 // 100,
        "Ledger": capacity * 60 // 100,
    }

    # A membership ended before the month leaves the team without capacity in it.
    call(
        manager, "POST", f"/members/{member['id']}/end", {"end_on": str(first - timedelta(days=1))}
    )
    ended = call(manager, "POST", f"/members/{member['id']}/end", {"end_on": str(first)}, 409)
    assert ended["detail"]["code"] == "ended"
    after = call(manager, "GET", f"/capacity?month={first}")
    dev_after = next(p for p in after["people"] if p["person_id"] == person)
    assert dev_after["planned_minutes"] == capacity * 60 // 100
    call(manager, "POST", f"/allocations/{replaced['id']}/withdraw")
    again = call(manager, "POST", f"/allocations/{replaced['id']}/withdraw", None, 409)
    assert again["detail"]["code"] == "withdrawn"
    call(manager, "POST", f"/teams/{team['id']}/archive")
    assert call(reader, "GET", "/teams") == []
    assert allocate(initiative, 409, team_id=team["id"], percent=10)["detail"]["code"] == "archived"

    with Session(migrated_engine) as db:
        ids = {"a": by_team["id"], "m": member["id"], "t": team["id"]}
        for statement in (
            "DELETE FROM plan_allocation WHERE id = :a",
            "UPDATE plan_allocation SET percent = 99 WHERE id = :a",
            "DELETE FROM team_member WHERE id = :m",
            "UPDATE team_member SET start_on = start_on - 1 WHERE id = :m",
            "DELETE FROM team WHERE id = :t",
        ):
            with pytest.raises(DBAPIError):
                db.execute(text(statement), ids)
            db.rollback()
        actions = set(
            db.scalars(
                select(AuditEvent.action).where(
                    AuditEvent.resource_type.in_(("team", "team_member", "plan_allocation"))
                )
            ).all()
        )
    assert actions == {
        "team.created",
        "team.archived",
        "team_member.added",
        "team_member.ended",
        "plan_allocation.set",
        "plan_allocation.withdrawn",
    }
