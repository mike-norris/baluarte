"""Bitbucket Cloud connections, collection and discovery (roadmap M31.2, ADR-0034).

Collection runs against the recordings of a real Free-plan workspace
(``tests/recordings/bitbucket``); every request Baluarte sends must be a GET it recorded.
"""

from typing import Any

import httpx
import pytest
from bitbucket_recording import WORKSPACE, RecordedBitbucket
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session
from test_connections import client_as
from test_connections import environment as environment  # the fixture
from test_github_rules import outcomes

from baluarte.auth.roles import Role
from baluarte.configuration.crypto import load_secret_box
from baluarte.configuration.store import read_secret_value
from baluarte.connections import payload_for, token_name
from baluarte.db.models import (
    AuditEvent,
    CollectionJob,
    CollectionRun,
    GitLabGroup,
    GitLabInstance,
    GitLabProject,
    ProviderMembership,
)
from baluarte.integrations.bitbucket.capabilities import detect
from baluarte.integrations.bitbucket.client import (
    BitbucketClient,
    Credential,
    connection_url,
    provider_id,
    workspace_of,
)
from baluarte.integrations.bitbucket.jobs import COLLECT, make_collect
from baluarte.integrations.bitbucket.settings import read_branch
from baluarte.integrations.gitlab.client import NotFound, RateLimited, Unauthorized
from baluarte.jobs.queue import enqueue
from baluarte.jobs.worker import Worker
from baluarte.policy.assignments import Target, assign
from baluarte.policy.evaluation.runner import EVALUATE, evaluate
from baluarte.policy.store import save_version

RECORDING = "workspace"
EMAIL = "member-1@example.invalid"
TOKEN = "recorded-token-not-real"
CSRF = {"X-CSRF-Token": "csrf"}


def _client(transport: httpx.BaseTransport, **kwargs: Any) -> BitbucketClient:
    return BitbucketClient(Credential(EMAIL, TOKEN), transport=transport, **kwargs)


# --- without a database ------------------------------------------------------------------------


def test_workspace_urls_are_bitbucket_org_only() -> None:
    assert workspace_of("https://bitbucket.org/Acme-Team") == "acme-team"
    assert connection_url(" acme ") == "https://bitbucket.org/acme"
    for bad in (
        "http://bitbucket.org/acme",
        "https://bitbucket.example.test/acme",
        "https://bitbucket.org/acme/repo",
        "https://bitbucket.org/",
        "https://bitbucket.org/a%20b",
    ):
        with pytest.raises(ValueError):
            workspace_of(bad)


def test_provider_ids_are_stable_positive_and_distinct() -> None:
    first = provider_id("{00000000-0000-4000-8000-000000000001}")
    second = provider_id("{00000000-0000-4000-8000-000000000002}")
    assert first is not None and second is not None
    assert first != second
    # Exact in a browser: JavaScript integers are safe up to 2**53 - 1.
    assert 0 < first < 2**53
    assert provider_id("{00000000-0000-4000-8000-000000000001}") == first
    assert provider_id("00000000-0000-4000-8000-000000000001") == first
    assert provider_id("not a uuid") is None
    assert provider_id(None) is None


def test_the_credential_is_sealed_as_email_and_token() -> None:
    sealed = Credential(" someone@example.invalid ", " token ").sealed()
    assert sealed == "someone@example.invalid:token"
    assert Credential.unsealed(sealed).token == "token"
    for email, token in (("", "t"), ("no-at-sign", "t"), ("a@b.invalid", " ")):
        with pytest.raises(ValueError):
            Credential(email, token)


def test_the_client_sends_basic_auth_and_follows_next_links() -> None:
    seen: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.params.get("page") == "2":
            return httpx.Response(200, json={"values": [{"n": 2}]})
        return httpx.Response(
            200,
            json={
                "values": [{"n": 1}],
                "next": "https://api.bitbucket.org/2.0/repositories/acme?pagelen=100&page=2",
            },
        )

    with _client(httpx.MockTransport(answer)) as client:
        pages = list(client.paginate("/repositories/acme"))
    assert pages == [[{"n": 1}], [{"n": 2}]]
    assert all(r.method == "GET" for r in seen)
    assert seen[0].url.params["pagelen"] == "100"
    assert seen[0].headers["authorization"].startswith("Basic ")


def test_the_client_refuses_next_links_off_the_api() -> None:
    def answer(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"values": [], "next": "https://evil.example.test/x"})

    with _client(httpx.MockTransport(answer)) as client, pytest.raises(Exception, match="away"):
        list(client.paginate("/repositories/acme"))


def test_errors_use_the_shared_classes_with_bitbuckets_message() -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/user"):
            message = "API Token provided has no Bitbucket scopes."
            return httpx.Response(401, json={"type": "error", "error": {"message": message}})
        return httpx.Response(404, json={"type": "error", "error": {"message": "Not found"}})

    with _client(httpx.MockTransport(answer)) as client:
        with pytest.raises(Unauthorized, match="no Bitbucket scopes"):
            client.get_json("/user")
        with pytest.raises(NotFound):
            client.get_json("/repositories/acme/gone")


def test_a_rate_limit_is_waited_out_once_then_reported() -> None:
    slept: list[float] = []
    answers = iter(
        [httpx.Response(429, headers={"retry-after": "2"}), httpx.Response(200, json={})]
    )
    with _client(httpx.MockTransport(lambda _: next(answers)), sleep=slept.append) as client:
        assert client.get_json("/user") == {}
    assert slept == [2.0]

    with (
        _client(
            httpx.MockTransport(lambda _: httpx.Response(429, headers={"retry-after": "900"})),
            sleep=slept.append,
        ) as client,
        pytest.raises(RateLimited),
    ):
        client.get_json("/user")


def test_capabilities_as_recorded_on_the_free_plan() -> None:
    bitbucket = RecordedBitbucket(RECORDING)
    with _client(bitbucket.transport) as client:
        snapshot = detect(client, WORKSPACE)
    assert bitbucket.unanswered == []
    assert {r.method for r in bitbucket.requests} == {"GET"}
    assert snapshot.status == "ok"
    assert snapshot.version == "bitbucket.org"
    assert snapshot.probes["members.two_factor"].status == "unsupported"
    assert snapshot.token_user is not None and snapshot.token_user.is_admin is False


def test_branch_restrictions_apply_by_pattern_or_branch_type() -> None:
    def restriction(kind: str, value: int | None = None, **match: str) -> dict[str, Any]:
        return {"kind": kind, "value": value, "branch_match_kind": "glob", **match}

    body = {
        "values": [
            restriction("push", pattern="main"),
            restriction("force", pattern="release/*"),
            restriction("require_approvals_to_merge", 2, pattern="ma*"),
            restriction("enforce_merge_checks", pattern="*"),
            {
                "kind": "delete",
                "branch_match_kind": "branching_model",
                "branch_type": "production",
            },
        ]
    }
    model = {"production": {"branch": {"name": "main"}}, "development": {"name": "dev"}}

    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/effective-branching-model"):
            return httpx.Response(200, json=model)
        return httpx.Response(200, json=body)

    with _client(httpx.MockTransport(answer)) as client:
        observed = read_branch(client, 7, f"{WORKSPACE}/api", "main")
    payload = observed.payload or {}
    assert observed.collection_status == "ok"
    assert payload["rules"] == [{"name": "no deletion"}, {"name": "push restriction"}]
    assert payload["required_approvals"] == 2
    assert payload["merge_checks_enforced"] is True
    assert payload["reset_approvals_on_change"] is False


def test_enforced_merge_checks_pass_the_approval_rule() -> None:
    from baluarte.policy.evaluation.bitbucket import MERGE_REQUEST_APPROVALS_BITBUCKET as rule
    from baluarte.policy.schema import MergeRequestApprovalsRule

    policy = MergeRequestApprovalsRule(
        id="r", type="gitlab.project.merge_request_approvals", min_approvals=2
    )
    observed = {"branch": "main", "required_approvals": 2, "merge_checks_enforced": True}
    assert rule.judge(policy, observed)[0] is True
    assert rule.judge(policy, {**observed, "merge_checks_enforced": False})[0] is False
    reset = policy.model_copy(update={"reset_approvals_on_push": True})
    passed, reason = rule.judge(reset, observed)
    assert passed is False and "reset its approvals" in reason


# --- with a database ---------------------------------------------------------------------------


def add(engine: Engine, **body: Any) -> httpx.Response:
    return client_as(engine, Role.ADMIN).post(
        "/api/v1/connections/bitbucket",
        json={"workspace": WORKSPACE, "email": EMAIL, "token": TOKEN, **body},
        headers=CSRF,
    )


def collect(engine: Engine, transport: httpx.BaseTransport, connection_id: int) -> None:
    queued = client_as(engine, Role.ADMIN).post(
        f"/api/v1/connections/{connection_id}/collect", headers=CSRF
    )
    assert queued.status_code == 202, queued.text
    assert len(queued.json()["job_ids"]) == 1
    assert Worker(engine, {COLLECT: make_collect(transport)}).run_once()


@pytest.mark.db
def test_a_workspace_is_added_with_its_credential_sealed(
    migrated_engine: Engine, environment: None
) -> None:
    added = add(migrated_engine, name="Team workspace")
    assert added.status_code == 201, added.text
    body = added.json()
    assert body["provider"] == "bitbucket"
    assert body["url"] == f"https://bitbucket.org/{WORKSPACE}"
    assert body["token"] == "configured"
    assert TOKEN not in added.text and EMAIL not in added.text
    with Session(migrated_engine) as db:
        sealed = read_secret_value(db, token_name(body["id"]), load_secret_box())
        assert sealed == f"{EMAIL}:{TOKEN}"
        details = db.scalars(
            select(AuditEvent.details).where(AuditEvent.action == "connection.added")
        ).one()
        assert details["provider"] == "bitbucket"
        assert TOKEN not in str(details) and EMAIL not in str(details)
    assert add(migrated_engine).status_code == 409
    assert add(migrated_engine, workspace="not a slug").status_code == 422
    assert add(migrated_engine, workspace="other", email="no-at-sign").status_code == 422


@pytest.mark.db
def test_a_new_token_keeps_the_stored_email_unless_one_is_given(
    migrated_engine: Engine, environment: None
) -> None:
    connection_id = int(add(migrated_engine).json()["id"])
    http = client_as(migrated_engine, Role.ADMIN)
    path = f"/api/v1/connections/{connection_id}"
    assert http.patch(path, json={"token": "second"}, headers=CSRF).status_code == 200
    assert http.patch(path, json={"email": "x@example.invalid"}, headers=CSRF).status_code == 422
    changed = http.patch(path, json={"token": "third", "email": "x@example.invalid"}, headers=CSRF)
    assert changed.status_code == 200, changed.text
    with Session(migrated_engine) as db:
        box = load_secret_box()
        assert read_secret_value(db, token_name(connection_id), box) == "x@example.invalid:third"


@pytest.mark.db
def test_the_recorded_workspace_is_collected_with_gets_only(
    migrated_engine: Engine, environment: None
) -> None:
    bitbucket = RecordedBitbucket(RECORDING)
    connection_id = int(add(migrated_engine).json()["id"])
    collect(migrated_engine, bitbucket.transport, connection_id)
    assert bitbucket.unanswered == []
    assert {r.method for r in bitbucket.requests} == {"GET"}
    with Session(migrated_engine) as db:
        runs = dict(
            db.execute(
                select(CollectionRun.kind, CollectionRun.status).where(
                    CollectionRun.instance_id == connection_id
                )
            ).all()
        )
        assert runs == {
            "capabilities": "succeeded",
            "groups": "succeeded",
            "projects": "succeeded",
            "changes": "succeeded",
        }
        groups = db.scalars(
            select(GitLabGroup.full_path).where(GitLabGroup.instance_id == connection_id)
        ).all()
        assert sorted(groups) == [WORKSPACE, f"{WORKSPACE}/BAL"]
        repos = {
            row.path_with_namespace: row
            for row in db.scalars(
                select(GitLabProject).where(GitLabProject.instance_id == connection_id)
            )
        }
        assert set(repos) == {
            f"{WORKSPACE}/bb-{n}" for n in ("release", "protected", "self", "deploy")
        }
        release = repos[f"{WORKSPACE}/bb-release"]
        assert release.visibility == "public" and release.default_branch == "main"
        assert repos[f"{WORKSPACE}/bb-protected"].visibility == "private"
        members = db.scalars(
            select(ProviderMembership.login).where(ProviderMembership.instance_id == connection_id)
        ).all()
        assert len(members) == 2
        instance = db.get_one(GitLabInstance, connection_id)
        assert instance.version == "bitbucket.org"


@pytest.mark.db
def test_a_repository_no_longer_listed_is_looked_up_by_its_path(
    migrated_engine: Engine, environment: None
) -> None:
    bitbucket = RecordedBitbucket(RECORDING)
    connection_id = int(add(migrated_engine).json()["id"])
    collect(migrated_engine, bitbucket.transport, connection_id)
    listing = f"GET /2.0/repositories/{WORKSPACE}?pagelen=100"
    page = bitbucket.answers[listing]["body"]
    bitbucket.answers[listing] = {
        **bitbucket.answers[listing],
        "body": {**page, "values": [r for r in page["values"] if r["slug"] != "bb-deploy"]},
    }
    with Session(migrated_engine) as db:
        enqueue(db, COLLECT, "second-collection", payload_for(connection_id))
        db.commit()
    assert Worker(migrated_engine, {COLLECT: make_collect(bitbucket.transport)}).run_once()
    assert bitbucket.unanswered == []
    with Session(migrated_engine) as db:
        state = db.scalars(
            select(GitLabProject.state).where(
                GitLabProject.path_with_namespace == f"{WORKSPACE}/bb-deploy"
            )
        ).one()
    # Looked up by its path, it still answers: it stays active.
    assert state == "active"


RULES = """\
apiVersion: baluarte.io/v1alpha1
kind: GitLabBaseline
metadata:
  name: bitbucket-baseline
spec:
  scope:
    groups: ["*"]
  rules:
    - id: private-only
      type: gitlab.project.visibility
      allowed: [private]
    - id: protected
      type: gitlab.branch.default_protected
      required: true
    - id: one-approval
      type: gitlab.project.merge_request_approvals
      min_approvals: 1
    - id: author-cannot-approve
      type: gitlab.project.merge_request_approvals
      min_approvals: 1
      forbid_author_approval: true
    - id: one-admin
      type: gitlab.project.privileged_members
      max_privileged: 1
    - id: two-factor
      type: gitlab.group.two_factor_required
      max_grace_hours: 24
    - id: labels
      type: gitlab.labels.consistent
"""


def judged(engine: Engine, policy: str = RULES) -> tuple[int, RecordedBitbucket]:
    bitbucket = RecordedBitbucket(RECORDING)
    connection_id = int(add(engine).json()["id"])
    with Session(engine) as db:
        instance = db.get_one(GitLabInstance, connection_id)
        target = Target(
            target_type="instance", target_id=instance.id, path=instance.base_url, state=None
        )
        assign(db, instance.id, save_version(db, policy).policy, target)
        db.commit()
    collect(engine, bitbucket.transport, connection_id)
    assert Worker(engine, {EVALUATE: evaluate}).run_once()
    return connection_id, bitbucket


@pytest.mark.db
def test_the_settings_rules_are_judged_on_the_free_workspace(
    migrated_engine: Engine, environment: None
) -> None:
    connection_id, bitbucket = judged(migrated_engine)
    assert bitbucket.unanswered == []
    assert {r.method for r in bitbucket.requests} == {"GET"}
    found = outcomes(migrated_engine, connection_id)
    release, protected = f"{WORKSPACE}/bb-release", f"{WORKSPACE}/bb-protected"
    table = {key: row.outcome for key, row in found.items() if key[0] in (release, protected)}
    assert table == {
        (release, "private-only"): "fail",
        (release, "protected"): "fail",
        (release, "one-approval"): "unsupported",
        (release, "author-cannot-approve"): "unsupported",
        (release, "one-admin"): "fail",
        (release, "two-factor"): "unsupported",
        (release, "labels"): "unsupported",
        (protected, "private-only"): "pass",
        (protected, "protected"): "pass",
        (protected, "one-approval"): "unsupported",
        (protected, "author-cannot-approve"): "unsupported",
        (protected, "one-admin"): "fail",
        (protected, "two-factor"): "unsupported",
        (protected, "labels"): "unsupported",
    }
    assert "push restriction" in (found[(protected, "protected")].reason or "")
    assert "Free" in (found[(protected, "one-approval")].reason or "")
    assert "2 members hold the admin permission" in (found[(release, "one-admin")].reason or "")
    assert "two-step verification" in (found[(release, "two-factor")].reason or "")
    assert "Bitbucket" in (found[(release, "labels")].reason or "")
    # Every pass and fail cites the observation it was judged from.
    assert all(
        row.observation_id is not None for row in found.values() if row.outcome in ("pass", "fail")
    )


@pytest.mark.db
def test_an_acknowledged_paid_plan_judges_the_merge_checks(
    migrated_engine: Engine, environment: None
) -> None:
    connection_id, _ = judged(migrated_engine)
    http = client_as(migrated_engine, Role.ADMIN)
    changed = http.patch(
        f"/api/v1/connections/{connection_id}", json={"paid_plan": True}, headers=CSRF
    )
    assert changed.status_code == 200, changed.text
    assert changed.json()["paid_plan"] is True
    with Session(migrated_engine) as db:
        details = db.scalars(
            select(AuditEvent.details).where(AuditEvent.action == "connection.changed")
        ).one()
        assert details["paid_plan"] is True
    # The change queued an evaluation of the connection; it waits briefly for more changes.
    with Session(migrated_engine) as db:
        queued = db.scalars(
            select(CollectionJob).where(
                CollectionJob.kind == EVALUATE, CollectionJob.state == "queued"
            )
        ).one()
        assert queued.payload == payload_for(connection_id)
        queued.run_after = queued.created_at
        db.commit()
    assert Worker(migrated_engine, {EVALUATE: evaluate}).run_once()
    found = outcomes(migrated_engine, connection_id)
    protected, release = f"{WORKSPACE}/bb-protected", f"{WORKSPACE}/bb-release"
    # One approval is required, but Prevent a merge with unresolved merge checks is off.
    assert found[(protected, "one-approval")].outcome == "fail"
    assert "only warn" in (found[(protected, "one-approval")].reason or "")
    assert found[(release, "one-approval")].outcome == "fail"
    assert found[(protected, "author-cannot-approve")].outcome == "unsupported"
    assert "own pull requests" in (found[(protected, "author-cannot-approve")].reason or "")


@pytest.mark.db
def test_only_a_bitbucket_connection_acknowledges_a_plan(
    migrated_engine: Engine, environment: None
) -> None:
    from baluarte.connections import ConnectionRefused, change

    connection_id = int(add(migrated_engine).json()["id"])
    with Session(migrated_engine) as db:
        other = GitLabInstance(
            base_url="https://github.com/acme",
            provider="github",
            workspace_id=db.get_one(GitLabInstance, connection_id).workspace_id,
        )
        db.add(other)
        db.flush()
        with pytest.raises(ConnectionRefused):
            change(db, other.id, actor="test", paid_plan=True)
        # The same value again changes nothing and is not audited.
        change(db, connection_id, actor="test", paid_plan=False)
        assert (
            db.scalars(select(AuditEvent).where(AuditEvent.action == "connection.changed")).first()
            is None
        )


@pytest.mark.db
def test_write_features_refuse_a_bitbucket_connection(
    migrated_engine: Engine, environment: None
) -> None:
    from baluarte.change_request_issues import unavailable
    from baluarte.templates.change_sets import ChangeSetRefused, Selection, Source, build

    connection_id = int(add(migrated_engine).json()["id"])
    with Session(migrated_engine) as db:
        instance = db.get_one(GitLabInstance, connection_id)
        assert "read only" in (unavailable(db, instance) or "")
        with pytest.raises(ChangeSetRefused, match="read only"):
            build(db, instance, Selection(), Source(settings={}, template=None, template_id=None))
