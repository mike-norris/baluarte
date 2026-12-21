"""Previewing a draft baseline (roadmap M27.4): which projects it would fail, stored nowhere."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from gitlab_fake import TOKEN, URL, FakeGitLab, paged, project
from gitlab_fake import settings as fake_settings
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session
from test_policies_api import client_as

from baluarte.auth.roles import Role
from baluarte.db.models import Evaluation, EvaluationRun, Policy
from baluarte.integrations.gitlab.client import GitLabClient
from baluarte.integrations.gitlab.projects import discover_projects
from baluarte.integrations.gitlab.runs import finish_run, start_run

pytestmark = pytest.mark.db

PREVIEW = "/api/v1/policies/preview"
DRAFT = """\
apiVersion: baluarte.io/v1alpha1
kind: GitLabBaseline
metadata:
  name: draft
spec:
  scope:
    groups: [{scope}]
  rules:
    - id: not-public
      type: gitlab.project.visibility
      allowed: [private, internal]
"""


@pytest.fixture
def projects(
    migrated_engine: Engine, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> Iterator[Engine]:
    token = tmp_path / "gitlab-token"
    token.write_text(TOKEN)
    monkeypatch.setenv("BALUARTE_GITLAB_URL", URL)
    monkeypatch.setenv("BALUARTE_GITLAB_TOKEN_FILE", str(token))
    monkeypatch.delenv("BALUARTE_GITLAB_TOKEN", raising=False)
    fake = FakeGitLab()
    fake.set(
        "/projects",
        paged(
            "/projects",
            [
                [
                    project(10, "platform/api", 1, visibility="internal"),
                    project(11, "platform/web", 1, visibility="private"),
                    project(12, "ops/tool", 2, visibility="public"),
                    project(13, "ops/old", 2, visibility="public", archived=True),
                ]
            ],
        ),
    )
    run_id = start_run(migrated_engine, URL, "projects", None)
    discover_projects(GitLabClient(fake_settings(), transport=fake.transport), migrated_engine, URL)
    finish_run(migrated_engine, run_id, "succeeded", seen=4)
    yield migrated_engine


def test_a_draft_is_judged_against_the_collected_projects_and_stored_nowhere(
    projects: Engine,
) -> None:
    api = client_as(projects, Role.ANALYST)

    response = api.post(
        PREVIEW, json={"source_yaml": DRAFT.format(scope='"*"')}, headers={"X-CSRF-Token": "csrf"}
    )

    assert response.status_code == 200, response.text
    found = response.json()
    # The archived project is not judged.
    assert (found["in_scope"], found["judged"]) == (3, 3)
    assert found["by_verdict"] == {"fail": 1, "unknown": 0, "pass": 2}
    assert found["failing"] == [{"gitlab_id": 12, "path": "ops/tool", "rule_ids": ["not-public"]}]
    assert found["rules"] == [{"rule_id": "not-public", "fail": 1, "unknown": 0, "passed": 2}]
    with Session(projects) as db:
        assert db.scalar(select(func.count()).select_from(Policy)) == 0
        assert db.scalar(select(func.count()).select_from(EvaluationRun)) == 0
        assert db.scalar(select(func.count()).select_from(Evaluation)) == 0


def test_the_draft_s_scope_narrows_the_projects(projects: Engine) -> None:
    found = (
        client_as(projects, Role.ANALYST)
        .post(
            PREVIEW,
            json={"source_yaml": DRAFT.format(scope="platform")},
            headers={"X-CSRF-Token": "csrf"},
        )
        .json()
    )

    assert (found["in_scope"], found["by_verdict"]["fail"], found["failing"]) == (2, 0, [])


def test_an_invalid_draft_is_refused_and_previewing_needs_policy_write(projects: Engine) -> None:
    invalid = client_as(projects, Role.ANALYST).post(
        PREVIEW,
        json={"source_yaml": DRAFT.format(scope='"*"').replace("internal", "secret")},
        headers={"X-CSRF-Token": "csrf"},
    )
    assert invalid.status_code == 422
    assert invalid.json()["detail"]["errors"][0]["path"] == "spec.rules[0].allowed[1]"

    forbidden = client_as(projects, Role.AUDITOR).post(
        PREVIEW, json={"source_yaml": DRAFT.format(scope='"*"')}, headers={"X-CSRF-Token": "csrf"}
    )
    assert forbidden.status_code == 403
