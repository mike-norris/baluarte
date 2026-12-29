"""Change evidence from Bitbucket Cloud (roadmap M31.4, ADR-0034).

Collection runs against the recordings of a real Free-plan workspace, with its dates moved to
the last few days so the look-back always covers them. Pipelines is off there, so runs and
deployments are checked with Bitbucket's documented shapes.
"""

import re
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from bitbucket_recording import WORKSPACE, RecordedBitbucket
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session
from test_bitbucket import RECORDING, add, collect
from test_connections import environment as environment  # the fixture
from test_github_rules import outcomes

from baluarte.db.models import CollectionRun, GitLabInstance, Observation
from baluarte.integrations.bitbucket.changes import (
    approvals_part,
    deployment_payload,
    first_parents,
    last_push_at,
    merged_at,
    pipeline_part,
)
from baluarte.integrations.gitlab.changes import CHANGE_SOURCES
from baluarte.jobs.worker import Worker
from baluarte.policy.assignments import Target, assign
from baluarte.policy.evaluation.runner import EVALUATE, evaluate
from baluarte.policy.store import save_version

RULES = """\
apiVersion: baluarte.io/v1alpha1
kind: GitLabBaseline
metadata:
  name: bitbucket-changes
spec:
  scope:
    groups: ["*"]
  rules:
    - id: reviewed
      type: gitlab.change.reviewed
      window_days: 30
    - id: pipeline
      type: gitlab.change.pipeline_passed
      window_days: 30
"""
ISO = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}")


def _times(value: Any) -> list[datetime]:
    if isinstance(value, dict):
        return [moment for item in value.values() for moment in _times(item)]
    if isinstance(value, list):
        return [moment for item in value for moment in _times(item)]
    if isinstance(value, str) and ISO.match(value):
        return [datetime.fromisoformat(value.replace("Z", "+00:00"))]
    return []


def _shift(value: Any, by: timedelta) -> Any:
    if isinstance(value, dict):
        return {key: _shift(item, by) for key, item in value.items()}
    if isinstance(value, list):
        return [_shift(item, by) for item in value]
    if isinstance(value, str) and ISO.match(value):
        return (datetime.fromisoformat(value.replace("Z", "+00:00")) + by).isoformat()
    return value


def recent(bitbucket: RecordedBitbucket) -> RecordedBitbucket:
    """The recording with its newest date moved to an hour ago."""
    newest = max(m for answer in bitbucket.answers.values() for m in _times(answer["body"]))
    by = datetime.now(UTC) - timedelta(hours=1) - newest
    for key, answer in bitbucket.answers.items():
        bitbucket.answers[key] = {**answer, "body": _shift(answer["body"], by)}
    return bitbucket


def judged(engine: Engine) -> tuple[int, RecordedBitbucket]:
    bitbucket = recent(RecordedBitbucket(RECORDING))
    connection_id = int(add(engine).json()["id"])
    with Session(engine) as db:
        instance = db.get_one(GitLabInstance, connection_id)
        target = Target(
            target_type="instance", target_id=instance.id, path=instance.base_url, state=None
        )
        assign(db, instance.id, save_version(db, RULES).policy, target)
        db.commit()
    collect(engine, bitbucket.transport, connection_id)
    assert Worker(engine, {EVALUATE: evaluate}).run_once()
    return connection_id, bitbucket


# --- without a database ------------------------------------------------------------------------


def test_a_pull_request_is_merged_when_an_update_fulfils_it() -> None:
    activity = [
        {"update": {"date": "2026-12-01T10:00:00+00:00", "changes": {}}},
        {
            "update": {
                "date": "2026-12-02T10:00:00+00:00",
                "changes": {"status": {"new": "fulfilled"}},
            }
        },
        {"approval": {"date": "2026-12-01T12:00:00+00:00", "user": {"nickname": "ana"}}},
    ]
    assert merged_at(activity) == "2026-12-02T10:00:00+00:00"
    assert merged_at(activity[:1]) is None
    # Compared as times, not text.
    mixed = [
        {"update": {"date": "2026-12-02T11:00:00+01:00", "state": "MERGED"}},
        {"update": {"date": "2026-12-02T10:30:00+00:00", "state": "MERGED"}},
    ]
    assert merged_at(mixed) == "2026-12-02T10:30:00+00:00"


def test_approvals_are_the_approving_participants_dated_by_the_activity() -> None:
    body = {
        "participants": [
            {"approved": True, "user": {"nickname": "ana"}, "participated_on": "2026-12-01T09:00Z"},
            {"approved": False, "user": {"nickname": "ben"}},
            {"approved": True, "user": {"nickname": "cy"}, "participated_on": "2026-12-01T11:00Z"},
        ]
    }
    activity = [{"approval": {"date": "2026-12-01T10:00Z", "user": {"nickname": "ana"}}}]
    part = approvals_part(body, activity, "cy")
    assert part["approved_by"] == [
        {"username": "ana", "approved_at": "2026-12-01T10:00Z"},
        {"username": "cy", "approved_at": "2026-12-01T11:00Z"},
    ]
    assert part["self_approved"] is True
    assert approvals_part(body, activity, None)["self_approved"] is None


def test_a_commits_newest_pipelines_run_is_its_pipeline() -> None:
    def run(number: int, state: str, result: str | None = None) -> dict[str, Any]:
        return {
            "build_number": number,
            "state": {"name": state, **({"result": {"name": result}} if result else {})},
            "target": {"commit": {"hash": "a" * 40}, "ref_name": "main"},
            "trigger": {"name": "PUSH"},
            "completed_on": "2026-12-01T10:00:00Z",
        }

    assert pipeline_part([]) == {"status": "none"}
    passed = pipeline_part([run(1, "COMPLETED", "FAILED"), run(2, "COMPLETED", "SUCCESSFUL")])
    assert passed["pipeline_status"] == "success" and passed["id"] == 2
    assert passed["tests_status"] == "none"
    assert pipeline_part([run(3, "IN_PROGRESS")])["pipeline_status"] == "running"
    assert pipeline_part([run(4, "COMPLETED", "STOPPED")])["pipeline_status"] == "canceled"


def test_only_successful_deployments_are_recorded() -> None:
    body = {
        "uuid": "{00000000-0000-4000-8000-000000000099}",
        "state": {
            "name": "COMPLETED",
            "status": {"name": "SUCCESSFUL"},
            "completed_on": "2026-12-01T10:00:00Z",
        },
        "environment": {"uuid": "{env}"},
        "release": {"commit": {"hash": "b" * 40}, "created_on": "2026-12-01T09:00:00Z"},
    }
    payload = deployment_payload(body, {"{env}": "Production"})
    assert payload is not None
    assert payload["environment"] == "Production" and payload["sha"] == "b" * 40
    assert payload["deployment_approvals"]["status"] == "not_supported"
    failed = {**body, "state": {"name": "COMPLETED", "status": {"name": "FAILED"}}}
    assert deployment_payload(failed, {}) is None


def test_first_parents_leave_out_a_merged_branchs_commits() -> None:
    def commit(sha: str, *parents: str) -> dict[str, Any]:
        return {"hash": sha, "parents": [{"hash": parent} for parent in parents]}

    items = [commit("m", "b", "f"), commit("f", "b"), commit("b", "a"), commit("a")]
    assert [item["hash"] for item in first_parents(items)] == ["m", "b", "a"]


# --- with a database ---------------------------------------------------------------------------


@pytest.mark.db
def test_the_recorded_changes_are_judged(migrated_engine: Engine, environment: None) -> None:
    connection_id, bitbucket = judged(migrated_engine)
    assert bitbucket.unanswered == []
    assert {r.method for r in bitbucket.requests} == {"GET"}
    with Session(migrated_engine) as db:
        run = db.scalars(
            select(CollectionRun).where(
                CollectionRun.instance_id == connection_id, CollectionRun.kind == "changes"
            )
        ).one()
        assert run.status == "succeeded", run.error
        changes = [
            row.payload
            for row in db.scalars(
                select(Observation).where(
                    Observation.instance_id == connection_id,
                    Observation.source.in_(CHANGE_SOURCES.values()),
                )
            )
        ]
    pulls = {
        (change["web_path"].split("/")[2], change["iid"]): change
        for change in changes
        if change["kind"] == "merge_request"
    }
    unreviewed = pulls[("bb-self", 1)]
    self_approved = pulls[("bb-self", 2)]
    approved = pulls[("bb-protected", 1)]
    assert unreviewed["approvals"]["approved_by"] == []
    assert self_approved["approvals"]["self_approved"] is True
    assert approved["approvals"]["self_approved"] is False
    # Short hashes are resolved to the branch's full hashes.
    assert all(len(change["merge_commit_sha"]) == 40 for change in pulls.values())
    pushes = [change for change in changes if change["kind"] == "direct_push"]
    # The branch commits a pull request brought are not direct pushes.
    assert {change["sha"] for change in pushes}.isdisjoint(
        sha for change in pulls.values() for sha in (change["sha"], change["merge_commit_sha"])
    )

    found = outcomes(migrated_engine, connection_id)
    assert found[(f"{WORKSPACE}/bb-self", "reviewed")].outcome == "fail"
    reason = found[(f"{WORKSPACE}/bb-self", "reviewed")].reason or ""
    assert "#1" in reason and "#2" in reason and "approved by its author" in reason
    assert found[(f"{WORKSPACE}/bb-protected", "reviewed")].outcome == "pass"
    # Pipelines is off: no run judged any change.
    assert found[(f"{WORKSPACE}/bb-protected", "pipeline")].outcome == "fail"
    assert all(
        row.observation_id is not None for row in found.values() if row.outcome in ("pass", "fail")
    )


def test_an_approval_before_the_last_push_is_stale() -> None:
    def update(at: str, commit: str) -> dict[str, Any]:
        return {"update": {"date": at, "source": {"commit": {"hash": commit}}}}

    body = {
        "participants": [
            {"approved": True, "user": {"nickname": "ana"}},
            {"approved": True, "user": {"nickname": "ben"}},
        ]
    }
    activity = [
        update("2026-12-29T13:55:54Z", "bbb222"),
        {"approval": {"date": "2026-12-29T13:56:30Z", "user": {"nickname": "ben"}}},
        {"approval": {"date": "2026-12-29T13:55:14Z", "user": {"nickname": "ana"}}},
        update("2026-12-29T13:54:13Z", "aaa111"),
        update("2026-12-29T13:54:13Z", "aaa111"),
    ]
    assert last_push_at(activity) == "2026-12-29T13:55:54Z"
    assert approvals_part(body, activity, "cy")["stale_by"] == ["ana"]
    # No push after the pull request opened: nothing is stale.
    assert last_push_at(activity[1:]) is None
    assert approvals_part(body, activity[1:], "cy")["stale_by"] == []
