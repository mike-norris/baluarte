"""Work item search (roadmap M21.3): find what a form names by its words, from what was read."""

from typing import Any

import pytest
import test_policy_changes
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session
from test_sandbox_seed import NOW, sandbox_db

from baluarte import workitems, workspaces
from baluarte.auth.roles import Role
from baluarte.db.models import GitLabProject, IssueContext, Observation, Workspace
from baluarte.sandbox.seed import seed
from baluarte.timecapture import records

pytestmark = pytest.mark.db

__all__ = ["sandbox_db"]


def search(engine: Engine, *roles: Role, **params: Any) -> list[dict[str, Any]]:
    response = test_policy_changes.client(engine, 1, *(roles or (Role.ANALYST,))).get(
        "/api/v1/work-items", params=params
    )
    assert response.status_code == 200, response.text
    items: list[dict[str, Any]] = response.json()["items"]
    return items


@pytest.fixture
def seeded(sandbox_db: Engine) -> Engine:
    assert seed(sandbox_db, NOW) is not None
    return sandbox_db


def test_issues_are_found_by_their_words_or_reference(seeded: Engine) -> None:
    found = search(seeded, q="rotate database")
    assert found[0] == {
        "kind": "issue",
        "reference": "tidewater/platform/api#204",
        "title": "Change request: rotate database credentials",
        "container": "tidewater/platform/api",
        "state": "opened",
        "type": None,
    }
    # A reference typed in full comes first, and a partial one still finds it.
    exact = search(seeded, q="tidewater/platform/api#204")
    assert exact[0]["reference"] == "tidewater/platform/api#204"
    assert "tidewater/platform/api#204" in {i["reference"] for i in search(seeded, q="api#20")}
    # Wildcards are matched literally.
    assert search(seeded, q="%") == []


def test_kinds_limit_the_search_and_each_reference_resolves(seeded: Engine) -> None:
    for kind in ("project", "issue", "merge_request"):
        items = search(seeded, kind=kind, limit=5)
        assert items, kind
        assert {i["kind"] for i in items} == {kind}
        with Session(seeded) as db:
            # What a form sends resolves exactly as a typed reference does.
            target = records.resolve(db, items[0]["reference"])
            assert target.kind == kind
    assert len(search(seeded, kind=["project", "issue"], limit=3)) == 3
    merge_requests = search(seeded, kind="merge_request", limit=2)
    assert all(i["title"] is None and "!" in i["reference"] for i in merge_requests)


def test_epics_come_from_issues_ancestors_as_group_references(seeded: Engine) -> None:
    with Session(seeded) as db:
        project = db.scalars(
            select(GitLabProject).where(
                GitLabProject.path_with_namespace == "tidewater/platform/api"
            )
        ).one()
        observation = db.scalars(
            select(Observation.id).where(Observation.instance_id == project.instance_id).limit(1)
        ).one()
        db.add(
            IssueContext(
                project_id=project.id,
                issue_iid=204,
                instance_id=project.instance_id,
                work_item_type="Issue",
                title="Change request: rotate database credentials",
                top_type="Epic",
                top_reference="tidewater#7",
                top_title="Payments revamp",
                iteration_status="ok",
                observation_id=observation,
            )
        )
        db.commit()

    epics = search(seeded, q="revamp")
    assert epics == [
        {
            "kind": "epic",
            "reference": "tidewater&7",
            "title": "Payments revamp",
            "container": "tidewater",
            "state": None,
            "type": "Epic",
        }
    ]
    # The issue's type, once read, comes with it.
    assert search(seeded, q="rotate database")[0]["type"] == "Issue"
    with Session(seeded) as db:
        assert records.resolve(db, "tidewater&7").kind == "epic"


def test_another_workspace_finds_nothing_and_reading_needs_inventory(seeded: Engine) -> None:
    with Session(seeded) as db:
        other = Workspace(slug="other", name="Other")
        db.add(other)
        db.commit()
        workspaces.use(db, other.id)
        assert workitems.search(db, "rotate") == []
        assert workitems.search(db, None, limit=50) == []
    response = test_policy_changes.client(seeded, 1).get("/api/v1/work-items")
    assert response.status_code == 403
