"""Baluarte's GitHub reads against recordings of a real organization (roadmap M22.1).

The recordings come from ``test_record_the_test_organization``, which runs only when
``BALUARTE_RECORD_GITHUB`` names the organization to read, through the GitHub CLI's own login.
Every other test here replays them offline.
"""

import os
import re

import httpx
import pytest
from github_recording import ORGANIZATION, GhCliTransport, RecordedGitHub, redact, save
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session
from test_connections import client_as
from test_connections import environment as environment  # the fixture
from test_github import add
from test_github_rules import BASELINE, outcomes
from test_issue_register import add_rule

from baluarte.auth.roles import Role
from baluarte.db.models import CollectionRun, GitLabInstance, GitLabProject, Observation
from baluarte.integrations.github.jobs import (
    COLLECT,
    COLLECT_ISSUES,
    make_collect,
    make_collect_issues,
)
from baluarte.jobs.worker import Worker
from baluarte.policy.assignments import Target, assign
from baluarte.policy.evaluation.runner import EVALUATE, evaluate
from baluarte.policy.store import save_version

pytestmark = pytest.mark.db

RECORDING = "organization"


def _collect_all(engine: Engine, transport: httpx.BaseTransport, organization: str) -> int:
    added = add(engine, organization=organization, name="Recorded organization")
    assert added.status_code == 201, added.text
    connection_id = int(added.json()["id"])
    http = client_as(engine, Role.ADMIN)
    queued = http.post(
        f"/api/v1/connections/{connection_id}/collect", headers={"X-CSRF-Token": "csrf"}
    )
    assert queued.status_code == 202, queued.text
    assert Worker(engine, {COLLECT: make_collect(transport)}).run_once()
    # A register rule on the bug label, so issues are read too.
    add_rule(engine, labels=["type::bug"])
    assert Worker(engine, {COLLECT_ISSUES: make_collect_issues(transport)}).run_once()
    return connection_id


@pytest.mark.skipif(
    not os.environ.get("BALUARTE_RECORD_GITHUB"),
    reason="records a real organization; set BALUARTE_RECORD_GITHUB to its login",
)
def test_record_the_test_organization(migrated_engine: Engine, environment: None) -> None:
    organization = os.environ["BALUARTE_RECORD_GITHUB"]
    transport = GhCliTransport()
    _collect_all(migrated_engine, transport, organization)
    recordings = redact(transport.exchanges, organization)
    path = save(recordings, RECORDING)
    text = path.read_text()
    assert organization not in text
    assert (
        re.findall(
            r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+",
            text.replace("@example.invalid", "").replace("noreply@github.com", ""),
        )
        == []
    )


def test_the_recorded_organization_is_read_without_gaps(
    migrated_engine: Engine, environment: None
) -> None:
    github = RecordedGitHub(RECORDING)
    connection_id = _collect_all(migrated_engine, github.transport, ORGANIZATION)
    assert github.unanswered == []
    assert {r.method for r in github.requests} == {"GET"}
    with Session(migrated_engine) as db:
        instance = db.get_one(GitLabInstance, connection_id)
        assert (instance.capability_snapshot or {}).get("status") == "ok"
        repos = {
            r.path_with_namespace: r.visibility
            for r in db.scalars(
                select(GitLabProject).where(GitLabProject.instance_id == instance.id)
            )
        }
        assert repos == {
            f"{ORGANIZATION}/beta-classic": "public",
            f"{ORGANIZATION}/beta-ruleset": "public",
            f"{ORGANIZATION}/beta-open": "public",
            f"{ORGANIZATION}/beta-private": "private",
        }
        # The pulls listing leaves out who merged; it is read from each pull request.
        mergers = {
            row.payload.get("iid"): row.payload.get("merged_by")
            for row in db.scalars(select(Observation))
            if isinstance(row.payload, dict) and row.payload.get("kind") == "merge_request"
        }
        assert mergers == {1: "member-1", 3: "member-1"}
        failed = [
            (r.kind, r.status, r.error)
            for r in db.scalars(select(CollectionRun))
            if r.status not in {"succeeded", "partial"}
        ]
        assert failed == []


def test_the_shared_baseline_on_the_recorded_organization(
    migrated_engine: Engine, environment: None
) -> None:
    github = RecordedGitHub(RECORDING)
    connection_id = _collect_all(migrated_engine, github.transport, ORGANIZATION)
    with Session(migrated_engine) as db:
        instance = db.get_one(GitLabInstance, connection_id)
        policy = save_version(db, BASELINE).policy
        target = Target(
            target_type="instance", target_id=instance.id, path=instance.base_url, state=None
        )
        assign(db, instance.id, policy, target)
        db.commit()
    assert Worker(migrated_engine, {EVALUATE: evaluate}).run_once()
    table = {
        (path.removeprefix(f"{ORGANIZATION}/"), rule): row.outcome
        for (path, rule), row in outcomes(migrated_engine, connection_id).items()
    }
    # As the organization is set up: public repositories fail private-only; classic protection
    # and a ruleset both protect the default branch; one required review is not two; the
    # organization does not require two-factor authentication; a free plan cannot protect a
    # private repository, so its protection is unsupported, never a pass or a fail.
    assert table == {
        ("beta-classic", "private-only"): "fail",
        ("beta-classic", "protected"): "pass",
        ("beta-classic", "two-reviews"): "fail",
        ("beta-classic", "no-override"): "unsupported",
        ("beta-classic", "two-factor"): "fail",
        ("beta-classic", "few-maintainers"): "unsupported",
        ("beta-ruleset", "private-only"): "fail",
        ("beta-ruleset", "protected"): "pass",
        ("beta-ruleset", "two-reviews"): "fail",
        ("beta-ruleset", "no-override"): "unsupported",
        ("beta-ruleset", "two-factor"): "fail",
        ("beta-ruleset", "few-maintainers"): "unsupported",
        ("beta-open", "private-only"): "fail",
        ("beta-open", "protected"): "fail",
        ("beta-open", "two-reviews"): "fail",
        ("beta-open", "no-override"): "unsupported",
        ("beta-open", "two-factor"): "fail",
        ("beta-open", "few-maintainers"): "unsupported",
        ("beta-private", "private-only"): "pass",
        ("beta-private", "protected"): "unsupported",
        ("beta-private", "two-reviews"): "unsupported",
        ("beta-private", "no-override"): "unsupported",
        ("beta-private", "two-factor"): "fail",
        ("beta-private", "few-maintainers"): "unsupported",
    }
