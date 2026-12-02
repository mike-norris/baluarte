"""Dependencies, risks, assumptions and delivery status (roadmap M18.3)."""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import Engine, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session
from test_exceptions import client_as
from test_people import user
from test_planning_structure import call

from baluarte.auth.roles import Role
from baluarte.db.models import AuditEvent

pytestmark = pytest.mark.db


def test_dependencies_risks_assumptions_and_status(migrated_engine: Engine) -> None:
    owner = user(migrated_engine, "plan")
    lead = client_as(migrated_engine, owner, Role.MANAGER)
    reader = client_as(migrated_engine, user(migrated_engine, "ana"), Role.ANALYST)
    today = datetime.now(UTC).date()

    def make(level: str, name: str, parent: int | None = None, **extra: Any) -> Any:
        body = {"level": level, "name": name, "parent_id": parent, **extra}
        return call(lead, "POST", "/items", body, 201)

    portfolio = make("portfolio", "Platform")
    program = make("program", "Payments", portfolio["id"])
    a = make("initiative", "Checkout", program["id"])
    b = make("initiative", "Ledger", program["id"], target_on=str(today - timedelta(days=3)))
    c = make("initiative", "Fraud", program["id"])
    beta = make("milestone", "Beta", a["id"], target_on=str(today - timedelta(days=1)))

    def depend(item: dict[str, Any], on: dict[str, Any], expected: int = 201, **extra: Any) -> Any:
        body = {"depends_on_id": on["id"], **extra}
        return call(lead, "POST", f"/items/{item['id']}/dependencies", body, expected)

    # Dependencies: initiatives and milestones only, not on itself, no blocks cycles.
    assert depend(program, a, 422)["detail"]["code"] == "level"
    assert depend(a, a, 422)["detail"]["code"] == "depends_on"
    ab = depend(a, b, reason="Needs the ledger API")
    assert ab["late"] is True and ab["depends_on_name"] == "Ledger"
    assert depend(a, b, 409)["detail"]["code"] == "exists"
    depend(b, c)
    assert depend(c, a, 409)["detail"]["code"] == "cycle"
    related = depend(c, a, kind="relates")
    assert related["late"] is False
    assert reader.post(
        f"/api/v1/portfolio/items/{a['id']}/dependencies", json={"depends_on_id": b["id"]}
    ).status_code in (403, 422)
    both = call(reader, "GET", f"/items/{a['id']}/dependencies")
    assert {d["id"] for d in both} == {ab["id"], related["id"]}
    # Done work is no longer late; ending needs a reason and happens once.
    call(lead, "PATCH", f"/items/{b['id']}", {"state": "done"})
    assert call(reader, "GET", f"/items/{a['id']}/dependencies")[0]["late"] is False
    call(lead, "POST", f"/dependencies/{related['id']}/end", {"reason": "No longer related"})
    again = call(lead, "POST", f"/dependencies/{related['id']}/end", {"reason": "x"}, 409)
    assert again["detail"]["code"] == "ended"
    assert depend(c, a, 201, kind="relates")["kind"] == "relates"

    # Risks: accepting needs a reason; every change is kept.
    risk = call(
        lead,
        "POST",
        f"/items/{a['id']}/risks",
        {
            "title": "Card network delay",
            "likelihood": "medium",
            "impact": "high",
            "owner_user_id": owner,
            "review_on": str(today),
        },
        201,
    )
    assert risk["state"] == "open" and risk["review_due"] is True
    assert risk["owner"]["user_id"] == owner
    refused = call(lead, "PATCH", f"/risks/{risk['id']}", {"state": "accepted"}, 422)
    assert refused["detail"]["code"] == "state_reason"
    accepted = call(
        lead,
        "PATCH",
        f"/risks/{risk['id']}",
        {"state": "accepted", "state_reason": "Vendor SLA covers it", "reason": "Review"},
    )
    assert accepted["state"] == "accepted"
    assert {h["field"] for h in accepted["history"]} == {"state", "state_reason"}
    cleared = call(lead, "PATCH", f"/risks/{risk['id']}", {"state_reason": None}, 422)
    assert cleared["detail"]["code"] == "state_reason"
    assert (
        call(lead, "PATCH", f"/risks/{risk['id']}", {"title": None}, 422)["detail"]["code"]
        == "title"
    )
    closed = call(lead, "PATCH", f"/risks/{risk['id']}", {"state": "closed", "review_on": None})
    assert closed["review_due"] is False and closed["review_on"] is None
    call(
        lead,
        "POST",
        f"/items/{beta['id']}/risks",
        {"title": "x", "likelihood": "low", "impact": "low"},
        201,
    )

    # Assumptions: initiatives only; checked and marked held or broken.
    assert (
        call(lead, "POST", f"/items/{beta['id']}/assumptions", {"statement": "x"}, 422)["detail"][
            "code"
        ]
        == "level"
    )
    assumption = call(
        lead,
        "POST",
        f"/items/{a['id']}/assumptions",
        {"statement": "The PSP keeps its API stable", "check_by": str(today)},
        201,
    )
    assert assumption["check_due"] is True
    broken = call(
        lead,
        "PATCH",
        f"/assumptions/{assumption['id']}",
        {"state": "broken", "reason": "v3 announced"},
    )
    assert broken["state"] == "broken" and broken["history"][0]["reason"] == "v3 announced"

    # Delivery status: a manager's report, kept beside the providers' view and milestone dates.
    assert (
        call(lead, "POST", f"/items/{beta['id']}/status", {"status": "at_risk"}, 422)["detail"][
            "code"
        ]
        == "level"
    )
    call(lead, "POST", f"/items/{a['id']}/status", {"status": "on_track"}, 201)
    call(lead, "POST", f"/items/{a['id']}/status", {"status": "at_risk", "note": "PSP v3"}, 201)
    standing = call(reader, "GET", f"/items/{a['id']}/standing")
    assert [s["status"] for s in standing["statuses"]] == ["at_risk", "on_track"]
    assert standing["milestones"] == [
        {
            "id": beta["id"],
            "name": "Beta",
            "state": "proposed",
            "target_on": str(today - timedelta(days=1)),
            "late": True,
        }
    ]
    assert standing["open_risks"] == 0 and standing["broken_assumptions"] == 1
    assert "issues_open" in standing["delivery"] and "score" not in standing
    assert reader.get(f"/api/v1/portfolio/items/{beta['id']}/standing").status_code == 404

    # Nothing is deleted or rewritten.
    with Session(migrated_engine) as db:
        ids = {"dep": ab["id"], "risk": risk["id"], "item": c["id"], "assumption": assumption["id"]}
        for statement in (
            "DELETE FROM plan_dependency WHERE id = :dep",
            "UPDATE plan_dependency SET kind = 'relates' WHERE id = :dep",
            "DELETE FROM plan_risk WHERE id = :risk",
            "UPDATE plan_risk SET item_id = :item WHERE id = :risk",
            "DELETE FROM plan_assumption WHERE id = :assumption",
            "UPDATE plan_record_change SET reason = 'x'",
            "DELETE FROM plan_status",
        ):
            with pytest.raises(DBAPIError):
                db.execute(text(statement), ids)
            db.rollback()
        actions = set(
            db.scalars(
                select(AuditEvent.action).where(
                    AuditEvent.resource_type.in_(
                        ("plan_dependency", "plan_risk", "plan_assumption", "plan_status")
                    )
                )
            ).all()
        )
    assert actions == {
        "plan_dependency.added",
        "plan_dependency.ended",
        "plan_risk.created",
        "plan_risk.changed",
        "plan_assumption.created",
        "plan_assumption.changed",
        "plan_status.reported",
    }
