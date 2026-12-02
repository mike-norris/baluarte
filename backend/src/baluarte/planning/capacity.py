"""Teams, capacity and allocations (roadmap M18.4, docs/PORTFOLIO.md).

- **Teams** are named sets of people (M16) with dated membership and a lead.
- **Capacity** is a person's expected minutes from their work schedule and holiday calendar
  (M16.2), less approved leave, per month. A team's capacity is the sum of its members' capacity
  on the days they are members.
- **Allocations** are planned shares (percent) of a person or a team for an initiative in a month.
  More than 100 % of a person's capacity is shown as over-allocation, never refused.
- **Estimates stay estimates:** allocated minutes are plans. Approved time is the only actual and
  is shown beside them.

Audited as ``team.created``/``.changed``/``.archived``, ``team_member.added``/``.ended`` and
``plan_allocation.set``/``.withdrawn``.
"""

import calendar
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from baluarte import audit
from baluarte.db.models import (
    Person,
    PlanAllocation,
    PlanItem,
    Team,
    TeamMember,
    Timesheet,
    TimesheetLine,
)
from baluarte.planning.items import PlanRefused, UnknownItem
from baluarte.policy.changes import Actor
from baluarte.timecapture import calendars

MAX_REASON = 2000


class UnknownTeam(Exception):
    pass


class UnknownRecord(Exception):
    pass


def month_start(day: date) -> date:
    return day.replace(day=1)


def month_end(day: date) -> date:
    return day.replace(day=calendar.monthrange(day.year, day.month)[1])


def _person(db: Session, person_id: int | None) -> int | None:
    if person_id is not None and db.get(Person, person_id) is None:
        raise PlanRefused("person", "No such person", invalid=True)
    return person_id


def _name(value: str) -> str:
    cleaned = value.strip()
    if not cleaned or len(cleaned) > 100:
        raise PlanRefused("name", "Give a name of 1 to 100 characters", invalid=True)
    return cleaned


def _team(db: Session, team_id: int, *, lock: bool = False) -> Team:
    team = db.get(Team, team_id, with_for_update=lock)
    if team is None:
        raise UnknownTeam
    return team


def _record(db: Session, by: Actor, action: str, kind: str, row_id: int, **details: object) -> None:
    audit.record(
        db,
        actor=by.actor,
        action=action,
        resource_type=kind,
        resource_id=str(row_id),
        details=dict(details),
    )


# Teams ----------------------------------------------------------------------------------------


def _unique(db: Session, name: str, team_id: int | None = None) -> None:
    query = select(Team.id).where(func.lower(Team.name) == name.lower())
    if team_id is not None:
        query = query.where(Team.id != team_id)
    if db.scalar(query) is not None:
        raise PlanRefused("name", "A team with that name exists")


def create_team(db: Session, name: str, lead_person_id: int | None, by: Actor) -> Team:
    cleaned = _name(name)
    _unique(db, cleaned)
    row = Team(
        name=cleaned,
        lead_person_id=_person(db, lead_person_id),
        created_by=by.actor,
        created_by_user_id=by.user_id,
    )
    db.add(row)
    db.flush()
    _record(db, by, "team.created", "team", row.id, name=cleaned, lead_person_id=lead_person_id)
    return row


def change_team(
    db: Session,
    team_id: int,
    by: Actor,
    *,
    name: str | None = None,
    lead_person_id: int | None = None,
    clear_lead: bool = False,
) -> Team:
    row = _team(db, team_id, lock=True)
    if row.archived_at is not None:
        raise PlanRefused("archived", "This team is archived")
    changed: dict[str, object] = {}
    if name is not None:
        cleaned = _name(name)
        _unique(db, cleaned, row.id)
        if cleaned != row.name:
            row.name = cleaned
            changed["name"] = cleaned
    if lead_person_id is not None or clear_lead:
        lead = None if clear_lead else _person(db, lead_person_id)
        if lead != row.lead_person_id:
            row.lead_person_id = lead
            changed["lead_person_id"] = lead
    if changed:
        row.updated_at = datetime.now(UTC)
        db.flush()
        _record(db, by, "team.changed", "team", row.id, **changed)
    return row


def archive_team(db: Session, team_id: int, by: Actor) -> Team:
    row = _team(db, team_id, lock=True)
    if row.archived_at is not None:
        raise PlanRefused("archived", "This team is already archived")
    row.archived_at = datetime.now(UTC)
    row.updated_at = row.archived_at
    db.flush()
    _record(db, by, "team.archived", "team", row.id)
    return row


def teams(db: Session, *, archived: bool = False) -> Sequence[Team]:
    query = select(Team).order_by(func.lower(Team.name))
    if not archived:
        query = query.where(Team.archived_at.is_(None))
    return db.scalars(query).all()


def members(db: Session, team_ids: Sequence[int]) -> dict[int, list[TeamMember]]:
    out: dict[int, list[TeamMember]] = {t: [] for t in team_ids}
    if team_ids:
        for row in db.scalars(
            select(TeamMember)
            .where(TeamMember.team_id.in_(team_ids))
            .order_by(TeamMember.start_on, TeamMember.id)
        ):
            out[row.team_id].append(row)
    return out


def add_member(db: Session, team_id: int, person_id: int, start_on: date, by: Actor) -> TeamMember:
    team = _team(db, team_id, lock=True)
    if team.archived_at is not None:
        raise PlanRefused("archived", "This team is archived")
    _person(db, person_id)
    overlap = db.scalar(
        select(TeamMember.id).where(
            TeamMember.team_id == team.id,
            TeamMember.person_id == person_id,
            (TeamMember.end_on.is_(None)) | (TeamMember.end_on >= start_on),
        )
    )
    if overlap is not None:
        raise PlanRefused("member", "This person is already on the team then")
    row = TeamMember(
        team_id=team.id,
        person_id=person_id,
        start_on=start_on,
        created_by=by.actor,
        created_by_user_id=by.user_id,
    )
    db.add(row)
    db.flush()
    _record(
        db, by, "team_member.added", "team_member", row.id, team_id=team.id, person_id=person_id
    )
    return row


def end_member(db: Session, member_id: int, end_on: date, by: Actor) -> TeamMember:
    """End a membership: a member through ``end_on``. The day before it started withdraws it."""
    row = db.get(TeamMember, member_id, with_for_update=True)
    if row is None:
        raise UnknownRecord
    if row.ended_at is not None:
        raise PlanRefused("ended", "This membership has already been ended")
    if end_on < row.start_on - timedelta(days=1):
        raise PlanRefused(
            "dates", "A membership ends on or after the day before it started", invalid=True
        )
    row.end_on = end_on
    row.ended_by = by.actor
    row.ended_by_user_id = by.user_id
    row.ended_at = datetime.now(UTC)
    db.flush()
    _record(
        db,
        by,
        "team_member.ended",
        "team_member",
        row.id,
        team_id=row.team_id,
        end_on=end_on.isoformat(),
    )
    return row


# Allocations ----------------------------------------------------------------------------------


def allocate(
    db: Session,
    item_id: int,
    month: date,
    percent: int,
    by: Actor,
    *,
    person_id: int | None = None,
    team_id: int | None = None,
    reason: str | None = None,
) -> PlanAllocation:
    """Set a person's or team's share of an initiative for a month, replacing the current one."""
    if (person_id is None) == (team_id is None):
        raise PlanRefused("whom", "Allocate a person or a team", invalid=True)
    if not 0 < percent <= 100:
        raise PlanRefused("percent", "Allocate from 1 to 100 percent", invalid=True)
    item = db.get(PlanItem, item_id, with_for_update=True)
    if item is None:
        raise UnknownItem
    if item.level != "initiative":
        raise PlanRefused("level", "Allocate people and teams to initiatives", invalid=True)
    if item.state in ("done", "cancelled"):
        raise PlanRefused("closed", "This initiative is done or cancelled")
    _person(db, person_id)
    if team_id is not None:
        team = _team(db, team_id)
        if team.archived_at is not None:
            raise PlanRefused("archived", "This team is archived")
    cleaned = (reason or "").strip() or None
    if cleaned is not None and len(cleaned) > MAX_REASON:
        raise PlanRefused("reason", f"Keep the reason to {MAX_REASON} characters", invalid=True)
    first = month_start(month)
    current = db.scalar(
        select(PlanAllocation)
        .where(
            PlanAllocation.item_id == item.id,
            PlanAllocation.month == first,
            PlanAllocation.person_id.is_(None)
            if person_id is None
            else PlanAllocation.person_id == person_id,
            PlanAllocation.team_id.is_(None)
            if team_id is None
            else PlanAllocation.team_id == team_id,
            PlanAllocation.withdrawn_at.is_(None),
        )
        .with_for_update()
    )
    if current is not None:
        _withdraw(db, current, by)
    row = PlanAllocation(
        item_id=item.id,
        month=first,
        person_id=person_id,
        team_id=team_id,
        percent=percent,
        reason=cleaned,
        created_by=by.actor,
        created_by_user_id=by.user_id,
    )
    db.add(row)
    db.flush()
    _record(
        db,
        by,
        "plan_allocation.set",
        "plan_allocation",
        row.id,
        item_id=item.id,
        month=first.isoformat(),
        person_id=person_id,
        team_id=team_id,
        percent=percent,
        replaces=current.id if current is not None else None,
    )
    return row


def _withdraw(db: Session, row: PlanAllocation, by: Actor) -> None:
    row.withdrawn_by = by.actor
    row.withdrawn_by_user_id = by.user_id
    row.withdrawn_at = datetime.now(UTC)
    db.flush()


def withdraw(db: Session, allocation_id: int, by: Actor) -> PlanAllocation:
    row = db.get(PlanAllocation, allocation_id, with_for_update=True)
    if row is None:
        raise UnknownRecord
    if row.withdrawn_at is not None:
        raise PlanRefused("withdrawn", "This allocation has already been withdrawn")
    _withdraw(db, row, by)
    _record(db, by, "plan_allocation.withdrawn", "plan_allocation", row.id, item_id=row.item_id)
    return row


def allocations(
    db: Session, *, month: date | None = None, item_id: int | None = None
) -> Sequence[PlanAllocation]:
    query = (
        select(PlanAllocation)
        .where(PlanAllocation.withdrawn_at.is_(None))
        .order_by(PlanAllocation.month, PlanAllocation.id)
    )
    if month is not None:
        query = query.where(PlanAllocation.month == month_start(month))
    if item_id is not None:
        query = query.where(PlanAllocation.item_id == item_id)
    return db.scalars(query).all()


# Capacity -------------------------------------------------------------------------------------


def daily_capacity(db: Session, person_id: int, start: date, end: date) -> dict[date, int]:
    """Minutes each day: the schedule less holidays, less approved leave (never below zero)."""
    leave: dict[date, int] = defaultdict(int)
    for day, minutes in db.execute(
        select(TimesheetLine.work_date, TimesheetLine.rounded_minutes)
        .join(Timesheet, Timesheet.id == TimesheetLine.timesheet_id)
        .where(
            Timesheet.person_id == person_id,
            Timesheet.state == "approved",
            TimesheetLine.leave_type.is_not(None),
            TimesheetLine.work_date >= start,
            TimesheetLine.work_date <= end,
        )
    ).all():
        leave[day] += minutes
    return {
        e.day: max(0, e.expected_minutes - leave.get(e.day, 0))
        for e in calendars.expected(db, person_id, start, end)
    }


def _member_days(rows: Sequence[TeamMember], start: date, end: date) -> dict[int, set[date]]:
    out: dict[int, set[date]] = defaultdict(set)
    for row in rows:
        first = max(start, row.start_on)
        last = min(end, row.end_on) if row.end_on is not None else end
        day = first
        while day <= last:
            out[row.person_id].add(day)
            day += timedelta(days=1)
    return out


@dataclass
class Share:
    item_id: int
    item_name: str
    percent: int
    minutes: int
    team_id: int | None


@dataclass
class PersonMonth:
    person_id: int
    name: str
    capacity_minutes: int
    planned_minutes: int = 0
    # Approved time worked in the month: the actual, shown beside the plan.
    approved_minutes: int = 0
    shares: list[Share] = field(default_factory=list)

    @property
    def over_allocated(self) -> bool:
        return self.planned_minutes > self.capacity_minutes


@dataclass
class TeamMonth:
    team_id: int
    name: str
    members: int
    capacity_minutes: int
    planned_minutes: int


@dataclass
class InitiativeMonth:
    item_id: int
    name: str
    planned_minutes: int


@dataclass
class MonthPlan:
    month: date
    people: list[PersonMonth]
    teams: list[TeamMonth]
    initiatives: list[InitiativeMonth]


def month_plan(db: Session, month: date) -> MonthPlan:
    """Capacity, planned minutes and approved minutes for each person and team allocated or on a
    team in ``month``, and the planned minutes per initiative."""
    start, end = month_start(month), month_end(month)
    rows = list(allocations(db, month=start))
    active_teams = list(teams(db, archived=True))
    memberships = members(db, [t.id for t in active_teams])
    days_by_team = {t.id: _member_days(memberships[t.id], start, end) for t in active_teams}
    person_ids = {r.person_id for r in rows if r.person_id is not None}
    for team in active_teams:
        person_ids |= set(days_by_team[team.id])
    daily = {p: daily_capacity(db, p, start, end) for p in sorted(person_ids)}
    names = dict(
        db.execute(select(Person.id, Person.display_name).where(Person.id.in_(person_ids))).all()
    )
    items = dict(
        db.execute(
            select(PlanItem.id, PlanItem.name).where(PlanItem.id.in_({r.item_id for r in rows}))
        ).all()
    )
    worked: dict[int, int] = defaultdict(int)
    if person_ids:
        for person_id, minutes in db.execute(
            select(Timesheet.person_id, func.sum(TimesheetLine.rounded_minutes))
            .join(Timesheet, Timesheet.id == TimesheetLine.timesheet_id)
            .where(
                Timesheet.person_id.in_(person_ids),
                Timesheet.state == "approved",
                TimesheetLine.leave_type.is_(None),
                TimesheetLine.work_date >= start,
                TimesheetLine.work_date <= end,
            )
            .group_by(Timesheet.person_id)
        ).all():
            worked[person_id] = int(minutes or 0)
    people = {
        p: PersonMonth(
            person_id=p,
            name=names.get(p, f"person {p}"),
            capacity_minutes=sum(daily[p].values()),
            approved_minutes=worked.get(p, 0),
        )
        for p in daily
    }
    planned_by_item: dict[int, int] = defaultdict(int)
    planned_by_team: dict[int, int] = defaultdict(int)
    for row in rows:
        if row.person_id is not None:
            targets = [(row.person_id, people[row.person_id].capacity_minutes)]
        else:
            assert row.team_id is not None  # noqa: S101 - person or team (constraint)
            targets = [
                (p, sum(daily[p][d] for d in days if d in daily[p]))
                for p, days in days_by_team.get(row.team_id, {}).items()
            ]
        for person_id, base in targets:
            minutes = base * row.percent // 100
            person = people[person_id]
            person.planned_minutes += minutes
            person.shares.append(
                Share(row.item_id, items.get(row.item_id, ""), row.percent, minutes, row.team_id)
            )
            planned_by_item[row.item_id] += minutes
            if row.team_id is not None:
                planned_by_team[row.team_id] += minutes
    team_rows = [
        TeamMonth(
            team_id=t.id,
            name=t.name,
            members=len(days_by_team[t.id]),
            capacity_minutes=sum(
                daily[p][d] for p, days in days_by_team[t.id].items() for d in days if d in daily[p]
            ),
            planned_minutes=planned_by_team.get(t.id, 0),
        )
        for t in active_teams
        if days_by_team[t.id] or planned_by_team.get(t.id)
    ]
    return MonthPlan(
        month=start,
        people=sorted(people.values(), key=lambda p: p.name.lower()),
        teams=team_rows,
        initiatives=[
            InitiativeMonth(i, items.get(i, ""), m) for i, m in sorted(planned_by_item.items())
        ],
    )
