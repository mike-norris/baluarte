"""The sandbox's people and their time (docs/SANDBOX.md).

Time comes from both sources a deployment can use: Baluarte entries and GitLab logs read from the
fictional GitLab. Of the engineers, only Omar is offered on the sign-in page, so the seed submits
their timesheets through the service under their own accounts. A period change is never
retroactive, so timesheets stay weekly.
"""

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from baluarte.auth.sessions import upsert_user
from baluarte.db.models import GitLabProject, Person, TimeEntry
from baluarte.policy.changes import Actor
from baluarte.sandbox.acting import Acting
from baluarte.sandbox.personas import ISSUER
from baluarte.sandbox.providers import ENGINEERS, USERS, holidays, missing_week, time_window
from baluarte.timecapture import timesheets

TIME_ZONE = "America/New_York"


@dataclass(frozen=True)
class Someone:
    name: str
    username: str | None
    persona: str | None
    department: str
    cost_center: str | None
    records_time: bool = True


PEOPLE: tuple[Someone, ...] = (
    Someone("Alex Rivera", "alex.rivera", "alex", "ENG", "PLT", records_time=False),
    Someone("Morgan Lee", "morgan.lee", "morgan", "ENG", "PAY", records_time=False),
    Someone("Fran Okafor", None, "fran", "OPS", None, records_time=False),
    Someone("Riley Brooks", None, "riley", "OPS", None, records_time=False),
    Someone("Dana Kim", "dana.kim", "dana", "ENG", "PAY"),
    Someone("Sam Patel", "sam.patel", "sam", "ENG", "PLT"),
    Someone("Priya Nair", "priya.nair", None, "ENG", "PLT"),
    Someone("Jonas Weber", "jonas.weber", None, "ENG", "PAY"),
    Someone("Li Wei", "li.wei", None, "ENG", "PAY"),
    Someone("Omar Haddad", "omar.haddad", "omar", "ENG", "PLT"),
    Someone("Grace Otieno", "grace.otieno", None, "ENG", "PAY"),
    Someone("Tomas Silva", "tomas.silva", None, "ENG", "PAY"),
)

UNITS = (
    ("department", "ENG", "Engineering"),
    ("department", "OPS", "Finance and operations"),
    ("cost_center", "PLT", "Platform"),
    ("cost_center", "PAY", "Payments"),
)

# What Dana and Sam work on, by weekday: (category, reference, minutes, description).
DANA = (
    ("development", "tidewater/payments/ledger!91", 240, "Refund rounding fix"),
    ("review", "tidewater/platform/api!45", 90, "Reviews for the API team"),
    ("meeting", None, 90, "Stand-ups and planning"),
    ("development", "tidewater/payments/checkout!13", 60, "Checkout fallbacks"),
)
SAM = (
    ("review", "tidewater/platform/infra!18", 180, "Security review of infrastructure changes"),
    ("support", None, 150, "Security questions from the teams"),
    ("training", None, 60, "Threat modelling course"),
    ("review", "tidewater/payments/ledger#303", 90, "Payout segregation of duties"),
)


@dataclass
class Workforce:
    # The first and last day time is recorded on.
    window: tuple[date, date]
    people: dict[str, int] = field(default_factory=dict)
    units: dict[str, int] = field(default_factory=dict)
    # Dana's approved timesheets by week start, for a later correction.
    dana_weeks: dict[date, int] = field(default_factory=dict)


def _weeks(start: date, today: date) -> list[date]:
    """Mondays of the weeks that ended before today, from the week holding ``start``."""
    monday = start - timedelta(days=start.weekday())
    found = []
    while monday + timedelta(days=6) < today:
        found.append(monday)
        monday += timedelta(days=7)
    return found


def organize(acting: Acting, gitlab: int, now: datetime) -> Workforce:
    result = Workforce(window=time_window(now))
    start, _ = result.window
    alex = acting.as_("alex")
    for kind, code, name in UNITS:
        unit = alex.call("POST", "/organization/units", {"kind": kind, "code": code, "name": name})
        result.units[code] = unit["id"]
    # Timesheets are weekly from Monday: the default, and a change is never retroactive.
    week = alex.call(
        "POST",
        "/calendars/schedules",
        {"name": "Standard week", "minutes": [480, 480, 480, 480, 480, 0, 0]},
    )
    calendar = alex.call("POST", "/calendars/holidays", {"name": "United States"})
    for day, name in holidays(start - timedelta(days=7), now.date() + timedelta(days=60)):
        alex.call(
            "POST",
            f"/calendars/holidays/{calendar['id']}/days",
            {"day": day.isoformat(), "name": name},
        )
    for someone in PEOPLE:
        user_id = acting.user_ids.get(someone.persona or "")
        person = alex.call(
            "POST",
            "/people",
            {"display_name": someone.name, "time_zone": TIME_ZONE, "user_id": user_id},
        )
        person_id = person["id"]
        result.people[someone.name] = person_id
        base = f"/people/{person_id}"
        since = start.isoformat()
        if someone.username:
            alex.call(
                "POST",
                f"{base}/identities",
                {"connection_id": gitlab, "username": someone.username},
            )
        alex.call(
            "POST",
            f"{base}/organization",
            {
                "kind": "department",
                "org_unit_id": result.units[someone.department],
                "effective_from": since,
            },
        )
        if someone.cost_center:
            alex.call(
                "POST",
                f"{base}/organization",
                {
                    "kind": "cost_center",
                    "org_unit_id": result.units[someone.cost_center],
                    "effective_from": since,
                },
            )
        if not someone.records_time:
            continue
        source = "provider" if someone.username in ENGINEERS else "baluarte"
        alex.call(
            "POST",
            f"{base}/sources",
            {
                "source": source,
                "effective_from": since,
                "reason": "Logs time in GitLab" if source == "provider" else "Records in Baluarte",
            },
        )
        alex.call(
            "POST", f"{base}/approvers", {"user_id": acting.user_ids["morgan"], "role": "primary"}
        )
        alex.call("POST", f"{base}/schedules", {"schedule_id": week["id"], "effective_from": since})
        alex.call(
            "POST", f"{base}/calendars", {"calendar_id": calendar["id"], "effective_from": since}
        )
    return result


def _record(acting: Acting, day: date, item: tuple[str, str | None, int, str]) -> Any:
    category, reference, minutes, description = item
    body: dict[str, Any] = {
        "work_date": day.isoformat(),
        "minutes": minutes,
        "category": category,
        "description": description,
    }
    if reference:
        body["reference"] = reference
    return acting.call("POST", "/time-capture/records", body)


def record_time(acting: Acting, workforce: Workforce) -> None:
    """Dana's and Sam's own time, every working day; Dana takes two days off."""
    start, end = workforce.window
    off = {day for day, _ in holidays(start, end)}
    vacation = {start + timedelta(days=offset) for offset in (38, 39)}
    for persona, plan in (("dana", DANA), ("sam", SAM)):
        person = acting.as_(persona)
        day = start
        while day <= end:
            if day.weekday() < 5 and day not in off:
                if persona == "dana" and day in vacation:
                    person.call(
                        "POST",
                        "/time-capture/records",
                        {
                            "work_date": day.isoformat(),
                            "minutes": 480,
                            "category": "leave",
                            "leave_type": "vacation",
                        },
                    )
                elif not (persona == "dana" and day == _rejected_day(workforce)):
                    for item in plan:
                        _record(person, day, item)
            day += timedelta(days=1)


def _rejected_day(workforce: Workforce) -> date:
    """A Thursday in Dana's fifth week, which Dana first forgets to record."""
    monday = workforce.window[0] - timedelta(days=workforce.window[0].weekday())
    return monday + timedelta(days=7 * 4 + 3)


def _engineer_users(
    engine: Engine, workforce: Workforce, personas: dict[str, int]
) -> dict[str, Actor]:
    """Accounts for the engineers, as if each had signed in; linked to their people. A persona
    keeps the account it signs in with."""
    found = {}
    with Session(engine) as db:
        for someone in PEOPLE:
            if someone.username not in ENGINEERS:
                continue
            if someone.persona:
                user_id = personas[someone.persona]
                found[someone.name] = Actor(user_id=user_id, actor=f"user:{user_id}")
                continue
            user = upsert_user(
                db,
                ISSUER,
                someone.username,
                email=f"{someone.username}@sandbox.invalid",
                display_name=USERS[someone.username],
                username=someone.username,
            )
            person = db.get_one(Person, workforce.people[someone.name])
            person.user_id = user.id
            found[someone.name] = Actor(user_id=user.id, actor=f"user:{user.id}")
        db.commit()
    return found


def submit_weeks(acting: Acting, engine: Engine, workforce: Workforce, now: datetime) -> None:
    start, _ = workforce.window
    weeks = _weeks(start, now.date())
    gap = missing_week(now)
    engineers = _engineer_users(engine, workforce, acting.user_ids)
    submitted: list[tuple[str, date, int]] = []
    for monday in weeks:
        for persona in ("dana", "sam"):
            sheet = acting.as_(persona).call(
                "POST", "/time-capture/timesheets/submit", {"on": monday.isoformat()}
            )
            submitted.append((persona, monday, sheet["current"]["id"]))
        with Session(engine) as db:
            for name, by in engineers.items():
                if name == "Omar Haddad" and monday == gap:
                    continue
                person = db.get_one(Person, workforce.people[name])
                submitted.append((name, monday, timesheets.submit(db, person, monday, by).id))
            db.commit()

    morgan = acting.as_("morgan")
    rejected_week = _rejected_day(workforce) - timedelta(days=3)
    for owner, monday, sheet_id in submitted:
        path = f"/time-capture/timesheets/{sheet_id}"
        if owner == "sam" and monday == weeks[-1]:
            continue  # waiting for Morgan
        if owner == "dana" and monday == rejected_week:
            morgan.call("POST", f"{path}/reject", {"reason": "Thursday is missing; please add it"})
            continue
        morgan.call("POST", f"{path}/approve", {"reason": None})
        if owner == "dana":
            workforce.dana_weeks[monday] = sheet_id

    # Dana adds the missing Thursday and submits again; Morgan approves.
    dana = acting.as_("dana")
    for item in DANA:
        _record(dana, _rejected_day(workforce), item)
    sheet = dana.call("POST", "/time-capture/timesheets/submit", {"on": rejected_week.isoformat()})
    acting.as_("morgan").call(
        "POST", f"/time-capture/timesheets/{sheet['current']['id']}/approve", {"reason": None}
    )
    workforce.dana_weeks[rejected_week] = sheet["current"]["id"]


def ask_for_correction(acting: Acting, engine: Engine, workforce: Workforce) -> None:
    """Morgan asks Omar to log an hour more on their latest issue in GitLab."""
    zone = ZoneInfo(TIME_ZONE)
    with Session(engine) as db:
        latest = db.scalars(
            select(TimeEntry)
            .join(GitLabProject, GitLabProject.id == TimeEntry.project_id)
            .where(TimeEntry.username == "omar.haddad", TimeEntry.issue_iid.is_not(None))
            .order_by(TimeEntry.spent_at.desc())
        ).first()
        if latest is None:
            return
        path = db.get_one(GitLabProject, latest.project_id).path_with_namespace
        day = latest.spent_at.astimezone(zone).date()
        shown = sum(
            entry.seconds
            for entry in db.scalars(
                select(TimeEntry).where(
                    TimeEntry.username == "omar.haddad",
                    TimeEntry.project_id == latest.project_id,
                    TimeEntry.issue_iid == latest.issue_iid,
                )
            )
            if entry.spent_at.astimezone(zone).date() == day
        )
    acting.as_("morgan").call(
        "POST",
        f"/time-capture/gitlab-corrections?person_id={workforce.people['Omar Haddad']}",
        {
            "reference": f"{path}#{latest.issue_iid}",
            "work_date": day.isoformat(),
            "minutes": shown // 60 + 60,
            "note": "The restore drill ran an hour past what GitLab shows",
        },
    )
