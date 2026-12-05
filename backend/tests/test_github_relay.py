"""Webhook deliveries pulled from a relay (roadmap M22.5; docs/WEBHOOK_RELAY.md).

The relay is scripted (``FakeRelay``, the ``baluarte-relay/v1`` contract in memory) and GitHub too
(``test_github_changes.organization``); nothing here leaves the process.
"""

import base64
import hashlib
import json
from collections.abc import Sequence
from typing import Any

import httpx
import pytest
from sqlalchemy import Engine, select, update
from sqlalchemy.orm import Session
from test_connections import client_as
from test_connections import environment as environment  # the fixture
from test_github_webhooks import CSRF, deliveries, merged, run_webhooks, set_up

from baluarte.api.v1.connections import github_transport, relay_resolver
from baluarte.auth.roles import Role
from baluarte.db.models import AuditEvent, ChangeRecord, StoredSecret, WebhookDelivery, WebhookRelay
from baluarte.integrations.github import relay
from baluarte.integrations.github.relay import RelaySchedule, check_relay_url
from baluarte.integrations.github.webhooks import signature

pytestmark = pytest.mark.db

RELAY = "https://relay.example.test/functions/v1/baluarte-relay"


def public(_host: str) -> Sequence[str]:
    return ["93.184.216.34"]


class FakeRelay:
    """The relay contract in memory: GitHub's POSTs, Baluarte's GET and DELETE."""

    def __init__(self, token: str = "") -> None:
        self.token = token
        self.stored: dict[int, dict[str, Any]] = {}
        self.next_id = 1
        self.requests: list[httpx.Request] = []
        self.transport = httpx.MockTransport(self.handle)

    def store(self, event: str, payload: Any, delivery: str, secret: str, **change: Any) -> int:
        body = json.dumps(payload).encode()
        headers = {
            "x-github-event": event,
            "x-github-delivery": delivery,
            "x-hub-signature-256": signature(secret, body),
            "content-type": "application/json",
        }
        stored_body = change.get("body", body)
        item = {
            "id": self.next_id,
            "received_at": "2026-12-05T18:00:00Z",
            "headers": {**headers, **change.get("headers", {})},
            "body_base64": base64.b64encode(stored_body).decode(),
            "body_sha256": change.get("sha256", hashlib.sha256(stored_body).hexdigest()),
        }
        self.stored[self.next_id] = item
        self.next_id += 1
        return int(item["id"])

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.headers.get("authorization") != f"Bearer {self.token}":
            return httpx.Response(401, text="unauthorized")
        if request.method == "GET":
            limit = int(request.url.params.get("limit", "50"))
            items = [self.stored[k] for k in sorted(self.stored)][:limit]
            return httpx.Response(200, json={"deliveries": items, "waiting": len(self.stored)})
        if request.method == "DELETE":
            ids = [int(i) for i in request.url.params.get("ids", "").split(",") if i]
            for found in ids:
                self.stored.pop(found, None)
            return httpx.Response(200, json={"deleted": len(ids)})
        return httpx.Response(405)


def http(engine: Engine, fake: FakeRelay | None = None) -> Any:
    client = client_as(engine, Role.ADMIN)
    client.app.dependency_overrides[relay_resolver] = lambda: public
    if fake is not None:
        client.app.dependency_overrides[github_transport] = lambda: fake.transport
    return client


def set_relay(engine: Engine, connection_id: int, **body: Any) -> Any:
    return http(engine).put(
        f"/api/v1/connections/{connection_id}/webhook/relay",
        json={"url": RELAY, **body},
        headers=CSRF,
    )


def pull(engine: Engine, fake: FakeRelay) -> None:
    with Session(engine) as db:
        db.execute(update(WebhookRelay).values(next_pull_at=WebhookRelay.created_at))
        db.commit()
    RelaySchedule(engine, fake.transport, resolve=public)()


def the_relay(engine: Engine) -> WebhookRelay:
    with Session(engine) as db:
        row = db.scalars(select(WebhookRelay)).one()
        db.expunge(row)
        return row


def test_relay_addresses_are_public_https_only() -> None:
    assert check_relay_url(RELAY + "/", public) == RELAY
    for bad in (
        "http://relay.example.test/x",
        "https://user:pw@relay.example.test/x",
        "https://relay.example.test/x?token=1",
    ):
        with pytest.raises(relay.ConnectionRefused):
            check_relay_url(bad, public)
    with pytest.raises(relay.ConnectionRefused):
        check_relay_url(RELAY, lambda _host: ["10.0.0.5"])


def test_setting_up_shows_the_pull_token_once_and_audits_without_it(
    migrated_engine: Engine, environment: None
) -> None:
    connection_id, _, _ = set_up(migrated_engine)
    made = set_relay(migrated_engine, connection_id)
    assert made.status_code == 200, made.text
    token = made.json()["pull_token"]
    assert token and made.json()["contract"] == "baluarte-relay/v1"
    # Changing the address keeps the token unless a new one is asked for.
    again = set_relay(migrated_engine, connection_id)
    assert again.json()["pull_token"] is None
    rotated = set_relay(migrated_engine, connection_id, new_token=True)
    assert rotated.json()["pull_token"] not in (None, token)
    shown = http(migrated_engine).get(f"/api/v1/connections/{connection_id}/webhook").json()
    assert shown["relay"]["url"] == RELAY
    assert token not in json.dumps(shown)
    with Session(migrated_engine) as db:
        events = db.scalars(
            select(AuditEvent).where(AuditEvent.action == "connection.webhook_relay_set")
        ).all()
        assert len(events) == 3
        assert token not in json.dumps([e.details for e in events])
    refused = http(migrated_engine).put(
        f"/api/v1/connections/{connection_id}/webhook/relay",
        json={"url": "http://relay.example.test/x"},
        headers=CSRF,
    )
    assert refused.status_code == 422, refused.text


def test_pulled_deliveries_are_verified_recorded_once_and_acknowledged(
    migrated_engine: Engine, environment: None
) -> None:
    connection_id, secret, github = set_up(migrated_engine)
    fake = FakeRelay(set_relay(migrated_engine, connection_id).json()["pull_token"])
    tested = http(migrated_engine, fake).post(
        f"/api/v1/connections/{connection_id}/webhook/relay/test", headers=CSRF
    )
    assert tested.json() == {"ok": True, "waiting": 0, "error": None}

    fake.store("pull_request", merged(6), "d-1", secret)
    fake.store("pull_request", merged(6), "d-1", secret)  # redelivered
    fake.store("ping", {"zen": "hi"}, "d-2", secret)
    fake.store("pull_request", merged(6), "d-3", "not-the-secret")
    fake.store("pull_request", merged(6), "d-4", secret, body=b'{"tampered": true}')
    pull(migrated_engine, fake)

    assert fake.stored == {}  # every delivery was acknowledged
    assert {r.method for r in fake.requests} == {"GET", "DELETE"}
    assert deliveries(migrated_engine) == {"d-1": "queued", "d-2": "ignored"}
    with Session(migrated_engine) as db:
        assert {row.via for row in db.scalars(select(WebhookDelivery))} == {"relay"}
    row = the_relay(migrated_engine)
    assert (row.pulled, row.refused, row.waiting, row.last_error) == (3, 2, 0, None)
    # The latest refusal says which delivery and why; the body is never kept.
    assert (row.last_refusal or "").startswith("delivery d-4: ")
    assert row.last_refused_at is not None
    assert row.last_success_at is not None and row.lease_owner is None

    # The queued delivery is read like a direct one.
    assert run_webhooks(migrated_engine, github) >= 1
    assert deliveries(migrated_engine)["d-1"] == "processed"
    with Session(migrated_engine) as db:
        assert db.scalars(select(ChangeRecord)).first() is not None


def test_nothing_is_pulled_without_a_webhook_secret_or_with_a_wrong_token(
    migrated_engine: Engine, environment: None
) -> None:
    connection_id, secret, _ = set_up(migrated_engine)
    token = set_relay(migrated_engine, connection_id).json()["pull_token"]
    fake = FakeRelay("another-token")
    fake.store("pull_request", merged(6), "d-1", secret)
    pull(migrated_engine, fake)
    assert "refused the pull token" in (the_relay(migrated_engine).last_error or "")
    assert len(fake.stored) == 1

    fake.token = token
    http(migrated_engine).delete(f"/api/v1/connections/{connection_id}/webhook", headers=CSRF)
    pull(migrated_engine, fake)
    assert "set up the webhook secret first" in (the_relay(migrated_engine).last_error or "")
    # Kept at the relay until the secret is set up.
    assert len(fake.stored) == 1 and deliveries(migrated_engine) == {}


def test_removing_the_relay_or_the_connection_forgets_its_token(
    migrated_engine: Engine, environment: None
) -> None:
    connection_id, _, _ = set_up(migrated_engine)
    set_relay(migrated_engine, connection_id)
    removed = http(migrated_engine).delete(
        f"/api/v1/connections/{connection_id}/webhook/relay", headers=CSRF
    )
    assert removed.status_code == 204
    with Session(migrated_engine) as db:
        assert db.scalars(select(WebhookRelay)).first() is None
        assert db.get(StoredSecret, f"connection_relay_token:{connection_id}") is None

    set_relay(migrated_engine, connection_id)
    gone = http(migrated_engine).delete(f"/api/v1/connections/{connection_id}", headers=CSRF)
    assert gone.status_code == 204, gone.text
    with Session(migrated_engine) as db:
        assert db.scalars(select(WebhookRelay)).first() is None
        assert db.get(StoredSecret, f"connection_relay_token:{connection_id}") is None
