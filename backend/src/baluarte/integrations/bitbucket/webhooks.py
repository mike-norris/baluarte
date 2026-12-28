"""Signed Bitbucket webhooks (roadmap M31.5; docs/BITBUCKET_INTEGRATION.md#webhooks).

A Bitbucket connection with a webhook secret accepts deliveries at
``POST /api/v1/webhooks/bitbucket/<connection id>``, or pulls them from a relay
(``baluarte.integrations.github.relay``); both go through ``accept``, as GitHub's do:

1. ``X-Hub-Signature`` is checked before anything is parsed: ``sha256=`` and the HMAC-SHA256 of
   the raw body under the secret, compared in constant time. Bitbucket sends it only for a
   webhook with a secret, so a webhook without one is refused.
2. The delivery is recorded once per ``X-Request-UUID``; a repeat does nothing. Only the body's
   SHA-256, the event key and the repository are kept.
3. An event Baluarte acts on queues a ``bitbucket.webhook`` job:

   - pushes, merged, approved or unapproved pull requests, and build statuses: the repository's
     changes are read (``baluarte.integrations.bitbucket.changes``);
   - a repository created, updated, moved or deleted, and any event about a repository not yet in
     the inventory: a full ``bitbucket.collect`` is queued, unless one is already waiting.

   Every other event key is recorded as ``ignored``.

Branch restrictions and permissions have no webhook events: the scheduled collection reads them.
"""

import json
import logging
import re
from datetime import datetime
from typing import Any, Literal

import httpx
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from baluarte.changes import settings as change_settings
from baluarte.configuration.crypto import SecretUnavailable, load_secret_box
from baluarte.configuration.store import read_secret_value
from baluarte.connections import ConnectionRefused, bitbucket_connection, webhook_secret_name
from baluarte.db.models import GitLabInstance, WebhookDelivery
from baluarte.evidence.observations import Provenance
from baluarte.integrations.bitbucket import changes as bitbucket_changes
from baluarte.integrations.bitbucket.client import BitbucketClient, provider_id
from baluarte.integrations.bitbucket.jobs import COLLECT as BITBUCKET_COLLECT
from baluarte.integrations.github.webhooks import (
    MAX_BODY,
    NOT_SET_UP,
    Outcome,
    Refused,
    full_collection,
    record_delivery,
    settle,
    verified,
)
from baluarte.integrations.gitlab import changes as gitlab_changes
from baluarte.integrations.gitlab.client import GitLabError
from baluarte.jobs.queue import ClaimedJob
from baluarte.policy.evaluation.runner import request_connection_evaluation

logger = logging.getLogger(__name__)

WEBHOOK = "bitbucket.webhook"
SIGNATURE_HEADER = "X-Hub-Signature"
EVENT_HEADER = "X-Event-Key"
DELIVERY_HEADER = "X-Request-UUID"
DELIVERY_ID = re.compile(r"^\{?[A-Za-z0-9-]{1,98}\}?$")
EVENT_KEY = re.compile(r"^[a-z_]{1,32}:[a-z_]{1,64}$")

Read = Literal["changes", "organization"]
READS: dict[str, Read] = {
    "repo:push": "changes",
    "pullrequest:fulfilled": "changes",
    "pullrequest:approved": "changes",
    "pullrequest:unapproved": "changes",
    "repo:commit_status_created": "changes",
    "repo:commit_status_updated": "changes",
    "repo:created": "organization",
    "repo:updated": "organization",
    "repo:transfer": "organization",
    "repo:deleted": "organization",
    "project:updated": "organization",
}
# The events to subscribe the webhook to.
EVENTS = [
    "repo:push",
    "repo:updated",
    "repo:commit_status_created",
    "repo:commit_status_updated",
    "pullrequest:fulfilled",
    "pullrequest:approved",
    "pullrequest:unapproved",
]


def valid_headers(event: str | None, delivery_id: str | None) -> bool:
    return bool(event and EVENT_KEY.match(event) and delivery_id and DELIVERY_ID.match(delivery_id))


def _repository_id(payload: dict[str, Any]) -> int | None:
    repository = payload.get("repository")
    return provider_id(repository.get("uuid")) if isinstance(repository, dict) else None


def accept(
    db: Session,
    connection_id: int,
    body: bytes,
    supplied: str | None,
    event: str | None,
    delivery_id: str | None,
    via: Literal["direct", "relay"] = "direct",
) -> Outcome:
    """Verify one delivery and record it, or raise ``Refused``. The caller commits."""
    if not valid_headers(event, delivery_id):
        raise Refused(400, "X-Event-Key and X-Request-UUID are required")
    if len(body) > MAX_BODY:
        raise Refused(413, "The delivery is too large")
    connection = db.get(GitLabInstance, connection_id)
    if connection is None or connection.provider != "bitbucket" or connection.removed_at:
        raise Refused(404, NOT_SET_UP)
    try:
        secret = read_secret_value(db, webhook_secret_name(connection_id), load_secret_box())
    except SecretUnavailable as error:
        raise Refused(503, "The webhook secret cannot be read", permanent=False) from error
    if secret is None:
        raise Refused(404, NOT_SET_UP)
    if not verified(secret, body, supplied):
        raise Refused(401, "The signature does not match")
    try:
        payload: Any = json.loads(body)
    except ValueError as error:
        raise Refused(400, "The body is not JSON") from error
    if not isinstance(payload, dict):
        raise Refused(400, "The body is not a JSON object")
    outcome, _ = record_delivery(
        db,
        connection,
        str(delivery_id),
        str(event),
        None,
        _repository_id(payload),
        body,
        None if connection.paused else READS.get(str(event)),
        WEBHOOK,
        via,
    )
    return outcome


def _events(read: Read) -> list[str]:
    return [event for event, wanted in READS.items() if wanted == read]


def make_handle(transport: httpx.BaseTransport | None = None) -> Any:
    def handle(job: ClaimedJob, engine: Engine) -> None:
        delivery_ref = job.payload.get("delivery")
        with Session(engine) as db:
            delivery = (
                db.get(WebhookDelivery, delivery_ref) if isinstance(delivery_ref, int) else None
            )
            if delivery is None or delivery.status != "queued":
                return  # an earlier read covered it
            started: datetime = db.execute(select(func.now())).scalar_one()
            db.expunge(delivery)
        read = READS.get(delivery.event)
        if read is None:
            settle(engine, delivery, "organization", [delivery.event], started, "ignored")
            return
        target = next(
            (
                target
                for target in gitlab_changes.change_targets(engine, delivery.instance_id)
                if target.gitlab_id == delivery.repository_id
            ),
            None,
        )
        events = _events(read)
        if read == "organization" or target is None:
            full_collection(engine, delivery, BITBUCKET_COLLECT)
            settle(engine, delivery, read, events, started, "processed")
            return
        try:
            with Session(engine) as db:
                _, credential, timeout = bitbucket_connection(
                    db, delivery.instance_id, load_secret_box()
                )
                options = change_settings.load(db)
                db.commit()
            with BitbucketClient(
                credential, timeout_seconds=timeout, transport=transport
            ) as client:
                result = gitlab_changes.collect(
                    None,
                    engine,
                    delivery.instance_id,
                    options,
                    Provenance(None, job.id),
                    reader=bitbucket_changes.reader(client),
                    provider="Bitbucket",
                    only={target.row_id},
                )
        except (GitLabError, ConnectionRefused, SecretUnavailable) as error:
            settle(engine, delivery, read, events, started, "failed", str(error)[:500])
            logger.warning("bitbucket webhook %s: %s", delivery.delivery_id, error)
            return
        if result.failed_projects or result.rejected:
            # The next scheduled collection reads them again.
            reason = "the repository's changes could not be read"
            settle(engine, delivery, read, events, started, "failed", reason)
        else:
            settle(engine, delivery, read, events, started, "processed")
        with Session(engine) as db:
            request_connection_evaluation(db, "webhook", delivery.instance_id)
            db.commit()

    return handle
