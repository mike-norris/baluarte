"""Missing and unallocated time (roadmap M16.5): ended periods without a submitted timesheet,
time short of schedule, unallocated time, and the daily notification."""

import os
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select, text, update
from sqlalchemy.orm import Session
from test_exceptions import client_as
from test_finding_owners import Recorder
from test_people import HEADERS, admin, connection, post, user

from baluarte.auth.roles import Role
from baluarte.db.models import (
    AppUser,
    GitLabProject,
    NotificationDelivery,
    Observation,
    TimeEntry,
    WorkCategory,
)
from baluarte.evidence.observations import payload_digest
from baluarte.notifications import delivery, events
from baluarte.notifications.settings import NotificationSettings

pytestmark = pytest.mark.db

TIME = "/api/v1/time-capture"
CAL = "/api/v1/calendars"


def monday_weeks_ago(weeks: int) -> date:
    today = date.today()
    return today - timedelta(days=today.isoweekday() - 1 + 7 * weeks)


def send(
    api: TestClient, method: str, path: str, body: dict[str, Any] | None, expected: int
) -> Any:
    response = api.request(method, path, json=body, headers=HEADERS)
    assert response.status_code == expected, response.text
    return response.json()


def setup(engine: Engine) -> dict[str, Any]:
    boss_id = user(engine, "boss")
    boss = admin(engine, boss_id)
    dev_id = user(engine, "dev")
    lead_id = user(engine, "lead")
    with Session(engine) as db:
        for uid, name in ((dev_id, "dev"), (lead_id, "lead")):
            db.execute(
                update(AppUser).where(AppUser.id == uid).values(email=f"{name}@example.test")
            )
        db.commit()
    person = post(boss, "", {"display_name": "Dev", "time_zone": "UTC", "user_id": dev_id})
    post(boss, f"/{person['id']}/approvers", {"user_id": lead_id, "role": "primary"})
    schedule = send(
        boss,
        "POST",
        f"{CAL}/schedules",
        {"name": "Full", "minutes": [480, 480, 480, 480, 480, 0, 0]},
        201,
    )
    post(
        boss,
        f"/{person['id']}/schedules",
        {"schedule_id": schedule["id"], "effective_from": str(monday_weeks_ago(2))},
    )
    return {
        "boss": boss,
        "dev": client_as(engine, dev_id, Role.ANALYST),
        "lead": client_as(engine, lead_id, Role.ANALYST),
        "person_id": person["id"],
        "ids": {"dev": dev_id, "lead": lead_id},
    }


def test_missing_and_short_periods_for_approvers_and_administrators(
    migrated_engine: Engine,
) -> None:
    world = setup(migrated_engine)
    dev, lead, boss = world["dev"], world["lead"], world["boss"]
    two, one = monday_weeks_ago(2), monday_weeks_ago(1)
    # Two weeks ago: 30 hours of work and a day of leave, submitted.
    for offset in range(4):
        send(
            dev,
            "POST",
            f"{TIME}/records",
            {"work_date": str(two + timedelta(days=offset)), "minutes": 450, "category": "meeting"},
            201,
        )
    send(
        dev,
        "POST",
        f"{TIME}/records",
        {
            "work_date": str(two + timedelta(days=4)),
            "minutes": 480,
            "category": "leave",
            "leave_type": "vacation",
        },
        201,
    )
    send(dev, "POST", f"{TIME}/timesheets/submit", {"on": str(two)}, 200)
    # Last week: nothing.

    found = send(lead, "GET", f"{TIME}/timesheets/missing?since={two}", None, 200)
    periods = {p["period_start"]: p for p in found["periods"]}
    first, last = periods[str(two)], periods[str(one)]
    assert (first["expected_minutes"], first["leave_minutes"], first["worked_minutes"]) == (
        2400,
        480,
        1800,
    )
    assert first["short_minutes"] == 120
    assert (first["state"], first["missing"]) == ("submitted", False)
    assert last["state"] is None
    assert last["short_minutes"] == 2400
    # Missing once the grace period (2 days by default) has passed since Sunday.
    assert last["missing"] is (date.today() > one + timedelta(days=8))
    assert found["unattributed"] == []

    # Others see nothing; administrators see everyone.
    assert send(dev, "GET", f"{TIME}/timesheets/missing", None, 200)["periods"] == []
    assert (
        len(send(boss, "GET", f"{TIME}/timesheets/missing?since={two}", None, 200)["periods"]) == 2
    )
    assert (
        send(boss, "GET", f"{TIME}/timesheets/missing?since=2000-01-01", None, 422)["detail"][
            "code"
        ]
        == "since"
    )


def test_unallocated_entries_and_unattributed_logs(migrated_engine: Engine) -> None:
    world = setup(migrated_engine)
    dev, boss = world["dev"], world["boss"]
    instance_id = connection(migrated_engine)
    day = monday_weeks_ago(1)
    send(
        dev,
        "POST",
        f"{TIME}/records",
        {"work_date": str(day), "minutes": 60, "category": "support"},
        201,
    )
    # Support starts needing a work item after the entry was made.
    send(boss, "PATCH", f"{TIME}/categories/support", {"needs_work_item": True}, 200)
    with Session(migrated_engine) as db:
        assert db.scalar(select(WorkCategory.needs_work_item).where(WorkCategory.key == "support"))
        project = GitLabProject(
            instance_id=instance_id,
            gitlab_id=5,
            namespace_gitlab_id=1,
            path_with_namespace="acme/api",
            name="api",
        )
        db.add(project)
        db.flush()
        observation = Observation(
            instance_id=instance_id,
            project_id=project.id,
            source="test",
            collected_at=datetime.now(UTC),
            collection_status="ok",
            payload={},
            payload_digest=payload_digest({}),
        )
        db.add(observation)
        db.flush()
        db.add(
            TimeEntry(
                instance_id=instance_id,
                project_id=project.id,
                timelog_id=f"gid://gitlab/Timelog/{os.urandom(6).hex()}",
                username="ghost",
                spent_at=datetime.now(UTC) - timedelta(days=3),
                seconds=5400,
                labels=[],
                observation_id=observation.id,
            )
        )
        db.commit()
    found = send(boss, "GET", f"{TIME}/timesheets/missing", None, 200)
    assert [(u["category"], u["minutes"]) for u in found["unallocated"]] == [("support", 60)]
    assert [(u["username"], u["minutes"], u["time_entries"]) for u in found["unattributed"]] == [
        ("ghost", 90, 1)
    ]
    # The approver sees their person's unallocated time, never the deployment's unattributed logs.
    lead = send(world["lead"], "GET", f"{TIME}/timesheets/missing", None, 200)
    assert len(lead["unallocated"]) == 1 and lead["unattributed"] == []


def notifications_on(engine: Engine) -> None:
    settings = NotificationSettings.model_validate(
        {
            "email": {
                "enabled": True,
                "host": "smtp.example.test",
                "from_address": "baluarte@example.test",
                "recipients": ["team@example.test"],
            },
            "events": {
                "timesheets_missing": {"enabled": True, "channels": ["email"], "grace_days": 0}
            },
        }
    )
    with Session(engine) as db:
        db.execute(
            text(
                "INSERT INTO app_setting (key, value, updated_by) "
                "VALUES ('notifications', CAST(:value AS jsonb), 'test')"
            ),
            {"value": settings.model_dump_json()},
        )
        db.commit()


def test_missing_timesheets_are_notified_to_channels_and_once_to_each_person(
    migrated_engine: Engine,
) -> None:
    world = setup(migrated_engine)
    notifications_on(migrated_engine)
    morning = datetime.now(UTC).replace(hour=9)
    with Session(migrated_engine) as db:
        assert "timesheets_missing" in events.due(events.load(db), morning)
        assert events.compose_missing(db, morning, "https://baluarte.example") is not None
        db.commit()
    recorder = Recorder()
    # The team's summary, and one email each to the person and their approver per missing week.
    assert delivery.deliver(migrated_engine, sender_factory=recorder).sent == 5
    sent = [(to, message) for _channel, to, message in recorder.sent]
    team = [m for to, m in sent if to == ("team@example.test",)]
    assert team[0].subject == "[Baluarte] 2 timesheets not submitted"
    assert "Dev" not in team[0].text
    own = [m for to, m in sent if to == ("dev@example.test",)]
    assert len(own) == 2 and own[0].subject.startswith("[Baluarte] Your timesheet for ")
    assert "/my-time" in own[0].text
    assert len([m for to, m in sent if to == ("lead@example.test",)]) == 2
    with Session(migrated_engine) as db:
        recipients = set(
            db.scalars(
                select(NotificationDelivery.recipient_user_id).where(
                    NotificationDelivery.channel == "owner_email"
                )
            )
        )
        assert recipients == {world["ids"]["dev"], world["ids"]["lead"]}
        # The next day: the team is reminded; people are not emailed again.
        assert events.compose_missing(db, morning + timedelta(days=1)) is not None
        db.commit()
    assert delivery.deliver(migrated_engine, sender_factory=recorder).sent == 1
