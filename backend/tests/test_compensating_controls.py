"""Compensating controls (M32.3, ADR-0035): an own control linked to a rule the provider cannot
judge turns the rule's unsupported results into compensated while the control covers it."""

import csv
import io
import zipfile
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session
from test_change_evidence import package, period
from test_control_mapping import BRANCH, VISIBILITY, WHY, analyst, auditor, controls
from test_control_mapping import gitlab_env as gitlab_env  # the fixture
from test_control_mapping import world as world  # the fixture
from test_evaluation_store import World

from baluarte.controls import own, reviews
from baluarte.db.models import AuditEvent
from baluarte.evidence import verify as verify_tool

pytestmark = pytest.mark.db

OWN = "/api/v1/own-controls"
BASELINE = "default-gitlab-baseline"
RULE = "default-branch-protected"
LINK = {"policy_name": BASELINE, "rule_id": RULE, "justification": WHY}


def setup(world: World, second: str = "private") -> tuple[int, int]:
    """Two projects whose branch protection the provider cannot report; the covering control
    is met by visibility, the other is decided by branch protection alone."""
    world.project(1, "private")
    world.project(2, second)
    world.run()
    with world.engine.begin() as connection:
        # Results are immutable; stand in for a provider plan that cannot report the setting.
        connection.execute(text("SET LOCAL session_replication_role = replica"))
        connection.execute(
            text(
                "UPDATE evaluation SET outcome = 'unsupported', unknown_reasons = '{}' "
                "WHERE rule_id = :rule"
            ),
            {"rule": RULE},
        )
    client = analyst(world.engine)
    covering = client.post(
        OWN,
        json={
            "key": "BR-01",
            "name": "Releases are reviewed by hand",
            "rule_types": [VISIBILITY],
            "justification": WHY,
        },
    )
    branch = client.post(
        OWN,
        json={
            "key": "BR-02",
            "name": "Default branches are protected",
            "rule_types": [BRANCH],
            "justification": WHY,
        },
    )
    assert covering.status_code == branch.status_code == 201, covering.text
    ids = {c["key"]: c["id"] for c in auditor(world.engine).get(OWN).json()["controls"]}
    return ids["BR-01"], ids["BR-02"]


def detail(engine: Engine, control_id: int) -> dict[str, Any]:
    response = auditor(engine).get(f"{OWN}/{control_id}")
    assert response.status_code == 200, response.text
    return response.json()


def link(engine: Engine, control_id: int, **body: Any) -> Any:
    return analyst(engine).post(f"{OWN}/{control_id}/compensates", json={**LINK, **body})


def branch_rule(engine: Engine, control_id: int) -> dict[str, Any]:
    [rule] = detail(engine, control_id)["rules"]
    return rule


def actions(engine: Engine) -> list[str]:
    with Session(engine) as db:
        return list(
            db.scalars(
                select(AuditEvent.action)
                .where(AuditEvent.action.like("compensating_control.%"))
                .order_by(AuditEvent.id)
            )
        )


def test_a_met_control_compensates_and_ending_the_link_makes_it_unknown_again(
    world: World,
) -> None:
    covering, branch = setup(world)
    assert detail(world.engine, branch)["status"] == "unknown"

    linked = link(world.engine, covering)

    assert linked.status_code == 201, linked.text
    found = detail(world.engine, branch)
    assert found["status"] == "met"
    assert found["counts"]["compensated"] == 2
    assert found["counts"]["unknown"] == 0
    rule = found["rules"][0]
    assert rule["compensation"]["key"] == "BR-01"
    assert rule["compensation"]["covered"] is True
    framework = [
        c
        for c in controls(world.engine).values()
        if BRANCH in [m["rule_type"] for m in c["mapped"]]
    ]
    assert framework
    assert all(c["counts"]["compensated"] == 2 for c in framework)
    assert detail(world.engine, covering)["compensates"][0]["rule_id"] == RULE

    ended = analyst(world.engine).post(f"/api/v1/compensating-controls/{linked.json()['id']}/end")

    assert ended.status_code == 200, ended.text
    assert ended.json()["ended_by"]["actor"] == "user:1"
    again = detail(world.engine, branch)
    assert again["status"] == "unknown"
    assert again["counts"]["compensated"] == 0
    assert again["rules"][0]["compensation"] is None
    assert actions(world.engine) == ["compensating_control.linked", "compensating_control.ended"]
    repeat = analyst(world.engine).post(f"/api/v1/compensating-controls/{linked.json()['id']}/end")
    assert repeat.status_code == 409


def test_a_control_that_is_not_met_leaves_the_results_unknown(world: World) -> None:
    covering, branch = setup(world, second="public")
    assert link(world.engine, covering).status_code == 201

    rule = branch_rule(world.engine, branch)

    assert rule["counts"]["unknown"] == 2
    assert rule["counts"]["compensated"] == 0
    assert rule["compensation"]["covered"] is False
    assert rule["compensation"]["reason"] == "it is not met"
    assert detail(world.engine, branch)["status"] == "unknown"


def test_an_overdue_review_of_the_control_leaves_the_results_unknown(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    covering, branch = setup(world)
    assert link(world.engine, covering).status_code == 201
    real = reviews.standing

    def overdue(db: Session, control_id: int, today: Any) -> reviews.Standing:
        period = reviews.Period(today.replace(day=1), today.replace(day=1), "quarterly")
        late = reviews.PeriodStatus(period, "overdue", (), ())
        return replace(real(db, control_id, today), periods=[late])

    monkeypatch.setattr(own.reviews, "standing", overdue)

    rule = branch_rule(world.engine, branch)

    assert rule["compensation"]["covered"] is False
    assert rule["compensation"]["reason"].endswith("is overdue")
    assert detail(world.engine, branch)["status"] == "unknown"


def test_links_are_checked_policy_write_and_end_only(world: World) -> None:
    covering, _ = setup(world)

    assert link(world.engine, covering, rule_id="no-such-rule").status_code == 409
    assert link(world.engine, covering, policy_name="no-such-baseline").status_code == 409
    assert link(world.engine, 999).status_code == 404
    assert link(world.engine, covering, justification="short").status_code == 422
    forbidden = auditor(world.engine).post(f"{OWN}/{covering}/compensates", json=LINK)
    assert forbidden.status_code == 403
    assert link(world.engine, covering).status_code == 201
    taken = link(world.engine, covering)
    assert taken.status_code == 409
    assert "already has a compensating control" in taken.json()["detail"]["message"]

    def refused(statement: str) -> None:
        with world.engine.begin() as connection, pytest.raises(DBAPIError):
            connection.execute(text(statement))

    refused("UPDATE compensating_control SET justification = 'Something else entirely here.'")
    refused("DELETE FROM compensating_control")


def test_audit_packages_list_links_with_their_coverage(world: World, tmp_path: Path) -> None:
    covering, _ = setup(world)
    assert link(world.engine, covering).status_code == 201

    response = package(world.engine, **period(), sample={"size": 1, "seed": 7})

    assert response.status_code == 200, response.text
    archive = zipfile.ZipFile(io.BytesIO(response.content))
    [row] = csv.DictReader(io.StringIO(archive.read("compensating_controls.csv").decode()))
    assert (row["own_control_key"], row["rule_id"], row["covered"]) == ("BR-01", RULE, "true")
    assert row["compensated_results"] == "2"
    assert "compensating_controls.csv" in archive.read("README.txt").decode()
    stored = tmp_path / "package.zip"
    stored.write_bytes(response.content)
    report, _ = verify_tool.verify(str(stored))
    assert report.failures == []
