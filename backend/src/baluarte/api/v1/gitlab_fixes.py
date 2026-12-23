"""The "Fix in GitLab" list (M29.4, ADR-0032, docs/TIME_CAPTURE.md).

A person reads their own list and marks an item done in GitLab; only they can, since Baluarte
never acts in GitLab for anyone. Their approvers and administrators of the deployment read the
list, and approvers ask for and withdraw corrections.
"""

from collections import Counter
from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from baluarte import people
from baluarte.api.v1.people import Signed, _by, _refused
from baluarte.api.v1.time_records import ForPerson, _me, _readable, _writable
from baluarte.auth.dependencies import Principal, database
from baluarte.db.models import Person
from baluarte.people import PeopleRefused
from baluarte.timecapture import gitlab_fixes
from baluarte.timecapture.gitlab_fixes import FixKind, FixState

router = APIRouter(prefix="/time-capture", tags=["time capture"])

Db = Annotated[Session, Depends(database)]


class FixOut(BaseModel):
    key: str
    kind: FixKind
    title: str
    # open, checking (collected again, not settled yet) or reopened (a collection did not show
    # the change).
    state: FixState
    reference: str | None
    url: str | None
    work_date: date | None
    period_start: date | None
    period_end: date | None
    # Missing time: minutes short. Correction: what GitLab should show. Label: time on the item.
    minutes: int
    # A correction: what GitLab shows now, as last collected.
    shown_minutes: int | None
    short_days: list[date]
    labels: list[str]
    reason: str | None
    note: str | None
    requested_by: str | None
    correction_id: int | None
    marked_at: datetime | None
    settled_at: datetime | None


class FixesOut(BaseModel):
    person_id: int
    person: str
    # Whether the caller is the person, who alone marks items done.
    own: bool
    items: list[FixOut]


def _list(db: Session, person: Person, principal: Principal) -> FixesOut:
    return FixesOut(
        person_id=person.id,
        person=person.display_name,
        own=person.user_id == principal.user_id,
        items=[
            FixOut.model_validate(fix, from_attributes=True)
            for fix in gitlab_fixes.fixes(db, person)
        ],
    )


@router.get(
    "/gitlab-fixes",
    response_model=FixesOut,
    summary="What to change in GitLab: the caller's own list, or a person's they approve",
)
def list_fixes(principal: Signed, db: Db, person_id: ForPerson = None) -> FixesOut:
    person = _readable(db, principal, person_id)
    return _list(db, person, principal)


class DoneIn(BaseModel):
    key: str = Field(min_length=1, max_length=200)


@router.post(
    "/gitlab-fixes/done",
    response_model=FixesOut,
    summary="Say an item is done in GitLab; its projects are collected again to check",
)
def mark_done(body: DoneIn, principal: Signed, db: Db) -> FixesOut:
    person = _me(db, principal)
    try:
        gitlab_fixes.mark_done(db, person, body.key, _by(principal))
    except gitlab_fixes.UnknownFix as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such item on your list") from error
    except PeopleRefused as error:
        db.rollback()
        raise _refused(error) from error
    db.commit()
    return _list(db, person, principal)


class CorrectionIn(BaseModel):
    # The issue or merge request: group/project#12 or group/project!3.
    reference: str = Field(min_length=1, max_length=500)
    connection_id: int | None = Field(default=None, gt=0)
    work_date: date
    # What GitLab should show for the person on the item that day; 0 to remove it.
    minutes: int = Field(ge=0, le=1440)
    note: str = Field(min_length=1, max_length=gitlab_fixes.MAX_NOTE)


@router.post(
    "/gitlab-corrections",
    response_model=FixesOut,
    status_code=status.HTTP_201_CREATED,
    summary="Ask a person to correct their time in GitLab (their approver or an administrator)",
)
def request_correction(
    body: CorrectionIn, principal: Signed, db: Db, person_id: ForPerson = None
) -> FixesOut:
    person = _writable(db, principal, person_id)
    try:
        gitlab_fixes.request_correction(
            db,
            person,
            body.reference,
            body.work_date,
            body.minutes,
            body.note,
            _by(principal),
            body.connection_id,
        )
    except PeopleRefused as error:
        db.rollback()
        raise _refused(error) from error
    db.commit()
    return _list(db, person, principal)


@router.post(
    "/gitlab-corrections/{correction_id}/withdraw",
    response_model=FixesOut,
    summary="Withdraw a correction not yet confirmed",
)
def withdraw_correction(
    correction_id: Annotated[int, Path(gt=0)],
    principal: Signed,
    db: Db,
    person_id: ForPerson = None,
) -> FixesOut:
    person = _writable(db, principal, person_id)
    try:
        gitlab_fixes.withdraw_correction(db, person, correction_id, _by(principal))
    except gitlab_fixes.UnknownFix as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such correction") from error
    except PeopleRefused as error:
        db.rollback()
        raise _refused(error) from error
    db.commit()
    return _list(db, person, principal)


class PersonFixes(BaseModel):
    person_id: int
    person: str
    # Items by state, and by kind.
    states: dict[str, int]
    kinds: dict[str, int]


class TeamFixesOut(BaseModel):
    people: list[PersonFixes]


@router.get(
    "/gitlab-fixes/team",
    response_model=TeamFixesOut,
    summary="What the people the caller approves still have to change in GitLab",
)
def team_fixes(principal: Signed, db: Db) -> TeamFixesOut:
    ids = people.approves(db, principal.user_id)
    out = []
    for person in db.scalars(
        select(Person)
        .where(Person.id.in_(ids), Person.active.is_(True))
        .order_by(Person.display_name, Person.id)
    ):
        found = gitlab_fixes.fixes(db, person)
        if found:
            out.append(
                PersonFixes(
                    person_id=person.id,
                    person=person.display_name,
                    states=dict(Counter(f.state for f in found)),
                    kinds=dict(Counter(f.kind for f in found)),
                )
            )
    return TeamFixesOut(people=out)
