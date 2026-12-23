"""Native time (roadmap M16.3): entries, timers and work categories."""

from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session
from test_exceptions import client_as
from test_people import HEADERS, admin, connection, post, user

from baluarte import people
from baluarte.auth.roles import Role
from baluarte.db.models import GitLabGroup, GitLabProject, Person, TimeRecord
from baluarte.policy.changes import Actor
from baluarte.timecapture import records

pytestmark = pytest.mark.db

TIME = "/api/v1/time-capture"
BY = Actor(user_id=None, actor="test")


def inventory(engine: Engine) -> int:
    instance_id = connection(engine)
    with Session(engine) as db:
        db.add(
            GitLabProject(
                instance_id=instance_id,
                gitlab_id=10,
                namespace_gitlab_id=1,
                path_with_namespace="platform/api",
                name="api",
            )
        )
        db.add(
            GitLabGroup(instance_id=instance_id, gitlab_id=1, full_path="platform", name="Platform")
        )
        db.commit()
    return instance_id


def setup(engine: Engine, zone: str = "Europe/Madrid") -> tuple[TestClient, TestClient, int]:
    """An administrator, a person who signs in (their client) and the person's ID."""
    boss = admin(engine, user(engine, "boss"))
    dev_id = user(engine, "dev")
    person = post(boss, "", {"display_name": "Dev", "time_zone": zone, "user_id": dev_id})
    return boss, client_as(engine, dev_id, Role.ANALYST), person["id"]


def send(
    api: TestClient, method: str, path: str, body: dict[str, Any] | None, expected: int
) -> Any:
    response = api.request(method, f"{TIME}{path}", json=body, headers=HEADERS)
    assert response.status_code == expected, response.text
    return response.json()


def test_a_person_records_and_changes_their_own_time(migrated_engine: Engine) -> None:
    inventory(migrated_engine)
    boss, dev, person_id = setup(migrated_engine)
    post(boss, f"/{person_id}/sources", {"source": "baluarte", "effective_from": "2020-01-01"})
    today = people.today_in("Europe/Madrid")

    made = send(
        dev,
        "POST",
        "/records",
        {
            "work_date": str(today),
            "minutes": 90,
            "category": "development",
            "reference": "Platform/API#12",
            "description": "Login fix",
        },
        201,
    )
    assert made["target"] == {"kind": "issue", "reference": "platform/api#12", "title": None}
    assert made["source"] == "manual"
    send(
        dev,
        "POST",
        "/records",
        {"work_date": str(today), "minutes": 30, "category": "meeting"},
        201,
    )
    epic = send(
        dev,
        "POST",
        "/records",
        {"work_date": str(today), "minutes": 15, "category": "review", "reference": "platform&5"},
        201,
    )
    assert epic["target"]["reference"] == "platform&5"

    listed = send(dev, "GET", f"/records?start={today}&end={today}", None, 200)
    assert listed["minutes"] == 135
    assert [r["category"] for r in listed["items"]] == ["development", "meeting", "review"]

    changed = send(
        dev,
        "PUT",
        f"/records/{made['id']}",
        {
            "work_date": str(today),
            "minutes": 60,
            "category": "development",
            "reference": "platform/api!3",
        },
        200,
    )
    assert changed["minutes"] == 60
    assert changed["target"]["kind"] == "merge_request"
    send(dev, "POST", f"/records/{epic['id']}/remove", None, 200)
    assert send(dev, "GET", f"/records?start={today}&end={today}", None, 200)["minutes"] == 90

    # Refusals.
    def refused(body: dict[str, Any], expected: int) -> str:
        return str(send(dev, "POST", "/records", body, expected)["detail"]["code"])

    day = str(today)
    assert refused({"work_date": day, "minutes": 5, "category": "development"}, 422) == (
        "needs_work_item"
    )
    assert (
        refused(
            {"work_date": day, "minutes": 5, "category": "meeting", "reference": "nope/nope"}, 409
        )
        == "unknown_item"
    )
    assert refused({"work_date": day, "minutes": 5, "category": "leave"}, 422) == "leave_type"
    assert (
        refused(
            {"work_date": str(today + timedelta(days=1)), "minutes": 5, "category": "meeting"}, 422
        )
        == "future"
    )
    assert refused({"work_date": day, "minutes": 1400, "category": "meeting"}, 422) == "day_full"
    # Leave is planned ahead.
    send(
        dev,
        "POST",
        "/records",
        {
            "work_date": str(today + timedelta(days=30)),
            "minutes": 480,
            "category": "leave",
            "leave_type": "vacation",
        },
        201,
    )

    # Someone else's entry is not theirs to change.
    other = client_as(migrated_engine, user(migrated_engine, "other"), Role.ANALYST)
    assert send(other, "GET", "/records", None, 409)["detail"]["code"] == "no_person"
    assert other.get(f"{TIME}/records", params={"person_id": person_id}).status_code == 404
    # Their approver and administrators read it.
    approver_id = user(migrated_engine, "lead")
    post(boss, f"/{person_id}/approvers", {"user_id": approver_id, "role": "primary"})
    lead = client_as(migrated_engine, approver_id, Role.ANALYST)
    assert (
        lead.get(
            f"{TIME}/records", params={"person_id": person_id, "start": day, "end": day}
        ).json()["minutes"]
        == 90
    )
    assert boss.get(f"{TIME}/records", params={"person_id": person_id}).status_code == 200

    with pytest.raises(DBAPIError), migrated_engine.begin() as db:
        db.execute(text("DELETE FROM time_record"))
    with pytest.raises(DBAPIError), migrated_engine.begin() as db:
        db.execute(text("UPDATE time_record SET minutes = 1 WHERE removed_at IS NOT NULL"))


def test_issue_time_is_refused_while_it_comes_from_the_provider(migrated_engine: Engine) -> None:
    inventory(migrated_engine)
    _, dev, _ = setup(migrated_engine)
    today = str(people.today_in("Europe/Madrid"))
    body = {
        "work_date": today,
        "minutes": 30,
        "category": "development",
        "reference": "platform/api#1",
    }
    assert send(dev, "POST", "/records", body, 409)["detail"]["code"] == "provider_source"
    # Work on an epic is always recorded in Baluarte.
    send(dev, "POST", "/records", {**body, "reference": "platform&5"}, 201)
    timer = {"category": "development", "reference": "platform/api#1"}
    assert send(dev, "POST", "/timer/start", timer, 409)["detail"]["code"] == "provider_source"


def test_new_time_names_a_work_item_not_a_project(migrated_engine: Engine) -> None:
    inventory(migrated_engine)
    boss, dev, person_id = setup(migrated_engine)
    post(boss, f"/{person_id}/sources", {"source": "baluarte", "effective_from": "2020-01-01"})
    today = people.today_in("Europe/Madrid")
    body = {"work_date": str(today), "minutes": 30, "category": "meeting"}
    project = {**body, "reference": "platform/api"}
    assert send(dev, "POST", "/records", project, 422)["detail"]["code"] == "project_not_item"
    timer = {"category": "development", "reference": "platform/api"}
    assert send(dev, "POST", "/timer/start", timer, 422)["detail"]["code"] == "project_not_item"

    # An older entry on a project keeps it and can change; once on a work item it cannot go back.
    with Session(migrated_engine) as db:
        project_id = db.scalars(select(GitLabProject.id)).one()
        old = TimeRecord(
            person_id=person_id,
            work_date=today,
            minutes=60,
            category_id=db.scalar(text("SELECT id FROM work_category WHERE key = 'meeting'")),
            target_kind="project",
            project_id=project_id,
            source="manual",
            created_by="test",
            updated_by="test",
        )
        db.add(old)
        db.commit()
        old_id = old.id
    kept = send(dev, "PUT", f"/records/{old_id}", {**project, "minutes": 45}, 200)
    assert kept["minutes"] == 45
    assert kept["target"] == {"kind": "project", "reference": "platform/api", "title": None}
    send(dev, "PUT", f"/records/{old_id}", {**body, "reference": "platform/api#7"}, 200)
    moved_back = send(dev, "PUT", f"/records/{old_id}", project, 422)
    assert moved_back["detail"]["code"] == "project_not_item"


def test_timers_split_at_local_midnight_replace_and_expire(migrated_engine: Engine) -> None:
    inventory(migrated_engine)
    _, dev, person_id = setup(migrated_engine, zone="America/New_York")
    zone = "America/New_York"

    # 23:30 to 01:15 local is two entries.
    started = datetime(2026, 11, 2, 4, 30, tzinfo=UTC)  # 23:30 on 1 November in New York
    assert records.split(started, started + timedelta(minutes=105), zone) == [
        (date(2026, 11, 1), 30),
        (date(2026, 11, 2), 75),
    ]
    assert records.split(started, started + timedelta(seconds=20), zone) == []

    with Session(migrated_engine) as db:
        person = db.get_one(Person, person_id)
        timer, replaced = records.start(
            db, person, "meeting", None, None, "Standup", BY, now=started
        )
        assert replaced == []
        second, replaced = records.start(
            db,
            person,
            "support",
            "platform&5",
            None,
            None,
            BY,
            now=started + timedelta(minutes=45),
        )
        assert [(r.work_date, r.minutes) for r in replaced] == [
            (date(2026, 11, 1), 30),
            (date(2026, 11, 2), 15),
        ]
        assert timer.stop_reason == "replaced"
        # Left running more than a day: stopped at the end of its first day and flagged.
        assert records.expire(db, person, BY, now=started + timedelta(hours=20)) is None
        expired = records.expire(db, person, BY, now=started + timedelta(days=2))
        assert expired is second
        assert second.stop_reason == "expired"
        flagged = db.scalars(select(TimeRecord).where(TimeRecord.timer_id == second.id)).all()
        assert [(r.work_date, r.minutes, r.flagged) for r in flagged] == [
            (date(2026, 11, 2), 24 * 60 - 15, True)
        ]
        db.commit()

    # Through the API: start, start another, stop, discard.
    state = send(
        dev, "POST", "/timer/start", {"category": "meeting", "description": "Planning"}, 200
    )
    assert state["timer"]["category"] == "meeting"
    assert send(dev, "GET", "/timer", None, 200)["timer"]["id"] == state["timer"]["id"]
    send(dev, "POST", "/timer/start", {"category": "training"}, 200)
    send(dev, "POST", "/timer/discard", None, 200)
    assert send(dev, "GET", "/timer", None, 200)["timer"] is None
    assert send(dev, "POST", "/timer/stop", None, 409)["detail"]["code"] == "no_timer"
    assert send(dev, "POST", "/timer/start", {"category": "leave"}, 422)["detail"]["code"] == (
        "leave_timer"
    )
    with pytest.raises(DBAPIError), migrated_engine.begin() as db:
        db.execute(text("UPDATE time_timer SET started_at = now() WHERE stopped_at IS NOT NULL"))


def test_administrators_keep_work_categories(migrated_engine: Engine) -> None:
    boss, dev, _ = setup(migrated_engine)
    seeded = send(dev, "GET", "/categories", None, 200)
    assert [c["key"] for c in seeded] == [
        "development",
        "review",
        "meeting",
        "support",
        "training",
        "administration",
        "leave",
    ]
    made = send(boss, "POST", "/categories", {"key": "oncall", "name": "On call"}, 201)
    assert made["needs_work_item"] is False
    assert (
        send(boss, "POST", "/categories", {"key": "oncall", "name": "X"}, 409)["detail"]["code"]
        == "key_taken"
    )
    assert (
        send(boss, "PATCH", "/categories/leave", {"needs_work_item": True}, 409)["detail"]["code"]
        == "leave_has_no_item"
    )
    send(boss, "PATCH", "/categories/oncall", {"archived": True}, 200)
    today = str(people.today_in("Europe/Madrid"))
    assert (
        send(
            dev, "POST", "/records", {"work_date": today, "minutes": 5, "category": "oncall"}, 409
        )["detail"]["code"]
        == "archived"
    )
    assert (
        dev.post(f"{TIME}/categories", json={"key": "x", "name": "X"}, headers=HEADERS).status_code
        == 403
    )
    with pytest.raises(DBAPIError), migrated_engine.begin() as db:
        db.execute(text("UPDATE work_category SET key = 'dev' WHERE key = 'development'"))
