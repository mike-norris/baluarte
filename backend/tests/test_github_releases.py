"""GitHub releases judged by the release rules (roadmap M22.4; docs/RELEASE_GOVERNANCE.md#github).

A tag pushed by one person deploys to production through an Actions workflow; the production
environment needs another person's approval. GitHub is scripted (``test_github.FakeGitHub``).
"""

from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session
from test_connections import environment as environment  # the fixture
from test_github import add, collect, github, repo

from baluarte.db.models import CollectionRun, Evaluation, GitLabInstance, Observation
from baluarte.integrations.github.changes import approvals_part, approved_at, run_of
from baluarte.integrations.github.release_protections import (
    summarise_ruleset,
    trigger_approval,
)
from baluarte.integrations.gitlab.release_protections import RELEASE_PROTECTION_SOURCE
from baluarte.jobs.worker import Worker
from baluarte.policy.assignments import Target, assign
from baluarte.policy.evaluation.runner import EVALUATE, evaluate
from baluarte.policy.store import save_version
from baluarte.releases import practices

BASELINE = """\
apiVersion: baluarte.io/v1alpha1
kind: GitLabBaseline
metadata:
  name: github-releases
spec:
  scope:
    groups: ["*"]
  rules:
    - id: releases
      type: gitlab.release.follows_practice
      window_days: 30
    - id: self-review
      type: gitlab.deployment.triggerer_cannot_approve
"""
SHA = "c" * 40
RUN_URL = "https://github.com/acme/api/actions/runs/900/job/1"


def ago(days: float) -> str:
    return (datetime.now(UTC) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")


STATUSES = [
    {"state": "success", "created_at": ago(1.0), "log_url": RUN_URL},
    {"state": "in_progress", "created_at": ago(1.01), "log_url": RUN_URL},
    {"state": "queued", "created_at": ago(1.02), "log_url": RUN_URL},
    {"state": "waiting", "created_at": ago(1.5), "log_url": RUN_URL},
]


def user(login: str) -> dict[str, Any]:
    return {"login": login, "id": 1}


def environment_body(prevent_self_review: bool = True) -> dict[str, Any]:
    return {
        "total_count": 1,
        "environments": [
            {
                "name": "production",
                "protection_rules": [
                    {
                        "type": "required_reviewers",
                        "prevent_self_review": prevent_self_review,
                        "reviewers": [{"type": "User", "reviewer": user("lin")}],
                    }
                ],
                "deployment_branch_policy": None,
            }
        ],
    }


def released(overrides: dict[str, Any] | None = None, approver: str = "lin") -> Any:
    return github(
        **{
            "GET /orgs/acme/repos": [repo(1, "api")],
            "GET /repos/acme/api/deployments": [
                {
                    "id": 80,
                    "sha": SHA,
                    "ref": "v1.0.0-release",
                    "environment": "production",
                    "created_at": ago(1.5),
                    "creator": user("ada"),
                }
            ],
            "GET /repos/acme/api/deployments/80/statuses": STATUSES,
            "GET /repos/acme/api/git/ref/tags/v1.0.0-release": {"object": {"type": "commit"}},
            "GET /repos/acme/api/actions/runs/900": {
                "id": 900,
                "event": "push",
                "head_branch": "v1.0.0-release",
                "actor": user("ada"),
                "triggering_actor": user("ada"),
                "created_at": ago(1.5),
                "run_attempt": 1,
            },
            "GET /repos/acme/api/actions/runs/900/approvals": [
                {
                    "state": "approved",
                    "user": user(approver),
                    "comment": "Looks good",
                    "environments": [{"name": "production"}],
                }
            ],
            "GET /repos/acme/api/releases/tags/v1.0.0-release": {
                "tag_name": "v1.0.0-release",
                "name": "v1.0.0",
                "body": "First release.",
                "author": user("ada"),
                "created_at": ago(1.5),
                "published_at": ago(0.9),
                "prerelease": False,
                "assets": [],
            },
            "GET /repos/acme/api/rulesets": [
                {"id": 5, "target": "tag", "enforcement": "active", "source_type": "Repository"}
            ],
            "GET /repos/acme/api/rulesets/5": {
                "id": 5,
                "target": "tag",
                "enforcement": "active",
                "source_type": "Repository",
                "conditions": {"ref_name": {"include": ["refs/tags/*-release"], "exclude": []}},
                "rules": [{"type": "creation"}, {"type": "update"}, {"type": "deletion"}],
            },
            "GET /repos/acme/api/environments": environment_body(),
            **(overrides or {}),
        }
    )


def collected_and_evaluated(engine: Engine, fake: Any, practice: bool = True) -> int:
    connection_id = int(add(engine).json()["id"])
    with Session(engine) as db:
        instance = db.get_one(GitLabInstance, connection_id)
        root = Target(
            target_type="instance", target_id=instance.id, path=instance.base_url, state=None
        )
        assign(db, instance.id, save_version(db, BASELINE).policy, root)
        if practice:
            found = practices.create(
                db,
                "tag-releases",
                "release_tag",
                {"require_merge_request_review": False},
                None,
                "t",
            )
            practices.assign(db, instance, found, root, "test")
        db.commit()
    collect(engine, fake, connection_id)
    assert Worker(engine, {EVALUATE: evaluate}).run_once()
    return connection_id


def results(engine: Engine, connection_id: int) -> dict[str, Evaluation]:
    with Session(engine) as db:
        rows = db.scalars(select(Evaluation).where(Evaluation.instance_id == connection_id)).all()
        for row in rows:
            db.expunge(row)
        return {row.rule_id: row for row in rows}


def deployment_payload(engine: Engine) -> dict[str, Any]:
    with Session(engine) as db:
        return next(
            row.payload
            for row in db.scalars(select(Observation))
            if isinstance(row.payload, dict) and row.payload.get("kind") == "deployment"
        )


def test_the_run_and_approval_time_come_from_the_statuses() -> None:
    assert run_of(STATUSES) == 900
    assert run_of([{"state": "success", "log_url": "https://deploy.example.test/1"}]) is None
    # Approved when the deployment left waiting: the queued status.
    assert approved_at(STATUSES) == STATUSES[2]["created_at"]
    assert approved_at([{"state": "success", "created_at": ago(1)}]) is None
    part = approvals_part(
        [
            {"state": "approved", "user": user("lin"), "environments": [{"name": "staging"}]},
            {"state": "approved", "user": user("kim"), "environments": [{"name": "production"}]},
        ],
        "production",
        STATUSES,
    )
    # Only the reviews of the deployment's environment count.
    assert [a["username"] for a in part["approvals"]] == ["kim"]
    assert part["created_at_source"] == "deployment_status"


def test_tag_rulesets_and_self_review_are_summarised() -> None:
    body = {
        "id": 7,
        "target": "tag",
        "enforcement": "active",
        "conditions": {"ref_name": {"include": ["~ALL"], "exclude": ["refs/tags/tmp-*"]}},
        "rules": [{"type": "deletion"}, {"type": "required_signatures"}],
    }
    assert [(i["name"], i["exclude"], i["rules"]) for i in summarise_ruleset(body)] == [
        ("*", ["tmp-*"], ["deletion"])
    ]
    # Not enforced, or restricting nothing about the tag itself: no protection.
    assert summarise_ruleset({**body, "enforcement": "evaluate"}) == []
    assert summarise_ruleset({**body, "rules": [{"type": "required_signatures"}]}) == []
    envs = {
        "status": "ok",
        "items": [
            {"name": "production", "required_approval_count": 1, "prevent_self_review": False},
            {"name": "staging", "required_approval_count": 0, "prevent_self_review": None},
        ],
    }
    assert trigger_approval(envs, ["production"])["allowed"] is True
    assert trigger_approval(envs, ["staging"])["allowed"] is None
    assert trigger_approval({"status": "forbidden", "error": "no"}, ["production"]) == {
        "status": "forbidden",
        "error": "no",
    }


@pytest.mark.db
def test_a_tag_release_approved_by_someone_else_passes(
    migrated_engine: Engine, environment: None
) -> None:
    fake = released()
    connection_id = collected_and_evaluated(migrated_engine, fake)
    assert {r.method for r in fake.requests} == {"GET"}
    with Session(migrated_engine) as db:
        run = db.scalars(
            select(CollectionRun).where(
                CollectionRun.instance_id == connection_id, CollectionRun.kind == "changes"
            )
        ).one()
    assert run.status == "succeeded", run.error
    payload = deployment_payload(migrated_engine)
    assert payload["tag"] is True
    assert payload["deployer"] == "ada"
    assert payload["pipeline_id"] == 900
    assert payload["trigger"]["user"] == "ada"
    assert payload["deployment_approvals"]["approvals"][0]["username"] == "lin"
    assert payload["release"]["name"] == "v1.0.0"

    found = results(migrated_engine, connection_id)
    assert found["releases"].outcome == "pass", found["releases"].reason
    assert found["self-review"].outcome == "pass", found["self-review"].reason
    with Session(migrated_engine) as db:
        sources = {
            db.get_one(Observation, i).source for i in found["releases"].observation_ids or []
        }
    assert RELEASE_PROTECTION_SOURCE in sources


@pytest.mark.db
def test_a_pusher_approving_their_own_release_fails(
    migrated_engine: Engine, environment: None
) -> None:
    fake = released({"GET /repos/acme/api/environments": environment_body(False)}, approver="ada")
    connection_id = collected_and_evaluated(migrated_engine, fake)
    found = results(migrated_engine, connection_id)
    assert found["releases"].outcome == "fail"
    assert "approved by ada, who started the release" in (found["releases"].reason or "")
    assert found["self-review"].outcome == "fail"
    assert "Prevent self-review is off" in (found["self-review"].reason or "")


@pytest.mark.db
def test_an_unprotected_tag_fails(migrated_engine: Engine, environment: None) -> None:
    fake = released({"GET /repos/acme/api/rulesets": []})
    connection_id = collected_and_evaluated(migrated_engine, fake)
    found = results(migrated_engine, connection_id)
    assert found["releases"].outcome == "fail"
    assert "the tag v1.0.0-release of" in (found["releases"].reason or "")


@pytest.mark.db
def test_a_plan_without_tag_rulesets_leaves_the_release_unknown(
    migrated_engine: Engine, environment: None
) -> None:
    upgrade = httpx.Response(
        403,
        json={
            "message": "Upgrade to GitHub Pro or make this repository public to enable this "
            "feature."
        },
    )
    fake = released({"GET /repos/acme/api/rulesets": lambda _: upgrade})
    connection_id = collected_and_evaluated(migrated_engine, fake)
    with Session(migrated_engine) as db:
        run = db.scalars(
            select(CollectionRun).where(
                CollectionRun.instance_id == connection_id, CollectionRun.kind == "changes"
            )
        ).one()
    # A plan refusal is an answer, not a failed read.
    assert run.status == "succeeded", run.error
    found = results(migrated_engine, connection_id)
    assert found["releases"].outcome == "unknown"
    assert "does not offer tag rulesets" in (found["releases"].reason or "")


@pytest.mark.db
def test_without_reviewers_self_review_is_unsupported(
    migrated_engine: Engine, environment: None
) -> None:
    fake = released({"GET /repos/acme/api/environments": {"total_count": 0, "environments": []}})
    connection_id = collected_and_evaluated(migrated_engine, fake)
    found = results(migrated_engine, connection_id)
    assert found["self-review"].outcome == "unsupported"
    assert "requires reviewers" in (found["self-review"].reason or "")
