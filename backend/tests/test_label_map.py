"""The label map (M29.1, ADR-0032): versions finance proposes and another finance user decides,
and the coverage of approved time a map gives."""

from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session
from test_cost_classification import FIN, get, send
from test_exceptions import client_as
from test_people import HEADERS, admin, connection, post, user
from test_timesheets import SHEETS, TIME, last_week
from test_timesheets import send as call

from baluarte.auth.roles import Role
from baluarte.db.models import (
    AuditEvent,
    EpicContext,
    GitLabGroup,
    GitLabProject,
    IssueContext,
    Observation,
)
from baluarte.evidence.observations import payload_digest

pytestmark = [pytest.mark.db, pytest.mark.usefixtures("project_time_recorded_before_m29_3")]

MAP = [
    {"label": "Build", "treatment": "capex"},
    {"label": "Run", "treatment": "opex"},
]


def world(engine: Engine, extra: tuple[tuple[int, str, str | None], ...] = ()) -> dict[str, Any]:
    """acme/web issues in every state labels can leave them in, and a developer's approved week
    with time on each, on a project and in a meeting, plus ``extra`` (minutes, category,
    reference)."""
    instance_id = connection(engine)
    with Session(engine) as db:
        group = GitLabGroup(instance_id=instance_id, gitlab_id=4, full_path="acme", name="acme")
        db.add(group)
        web = GitLabProject(
            instance_id=instance_id,
            gitlab_id=100,
            namespace_gitlab_id=4,
            path_with_namespace="acme/web",
            name="web",
        )
        ops = GitLabProject(
            instance_id=instance_id,
            gitlab_id=101,
            namespace_gitlab_id=4,
            path_with_namespace="acme/ops",
            name="ops",
        )
        db.add_all([web, ops])
        db.flush()
        observation = Observation(
            instance_id=instance_id,
            project_id=web.id,
            source="test",
            collected_at=datetime.now(UTC),
            collection_status="ok",
            payload={},
            payload_digest=payload_digest({}),
        )
        db.add(observation)
        db.flush()
        for iid, labels, epic in (
            (3, [], "acme&5"),  # takes its epic's label
            (4, ["run"], "acme&5"),  # its own label overrides the epic's
            (6, ["Build", "Run"], None),  # conflict
            (7, [], None),  # no epic
            (8, [], "acme&9"),  # epic without a mapped label
            (11, [], "acme&12"),  # epic not read
        ):
            db.add(
                IssueContext(
                    project_id=web.id,
                    issue_iid=iid,
                    instance_id=instance_id,
                    work_item_type="Issue",
                    title=f"Issue {iid}",
                    top_type="Epic" if epic else None,
                    top_reference=epic,
                    iteration_status="ok",
                    labels=labels,
                    observation_id=observation.id,
                )
            )
        for iid, title, labels in ((5, "Payments", ["Build", "Team A"]), (9, "Upkeep", ["misc"])):
            db.add(
                EpicContext(
                    group_id=group.id,
                    epic_iid=iid,
                    instance_id=instance_id,
                    title=title,
                    labels=labels,
                    observation_id=observation.id,
                )
            )
        web_id, group_id, observation_id = web.id, group.id, observation.id
        db.commit()
    boss = admin(engine, user(engine, "boss"))
    dev_id, lead_id = user(engine, "dev"), user(engine, "lead")
    pid = post(boss, "", {"display_name": "Dev", "time_zone": "UTC", "user_id": dev_id})["id"]
    post(boss, f"/{pid}/approvers", {"user_id": lead_id, "role": "primary"})
    monday = last_week()
    post(boss, f"/{pid}/sources", {"source": "baluarte", "effective_from": str(monday)})
    dev = client_as(engine, dev_id, Role.ANALYST)
    lead = client_as(engine, lead_id, Role.MANAGER)
    for minutes, category, reference in (
        (120, "development", "acme/web#3"),
        (60, "development", "acme/web#4"),
        (15, "development", "acme/web#6"),
        (45, "development", "acme/web#7"),
        (30, "development", "acme/web#8"),
        (25, "development", "acme/web#11"),
        (20, "development", "acme/web#10"),  # labels not read yet
        (10, "development", "acme&9"),  # the epic itself
        (60, "development", "acme/ops"),
        (30, "meeting", None),
        *extra,
    ):
        body: dict[str, Any] = {"work_date": str(monday), "minutes": minutes, "category": category}
        if reference:
            body["reference"] = reference
        call(dev, "POST", f"{TIME}/records", body, 201)
    sheet = call(dev, "POST", f"{SHEETS}/submit", {"on": str(monday)}, 200)["current"]
    call(lead, "POST", f"{SHEETS}/{sheet['id']}/approve", {}, 200)
    return {
        "boss": boss,
        "lead": lead,
        "monday": monday,
        "web": web_id,
        "group": group_id,
        "observation": observation_id,
        "instance": instance_id,
    }


def policy_version(api: TestClient) -> int:
    policy = send(
        api,
        "/policies",
        {"name": "Internal-use software", "body": "ASC 350-40.", "effective_from": "2026-01-01"},
    )
    version_id: int = policy["versions"][0]["id"]
    return version_id


def test_finance_proposes_a_map_and_another_finance_user_decides(
    migrated_engine: Engine,
) -> None:
    w = world(migrated_engine)
    lead, boss, monday = w["lead"], w["boss"], w["monday"]
    money = client_as(migrated_engine, user(migrated_engine, "money"), Role.FINANCE)
    books = client_as(migrated_engine, user(migrated_engine, "books"), Role.FINANCE)
    v1 = policy_version(money)
    body = {
        "entries": MAP,
        "effective_from": str(monday.replace(day=1)),
        "policy_version_id": v1,
        "rationale": "Engineering labels build and run work",
    }

    # Only finance proposes; managers and administrators read.
    assert lead.post(f"{FIN}/label-maps", json=body, headers=HEADERS).status_code == 403
    assert boss.post(f"{FIN}/label-maps", json=body, headers=HEADERS).status_code == 403
    for bad, code in (
        ({**body, "entries": [*MAP, {"label": " build ", "treatment": "opex"}]}, "label"),
        ({**body, "entries": [{"label": "Half", "treatment": "mixed"}]}, "capex_percent"),
        ({**body, "policy_version_id": 999999}, "policy_version_id"),
    ):
        assert send(money, "/label-maps", bad, 422)["detail"]["code"] == code

    first = send(money, "/label-maps", body)
    assert (first["version"], first["state"]) == (1, "proposed")
    assert [(e["label"], e["capex_percent"]) for e in first["entries"]] == [
        ("Build", 100),
        ("Run", 0),
    ]
    assert send(money, "/label-maps", body, 409)["detail"]["code"] == "already_proposed"
    # Never one's own; administrators and managers never decide.
    assert money.post(
        f"{FIN}/label-maps/{first['id']}/approve", json={}, headers=HEADERS
    ).status_code == (403)
    assert boss.post(
        f"{FIN}/label-maps/{first['id']}/approve", json={}, headers=HEADERS
    ).status_code == (403)
    # A rejection says why; only the proposer withdraws.
    assert send(books, f"/label-maps/{first['id']}/reject", {"note": " "}, 422)
    assert books.post(f"{FIN}/label-maps/{first['id']}/withdraw", headers=HEADERS).status_code == (
        403
    )
    rejected = send(books, f"/label-maps/{first['id']}/reject", {"note": "Add Run"}, 200)
    assert rejected["state"] == "rejected" and rejected["decision_note"] == "Add Run"

    second = send(money, "/label-maps", body)
    approved = send(books, f"/label-maps/{second['id']}/approve", {}, 200)
    assert (approved["version"], approved["state"]) == (2, "approved")
    assert approved["decided_by"]["user_id"] != approved["proposed_by"]["user_id"]

    # A later version from the same date supersedes it.
    third = send(money, "/label-maps", {**body, "entries": MAP[:1]})
    send(books, f"/label-maps/{third['id']}/approve", {"note": "Run is not ours"}, 200)
    states = {v["version"]: v["state"] for v in get(lead, "/label-maps")}
    assert states == {3: "approved", 2: "superseded", 1: "rejected"}

    with Session(migrated_engine) as db:
        actions = set(
            db.scalars(
                select(AuditEvent.action).where(AuditEvent.resource_type == "label_map_version")
            )
        )
    assert actions == {
        "label_map.proposed",
        "label_map.rejected",
        "label_map.approved",
        "label_map.superseded",
    }


def test_coverage_shows_what_a_map_classifies_and_what_it_flags(migrated_engine: Engine) -> None:
    w = world(migrated_engine)
    lead, monday = w["lead"], w["monday"]
    money = client_as(migrated_engine, user(migrated_engine, "money"), Role.FINANCE)
    books = client_as(migrated_engine, user(migrated_engine, "books"), Role.FINANCE)
    window = {"since": str(monday), "until": str(monday)}

    # A draft, previewed: nothing stored.
    report = send(money, "/label-maps/preview", {"entries": MAP, **window}, 200)
    assert report["version_id"] is None
    assert (report["item_minutes"], report["other_minutes"]) == (325, 90)
    assert report["minutes"] == {
        "label": 60,
        "epic_label": 120,
        "conflict": 15,
        "epic_conflict": 0,
        "epic_unclassified": 40,
        "epic_unknown": 25,
        "no_epic": 45,
        "not_read": 20,
    }
    items = {i["reference"]: (i["source"], i["minutes"]) for i in report["items"]}
    assert items == {
        "acme/web#6": ("conflict", 15),
        "acme/web#7": ("no_epic", 45),
        "acme/web#8": ("epic_unclassified", 30),
        "acme/web#11": ("epic_unknown", 25),
        "acme/web#10": ("not_read", 20),
        "acme&9": ("epic_unclassified", 10),
    }
    conflict = next(i for i in report["items"] if i["reference"] == "acme/web#6")
    assert conflict["labels"] == ["Build", "Run"]
    epics = {e["reference"]: (e["source"], e["minutes"], e["title"]) for e in report["epics"]}
    assert epics == {
        "acme&9": ("epic_unclassified", 40, "Upkeep"),
        "acme&12": ("epic_unknown", 25, None),
    }
    with_unused = send(
        money,
        "/label-maps/preview",
        {"entries": [*MAP, {"label": "Spare", "treatment": "opex"}], **window},
        200,
    )
    assert with_unused["unused"] == ["Spare"]
    # Managers see coverage but do not preview drafts.
    assert lead.post(
        f"{FIN}/label-maps/preview", json={"entries": MAP}, headers=HEADERS
    ).status_code == (403)

    # No approved map: everything with an item is flagged.
    none = get(lead, "/label-maps/coverage", **window)
    assert none["version_id"] is None and none["minutes"]["label"] == 0

    version = send(
        money,
        "/label-maps",
        {
            "entries": MAP,
            "effective_from": str(monday.replace(day=1)),
            "policy_version_id": policy_version(money),
            "rationale": "Build and run",
        },
    )
    send(books, f"/label-maps/{version['id']}/approve", {}, 200)
    in_force = get(lead, "/label-maps/coverage", **window)
    assert in_force["version_id"] == version["id"]
    assert in_force["minutes"] == report["minutes"]
    assert (
        get(lead, "/label-maps/coverage", version_id=version["id"], **window)["minutes"]
        == (report["minutes"])
    )
    assert lead.get(f"{FIN}/label-maps/coverage", params={"version_id": 999999}).status_code == 404
    assert (
        lead.get(
            f"{FIN}/label-maps/coverage", params={"since": "2026-12-01", "until": "2026-11-01"}
        ).status_code
        == 422
    )


def test_label_maps_keep_their_history(migrated_engine: Engine) -> None:
    w = world(migrated_engine)
    money = client_as(migrated_engine, user(migrated_engine, "money"), Role.FINANCE)
    version = send(
        money,
        "/label-maps",
        {
            "entries": MAP,
            "effective_from": str(w["monday"].replace(day=1)),
            "policy_version_id": policy_version(money),
            "rationale": "Build and run",
        },
    )
    for statement in (
        "UPDATE label_map_entry SET treatment = 'opex', capex_percent = 0",
        "DELETE FROM label_map_entry",
        "UPDATE label_map_version SET rationale = 'rewritten'",
        "DELETE FROM label_map_version",
    ):
        with Session(migrated_engine) as db, pytest.raises(DBAPIError):
            db.execute(text(statement))
            db.commit()
    with Session(migrated_engine) as db:
        db.execute(
            text(
                "UPDATE label_map_version SET state = 'withdrawn', decided_by = 'x',"
                " decided_at = now() WHERE id = :id"
            ),
            {"id": version["id"]},
        )
        db.commit()
        with pytest.raises(DBAPIError):
            db.execute(text("UPDATE label_map_version SET state = 'approved'"))
            db.commit()
