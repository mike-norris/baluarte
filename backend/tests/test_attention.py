"""Attention strip acknowledgements (docs/UX_REVIEW.md, ADR-0029)."""

from datetime import UTC, datetime, timedelta

import pytest
import test_policy_changes
from sqlalchemy import Engine, update
from sqlalchemy.orm import Session

from baluarte.db.models import AppUser, AttentionAcknowledgement

pytestmark = pytest.mark.db


def user(engine: Engine, subject: str) -> int:
    with Session(engine) as db:
        row = AppUser(issuer="https://idp.example.test", subject=subject)
        db.add(row)
        db.commit()
        return row.id


def test_an_acknowledged_message_stays_hidden_for_two_days_for_that_person_only(
    migrated_engine: Engine,
) -> None:
    ana, bea = user(migrated_engine, "ana"), user(migrated_engine, "bea")
    as_ana = test_policy_changes.client(migrated_engine, ana)

    response = as_ana.put("/api/v1/attention/acknowledgements/overdue", json={"level": 3})

    assert response.status_code == 200, response.text
    body = response.json()
    until = datetime.fromisoformat(body["until"])
    assert body["key"] == "overdue" and body["level"] == 3
    assert timedelta(days=2) - timedelta(minutes=1) < until - datetime.now(UTC) <= timedelta(days=2)
    listed = as_ana.get("/api/v1/attention/acknowledgements").json()["items"]
    assert [(item["key"], item["level"]) for item in listed] == [("overdue", 3)]
    as_bea = test_policy_changes.client(migrated_engine, bea)
    assert as_bea.get("/api/v1/attention/acknowledgements").json() == {"items": []}


def test_acknowledging_again_updates_the_level_and_restarts_the_wait(
    migrated_engine: Engine,
) -> None:
    ana = user(migrated_engine, "ana")
    as_ana = test_policy_changes.client(migrated_engine, ana)
    as_ana.put("/api/v1/attention/acknowledgements/collection", json={"level": 1})

    as_ana.put("/api/v1/attention/acknowledgements/collection", json={"level": 4})

    listed = as_ana.get("/api/v1/attention/acknowledgements").json()["items"]
    assert [(item["key"], item["level"]) for item in listed] == [("collection", 4)]


def test_run_out_and_withdrawn_acknowledgements_are_not_listed(migrated_engine: Engine) -> None:
    ana = user(migrated_engine, "ana")
    as_ana = test_policy_changes.client(migrated_engine, ana)
    as_ana.put("/api/v1/attention/acknowledgements/overdue", json={"level": 1})
    as_ana.put("/api/v1/attention/acknowledgements/compliance", json={"level": 2})
    with Session(migrated_engine) as db:
        db.execute(
            update(AttentionAcknowledgement)
            .where(AttentionAcknowledgement.key == "overdue")
            .values(until=datetime.now(UTC) - timedelta(seconds=1))
        )
        db.commit()

    assert as_ana.delete("/api/v1/attention/acknowledgements/compliance").status_code == 204

    assert as_ana.get("/api/v1/attention/acknowledgements").json() == {"items": []}


@pytest.mark.parametrize(
    ("key", "body"),
    [("Overdue", {"level": 1}), ("over-due", {"level": 1}), ("overdue", {"level": -1})],
)
def test_keys_and_levels_are_checked(
    migrated_engine: Engine, key: str, body: dict[str, int]
) -> None:
    ana = user(migrated_engine, "ana")

    response = test_policy_changes.client(migrated_engine, ana).put(
        f"/api/v1/attention/acknowledgements/{key}", json=body
    )

    assert response.status_code == 422
