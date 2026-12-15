"""Label plans on GitHub (M25.4, ADR-0028, docs/GITHUB_CHANGE_SETS.md).

Each repository is its own root: a plan creates labels on it and recolours or renames them in
place, written with a token for that repository with Issues write and read back with the
collection token. GitHub is scripted; nothing here reaches github.com.
"""

import json
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session
from test_connections import environment as environment  # the fixture
from test_github_fixes import as_user, make_app
from test_github_security_labels import collected_and_evaluated, organization

from baluarte.api.v1.connections import github_transport
from baluarte.auth.roles import Role
from baluarte.db.models import CollectionJob, GitLabInstance, LabelPlan
from baluarte.integrations.github.capabilities import LABEL_PROBE
from baluarte.integrations.github.client import LABEL_PERMISSIONS
from baluarte.integrations.gitlab.jobs import GITHUB_COLLECT
from baluarte.jobs.worker import Worker
from baluarte.labels.plans import APPLY_LABEL_PLAN, make_apply_label_plan

pytestmark = pytest.mark.db

PLANS = "/api/v1/labels/plans"
GRANTED = {"administration": "read", "issues": "write", "metadata": "read"}


class Labels:
    """acme/web's labels as state: ``bug`` has the wrong colour and ``docs`` is missing."""

    def __init__(self) -> None:
        self.labels = [{"id": 3, "name": "bug", "color": "ffffff", "description": None}]
        self.minted: list[Any] = []
        self.refuse: int | None = None
        self.fake = organization(
            **{
                "GET /app/installations/88": {"id": 88, "permissions": GRANTED},
                "POST /app/installations/88/access_tokens": self.mint,
                "GET /repos/acme/web/labels": lambda _: httpx.Response(200, json=self.labels),
                "POST /repos/acme/web/labels": self.create,
                "PATCH /repos/acme/web/labels/bug": self.update,
            }
        )

    def mint(self, request: httpx.Request) -> httpx.Response:
        self.minted.append(json.loads(request.content))
        expires = (datetime.now(UTC) + timedelta(hours=1)).isoformat().replace("+00:00", "Z")
        return httpx.Response(201, json={"token": "ghs_narrowed", "expires_at": expires})

    def create(self, request: httpx.Request) -> httpx.Response:
        if self.refuse:
            return httpx.Response(self.refuse, json={"message": "Refused"})
        label = {"id": 10 + len(self.labels), **json.loads(request.content)}
        self.labels.append(label)
        return httpx.Response(201, json=label)

    def update(self, request: httpx.Request) -> httpx.Response:
        if self.refuse:
            return httpx.Response(self.refuse, json={"message": "Refused"})
        body = json.loads(request.content)
        label = next(label for label in self.labels if label["name"] == "bug")
        label.update(color=body["color"], description=body["description"] or None)
        if "new_name" in body:
            label["name"] = body["new_name"]
        return httpx.Response(200, json=label)

    def writes(self) -> list[tuple[str, str, Any]]:
        return [
            (r.method, r.url.path, json.loads(r.content))
            for r in self.fake.requests
            if r.method in ("POST", "PATCH") and "/access_tokens" not in r.url.path
        ]


def with_issues(engine: Engine, connection_id: int, status: str = "supported") -> None:
    with Session(engine) as db:
        row = db.get_one(GitLabInstance, connection_id)
        snapshot = dict(row.capability_snapshot or {})
        snapshot["probes"] = {**snapshot.get("probes", {}), LABEL_PROBE: {"status": status}}
        row.capability_snapshot = snapshot
        db.commit()


class World:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine
        self.github = Labels()
        self.connection_id = collected_and_evaluated(engine, self.github.fake)
        make_app(engine, self.connection_id)
        with_issues(engine, self.connection_id)
        self.admin = as_user(engine, "cleo", Role.ADMIN, self.connection_id)
        self.admin.app.dependency_overrides[github_transport] = (  # type: ignore[attr-defined]
            lambda: self.github.fake.transport
        )
        self.github.fake.requests.clear()

    def approved(self) -> dict[str, Any]:
        created = self.admin.post(PLANS, json={"scope": {"groups": ["acme/web"]}})
        assert created.status_code == 201, created.text
        submitted = self.admin.post(f"{PLANS}/{created.json()['id']}/submit")
        assert submitted.json()["state"] == "approved", submitted.text
        plan: dict[str, Any] = submitted.json()
        return plan

    def apply(self, plan_id: int) -> dict[str, Any]:
        started = self.admin.post(f"{PLANS}/{plan_id}/apply")
        assert started.status_code == 202, started.text
        handler = make_apply_label_plan(self.github.fake.transport)
        assert Worker(self.engine, {APPLY_LABEL_PLAN: handler}).run_once()
        plan: dict[str, Any] = self.admin.get(f"{PLANS}/{plan_id}").json()
        return plan


@pytest.fixture
def world(migrated_engine: Engine, environment: None, monkeypatch: pytest.MonkeyPatch) -> World:
    monkeypatch.setenv("BALUARTE_GITHUB_LABEL_WRITES", "true")
    monkeypatch.delenv("BALUARTE_LABEL_WRITES", raising=False)
    return World(migrated_engine)


def test_a_github_plan_reads_each_repository_and_names_the_github_requests(
    world: World,
) -> None:
    plan = world.approved()
    assert plan["provider"] == "github"
    steps = {(s["action"], s["label"]): s for s in plan["steps"]}
    assert set(steps) == {("create", "docs"), ("update", "bug")}
    assert steps[("create", "docs")]["owner"]["path"] == "acme/web"
    with Session(world.engine) as db:
        stored = db.get_one(LabelPlan, plan["id"]).plan["steps"]
    assert {(s["action"], s["request"]["method"], s["request"]["path"]) for s in stored} == {
        ("create", "POST", "/repos/acme/web/labels"),
        ("update", "PATCH", "/repos/acme/web/labels/bug"),
    }
    assert steps[("update", "bug")]["intended"]["color"] == "#D73A4A"
    # Reading for the plan sends nothing but GETs and the read token's mint.
    assert all(
        r.method == "GET" or r.url.path.endswith("/access_tokens")
        for r in world.github.fake.requests
    )


def test_applying_on_github_writes_once_per_step_with_an_issues_token_and_reads_back(
    world: World,
) -> None:
    plan = world.apply(world.approved()["id"])
    assert plan["state"] == "applied", plan
    assert [s["status"] for s in plan["steps"]] == ["applied", "applied"]
    assert all(s["verified"] for s in plan["steps"])
    assert world.github.writes() == [
        (
            "POST",
            "/repos/acme/web/labels",
            {"name": "docs", "color": "0075CA", "description": "Documentation"},
        ),
        ("PATCH", "/repos/acme/web/labels/bug", {"color": "D73A4A", "description": ""}),
    ]
    writing = [m for m in world.github.minted if "repository_ids" in m]
    assert writing == [{"repository_ids": [2], "permissions": LABEL_PERMISSIONS}]
    with Session(world.engine) as db:
        assert db.scalar(
            select(CollectionJob).where(
                CollectionJob.idempotency_key.like(f"{GITHUB_COLLECT}:after-label-plan:%")
            )
        )


def test_a_github_plan_is_refused_without_the_switch_the_app_or_issues_write(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    plan_id = world.approved()["id"]
    assert world.admin.get(f"{PLANS}/{plan_id}").json()["can_apply"]["reasons"] == []

    monkeypatch.delenv("BALUARTE_GITHUB_LABEL_WRITES")
    refused = world.admin.post(f"{PLANS}/{plan_id}/apply")
    assert refused.status_code == 409
    assert "BALUARTE_GITHUB_LABEL_WRITES" in refused.text

    monkeypatch.setenv("BALUARTE_GITHUB_LABEL_WRITES", "true")
    with_issues(world.engine, world.connection_id, "forbidden")
    reasons = world.admin.get(f"{PLANS}/{plan_id}").json()["can_apply"]["reasons"]
    assert reasons == ["github_issues_permission_missing"]
    with Session(world.engine) as db:
        row = db.get_one(GitLabInstance, world.connection_id)
        row.auth_kind, row.app_id, row.installation_id = "token", None, None
        db.commit()
    reasons = world.admin.get(f"{PLANS}/{plan_id}").json()["can_apply"]["reasons"]
    assert reasons == ["github_app_required"]
    assert world.github.writes() == []


def test_a_refused_github_write_stops_the_plan(world: World) -> None:
    world.github.refuse = 422
    plan = world.apply(world.approved()["id"])
    assert plan["state"] == "failed"
    assert [s["status"] for s in plan["steps"]] == ["failed", "not_run"]
    assert "GitHub answered 422" in plan["steps"][0]["message"]
    assert len(world.github.writes()) == 1


def test_the_connection_shows_whether_label_plans_may_write(world: World) -> None:
    found = world.admin.get("/api/v1/connections").json()["connections"]
    github = next(c for c in found if c["provider"] == "github")
    assert github["label_plans"] == {
        "writes_enabled": True,
        "app": True,
        "permission": "write",
        "allowed": True,
    }
