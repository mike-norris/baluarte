"""Reports (roadmap M19.2, docs/REPORTING.md#report-engine-m192).

Each report returns its definition (dimensions, measures with formulas, sources, limitations)
and its coverage with every result, and every figure drills down to the lines it sums
(``/lines`` with the figure's keys as filters). Reports read deployment-wide data, from the
default workspace:

- ``hours``: ``time:read``. By person needs ``time:read_people`` and names only the people the
  reader approves (administrators and finance: everyone).
- ``cost``: ``costs:read`` (finance: amounts, people and lines) or ``portfolio:costs``
  (aggregates, with too-small groups withheld, and drill-downs without people or amounts).

Every view is audited (``report.viewed``, ``report.lines_viewed``) with what was asked for.
"""

from datetime import date
from decimal import Decimal
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from baluarte import audit, people
from baluarte.auth.dependencies import Principal, current_principal, database
from baluarte.auth.roles import Permission, Role
from baluarte.planning import money
from baluarte.planning.items import PlanRefused
from baluarte.reports import engine, facts
from baluarte.reports.definitions import DEFINITIONS, Definition

router = APIRouter(prefix="/reports", tags=["reports"])

Signed = Annotated[Principal, Depends(current_principal)]
Db = Annotated[Session, Depends(database)]
Key = Annotated[str, Path(pattern="^[a-z_]{1,40}$")]
Filters = Annotated[
    list[str],
    Query(
        alias="filter",
        description="dimension:key, repeated; a group's keys drill down to its lines.",
    ),
]
GroupBy = Annotated[list[str], Query(description="Up to two dimensions.")]


class DimensionOut(BaseModel):
    key: str
    label: str
    description: str
    personal: bool
    overlapping: bool


class MeasureOut(BaseModel):
    key: str
    label: str
    unit: str
    formula: str
    money: bool


class DefinitionOut(BaseModel):
    key: str
    title: str
    description: str
    dimensions: list[DimensionOut]
    measures: list[MeasureOut]
    sources: list[str]
    limitations: list[str]


class CoverageOut(BaseModel):
    month: date
    # closed: frozen lines; calculated: worked out today; timesheets: the hours report.
    source: str
    lines: int
    # Timesheets overlapping the month still waiting for a decision.
    submitted: int
    unpriced_lines: int


class KeyOut(BaseModel):
    dimension: str
    key: str
    label: str


class CellOut(BaseModel):
    # Money measures are null when withheld.
    measures: dict[str, Decimal | None]
    people: int
    lines: int
    withheld: bool


class GroupOut(BaseModel):
    keys: list[KeyOut]
    figures: CellOut


class ReportOut(BaseModel):
    definition: DefinitionOut
    since: date
    until: date
    months: list[date]
    currency: str | None
    group_by: list[str]
    filters: dict[str, str]
    coverage: list[CoverageOut]
    groups: list[GroupOut]
    total: CellOut


class LinesOut(BaseModel):
    definition: DefinitionOut
    filters: dict[str, str]
    lines: list[dict[str, Any]]
    # Cut at the first lines; narrow the filters to see the rest.
    truncated: bool


def _definition(d: Definition) -> DefinitionOut:
    return DefinitionOut(
        key=d.key,
        title=d.title,
        description=d.description,
        dimensions=[
            DimensionOut(
                key=x.key,
                label=x.label,
                description=x.description,
                personal=x.personal,
                overlapping=x.overlapping,
            )
            for x in d.dimensions
        ],
        measures=[
            MeasureOut(key=m.key, label=m.label, unit=m.unit, formula=m.formula, money=m.money)
            for m in d.measures
        ],
        sources=list(d.sources),
        limitations=list(d.limitations),
    )


def _forbidden() -> HTTPException:
    return HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient permissions")


def _access(db: Session, principal: Principal, key: str) -> engine.Access:
    """The reader's access to report ``key``; 403 when they may not run it."""
    if not principal.in_default_workspace:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Reports read deployment-wide data, from the default workspace",
        )
    granted = principal.permissions
    finance = Permission.COSTS_READ in granted
    if key == "hours":
        if Permission.TIME_READ not in granted:
            raise _forbidden()
        everyone = finance or Role.ADMIN in principal.roles
        if everyone:
            return engine.Access(finance=False, people=True)
        if Permission.TIME_READ_PEOPLE in granted:
            scope = frozenset(people.approves(db, principal.user_id))
            return engine.Access(finance=False, people=True, person_scope=scope)
        return engine.Access(finance=False, people=False)
    if key == "cost":
        if not finance and Permission.PORTFOLIO_COSTS not in granted:
            raise _forbidden()
        return engine.Access(finance=finance, people=finance)
    raise HTTPException(status.HTTP_404_NOT_FOUND, "No such report")


def _filters(values: list[str]) -> dict[str, str]:
    out: dict[str, str] = {}
    for value in values:
        dimension, sep, key = value.partition(":")
        if not sep or not dimension or not key or dimension in out:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail={"code": "filter", "message": "Give each filter once, as dimension:key"},
            )
        out[dimension] = key
    return out


def _refused(error: people.PeopleRefused) -> HTTPException:
    return HTTPException(
        status.HTTP_422_UNPROCESSABLE_CONTENT if error.invalid else status.HTTP_403_FORBIDDEN,
        detail={"code": error.code, "message": error.message},
    )


def _read(db: Session, key: str, since: date, until: date) -> tuple[list[date], facts.Read]:
    try:
        months = money.months_between(since, until)
    except PlanRefused as error:
        raise _refused(error) from error
    return months, (facts.hours(db, months) if key == "hours" else facts.cost(db, months))


def _cell(definition: Definition, cell: engine.Cell) -> CellOut:
    hidden = {m.key for m in definition.measures if m.money} if cell.withheld else set()
    measures: dict[str, Decimal | None] = {
        m.key: None
        if m.key in hidden
        else Decimal(len(cell.people))
        if m.key == "people"
        else cell.measures.get(m.key, Decimal(0))
        for m in definition.measures
    }
    return CellOut(
        measures=measures,
        people=len(cell.people),
        lines=len(cell.line_keys),
        withheld=cell.withheld,
    )


def _audit(
    db: Session, principal: Principal, action: str, key: str, since: date, until: date, **more: Any
) -> None:
    audit.record(
        db,
        actor=principal.actor,
        action=action,
        resource_type="report",
        resource_id=key,
        details={"since": since.isoformat(), "until": until.isoformat(), **more},
    )
    db.commit()


@router.get("", response_model=list[DefinitionOut], summary="The reports the reader may run")
def list_reports(principal: Signed, db: Db) -> list[DefinitionOut]:
    out = []
    for key, definition in DEFINITIONS.items():
        try:
            _access(db, principal, key)
        except HTTPException:
            continue
        out.append(_definition(definition))
    return out


@router.get(
    "/{key}",
    response_model=ReportOut,
    summary="A report over whole months, grouped by up to two dimensions",
)
def run_report(
    key: Key,
    principal: Signed,
    db: Db,
    since: date,
    until: date,
    group_by: GroupBy = [],  # noqa: B006 - FastAPI reads the default, never mutates it
    filters: Filters = [],  # noqa: B006
) -> ReportOut:
    access = _access(db, principal, key)
    definition = DEFINITIONS[key]
    wanted = _filters(filters)
    months, read = _read(db, key, since, until)
    try:
        result = engine.run(definition, read.facts, list(group_by), wanted, access)
    except engine.ReportRefused as error:
        raise _refused(error) from error
    _audit(
        db,
        principal,
        "report.viewed",
        key,
        months[0],
        months[-1],
        group_by=list(group_by),
        filters=wanted,
    )
    return ReportOut(
        definition=_definition(definition),
        since=months[0],
        until=months[-1],
        months=months,
        currency=read.currency,
        group_by=result.group_by,
        filters=result.filters,
        coverage=[
            CoverageOut(
                month=c.month,
                source=c.source,
                lines=c.lines,
                submitted=c.submitted,
                unpriced_lines=c.unpriced_lines,
            )
            for c in read.coverage
        ],
        groups=[
            GroupOut(
                keys=[KeyOut(dimension=d, key=v[0], label=v[1]) for d, v in g.keys],
                figures=_cell(definition, g.cell),
            )
            for g in result.groups
        ],
        total=_cell(definition, result.total),
    )


@router.get(
    "/{key}/lines",
    response_model=LinesOut,
    summary="The lines behind a figure: pass the figure's keys as filters",
)
def report_lines(
    key: Key,
    principal: Signed,
    db: Db,
    since: date,
    until: date,
    filters: Filters = [],  # noqa: B006
) -> LinesOut:
    access = _access(db, principal, key)
    definition = DEFINITIONS[key]
    wanted = _filters(filters)
    months, read = _read(db, key, since, until)
    try:
        found, truncated = engine.lines(definition, read.facts, wanted, access)
    except engine.ReportRefused as error:
        raise _refused(error) from error
    _audit(db, principal, "report.lines_viewed", key, months[0], months[-1], filters=wanted)
    return LinesOut(
        definition=_definition(definition), filters=wanted, lines=found, truncated=truncated
    )
