"""Waiting for you (roadmap M21.1): each sandbox persona's decisions and tasks, from one request."""

from typing import Any

import pytest
import test_policy_changes
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session
from test_sandbox_seed import NOW, sandbox_db

from baluarte.db.models import AppUser
from baluarte.sandbox.personas import BY_KEY
from baluarte.sandbox.seed import seed

pytestmark = pytest.mark.db

__all__ = ["sandbox_db"]


def waiting(engine: Engine, key: str) -> dict[str, Any]:
    persona = BY_KEY[key]
    with Session(engine) as db:
        user_id = db.scalar(select(AppUser.id).where(AppUser.email == persona.email))
    assert user_id is not None, key
    response = test_policy_changes.client(engine, user_id, *persona.roles).get("/api/v1/waiting")
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def kinds(body: dict[str, Any]) -> set[str]:
    return {item["kind"] for item in body["decisions"]} | {task["kind"] for task in body["tasks"]}


def test_an_empty_deployment_waits_for_nothing(migrated_engine: Engine) -> None:
    body = test_policy_changes.client(migrated_engine, 1).get("/api/v1/waiting").json()

    assert body == {
        "decisions": [],
        "tasks": [],
        "partial": [],
        "counts": {"total": 0, "overdue": 0},
    }


def test_each_persona_sees_what_waits_for_them(sandbox_db: Engine) -> None:
    assert seed(sandbox_db, NOW) is not None

    morgan = waiting(sandbox_db, "morgan")
    fran = waiting(sandbox_db, "fran")
    avery = waiting(sandbox_db, "avery")

    # Sam's last week waits for Morgan, the approver.
    assert "timesheet" in kinds(morgan)
    # Fran decides the pending classification and closes the month after the last close.
    assert {"classification", "period_close"} <= kinds(fran)
    # The auditor reviews the evidence Dana submitted, and approves no time or money.
    assert "evidence_item" in kinds(avery)
    assert not {"timesheet", "classification", "period_close"} & kinds(avery)
    for body in (morgan, fran, avery):
        assert body["counts"]["total"] == len(body["decisions"]) + len(body["tasks"])
        assert all(item["can_decide"] for item in body["decisions"])


def test_counts_match_the_list(sandbox_db: Engine) -> None:
    assert seed(sandbox_db, NOW) is not None
    persona = BY_KEY["fran"]
    with Session(sandbox_db) as db:
        user_id = db.scalar(select(AppUser.id).where(AppUser.email == persona.email))
    assert user_id is not None
    fran = test_policy_changes.client(sandbox_db, user_id, *persona.roles)

    assert fran.get("/api/v1/waiting/counts").json() == fran.get("/api/v1/waiting").json()["counts"]
