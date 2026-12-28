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
from test_github_rules import BASELINE, outcomes

from baluarte.auth.roles import Role
from baluarte.configuration.crypto import load_secret_box
from baluarte.configuration.store import read_secret_value
from baluarte.connections import payload_for, token_name
from baluarte.db.models import (
    AuditEvent,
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
        assert runs == {"capabilities": "succeeded", "groups": "succeeded", "projects": "succeeded"}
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


@pytest.mark.db
def test_every_rule_is_unsupported_on_bitbucket_until_it_is_judged_there(
    migrated_engine: Engine, environment: None
) -> None:
    bitbucket = RecordedBitbucket(RECORDING)
    connection_id = int(add(migrated_engine).json()["id"])
    with Session(migrated_engine) as db:
        instance = db.get_one(GitLabInstance, connection_id)
        target = Target(
            target_type="instance", target_id=instance.id, path=instance.base_url, state=None
        )
        assign(db, instance.id, save_version(db, BASELINE).policy, target)
        db.commit()
    collect(migrated_engine, bitbucket.transport, connection_id)
    assert Worker(migrated_engine, {EVALUATE: evaluate}).run_once()
    found = outcomes(migrated_engine, connection_id)
    assert found
    assert {row.outcome for row in found.values()} == {"unsupported"}
    assert all("Bitbucket" in (row.reason or "") for row in found.values())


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
