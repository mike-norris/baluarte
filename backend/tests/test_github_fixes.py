"""Fixes for findings on GitHub (M24.2, ADR-0027, docs/GITHUB_FIXES.md).

Plans for GitHub repositories, the refusals, and applying them: read first, write once with a
token for that repository alone, read back. GitHub is scripted; nothing here reaches github.com.
"""

import json
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session
from test_connections import environment as environment  # the fixture
from test_exceptions import client_as, user
from test_github import _key, repo
from test_github_rules import collected_and_evaluated, organization

from baluarte import connections, workspaces
from baluarte.auth.dependencies import database
from baluarte.auth.roles import Role
from baluarte.configuration.crypto import load_secret_box
from baluarte.db.models import AuditEvent, CollectionJob, Finding, GitLabInstance, GitLabProject
from baluarte.integrations.github.capabilities import FIX_PROBE
from baluarte.integrations.github.client import FIX_PERMISSIONS
from baluarte.integrations.github.jobs import COLLECT
from baluarte.integrations.github.writer import ruleset_body
from baluarte.jobs.worker import Worker
from baluarte.remediation.execute import make_apply_remediation_plan
from baluarte.remediation.plans import APPLY_REMEDIATION_PLAN, GITHUB_EXCLUDED_ACTIONS

pytestmark = pytest.mark.db

PLANS = "/api/v1/remediation/plans"
NAME = "Baluarte: protect main"
GRANTED = {"administration": "write", "metadata": "read", "contents": "read"}


class GitHub:
    """The scripted organization (``test_github_rules.organization``) plus the App's installation
    and the two fix requests, with acme/web's visibility and rulesets kept as state."""

    def __init__(self, granted: dict[str, str] | None = None) -> None:
        self.visibility = "public"
        self.rulesets: list[dict[str, Any]] = []
        self.minted: list[Any] = []
        self.refuse: int | None = None
        self.fake = organization(
            **{
                "GET /app/installations/88": {"id": 88, "permissions": granted or GRANTED},
                "POST /app/installations/88/access_tokens": self.mint,
                "GET /repos/acme/web": lambda _: httpx.Response(200, json=self.web()),
                "PATCH /repos/acme/web": self.patch,
                "GET /repos/acme/web/rulesets": lambda _: httpx.Response(200, json=self.rulesets),
                "POST /repos/acme/web/rulesets": self.create,
                "GET /repos/acme/web/rules/branches/main": lambda _: httpx.Response(
                    200, json=self.rules()
                ),
            }
        )
        self.transport = self.fake.transport

    def web(self) -> dict[str, Any]:
        return repo(2, "web", visibility=self.visibility)

    def rules(self) -> list[dict[str, Any]]:
        return [
            {"type": rule["type"], "ruleset_id": ruleset["id"], "ruleset_source_type": "Repository"}
            for ruleset in self.rulesets
            for rule in ruleset["rules"]
        ]

    def mint(self, request: httpx.Request) -> httpx.Response:
        self.minted.append(json.loads(request.content))
        expires = (datetime.now(UTC) + timedelta(hours=1)).isoformat().replace("+00:00", "Z")
        return httpx.Response(201, json={"token": "ghs_narrowed", "expires_at": expires})

    def patch(self, request: httpx.Request) -> httpx.Response:
        if self.refuse:
            return httpx.Response(self.refuse, json={"message": "Refused"})
        self.visibility = json.loads(request.content)["visibility"]
        return httpx.Response(200, json=self.web())

    def create(self, request: httpx.Request) -> httpx.Response:
        if self.refuse:
            return httpx.Response(self.refuse, json={"message": "Refused"})
        ruleset = {"id": 70 + len(self.rulesets), **json.loads(request.content)}
        self.rulesets.append(ruleset)
        return httpx.Response(201, json=ruleset)

    def writes(self) -> list[tuple[str, str, Any]]:
        return [
            (r.method, r.url.path, json.loads(r.content))
            for r in self.fake.requests
            if r.method in ("PATCH", "POST", "PUT", "DELETE") and "/access_tokens" not in r.url.path
        ]


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(self: httpx.BaseTransport, request: httpx.Request) -> httpx.Response:
        raise AssertionError(f"unexpected HTTP request: {request.method} {request.url}")

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", refuse)
    monkeypatch.delenv("BALUARTE_REMEDIATION_WRITES", raising=False)
    monkeypatch.setenv("BALUARTE_GITHUB_WRITES", "true")


def make_app(engine: Engine, connection_id: int, permission: str = "supported") -> None:
    """Turn the collected connection into an App installation with the given fix probe."""
    pem, _ = _key()
    with Session(engine) as db:
        row = db.get_one(GitLabInstance, connection_id)
        row.auth_kind, row.app_id, row.installation_id = "app", 77, 88
        snapshot = dict(row.capability_snapshot or {})
        snapshot["probes"] = {**snapshot.get("probes", {}), FIX_PROBE: {"status": permission}}
        row.capability_snapshot = snapshot
        box = load_secret_box()
        assert box is not None
        connections.store_token(db, connection_id, pem, box, "test")
        db.commit()


def as_user(engine: Engine, name: str, role: Role, connection_id: int) -> TestClient:
    """A client acting on the GitHub connection, as ``X-Baluarte-Connection`` makes a request."""
    client = client_as(engine, user(engine, name), role)

    def on_github() -> Iterator[Session]:
        with Session(engine, expire_on_commit=False) as db:
            workspaces.use(db, workspaces.default_workspace_id(db), connection_id)
            yield db

    client.app.dependency_overrides[database] = on_github  # type: ignore[attr-defined]
    client.headers.update({"X-CSRF-Token": "csrf"})
    return client


class World:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine
        self.github = GitHub()
        self.connection_id = collected_and_evaluated(engine, self.github.fake)
        self.ana = as_user(engine, "ana", Role.ANALYST, self.connection_id)
        self.bea = as_user(engine, "bea", Role.ADMIN, self.connection_id)
        self.github.fake.requests.clear()

    def findings(self) -> list[int]:
        with Session(self.engine) as db:
            return list(
                db.scalars(
                    select(Finding.id)
                    .join(GitLabProject, GitLabProject.id == Finding.project_id)
                    .where(
                        GitLabProject.path_with_namespace == "acme/web",
                        Finding.rule_id.in_(("private-only", "protected")),
                    )
                    .order_by(Finding.rule_id.desc())
                )
            )

    def created(self) -> dict[str, Any]:
        created = self.ana.post(PLANS, json={"scope": {"finding_ids": self.findings()}})
        assert created.status_code == 201, created.text
        plan: dict[str, Any] = created.json()
        return plan

    def approved(self) -> dict[str, Any]:
        plan = self.created()
        assert self.ana.post(f"{PLANS}/{plan['id']}/submit").status_code == 200
        decided = self.bea.post(
            f"{PLANS}/{plan['id']}/approve", json={"plan_digest": plan["plan_digest"]}
        )
        assert decided.status_code == 200, decided.text
        result: dict[str, Any] = decided.json()
        return result

    def apply(self, plan_id: int) -> dict[str, Any]:
        started = self.ana.post(f"{PLANS}/{plan_id}/apply")
        assert started.status_code == 202, started.text
        handler = make_apply_remediation_plan(self.github.transport)
        assert Worker(self.engine, {APPLY_REMEDIATION_PLAN: handler}).run_once()
        result: dict[str, Any] = self.ana.get(f"{PLANS}/{plan_id}").json()
        return result


@pytest.fixture
def world(migrated_engine: Engine, environment: None) -> World:
    return World(migrated_engine)


def statuses(plan: dict[str, Any]) -> list[str]:
    return [step["status"] for step in plan["progress"]]


def test_plans_for_github_repositories_name_the_github_requests(world: World) -> None:
    plan = world.created()
    body = plan["plan"]
    assert body["provider"] == "github"
    assert body["excluded_actions"] == GITHUB_EXCLUDED_ACTIONS
    assert "BALUARTE_GITHUB_WRITES" in body["execution"]
    # The branch is protected first: GitHub Free has no branch rules on private repositories.
    protection, visibility = body["steps"]
    assert visibility["action"] == "restrict_project_visibility"
    assert visibility["target"] == {"project_gitlab_id": 2, "project_path": "acme/web"}
    assert visibility["request"] == {
        "method": "PATCH",
        "path": "/repos/acme/web",
        "body": {"visibility": "private"},
    }
    assert visibility["observation_source"] == "GET /orgs/:org/repos"
    assert protection["action"] == "protect_default_branch"
    assert protection["request"] == {
        "method": "POST",
        "path": "/repos/acme/web/rulesets",
        "body": ruleset_body("main"),
    }
    assert protection["intended"]["ruleset"] == NAME
    assert any("no bypass actors" in effect for effect in protection["effects"])
    assert plan["summary"][:2] == [
        f"~ acme/web: default branch main: unprotected -> ruleset {NAME!r} "
        f"(POST /repos/acme/web/rulesets; finding {protection['finding_id']})",
        "~ acme/web: visibility public -> private (PATCH /repos/acme/web; "
        f"finding {visibility['finding_id']})",
    ]
    assert world.github.fake.requests == []


def test_a_plan_is_refused_without_the_switch_the_app_or_the_permission(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    plan = world.approved()
    # Collected with a token: never written to.
    assert plan["can_apply"] == {"allowed": False, "reasons": ["github_app_required"]}

    make_app(world.engine, world.connection_id, "forbidden")
    monkeypatch.setenv("BALUARTE_GITHUB_WRITES", "false")
    refused = world.ana.post(f"{PLANS}/{plan['id']}/apply")
    assert refused.status_code == 409
    assert refused.json()["detail"]["reasons"] == [
        "github_writes_disabled",
        "github_write_permission_missing",
    ]

    make_app(world.engine, world.connection_id, "supported")
    assert world.ana.get(f"{PLANS}/{plan['id']}").json()["can_apply"]["reasons"] == [
        "github_writes_disabled"
    ]
    monkeypatch.setenv("BALUARTE_GITHUB_WRITES", "true")
    assert world.ana.get(f"{PLANS}/{plan['id']}").json()["can_apply"]["allowed"] is True
    assert world.github.fake.requests == []


def test_an_approved_plan_is_written_once_per_step_and_read_back(world: World) -> None:
    make_app(world.engine, world.connection_id)
    done = world.apply(world.approved()["id"])
    assert done["state"] == "applied", done
    assert statuses(done) == ["applied", "applied"]
    assert [step["verified"] for step in done["progress"]] == [True, True]
    assert done["progress"][1]["observed"] == {"visibility": "private"}
    assert done["progress"][0]["observed"]["rules"] == [
        "deletion",
        "non_fast_forward",
        "pull_request",
    ]
    assert world.github.writes() == [
        ("POST", "/repos/acme/web/rulesets", ruleset_body("main")),
        ("PATCH", "/repos/acme/web", {"visibility": "private"}),
    ]
    # Reads are narrowed to reading; each write's token is for acme/web alone.
    fix = {"permissions": FIX_PERMISSIONS, "repository_ids": [2]}
    assert [body for body in world.github.minted if "repository_ids" in body] == [fix, fix]
    assert all(set(b["permissions"].values()) == {"read"} for b in world.github.minted[:1])

    with Session(world.engine) as db:
        actions = list(
            db.scalars(
                select(AuditEvent.action)
                .where(AuditEvent.resource_id == str(done["id"]))
                .where(AuditEvent.resource_type == "remediation_plan")
                .order_by(AuditEvent.id)
            )
        )
        followed = db.scalars(
            select(CollectionJob).where(CollectionJob.kind == COLLECT).order_by(CollectionJob.id)
        ).all()[-1]
    assert actions.count("remediation_plan.write") == 2
    assert actions[-1] == "remediation_plan.applied"
    assert followed.payload == connections.payload_for(world.connection_id)

    # The same change again reads, finds it done and writes nothing.
    world.github.fake.requests.clear()
    again = world.apply(world.approved()["id"])
    assert statuses(again) == ["skipped", "skipped"]
    assert world.github.writes() == []


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ("classic", "classic branch protection"),
        ("other_ruleset", "covered by ruleset rules (pull_request)"),
        ("our_ruleset_disabled", "exists but does not apply as intended"),
        ("default_branch", "The default branch is now trunk"),
    ],
)
def test_a_changed_branch_is_left_alone(world: World, change: str, message: str) -> None:
    make_app(world.engine, world.connection_id)
    plan = world.approved()
    github = world.github
    github.visibility = "private"  # The visibility step is already done.
    routes = github.fake.routes
    if change == "classic":
        routes["GET /repos/acme/web/branches/main/protection"] = {"enforce_admins": None}
    elif change == "other_ruleset":
        routes["GET /repos/acme/web/rules/branches/main"] = [
            {"type": "pull_request", "ruleset_id": 9, "ruleset_source_type": "Organization"}
        ]
    elif change == "our_ruleset_disabled":
        routes["GET /repos/acme/web/rulesets"] = [{"id": 70, "name": NAME}]
    else:
        routes["GET /repos/acme/web"] = repo(2, "web", visibility="private", default_branch="trunk")
    done = world.apply(plan["id"])
    assert statuses(done) == ["out_of_date", "skipped"]
    assert message in done["progress"][0]["message"]
    assert world.github.writes() == []


def test_a_refused_write_is_sent_once_and_fails_the_plan(world: World) -> None:
    make_app(world.engine, world.connection_id)
    world.github.refuse = 422
    done = world.apply(world.approved()["id"])
    assert done["state"] == "failed"
    assert statuses(done) == ["failed", "not_run"]
    assert done["progress"][0]["request_status"] == 422
    assert world.github.writes() == [("POST", "/repos/acme/web/rulesets", ruleset_body("main"))]


def test_a_missing_permission_at_run_time_sends_no_write(world: World) -> None:
    make_app(world.engine, world.connection_id)
    plan = world.approved()
    world.github.fake.routes["GET /app/installations/88"] = {
        "id": 88,
        "permissions": {**GRANTED, "administration": "read"},
    }
    done = world.apply(plan["id"])
    assert done["state"] == "failed"
    assert "Administration permission is not Read and write" in done["progress"][0]["message"]
    assert world.github.writes() == []


def test_a_branch_rule_the_plan_does_not_offer_is_left_and_the_rest_still_runs(
    world: World,
) -> None:
    """GitHub Free answers 403 'Upgrade to GitHub Pro' for branch rules on a private repository."""
    make_app(world.engine, world.connection_id)
    plan = world.approved()
    upgrade = httpx.Response(
        403, json={"message": "Upgrade to GitHub Pro or make this repository public to enable it."}
    )
    world.github.fake.routes["GET /repos/acme/web/rules/branches/main"] = lambda _: upgrade
    done = world.apply(plan["id"])
    assert statuses(done) == ["out_of_date", "applied"]
    assert "does not offer this on the organization's plan" in done["progress"][0]["message"]
    assert world.github.writes() == [("PATCH", "/repos/acme/web", {"visibility": "private"})]
