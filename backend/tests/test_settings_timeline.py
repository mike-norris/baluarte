"""The settings timeline (M32.2, ADR-0035): changes between two collections of a repository."""

from collections.abc import Iterator
from datetime import datetime
from typing import Any

import httpx
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session
from test_connections import client_as
from test_connections import environment as environment  # the fixture
from test_github_rules import collected_and_evaluated, organization

from baluarte import workspaces
from baluarte.auth.dependencies import database
from baluarte.auth.roles import Role
from baluarte.connections import payload_for
from baluarte.db.models import CollectionRun, Finding, WebhookDelivery
from baluarte.evidence.timeline import differences
from baluarte.integrations.github.branches import BRANCH_SOURCE
from baluarte.integrations.github.jobs import COLLECT, make_collect
from baluarte.jobs import queue
from baluarte.jobs.worker import Worker
from baluarte.policy.evaluation.runner import EVALUATE, evaluate


def timeline_of(engine: Engine, connection_id: int, gitlab_id: int) -> list[dict[str, Any]]:
    client = client_as(engine, Role.AUDITOR)

    def on_github() -> Iterator[Session]:
        with Session(engine, expire_on_commit=False) as db:
            workspaces.use(db, workspaces.default_workspace_id(db), connection_id)
            yield db

    client.app.dependency_overrides[database] = on_github  # type: ignore[attr-defined]
    answer = client.get(f"/api/v1/gitlab/projects/{gitlab_id}/settings-timeline")
    assert answer.status_code == 200, answer.text
    return list(answer.json()["items"])


def test_a_removed_protection_shows_between_two_collections_and_opens_a_finding(
    migrated_engine: Engine, environment: None
) -> None:
    fake = organization()
    connection_id = collected_and_evaluated(migrated_engine, fake)
    assert timeline_of(migrated_engine, connection_id, 1) == []
    # A collection that reads the same settings stores nothing new.
    with Session(migrated_engine) as db:
        queue.enqueue(db, COLLECT, "unchanged-read", payload_for(connection_id))
        db.commit()
    assert Worker(migrated_engine, {COLLECT: make_collect(fake.transport)}).run_once()
    assert timeline_of(migrated_engine, connection_id, 1) == []

    # Someone removes api's classic protection; a webhook says the repository changed.
    fake.routes["GET /repos/acme/api/branches/main/protection"] = lambda _: httpx.Response(
        404, json={"message": "Branch not protected"}
    )
    with Session(migrated_engine) as db:
        db.add(
            WebhookDelivery(
                instance_id=connection_id,
                delivery_id="d-1",
                event="branch_protection_rule",
                action="deleted",
                repository_id=1,
                body_sha256="0" * 64,
                status="processed",
            )
        )
        queue.enqueue(db, COLLECT, "second-read", payload_for(connection_id))
        db.commit()
    assert Worker(migrated_engine, {COLLECT: make_collect(fake.transport)}).run_once()
    assert Worker(migrated_engine, {EVALUATE: evaluate}).run_once()

    items = timeline_of(migrated_engine, connection_id, 1)
    assert [item["source"] for item in items] == [BRANCH_SOURCE]
    change = items[0]
    with Session(migrated_engine) as db:
        _, unchanged, last = db.scalars(
            select(CollectionRun.started_at)
            .where(CollectionRun.instance_id == connection_id, CollectionRun.kind == "projects")
            .order_by(CollectionRun.started_at)
        ).all()
        opened = db.scalars(
            select(Finding.rule_id).where(Finding.state == "open", Finding.project_id.is_not(None))
        ).all()
    # Between the collection that last read the protection and the one that saw it gone.
    assert datetime.fromisoformat(change["last_seen_at"]) == unchanged
    assert datetime.fromisoformat(change["seen_at"]) > last
    assert change["before_digest"] != change["after_digest"]
    assert {"path": "protected", "before": "true", "after": "false"} in change["differences"]
    assert [d["event"] for d in change["deliveries"]] == ["branch_protection_rule"]
    assert "protected" in opened
    # Nothing else changed on the other repositories.
    assert timeline_of(migrated_engine, connection_id, 2) == []


def test_differences_list_each_changed_leaf() -> None:
    found = differences(
        {"a": 1, "b": {"c": True, "d": [1]}, "gone": "x"},
        {"a": 1, "b": {"c": False, "d": [1, 2]}, "new": None},
    )
    assert [(d.path, d.before, d.after) for d in found] == [
        ("b.c", "true", "false"),
        ("b.d", "[1]", "[1, 2]"),
        ("gone", '"x"', None),
        ("new", None, "null"),
    ]
