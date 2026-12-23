"""Period closing (roadmap M17.4): finance closes calendar months in order, freezing their cost
lines; closed months lock what takes effect inside them; later changes are posted as
adjustments when the next month closes; only the latest closed month reopens, with a reason."""

from datetime import date, timedelta
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import Engine, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session
from test_cost_classification import FIN, get, send, world
from test_exceptions import client_as
from test_people import HEADERS, user

from baluarte.auth.roles import Role
from baluarte.db.models import AuditEvent, PeriodClose
from baluarte.finance import periods
from baluarte.finance.locks import month_end
from baluarte.policy.changes import Actor

pytestmark = [pytest.mark.db, pytest.mark.usefixtures("project_time_recorded_before_m29_3")]


def close(engine: Engine, month: date, by: int, note: str | None = None) -> PeriodClose:
    """Close ``month`` as if today were the day after it ended."""
    with Session(engine, expire_on_commit=False) as db:
        row = periods.close(
            db, month, note, Actor(user_id=by, actor=f"user:{by}"), month_end(month) + timedelta(1)
        )
        db.commit()
        return row


def refused(engine: Engine, month: date, by: int, today: date | None = None) -> str:
    with Session(engine) as db:
        try:
            periods.close(
                db,
                month,
                None,
                Actor(user_id=by, actor=f"user:{by}"),
                today or month_end(month) + timedelta(1),
            )
        except periods.PeriodRefused as error:
            return error.code
        finally:
            db.rollback()
    raise AssertionError("closing was not refused")


def test_months_close_in_order_freeze_lines_and_post_later_changes_as_adjustments(
    migrated_engine: Engine,
) -> None:
    w = world(migrated_engine)
    lead, monday = w["lead"], w["monday"]
    money_id = user(migrated_engine, "money")
    money = client_as(migrated_engine, money_id, Role.FINANCE)
    books = client_as(migrated_engine, user(migrated_engine, "books"), Role.FINANCE)
    month = monday.replace(day=1)
    start = str(month - timedelta(days=40))

    # Priced and partly classified: acme/web as CapEx, acme/ops proposed but pending.
    send(money, "/currency", {"currency": "USD"})
    dev = get(money, "/people")["people"][0]
    rate = send(
        money,
        "/rates",
        {
            "person_id": dev["person_id"],
            "kind": "employee",
            "hourly_amount": "100",
            "currency": "USD",
            "effective_from": start,
        },
    )
    policy = send(money, "/policies", {"name": "P", "body": "ASC", "effective_from": start})
    version = policy["versions"][0]["id"]
    web = send(
        lead,
        "/classifications",
        {"reference": "acme/web", "treatment": "capex", "effective_from": start, "rationale": "R"},
    )
    send(books, f"/classifications/{web['id']}/approve", {"policy_version_id": version}, 200)
    ops = send(
        lead,
        "/classifications",
        {"reference": "acme/ops", "treatment": "opex", "effective_from": start, "rationale": "R"},
    )

    # Only finance closes; a month closes once it has ended, and only whole months.
    assert (
        w["boss"].post(f"{FIN}/periods", json={"month": "2026-01"}, headers=HEADERS).status_code
        == 403
    )
    assert lead.get(f"{FIN}/periods").status_code == 403
    assert refused(migrated_engine, month, money_id, today=month_end(month)) == "not_ended"
    today = date.today()
    current = money.post(f"{FIN}/periods", json={"month": f"{today:%Y-%m}"}, headers=HEADERS)
    assert (current.status_code, current.json()["detail"]["code"]) == (409, "not_ended")

    first = close(migrated_engine, month, money_id, note="November books")
    assert (first.lines, first.adjustments) == (3, 0)
    assert first.totals["capex"] == "200.00"
    assert first.totals["provisional"] == "150.00"  # acme/ops and the meeting
    assert first.totals["opex"] == "0"
    assert refused(migrated_engine, month, money_id) == "already_closed"
    assert (
        refused(migrated_engine, (month - timedelta(days=1)).replace(day=1), money_id)
        == "out_of_order"
    )
    assert (
        refused(migrated_engine, (month_end(month) + timedelta(days=40)).replace(day=1), money_id)
        == "out_of_order"
    )

    detail = get(money, f"/periods/{month:%Y-%m}")
    assert len(detail["lines"]) == 3
    assert {line["state"] for line in detail["lines"]} == {"actual", "provisional"}
    assert detail["close"]["closed_by"]["user_id"] == money_id
    listing = get(money, "/periods")
    assert listing["next_month"] == f"{periods.next_month(month):%Y-%m}"
    assert listing["pending_adjustments"] == []
    assert get(money, "/costs", since=str(monday), until=str(monday))["closed_through"] == str(
        month_end(month)
    )

    # Closed months are locked: nothing new takes effect inside them.
    inside = str(month_end(month))
    for path, body in (
        (
            "/rates",
            {
                "person_id": dev["person_id"],
                "kind": "employee",
                "hourly_amount": "120",
                "currency": "USD",
                "effective_from": inside,
            },
        ),
        (
            "/exchange-rates",
            {"currency": "EUR", "rate": "1.1", "effective_from": inside, "source": "ECB"},
        ),
    ):
        locked = money.post(f"{FIN}{path}", json=body, headers=HEADERS)
        assert (locked.status_code, locked.json()["detail"]["code"]) == (409, "closed_period")
    locked = lead.post(
        f"{FIN}/classifications",
        json={
            "category": "meeting",
            "treatment": "opex",
            "effective_from": inside,
            "rationale": "R",
        },
        headers=HEADERS,
    )
    assert (locked.status_code, locked.json()["detail"]["code"]) == (409, "closed_period")
    changed = money.post(f"{FIN}/currency", json={"currency": "EUR"}, headers=HEADERS)
    assert (changed.status_code, changed.json()["detail"]["code"]) == (409, "periods_closed")

    # A classification proposed before the close is approved afterwards, and the rate is ended:
    # the closed month does not change; the differences are pending adjustments.
    send(books, f"/classifications/{ops['id']}/approve", {"policy_version_id": version}, 200)
    pending = {a["reference"]: a for a in get(money, "/periods")["pending_adjustments"]}
    assert pending["acme/ops"]["kind"] == "changed"
    assert (pending["acme/ops"]["previous_state"], pending["acme/ops"]["state"]) == (
        "provisional",
        "actual",
    )
    assert Decimal(pending["acme/ops"]["opex_delta"]) == Decimal("100")
    assert Decimal(pending["acme/ops"]["provisional_delta"]) == Decimal("-100")
    assert Decimal(pending["acme/ops"]["amount_delta"]) == 0
    send(money, f"/rates/{rate['id']}/end", {"reason": "Wrong rate"}, 200)
    pending = {
        a["reference"] or a["category"]: a for a in get(money, "/periods")["pending_adjustments"]
    }
    assert set(pending) == {"acme/web#3", "acme/ops", "meeting"}
    assert Decimal(pending["acme/web#3"]["capex_delta"]) == Decimal("-200")
    assert pending["acme/web#3"]["state"] == "unpriced"
    detail_after = get(money, f"/periods/{month:%Y-%m}")
    assert detail_after["lines"] == detail["lines"]

    # Closing the next month posts them, pointing back to the month and the frozen line.
    following = periods.next_month(month)
    second = close(migrated_engine, following, money_id)
    assert (second.lines, second.adjustments) == (0, 3)
    assert second.totals["adjustments"]["capex"] == "-200.00"
    later = get(money, f"/periods/{following:%Y-%m}")
    assert {a["month"] for a in later["posted"]} == {f"{month:%Y-%m}"}
    frozen = {line["id"] for line in detail["lines"]}
    assert {a["previous_line_id"] for a in later["posted"]} <= frozen
    assert len(get(money, f"/periods/{month:%Y-%m}")["adjusted_by"]) == 3
    # Posted once: nothing more is pending.
    assert get(money, "/periods")["pending_adjustments"] == []

    # Only the latest closed month reopens, with a reason.
    early = money.post(f"{FIN}/periods/{month:%Y-%m}/reopen", json={"reason": "R"}, headers=HEADERS)
    assert (early.status_code, early.json()["detail"]["code"]) == (409, "not_latest")
    blank = money.post(
        f"{FIN}/periods/{following:%Y-%m}/reopen", json={"reason": ""}, headers=HEADERS
    )
    assert blank.status_code == 422
    reopened = send(money, f"/periods/{following:%Y-%m}/reopen", {"reason": "Late timesheet"}, 200)
    assert reopened["reopened_by"]["user_id"] == money_id
    # Its adjustments no longer count, so they are pending again; closing again posts them anew.
    assert len(get(money, "/periods")["pending_adjustments"]) == 3
    again = close(migrated_engine, following, money_id)
    assert again.id != second.id and again.adjustments == 3
    history = [c for c in get(money, "/periods")["closes"] if c["month"] == f"{following:%Y-%m}"]
    assert len(history) == 2
    assert sum(1 for c in history if c["reopened_at"]) == 1

    # Closes, frozen lines and adjustments are never rewritten or deleted.
    with Session(migrated_engine) as db:
        for statement, close_id in (
            ("UPDATE period_close SET note = 'x' WHERE id = :id", first.id),
            ("DELETE FROM period_close WHERE id = :id", first.id),
            ("UPDATE period_cost_line SET hours = 0 WHERE close_id = :id", first.id),
            ("DELETE FROM cost_adjustment WHERE close_id = :id", again.id),
        ):
            with pytest.raises(DBAPIError):
                db.execute(text(statement), {"id": close_id})
            db.rollback()
        actions = set(
            db.scalars(select(AuditEvent.action).where(AuditEvent.action.like("period.%"))).all()
        )
    assert actions == {"period.closed", "period.reopened", "period.adjustment_posted"}


def test_a_close_lists_time_not_yet_approved(migrated_engine: Engine) -> None:
    w: dict[str, Any] = world(migrated_engine)
    money_id = user(migrated_engine, "money")
    month = w["monday"].replace(day=1)
    row = close(migrated_engine, month, money_id)
    # The approved week is not outstanding; nothing else was recorded.
    assert all(o["state"] != "approved" for o in row.totals["outstanding"])
    assert row.digest and len(row.digest) == 64
