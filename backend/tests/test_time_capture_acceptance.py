"""Time capture acceptance (roadmap M16.6): one developer's week, end to end.

The week mixes time logged in GitLab (collected from a fake GitLab) and time recorded in
Baluarte, including a timer across midnight and a meeting outside issues. The developer submits
it, their approver approves it, the developer corrects it and it is approved again; the first
approved version stays readable with what the correction changed, and the evidence export holds
both versions with digests the offline verifier recomputes.
"""

import copy
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from gitlab_fake import timelog
from sqlalchemy import Engine
from sqlalchemy.orm import Session
from test_exceptions import user
from test_manager_space import ADMIN, as_user, build, configure_gitlab, instance_id
from test_time_tracking import collect, server

from baluarte.auth.roles import Role
from baluarte.db.models import Person
from baluarte.evidence import verify
from baluarte.manager import scopes
from baluarte.policy.changes import Actor
from baluarte.timecapture import records

pytestmark = pytest.mark.db

HEADERS = {"X-CSRF-Token": "csrf"}
PEOPLE = "/api/v1/people"
TIME = "/api/v1/time-capture"
SHEETS = f"{TIME}/timesheets"


@pytest.fixture(autouse=True)
def gitlab_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    configure_gitlab(monkeypatch, tmp_path)


@pytest.fixture
def engine(migrated_engine: Engine) -> Engine:
    return build(migrated_engine)


def send(api: TestClient, method: str, path: str, body: Any, expected: int) -> Any:
    response = api.request(method, path, json=body, headers=HEADERS)
    assert response.status_code == expected, response.text
    return response.json()


def at(day: date, hour: int, minute: int = 0) -> datetime:
    return datetime.combine(day, time(hour, minute), UTC)


def iso(moment: datetime) -> str:
    return moment.isoformat().replace("+00:00", "Z")


def test_one_developers_week_from_entry_to_export(engine: Engine) -> None:
    today = date.today()
    monday = today - timedelta(days=today.isoweekday() - 1 + 7)
    tuesday, wednesday = monday + timedelta(days=1), monday + timedelta(days=2)
    thursday, friday = monday + timedelta(days=3), monday + timedelta(days=4)

    # GitLab: the developer's logs on an issue and a merge request, and someone else's.
    collect(
        engine,
        server(
            {
                "acme/team/web": [
                    timelog(1, iso(at(monday, 10)), 3600, "dev1", issue=7),
                    timelog(2, iso(at(wednesday, 14)), 1800, "dev1", merge_request=4),
                    timelog(3, iso(at(thursday, 9)), 2700, "dev1", issue=7),
                    timelog(4, iso(at(monday, 11)), 600, "dev2", issue=7),
                ]
            }
        ),
    )

    admin_id = user(engine, "boss")
    boss = as_user(engine, admin_id, Role.ADMIN)
    dev_id, lead_id, other_id = user(engine, "dev"), user(engine, "lead"), user(engine, "mia")
    dev = as_user(engine, dev_id, Role.ANALYST)
    lead = as_user(engine, lead_id, Role.MANAGER, Role.AUDITOR)
    other = as_user(engine, other_id, Role.MANAGER, Role.AUDITOR)
    with Session(engine) as db:
        for manager in (lead_id, other_id):
            scopes.assign(db, instance_id(engine), manager, [11], ADMIN)
        db.commit()

    person = send(
        boss, "POST", PEOPLE, {"display_name": "Dev", "time_zone": "UTC", "user_id": dev_id}, 201
    )
    pid = person["id"]
    send(
        boss,
        "POST",
        f"{PEOPLE}/{pid}/identities",
        {"connection_id": instance_id(engine), "username": "dev1"},
        201,
    )
    send(boss, "POST", f"{PEOPLE}/{pid}/approvers", {"user_id": lead_id, "role": "primary"}, 201)
    schedule = send(
        boss,
        "POST",
        "/api/v1/calendars/schedules",
        {"name": "Full time", "minutes": [480, 480, 480, 480, 480, 0, 0]},
        201,
    )
    send(
        boss,
        "POST",
        f"{PEOPLE}/{pid}/schedules",
        {"schedule_id": schedule["id"], "effective_from": str(monday)},
        201,
    )

    # Baluarte: a meeting outside issues, a timer across midnight and support on Friday.
    send(
        dev,
        "POST",
        f"{TIME}/records",
        {
            "work_date": str(tuesday),
            "minutes": 60,
            "category": "meeting",
            "description": "Sprint planning",
        },
        201,
    )
    by = Actor(user_id=dev_id, actor=f"user:{dev_id}")
    with Session(engine) as db:
        me = db.get_one(Person, pid)
        records.start(db, me, "meeting", None, None, "Release call", by, now=at(tuesday, 23, 30))
        written = records.stop(db, me, by, now=at(wednesday, 1, 15))
        assert [(r.work_date, r.minutes) for r in written] == [(tuesday, 30), (wednesday, 75)]
        db.commit()
    support = send(
        dev,
        "POST",
        f"{TIME}/records",
        {"work_date": str(friday), "minutes": 120, "category": "support"},
        201,
    )
    # Issue time comes from GitLab this week, so it is not recorded twice.
    refused = send(
        dev,
        "POST",
        f"{TIME}/records",
        {
            "work_date": str(thursday),
            "minutes": 30,
            "category": "development",
            "reference": "acme/team/web#7",
        },
        409,
    )
    assert refused["detail"]["code"] == "provider_source"

    preview = send(dev, "GET", f"{SHEETS}?on={monday}", None, 200)
    assert sorted(
        (line["kind"], line["work_date"], line["minutes"]) for line in preview["lines"]
    ) == [
        ("imported", str(monday), 60),
        ("imported", str(wednesday), 30),
        ("imported", str(thursday), 45),
        ("native", str(tuesday), 30),
        ("native", str(tuesday), 60),
        ("native", str(wednesday), 75),
        ("native", str(friday), 120),
    ]
    assert (preview["minutes"], preview["expected_minutes"]) == (420, 2400)

    # Submitted by the developer, approved by their approver.
    v1 = send(dev, "POST", f"{SHEETS}/submit", {"on": str(monday)}, 200)["current"]
    assert (v1["version"], v1["state"], v1["minutes"]) == (1, "submitted", 420)
    send(lead, "POST", f"{SHEETS}/{v1['id']}/approve", {}, 200)

    # Corrected: Friday was training, not support. Approved again.
    send(
        dev,
        "POST",
        f"{SHEETS}/{v1['id']}/correct",
        {"reason": "Friday was the security training"},
        201,
    )
    send(
        dev,
        "PUT",
        f"{TIME}/records/{support['id']}",
        {"work_date": str(friday), "minutes": 120, "category": "training"},
        200,
    )
    v2 = send(dev, "POST", f"{SHEETS}/submit", {"on": str(monday)}, 200)["current"]
    done = send(lead, "POST", f"{SHEETS}/{v2['id']}/approve", {}, 200)
    assert [(v["version"], v["state"]) for v in done["versions"]] == [
        (1, "superseded"),
        (2, "approved"),
    ]
    # The approved correction still says what it changed.
    assert [
        (d["change"], d["before"]["category"], d["after"]["category"]) for d in done["corrections"]
    ] == [("changed", "support", "training")]

    # The first approved version stays readable, as submitted.
    first = send(dev, "GET", f"{SHEETS}?on={monday}&version=1", None, 200)
    assert (first["shown"]["version"], first["shown"]["state"]) == (1, "superseded")
    assert first["shown"]["digest"] == v1["digest"]
    assert len(first["lines"]) == 7
    assert "support" in {line["category"] for line in first["lines"]}
    assert first["current"]["version"] == 2
    assert send(dev, "GET", f"{SHEETS}?on={monday}&version=9", None, 404)["detail"]["code"] == (
        "no_version"
    )

    # The evidence export holds both versions; the verifier recomputes every digest.
    body = {"format": "json", "scope": {"all": True, "include_people": True}}
    document = send(boss, "POST", "/api/v1/evidence/exports", body, 200)
    sheets = {row["version"]: row for row in document["timesheets"]}
    assert {v: (row["state"], row["decided_as"]) for v, row in sheets.items()} == {
        1: ("superseded", "primary"),
        2: ("approved", "primary"),
    }
    assert sheets[1]["digest"] == v1["digest"] and sheets[2]["corrects_id"] == v1["id"]
    assert sheets[2]["decided_by"] == f"user:{lead_id}"
    assert len(document["timesheet_lines"]) == 14
    assert document["manifest"]["time_people"]["timesheet_people"] == "all"
    report = verify.Report()
    verify.verify_json(document, report)
    verify.verify_expected(document["manifest"], report)
    assert report.failures == []

    tampered = copy.deepcopy(document)
    line = next(r for r in tampered["timesheet_lines"] if r["category"] == "training")
    line["minutes"] = 600
    caught = verify.Report()
    verify.verify_timesheets(tampered["timesheets"], tampered["timesheet_lines"], caught)
    assert caught.failures == [f"timesheet line {line['id']}: does not match its digest"]

    # A manager exports the timesheets of the people they approve, and no one else's.
    mine = send(lead, "POST", "/api/v1/evidence/exports", body, 200)
    assert {row["person_id"] for row in mine["timesheets"]} == {pid}
    assert mine["manifest"]["time_people"]["timesheet_people"] == "approved_by_requester"
    assert send(other, "POST", "/api/v1/evidence/exports", body, 200)["timesheets"] == []
