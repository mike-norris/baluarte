"""Control reviews (M28.2): the accountable person reviews each period, missed periods stay due
and late reviews never move later ones, and the officer sees every control's standing."""

from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session
from test_control_mapping import analyst, auditor, codes
from test_control_mapping import gitlab_env as gitlab_env  # the fixture
from test_control_mapping import world as world  # the fixture
from test_evaluation_store import World
from test_finding_owners import Recorder
from test_own_controls import OWN, REVIEWED, own_controls, person

from baluarte.api.v1 import control_reviews, waiting
from baluarte.db.models import AppUser, AuditEvent
from baluarte.evidence import bundle, gaps
from baluarte.notifications import delivery, events
from baluarte.notifications.settings import NotificationSettings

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


def test_the_accountable_person_gets_an_inbox_task_per_control(world: World) -> None:
    riley = person(world.engine, "Riley Moss")
    control_id = control(world, accountable_user_id=riley, frequency="weekly")
    control(world, key="HR-02", name="Training", frequency="annual")

    tasks = analyst(world.engine, riley).get("/api/v1/waiting").json()["tasks"]
    others = analyst(world.engine, riley + 100).get("/api/v1/waiting").json()["tasks"]
    with Session(world.engine) as db:
        missed = waiting._review_tasks(
            db, SimpleNamespace(user_id=riley), date.today() + timedelta(days=15)
        )

    reviewing = [t for t in tasks if t["kind"] == "control_review"]
    assert [(t["id"], t["overdue"]) for t in reviewing] == [(control_id, False)]
    assert reviewing[0]["title"] == f"Review AC-01: {REVIEWED['name']}"
    assert [t for t in others if t["kind"] == "control_review"] == []
    assert len(missed) == 1 and missed[0].overdue
    assert missed[0].title.endswith("missed)")
    start = schedule(world, control_id, riley)["periods"][0]["start"]
    review(world, control_id, riley, period_start=start, outcome="works")
    after = analyst(world.engine, riley).get("/api/v1/waiting").json()["tasks"]
    assert [t for t in after if t["kind"] == "control_review"] == []


def test_reviews_are_emailed_once_due_and_once_overdue(world: World) -> None:
    with Session(world.engine) as db:
        row = AppUser(
            issuer="https://idp.example.test",
            subject="riley",
            display_name="Riley Moss",
            email="riley@example.test",
        )
        db.add(row)
        db.commit()
        riley = row.id
    settings = NotificationSettings.model_validate(
        {
            "email": {
                "enabled": True,
                "host": "smtp.example.test",
                "from_address": "baluarte@example.test",
                "recipients": ["team@example.test"],
            },
            "events": {"control_reviews": {"enabled": True, "channels": ["email"]}},
        }
    )
    with Session(world.engine) as db:
        db.execute(
            text(
                "INSERT INTO app_setting (key, value, updated_by) "
                "VALUES ('notifications', CAST(:value AS jsonb), 'test')"
            ),
            {"value": settings.model_dump_json()},
        )
        db.commit()
    control(world, accountable_user_id=riley, frequency="monthly")
    control(world, key="HR-02", name="Training", frequency="annual")
    today = datetime.now(UTC).replace(hour=9)

    with Session(world.engine) as db:
        assert "control_reviews" in events.due(events.load(db), today)
        assert events.compose_control_reviews(db, today, "https://baluarte.example") is not None
        assert events.compose_control_reviews(db, today) is None
        db.commit()
    recorder = Recorder()
    assert delivery.deliver(world.engine, sender_factory=recorder).sent == 2
    sent = {message.subject: to for _channel, to, message in recorder.sent}
    team = next(s for s in sent if "need attention" in s)
    due = next(s for s in sent if s.startswith("[Baluarte] Review AC-01 for "))
    assert sent[team] == ("team@example.test",)
    assert "Riley" not in team

    # Six weeks on: the month is missed, so one overdue email for it and one for the new month.
    later = today + timedelta(days=45)
    with Session(world.engine) as db:
        assert events.compose_control_reviews(db, later) is not None
        db.commit()
    again = Recorder()
    delivery.deliver(world.engine, sender_factory=again)
    subjects = [message.subject for _channel, _to, message in again.sent]
    assert any(s.endswith("is overdue") for s in subjects)
    assert due not in subjects


def test_the_evidence_calendar_lists_reviews_and_record_dates_and_exports(world: World) -> None:
    riley = person(world.engine, "Riley Moss")
    control_id = control(world, accountable_user_id=riley, frequency="monthly")
    review_by = date.today() + timedelta(days=30)
    created = analyst(world.engine, 1).post(
        OWN,
        json={
            **REVIEWED,
            "key": "PE-01",
            "name": "Office badges",
            "status_kind": "not_applicable",
            "review_by": review_by.isoformat(),
            "justification": "We have no office; everyone works remotely.",
        },
    )
    assert created.status_code == 201, created.text

    seen = auditor(world.engine).get("/api/v1/evidence-calendar").json()
    soon = auditor(world.engine).get("/api/v1/evidence-calendar", params={"days": 10}).json()
    exported = auditor(world.engine).get("/api/v1/evidence-calendar.csv")

    reviews_due = [e for e in seen["entries"] if e["kind"] == "review"]
    assert reviews_due[0]["path"] == f"/own-controls/{control_id}"
    assert reviews_due[0]["title"] == f"Review AC-01: {REVIEWED['name']}"
    assert not reviews_due[0]["overdue"]
    scoped = [e for e in seen["entries"] if e["kind"] == "out_of_scope"]
    assert [(e["title"], e["on"]) for e in scoped] == [
        ("PE-01: Office badges", review_by.isoformat())
    ]
    assert [e for e in soon["entries"] if e["kind"] == "out_of_scope"] == []
    assert [e["on"] for e in seen["entries"]] == sorted(e["on"] for e in seen["entries"])
    assert exported.status_code == 200
    assert exported.headers["content-type"].startswith("text/csv")
    lines = exported.text.splitlines()
    assert lines[0] == "Date,Overdue,Kind,Item,Detail,Link"
    assert any("Out of scope,PE-01: Office badges" in line for line in lines)


def test_a_missed_review_is_missing_evidence_and_reviews_go_into_packages(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    riley = person(world.engine, "Riley Moss")
    weekly = control(world, accountable_user_id=riley, frequency="weekly")
    start = schedule(world, weekly, riley)["periods"][0]["start"]
    review(world, weekly, riley, period_start=start, outcome="does_not_work", note="Gate is off")
    day = later(monkeypatch, 15)
    monkeypatch.setattr(gaps, "current_day", lambda _db: day)

    report = (
        auditor(world.engine)
        .get(
            "/api/v1/evidence-gaps",
            params={"framework": "own", "period_start": start, "period_end": day.isoformat()},
        )
        .json()
    )
    with Session(world.engine) as db:
        found = bundle.collect(
            db,
            reader=bundle.Reader(user_id=None, reviewer=True),
            today=day,
            period=(date.fromisoformat(start), day),
        )

    row = next(c for c in report["controls"] if c["own_id"] == weekly)
    # Two weeks ended: the first was reviewed, the second was missed.
    assert (row["reviews_due"], row["reviews_missed"]) == (2, 1)
    assert "missing" in row["gaps"]
    assert "1 scheduled review was missed in the period" in row["reasons"][0]
    assert [(r["control_id"], r["outcome"], r["note"]) for r in found.reviews] == [
        ("AC-01", "does_not_work", "Gate is off")
    ]
    assert found.summary()["control_reviews"] == 1
