"""Applying change sets on GitHub (M25.3, ADR-0028, docs/GITHUB_CHANGE_SETS.md).

The refusals, then each kind of setting: read first, written with a token for that repository
alone, read back, and rolled back. GitHub is scripted; nothing here reaches github.com.
"""

import json
from typing import Any

import httpx
import pytest
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session
from test_connections import environment as environment  # the fixture
from test_github import repo
from test_github_change_sets import recollect
from test_github_fixes import NAME, GitHub, World, as_user, make_app, no_network  # noqa: F401

from baluarte.auth.roles import Role
from baluarte.db.models import AuditEvent, CollectionJob, GitLabInstance
from baluarte.integrations.github.client import FIX_PERMISSIONS
from baluarte.integrations.github.jobs import COLLECT
from baluarte.jobs.worker import Worker
from baluarte.templates.execute import (
    APPLY_CHANGE_SET,
    ROLLBACK_CHANGE_SET,
    make_apply_change_set,
    make_rollback_change_set,
)

pytestmark = pytest.mark.db

SETS = "/api/v1/template-change-sets"
WEB = "acme/web"
FEATURES = ("secret_scanning", "secret_scanning_push_protection", "dependabot_security_updates")
BUSY = "Failed to update visibility. A previous visibility change is still in progress."


class Repository(GitHub):
    """acme/web with its visibility, topics, security features and rulesets kept as state."""

    def __init__(self) -> None:
        super().__init__()
        self.topics = ["docs"]
        self.security = dict.fromkeys(FEATURES, False)
        self.alerts = False
        self.busy = 0  # visibility changes refused as still in progress
        self.lag = 0  # reads after a security change that still report the settings before it
        self.reported: dict[str, bool] | None = None
        self.minted_for: list[Any] = []
        web = "/repos/acme/web"
        self.fake.routes.update(
            {
                f"GET {web}": lambda _: httpx.Response(200, json=self.web()),
                f"PATCH {web}": self.patch,
                f"PUT {web}/topics": self.put_topics,
                f"GET {web}/vulnerability-alerts": lambda _: httpx.Response(
                    204 if self.alerts else 404
                ),
                f"PUT {web}/vulnerability-alerts": lambda _: self.toggle_alerts(True),
                f"DELETE {web}/vulnerability-alerts": lambda _: self.toggle_alerts(False),
                f"PUT {web}/automated-security-fixes": lambda _: self.toggle_updates(True),
                f"DELETE {web}/automated-security-fixes": lambda _: self.toggle_updates(False),
            }
        )

    def web(self) -> dict[str, Any]:
        security = self.security
        if self.lag and self.reported is not None:
            self.lag -= 1
            security = self.reported
        reported = {
            name: {"status": "enabled" if on else "disabled"} for name, on in security.items()
        }
        return repo(
            2,
            "web",
            visibility=self.visibility,
            topics=self.topics,
            security_and_analysis=reported,
        )

    def patch(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        if "visibility" in body:
            if self.busy:
                self.busy -= 1
                return httpx.Response(422, json={"message": BUSY})
            self.visibility = body["visibility"]
        if "security_and_analysis" in body:
            self.reported = dict(self.security)
        for name, value in body.get("security_and_analysis", {}).items():
            self.security[name] = value["status"] == "enabled"
        return httpx.Response(200, json=self.web())

    def put_topics(self, request: httpx.Request) -> httpx.Response:
        self.topics = json.loads(request.content)["names"]
        return httpx.Response(200, json={"names": self.topics})

    def toggle_alerts(self, on: bool) -> httpx.Response:
        self.alerts = on
        return httpx.Response(204)

    def toggle_updates(self, on: bool) -> httpx.Response:
        if on and not self.alerts:
            return httpx.Response(422, json={"message": "Vulnerability alerts are disabled."})
        self.reported = dict(self.security)
        self.security["dependabot_security_updates"] = on
        return httpx.Response(204)

    def create(self, request: httpx.Request) -> httpx.Response:
        response = super().create(request)
        if response.status_code == 201:
            self.route(self.rulesets[-1]["id"])
        return response

    def route(self, ruleset_id: int) -> None:
        path = f"/repos/acme/web/rulesets/{ruleset_id}"

        def found() -> dict[str, Any] | None:
            return next((r for r in self.rulesets if r["id"] == ruleset_id), None)

        def get(_: httpx.Request) -> httpx.Response:
            ruleset = found()
            return httpx.Response(200, json=ruleset) if ruleset else httpx.Response(404)

        def put(request: httpx.Request) -> httpx.Response:
            ruleset = found()
            if ruleset is None:
                return httpx.Response(404)
            ruleset.update(json.loads(request.content))
            return httpx.Response(200, json=ruleset)

        def delete(_: httpx.Request) -> httpx.Response:
            ruleset = found()
            if ruleset is None:
                return httpx.Response(404)
            self.rulesets.remove(ruleset)
            return httpx.Response(204)

        self.fake.routes.update({f"GET {path}": get, f"PUT {path}": put, f"DELETE {path}": delete})

    def rules(self) -> list[dict[str, Any]]:
        return [
            {**rule, "ruleset_id": ruleset["id"], "ruleset_source_type": "Repository"}
            for ruleset in self.rulesets
            for rule in ruleset["rules"]
        ]

    def sent(self) -> list[tuple[str, str]]:
        return [
            (r.method, r.url.path.removeprefix("/repos/acme/web"))
            for r in self.fake.requests
            if r.method != "GET" and "/access_tokens" not in r.url.path
        ]

    def approvals(self) -> int | None:
        for ruleset in self.rulesets:
            for rule in ruleset["rules"]:
                if rule["type"] == "pull_request":
                    return int(rule["parameters"]["required_approving_review_count"])
        return None


@pytest.fixture
def org(migrated_engine: Engine, environment: None, monkeypatch: pytest.MonkeyPatch) -> World:
    monkeypatch.setenv("BALUARTE_GITHUB_TEMPLATE_WRITES", "true")
    github = Repository()
    monkeypatch.setattr("test_github_fixes.GitHub", lambda: github)
    world = World(migrated_engine)
    make_app(migrated_engine, world.connection_id)
    recollect(world)
    for name in ("cy", "dee"):
        setattr(world, name, as_user(migrated_engine, name, Role.ADMIN, world.connection_id))
    world.github.fake.requests.clear()
    return world


def approved(world: World, settings: dict[str, Any] | None, **extra: Any) -> dict[str, Any]:
    created = world.ana.post(
        SETS,
        json={
            "title": "Tighten web",
            "rationale": "Align the web repository with the service template.",
            "selection": {"projects": [WEB]},
            **({"settings": settings} if settings else {}),
            **extra,
        },
    )
    assert created.status_code == 201, created.text
    body: dict[str, Any] = created.json()
    approvers = [world.bea, world.dee]  # type: ignore[attr-defined]
    for approver in approvers[: body["approvals_needed"]]:
        decided = approver.post(f"{SETS}/{body['id']}/approve", json={"digest": body["digest"]})
        assert decided.status_code == 200, decided.text
    result: dict[str, Any] = decided.json()
    assert result["state"] == "approved"
    return result


def applier(world: World) -> Any:
    """Whoever applies is never an approver."""
    return world.cy  # type: ignore[attr-defined]


def run(world: World, change_set_id: int, kind: str = APPLY_CHANGE_SET) -> dict[str, Any]:
    transport = world.github.transport
    handlers = {
        APPLY_CHANGE_SET: make_apply_change_set(transport, sleep=lambda _: None),
        ROLLBACK_CHANGE_SET: make_rollback_change_set(transport, sleep=lambda _: None),
    }
    assert Worker(world.engine, {kind: handlers[kind]}).run_once()
    return dict(world.ana.get(f"{SETS}/{change_set_id}").json())


def statuses(body: dict[str, Any], field: str = "status") -> dict[str, str]:
    return {item["setting"]: item[field] for item in body["items"]}


def apply(world: World, body: dict[str, Any], **extra: Any) -> None:
    started = applier(world).post(f"{SETS}/{body['id']}/apply", json={"stage_targets": 1, **extra})
    assert started.status_code == 200, started.text


def test_applying_on_github_is_refused_without_the_switch_the_app_or_the_permission(
    org: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    body = approved(org, {"visibility": "private"})
    path = f"{SETS}/{body['id']}"
    assert org.ana.get(path).json()["write_refusals"] == []

    monkeypatch.delenv("BALUARTE_GITHUB_TEMPLATE_WRITES")
    refused = applier(org).post(f"{path}/apply", json={"stage_targets": 1})
    assert refused.status_code == 409
    assert "BALUARTE_GITHUB_TEMPLATE_WRITES" in refused.json()["detail"]

    monkeypatch.setenv("BALUARTE_GITHUB_TEMPLATE_WRITES", "true")
    make_app(org.engine, org.connection_id, permission="unsupported")
    assert org.ana.get(path).json()["write_refusals"] == ["github_write_permission_missing"]
    with Session(org.engine) as db:
        row = db.get_one(GitLabInstance, org.connection_id)
        row.auth_kind, row.app_id, row.installation_id = "token", None, None
        db.commit()
    assert org.ana.get(path).json()["write_refusals"] == ["github_app_required"]
    assert org.github.sent() == []


def test_a_set_applies_each_github_setting_and_rolls_back(org: World) -> None:
    body = approved(
        org,
        {
            "visibility": "private",
            "default_branch_protected": True,
            "merge_requests": {"min_approvals": 2, "reset_approvals_on_push": True},
            "security_features": ["secret_scanning", "dependabot_security_updates"],
        },
    )
    # Making a public repository private loses its stars and watchers: acknowledged first.
    refused = applier(org).post(f"{SETS}/{body['id']}/apply", json={"stage_targets": 1})
    assert "acknowledge" in refused.json()["detail"]
    apply(org, body, acknowledge_irreversible=True)
    org.github.fake.requests.clear()

    result = run(org, body["id"])
    assert result["state"] == "finished"
    assert set(statuses(result).values()) == {"applied"}, [
        (i["setting"], i["message"], i["observed"]) for i in result["items"]
    ]
    assert org.github.visibility == "private"
    assert org.github.security == {
        "secret_scanning": True,
        "secret_scanning_push_protection": False,
        "dependabot_security_updates": True,
    }
    # One ruleset, Baluarte's, created once and then changed.
    assert [r["name"] for r in org.github.rulesets] == [NAME]
    assert org.github.approvals() == 2
    sent = org.github.sent()
    assert sent.count(("POST", "/rulesets")) == 1
    # Dependabot alerts go on before Dependabot security updates.
    assert sent.index(("PUT", "/vulnerability-alerts")) < sent.index(
        ("PUT", "/automated-security-fixes")
    )
    # Writing tokens are minted for acme/web alone; the others read.
    writing = [m for m in org.github.minted if "repository_ids" in m]
    assert writing == [{"repository_ids": [2], "permissions": FIX_PERMISSIONS}]
    with Session(org.engine) as db:
        assert db.scalar(
            select(CollectionJob).where(CollectionJob.idempotency_key.like(f"{COLLECT}:after%"))
        )
        writes = db.scalars(
            select(AuditEvent).where(AuditEvent.action == "template_change_set.write")
        ).all()
        assert {w.details["status"] for w in writes} <= {200, 201, 204}

    # Rolling back: the visibility change is still settling the first time it is asked.
    org.github.busy = 1
    assert applier(org).post(f"{SETS}/{body['id']}/rollback").status_code == 200
    result = run(org, body["id"], ROLLBACK_CHANGE_SET)
    assert result["state"] == "rolled_back"
    assert set(statuses(result, "rollback_status").values()) == {"rolled_back"}, result["items"]
    assert org.github.visibility == "public"
    assert org.github.rulesets == []
    assert not any(org.github.security.values())
    assert org.github.alerts is False  # turned on by the set, so turned off again


def test_security_settings_that_read_back_late_are_read_again(org: World) -> None:
    body = approved(org, {"security_features": ["secret_scanning"]})
    apply(org, body)
    org.github.lag = 2  # GitHub answers the write, then shows the old settings twice

    result = run(org, body["id"])

    assert statuses(result) == {"security_features": "applied"}, result["items"]
    assert org.github.sent().count(("PATCH", "")) == 1  # read again, never written again


def test_a_branch_another_rule_covers_at_apply_time_is_left_to_people(org: World) -> None:
    body = approved(org, {"default_branch_protected": True, "visibility": "private"})
    apply(org, body, acknowledge_irreversible=True)
    org.github.rulesets.append({"id": 41, "name": "team rules", "rules": [{"type": "deletion"}]})

    result = run(org, body["id"])
    assert statuses(result) == {"visibility": "applied", "default_branch_protected": "skipped"}
    assert ("POST", "/rulesets") not in org.github.sent()


def test_changes_to_baluartes_ruleset_keep_its_other_rules(org: World) -> None:
    rules = [
        {"type": "deletion"},
        {"type": "non_fast_forward"},
        {
            "type": "pull_request",
            "parameters": {
                "required_approving_review_count": 1,
                "dismiss_stale_reviews_on_push": True,
                "require_code_owner_review": True,
                "require_last_push_approval": False,
                "required_review_thread_resolution": False,
            },
        },
        {"type": "required_linear_history"},
    ]
    org.github.rulesets.append({"id": 42, "name": NAME, "rules": rules})
    org.github.route(42)
    recollect(org)
    org.github.fake.requests.clear()
    body = approved(org, {"merge_requests": {"min_approvals": 2}})
    apply(org, body)

    result = run(org, body["id"])
    assert statuses(result) == {"merge_requests.min_approvals": "applied"}, [
        (i["message"], i["observed"]) for i in result["items"]
    ]
    assert org.github.sent() == [("PUT", "/rulesets/42")]
    kept = org.github.rulesets[0]["rules"]
    assert [r["type"] for r in kept] == [
        "deletion",
        "non_fast_forward",
        "required_linear_history",
        "pull_request",
    ]
    assert kept[-1]["parameters"]["require_code_owner_review"] is True
    assert org.github.approvals() == 2


def test_tags_are_written_to_github_topics_and_rolled_back(org: World) -> None:
    org.github.fake.routes["GET /orgs/acme/repos"] = [
        repo(1, "api"),
        org.github.web(),
        repo(3, "legacy"),
    ]
    recollect(org)
    tag = org.ana.post("/api/v1/tags", json={"key": "team", "value": "web"}).json()
    assigned = org.ana.post(
        f"/api/v1/tags/{tag['id']}/assign", json={"targets": [{"type": "project", "gitlab_id": 2}]}
    )
    assert assigned.status_code == 200, assigned.text
    body = approved(org, None, topics={"keys": ["team"]})
    apply(org, body)

    assert statuses(run(org, body["id"])) == {"topics": "applied"}
    assert org.github.topics == ["docs", "team-web"]
    assert applier(org).post(f"{SETS}/{body['id']}/rollback").status_code == 200
    result = run(org, body["id"], ROLLBACK_CHANGE_SET)
    assert statuses(result, "rollback_status") == {"topics": "rolled_back"}
    assert org.github.topics == ["docs"]
