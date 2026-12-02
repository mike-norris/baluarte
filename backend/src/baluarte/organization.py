"""Organization and fiscal dimensions for reports (roadmap M19.1, docs/REPORTING.md).

Departments and cost centers are short lists administrators keep. A person has at most one of
each on any date, from dated rows: past months keep the organization people had then, so a
report groups each line by the person's department and cost center on its work date.

The fiscal year starts in one month, deployment-wide, and has three-month quarters. Months stay
the unit for time, cost and closing: a fiscal period only groups whole months, so regrouping
never changes a month's figures. A change of start month takes effect from the first month of a
fiscal year under the new start; the year before it is cut short.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Literal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from baluarte import audit
from baluarte.db.models import ORG_UNIT_KINDS, FiscalCalendar, OrgUnit, Person, PersonOrgUnit
from baluarte.finance import locks
from baluarte.people import PeopleRefused
from baluarte.policy.changes import Actor

Kind = Literal["department", "cost_center"]
CODE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,31}$")
MAX_NAME = 200
MAX_REASON = 1000
DEFAULT_START_MONTH = 1
NAMES = {"department": "department", "cost_center": "cost center"}


class UnknownUnit(LookupError):
    pass


def _record(db: Session, by: Actor, action: str, kind: str, rid: int, **details: object) -> None:
    audit.record(
        db,
        actor=by.actor,
        action=action,
        resource_type=kind,
        resource_id=str(rid),
        details=details,
    )


def _reason(value: str | None) -> str | None:
    cleaned = (value or "").strip() or None
    if cleaned is not None and len(cleaned) > MAX_REASON:
        raise PeopleRefused(
            "reason", f"Give a reason of up to {MAX_REASON} characters", invalid=True
        )
    return cleaned


def _kind(value: str) -> Kind:
    if value not in ORG_UNIT_KINDS:
        raise PeopleRefused("kind", "Choose department or cost_center", invalid=True)
    return "department" if value == "department" else "cost_center"


def _name(value: str) -> str:
    cleaned = " ".join(value.split())
    if not 1 <= len(cleaned) <= MAX_NAME:
        raise PeopleRefused("name", f"Give a name of 1 to {MAX_NAME} characters", invalid=True)
    return cleaned


# --- departments and cost centers -----------------------------------------------------------


def units(db: Session, kind: str | None = None, *, archived: bool = True) -> Sequence[OrgUnit]:
    statement = select(OrgUnit).order_by(OrgUnit.kind, func.lower(OrgUnit.code), OrgUnit.id)
    if kind is not None:
        statement = statement.where(OrgUnit.kind == _kind(kind))
    if not archived:
        statement = statement.where(OrgUnit.archived_at.is_(None))
    return db.scalars(statement).all()


def get_unit(db: Session, unit_id: int, *, lock: bool = False) -> OrgUnit:
    statement = select(OrgUnit).where(OrgUnit.id == unit_id)
    if lock:
        statement = statement.with_for_update()
    unit = db.scalar(statement)
    if unit is None:
        raise UnknownUnit(unit_id)
    return unit


def create_unit(db: Session, kind: str, code: str, name: str, by: Actor) -> OrgUnit:
    which = _kind(kind)
    cleaned = code.strip()
    if not CODE.match(cleaned):
        raise PeopleRefused(
            "code",
            "Give a code of up to 32 letters, digits, dots, dashes or underscores",
            invalid=True,
        )
    taken = db.scalar(
        select(OrgUnit.id).where(OrgUnit.kind == which, func.lower(OrgUnit.code) == cleaned.lower())
    )
    if taken is not None:
        raise PeopleRefused("code_taken", f"A {NAMES[which]} with code {cleaned} exists")
    unit = OrgUnit(
        kind=which,
        code=cleaned,
        name=_name(name),
        created_by=by.actor,
        created_by_user_id=by.user_id,
    )
    db.add(unit)
    db.flush()
    _record(db, by, "org_unit.created", which, unit.id, code=unit.code, name=unit.name)
    return unit


def rename_unit(db: Session, unit: OrgUnit, name: str, by: Actor) -> OrgUnit:
    if unit.archived_at is not None:
        raise PeopleRefused("archived", f"{unit.code} is archived")
    cleaned = _name(name)
    if cleaned == unit.name:
        raise PeopleRefused("unchanged", f"{unit.code} is already named {cleaned}")
    was, unit.name = unit.name, cleaned
    db.flush()
    _record(db, by, "org_unit.renamed", unit.kind, unit.id, name=cleaned, was=was)
    return unit


def archive_unit(db: Session, unit: OrgUnit, today: date, by: Actor) -> OrgUnit:
    """Archive a unit nobody is in today or later; past assignments keep it."""
    if unit.archived_at is not None:
        raise PeopleRefused("archived", f"{unit.code} is already archived")
    rows = db.scalars(select(PersonOrgUnit).where(PersonOrgUnit.kind == unit.kind)).all()
    by_person: dict[int, list[PersonOrgUnit]] = {}
    for row in rows:
        by_person.setdefault(row.person_id, []).append(row)
    for history in by_person.values():
        later = {r.org_unit_id for r in history if r.effective_from > today}
        if unit.id in later or unit_on(history, unit.kind, today) == unit.id:
            raise PeopleRefused(
                "in_use", f"People are in {unit.code} today or later; move them first"
            )
    unit.archived_at = datetime.now(UTC)
    unit.archived_by = by.actor
    unit.archived_by_user_id = by.user_id
    db.flush()
    _record(db, by, "org_unit.archived", unit.kind, unit.id, code=unit.code)
    return unit


# --- people's departments and cost centers --------------------------------------------------


def assignments(db: Session, person_ids: Sequence[int]) -> dict[int, list[PersonOrgUnit]]:
    out: dict[int, list[PersonOrgUnit]] = {i: [] for i in person_ids}
    if person_ids:
        for row in db.scalars(
            select(PersonOrgUnit)
            .where(PersonOrgUnit.person_id.in_(person_ids))
            .order_by(PersonOrgUnit.effective_from, PersonOrgUnit.id)
        ):
            out[row.person_id].append(row)
    return out


def unit_on(history: Sequence[PersonOrgUnit], kind: str, day: date) -> int | None:
    """The unit of ``kind`` in force on ``day``: the latest row on or before it, else none."""
    found: int | None = None
    for row in sorted(history, key=lambda r: (r.effective_from, r.id)):
        if row.kind == kind and row.effective_from <= day:
            found = row.org_unit_id
    return found


def assign(
    db: Session,
    person: Person,
    kind: str,
    unit_id: int | None,
    effective_from: date,
    reason: str | None,
    by: Actor,
) -> PersonOrgUnit:
    """The person's department or cost center from ``effective_from`` (none when ``unit_id``
    is None); the caller commits. A closed month's organization cannot change."""
    which = _kind(kind)
    if unit_id is not None:
        try:
            unit = get_unit(db, unit_id)
        except UnknownUnit as error:
            raise PeopleRefused("unit", "Choose an existing unit", invalid=True) from error
        if unit.kind != which:
            raise PeopleRefused("unit", f"Choose a {NAMES[which]}", invalid=True)
        if unit.archived_at is not None:
            raise PeopleRefused("archived", f"{unit.code} is archived")
    locks.check_open(db, effective_from, f"A {NAMES[which]}")
    history = assignments(db, [person.id])[person.id]
    if unit_on(history, which, effective_from) == unit_id and any(r.kind == which for r in history):
        raise PeopleRefused("unchanged", f"That is already the {NAMES[which]} on {effective_from}")
    row = PersonOrgUnit(
        person_id=person.id,
        kind=which,
        org_unit_id=unit_id,
        effective_from=effective_from,
        reason=_reason(reason),
        set_by=by.actor,
        set_by_user_id=by.user_id,
    )
    db.add(row)
    db.flush()
    audit.record(
        db,
        actor=by.actor,
        action=f"person.{which}_set",
        resource_type="person",
        resource_id=str(person.id),
        details={"org_unit_id": unit_id, "effective_from": effective_from.isoformat()},
    )
    return row


def units_on(db: Session, person_ids: Sequence[int], day: date) -> dict[int, dict[str, int | None]]:
    """Each person's department and cost center on ``day``."""
    history = assignments(db, person_ids)
    return {
        pid: {kind: unit_on(rows, kind, day) for kind in ORG_UNIT_KINDS}
        for pid, rows in history.items()
    }


# --- fiscal calendar ------------------------------------------------------------------------


def _shift(month: date, months: int) -> date:
    index = month.year * 12 + month.month - 1 + months
    return date(index // 12, index % 12 + 1, 1)


def _months(start: date, end: date) -> int:
    return (end.year - start.year) * 12 + end.month - start.month


@dataclass(frozen=True)
class FiscalPeriod:
    month: date
    # The fiscal year: its first and last months, and the calendar year it ends in.
    year: int
    year_start: date
    year_end: date
    quarter: int
    quarter_start: date
    quarter_end: date
    # Shorter than twelve months: cut short by a change of start month.
    short: bool

    @property
    def year_label(self) -> str:
        return f"FY{self.year}"

    @property
    def quarter_label(self) -> str:
        return f"FY{self.year} Q{self.quarter}"


def fiscal_history(db: Session) -> Sequence[FiscalCalendar]:
    return db.scalars(
        select(FiscalCalendar).order_by(FiscalCalendar.effective_from, FiscalCalendar.id)
    ).all()


def start_month_on(history: Sequence[FiscalCalendar], month: date) -> int:
    found = DEFAULT_START_MONTH
    for row in history:
        if row.effective_from <= month:
            found = row.start_month
    return found


def fiscal_period(history: Sequence[FiscalCalendar], month: date) -> FiscalPeriod:
    """The fiscal year and quarter ``month`` falls in, under the calendar in force then."""
    month = month.replace(day=1)
    start = start_month_on(history, month)
    year_start = month.replace(month=start)
    if year_start > month:
        year_start = year_start.replace(year=month.year - 1)
    # A change of start month ends the year early; rows start on a year boundary of their own.
    later = [r.effective_from for r in history if r.effective_from > month]
    year_end = _shift(year_start, 11)
    if later and min(later) <= year_end:
        year_end = _shift(min(later), -1)
    offset = _months(year_start, month)
    quarter = offset // 3 + 1
    quarter_start = _shift(year_start, (quarter - 1) * 3)
    quarter_end = min(_shift(quarter_start, 2), year_end)
    return FiscalPeriod(
        month=month,
        year=year_end.year,
        year_start=year_start,
        year_end=year_end,
        quarter=quarter,
        quarter_start=quarter_start,
        quarter_end=quarter_end,
        short=_months(year_start, year_end) < 11,
    )


def set_fiscal_start(
    db: Session, start_month: int, effective_from: date, reason: str | None, by: Actor
) -> FiscalCalendar:
    """Start fiscal years in ``start_month`` from ``effective_from``, the first month of such a
    year; the caller commits. Past and closed fiscal years stay as reported."""
    if not 1 <= start_month <= 12:
        raise PeopleRefused("start_month", "Choose a month from 1 to 12", invalid=True)
    if effective_from.day != 1 or effective_from.month != start_month:
        raise PeopleRefused(
            "effective_from",
            "Start the change on the first day of the fiscal year's first month",
            invalid=True,
        )
    history = fiscal_history(db)
    if history and effective_from <= history[-1].effective_from:
        raise PeopleRefused(
            "order", f"Start after the latest change, from {history[-1].effective_from}"
        )
    if start_month_on(history, effective_from) == start_month:
        raise PeopleRefused("unchanged", "Fiscal years already start in that month")
    locks.check_open(db, effective_from, "A fiscal calendar")
    row = FiscalCalendar(
        start_month=start_month,
        effective_from=effective_from,
        reason=_reason(reason),
        set_by=by.actor,
        set_by_user_id=by.user_id,
    )
    db.add(row)
    db.flush()
    _record(
        db,
        by,
        "fiscal_calendar.set",
        "fiscal_calendar",
        row.id,
        start_month=start_month,
        effective_from=effective_from.isoformat(),
    )
    return row
