"""CapEx/OpEx classification (roadmap M17.2): policies with versions, proposals by engineering,
decisions by finance, project phases, which classification applies, and the review queue."""

from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session
from test_exceptions import client_as
from test_people import HEADERS, admin, connection, post, user
from test_timesheets import SHEETS, TIME, last_week
from test_timesheets import send as call

from baluarte.auth.roles import Role
from baluarte.db.models import GitLabGroup, GitLabProject, IssueContext, Observation
from baluarte.evidence.observations import payload_digest

pytestmark = [pytest.mark.db, pytest.mark.usefixtures("project_time_recorded_before_m29_3")]

FIN = "/api/v1/finance"


def send(api: TestClient, path: str, body: dict[str, Any], expected: int = 201) -> Any:
    response = api.post(f"{FIN}{path}", json=body, headers=HEADERS)
    assert response.status_code == expected, response.text
    return response.json()


def get(api: TestClient, path: str, **params: Any) -> Any:
    response = api.get(f"{FIN}{path}", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def world(engine: Engine) -> dict[str, Any]:
    """Inventory with acme/web#3 under epic acme&5 and acme/ops; a developer's approved week
    with time on the issue, on the other project and in a meeting."""
    instance_id = connection(engine)
    with Session(engine) as db:
        db.add(GitLabGroup(instance_id=instance_id, gitlab_id=4, full_path="acme", name="acme"))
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
        db.add(
            IssueContext(
                project_id=web.id,
                issue_iid=3,
                instance_id=instance_id,
                work_item_type="Issue",
                title="Checkout",
                top_type="Epic",
                top_reference="acme&5",
                top_title="Payments",
                iteration_status="ok",
                observation_id=observation.id,
            )
        )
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
        (60, "development", "acme/ops"),
        (30, "meeting", None),
    ):
        body: dict[str, Any] = {"work_date": str(monday), "minutes": minutes, "category": category}
        if reference:
            body["reference"] = reference
        call(dev, "POST", f"{TIME}/records", body, 201)
    sheet = call(dev, "POST", f"{SHEETS}/submit", {"on": str(monday)}, 200)["current"]
    call(lead, "POST", f"{SHEETS}/{sheet['id']}/approve", {}, 200)
    return {"boss": boss, "lead": lead, "monday": monday}


def test_engineering_proposes_finance_approves_and_the_most_specific_applies(
    migrated_engine: Engine,
) -> None:
    w = world(migrated_engine)
    boss, lead, monday = w["boss"], w["lead"], w["monday"]
    money = client_as(migrated_engine, user(migrated_engine, "money"), Role.FINANCE)
    books = client_as(migrated_engine, user(migrated_engine, "books"), Role.FINANCE)
    start = str(monday - timedelta(days=30))

    # Nothing classified: all approved time is pending, never CapEx.
    queue = get(money, "/classifications/queue", since=str(monday), until=str(monday))
    assert {(p["label"], p["minutes"]) for p in queue["pending"]} == {
        ("acme/web#3", 120),
        ("acme/ops", 60),
        ("meeting", 30),
    }
    assert get(lead, "/classifications/applies", reference="acme/web#3")["state"] == "pending"

    # A manager proposes; nobody approves without citing a policy version.
    web = send(
        lead,
        "/classifications",
        {
            "reference": "acme/web",
            "treatment": "capex",
            "effective_from": start,
            "rationale": "New storefront, application development stage",
        },
    )
    assert (web["state"], web["target"], web["capex_percent"]) == ("proposed", "acme/web", 100)
    assert send(
        lead,
        "/classifications",
        {"reference": "acme/web", "treatment": "opex", "effective_from": start, "rationale": "x"},
        409,
    )["detail"]["code"] == ("already_proposed")
    assert (
        send(money, f"/classifications/{web['id']}/approve", {"policy_version_id": 999999}, 422)[
            "detail"
        ]["code"]
        == "policy_version_id"
    )
    # Administrators propose but do not approve; analysts do neither.
    assert boss.post(
        f"{FIN}/classifications/{web['id']}/approve",
        json={"policy_version_id": 1},
        headers=HEADERS,
    ).status_code == (403)
    analyst = client_as(migrated_engine, user(migrated_engine, "ana"), Role.ANALYST)
    assert analyst.get(f"{FIN}/classifications").status_code == 403

    policy = send(
        money,
        "/policies",
        {
            "name": "Internal-use software",
            "body": "Capitalize application development stage costs (ASC 350-40).",
            "effective_from": "2026-01-01",
        },
    )
    v1 = policy["versions"][0]
    assert v1["version"] == 1
    assert lead.post(f"{FIN}/policies", json={}, headers=HEADERS).status_code == 403

    approved = send(
        money, f"/classifications/{web['id']}/approve", {"policy_version_id": v1["id"]}, 200
    )
    assert approved["state"] == "approved"
    assert approved["development_review"] is False

    # Finance proposes the epic as mixed; another finance user approves; never one's own.
    epic = send(
        money,
        "/classifications",
        {
            "reference": "acme&5",
            "treatment": "mixed",
            "capex_percent": 60,
            "effective_from": start,
            "rationale": "Payments: part new capability, part upkeep",
        },
    )
    assert send(
        money, f"/classifications/{epic['id']}/approve", {"policy_version_id": v1["id"]}, 403
    )
    # Changing the treatment needs a note; the proposal is kept beside the decision.
    assert (
        send(
            books,
            f"/classifications/{epic['id']}/approve",
            {"policy_version_id": v1["id"], "treatment": "mixed", "capex_percent": 50},
            422,
        )["detail"]["code"]
        == "note"
    )
    decided = send(
        books,
        f"/classifications/{epic['id']}/approve",
        {
            "policy_version_id": v1["id"],
            "treatment": "mixed",
            "capex_percent": 50,
            "note": "Half is maintenance by our estimate",
        },
        200,
    )
    assert (decided["capex_percent"], decided["proposed_capex_percent"]) == (50, 60)

    # A category marked always OpEx.
    meeting = send(
        lead,
        "/classifications",
        {
            "category": "meeting",
            "treatment": "opex",
            "always_opex": True,
            "effective_from": start,
            "rationale": "Meetings are never capitalized",
        },
    )
    send(money, f"/classifications/{meeting['id']}/approve", {"policy_version_id": v1["id"]}, 200)
    assert (
        send(
            lead,
            "/classifications",
            {
                "reference": "acme/ops",
                "treatment": "opex",
                "always_opex": True,
                "effective_from": start,
                "rationale": "x",
            },
            422,
        )["detail"]["code"]
        == "always_opex"
    )

    # The issue sits under the epic, so the epic wins over the project.
    on = str(monday)
    applied = get(lead, "/classifications/applies", reference="acme/web#3", on=on)
    assert (applied["source"], applied["treatment"], applied["capex_percent"]) == (
        "epic",
        "mixed",
        50,
    )
    assert get(lead, "/classifications/applies", reference="acme/web", on=on)["source"] == (
        "project"
    )
    assert get(lead, "/classifications/applies", category="meeting", on=on)["source"] == (
        "always_opex"
    )
    # Before the classification takes effect, nothing applies.
    early = str(monday - timedelta(days=60))
    assert get(lead, "/classifications/applies", reference="acme/web", on=early)["state"] == (
        "pending"
    )

    # The issue itself, rejected then proposed again and approved: the issue wins.
    issue = send(
        lead,
        "/classifications",
        {
            "reference": "acme/web#3",
            "treatment": "opex",
            "effective_from": start,
            "rationale": "Bug",
        },
    )
    assert send(money, f"/classifications/{issue['id']}/reject", {"note": ""}, 422)
    send(money, f"/classifications/{issue['id']}/reject", {"note": "It adds a feature"}, 200)
    issue = send(
        lead,
        "/classifications",
        {
            "reference": "acme/web#3",
            "treatment": "capex",
            "effective_from": start,
            "rationale": "Feature",
        },
    )
    send(money, f"/classifications/{issue['id']}/approve", {"policy_version_id": v1["id"]}, 200)
    assert get(lead, "/classifications/applies", reference="acme/web#3", on=on)["source"] == (
        "issue"
    )

    # Approving again for the same target and date supersedes the earlier approval.
    again = send(
        lead,
        "/classifications",
        {
            "reference": "acme/web",
            "treatment": "mixed",
            "capex_percent": 80,
            "effective_from": start,
            "rationale": "Some upkeep",
        },
    )
    send(money, f"/classifications/{again['id']}/approve", {"policy_version_id": v1["id"]}, 200)
    states = {
        c["id"]: c["state"]
        for c in get(money, "/classifications", state=["approved", "superseded"])
    }
    assert states[web["id"]] == "superseded"
    assert states[again["id"]] == "approved"

    # A preliminary phase makes the project's time OpEx, whatever the issue says.
    assert lead.post(f"{FIN}/phases", json={}, headers=HEADERS).status_code == 403
    send(
        money,
        "/phases",
        {"project": "acme/web", "phase": "preliminary", "effective_from": start, "reason": "Pilot"},
    )
    applied = get(lead, "/classifications/applies", reference="acme/web#3", on=on)
    assert (applied["source"], applied["treatment"], applied["phase"]) == (
        "phase",
        "opex",
        "preliminary",
    )
    assert send(
        money,
        "/phases",
        {"project": "acme/web", "phase": "development", "effective_from": start},
        409,
    )

    # Withdrawing: only one's own proposal.
    ops = send(
        lead,
        "/classifications",
        {"reference": "acme/ops", "treatment": "opex", "effective_from": start, "rationale": "Run"},
    )
    assert money.post(
        f"{FIN}/classifications/{ops['id']}/withdraw", headers=HEADERS
    ).status_code == (403)

    # The queue: the ops proposal waits, its time is pending, and nothing cites an old version.
    queue = get(money, "/classifications/queue", since=on, until=on)
    assert [p["id"] for p in queue["proposals"]] == [ops["id"]]
    assert [(p["label"], p["proposed_id"]) for p in queue["pending"]] == [("acme/ops", ops["id"])]
    assert queue["stale"] == []
    send(lead, f"/classifications/{ops['id']}/withdraw", {}, 200)

    # A new policy version leaves approvals citing the old one to review.
    send(
        money,
        f"/policies/{policy['id']}/versions",
        {"body": "Revised for cloud computing arrangements.", "effective_from": "2026-07-01"},
    )
    stale = get(money, "/classifications/queue", since=on, until=on)["stale"]
    assert {s["target"] for s in stale} == {"acme&5", "meeting", "acme/web#3", "acme/web"}
    assert [v["version"] for v in get(lead, "/policies")[0]["versions"]] == [2, 1]


def test_classifications_and_policies_keep_their_history(migrated_engine: Engine) -> None:
    w = world(migrated_engine)
    money = client_as(migrated_engine, user(migrated_engine, "money"), Role.FINANCE)
    policy = send(money, "/policies", {"name": "P", "body": "Text", "effective_from": "2026-01-01"})
    proposal = send(
        w["lead"],
        "/classifications",
        {
            "reference": "acme/web",
            "treatment": "capex",
            "effective_from": "2026-01-01",
            "rationale": "R",
        },
    )
    send(
        money,
        f"/classifications/{proposal['id']}/approve",
        {"policy_version_id": policy["versions"][0]["id"]},
        200,
    )
    for statement in (
        "UPDATE cost_classification SET rationale = 'changed'",
        "UPDATE cost_classification SET state = 'proposed', decided_at = NULL, decided_by = NULL",
        "DELETE FROM cost_classification",
        "UPDATE capitalization_policy_version SET body = 'changed'",
        "DELETE FROM capitalization_policy",
    ):
        with migrated_engine.connect() as connection_, pytest.raises(DBAPIError):
            connection_.execute(text(statement))
    assert date.fromisoformat(proposal["effective_from"]) == date(2026, 1, 1)
