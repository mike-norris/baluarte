"""People for time capture (docs/TIME_CAPTURE.md#people-m161).

Administrators of the deployment keep people, their provider links, their source of record for
issue time and their time approvers; a signed-in user reads their own record. Every change is
audited as ``person.*``.
"""

from collections.abc import Sequence
from datetime import date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from baluarte import organization, people
from baluarte.api.v1.controls import Person as Actor
from baluarte.auth.dependencies import Principal, current_principal, database, require_deployment
from baluarte.auth.roles import Permission
from baluarte.db.models import (
    AppUser,
    GitLabInstance,
    HolidayCalendar,
    OrgUnit,
    Person,
    PersonApprover,
    PersonCalendar,
    PersonIdentity,
    PersonOrgUnit,
    PersonSchedule,
    WorkSchedule,
)
from baluarte.policy.changes import Actor as By
from baluarte.timecapture import calendars
from baluarte.users import display_names

router = APIRouter(prefix="/people", tags=["people"])

Admin = Annotated[Principal, Depends(require_deployment(Permission.SETTINGS_MANAGE))]
Signed = Annotated[Principal, Depends(current_principal)]
PersonId = Annotated[int, Path(gt=0)]


class UserRef(BaseModel):
    user_id: int
    display_name: str | None
    email: str | None
    username: str | None


class IdentityOut(BaseModel):
    id: int
    connection_id: int
    connection: str
    provider: str
    username: str
    confirmed_by: Actor
    confirmed_at: datetime
    ended_by: Actor | None
    ended_at: datetime | None


class SourceOut(BaseModel):
    id: int
    source: people.Source
    effective_from: date
    reason: str | None
    set_by: Actor
    set_at: datetime


class OrgUnitRef(BaseModel):
    id: int
    kind: organization.Kind
    code: str
    name: str
    archived: bool


class OrgAssignmentOut(BaseModel):
    id: int
    kind: organization.Kind
    # None: no department or cost center from this date.
    unit: OrgUnitRef | None
    effective_from: date
    reason: str | None
    set_by: Actor
    set_at: datetime


class ApproverOut(BaseModel):
    id: int
    role: people.ApproverRole
    approver: UserRef
    assigned_by: Actor
    assigned_at: datetime
    ended_by: Actor | None
    ended_at: datetime | None


class AssignmentOut(BaseModel):
    id: int
    # The schedule or holiday calendar; null for a calendar assignment of none.
    target_id: int | None
    name: str | None
    effective_from: date
    set_by: Actor
    set_at: datetime


class PersonOut(BaseModel):
    id: int
    display_name: str
    time_zone: str
    active: bool
    user: UserRef | None
    # The source of record for issue time today, in the person's time zone.
    source: people.Source
    identities: list[IdentityOut]
    sources: list[SourceOut]
    approvers: list[ApproverOut]
    # The work schedule and holiday calendar today, and their history.
    schedule: AssignmentOut | None
    calendar: AssignmentOut | None
    schedules: list[AssignmentOut]
    calendars: list[AssignmentOut]
    # The department and cost center today, and their history.
    department: OrgUnitRef | None
    cost_center: OrgUnitRef | None
    organization: list[OrgAssignmentOut]
    created_by: Actor
    created_at: datetime
    updated_at: datetime


class PeoplePage(BaseModel):
    items: list[PersonOut]


class MeOut(BaseModel):
    person: PersonOut | None
    # The people whose time the signed-in user approves, as primary or backup.
    approves: list[int]


class PersonIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: str = Field(min_length=1, max_length=people.MAX_NAME)
    time_zone: str = Field("UTC", min_length=1, max_length=64)
    user_id: int | None = Field(None, gt=0)


class PersonPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: str | None = Field(None, min_length=1, max_length=people.MAX_NAME)
    time_zone: str | None = Field(None, min_length=1, max_length=64)
    # Set to null to unlink the person from their user.
    user_id: int | None = Field(None, gt=0)
    active: bool | None = None


class IdentityIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    connection_id: int = Field(gt=0)
    username: str = Field(min_length=1, max_length=people.MAX_USERNAME)


class SourceIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: people.Source
    effective_from: date
    reason: str | None = Field(None, max_length=people.MAX_REASON)


class OrgIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: organization.Kind
    # None ends the person's department or cost center from ``effective_from``.
    org_unit_id: int | None = Field(None, gt=0)
    effective_from: date
    reason: str | None = Field(None, max_length=organization.MAX_REASON)


class ApproverIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: int = Field(gt=0)
    role: people.ApproverRole = "primary"


class ScheduleAssignIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schedule_id: int = Field(gt=0)
    effective_from: date


class CalendarAssignIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Null: from this date the person follows no holiday calendar.
    calendar_id: int | None = Field(None, gt=0)
    effective_from: date


class ExpectedDayOut(BaseModel):
    day: date
    schedule_id: int | None
    scheduled_minutes: int
    holiday: str | None
    expected_minutes: int


class ExpectedOut(BaseModel):
    person_id: int
    start: date
    end: date
    expected_minutes: int
    days: list[ExpectedDayOut]


class SignInSuggestionOut(BaseModel):
    user: UserRef
    connection_id: int
    connection: str
    username: str
    time_entries: int


class UnattributedOut(BaseModel):
    connection_id: int
    connection: str
    username: str
    user_name: str | None
    time_entries: int
    seconds: int
    last_spent_at: datetime


class SuggestionsOut(BaseModel):
    sign_ins: list[SignInSuggestionOut]
    unattributed: list[UnattributedOut]


def _by(principal: Principal) -> By:
    return By(user_id=principal.user_id, actor=f"user:{principal.user_id}")


def _refused(error: people.PeopleRefused) -> HTTPException:
    return HTTPException(
        status.HTTP_422_UNPROCESSABLE_CONTENT if error.invalid else status.HTTP_409_CONFLICT,
        detail={"code": error.code, "message": error.message},
    )


def _not_found() -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, "No such person")


def reads_time_of(db: Session, principal: Principal, person: Person) -> bool:
    """The person themselves, one of their approvers or an administrator of the deployment."""
    admin = Permission.SETTINGS_MANAGE in principal.permissions and principal.in_default_workspace
    return (
        person.user_id == principal.user_id
        or admin
        or person.id in people.approves(db, principal.user_id)
    )


def actors(
    db: Session, pairs: Sequence[tuple[str | None, int | None]]
) -> dict[tuple[str, int | None], Actor]:
    """Each (actor, user ID) pair with the user's display name."""
    names = display_names(db, (u for _, u in pairs))
    return {
        (actor, user_id): Actor(actor=actor, user_id=user_id, display_name=names.get(user_id or 0))
        for actor, user_id in pairs
        if actor is not None
    }


def _views(db: Session, rows: Sequence[Person]) -> list[PersonOut]:
    ids = [p.id for p in rows]
    links = people.identities(db, ids)
    history = people.sources(db, ids)
    assigned = people.approvers(db, ids)
    schedule_rows = calendars.schedule_history(db, ids)
    calendar_rows = calendars.calendar_history(db, ids)
    org_rows = organization.assignments(db, ids)
    org_units = {
        u.id: OrgUnitRef(
            id=u.id,
            kind="department" if u.kind == "department" else "cost_center",
            code=u.code,
            name=u.name,
            archived=u.archived_at is not None,
        )
        for u in db.scalars(
            select(OrgUnit).where(
                OrgUnit.id.in_(
                    {r.org_unit_id for g in org_rows.values() for r in g if r.org_unit_id}
                )
            )
        )
    }
    schedule_names = dict(
        db.execute(
            select(WorkSchedule.id, WorkSchedule.name).where(
                WorkSchedule.id.in_({a.schedule_id for g in schedule_rows.values() for a in g})
            )
        ).all()
    )
    calendar_names = dict(
        db.execute(
            select(HolidayCalendar.id, HolidayCalendar.name).where(
                HolidayCalendar.id.in_(
                    {a.calendar_id for g in calendar_rows.values() for a in g if a.calendar_id}
                )
            )
        ).all()
    )
    user_ids: set[int] = {p.user_id for p in rows if p.user_id is not None}
    user_ids |= {a.approver_user_id for group in assigned.values() for a in group}
    actor_ids: set[int] = set()
    for p in rows:
        actor_ids.add(p.created_by_user_id or 0)
    for group in links.values():
        for i in group:
            actor_ids |= {i.confirmed_by_user_id or 0, i.ended_by_user_id or 0}
    for sgroup in history.values():
        actor_ids |= {s.set_by_user_id or 0 for s in sgroup}
    for pid in ids:
        actor_ids |= {h.set_by_user_id or 0 for h in schedule_rows[pid]}
        actor_ids |= {h.set_by_user_id or 0 for h in calendar_rows[pid]}
        actor_ids |= {h.set_by_user_id or 0 for h in org_rows[pid]}
    for agroup in assigned.values():
        for a in agroup:
            actor_ids |= {a.assigned_by_user_id or 0, a.ended_by_user_id or 0}
    users = {
        u.id: u for u in db.scalars(select(AppUser).where(AppUser.id.in_(user_ids | actor_ids)))
    }
    connections = {
        c.id: c
        for c in db.scalars(
            select(GitLabInstance).where(
                GitLabInstance.id.in_({i.instance_id for g in links.values() for i in g})
            )
        )
    }

    def actor(value: str | None, user_id: int | None) -> Actor | None:
        if value is None:
            return None
        found = users.get(user_id or 0)
        return Actor(
            actor=value, user_id=user_id, display_name=found.display_name if found else None
        )

    def ref(user_id: int) -> UserRef:
        found = users.get(user_id)
        return UserRef(
            user_id=user_id,
            display_name=found.display_name if found else None,
            email=found.email if found else None,
            username=found.username if found else None,
        )

    def link(row: PersonIdentity) -> IdentityOut:
        connection = connections.get(row.instance_id)
        return IdentityOut(
            id=row.id,
            connection_id=row.instance_id,
            connection=(connection.name or connection.base_url) if connection else "",
            provider=connection.provider if connection else "gitlab",
            username=row.username,
            confirmed_by=actor(row.confirmed_by, row.confirmed_by_user_id),  # type: ignore[arg-type]
            confirmed_at=row.confirmed_at,
            ended_by=actor(row.ended_by, row.ended_by_user_id),
            ended_at=row.ended_at,
        )

    def approver(row: PersonApprover) -> ApproverOut:
        return ApproverOut(
            id=row.id,
            role="backup" if row.role == "backup" else "primary",
            approver=ref(row.approver_user_id),
            assigned_by=actor(row.assigned_by, row.assigned_by_user_id),  # type: ignore[arg-type]
            assigned_at=row.assigned_at,
            ended_by=actor(row.ended_by, row.ended_by_user_id),
            ended_at=row.ended_at,
        )

    def assignment(
        row: PersonSchedule | PersonCalendar,
    ) -> AssignmentOut:
        if isinstance(row, PersonSchedule):
            target: int | None = row.schedule_id
            name = schedule_names.get(row.schedule_id)
        else:
            target = row.calendar_id
            name = calendar_names.get(row.calendar_id) if row.calendar_id else None
        return AssignmentOut(
            id=row.id,
            target_id=target,
            name=name,
            effective_from=row.effective_from,
            set_by=actor(row.set_by, row.set_by_user_id),  # type: ignore[arg-type]
            set_at=row.set_at,
        )

    def org_unit(history: list[PersonOrgUnit], kind: str, day: date) -> OrgUnitRef | None:
        found = organization.unit_on(history, kind, day)
        return org_units.get(found) if found is not None else None

    out = []
    for p in rows:
        today = people.today_in(p.time_zone)
        on_schedule = calendars.latest_on(schedule_rows[p.id], today)
        on_calendar = calendars.latest_on(calendar_rows[p.id], today)
        out.append(
            PersonOut(
                id=p.id,
                display_name=p.display_name,
                time_zone=p.time_zone,
                active=p.active,
                user=ref(p.user_id) if p.user_id is not None else None,
                source=people.source_on(history[p.id], today),
                identities=[link(i) for i in links[p.id]],
                sources=[
                    SourceOut(
                        id=s.id,
                        source="baluarte" if s.source == "baluarte" else "provider",
                        effective_from=s.effective_from,
                        reason=s.reason,
                        set_by=actor(s.set_by, s.set_by_user_id),  # type: ignore[arg-type]
                        set_at=s.set_at,
                    )
                    for s in history[p.id]
                ],
                approvers=[approver(a) for a in assigned[p.id]],
                schedule=assignment(on_schedule) if on_schedule else None,
                calendar=assignment(on_calendar) if on_calendar else None,
                schedules=[assignment(a) for a in schedule_rows[p.id]],
                calendars=[assignment(a) for a in calendar_rows[p.id]],
                department=org_unit(org_rows[p.id], "department", today),
                cost_center=org_unit(org_rows[p.id], "cost_center", today),
                organization=[
                    OrgAssignmentOut(
                        id=r.id,
                        kind="department" if r.kind == "department" else "cost_center",
                        unit=org_units.get(r.org_unit_id) if r.org_unit_id else None,
                        effective_from=r.effective_from,
                        reason=r.reason,
                        set_by=actor(r.set_by, r.set_by_user_id),  # type: ignore[arg-type]
                        set_at=r.set_at,
                    )
                    for r in org_rows[p.id]
                ],
                created_by=actor(p.created_by, p.created_by_user_id),  # type: ignore[arg-type]
                created_at=p.created_at,
                updated_at=p.updated_at,
            )
        )
    return out


def _view(db: Session, person: Person) -> PersonOut:
    [found] = _views(db, [person])
    return found


@router.get("", response_model=PeoplePage, summary="List people")
def list_people(
    principal: Admin,
    db: Annotated[Session, Depends(database)],
    state: Literal["active", "all"] = "active",
) -> PeoplePage:
    statement = select(Person).order_by(Person.display_name, Person.id)
    if state == "active":
        statement = statement.where(Person.active.is_(True))
    return PeoplePage(items=_views(db, list(db.scalars(statement))))


@router.get(
    "/me",
    response_model=MeOut,
    summary="The signed-in user's person record, and whom they approve time for",
)
def my_person(principal: Signed, db: Annotated[Session, Depends(database)]) -> MeOut:
    person = db.scalar(select(Person).where(Person.user_id == principal.user_id))
    return MeOut(
        person=_view(db, person) if person is not None else None,
        approves=people.approves(db, principal.user_id),
    )


def _expected(db: Session, person: Person, start: date | None, end: date | None) -> ExpectedOut:
    if start is None or end is None:
        today = people.today_in(person.time_zone)
        start, end = calendars.period_containing(calendars.period_history(db), today)
    days = calendars.expected(db, person.id, start, end)
    return ExpectedOut(
        person_id=person.id,
        start=start,
        end=end,
        expected_minutes=sum(d.expected_minutes for d in days),
        days=[
            ExpectedDayOut(
                day=d.day,
                schedule_id=d.schedule_id,
                scheduled_minutes=d.scheduled_minutes,
                holiday=d.holiday,
                expected_minutes=d.expected_minutes,
            )
            for d in days
        ],
    )


@router.get(
    "/me/expected",
    response_model=ExpectedOut,
    summary="The signed-in user's expected time per day (the current period by default)",
)
def my_expected(
    principal: Signed,
    db: Annotated[Session, Depends(database)],
    start: date | None = None,
    end: date | None = None,
) -> ExpectedOut:
    person = db.scalar(select(Person).where(Person.user_id == principal.user_id))
    if person is None:
        raise _not_found()
    try:
        return _expected(db, person, start, end)
    except people.PeopleRefused as error:
        raise _refused(error) from error


@router.get(
    "/suggestions",
    response_model=SuggestionsOut,
    summary="Links to offer: sign-ins through a connection's host, and unattributed usernames",
)
def suggestions(principal: Admin, db: Annotated[Session, Depends(database)]) -> SuggestionsOut:
    sign_ins, unattributed = people.suggestions(db)
    users = {
        u.id: u
        for u in db.scalars(select(AppUser).where(AppUser.id.in_({s.user_id for s in sign_ins})))
    }
    return SuggestionsOut(
        sign_ins=[
            SignInSuggestionOut(
                user=UserRef(
                    user_id=s.user_id,
                    display_name=s.display_name,
                    email=users[s.user_id].email,
                    username=s.username,
                ),
                connection_id=s.instance_id,
                connection=s.connection,
                username=s.username,
                time_entries=s.time_entries,
            )
            for s in sign_ins
        ],
        unattributed=[
            UnattributedOut(
                connection_id=u.instance_id,
                connection=u.connection,
                username=u.username,
                user_name=u.user_name,
                time_entries=u.time_entries,
                seconds=u.seconds,
                last_spent_at=u.last_spent_at,
            )
            for u in unattributed
        ],
    )


@router.get("/{person_id}", response_model=PersonOut, summary="One person")
def get_person(
    person_id: PersonId, principal: Admin, db: Annotated[Session, Depends(database)]
) -> PersonOut:
    try:
        return _view(db, people.get(db, person_id))
    except people.UnknownPerson as error:
        raise _not_found() from error


@router.post(
    "", response_model=PersonOut, status_code=status.HTTP_201_CREATED, summary="Add a person"
)
def create_person(
    body: PersonIn, principal: Admin, db: Annotated[Session, Depends(database)]
) -> PersonOut:
    try:
        person = people.create(db, _by(principal), body.display_name, body.time_zone, body.user_id)
    except people.PeopleRefused as error:
        db.rollback()
        raise _refused(error) from error
    db.commit()
    return _view(db, person)


@router.patch("/{person_id}", response_model=PersonOut, summary="Change a person")
def update_person(
    person_id: PersonId,
    body: PersonPatch,
    principal: Admin,
    db: Annotated[Session, Depends(database)],
) -> PersonOut:
    fields = body.model_fields_set
    try:
        person = people.get(db, person_id, lock=True)
        people.update(
            db,
            person,
            _by(principal),
            display_name=body.display_name,
            time_zone=body.time_zone,
            active=body.active,
            set_user="user_id" in fields,
            user_id=body.user_id,
        )
    except people.UnknownPerson as error:
        raise _not_found() from error
    except people.PeopleRefused as error:
        db.rollback()
        raise _refused(error) from error
    db.commit()
    return _view(db, person)


@router.post(
    "/{person_id}/identities",
    response_model=PersonOut,
    status_code=status.HTTP_201_CREATED,
    summary="Confirm a provider username as the person's",
)
def link_identity(
    person_id: PersonId,
    body: IdentityIn,
    principal: Admin,
    db: Annotated[Session, Depends(database)],
) -> PersonOut:
    try:
        person = people.get(db, person_id)
        people.link(db, person, body.connection_id, body.username, _by(principal))
    except people.UnknownPerson as error:
        raise _not_found() from error
    except people.PeopleRefused as error:
        db.rollback()
        raise _refused(error) from error
    db.commit()
    return _view(db, person)


@router.post(
    "/{person_id}/identities/{identity_id}/end",
    response_model=PersonOut,
    summary="End a provider link",
)
def end_identity(
    person_id: PersonId,
    identity_id: Annotated[int, Path(gt=0)],
    principal: Admin,
    db: Annotated[Session, Depends(database)],
) -> PersonOut:
    try:
        person = people.get(db, person_id)
        people.unlink(db, person, identity_id, _by(principal))
    except people.UnknownPerson as error:
        raise _not_found() from error
    except people.PeopleRefused as error:
        db.rollback()
        raise _refused(error) from error
    db.commit()
    return _view(db, person)


@router.post(
    "/{person_id}/sources",
    response_model=PersonOut,
    status_code=status.HTTP_201_CREATED,
    summary="Set the person's source of record for issue time from a date",
)
def set_source(
    person_id: PersonId,
    body: SourceIn,
    principal: Admin,
    db: Annotated[Session, Depends(database)],
) -> PersonOut:
    try:
        person = people.get(db, person_id)
        people.set_source(db, person, body.source, body.effective_from, body.reason, _by(principal))
    except people.UnknownPerson as error:
        raise _not_found() from error
    except people.PeopleRefused as error:
        db.rollback()
        raise _refused(error) from error
    db.commit()
    return _view(db, person)


@router.post(
    "/{person_id}/organization",
    response_model=PersonOut,
    status_code=status.HTTP_201_CREATED,
    summary="Set the person's department or cost center from a date",
)
def set_organization(
    person_id: PersonId,
    body: OrgIn,
    principal: Admin,
    db: Annotated[Session, Depends(database)],
) -> PersonOut:
    try:
        person = people.get(db, person_id)
        organization.assign(
            db,
            person,
            body.kind,
            body.org_unit_id,
            body.effective_from,
            body.reason,
            _by(principal),
        )
    except people.UnknownPerson as error:
        raise _not_found() from error
    except people.PeopleRefused as error:
        db.rollback()
        raise _refused(error) from error
    db.commit()
    return _view(db, person)


@router.post(
    "/{person_id}/approvers",
    response_model=PersonOut,
    status_code=status.HTTP_201_CREATED,
    summary="Assign the person's primary or backup time approver",
)
def assign_approver(
    person_id: PersonId,
    body: ApproverIn,
    principal: Admin,
    db: Annotated[Session, Depends(database)],
) -> PersonOut:
    try:
        person = people.get(db, person_id, lock=True)
        people.assign_approver(db, person, body.user_id, body.role, _by(principal))
    except people.UnknownPerson as error:
        raise _not_found() from error
    except people.PeopleRefused as error:
        db.rollback()
        raise _refused(error) from error
    db.commit()
    return _view(db, person)


@router.post(
    "/{person_id}/approvers/{approver_id}/end",
    response_model=PersonOut,
    summary="End an approver assignment",
)
def end_approver(
    person_id: PersonId,
    approver_id: Annotated[int, Path(gt=0)],
    principal: Admin,
    db: Annotated[Session, Depends(database)],
) -> PersonOut:
    try:
        person = people.get(db, person_id)
        people.end_approver(db, person, approver_id, _by(principal))
    except people.UnknownPerson as error:
        raise _not_found() from error
    except people.PeopleRefused as error:
        db.rollback()
        raise _refused(error) from error
    db.commit()
    return _view(db, person)


@router.get(
    "/{person_id}/expected",
    response_model=ExpectedOut,
    summary="A person's expected time per day (the current period by default), for them, their "
    "approvers and administrators",
)
def person_expected(
    person_id: PersonId,
    principal: Signed,
    db: Annotated[Session, Depends(database)],
    start: date | None = None,
    end: date | None = None,
) -> ExpectedOut:
    person = db.get(Person, person_id)
    if person is None or not reads_time_of(db, principal, person):
        raise _not_found()
    try:
        return _expected(db, person, start, end)
    except people.PeopleRefused as error:
        raise _refused(error) from error


@router.post(
    "/{person_id}/schedules",
    response_model=PersonOut,
    status_code=status.HTTP_201_CREATED,
    summary="Assign the person's work schedule from a date",
)
def assign_schedule(
    person_id: PersonId,
    body: ScheduleAssignIn,
    principal: Admin,
    db: Annotated[Session, Depends(database)],
) -> PersonOut:
    try:
        person = people.get(db, person_id)
        calendars.assign_schedule(db, person, body.schedule_id, body.effective_from, _by(principal))
    except people.UnknownPerson as error:
        raise _not_found() from error
    except people.PeopleRefused as error:
        db.rollback()
        raise _refused(error) from error
    db.commit()
    return _view(db, person)


@router.post(
    "/{person_id}/calendars",
    response_model=PersonOut,
    status_code=status.HTTP_201_CREATED,
    summary="Assign the person's holiday calendar (or none) from a date",
)
def assign_calendar(
    person_id: PersonId,
    body: CalendarAssignIn,
    principal: Admin,
    db: Annotated[Session, Depends(database)],
) -> PersonOut:
    try:
        person = people.get(db, person_id)
        calendars.assign_calendar(db, person, body.calendar_id, body.effective_from, _by(principal))
    except people.UnknownPerson as error:
        raise _not_found() from error
    except people.PeopleRefused as error:
        db.rollback()
        raise _refused(error) from error
    db.commit()
    return _view(db, person)
