"""People for time capture (roadmap M16.1): records kept by administrators, provider links
confirmed (never automatic), the source of record from a date, and time approvers."""

import os
from datetime import UTC, date, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from gitlab_fake import URL
from sqlalchemy import Engine, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session
from test_exceptions import client_as

from baluarte import people
from baluarte.auth.roles import Role
from baluarte.db.models import (
    AppUser,
    AuditEvent,
    GitLabProject,
    Observation,
    PersonSource,
    TimeEntry,
)
from baluarte.evidence.observations import payload_digest
from baluarte.integrations.gitlab.instances import instance_for

pytestmark = pytest.mark.db

PEOPLE = "/api/v1/people"
HEADERS = {"X-CSRF-Token": "csrf"}


def user(
    engine: Engine, name: str, *, issuer: str = "https://idp.example", username: str | None = None
) -> int:
    with Session(engine) as db:
        row = AppUser(issuer=issuer, subject=name, display_name=name.title(), username=username)
        db.add(row)
        db.commit()
        return row.id


def connection(engine: Engine) -> int:
    with Session(engine) as db:
        instance = instance_for(db, URL)
        db.commit()
        return instance.id


def admin(engine: Engine, user_id: int) -> TestClient:
    return client_as(engine, user_id, Role.ADMIN)


def post(api: TestClient, path: str, body: dict[str, Any], expected: int = 201) -> Any:
    response = api.post(f"{PEOPLE}{path}", json=body, headers=HEADERS)
    assert response.status_code == expected, response.text
    return response.json()


def test_an_administrator_keeps_a_person_with_links_source_and_approvers(
    migrated_engine: Engine,
) -> None:
    boss = user(migrated_engine, "boss")
    dev = user(migrated_engine, "dev")
    backup = user(migrated_engine, "backup")
    conn = connection(migrated_engine)
    api = admin(migrated_engine, boss)

    person = post(
        api, "", {"display_name": "Dev One", "time_zone": "Europe/Madrid", "user_id": dev}
    )
    assert person["user"]["user_id"] == dev
    assert person["source"] == "provider"
    assert person["identities"] == person["approvers"] == []

    person = post(api, f"/{person['id']}/identities", {"connection_id": conn, "username": "@Dev1"})
    [link] = person["identities"]
    assert link["username"] == "Dev1"
    assert link["confirmed_by"]["user_id"] == boss
    # The same username in any case is someone's already.
    other = post(api, "", {"display_name": "Someone Else"})
    refused = post(
        api, f"/{other['id']}/identities", {"connection_id": conn, "username": "dev1"}, 409
    )
    assert refused["detail"]["code"] == "linked_elsewhere"

    person = post(
        api,
        f"/{person['id']}/sources",
        {"source": "baluarte", "effective_from": "2026-01-01", "reason": "Uses timers"},
    )
    assert person["source"] == "baluarte"
    person = post(
        api, f"/{person['id']}/sources", {"source": "provider", "effective_from": "2099-01-01"}
    )
    assert person["source"] == "baluarte"
    assert [s["source"] for s in person["sources"]] == ["baluarte", "provider"]

    person = post(api, f"/{person['id']}/approvers", {"user_id": boss})
    person = post(api, f"/{person['id']}/approvers", {"user_id": backup, "role": "backup"})
    assert {(a["role"], a["approver"]["user_id"]) for a in person["approvers"]} == {
        ("primary", boss),
        ("backup", backup),
    }
    # Nobody approves their own time; primary and backup differ.
    assert post(api, f"/{person['id']}/approvers", {"user_id": dev}, 409)["detail"]["code"] == (
        "own_approver"
    )
    assert (
        post(api, f"/{person['id']}/approvers", {"user_id": boss, "role": "backup"}, 409)["detail"][
            "code"
        ]
        == "same_approver"
    )
    # Replacing the primary ends the old assignment, kept as history.
    person = post(api, f"/{person['id']}/approvers", {"user_id": user(migrated_engine, "new")})
    assert sum(1 for a in person["approvers"] if a["ended_at"] is None) == 2
    assert sum(1 for a in person["approvers"] if a["ended_at"] is not None) == 1

    # The person reads their own record; the approver sees whom they approve.
    mine = client_as(migrated_engine, dev, Role.ANALYST).get(f"{PEOPLE}/me").json()
    assert mine["person"]["id"] == person["id"]
    assert client_as(migrated_engine, backup, Role.ANALYST).get(f"{PEOPLE}/me").json() == {
        "person": None,
        "approves": [person["id"]],
    }

    with Session(migrated_engine) as db:
        actions = set(
            db.scalars(select(AuditEvent.action).where(AuditEvent.action.like("person.%")))
        )
    assert actions == {
        "person.created",
        "person.linked",
        "person.source_set",
        "person.approver_assigned",
        "person.approver_ended",
    }


def test_only_administrators_manage_people(migrated_engine: Engine) -> None:
    analyst = user(migrated_engine, "analyst")
    api = client_as(migrated_engine, analyst, Role.ANALYST)
    assert api.get(PEOPLE).status_code == 403
    assert api.post(PEOPLE, json={"display_name": "X"}, headers=HEADERS).status_code == 403
    assert api.get(f"{PEOPLE}/suggestions").status_code == 403


def test_bad_input_is_refused(migrated_engine: Engine) -> None:
    api = admin(migrated_engine, user(migrated_engine, "boss"))
    assert (
        post(api, "", {"display_name": "X", "time_zone": "Mars/Base"}, 422)["detail"]["code"]
        == "time_zone"
    )
    assert post(api, "", {"display_name": "X", "user_id": 9999}, 409)["detail"]["code"] == (
        "unknown_user"
    )
    taken = user(migrated_engine, "taken")
    post(api, "", {"display_name": "One", "user_id": taken})
    assert post(api, "", {"display_name": "Two", "user_id": taken}, 409)["detail"]["code"] == (
        "user_taken"
    )
    person = post(api, "", {"display_name": "Three"})
    assert (
        post(api, f"/{person['id']}/identities", {"connection_id": 9999, "username": "x"}, 409)[
            "detail"
        ]["code"]
        == "unknown_connection"
    )
    assert api.get(f"{PEOPLE}/9999").status_code == 404


def test_people_are_deactivated_and_links_ended_never_deleted(migrated_engine: Engine) -> None:
    api = admin(migrated_engine, user(migrated_engine, "boss"))
    conn = connection(migrated_engine)
    person = post(api, "", {"display_name": "Leaver"})
    person = post(api, f"/{person['id']}/identities", {"connection_id": conn, "username": "leaver"})
    link_id = person["identities"][0]["id"]
    person = post(api, f"/{person['id']}/identities/{link_id}/end", {}, 200)
    assert person["identities"][0]["ended_at"] is not None
    assert post(api, f"/{person['id']}/identities/{link_id}/end", {}, 409)["detail"]["code"] == (
        "already_ended"
    )
    response = api.patch(f"{PEOPLE}/{person['id']}", json={"active": False}, headers=HEADERS)
    assert response.json()["active"] is False
    assert api.get(PEOPLE).json()["items"] == []
    assert len(api.get(PEOPLE, params={"state": "all"}).json()["items"]) == 1
    # The username is free again once the link ended.
    other = post(api, "", {"display_name": "Successor"})
    post(api, f"/{other['id']}/identities", {"connection_id": conn, "username": "leaver"})

    for statement in (
        "DELETE FROM person",
        "DELETE FROM person_identity",
        "UPDATE person_identity SET username = 'x'",
        "UPDATE person_source SET source = 'baluarte'",
        "UPDATE person SET created_by = 'x'",
    ):
        with pytest.raises(DBAPIError), migrated_engine.begin() as db:
            if "person_source" in statement:
                db.execute(
                    text(
                        "INSERT INTO person_source (person_id, source, effective_from, set_by) "
                        "VALUES (:p, 'provider', '2026-01-01', 'x')"
                    ),
                    {"p": person["id"]},
                )
            db.execute(text(statement))


def test_source_on_uses_the_latest_row_on_or_before_the_day() -> None:
    rows = [
        PersonSource(id=1, source="baluarte", effective_from=date(2026, 3, 1)),
        PersonSource(id=2, source="provider", effective_from=date(2026, 6, 1)),
        PersonSource(id=3, source="baluarte", effective_from=date(2026, 6, 1)),
    ]
    assert people.source_on(rows, date(2026, 2, 28)) == "provider"
    assert people.source_on(rows, date(2026, 3, 1)) == "baluarte"
    # Two set for the same day: the later one wins.
    assert people.source_on(rows, date(2026, 7, 1)) == "baluarte"


def test_suggestions_offer_sign_ins_and_unattributed_time_without_linking(
    migrated_engine: Engine,
) -> None:
    conn = connection(migrated_engine)
    host = URL.rstrip("/")
    signed = user(migrated_engine, "signed", issuer=host, username="signed")
    user(migrated_engine, "elsewhere", issuer="https://other.example", username="elsewhere")
    with Session(migrated_engine) as db:
        project = GitLabProject(
            instance_id=conn,
            gitlab_id=100,
            namespace_gitlab_id=4,
            namespace_kind="group",
            path_with_namespace="acme/web",
            name="web",
            visibility="private",
            state="active",
            default_branch="main",
        )
        db.add(project)
        db.flush()
        observation = Observation(
            instance_id=conn,
            project_id=project.id,
            source="test",
            collected_at=datetime.now(UTC),
            collection_status="ok",
            payload={},
            payload_digest=payload_digest({}),
        )
        db.add(observation)
        db.flush()
        for username, seconds in (("signed", 3600), ("ghost", 1800), ("ghost", 600)):
            db.add(
                TimeEntry(
                    instance_id=conn,
                    project_id=project.id,
                    timelog_id=f"gid://gitlab/Timelog/{os.urandom(6).hex()}",
                    username=username,
                    user_name=username.title(),
                    spent_at=datetime.now(UTC),
                    seconds=seconds,
                    labels=[],
                    observation_id=observation.id,
                )
            )
        db.commit()

    api = admin(migrated_engine, user(migrated_engine, "boss"))
    found = api.get(f"{PEOPLE}/suggestions").json()
    [suggested] = found["sign_ins"]
    assert suggested["user"]["user_id"] == signed
    assert suggested["username"] == "signed"
    assert suggested["time_entries"] == 1
    assert [(u["username"], u["time_entries"], u["seconds"]) for u in found["unattributed"]] == [
        ("ghost", 2, 2400),
        ("signed", 1, 3600),
    ]
    # Nothing was linked by suggesting it.
    assert api.get(PEOPLE).json()["items"] == []
    with Session(migrated_engine) as db:
        assert people.owner_of(db, conn, "signed") is None

    person = post(api, "", {"display_name": "Signed", "user_id": signed})
    post(api, f"/{person['id']}/identities", {"connection_id": conn, "username": "SIGNED"})
    found = api.get(f"{PEOPLE}/suggestions").json()
    assert found["sign_ins"] == []
    assert [u["username"] for u in found["unattributed"]] == ["ghost"]
    with Session(migrated_engine) as db:
        assert people.owner_of(db, conn, "signed") == person["id"]
