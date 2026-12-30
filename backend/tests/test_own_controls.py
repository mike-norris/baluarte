"""The organization's own controls (M27.3): versions, review of what counts as met, status from
their rule types, and the framework crosswalk that never changes the status."""

from typing import Any

import pytest
from sqlalchemy import Engine, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session
from test_control_mapping import (
    VISIBILITY,
    WHY,
    analyst,
    auditor,
    codes,
    in_days,
    require_review,
)
from test_control_mapping import gitlab_env as gitlab_env  # the fixture
from test_control_mapping import world as world  # the fixture
from test_evaluation_store import World

from baluarte.db.models import AppUser, AuditEvent

pytestmark = pytest.mark.db

OWN = "/api/v1/own-controls"
REVIEWED = {
    "key": "AC-01",
    "name": "Code is visible only to its team",
    "owner": "Head of Engineering",
    "frequency": "quarterly",
    "framework_controls": [{"framework": "soc2", "control_id": "CC6.1"}],
}


def own_controls(engine: Engine) -> dict[str, dict[str, Any]]:
    response = auditor(engine).get(OWN)
    assert response.status_code == 200, response.text
    return {c["key"]: c for c in response.json()["controls"]}


def add(engine: Engine, user_id: int = 1, **body: Any) -> Any:
    return analyst(engine, user_id).post(OWN, json={**REVIEWED, **body})


def actions(engine: Engine) -> list[str]:
    with Session(engine) as db:
        return list(
            db.scalars(
                select(AuditEvent.action)
                .where(AuditEvent.action.like("own_control.%"))
                .order_by(AuditEvent.id)
            )
        )


def test_an_own_control_is_met_by_its_rule_types_not_its_framework_controls(
    world: World,
) -> None:
    world.project(1, "public")
    world.project(2, "private")
    world.run()

    described = add(world.engine)
    ruled = add(
        world.engine,
        key="AC-02",
        name="Visibility is limited",
        rule_types=[VISIBILITY],
        justification=WHY,
    )

    assert described.status_code == 201, described.text
    assert ruled.json()["self_approved"] is True
    found = own_controls(world.engine)
    assert found["AC-01"]["status"] == "not_covered"
    assert found["AC-01"]["version"]["framework_controls"][0]["title"].startswith("Logical")
    assert found["AC-02"]["status"] == "not_met"
    assert found["AC-02"]["counts"] == {
        "pass": 1,
        "fail": 1,
        "unknown": 0,
        "excepted": 0,
        "compensated": 0,
        "unsupported": 0,
        "projects": 2,
    }
    assert actions(world.engine) == ["own_control.changed", "own_control.changed"]


def test_ids_are_unique_and_unknown_rules_or_controls_are_refused(world: World) -> None:
    add(world.engine)

    taken = add(world.engine)
    unknown = add(
        world.engine,
        key="AC-09",
        rule_types=["gitlab.nothing"],
        framework_controls=[{"framework": "soc2", "control_id": "CC99"}],
        justification=WHY,
    )
    unjustified = add(world.engine, key="AC-10", rule_types=[VISIBILITY])

    assert codes(taken) == ["key_taken"]
    assert codes(unknown) == ["rule_type_unknown", "framework_control_unknown"]
    assert codes(unjustified) == ["justification_required"]


def test_with_review_what_counts_as_met_waits_but_the_wording_does_not(world: World) -> None:
    require_review(world.engine)
    world.project(1, "public")
    world.run()

    proposed = add(world.engine, rule_types=[VISIBILITY], justification=WHY).json()
    before = own_controls(world.engine)["AC-01"]
    control_id = before["id"]
    renamed = analyst(world.engine, 1).post(
        f"{OWN}/{control_id}/versions", json={**REVIEWED, "name": "Renamed"}
    )
    mine = analyst(world.engine, 1).post(f"{OWN}/versions/{proposed['id']}/approve", json={})
    approved = analyst(world.engine, 2).post(
        f"{OWN}/versions/{proposed['id']}/approve", json={"note": "Agreed"}
    )

    assert (proposed["state"], proposed["version"]) == ("proposed", 2)
    assert (before["status"], before["version"]["version"]) == ("not_covered", 1)
    assert before["pending"]["id"] == proposed["id"]
    assert codes(renamed) == ["pending"]
    assert mine.status_code == 403
    assert approved.json()["state"] == "active", approved.text
    after = own_controls(world.engine)["AC-01"]
    assert (after["status"], after["pending"]) == ("not_met", None)

    wording = analyst(world.engine, 1).post(
        f"{OWN}/{control_id}/versions",
        json={**REVIEWED, "name": "Renamed", "rule_types": [VISIBILITY]},
    )
    assert wording.json()["state"] == "active", wording.text
    assert wording.json()["self_approved"] is False
    detail = auditor(world.engine).get(f"{OWN}/{control_id}").json()
    assert [(v["version"], v["state"]) for v in detail["versions"]] == [
        (3, "active"),
        (2, "superseded"),
        (1, "superseded"),
    ]
    assert detail["rules"][0]["rule_type"] == VISIBILITY
    assert actions(world.engine) == [
        "own_control.changed",
        "own_control.changed",
        "own_control.approved",
        "own_control.changed",
    ]


def test_rejecting_keeps_the_version_in_force(world: World) -> None:
    require_review(world.engine)
    add(world.engine)
    control_id = own_controls(world.engine)["AC-01"]["id"]
    proposed = (
        analyst(world.engine, 1)
        .post(
            f"{OWN}/{control_id}/versions",
            json={
                **REVIEWED,
                "status_kind": "not_applicable",
                "review_by": in_days(30),
                "justification": WHY,
            },
        )
        .json()
    )

    rejected = analyst(world.engine, 2).post(
        f"{OWN}/versions/{proposed['id']}/reject", json={"note": "Still in scope"}
    )

    assert rejected.json()["state"] == "rejected"
    assert own_controls(world.engine)["AC-01"]["status"] == "not_covered"


def test_met_elsewhere_needs_evidence_and_a_review_date_and_retired_controls_leave(
    world: World,
) -> None:
    add(world.engine)
    control_id = own_controls(world.engine)["AC-01"]["id"]

    def revise(**body: Any) -> Any:
        return analyst(world.engine).post(
            f"{OWN}/{control_id}/versions", json={**REVIEWED, "justification": WHY, **body}
        )

    assert codes(revise(status_kind="manual", review_by=in_days(30))) == ["evidence_ref_required"]
    assert codes(
        revise(status_kind="manual", evidence_ref="SharePoint", review_by=in_days(400))
    ) == ["review_by_too_far"]
    assert (
        revise(status_kind="manual", evidence_ref="SharePoint", review_by=in_days(30)).status_code
        == 201
    )
    assert own_controls(world.engine)["AC-01"]["status"] == "manual"
    unchanged = analyst(world.engine).post(
        f"{OWN}/{control_id}/versions",
        json={
            **REVIEWED,
            "status_kind": "manual",
            "evidence_ref": "SharePoint",
            "review_by": in_days(30),
        },
    )
    assert codes(unchanged) == ["unchanged"]

    assert revise(retired=True).status_code == 201
    assert "AC-01" not in own_controls(world.engine)
    assert auditor(world.engine).get(f"{OWN}/{control_id}").json()["version"]["retired"] is True


def test_reading_needs_findings_read_and_changing_needs_policy_write(world: World) -> None:
    assert auditor(world.engine).get(OWN).status_code == 200
    assert auditor(world.engine).post(OWN, json=REVIEWED).status_code == 403


def test_the_triggers_keep_controls_and_versions_append_only(world: World) -> None:
    version_id = add(world.engine).json()["id"]

    def refused(statement: str) -> None:
        with world.engine.begin() as connection, pytest.raises(DBAPIError):
            connection.execute(text(statement), {"id": version_id})

    refused("DELETE FROM own_control_version WHERE id = :id")
    refused("UPDATE own_control_version SET name = 'x' WHERE id = :id")
    refused("UPDATE own_control_version SET state = 'proposed' WHERE id = :id")
    owner = "(SELECT control_id FROM own_control_version WHERE id = :id)"
    refused(f"UPDATE own_control SET key = 'x' WHERE id = {owner}")  # noqa: S608
    refused(f"DELETE FROM own_control WHERE id = {owner}")  # noqa: S608


def person(engine: Engine, name: str) -> int:
    with Session(engine) as db:
        row = AppUser(issuer="https://idp.example.test", subject=name, display_name=name)
        db.add(row)
        db.commit()
        return row.id


def test_an_accountable_person_is_a_known_account_and_changes_at_once(world: World) -> None:
    require_review(world.engine)
    riley = person(world.engine, "Riley Moss")
    unknown = add(world.engine, accountable_user_id=riley + 1000)
    first = add(world.engine, accountable_user_id=riley).json()
    control_id = own_controls(world.engine)["AC-01"]["id"]
    cleared = analyst(world.engine, 1).post(f"{OWN}/{control_id}/versions", json=REVIEWED)

    assert codes(unknown) == ["accountable_unknown"]
    assert first["accountable"] == {"user_id": riley, "display_name": "Riley Moss"}
    assert (cleared.json()["state"], cleared.json()["accountable"]) == ("active", None)
    assert cleared.json()["self_approved"] is False
    with Session(world.engine) as db:
        details = db.scalars(
            select(AuditEvent.details).where(AuditEvent.action == "own_control.changed")
        ).all()
    assert [d["accountable_user_id"] for d in details] == [riley, None]

    with world.engine.begin() as connection, pytest.raises(DBAPIError):
        connection.execute(
            text("UPDATE own_control_version SET accountable_user_id = NULL WHERE id = :id"),
            {"id": first["id"]},
        )


# Import --------------------------------------------------------------------------------------

IMPORT = f"{OWN}/import"


def imported(engine: Engine, controls: list[dict[str, Any]], **body: Any) -> Any:
    return analyst(engine).post(IMPORT, json={"controls": controls, **body})


def test_reading_a_spreadsheet_returns_its_rows_and_stores_nothing(world: World) -> None:
    response = analyst(world.engine).post(
        f"{IMPORT}/read",
        params={"filename": "controls.csv"},
        content=b"ID,Name\nAC-01,Visible code\n",
        headers={"Content-Type": "application/octet-stream"},
    )
    unreadable = analyst(world.engine).post(
        f"{IMPORT}/read",
        params={"filename": "controls.xls"},
        content=b"\xd0\xcf\x11\xe0",
        headers={"Content-Type": "application/octet-stream"},
    )

    assert response.status_code == 200, response.text
    assert response.json() == {"rows": [["ID", "Name"], ["AC-01", "Visible code"]]}
    assert unreadable.status_code == 422
    assert (
        auditor(world.engine).post(f"{IMPORT}/read", params={"filename": "c.csv"}).status_code
        == 403
    )


def test_an_import_adds_new_ids_changes_others_and_leaves_the_same_alone(world: World) -> None:
    world.project(1, "public")
    world.run()
    assert add(world.engine).status_code == 201
    same: dict[str, Any] = {**REVIEWED}
    renamed: dict[str, Any] = {**REVIEWED, "key": "AC-02", "name": "Old name"}
    assert add(world.engine, **renamed).status_code == 201

    dry = imported(
        world.engine,
        [
            same,
            {**renamed, "name": "New name"},
            {"key": "AC-03", "name": "Ruled", "rule_types": [VISIBILITY]},
        ],
        justification=WHY,
        dry_run=True,
    )
    assert dry.status_code == 200, dry.text
    assert own_controls(world.engine).keys() == {"AC-01", "AC-02"}

    response = imported(
        world.engine,
        [
            same,
            {**renamed, "name": "New name"},
            {"key": "AC-03", "name": "Ruled", "rule_types": [VISIBILITY]},
        ],
        justification=WHY,
    )

    assert response.status_code == 200, response.text
    assert response.json() == dry.json() | {"applied": True}
    assert [
        (r["key"], r["action"], r["changes_met"], r["state"]) for r in response.json()["rows"]
    ] == [
        ("AC-01", "unchanged", False, None),
        ("AC-02", "change", False, "active"),
        ("AC-03", "add", True, "active"),
    ]
    found = own_controls(world.engine)
    assert found["AC-02"]["version"]["name"] == "New name"
    assert found["AC-02"]["version"]["justification"] is None
    assert found["AC-03"]["version"]["justification"] == WHY
    assert found["AC-03"]["status"] == "not_met"


def test_an_import_with_any_conflict_changes_nothing_and_names_every_row(world: World) -> None:
    rows: list[dict[str, Any]] = [
        {"key": "AC-01", "name": "Fine"},
        {"key": "AC-02", "name": "Twice"},
        {"key": "AC-02", "name": "Twice again"},
        {"key": "AC-03", "name": "Ruled", "rule_types": [VISIBILITY]},
        {"key": "AC-04", "name": "Unknown", "rule_types": ["gitlab.nothing"]},
    ]

    response = imported(world.engine, rows)

    assert response.status_code == 409
    detail = response.json()["detail"]
    assert detail["code"] == "import_refused"
    assert [(r["key"], [c["code"] for c in r["reasons"]]) for r in detail["rows"]] == [
        ("AC-01", []),
        ("AC-02", ["key_repeated"]),
        ("AC-02", ["key_repeated"]),
        ("AC-03", ["justification_required"]),
        ("AC-04", ["rule_type_unknown", "justification_required"]),
    ]
    assert own_controls(world.engine) == {}
    assert actions(world.engine) == []


def test_with_review_imported_rules_wait_and_pending_controls_are_refused(world: World) -> None:
    require_review(world.engine)

    first = imported(
        world.engine,
        [{"key": "AC-01", "name": "Ruled", "rule_types": [VISIBILITY]}],
        justification=WHY,
    )
    again = imported(
        world.engine,
        [{"key": "AC-01", "name": "Renamed", "rule_types": [VISIBILITY]}],
        justification=WHY,
    )

    assert first.json()["rows"][0]["state"] == "proposed"
    assert own_controls(world.engine)["AC-01"]["pending"]["rule_types"] == [VISIBILITY]
    assert again.status_code == 409
    assert again.json()["detail"]["rows"][0]["reasons"][0]["code"] == "pending"
