"""Webhook deliveries pulled from a relay outside the network (roadmap M22.5).

Most deployments sit on a private network GitHub or Bitbucket cannot reach. They then deliver
webhooks to a **relay** on the internet that stores each delivery exactly as received, and the
worker pulls them from inside the network: nothing inbound is opened. The relay never holds the
webhook secret; Baluarte verifies the provider's signature on each pulled delivery as on a
direct one (``accept`` in ``baluarte.integrations.github.webhooks`` or ``bitbucket.webhooks``).
docs/WEBHOOK_RELAY.md is the guide and the contract.

**The contract** (``baluarte-relay/v1``), with ``Authorization: Bearer <pull token>``:

- ``GET <url>?limit=<n>``: the oldest stored deliveries first, at most ``n``, as
  ``{"deliveries": [{"id", "received_at", "headers", "body_base64", "body_sha256"}],
  "waiting": <how many are stored>}``. ``headers`` holds the delivery's headers by lower-case
  name. A relay deletes anything stored longer than 7 days.
- ``DELETE <url>?ids=<id>,<id>``: forget those deliveries (acknowledged).
- The provider's ``POST <url>`` stores a delivery; it needs no token.

**Each pull.** ``RelaySchedule`` runs on every worker loop. Every ``BALUARTE_RELAY_POLL_SECONDS``
(default 10) per relay, a worker takes the relay's lease, so two workers never pull the same
relay, then reads up to ``BATCH`` deliveries with no database transaction open. Each delivery is
checked against its SHA-256 and handed to ``accept`` with ``via='relay'``:

- accepted (``queued``, ``ignored`` or ``duplicate``) or refused for good (a signature that does
  not match, missing headers, not JSON): acknowledged, so the relay deletes it. Refusals are
  counted on the relay, never recorded as deliveries.
- refused for now (the webhook secret cannot be read): not acknowledged; the pull stops and the
  relay keeps it for the next one.

A connection without a webhook secret is not pulled: its deliveries could only be refused. A
pull that fails records the reason on the relay and is tried again at the next interval. The
relay's address is checked like a connection's (HTTPS, no private address) when it is saved and
before each pull.
"""

import base64
import binascii
import hashlib
import logging
import os
import socket
import uuid
from dataclasses import dataclass
from datetime import timedelta
from typing import Any
from urllib.parse import urlsplit

import httpx
from sqlalchemy import Engine, func, or_, select, update
from sqlalchemy.orm import Session

from baluarte.configuration.crypto import SecretUnavailable, load_secret_box
from baluarte.configuration.store import read_secret_value, secret_stored
from baluarte.connections import ConnectionRefused, Resolver, check_url, relay_token_name
from baluarte.db.models import GitLabInstance, WebhookRelay
from baluarte.integrations.bitbucket import webhooks as bitbucket_webhooks
from baluarte.integrations.github import webhooks

logger = logging.getLogger(__name__)

CONTRACT = "baluarte-relay/v1"
BATCH = 50
TIMEOUT = 15.0
LEASE = timedelta(minutes=2)
POLL_SECONDS = "BALUARTE_RELAY_POLL_SECONDS"
DEFAULT_POLL = 10.0
MAX_ERROR = 500


class RelayError(Exception):
    """The relay could not be read or acknowledged, with a reason safe to show to an admin."""


@dataclass(frozen=True)
class Delivery:
    id: str
    headers: dict[str, str]
    body: bytes | None  # None when the body did not match its SHA-256 or was not base64


@dataclass(frozen=True)
class Listing:
    deliveries: list[Delivery]
    waiting: int | None


@dataclass
class PullResult:
    pulled: int = 0
    refused: int = 0
    # Why the latest delivery of this pull was refused, with the provider's delivery ID.
    refusal: str | None = None
    acknowledged: int = 0
    waiting: int | None = None
    error: str | None = None


def check_relay_url(url: str, resolve: Resolver | None = None) -> str:
    """``url`` without a trailing slash; raises ConnectionRefused unless it is a public HTTPS
    address without credentials, query or fragment."""
    url = url.strip()
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname:
        raise ConnectionRefused("The relay's address must start with https://")
    if parts.username or parts.password or parts.query or parts.fragment:
        raise ConnectionRefused("The relay's address cannot hold credentials, a query or a #part")
    check_url(url, False, resolve)
    return url.rstrip("/")


def _text(value: Any) -> str | None:
    return value if isinstance(value, str) else None


def _delivery(item: Any) -> Delivery | None:
    if not isinstance(item, dict):
        return None
    raw_id = item.get("id")
    if isinstance(raw_id, bool) or not isinstance(raw_id, int | str) or str(raw_id) == "":
        return None
    headers_in = item.get("headers")
    headers = (
        {str(k).lower(): v for k, v in headers_in.items() if isinstance(v, str)}
        if isinstance(headers_in, dict)
        else {}
    )
    body: bytes | None
    try:
        body = base64.b64decode(_text(item.get("body_base64")) or "", validate=True)
    except (binascii.Error, ValueError):
        body = None
    digest = _text(item.get("body_sha256"))
    if body is not None and (digest is None or hashlib.sha256(body).hexdigest() != digest):
        body = None
    return Delivery(id=str(raw_id), headers=headers, body=body)


class RelayClient:
    """Reads and acknowledges a relay's deliveries; every error is a RelayError."""

    def __init__(self, url: str, token: str, transport: httpx.BaseTransport | None = None) -> None:
        self.url = url
        self.http = httpx.Client(
            timeout=TIMEOUT,
            transport=transport,
            follow_redirects=False,
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/json",
                "User-Agent": "Baluarte webhook relay",
                "X-Baluarte-Relay-Contract": CONTRACT,
            },
        )

    def __enter__(self) -> "RelayClient":
        return self

    def __exit__(self, *_: object) -> None:
        self.http.close()

    def _call(self, method: str, params: dict[str, Any]) -> httpx.Response:
        try:
            response = self.http.request(method, self.url, params=params)
        except httpx.HTTPError as error:
            raise RelayError(f"the relay could not be reached ({type(error).__name__})") from error
        if response.status_code in (401, 403):
            raise RelayError("the relay refused the pull token")
        if response.status_code == 404:
            raise RelayError("nothing answers at the relay's address (404)")
        if response.status_code >= 300:
            raise RelayError(f"the relay answered {response.status_code}")
        return response

    def listing(self, limit: int = BATCH) -> Listing:
        response = self._call("GET", {"limit": limit})
        try:
            body = response.json()
        except ValueError as error:
            raise RelayError("the relay did not answer with JSON") from error
        items = body.get("deliveries") if isinstance(body, dict) else None
        if not isinstance(items, list):
            raise RelayError("the relay's answer has no list of deliveries")
        waiting = body.get("waiting")
        found = [d for d in (_delivery(item) for item in items[:limit]) if d is not None]
        return Listing(
            deliveries=found,
            waiting=waiting if type(waiting) is int and waiting >= 0 else None,
        )

    def acknowledge(self, ids: list[str]) -> None:
        for start in range(0, len(ids), BATCH):
            self._call("DELETE", {"ids": ",".join(ids[start : start + BATCH])})


def _hooks(db: Session, connection_id: int) -> Any:
    """The webhook module for the connection's provider: GitHub's or Bitbucket's."""
    connection = db.get(GitLabInstance, connection_id)
    return bitbucket_webhooks if connection and connection.provider == "bitbucket" else webhooks


def delivery_name(delivery: Delivery) -> str:
    """The provider's own ID of a delivery, for messages."""
    headers = delivery.headers
    return headers.get("x-github-delivery") or headers.get("x-request-uuid") or "unknown"


def _accept_one(
    engine: Engine, connection_id: int, delivery: Delivery
) -> tuple[bool | None, str | None]:
    """True when accepted, False when refused for good, None when it may be accepted later;
    with the reason when it is not accepted."""
    if delivery.body is None:
        return False, "its body was damaged at the relay (it does not match its SHA-256)"
    headers = delivery.headers
    with Session(engine) as db:
        hooks = _hooks(db, connection_id)
        try:
            hooks.accept(
                db,
                connection_id,
                delivery.body,
                headers.get(hooks.SIGNATURE_HEADER.lower()),
                headers.get(hooks.EVENT_HEADER.lower()),
                headers.get(hooks.DELIVERY_HEADER.lower()),
                via="relay",
            )
        except webhooks.Refused as refused:
            return (False if refused.permanent else None), str(refused)
        db.commit()
    return True, None


def pull(
    engine: Engine,
    connection_id: int,
    url: str,
    token: str,
    transport: httpx.BaseTransport | None = None,
    resolve: Resolver | None = None,
) -> PullResult:
    """Pull, verify and acknowledge one batch of a relay's deliveries."""
    result = PullResult()
    try:
        check_relay_url(url, resolve)
        with RelayClient(url, token, transport) as client:
            listing = client.listing()
            done: list[str] = []
            for delivery in listing.deliveries:
                accepted, why = _accept_one(engine, connection_id, delivery)
                if accepted is None:
                    result.error = "the webhook secret cannot be read; deliveries are kept"
                    break
                done.append(delivery.id)
                if accepted:
                    result.pulled += 1
                else:
                    result.refused += 1
                    result.refusal = f"delivery {delivery_name(delivery)[:64]}: {why}"[:MAX_ERROR]
                    logger.warning(
                        "relay delivery refused",
                        extra={"connection_id": connection_id, "reason": result.refusal},
                    )
            if done:
                client.acknowledge(done)
                result.acknowledged = len(done)
            if listing.waiting is not None:
                result.waiting = max(listing.waiting - len(done), 0)
    except (RelayError, ConnectionRefused) as error:
        result.error = str(error)[:MAX_ERROR]
    return result


def test(
    url: str,
    token: str,
    transport: httpx.BaseTransport | None = None,
    resolve: Resolver | None = None,
) -> int | None:
    """How many deliveries the relay holds (None if it does not say); raises RelayError or
    ConnectionRefused when it cannot be pulled."""
    check_relay_url(url, resolve)
    with RelayClient(url, token, transport) as client:
        return client.listing(limit=1).waiting


def _poll_seconds() -> float:
    raw = os.environ.get(POLL_SECONDS)
    if raw is None or raw.strip() == "":
        return DEFAULT_POLL
    try:
        value = float(raw)
    except ValueError:
        return DEFAULT_POLL
    return min(max(value, 2.0), 3600.0)


class RelaySchedule:
    """A worker tick: pull every relay that is due, one worker per relay at a time."""

    def __init__(
        self,
        engine: Engine,
        transport: httpx.BaseTransport | None = None,
        owner: str | None = None,
        resolve: Resolver | None = None,
    ) -> None:
        self.engine = engine
        self.transport = transport
        self.resolve = resolve
        self.owner = owner or f"{socket.gethostname()}:{os.getpid()}:{uuid.uuid4().hex[:8]}"
        self.every = timedelta(seconds=_poll_seconds())

    def _claim(self) -> list[tuple[int, int, str]]:
        """(relay id, connection id, url) of the relays this worker now holds."""
        with Session(self.engine) as db:
            now = select(func.now()).scalar_subquery()
            due = (
                select(WebhookRelay.id)
                .join(GitLabInstance, GitLabInstance.id == WebhookRelay.instance_id)
                .where(
                    WebhookRelay.next_pull_at <= func.now(),
                    or_(WebhookRelay.lease_until.is_(None), WebhookRelay.lease_until < func.now()),
                    GitLabInstance.removed_at.is_(None),
                    GitLabInstance.provider.in_(("github", "bitbucket")),
                )
                .with_for_update(skip_locked=True)
            )
            rows = db.execute(
                update(WebhookRelay)
                .where(WebhookRelay.id.in_(due))
                .values(lease_owner=self.owner, lease_until=now + LEASE)
                .returning(WebhookRelay.id, WebhookRelay.instance_id, WebhookRelay.url)
                .execution_options(synchronize_session=False)
            ).all()
            db.commit()
        return [(row[0], row[1], row[2]) for row in rows]

    def _token(self, connection_id: int) -> tuple[str | None, str | None]:
        """The pull token, or why the relay is not pulled now."""
        with Session(self.engine) as db:
            if not secret_stored(db, webhooks.secret_name(connection_id)):
                return None, "set up the webhook secret first; deliveries are kept until then"
            try:
                token = read_secret_value(db, relay_token_name(connection_id), load_secret_box())
            except SecretUnavailable:
                return None, "the pull token cannot be read (BALUARTE_SECRET_KEY_FILE)"
        if token is None:
            return None, "the relay has no pull token; set it up again"
        return token, None

    def pull_one(self, relay_id: int, connection_id: int, url: str) -> PullResult:
        token, why_not = self._token(connection_id)
        result = (
            PullResult(error=why_not)
            if token is None
            else pull(self.engine, connection_id, url, token, self.transport, self.resolve)
        )
        values: dict[str, Any] = {
            "lease_owner": None,
            "lease_until": None,
            "last_pulled_at": func.now(),
            "last_error": result.error,
            # A full batch is followed at once by the next.
            "next_pull_at": func.now()
            + (timedelta(0) if result.acknowledged >= BATCH else self.every),
            "pulled": WebhookRelay.pulled + result.pulled,
            "refused": WebhookRelay.refused + result.refused,
        }
        if result.refusal is not None:
            values["last_refused_at"] = func.now()
            values["last_refusal"] = result.refusal
        if token is not None and (result.error is None or result.acknowledged):
            values["last_success_at"] = func.now()
        if result.waiting is not None or result.error is None:
            values["waiting"] = result.waiting
        with Session(self.engine) as db:
            db.execute(
                update(WebhookRelay)
                .where(WebhookRelay.id == relay_id, WebhookRelay.lease_owner == self.owner)
                .values(**values)
            )
            db.commit()
        if result.error:
            logger.warning(
                "webhook relay of connection %s: %s",
                connection_id,
                result.error,
                extra={"event": "webhook_relay.pull_failed", "connection_id": connection_id},
            )
        return result

    def __call__(self) -> None:
        for relay_id, connection_id, url in self._claim():
            try:
                self.pull_one(relay_id, connection_id, url)
            except Exception as error:  # never stop the worker loop
                logger.warning(
                    "webhook relay of connection %s failed (%s)",
                    connection_id,
                    type(error).__name__,
                )
