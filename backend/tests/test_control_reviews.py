"""Control reviews (M28.2): the accountable person reviews each period, missed periods stay due
and late reviews never move later ones, and the officer sees every control's standing."""

from datetime import date, timedelta
from typing import Any

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session
from test_control_mapping import analyst, auditor, codes
from test_control_mapping import gitlab_env as gitlab_env  # the fixture
from test_control_mapping import world as world  # the fixture
from test_evaluation_store import World
from test_own_controls import OWN, REVIEWED, own_controls, person

from baluarte.api.v1 import control_reviews
from baluarte.db.models import AuditEvent

pytestmark = pytest.mark.db


def control(world: World, **body: Any) -> int:
    response = analyst(world.engine, 1).post(OWN, json={**REVIEWED, **body})
    assert response.status_code == 201, response.text
    return int(own_controls(world.engine)[body.get("key", REVIEWED["key"])]["id"])


def later(monkeypatch: pytest.MonkeyPatch, days: int) -> date:
    day = date.today() + timedelta(days=days)
    monkeypatch.setattr(control_reviews, "today", lambda _db: day)
    return day


def schedule(world: World, control_id: int, user_id: int = 7) -> dict[str, Any]:
    response = analyst(world.engine, user_id).get(f"{OWN}/{control_id}/reviews")
    assert response.status_code == 200, response.text
    return dict(response.json())


def review(world: World, control_id: int, user_id: int, **body: Any) -> Any:
    return analyst(world.engine, user_id).post(f"{OWN}/{control_id}/reviews", json=body)


def test_the_accountable_person_reviews_the_current_period(world: World) -> None:
    riley = person(world.engine, "Riley Moss")
    control_id = control(world, accountable_user_id=riley, frequency="monthly")

    seen = schedule(world, control_id, riley)
    other = schedule(world, control_id, riley + 100)
    current = seen["periods"][0]
    not_mine = review(
        world, control_id, riley + 100, period_start=current["start"], outcome="works"
    )
    nothing_said = review(
        world, control_id, riley, period_start=current["start"], outcome="does_not_work"
    )
    future = review(
        world, control_id, riley, period_start=seen["periods"][1]["start"], outcome="works"
    )
    unknown = review(world, control_id, riley, period_start="2001-01-01", outcome="works")
    no_item = review(
        world,
        control_id,
        riley,
        period_start=current["start"],
        outcome="works",
        evidence_item_ids=[999999],
    )
    done = review(world, control_id, riley, period_start=current["start"], outcome="works")

    assert (seen["reviewed"], seen["can_review"], other["can_review"]) == ("monthly", True, False)
    assert [p["state"] for p in seen["periods"]] == ["due", "upcoming"]
    assert date.fromisoformat(current["start"]) <= date.today()
    assert not_mine.status_code == 403
    assert codes(nothing_said) == ["note_required"]
    assert codes(future) == ["period_not_started"]
    assert codes(unknown) == ["period_unknown"]
    assert codes(no_item) == ["evidence_unknown"]
    assert done.status_code == 201, done.text
    body = done.json()
    assert [p["state"] for p in body["periods"]] == ["reviewed", "upcoming"]
    assert body["reviews"][0] | {"reviewed_at": None} == {
        "id": body["reviews"][0]["id"],
        "period_start": current["start"],
        "period_end": current["end"],
        "outcome": "works",
        "note": None,
        "version": 1,
        "evidence_item_ids": [],
        "reviewed_by": {"user_id": riley, "display_name": "Riley Moss"},
        "reviewed_at": None,
        "late": False,
    }


def test_a_missed_period_stays_due_and_a_late_review_moves_nothing(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    riley = person(world.engine, "Riley Moss")
    control_id = control(world, accountable_user_id=riley, frequency="weekly")
    later(monkeypatch, 15)

    before = schedule(world, control_id, riley)
    missed = [p for p in before["periods"] if p["state"] == "overdue"]
    late = review(world, control_id, riley, period_start=missed[0]["start"], outcome="works")
    after = late.json()

    assert len(missed) >= 2
    assert before["overdue"] == len(missed)
    assert after["overdue"] == len(missed) - 1
    assert [(p["start"], p["end"]) for p in after["periods"]] == [
        (p["start"], p["end"]) for p in before["periods"]
    ]
    with Session(world.engine) as db:
        details = db.scalars(
            select(AuditEvent.details).where(AuditEvent.action == "own_control.reviewed")
        ).one()
    assert (details["late"], details["period_start"]) == (True, missed[0]["start"])


def test_the_officer_sees_problems_and_controls_with_no_one_to_ask(world: World) -> None:
    riley = person(world.engine, "Riley Moss")
    checked = control(world, accountable_user_id=riley, frequency="continuous")
    control(world, key="HR-02", name="Training", frequency="annual")
    analyst(world.engine, 1).post(
        OWN,
        json={
            **REVIEWED,
            "key": "OLD-1",
            "name": "Gone",
            "frequency": "annual",
            "retired": True,
            "justification": "Replaced by a newer control entirely.",
        },
    )
    start = schedule(world, checked, riley)["periods"][0]["start"]
    review(world, checked, riley, period_start=start, outcome="does_not_work", note="Gate is off")

    standings = auditor(world.engine).get("/api/v1/control-reviews").json()
    rows = {row["key"]: row for row in standings["controls"]}

    assert set(rows) == {"AC-01", "HR-02"}
    assert rows["AC-01"]["reviewed"] == "quarterly"
    assert rows["AC-01"]["problem"]["note"] == "Gate is off"
    assert rows["AC-01"]["due"] is None
    assert rows["HR-02"]["accountable"] is None
    assert (rows["HR-02"]["reviewed"], rows["HR-02"]["due"], rows["HR-02"]["next"]) == (
        "annual",
        None,
        None,
    )

    review(world, checked, riley, period_start=start, outcome="works")
    fixed = auditor(world.engine).get("/api/v1/control-reviews").json()["controls"]
    assert [row["problem"] for row in fixed if row["key"] == "AC-01"] == [None]


def test_reviews_are_append_only(world: World) -> None:
    riley = person(world.engine, "Riley Moss")
    control_id = control(world, accountable_user_id=riley, frequency="monthly")
    start = schedule(world, control_id, riley)["periods"][0]["start"]
    review_id = review(world, control_id, riley, period_start=start, outcome="works").json()[
        "reviews"
    ][0]["id"]

    for statement in (
        "UPDATE own_control_review SET outcome = 'does_not_work', note = 'x' WHERE id = :id",
        "DELETE FROM own_control_review WHERE id = :id",
    ):
        with world.engine.begin() as connection, pytest.raises(DBAPIError):
            connection.execute(text(statement), {"id": review_id})
