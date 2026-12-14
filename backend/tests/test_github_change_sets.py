"""Change sets built for GitHub repositories (M25.2, ADR-0028, docs/GITHUB_CHANGE_SETS.md).

Protection and approvals are changed only through Baluarte's own ruleset, so a branch covered by
classic protection or another ruleset is ``manual``; topics are written ``key-value``. GitHub is
scripted; building a set reads stored evidence only.
"""

from typing import Any
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import Engine
from sqlalchemy.orm import Session
from test_connections import environment as environment  # the fixture
from test_github import repo
from test_github_fixes import NAME, GitHub, World, no_network  # noqa: F401

from baluarte.integrations.github.jobs import COLLECT, make_collect
from baluarte.jobs import queue
from baluarte.jobs.worker import Worker
from baluarte.templates import github

pytestmark = pytest.mark.db

SETS = "/api/v1/template-change-sets"
API, WEB, LEGACY = "acme/api", "acme/web", "acme/legacy"


def create(world: World, **body: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "title": "Tighten the organization",
        "rationale": "Align the organization's repositories with the service template.",
        "selection": {"projects": [API, WEB, LEGACY]},
        **body,
    }
    response = world.ana.post(SETS, json=payload)
    assert response.status_code == 201, response.text
    result: dict[str, Any] = response.json()
    return result


def by_path(body: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {target["project"]["path"]: target for target in body["document"]["targets"]}


def skips(target: dict[str, Any]) -> dict[str, str]:
    return {skip["key"]: skip["code"] for skip in target["skipped"]}


def recollect(world: World) -> None:
    """Collect again now, with a job of its own (a manual collection is one per minute)."""
    with Session(world.engine) as db:
        queue.enqueue(
            db, COLLECT, f"test-recollect-{uuid4()}", {"connection_id": world.connection_id}
        )
        db.commit()
    assert Worker(world.engine, {COLLECT: make_collect(world.github.transport)}).run_once()


@pytest.fixture
def world(migrated_engine: Engine, environment: None) -> World:
    return World(migrated_engine)


SETTINGS = {"default_branch_protected": True, "merge_requests": {"min_approvals": 3}}


def test_protection_is_changed_only_where_baluartes_ruleset_would_decide(world: World) -> None:
    targets = by_path(create(world, settings=SETTINGS))

    web = {c["key"]: (c["before"], c["after"]) for c in targets[WEB]["changes"]}
    assert web == {
        "default_branch_protected": (False, True),
        "merge_requests.min_approvals": (0, 3),
    }
    # Classic protection covers api's branch: Baluarte leaves it to people.
    api = targets[API]
    assert skips(api) == {"merge_requests.min_approvals": "manual"}
    assert "Classic branch protection covers main" in api["skipped"][0]["reason"]
    # A private repository on GitHub Free has no branch rules at all.
    assert set(skips(targets[LEGACY]).values()) == {"unsupported"}


def test_another_ruleset_makes_protection_manual_but_baluartes_own_does_not(
    world: World,
) -> None:
    world.github.rulesets = [
        {"id": 41, "name": "team rules", "rules": [{"type": "deletion"}]},
    ]
    recollect(world)
    web = by_path(create(world, settings={**SETTINGS, "visibility": "private"}))[WEB]
    # Already protected by the other ruleset, so only visibility changes.
    assert [c["key"] for c in web["changes"]] == ["visibility"]
    assert web["unchanged"] == ["default_branch_protected"]
    assert skips(web) == {"merge_requests.min_approvals": "manual"}
    assert "team rules" in web["skipped"][0]["reason"]

    world.github.rulesets = [
        {"id": 42, "name": NAME, "rules": [{"type": "deletion"}, {"type": "pull_request"}]},
    ]
    recollect(world)
    web = by_path(create(world, settings=SETTINGS))[WEB]
    assert [c["key"] for c in web["changes"]] == ["merge_requests.min_approvals"]
    assert web["skipped"] == []


def test_tags_become_github_topics_written_key_value(world: World) -> None:
    world.github.fake.routes["GET /orgs/acme/repos"] = [
        repo(1, "api", topics=["team-payments"]),
        repo(2, "web", visibility="public", topics=["docs", "team-old", "tier-2"]),
        repo(3, "legacy", topics=[]),
    ]
    world.github.fake.routes["GET /repos/acme/web"] = lambda _: httpx.Response(
        200, json=repo(2, "web", visibility="public", topics=["docs", "team-old", "tier-2"])
    )
    recollect(world)
    for key, value, target in (
        ("team", "payments", 1),
        ("team", "web", 2),
        ("tier", "3", 2),
        ("team", "pay_roll", 3),
    ):
        tag = world.ana.post("/api/v1/tags", json={"key": key, "value": value}).json()
        assigned = world.ana.post(
            f"/api/v1/tags/{tag['id']}/assign",
            json={"targets": [{"type": "project", "gitlab_id": target}]},
        )
        assert assigned.status_code == 200, assigned.text

    body = create(world, topics={"keys": ["team"]})
    targets = by_path(body)
    assert targets[API]["unchanged"] == ["topics"]
    web = targets[WEB]["changes"][0]
    # Only team topics are managed: team-old goes, docs and tier-2 stay although tier=3 is tagged.
    assert (web["before"], web["after"]) == (
        ["docs", "team-old", "tier-2"],
        ["docs", "team-web", "tier-2"],
    )
    # An underscore is not allowed in a GitHub topic, so that tag is not written.
    legacy = targets[LEGACY]["skipped"][0]
    assert (legacy["code"], "team=pay_roll" in legacy["reason"]) == ("unsupported", True)


def test_github_topics() -> None:
    assert github.topic_of("team", "payments") == "team-payments"
    assert github.topic_of("team", "v1.2") is None
    assert github.topic_of("team", "x" * 50) is None
    assert github.managed("team-web", ["team"])
    assert not github.managed("teams-web", ["team"])


def test_code_scanning_is_left_to_people_and_the_other_features_still_change(
    world: World,
) -> None:
    reported = {
        name: {"status": "disabled"}
        for name in (
            "secret_scanning",
            "secret_scanning_push_protection",
            "dependabot_security_updates",
        )
    }
    world.github.fake.routes["GET /repos/acme/web"] = lambda _: httpx.Response(
        200, json=repo(2, "web", visibility="public", security_and_analysis=reported)
    )
    recollect(world)
    body = create(
        world,
        selection={"projects": [WEB]},
        settings={"security_features": ["secret_scanning", "code_scanning"]},
    )
    web = by_path(body)[WEB]
    change = web["changes"][0]
    assert (change["key"], change["before"], change["after"]) == (
        "security_features",
        [],
        ["secret_scanning"],
    )
    assert skips(web) == {"security_features": "manual"}
    assert web["skipped"][0]["reason"] == github.CODE_SCANNING_MANUAL
