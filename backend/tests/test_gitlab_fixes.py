"""The "Fix in GitLab" list (M29.4, ADR-0032): missing time, approver corrections and unmapped
items for people whose time comes from GitLab; *Done in GitLab* collects the projects again, and
a collection confirms the change or reopens the item."""

from datetime import UTC, date, datetime, time, timedelta
from typing import Any

import pytest
from sqlalchemy import Engine, select, update
from sqlalchemy.orm import Session
from test_exceptions import client_as
from test_label_classification import approve_map
from test_people import admin, connection, post, user
from test_timesheets import TIME, last_week, seed_log, send

from baluarte.auth.roles import Role
from baluarte.db.models import (
    CollectionJob,
    CollectionRun,
    GitLabFixCheck,
    GitLabProject,
    GitLabTimeCorrection,
    IssueContext,
    Observation,
)
from baluarte.integrations.gitlab.timelogs import EVERYTHING as ALL
from baluarte.timecapture import gitlab_fixes

pytestmark = pytest.mark.db

FIXES = f"{TIME}/gitlab-fixes"
CORRECTIONS = f"{TIME}/gitlab-corrections"
CAL = "/api/v1/calendars"


def world(engine: Engine) -> dict[str, Any]:
    """A developer whose time comes from GitLab, on a full-time schedule, with 1 h 30 min
    logged on acme/web#7 last Monday; their approver; and someone else."""
    instance_id = connection(engine)
    with Session(engine) as db:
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
    boss = admin(engine, user(engine, "boss"))
    dev_id, lead_id, other_id = user(engine, "dev"), user(engine, "lead"), user(engine, "other")
    pid = post(boss, "", {"display_name": "Dev", "time_zone": "UTC", "user_id": dev_id})["id"]
    post(boss, f"/{pid}/identities", {"connection_id": instance_id, "username": "dev1"})
    post(boss, f"/{pid}/approvers", {"user_id": lead_id, "role": "primary"})
    monday = last_week()
    schedule = send(
        boss, "POST", f"{CAL}/schedules", {"name": "Full", "minutes": [480] * 5 + [0, 0]}, 201
    )
    post(
        boss,
        f"/{pid}/schedules",
        {"schedule_id": schedule["id"], "effective_from": str(monday)},
    )
    seed_log(engine, instance_id, project_id, datetime.combine(monday, time(12), UTC), 5400)
    return {
        "boss": boss,
        "dev": client_as(engine, dev_id, Role.ANALYST),
        "lead": client_as(engine, lead_id, Role.ANALYST),
        "other": client_as(engine, other_id, Role.ANALYST),
        "person": pid,
        "monday": monday,
        "instance": instance_id,
        "project": project_id,
    }


def run_after(engine: Engine, instance_id: int, started: datetime | None = None) -> int:
    """A finished collection run of the connection, started now unless ``started`` says."""
    with Session(engine) as db:
        run = CollectionRun(
            instance_id=instance_id,
            kind="time_check",
            status="succeeded",
            finished_at=datetime.now(UTC),
        )
        if started is not None:
            run.started_at = started
        db.add(run)
        db.commit()
        return run.id


def items(api: Any, **params: Any) -> list[dict[str, Any]]:
    response = api.get(FIXES, params=params)
    assert response.status_code == 200, response.text
    found: list[dict[str, Any]] = response.json()["items"]
    return found


def test_an_approver_asks_for_a_correction_and_a_collection_confirms_it(
    migrated_engine: Engine,
) -> None:
    w = world(migrated_engine)
    dev, lead, monday = w["dev"], w["lead"], w["monday"]
    ask = {
        "reference": "acme/web#7",
        "work_date": str(monday),
        "minutes": 120,
        "note": "The pairing session ran two hours",
    }
    made = send(lead, "POST", f"{CORRECTIONS}?person_id={w['person']}", ask, 201)
    assert made["own"] is False
    [correction] = [i for i in made["items"] if i["kind"] == "correction"]
    assert correction["title"] == f"Make your time on acme/web#7 on {monday} 2 h"
    assert (correction["minutes"], correction["shown_minutes"]) == (120, 90)
    assert correction["requested_by"] == "Lead"
    assert correction["url"].endswith("/acme/web/-/issues/7")
    assert correction["state"] == "open"

    # Only the person says it is done; an approver cannot, and nor can anyone else ask.
    key = correction["key"]
    assert send(lead, "POST", f"{FIXES}/done", {"key": key}, 409)["detail"]["code"] == "no_person"
    send(w["other"], "POST", f"{CORRECTIONS}?person_id={w['person']}", ask, 404)
    send(dev, "POST", f"{FIXES}/done", {"key": "correction:999"}, 404)

    marked = send(dev, "POST", f"{FIXES}/done", {"key": key}, 200)
    assert marked["own"] is True
    assert next(i for i in marked["items"] if i["key"] == key)["state"] == "checking"
    assert send(dev, "POST", f"{FIXES}/done", {"key": key}, 409)["detail"]["code"] == "checking"
    with Session(migrated_engine) as db:
        check = db.scalars(select(GitLabFixCheck)).one()
        job = db.get(CollectionJob, check.collection_job_id)
        assert job is not None and job.kind == gitlab_fixes.COLLECT_TIME
        assert job.payload[gitlab_fixes.CHECK_PROJECTS] == {str(w["project"]): str(monday)}

    # A collection that did not read the project, or started before the mark, settles nothing.
    other_project = run_after(migrated_engine, w["instance"])
    assert gitlab_fixes.settle(migrated_engine, w["instance"], other_project, {999: ALL}) == 0
    early = run_after(migrated_engine, w["instance"], datetime.now(UTC) - timedelta(hours=1))
    assert gitlab_fixes.settle(migrated_engine, w["instance"], early, {w["project"]: ALL}) == 0

    # GitLab now shows two hours: the next collection confirms both.
    seed_log(
        migrated_engine,
        w["instance"],
        w["project"],
        datetime.combine(monday, time(15), UTC),
        1800,
    )
    # A collection that read the project only from after that day confirms the correction, which
    # compares what was collected, but leaves the check: it did not read back to its first day.
    later = datetime.combine(monday + timedelta(days=1), time(), UTC)
    partial = run_after(migrated_engine, w["instance"])
    assert gitlab_fixes.settle(migrated_engine, w["instance"], partial, {w["project"]: later}) == 1
    run = run_after(migrated_engine, w["instance"])
    assert gitlab_fixes.settle(migrated_engine, w["instance"], run, {w["project"]: ALL}) == 1
    assert not [i for i in items(dev) if i["kind"] == "correction"]
    with Session(migrated_engine) as db:
        assert db.scalars(select(GitLabFixCheck.outcome)).one() == "confirmed"
        row = db.scalars(select(GitLabTimeCorrection)).one()
        assert (row.confirmed_run_id, row.withdrawn_at) == (partial, None)


def test_corrections_are_refused_where_they_do_not_apply_and_can_be_withdrawn(
    migrated_engine: Engine,
) -> None:
    w = world(migrated_engine)
    lead, monday, boss = w["lead"], w["monday"], w["boss"]
    url = f"{CORRECTIONS}?person_id={w['person']}"
    ask = {"reference": "acme/web#7", "work_date": str(monday), "minutes": 0, "note": "Not ours"}

    def code(body: dict[str, Any], expected: int) -> str:
        return str(send(lead, "POST", url, body, expected)["detail"]["code"])

    assert code({**ask, "reference": "acme/web"}, 422) == "not_an_item"
    assert code({**ask, "work_date": str(date.today() + timedelta(days=2))}, 422) == "future"
    send(lead, "POST", url, {**ask, "note": ""}, 422)
    today = date.today()
    post(boss, f"/{w['person']}/sources", {"source": "baluarte", "effective_from": str(today)})
    assert code({**ask, "work_date": str(today)}, 409) == "not_provider"

    made = send(lead, "POST", url, ask, 201)
    [correction] = [i for i in made["items"] if i["kind"] == "correction"]
    assert correction["title"] == f"Remove your time on acme/web#7 on {monday}"
    path = f"{CORRECTIONS}/{correction['correction_id']}/withdraw?person_id={w['person']}"
    after = send(lead, "POST", path, None, 200)
    assert not [i for i in after["items"] if i["kind"] == "correction"]
    assert send(lead, "POST", path, None, 409)["detail"]["code"] == "settled"
    send(w["other"], "POST", path, None, 404)


def test_missing_time_reopens_when_the_collection_does_not_show_it(
    migrated_engine: Engine,
) -> None:
    w = world(migrated_engine)
    dev, lead, monday = w["dev"], w["lead"], w["monday"]
    [gap] = [i for i in items(dev) if i["kind"] == "missing_time"]
    assert gap["period_start"] == str(monday)
    assert gap["minutes"] == 5 * 480 - 90
    assert gap["short_days"] == [str(monday + timedelta(days=i)) for i in range(5)]
    # The approver reads the same list.
    assert [i["key"] for i in items(lead, person_id=w["person"])] == [gap["key"]]
    team = lead.get(f"{FIXES}/team").json()["people"]
    assert team == [
        {
            "person_id": w["person"],
            "person": "Dev",
            "states": {"open": 1},
            "kinds": {"missing_time": 1},
        }
    ]

    # It waits in the person's Inbox, until it is being checked.
    [task] = [t for t in dev.get("/api/v1/waiting").json()["tasks"] if t["kind"] == "gitlab_fix"]
    assert (task["key"], task["title"], task["since"]) == (gap["key"], gap["title"], str(monday))
    send(dev, "POST", f"{FIXES}/done", {"key": gap["key"]}, 200)
    tasks = dev.get("/api/v1/waiting").json()["tasks"]
    assert not [t for t in tasks if t["kind"] == "gitlab_fix"]
    run = run_after(migrated_engine, w["instance"])
    assert gitlab_fixes.settle(migrated_engine, w["instance"], run, {w["project"]: ALL}) == 1
    [still] = [i for i in items(dev) if i["kind"] == "missing_time"]
    assert still["state"] == "reopened" and still["settled_at"] is not None
    # Reopened, it can be marked done again.
    send(dev, "POST", f"{FIXES}/done", {"key": gap["key"]}, 200)

    # Once submitted, the period is no longer something to fix in GitLab.
    send(dev, "POST", f"{TIME}/timesheets/submit", {"on": str(monday)}, 200)
    assert not [i for i in items(dev) if i["kind"] == "missing_time"]


def test_time_on_an_item_with_no_mapped_label_is_listed_until_it_has_one(
    migrated_engine: Engine,
) -> None:
    w = world(migrated_engine)
    dev = w["dev"]
    assert not [i for i in items(dev) if i["kind"] == "label"]  # no map in force
    approve_map(migrated_engine, w["monday"])
    with Session(migrated_engine) as db:
        observation = db.scalars(select(Observation.id).limit(1)).one()
        db.add(
            IssueContext(
                project_id=w["project"],
                issue_iid=7,
                instance_id=w["instance"],
                work_item_type="Issue",
                title="Login form",
                iteration_status="ok",
                labels=["frontend"],
                observation_id=observation,
            )
        )
        db.commit()
    [label] = [i for i in items(dev) if i["kind"] == "label"]
    assert label["reference"] == "acme/web#7"
    assert (label["reason"], label["minutes"]) == ("no_epic", 90)
    assert label["title"] == "Give acme/web#7 a finance label, or its epic"

    send(dev, "POST", f"{FIXES}/done", {"key": label["key"]}, 200)
    with Session(migrated_engine) as db:
        db.execute(update(IssueContext).values(labels=["frontend", "build"]))
        db.commit()
    run = run_after(migrated_engine, w["instance"])
    assert gitlab_fixes.settle(migrated_engine, w["instance"], run, {w["project"]: ALL}) == 1
    assert not [i for i in items(dev) if i["kind"] == "label"]
    with Session(migrated_engine) as db:
        assert db.scalars(select(GitLabFixCheck.outcome)).one() == "confirmed"
