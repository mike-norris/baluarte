"""Inactive privileged accounts (M32.2, ADR-0035): each privileged member's last recorded change."""

from typing import Any

import pytest
from gitlab_fake import URL
from sqlalchemy import Engine, select, text
from sqlalchemy.orm import Session
from test_change_evidence import Changes
from test_change_evidence import gitlab_env as gitlab_env  # the fixture

from baluarte.db.models import GitLabProject, Observation
from baluarte.evidence.observations import Observed, record
from baluarte.integrations.gitlab.access import MEMBERS_SOURCE
from baluarte.policy.assignments import Target, assign
from baluarte.policy.evaluation.project import providers_of
from baluarte.policy.store import save_version

pytestmark = pytest.mark.db

POLICY = """\
apiVersion: baluarte.io/v1alpha1
kind: GitLabBaseline
metadata:
  name: privileged-activity
spec:
  scope:
    groups: ["*"]
  rules:
    - id: active-month
      type: gitlab.change.privileged_active
      window_days: 30
    - id: active-day
      type: gitlab.change.privileged_active
      window_days: 1
"""


def member(username: str) -> dict[str, Any]:
    return {"username": username, "access_level": 40, "state": "active"}


def with_members(engine: Engine, *usernames: str) -> Changes:
    world = Changes(engine)
    world.collect()
    with Session(engine) as db:
        project = db.scalars(select(GitLabProject)).one()
        privileged = [member(name) for name in usernames]
        record(
            db,
            world.instance_id,
            "project_id",
            [
                Observed(
                    project.id,
                    MEMBERS_SOURCE,
                    f"/projects/{project.gitlab_id}/members/all",
                    "ok",
                    payload={
                        "total": len(privileged),
                        "privileged_count": len(privileged),
                        "by_access_level": {"40": len(privileged)},
                        "by_state": {"active": len(privileged)},
                        "privileged": privileged,
                        "inactive": [],
                    },
                )
            ],
        )
        policy = save_version(db, POLICY).policy
        instance_id = world.instance_id
        assign(
            db,
            instance_id,
            policy,
            Target(target_type="instance", target_id=instance_id, path=URL, state=None),
        )
        db.commit()
    return world


def test_an_admin_with_no_recent_activity_fails_with_their_last_activity(
    migrated_engine: Engine,
) -> None:
    # dev authored and reviewer approved changes two days ago; nobody acted as "keeper".
    world = with_members(migrated_engine, "dev", "reviewer", "keeper")
    results = world.results(world.run())

    month = results["active-month"]
    assert month.outcome == "fail"
    assert month.observed is not None
    assert [item["username"] for item in month.observed["failing"]] == ["keeper"]
    assert month.observed["failing"][0]["last_activity"] is None
    assert "keeper has no recorded activity since" in month.reason
    assert "when Baluarte's change history starts" in month.reason
    assert "2 of 3" not in month.reason and "1 of 3 privileged members" in month.reason

    day = results["active-day"]
    assert day.outcome == "fail"
    assert day.observed is not None
    dev = next(item for item in day.observed["failing"] if item["username"] == "dev")
    assert dev["last_activity"] is not None
    assert f"dev last acted on {dev['last_activity'][:10]}" in day.reason

    # The result rests on every change it read and on the members observation.
    with Session(migrated_engine) as db:
        members = db.scalars(select(Observation).where(Observation.source == MEMBERS_SOURCE)).one()
    assert month.observed["members_observation_id"] == members.id
    assert members.id in (month.observation_ids or [])


def test_everyone_active_passes(migrated_engine: Engine) -> None:
    world = with_members(migrated_engine, "dev", "reviewer")
    month = world.results(world.run())["active-month"]
    assert month.outcome == "pass"
    assert month.reason == "All 2 privileged members acted on a change in the last 30 days."


def test_a_tampered_members_observation_is_never_a_result(migrated_engine: Engine) -> None:
    world = with_members(migrated_engine, "dev", "keeper")
    with world.engine.begin() as connection:
        connection.execute(text("SET LOCAL session_replication_role = replica"))
        connection.execute(
            text(
                "UPDATE observation SET payload = jsonb_set(payload, "
                "'{privileged,1,username}', '\"reviewer\"') WHERE source = :source"
            ),
            {"source": MEMBERS_SOURCE},
        )
    month = world.results(world.run())["active-month"]
    assert month.outcome == "unknown"
    assert month.unknown_reasons == ["evidence_digest_mismatch"]


def test_the_rule_is_judged_on_every_provider() -> None:
    assert providers_of("gitlab.change.privileged_active") == ("gitlab", "github", "bitbucket")
