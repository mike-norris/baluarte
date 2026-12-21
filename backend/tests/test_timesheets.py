"""Timesheets (roadmap M16.4): submission fixes lines, approval by the assigned approver,
rejection with a new version, corrections with differences, locked periods, and rounding."""

import os
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session
from test_exceptions import client_as
from test_people import HEADERS, admin, connection, post, user

from baluarte.auth.roles import Role
from baluarte.db.models import GitLabProject, Observation, TimeEntry
from baluarte.evidence.observations import payload_digest
from baluarte.timecapture.timesheets import round_minutes

pytestmark = pytest.mark.db

TIME = "/api/v1/time-capture"
SHEETS = f"{TIME}/timesheets"


def utc_today() -> date:
    """Today as the server sees it: periods are judged in UTC, not the machine's zone."""
    return datetime.now(UTC).date()


def last_week() -> date:
    today = utc_today()
    return today - timedelta(days=today.isoweekday() - 1 + 7)


def seed_log(
    engine: Engine, instance_id: int, project_id: int, spent: datetime, seconds: int
) -> int:
    with Session(engine) as db:
        observation = Observation(
            instance_id=instance_id,
            project_id=project_id,
            source="test",
            collected_at=datetime.now(UTC),
            collection_status="ok",
            payload={},
            payload_digest=payload_digest({}),
        )
        db.add(observation)
        db.flush()
        entry = TimeEntry(
            instance_id=instance_id,
            project_id=project_id,
            timelog_id=f"gid://gitlab/Timelog/{os.urandom(6).hex()}",
            username="dev1",
            user_name="Dev",
            spent_at=spent,
            seconds=seconds,
            issue_iid=7,
            labels=[],
            observation_id=observation.id,
        )
        db.add(entry)
        db.commit()
        return entry.id


def send(
    api: TestClient, method: str, path: str, body: dict[str, Any] | None, expected: int
) -> Any:
    response = api.request(method, path, json=body, headers=HEADERS)
    assert response.status_code == expected, response.text
    return response.json()


def test_rounding_is_to_the_nearest_unit_and_never_to_nothing() -> None:
    assert round_minutes(52, 0) == 52
    assert round_minutes(52, 15) == 45
    assert round_minutes(53, 15) == 60
    assert round_minutes(7, 15) == 15
    assert round_minutes(3, 15) == 15
    assert round_minutes(-53, 15) == -60
    assert round_minutes(0, 15) == 0


def test_a_timesheet_is_submitted_rejected_approved_and_corrected(migrated_engine: Engine) -> None:
    instance_id = connection(migrated_engine)
    with Session(migrated_engine) as db:
        project = GitLabProject(
            instance_id=instance_id,
            gitlab_id=100,
            namespace_gitlab_id=4,
            path_with_namespace="acme/web",
            name="web",
        )
        db.add(project)
        db.commit()
        project_id = project.id
    boss = admin(migrated_engine, user(migrated_engine, "boss"))
    dev_id = user(migrated_engine, "dev")
    lead_id = user(migrated_engine, "lead")
    person = post(boss, "", {"display_name": "Dev", "time_zone": "UTC", "user_id": dev_id})
    pid = person["id"]
    post(boss, f"/{pid}/identities", {"connection_id": instance_id, "username": "dev1"})
    post(boss, f"/{pid}/approvers", {"user_id": lead_id, "role": "primary"})
    monday = last_week()
    thursday = monday + timedelta(days=3)
    # Issue time comes from GitLab until Thursday, then from Baluarte.
    post(boss, f"/{pid}/sources", {"source": "baluarte", "effective_from": str(thursday)})
    dev = client_as(migrated_engine, dev_id, Role.ANALYST)
    lead = client_as(migrated_engine, lead_id, Role.ANALYST)
    log_id = seed_log(
        migrated_engine, instance_id, project_id, datetime.combine(monday, time(12), UTC), 5400
    )
    # Logged in GitLab on a day issue time comes from Baluarte: not counted.
    seed_log(
        migrated_engine, instance_id, project_id, datetime.combine(thursday, time(9), UTC), 600
    )
    send(
        dev,
        "POST",
        f"{TIME}/records",
        {"work_date": str(monday), "minutes": 30, "category": "meeting"},
        201,
    )
    send(
        dev,
        "POST",
        f"{TIME}/records",
        {
            "work_date": str(thursday),
            "minutes": 120,
            "category": "development",
            "reference": "acme/web#3",
        },
        201,
    )

    # Before submitting: the entries as they stand.
    preview = send(dev, "GET", f"{SHEETS}?on={monday}", None, 200)
    assert preview["current"] is None
    assert preview["period_start"] == str(monday)
    assert [(line["kind"], line["minutes"]) for line in preview["lines"]] == [
        ("imported", 90),
        ("native", 30),
        ("native", 120),
    ]
    assert preview["can_submit"] is True
    assert preview["can_decide_as"] is None

    # This week cannot be submitted before its last day.
    if utc_today().isoweekday() != 7:
        this_week = send(dev, "POST", f"{SHEETS}/submit", {"on": str(utc_today())}, 409)
        assert this_week["detail"]["code"] == "too_early"

    submitted = send(dev, "POST", f"{SHEETS}/submit", {"on": str(monday)}, 200)
    v1 = submitted["current"]
    assert v1["state"] == "submitted"
    assert v1["minutes"] == 240
    assert len(v1["digest"]) == 64
    # The period is locked while it waits.
    locked = send(
        dev,
        "POST",
        f"{TIME}/records",
        {"work_date": str(monday), "minutes": 5, "category": "meeting"},
        409,
    )
    assert locked["detail"]["code"] == "period_locked"
    assert send(dev, "POST", f"{SHEETS}/submit", {"on": str(monday)}, 409)["detail"]["code"] == (
        "already_submitted"
    )

    # Nobody decides their own timesheet; the approver sees it waiting.
    assert send(dev, "POST", f"{SHEETS}/{v1['id']}/approve", {}, 403)["detail"]["code"] == (
        "not_your_decision"
    )
    assert [item["id"] for item in send(lead, "GET", f"{SHEETS}/queue", None, 200)] == [v1["id"]]
    assert [item["id"] for item in send(boss, "GET", f"{SHEETS}/queue", None, 200)] == [v1["id"]]
    assert send(dev, "GET", f"{SHEETS}/queue", None, 200) == []
    seen = send(lead, "GET", f"{SHEETS}?person_id={pid}&on={monday}", None, 200)
    assert seen["can_decide_as"] == "primary"

    # Rejecting needs a reason and opens a new version.
    assert send(lead, "POST", f"{SHEETS}/{v1['id']}/reject", {}, 422)["detail"]["code"] == "reason"
    rejected = send(lead, "POST", f"{SHEETS}/{v1['id']}/reject", {"reason": "Missing Friday"}, 200)
    assert [(v["version"], v["state"]) for v in rejected["versions"]] == [
        (1, "rejected"),
        (2, "open"),
    ]
    send(
        dev,
        "POST",
        f"{TIME}/records",
        {"work_date": str(monday + timedelta(days=4)), "minutes": 60, "category": "support"},
        201,
    )
    v2 = send(dev, "POST", f"{SHEETS}/submit", {"on": str(monday)}, 200)["current"]
    assert (v2["version"], v2["minutes"]) == (2, 300)
    approved = send(lead, "POST", f"{SHEETS}/{v2['id']}/approve", {}, 200)
    assert approved["current"]["state"] == "approved"
    assert approved["current"]["decided_as"] == "primary"
    assert approved["can_correct"] is True  # the approver may open one for the person

    # A log removed in GitLab after approval is a difference, never applied.
    with Session(migrated_engine) as db:
        db.execute(
            update(TimeEntry).where(TimeEntry.id == log_id).values(removed_at=datetime.now(UTC))
        )
        db.commit()
    after = send(dev, "GET", f"{SHEETS}?on={monday}", None, 200)
    assert after["can_correct"] is True
    assert [(d["change"], d["before"]["kind"]) for d in after["differences"]] == [
        ("removed", "imported")
    ]
    assert after["current"]["minutes"] == 300

    # A correction reopens the period; approving it supersedes the old version.
    assert send(dev, "POST", f"{SHEETS}/{v2['id']}/correct", {}, 422)["detail"]["code"] == "reason"
    corrected = send(
        dev, "POST", f"{SHEETS}/{v2['id']}/correct", {"reason": "GitLab log was a mistake"}, 201
    )
    assert corrected["current"]["state"] == "open"
    assert corrected["current"]["corrects_id"] == v2["id"]
    v3 = send(dev, "POST", f"{SHEETS}/submit", {"on": str(monday)}, 200)["current"]
    pending = send(lead, "GET", f"{SHEETS}?person_id={pid}&on={monday}", None, 200)
    assert [d["change"] for d in pending["differences"]] == ["removed"]
    done = send(boss, "POST", f"{SHEETS}/{v3['id']}/approve", {}, 200)
    assert done["current"]["decided_as"] == "administrator"
    assert [(v["version"], v["state"]) for v in done["versions"]] == [
        (1, "rejected"),
        (2, "superseded"),
        (3, "approved"),
    ]
    assert [d["action"] for d in done["decisions"]] == [
        "submitted",
        "rejected",
        "submitted",
        "approved",
        "correction_opened",
        "submitted",
        "approved",
    ]

    for statement in (
        "UPDATE timesheet_line SET minutes = 1",
        "DELETE FROM timesheet_decision",
        "UPDATE timesheet SET state = 'open' WHERE state = 'approved'",
        "DELETE FROM timesheet",
    ):
        with pytest.raises(DBAPIError), migrated_engine.begin() as db:
            db.execute(text(statement))


def test_others_cannot_read_or_decide_a_timesheet(migrated_engine: Engine) -> None:
    boss = admin(migrated_engine, user(migrated_engine, "boss"))
    dev_id = user(migrated_engine, "dev")
    person = post(boss, "", {"display_name": "Dev", "time_zone": "UTC", "user_id": dev_id})
    dev = client_as(migrated_engine, dev_id, Role.ANALYST)
    send(
        dev,
        "POST",
        f"{TIME}/records",
        {"work_date": str(last_week()), "minutes": 30, "category": "meeting"},
        201,
    )
    send(
        dev,
        "POST",
        f"{TIME}/records",
        {"work_date": str(last_week()), "minutes": 25, "category": "meeting"},
        201,
    )
    send(boss, "PUT", "/api/v1/settings/time", {"timesheet_round_minutes": 15}, 200)
    preview = send(dev, "GET", f"{SHEETS}?on={last_week()}", None, 200)
    assert (preview["minutes"], preview["rounded_minutes"]) == (55, 60)
    submitted = send(dev, "POST", f"{SHEETS}/submit", {"on": str(last_week())}, 200)
    sheet = submitted["current"]
    assert (sheet["round_minutes"], sheet["minutes"]) == (15, 60)
    assert [line["rounded_minutes"] for line in submitted["lines"]] == [30, 30]
    other = client_as(migrated_engine, user(migrated_engine, "other"), Role.ANALYST)
    assert other.get(SHEETS, params={"person_id": person["id"]}).status_code == 404
    assert send(other, "POST", f"{SHEETS}/{sheet['id']}/approve", {}, 403)["detail"]["code"] == (
        "not_your_decision"
    )
    # An administrator steps in, recorded as such.
    approved = send(boss, "POST", f"{SHEETS}/{sheet['id']}/approve", {"reason": "Lead away"}, 200)
    assert approved["current"]["decided_as"] == "administrator"


def test_an_approver_changes_and_submits_time_for_their_person(migrated_engine: Engine) -> None:
    boss = admin(migrated_engine, user(migrated_engine, "boss"))
    dev_id = user(migrated_engine, "dev")
    lead_id = user(migrated_engine, "lead")
    other_id = user(migrated_engine, "other")
    dev_person = post(boss, "", {"display_name": "Dev", "time_zone": "UTC", "user_id": dev_id})
    pid = dev_person["id"]
    post(boss, f"/{pid}/approvers", {"user_id": lead_id, "role": "primary"})
    dev = client_as(migrated_engine, dev_id, Role.ANALYST)
    lead = client_as(migrated_engine, lead_id, Role.ANALYST)
    other = client_as(migrated_engine, other_id, Role.ANALYST)
    monday = last_week()
    mine = send(
        dev,
        "POST",
        f"{TIME}/records",
        {"work_date": str(monday), "minutes": 30, "category": "meeting"},
        201,
    )
    assert mine["changed_by"] is None

    # Someone who neither approves the person nor administers cannot write their time.
    entry = {"work_date": str(monday), "minutes": 60, "category": "meeting"}
    assert (
        other.post(f"{TIME}/records?person_id={pid}", json=entry, headers=HEADERS).status_code
        == 404
    )
    assert (
        other.post(
            f"{SHEETS}/submit?person_id={pid}", json={"on": str(monday)}, headers=HEADERS
        ).status_code
        == 404
    )

    expected = f"/api/v1/people/{pid}/expected?start={monday}&end={monday}"
    assert other.get(expected).status_code == 404
    assert len(send(lead, "GET", expected, None, 200)["days"]) == 1

    # The approver adds and changes entries; each says who did it.
    added = send(lead, "POST", f"{TIME}/records?person_id={pid}", entry, 201)
    assert added["changed_by"] == "Lead"
    changed = send(
        lead,
        "PUT",
        f"{TIME}/records/{mine['id']}?person_id={pid}",
        {"work_date": str(monday), "minutes": 45, "category": "meeting"},
        200,
    )
    assert changed["changed_by"] == "Lead"
    listed = send(dev, "GET", f"{TIME}/records?start={monday}&end={monday}", None, 200)
    assert sorted(r["minutes"] for r in listed["items"]) == [45, 60]
    view = send(dev, "GET", f"{SHEETS}?on={monday}", None, 200)
    assert view["changed_by"] == ["Lead"]

    # The approver submits it and approves it; the approval says they changed it.
    preview = send(lead, "GET", f"{SHEETS}?person_id={pid}&on={monday}", None, 200)
    assert preview["can_submit"] is True
    submitted = send(lead, "POST", f"{SHEETS}/submit?person_id={pid}", {"on": str(monday)}, 200)
    sheet = submitted["current"]
    assert (sheet["state"], sheet["minutes"]) == ("submitted", 105)
    [item] = send(lead, "GET", f"{SHEETS}/queue", None, 200)
    assert (item["id"], item["changed_by"]) == (sheet["id"], ["Lead"])
    approved = send(lead, "POST", f"{SHEETS}/{sheet['id']}/approve", {}, 200)
    assert approved["current"]["decided_as"] == "primary"
    by_action = {d["action"]: d for d in approved["decisions"]}
    assert by_action["submitted"]["by"]["user_id"] == lead_id
    assert by_action["approved"]["changed_by_decider"] is True
    assert by_action["submitted"]["changed_by_decider"] is False

    # The approver can open a correction for the person too.
    opened = send(lead, "POST", f"{SHEETS}/{sheet['id']}/correct", {"reason": "Wrong day"}, 201)
    assert opened["current"]["state"] == "open"


def test_approvers_and_administrators_decide_their_own_timesheet(
    migrated_engine: Engine,
) -> None:
    boss_id = user(migrated_engine, "boss")
    boss = admin(migrated_engine, boss_id)
    dev_id = user(migrated_engine, "dev")
    lead_id = user(migrated_engine, "lead")
    dev_person = post(boss, "", {"display_name": "Dev", "time_zone": "UTC", "user_id": dev_id})
    lead_person = post(boss, "", {"display_name": "Lead", "time_zone": "UTC", "user_id": lead_id})
    boss_person = post(boss, "", {"display_name": "Boss", "time_zone": "UTC", "user_id": boss_id})
    post(boss, f"/{dev_person['id']}/approvers", {"user_id": lead_id, "role": "primary"})
    dev = client_as(migrated_engine, dev_id, Role.ANALYST)
    lead = client_as(migrated_engine, lead_id, Role.ANALYST)
    monday = last_week()
    entry = {"work_date": str(monday), "minutes": 30, "category": "meeting"}
    sheets = {}
    for name, api in (("dev", dev), ("lead", lead), ("boss", boss)):
        send(api, "POST", f"{TIME}/records", entry, 201)
        sheets[name] = send(api, "POST", f"{SHEETS}/submit", {"on": str(monday)}, 200)["current"]

    # Someone who approves nobody still cannot decide their own.
    assert (
        send(dev, "POST", f"{SHEETS}/{sheets['dev']['id']}/approve", {}, 403)["detail"]["code"]
        == "not_your_decision"
    )
    assert send(dev, "GET", f"{SHEETS}/queue", None, 200) == []

    # An approver and an administrator do, recorded as their own decision.
    own = send(lead, "GET", f"{SHEETS}?on={monday}", None, 200)
    assert own["can_decide_as"] == "self"
    assert {
        (i["person_id"], i["own"]) for i in send(lead, "GET", f"{SHEETS}/queue", None, 200)
    } == {(dev_person["id"], False), (lead_person["id"], True)}
    approved = send(lead, "POST", f"{SHEETS}/{sheets['lead']['id']}/approve", {}, 200)
    assert approved["current"]["decided_as"] == "self"
    assert approved["decisions"][-1]["changed_by_decider"] is False
    approved = send(boss, "POST", f"{SHEETS}/{sheets['boss']['id']}/approve", {}, 200)
    assert approved["current"]["decided_as"] == "self"
    assert boss_person["id"] == approved["person_id"]
    # A manager by role, approving nobody, decides their own too.
    manager_id = user(migrated_engine, "manager")
    post(boss, "", {"display_name": "Manager", "time_zone": "UTC", "user_id": manager_id})
    manager = client_as(migrated_engine, manager_id, Role.MANAGER)
    send(manager, "POST", f"{TIME}/records", entry, 201)
    mine = send(manager, "POST", f"{SHEETS}/submit", {"on": str(monday)}, 200)["current"]
    rejected = send(manager, "POST", f"{SHEETS}/{mine['id']}/reject", {"reason": "Not done"}, 200)
    assert rejected["versions"][0]["decided_as"] == "self"
