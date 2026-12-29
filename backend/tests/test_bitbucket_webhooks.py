"""Signed Bitbucket webhooks (roadmap M31.5).

Bitbucket is the recorded test workspace (``tests/recordings/bitbucket``); nothing here reaches
bitbucket.org.
"""

import json
from typing import Any

import pytest
from bitbucket_recording import WORKSPACE, RecordedBitbucket
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select, update
from sqlalchemy.orm import Session
from test_bitbucket import RECORDING, add, collect
from test_bitbucket_changes import recent
from test_connections import client_as
from test_connections import environment as environment  # the fixture

from baluarte.auth.roles import Role
from baluarte.db.models import CollectionJob, WebhookDelivery
from baluarte.integrations.bitbucket.jobs import COLLECT
from baluarte.integrations.bitbucket.webhooks import WEBHOOK, make_handle
from baluarte.integrations.github import relay
from baluarte.integrations.github.webhooks import signature
from baluarte.jobs.worker import Worker

pytestmark = pytest.mark.db

CSRF = {"X-CSRF-Token": "csrf"}


def set_up(engine: Engine) -> tuple[int, str, RecordedBitbucket]:
    """A collected Bitbucket connection with a webhook secret: (connection ID, secret, fake)."""
    bitbucket = recent(RecordedBitbucket(RECORDING))
    connection_id = int(add(engine).json()["id"])
    collect(engine, bitbucket.transport, connection_id)
    made = client_as(engine, Role.ADMIN).post(
        f"/api/v1/connections/{connection_id}/webhook", headers=CSRF
    )
    assert made.status_code == 201, made.text
    assert "repo:push" in made.json()["events"]
    return connection_id, made.json()["secret"], bitbucket


def repository(bitbucket: RecordedBitbucket, slug: str) -> dict[str, Any]:
    """The recorded repository ``slug``, as a webhook payload names it."""
    for answer in bitbucket.answers.values():
        for item in answer["body"].get("values", []) if isinstance(answer["body"], dict) else []:
            if isinstance(item, dict) and item.get("slug") == slug and "uuid" in item:
                return {"uuid": item["uuid"], "full_name": f"{WORKSPACE}/{slug}"}
    raise AssertionError(slug)


def headers(secret: str, body: bytes, event: str, delivery: str) -> dict[str, str]:
    return {
        "Content-Type": "application/json",
        "X-Event-Key": event,
        "X-Request-UUID": delivery,
        "X-Hub-Signature": signature(secret, body),
    }


def deliver(
    engine: Engine,
    connection_id: int,
    secret: str,
    event: str,
    payload: dict[str, Any],
    delivery: str,
    **overrides: str,
) -> Any:
    body = json.dumps(payload).encode()
    http = TestClient(client_as(engine, Role.ADMIN).app)
    return http.post(
        f"/api/v1/webhooks/bitbucket/{connection_id}",
        content=body,
        headers={**headers(secret, body, event, delivery), **overrides},
    )


def run_webhooks(engine: Engine, bitbucket: RecordedBitbucket) -> int:
    with Session(engine) as db:
        db.execute(
            update(CollectionJob)
            .where(CollectionJob.kind == WEBHOOK)
            .values(run_after=CollectionJob.created_at)
        )
        db.commit()
    worker = Worker(engine, {WEBHOOK: make_handle(bitbucket.transport)})
    ran = 0
    while worker.run_once():
        ran += 1
    return ran


def deliveries(engine: Engine) -> dict[str, str]:
    with Session(engine) as db:
        return {row.delivery_id: row.status for row in db.scalars(select(WebhookDelivery))}


def test_setting_up_gives_the_bitbucket_address_and_events(
    migrated_engine: Engine, environment: None
) -> None:
    connection_id, secret, _ = set_up(migrated_engine)
    shown = client_as(migrated_engine, Role.ADMIN).get(
        f"/api/v1/connections/{connection_id}/webhook"
    )
    assert shown.status_code == 200, shown.text
    assert shown.json()["url"].endswith(f"/api/v1/webhooks/bitbucket/{connection_id}")
    assert "repo:push" in shown.json()["events"]
    assert secret not in shown.text


def test_a_signed_push_is_recorded_once_and_reads_only_its_repository(
    migrated_engine: Engine, environment: None
) -> None:
    connection_id, secret, bitbucket = set_up(migrated_engine)
    push = {"repository": repository(bitbucket, "bb-self"), "push": {"changes": []}}
    first = deliver(migrated_engine, connection_id, secret, "repo:push", push, "{a-1}")
    assert first.status_code == 202, first.text
    assert first.json()["status"] == "queued"
    again = deliver(migrated_engine, connection_id, secret, "repo:push", push, "{a-1}")
    assert again.json()["status"] == "duplicate"
    # A second event about the same repository is covered by the first read.
    merged = deliver(migrated_engine, connection_id, secret, "pullrequest:fulfilled", push, "{a-2}")
    assert merged.json()["status"] == "queued"
    ignored = deliver(migrated_engine, connection_id, secret, "issue:created", push, "{a-3}")
    assert ignored.json()["status"] == "ignored"

    bitbucket.requests.clear()
    assert run_webhooks(migrated_engine, bitbucket) == 2
    assert deliveries(migrated_engine) == {
        "{a-1}": "processed",
        "{a-2}": "processed",
        "{a-3}": "ignored",
    }
    paths = {request.url.path for request in bitbucket.requests}
    assert paths and all(f"/{WORKSPACE}/bb-self" in path for path in paths), paths
    assert {request.method for request in bitbucket.requests} == {"GET"}


def test_a_new_repository_queues_one_full_collection(
    migrated_engine: Engine, environment: None
) -> None:
    connection_id, secret, bitbucket = set_up(migrated_engine)
    unknown = {"repository": {"uuid": "{11111111-2222-4333-8444-555555555555}"}}
    deliver(migrated_engine, connection_id, secret, "repo:push", unknown, "{b-1}")
    deliver(migrated_engine, connection_id, secret, "repo:created", unknown, "{b-2}")
    run_webhooks(migrated_engine, bitbucket)
    with Session(migrated_engine) as db:
        waiting = db.scalars(
            select(CollectionJob).where(
                CollectionJob.kind == COLLECT, CollectionJob.state == "queued"
            )
        ).all()
    assert len(waiting) == 1
    assert set(deliveries(migrated_engine).values()) == {"processed"}


@pytest.mark.parametrize(
    ("change", "status"),
    [
        ({"X-Hub-Signature": "sha256=" + "0" * 64}, 401),
        ({"X-Hub-Signature": ""}, 401),
        ({"X-Event-Key": "not an event"}, 400),
        ({"X-Request-UUID": ""}, 400),
    ],
)
def test_a_delivery_that_is_not_signed_or_named_is_refused_and_not_recorded(
    migrated_engine: Engine, environment: None, change: dict[str, str], status: int
) -> None:
    connection_id, secret, bitbucket = set_up(migrated_engine)
    push = {"repository": repository(bitbucket, "bb-self")}
    answer = deliver(migrated_engine, connection_id, secret, "repo:push", push, "{c-1}", **change)
    assert answer.status_code == status, answer.text
    assert deliveries(migrated_engine) == {}


def test_without_a_secret_or_on_another_provider_nothing_is_set_up(
    migrated_engine: Engine, environment: None
) -> None:
    connection_id, secret, bitbucket = set_up(migrated_engine)
    push = {"repository": repository(bitbucket, "bb-self")}
    removed = client_as(migrated_engine, Role.ADMIN).delete(
        f"/api/v1/connections/{connection_id}/webhook", headers=CSRF
    )
    assert removed.status_code == 204
    answer = deliver(migrated_engine, connection_id, secret, "repo:push", push, "{d-1}")
    assert answer.status_code == 404
    assert deliveries(migrated_engine) == {}


def test_a_relayed_bitbucket_delivery_is_verified_as_a_direct_one(
    migrated_engine: Engine, environment: None
) -> None:
    connection_id, secret, bitbucket = set_up(migrated_engine)
    body = json.dumps({"repository": repository(bitbucket, "bb-self")}).encode()
    signed = {k.lower(): v for k, v in headers(secret, body, "repo:push", "{e-1}").items()}
    accepted, why = relay._accept_one(
        migrated_engine, connection_id, relay.Delivery(id="1", headers=signed, body=body)
    )
    assert (accepted, why) == (True, None)
    forged = {**signed, "x-hub-signature": "sha256=" + "0" * 64}
    accepted, why = relay._accept_one(
        migrated_engine, connection_id, relay.Delivery(id="2", headers=forged, body=body)
    )
    assert accepted is False and why == "The signature does not match"
    assert relay.delivery_name(relay.Delivery(id="2", headers=forged, body=body)) == "{e-1}"
    with Session(migrated_engine) as db:
        assert [row.via for row in db.scalars(select(WebhookDelivery))] == ["relay"]
