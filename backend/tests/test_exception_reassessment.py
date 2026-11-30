"""Exceptions reassessed before they expire (roadmap M15.5b): a reassessment is a new request
citing the approved exception, decided afresh; approving it replaces the old one without a gap,
and approved exceptions ending soon are notified once to the channels, the requester and the
approver."""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import Engine, select, text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session
from test_evaluation_store import World
from test_exceptions import (  # noqa: F401  (fixtures)
    add_exception,
    audit_actions,
    client_as,
    gitlab_env,
    people,
    world,
)
from test_finding_owners import Recorder

from baluarte.auth.roles import Role
from baluarte.db.models import AppUser, GitLabProject, NotificationDelivery, PolicyException
from baluarte.notifications import delivery, events
from baluarte.notifications.settings import NotificationSettings

pytestmark = pytest.mark.db


def reassess_body(days: int = 90, **overrides: Any) -> dict[str, Any]:
    return {
        "justification": "Still a public documentation site; reviewed again by security",
        "expires_at": (datetime.now(UTC) + timedelta(days=days)).isoformat(),
        **overrides,
    }


def test_a_reassessment_is_decided_afresh_and_replaces_the_old_one_without_a_gap(
    world: World,  # noqa: F811
    people: dict[str, int],  # noqa: F811
) -> None:
    project_id = world.project(1, "public")
    old_id = add_exception(
        world, project_id, people["ana"], approver=people["bea"], expires_in=timedelta(days=5)
    )
    world.run()
    (finding,) = world.findings()
    assert (finding.state, finding.exception_id) == ("excepted", old_id)

    analyst = client_as(world.engine, people["cy"], Role.ANALYST)
    response = analyst.post(f"/api/v1/exceptions/{old_id}/reassess", json=reassess_body())
    assert response.status_code == 201, response.text
    new = response.json()
    assert (new["state"], new["reassesses_id"], new["in_force"]) == ("requested", old_id, False)
    assert new["requested_by"]["user_id"] == people["cy"]

    old = analyst.get(f"/api/v1/exceptions/{old_id}").json()
    # The old one stays in force meanwhile, and says what reassesses it.
    assert (old["state"], old["in_force"], old["expiring"]) == ("approved", True, True)
    assert old["reassessment"] == {"id": new["id"], "state": "requested"}

    # One reassessment at a time, and no fresh request beside them.
    again = analyst.post(f"/api/v1/exceptions/{old_id}/reassess", json=reassess_body())
    assert again.status_code == 409
    fresh = analyst.post(
        "/api/v1/exceptions",
        json={
            "project_gitlab_id": 1,
            "policy_name": old["policy_name"],
            "rule_id": old["rule_id"],
            **reassess_body(),
        },
    )
    assert fresh.status_code == 409

    # Its requester cannot approve it, even one who could approve others.
    own = client_as(world.engine, people["cy"], Role.ADMIN).post(
        f"/api/v1/exceptions/{new['id']}/approve", json={}
    )
    assert own.status_code == 403

    approver = client_as(world.engine, people["bea"], Role.ADMIN)
    approved = approver.post(f"/api/v1/exceptions/{new['id']}/approve", json={})
    assert approved.status_code == 200, approved.text
    assert approved.json()["in_force"] is True

    replaced = approver.get(f"/api/v1/exceptions/{old_id}").json()
    assert (replaced["state"], replaced["in_force"]) == ("replaced", False)
    assert replaced["reassessment"] == {"id": new["id"], "state": "approved"}
    assert replaced["end_note"] == f"Replaced by exception {new['id']} after reassessment"
    assert replaced["ended_by"] is None
    # The finding moved at once: it never read as open in between.
    (moved,) = world.findings()
    assert (moved.state, moved.exception_id) == ("excepted", new["id"])
    world.run()
    (kept,) = world.findings()
    assert (kept.state, kept.exception_id) == ("excepted", new["id"])
    listed = approver.get("/api/v1/exceptions?state=replaced").json()["items"]
    assert [item["id"] for item in listed] == [old_id]

    assert audit_actions(world.engine, new["id"]) == [
        "policy_exception.reassessment_requested",
        "policy_exception.approved",
    ]
    assert audit_actions(world.engine, old_id)[-1] == "policy_exception.replaced"


def test_a_rejected_reassessment_leaves_the_old_one_to_expire(
    world: World,  # noqa: F811
    people: dict[str, int],  # noqa: F811
) -> None:
    project_id = world.project(1, "public")
    old_id = add_exception(world, project_id, people["ana"], approver=people["bea"])
    requested_id = add_exception(
        world, project_id, people["ana"], state="requested", rule_id="other-rule"
    )
    analyst = client_as(world.engine, people["ana"], Role.ANALYST)
    # Only an approved exception in force can be reassessed.
    refused = analyst.post(f"/api/v1/exceptions/{requested_id}/reassess", json=reassess_body())
    assert refused.status_code == 409
    assert analyst.post("/api/v1/exceptions/999999/reassess", json=reassess_body()).status_code == (
        404
    )
    too_long = analyst.post(f"/api/v1/exceptions/{old_id}/reassess", json=reassess_body(400))
    assert too_long.status_code == 422
    auditor = client_as(world.engine, people["ana"], Role.AUDITOR)
    assert (
        auditor.post(f"/api/v1/exceptions/{old_id}/reassess", json=reassess_body()).status_code
        == 403
    )

    new = analyst.post(f"/api/v1/exceptions/{old_id}/reassess", json=reassess_body()).json()
    rejected = client_as(world.engine, people["bea"], Role.ADMIN).post(
        f"/api/v1/exceptions/{new['id']}/reject", json={"note": "Make the site private instead."}
    )
    assert rejected.status_code == 200
    old = analyst.get(f"/api/v1/exceptions/{old_id}").json()
    assert (old["state"], old["reassessment"]) == ("approved", None)
    # It may be asked again.
    again = analyst.post(f"/api/v1/exceptions/{old_id}/reassess", json=reassess_body())
    assert again.status_code == 201


def test_the_database_allows_replacement_only_by_a_waiting_reassessment(
    world: World,  # noqa: F811
    people: dict[str, int],  # noqa: F811
) -> None:
    project_id = world.project(1, "public")
    old_id = add_exception(world, project_id, people["ana"], approver=people["bea"])
    with world.engine.connect() as connection, pytest.raises(DBAPIError, match="reassessment"):
        connection.execute(
            text("UPDATE policy_exception SET state = 'replaced', ended_at = now() WHERE id = :id"),
            {"id": old_id},
        )
    # The expiry notice is recorded once; nothing else changes with it.
    with world.engine.begin() as connection:
        connection.execute(
            text("UPDATE policy_exception SET expiry_notified_at = now() WHERE id = :id"),
            {"id": old_id},
        )
    with world.engine.connect() as connection, pytest.raises(DBAPIError, match="once"):
        connection.execute(
            text("UPDATE policy_exception SET expiry_notified_at = NULL WHERE id = :id"),
            {"id": old_id},
        )
    with world.engine.connect() as connection, pytest.raises(DBAPIError, match="only with"):
        connection.execute(
            text("UPDATE policy_exception SET decision_note = 'later' WHERE id = :id"),
            {"id": old_id},
        )
    new_id = add_exception(world, project_id, people["cy"], state="requested", rule_id="other-rule")
    with world.engine.connect() as connection, pytest.raises(DBAPIError, match="cannot change"):
        connection.execute(
            text("UPDATE policy_exception SET reassesses_id = :old WHERE id = :id"),
            {"old": old_id, "id": new_id},
        )


def expiring_on(engine: Engine, notify_people: bool = True) -> None:
    settings = NotificationSettings.model_validate(
        {
            "email": {
                "enabled": True,
                "host": "smtp.example.test",
                "from_address": "baluarte@example.test",
                "recipients": ["security@example.test"],
            },
            "events": {
                "exceptions_expiring": {
                    "enabled": True,
                    "channels": ["email"],
                    "days": 14,
                    "notify_people": notify_people,
                }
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


def test_exceptions_ending_soon_are_notified_once_to_channels_requester_and_approver(
    world: World,  # noqa: F811
    people: dict[str, int],  # noqa: F811
) -> None:
    first = world.project(1, "public")
    second = world.project(2, "public")
    personal = world.project(3, "public")
    with Session(world.engine) as db:
        db.execute(
            update(GitLabProject)
            .where(GitLabProject.id == personal)
            .values(namespace_kind="user", path_with_namespace="ana-smith/notes")
        )
        db.commit()
    with Session(world.engine) as db:
        for name in ("ana", "bea"):
            db.execute(
                update(AppUser)
                .where(AppUser.id == people[name])
                .values(email=f"{name}@example.test")
            )
        db.commit()
    soon = add_exception(
        world, first, people["ana"], approver=people["bea"], expires_in=timedelta(days=5)
    )
    add_exception(
        world, second, people["ana"], approver=people["bea"], expires_in=timedelta(days=60)
    )
    own_project = add_exception(
        world, personal, people["cy"], approver=people["bea"], expires_in=timedelta(days=7)
    )
    waiting = add_exception(
        world,
        second,
        people["cy"],
        approver=people["bea"],
        expires_in=timedelta(days=3),
        rule_id="other-rule",
    )
    client_as(world.engine, people["ana"], Role.ANALYST).post(
        f"/api/v1/exceptions/{waiting}/reassess", json=reassess_body()
    )
    expiring_on(world.engine)
    morning = datetime.now(UTC).replace(hour=9)
    with Session(world.engine) as db:
        assert "exceptions_expiring" in events.due(events.load(db), morning)
        assert events.compose_expiring(db, morning, "https://baluarte.example") is not None
        db.commit()
    recorder = Recorder()
    assert delivery.deliver(world.engine, sender_factory=recorder).sent == 3
    sent = {to: message for _channel, to, message in recorder.sent}
    team = sent[("security@example.test",)]
    assert team.subject == "[Baluarte] 2 exceptions ending soon"
    # A personal project's path names its owner, so it is not shown.
    assert f"policy exception {own_project}: personal project 3" in team.text
    assert "ana-smith" not in team.text
    assert f"policy exception {soon}: platform/p1" in team.text
    assert f"/exceptions/{soon}" in team.text
    assert "reassessed" in team.text
    # The one whose reassessment waits is left out; no one is named.
    assert "other-rule" not in team.text and "Ana" not in team.text
    assert sent[("ana@example.test",)].subject == "[Baluarte] 1 exception of yours ending soon"
    assert ("bea@example.test",) in sent
    with Session(world.engine) as db:
        recipients = set(
            db.scalars(
                select(NotificationDelivery.recipient_user_id).where(
                    NotificationDelivery.channel == "owner_email"
                )
            )
        )
        assert recipients == {people["ana"], people["bea"]}
        assert db.get_one(PolicyException, soon).expiry_notified_at is not None
        # The next day: nothing new, so the key is recorded with no deliveries.
        assert events.compose_expiring(db, morning + timedelta(days=1)) is not None
        db.commit()
    assert delivery.deliver(world.engine, sender_factory=recorder).sent == 0
