"""Calendars for time capture (roadmap M16.2): the deployment-wide timesheet period with its
history, work schedules, holiday calendars, leave types, and a person's expected time."""

from datetime import date, timedelta
from typing import Any

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError
from test_exceptions import client_as
from test_people import HEADERS, PEOPLE, admin, post, user

from baluarte.auth.roles import Role
from baluarte.db.models import TimePeriod
from baluarte.timecapture import calendars

pytestmark = pytest.mark.db

CAL = "/api/v1/calendars"


def row(kind: str, start: date, week: int | None = None, ident: int = 1) -> TimePeriod:
    return TimePeriod(id=ident, kind=kind, week_starts_on=week, effective_from=start)


def first_after(day: date, isoweekday: int) -> date:
    return day + timedelta(days=(isoweekday - day.isoweekday()) % 7 or 7)


def next_month_start(day: date, months: int = 1) -> date:
    first = day.replace(day=1)
    for _ in range(months):
        first = (first + timedelta(days=32)).replace(day=1)
    return first


def test_periods_follow_the_setting_in_force_and_never_cross_a_change() -> None:
    # The default: weeks from Monday.
    assert calendars.period_containing([], date(2026, 12, 2)) == (
        date(2026, 11, 30),
        date(2026, 12, 6),
    )
    # Weeks from Sunday.
    sunday = [row("weekly", date(2026, 11, 1), 7)]
    assert calendars.period_containing(sunday, date(2026, 12, 2)) == (
        date(2026, 11, 29),
        date(2026, 12, 5),
    )
    # Monthly from a Friday, 1 January: the last week of December ends the day before.
    history = [row("monthly", date(2027, 1, 1))]
    assert calendars.period_containing(history, date(2026, 12, 30)) == (
        date(2026, 12, 28),
        date(2026, 12, 31),
    )
    assert calendars.period_containing(history, date(2027, 1, 2)) == (
        date(2027, 1, 1),
        date(2027, 1, 31),
    )
    # Back to weeks from Monday mid-month: the month ends early; the week starts with it.
    history.append(row("weekly", date(2027, 2, 15), 1, ident=2))
    assert calendars.period_containing(history, date(2027, 2, 10)) == (
        date(2027, 2, 1),
        date(2027, 2, 14),
    )
    assert calendars.period_containing(history, date(2027, 2, 15)) == (
        date(2027, 2, 15),
        date(2027, 2, 21),
    )


def test_the_period_changes_only_from_the_start_of_a_later_period(
    migrated_engine: Engine,
) -> None:
    api = admin(migrated_engine, user(migrated_engine, "boss"))
    today = date.today()
    current = api.get(f"{CAL}/period").json()
    assert current["kind"] == "weekly"
    assert current["week_starts_on"] == 1
    assert current["effective_from"] is None
    assert date.fromisoformat(current["current"]["start"]).isoweekday() == 1

    def change(body: dict[str, Any], expected: int) -> Any:
        return _post(api, body, expected)

    # Not the first of a month.
    refused = change(
        {"kind": "monthly", "effective_from": str(next_month_start(today) + timedelta(days=1))},
        422,
    )
    assert refused["detail"]["code"] == "effective_from"
    # Inside the current period.
    monday = date.fromisoformat(current["current"]["start"])
    assert (
        change({"kind": "weekly", "week_starts_on": 1, "effective_from": str(monday)}, 409)[
            "detail"
        ]["code"]
        == "too_soon"
    )
    # Weekly without a weekday.
    assert (
        change({"kind": "weekly", "effective_from": str(first_after(today, 1))}, 422)["detail"][
            "code"
        ]
        == "week_starts_on"
    )

    start = next_month_start(today, 2)
    done = change({"kind": "monthly", "effective_from": str(start), "reason": "Finance"}, 201)
    assert done["kind"] == "weekly"
    assert [h["kind"] for h in done["history"]] == ["monthly"]
    later = api.get(f"{CAL}/period", params={"on": str(start)}).json()
    assert later["kind"] == "monthly"
    assert later["current"] == {
        "start": str(start),
        "end": str(next_month_start(start) - timedelta(days=1)),
    }

    # Anyone signed in reads the period; only administrators change it.
    analyst = client_as(migrated_engine, user(migrated_engine, "ana"), Role.ANALYST)
    assert analyst.get(f"{CAL}/period").status_code == 200
    assert (
        analyst.post(
            f"{CAL}/period", json={"kind": "monthly", "effective_from": str(start)}, headers=HEADERS
        ).status_code
        == 403
    )
    with pytest.raises(DBAPIError), migrated_engine.begin() as db:
        db.execute(text("UPDATE time_period SET kind = 'weekly', week_starts_on = 1"))


def _post(api: Any, body: dict[str, Any], expected: int) -> Any:
    response = api.post(f"{CAL}/period", json=body, headers=HEADERS)
    assert response.status_code == expected, response.text
    return response.json()


def test_expected_time_follows_the_schedule_less_holidays(migrated_engine: Engine) -> None:
    api = admin(migrated_engine, user(migrated_engine, "boss"))
    full = api.post(
        f"{CAL}/schedules",
        json={"name": "Full time", "minutes": [480, 480, 480, 480, 480, 0, 0]},
        headers=HEADERS,
    ).json()
    assert full["weekly_minutes"] == 2400
    part = api.post(
        f"{CAL}/schedules",
        json={"name": "Part time", "minutes": [240, 240, 240, 240, 240, 0, 0]},
        headers=HEADERS,
    ).json()
    spain = api.post(f"{CAL}/holidays", json={"name": "Spain"}, headers=HEADERS).json()
    spain = api.post(
        f"{CAL}/holidays/{spain['id']}/days",
        json={"day": "2026-12-08", "name": "Inmaculada"},
        headers=HEADERS,
    ).json()
    duplicate = api.post(
        f"{CAL}/holidays/{spain['id']}/days",
        json={"day": "2026-12-08", "name": "Again"},
        headers=HEADERS,
    )
    assert duplicate.json()["detail"]["code"] == "taken"

    person = post(api, "", {"display_name": "Dev", "time_zone": "Europe/Madrid"})
    # No schedule: nothing is expected.
    nothing = api.get(
        f"{PEOPLE}/{person['id']}/expected", params={"start": "2026-12-07", "end": "2026-12-13"}
    ).json()
    assert nothing["expected_minutes"] == 0

    post(
        api,
        f"/{person['id']}/schedules",
        {"schedule_id": full["id"], "effective_from": "2026-01-01"},
    )
    post(
        api,
        f"/{person['id']}/schedules",
        {"schedule_id": part["id"], "effective_from": "2026-12-10"},
    )
    person = post(
        api,
        f"/{person['id']}/calendars",
        {"calendar_id": spain["id"], "effective_from": "2026-01-01"},
    )
    assert [s["name"] for s in person["schedules"]] == ["Full time", "Part time"]
    assert person["calendar"]["name"] == "Spain"

    week = api.get(
        f"{PEOPLE}/{person['id']}/expected", params={"start": "2026-12-07", "end": "2026-12-13"}
    ).json()
    by_day = {d["day"]: d for d in week["days"]}
    assert by_day["2026-12-07"]["expected_minutes"] == 480
    assert by_day["2026-12-08"]["holiday"] == "Inmaculada"
    assert by_day["2026-12-08"]["expected_minutes"] == 0
    assert by_day["2026-12-10"]["expected_minutes"] == 240
    assert by_day["2026-12-12"]["expected_minutes"] == 0
    assert week["expected_minutes"] == 480 + 480 + 240 + 240

    # Removing the holiday restores the day; the removal is kept.
    holiday_id = spain["holidays"][0]["id"]
    removed = api.post(
        f"{CAL}/holidays/{spain['id']}/days/{holiday_id}/remove", headers=HEADERS
    ).json()
    assert removed["holidays"] == []
    week = api.get(
        f"{PEOPLE}/{person['id']}/expected", params={"start": "2026-12-08", "end": "2026-12-08"}
    ).json()
    assert week["expected_minutes"] == 480

    # Schedules never change and cannot be assigned once archived.
    archived = api.post(f"{CAL}/schedules/{full['id']}/archive", headers=HEADERS).json()
    assert archived["archived_at"] is not None
    assert (
        post(
            api,
            f"/{person['id']}/schedules",
            {"schedule_id": full["id"], "effective_from": "2027-01-01"},
            409,
        )["detail"]["code"]
        == "archived"
    )
    for statement in (
        "UPDATE work_schedule SET mon_minutes = 1",
        "DELETE FROM holiday",
        "UPDATE person_schedule SET effective_from = '2020-01-01'",
    ):
        with pytest.raises(DBAPIError), migrated_engine.begin() as db:
            db.execute(text(statement))
    # A range of more than three years is refused.
    assert (
        api.get(
            f"{PEOPLE}/{person['id']}/expected", params={"start": "2020-01-01", "end": "2026-01-01"}
        ).status_code
        == 422
    )


def test_leave_types_are_seeded_added_and_archived(migrated_engine: Engine) -> None:
    api = admin(migrated_engine, user(migrated_engine, "boss"))
    seeded = api.get(f"{CAL}/leave-types").json()
    assert {t["key"] for t in seeded} == {"vacation", "sick", "unpaid"}
    assert next(t for t in seeded if t["key"] == "unpaid")["paid"] is False

    made = api.post(
        f"{CAL}/leave-types", json={"key": "parental", "name": "Parental leave"}, headers=HEADERS
    )
    assert made.status_code == 201
    bad = api.post(f"{CAL}/leave-types", json={"key": "Bad Key", "name": "X"}, headers=HEADERS)
    assert bad.json()["detail"]["code"] == "key"
    again = api.post(f"{CAL}/leave-types", json={"key": "parental", "name": "X"}, headers=HEADERS)
    assert again.json()["detail"]["code"] == "key_taken"
    changed = api.patch(
        f"{CAL}/leave-types/parental", json={"name": "Parental", "archived": True}, headers=HEADERS
    ).json()
    assert changed["archived_at"] is not None
    assert "parental" not in {t["key"] for t in api.get(f"{CAL}/leave-types").json()}

    # Everyone signed in reads leave types; only administrators change them.
    analyst = client_as(migrated_engine, user(migrated_engine, "ana"), Role.ANALYST)
    assert len(analyst.get(f"{CAL}/leave-types").json()) == 3
    assert analyst.get(f"{CAL}/schedules").status_code == 403
    with pytest.raises(DBAPIError), migrated_engine.begin() as db:
        db.execute(text("UPDATE leave_type SET key = 'holiday' WHERE key = 'vacation'"))
