"""People whose time is recorded (roadmap M16.1, docs/TIME_CAPTURE.md#people-m161).

Administrators keep people: each linked to one Baluarte user or none, with a time zone, provider
usernames confirmed as theirs, a source of record for issue time from a date, and a time
approver with an optional backup. A matching sign-in is only ever a suggestion. Every change is
audited as ``person.*``; links, sources and approvers keep their history (triggers).
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Literal
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from baluarte import audit
from baluarte.db.models import (
    AppUser,
    GitLabInstance,
    Person,
    PersonApprover,
    PersonIdentity,
    PersonSource,
    TimeEntry,
)
from baluarte.policy.changes import Actor

Source = Literal["provider", "baluarte"]
ApproverRole = Literal["primary", "backup"]
# Issue time comes from the provider until an administrator says otherwise.
DEFAULT_SOURCE: Source = "provider"
MAX_NAME = 200
MAX_USERNAME = 255
MAX_REASON = 1000
MAX_SUGGESTIONS = 500


class PeopleRefused(Exception):
    """The change cannot be made; ``code`` says why. ``invalid`` marks bad input (422)."""

    def __init__(self, code: str, message: str, *, invalid: bool = False) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.invalid = invalid


class UnknownPerson(Exception):
    pass


def _record(db: Session, by: Actor, action: str, person_id: int, **details: object) -> None:
    audit.record(
        db,
        actor=by.actor,
        action=f"person.{action}",
        resource_type="person",
        resource_id=str(person_id),
        details=details,
    )


def check_time_zone(name: str) -> str:
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError) as error:
        raise PeopleRefused(
            "time_zone", "Choose a time zone such as Europe/Madrid", invalid=True
        ) from error
    return name


def today_in(time_zone: str) -> date:
    """Today's date in the person's time zone (UTC when the zone is unknown)."""
    try:
        return datetime.now(ZoneInfo(time_zone)).date()
    except (ZoneInfoNotFoundError, ValueError):
        return datetime.now(UTC).date()


def _name(value: str) -> str:
    cleaned = value.strip()
    if not 1 <= len(cleaned) <= MAX_NAME:
        raise PeopleRefused(
            "display_name", f"Give a name of up to {MAX_NAME} characters", invalid=True
        )
    return cleaned


def _user(db: Session, user_id: int, person_id: int | None = None) -> AppUser:
    user = db.get(AppUser, user_id)
    if user is None:
        raise PeopleRefused("unknown_user", "No such user has signed in")
    holder = db.scalar(select(Person.id).where(Person.user_id == user_id))
    if holder is not None and holder != person_id:
        raise PeopleRefused("user_taken", "That user is already another person's")
    return user


def get(db: Session, person_id: int, *, lock: bool = False) -> Person:
    person = db.get(Person, person_id, with_for_update=lock)
    if person is None:
        raise UnknownPerson
    return person


def create(
    db: Session, by: Actor, display_name: str, time_zone: str, user_id: int | None = None
) -> Person:
    """A new person, active, with no links; the caller commits."""
    if user_id is not None:
        _user(db, user_id)
    person = Person(
        display_name=_name(display_name),
        time_zone=check_time_zone(time_zone),
        user_id=user_id,
        created_by=by.actor,
        created_by_user_id=by.user_id,
    )
    db.add(person)
    db.flush()
    _record(db, by, "created", person.id, user_id=user_id, time_zone=person.time_zone)
    return person


def update(
    db: Session,
    person: Person,
    by: Actor,
    *,
    display_name: str | None = None,
    time_zone: str | None = None,
    set_user: bool = False,
    user_id: int | None = None,
    active: bool | None = None,
) -> Person:
    """Change a person's name, time zone, whether they are active and, with ``set_user``, the
    user they are (``None`` for none); the caller commits."""
    changed: dict[str, object] = {}
    if display_name is not None and _name(display_name) != person.display_name:
        person.display_name = _name(display_name)
        changed["display_name"] = True
    if time_zone is not None and time_zone != person.time_zone:
        person.time_zone = check_time_zone(time_zone)
        changed["time_zone"] = person.time_zone
    if set_user and user_id != person.user_id:
        if user_id is not None:
            _user(db, user_id, person.id)
            if user_id in _approvers(db, person.id):
                raise PeopleRefused("own_approver", "A person cannot be their own time approver")
        person.user_id = user_id
        changed["user_id"] = user_id
    if active is not None and active != person.active:
        person.active = active
        changed["active"] = active
    if changed:
        person.updated_at = datetime.now(UTC)
        db.flush()
        _record(db, by, "updated", person.id, **changed)
    return person


# --- provider links ------------------------------------------------------------------------


def identities(db: Session, person_ids: Sequence[int]) -> dict[int, list[PersonIdentity]]:
    out: dict[int, list[PersonIdentity]] = {i: [] for i in person_ids}
    if person_ids:
        for row in db.scalars(
            select(PersonIdentity)
            .where(PersonIdentity.person_id.in_(person_ids))
            .order_by(PersonIdentity.ended_at.is_not(None), PersonIdentity.id)
        ):
            out[row.person_id].append(row)
    return out


def link(db: Session, person: Person, instance_id: int, username: str, by: Actor) -> PersonIdentity:
    """Confirm a provider username on a connection as the person's; the caller commits."""
    cleaned = username.strip().lstrip("@")
    if not 1 <= len(cleaned) <= MAX_USERNAME:
        raise PeopleRefused("username", "Give the provider username", invalid=True)
    instance = db.get(GitLabInstance, instance_id)
    if instance is None or instance.removed_at is not None:
        raise PeopleRefused("unknown_connection", "No such connection")
    holder = db.scalar(
        select(PersonIdentity).where(
            PersonIdentity.instance_id == instance_id,
            func.lower(PersonIdentity.username) == cleaned.lower(),
            PersonIdentity.ended_at.is_(None),
        )
    )
    if holder is not None:
        code = "already_linked" if holder.person_id == person.id else "linked_elsewhere"
        raise PeopleRefused(code, "That username is already linked on this connection")
    row = PersonIdentity(
        person_id=person.id,
        instance_id=instance_id,
        username=cleaned,
        confirmed_by=by.actor,
        confirmed_by_user_id=by.user_id,
    )
    db.add(row)
    db.flush()
    _record(db, by, "linked", person.id, instance_id=instance_id, username=cleaned)
    return row


def unlink(db: Session, person: Person, identity_id: int, by: Actor) -> PersonIdentity:
    row = db.get(PersonIdentity, identity_id, with_for_update=True)
    if row is None or row.person_id != person.id:
        raise UnknownPerson
    if row.ended_at is not None:
        raise PeopleRefused("already_ended", "This link has already ended")
    row.ended_at = datetime.now(UTC)
    row.ended_by = by.actor
    row.ended_by_user_id = by.user_id
    db.flush()
    _record(db, by, "unlinked", person.id, instance_id=row.instance_id, username=row.username)
    return row


def owner_of(db: Session, instance_id: int, username: str | None) -> int | None:
    """The person an imported log by ``username`` on the connection counts for, if any."""
    if not username:
        return None
    return db.scalar(
        select(PersonIdentity.person_id).where(
            PersonIdentity.instance_id == instance_id,
            func.lower(PersonIdentity.username) == username.lower(),
            PersonIdentity.ended_at.is_(None),
        )
    )


# --- source of record -----------------------------------------------------------------------


def sources(db: Session, person_ids: Sequence[int]) -> dict[int, list[PersonSource]]:
    out: dict[int, list[PersonSource]] = {i: [] for i in person_ids}
    if person_ids:
        for row in db.scalars(
            select(PersonSource)
            .where(PersonSource.person_id.in_(person_ids))
            .order_by(PersonSource.effective_from, PersonSource.id)
        ):
            out[row.person_id].append(row)
    return out


def source_on(history: Sequence[PersonSource], day: date) -> Source:
    """The source in force on ``day``: the latest set on or before it, else the default."""
    found: Source = DEFAULT_SOURCE
    for row in sorted(history, key=lambda r: (r.effective_from, r.id)):
        if row.effective_from <= day:
            found = "baluarte" if row.source == "baluarte" else "provider"
    return found


def set_source(
    db: Session,
    person: Person,
    source: Source,
    effective_from: date,
    reason: str | None,
    by: Actor,
) -> PersonSource:
    """The person's source of record from ``effective_from``; the caller commits. Timesheets
    (M16.4) refuse a date inside an approved period."""
    if source not in ("provider", "baluarte"):
        raise PeopleRefused("source", "Choose provider or baluarte", invalid=True)
    why = (reason or "").strip() or None
    if why is not None and len(why) > MAX_REASON:
        raise PeopleRefused(
            "reason", f"Give a reason of up to {MAX_REASON} characters", invalid=True
        )
    row = PersonSource(
        person_id=person.id,
        source=source,
        effective_from=effective_from,
        reason=why,
        set_by=by.actor,
        set_by_user_id=by.user_id,
    )
    db.add(row)
    db.flush()
    _record(
        db,
        by,
        "source_set",
        person.id,
        source=source,
        effective_from=effective_from.isoformat(),
    )
    return row


# --- approvers ------------------------------------------------------------------------------


def approvers(db: Session, person_ids: Sequence[int]) -> dict[int, list[PersonApprover]]:
    out: dict[int, list[PersonApprover]] = {i: [] for i in person_ids}
    if person_ids:
        for row in db.scalars(
            select(PersonApprover)
            .where(PersonApprover.person_id.in_(person_ids))
            .order_by(PersonApprover.ended_at.is_not(None), PersonApprover.role, PersonApprover.id)
        ):
            out[row.person_id].append(row)
    return out


def _approvers(db: Session, person_id: int) -> set[int]:
    return set(
        db.scalars(
            select(PersonApprover.approver_user_id).where(
                PersonApprover.person_id == person_id, PersonApprover.ended_at.is_(None)
            )
        )
    )


def assign_approver(
    db: Session, person: Person, user_id: int, role: ApproverRole, by: Actor
) -> PersonApprover:
    """Make ``user_id`` the person's approver in ``role``, ending whoever held it; the caller
    commits. Nobody approves their own time; one user is never both primary and backup."""
    if role not in ("primary", "backup"):
        raise PeopleRefused("role", "Choose primary or backup", invalid=True)
    if db.get(AppUser, user_id) is None:
        raise PeopleRefused("unknown_user", "No such user has signed in")
    if person.user_id == user_id:
        raise PeopleRefused("own_approver", "A person cannot be their own time approver")
    current = {
        row.role: row
        for row in db.scalars(
            select(PersonApprover)
            .where(PersonApprover.person_id == person.id, PersonApprover.ended_at.is_(None))
            .with_for_update()
        )
    }
    other = current.get("backup" if role == "primary" else "primary")
    if other is not None and other.approver_user_id == user_id:
        raise PeopleRefused("same_approver", "The primary and backup approvers must differ")
    held = current.get(role)
    if held is not None:
        if held.approver_user_id == user_id:
            return held
        _end_approver(db, held, by)
    row = PersonApprover(
        person_id=person.id,
        approver_user_id=user_id,
        role=role,
        assigned_by=by.actor,
        assigned_by_user_id=by.user_id,
    )
    db.add(row)
    db.flush()
    _record(db, by, "approver_assigned", person.id, role=role, approver_user_id=user_id)
    return row


def _end_approver(db: Session, row: PersonApprover, by: Actor) -> None:
    row.ended_at = datetime.now(UTC)
    row.ended_by = by.actor
    row.ended_by_user_id = by.user_id
    db.flush()
    _record(
        db,
        by,
        "approver_ended",
        row.person_id,
        role=row.role,
        approver_user_id=row.approver_user_id,
    )


def end_approver(db: Session, person: Person, approver_id: int, by: Actor) -> PersonApprover:
    row = db.get(PersonApprover, approver_id, with_for_update=True)
    if row is None or row.person_id != person.id:
        raise UnknownPerson
    if row.ended_at is not None:
        raise PeopleRefused("already_ended", "This assignment has already ended")
    _end_approver(db, row, by)
    return row


def approves(db: Session, user_id: int) -> list[int]:
    """The people ``user_id`` approves time for now, as primary or backup."""
    return list(
        db.scalars(
            select(PersonApprover.person_id)
            .where(PersonApprover.approver_user_id == user_id, PersonApprover.ended_at.is_(None))
            .distinct()
        )
    )


# --- suggestions ----------------------------------------------------------------------------


@dataclass(frozen=True)
class SignInSuggestion:
    """A signed-in user with no person whose sign-in username matches a connection's host."""

    user_id: int
    display_name: str | None
    username: str
    instance_id: int
    connection: str
    time_entries: int


@dataclass(frozen=True)
class Unattributed:
    """A provider username with imported time that no open link claims."""

    instance_id: int
    connection: str
    username: str
    user_name: str | None
    time_entries: int
    seconds: int
    last_spent_at: datetime


def _host(url: str | None) -> str:
    return (urlsplit(url or "").hostname or "").lower()


def suggestions(db: Session) -> tuple[list[SignInSuggestion], list[Unattributed]]:
    """Links to offer an administrator: users whose sign-in went through a connection's own host
    with a username, and usernames with imported time no one is linked to. Nothing is linked."""
    connections = {
        row.id: row
        for row in db.scalars(select(GitLabInstance).where(GitLabInstance.removed_at.is_(None)))
    }
    open_links = {
        (row.instance_id, row.username.lower())
        for row in db.scalars(select(PersonIdentity).where(PersonIdentity.ended_at.is_(None)))
    }
    counts: dict[tuple[int, str], tuple[int, int, datetime, str | None, str]] = {}
    for instance_id, username, entries, seconds, last, name in db.execute(
        select(
            TimeEntry.instance_id,
            TimeEntry.username,
            func.count(),
            func.coalesce(func.sum(TimeEntry.seconds), 0),
            func.max(TimeEntry.spent_at),
            func.max(TimeEntry.user_name),
        )
        .where(TimeEntry.username.is_not(None), TimeEntry.removed_at.is_(None))
        .group_by(TimeEntry.instance_id, TimeEntry.username)
    ):
        if username:
            counts[(instance_id, username.lower())] = (entries, int(seconds), last, name, username)

    people_users = set(db.scalars(select(Person.user_id).where(Person.user_id.is_not(None))))
    sign_ins: list[SignInSuggestion] = []
    for user in db.scalars(
        select(AppUser).where(AppUser.username.is_not(None)).order_by(AppUser.id)
    ):
        if user.id in people_users or not user.username:
            continue
        for instance in connections.values():
            if _host(instance.base_url) != _host(user.issuer):
                continue
            key = (instance.id, user.username.lower())
            if key in open_links:
                continue
            sign_ins.append(
                SignInSuggestion(
                    user_id=user.id,
                    display_name=user.display_name,
                    username=user.username,
                    instance_id=instance.id,
                    connection=instance.name or instance.base_url,
                    time_entries=counts.get(key, (0,))[0],
                )
            )
    unattributed = [
        Unattributed(
            instance_id=instance_id,
            connection=connections[instance_id].name or connections[instance_id].base_url,
            username=original,
            user_name=name,
            time_entries=entries,
            seconds=seconds,
            last_spent_at=last,
        )
        for (instance_id, lowered), (entries, seconds, last, name, original) in sorted(
            counts.items(), key=lambda item: (-item[1][0], item[0])
        )
        if instance_id in connections and (instance_id, lowered) not in open_links
    ]
    return sign_ins[:MAX_SUGGESTIONS], unattributed[:MAX_SUGGESTIONS]
