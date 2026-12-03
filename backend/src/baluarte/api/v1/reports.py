"""Reports (roadmap M19.2, docs/REPORTING.md#report-engine-m192).

Each report returns its definition (dimensions, measures with formulas, sources, limitations)
and its coverage with every result, and every figure drills down to the lines it sums
(``/lines`` with the figure's keys as filters). Reports read deployment-wide data, from the
default workspace:

- ``hours``: ``time:read``. By person needs ``time:read_people`` and names only the people the
  reader approves (administrators and finance: everyone).
- ``cost`` and ``capitalization``: ``costs:read`` (finance: amounts, people and lines) or
  ``portfolio:costs`` (aggregates, with too-small groups withheld, and drill-downs without people
  or amounts).
- ``budgets``: department, cost center and initiative budgets beside their actual, with the cost
  report's access; setting department and cost center budgets needs ``budgets:manage``.

Every report exports (``/export``) as a zip of CSV or of an .xlsx workbook, with its definition,
a manifest and SHA-256 digests, holding what the reader may see.

The engineering and security dashboards (``/dashboards/delivery`` and ``/dashboards/security``)
need ``findings:read``; they group by project, team or initiative, never by person, and every
figure lists the items behind it (``/dashboards/{name}/items``). Team and initiative grouping
read the deployment's people and plans, so only the default workspace has them.

Every view and export is audited (``report.viewed``, ``report.lines_viewed``,
``report.exported``) with what was asked for.
"""

from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from baluarte import audit, people
from baluarte.auth.dependencies import (
    Principal,
    current_principal,
    database,
    require_deployment,
)
from baluarte.auth.roles import Permission, Role
from baluarte.planning import money
from baluarte.planning.items import PlanRefused
from baluarte.policy.changes import Actor
from baluarte.reports import budgets, dashboards, engine, facts
from baluarte.reports import export as report_export
from baluarte.reports.definitions import DEFINITIONS, Definition
from baluarte.settings import ConfigurationError
from baluarte.timetracking.settings import per_person_enabled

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


class PresetOut(BaseModel):
    key: str
    title: str
    group_by: list[str]


class DefinitionOut(BaseModel):
    key: str
    title: str
    description: str
    dimensions: list[DimensionOut]
    measures: list[MeasureOut]
    sources: list[str]
    limitations: list[str]
    presets: list[PresetOut]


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
        presets=[PresetOut(key=p.key, title=p.title, group_by=list(p.group_by)) for p in d.presets],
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
        try:
            per_person = per_person_enabled()
        except ConfigurationError:
            per_person = False
        if not per_person:
            return engine.Access(finance=False, people=False)
        everyone = finance or Role.ADMIN in principal.roles
        if everyone:
            return engine.Access(finance=False, people=True)
        if Permission.TIME_READ_PEOPLE in granted:
            scope = frozenset(people.approves(db, principal.user_id))
            return engine.Access(finance=False, people=True, person_scope=scope)
        return engine.Access(finance=False, people=False)
    if key in ("cost", "capitalization"):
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
    read: dict[str, Callable[[Session, Sequence[date]], facts.Read]] = {
        "hours": facts.hours,
        "cost": facts.cost,
        "capitalization": facts.capitalization,
    }
    return months, read[key](db, months)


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


class BudgetLineOut(BaseModel):
    kind: str
    target_id: int
    label: str
    budget_id: int
    version: int
    start_month: date
    end_month: date
    period: str
    reason: str | None
    budget_hours: Decimal | None
    budget_amount: Decimal | None
    currency: str | None
    hours: Decimal
    # Null when withheld.
    actual: Decimal | None
    provisional: Decimal | None
    remaining_hours: Decimal | None
    remaining_amount: Decimal | None
    people: int
    withheld: bool


class BudgetsOut(BaseModel):
    since: date
    until: date
    lines: list[BudgetLineOut]


class BudgetIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    org_unit_id: int = Field(gt=0)
    start_month: date
    end_month: date
    hours: Decimal | None = Field(None, ge=0, max_digits=12, decimal_places=2)
    amount: Decimal | None = Field(None, ge=0, max_digits=18, decimal_places=4)
    reason: str | None = Field(None, max_length=budgets.MAX_REASON)


def _budget_line(line: budgets.Line) -> BudgetLineOut:
    b = line.budget
    hidden = line.withheld
    return BudgetLineOut(
        kind=line.kind,
        target_id=line.target_id,
        label=line.label,
        budget_id=b.id,
        version=b.version,
        start_month=b.start_month,
        end_month=b.end_month,
        period=line.period,
        reason=b.reason,
        budget_hours=b.hours,
        budget_amount=b.amount,
        currency=b.currency,
        hours=line.hours,
        actual=None if hidden else line.actual,
        provisional=None if hidden else line.provisional,
        remaining_hours=b.hours - line.hours if b.hours is not None else None,
        remaining_amount=b.amount - line.spent if b.amount is not None and not hidden else None,
        people=line.people,
        withheld=hidden,
    )


@router.get(
    "/budgets",
    response_model=BudgetsOut,
    summary="Department, cost center and initiative budgets beside their actual",
)
def budget_report(principal: Signed, db: Db, since: date, until: date) -> BudgetsOut:
    access = _access(db, principal, "cost")
    try:
        found = budgets.versus_actual(db, since, until, access)
    except PlanRefused as error:
        raise _refused(error) from error
    _audit(db, principal, "report.viewed", "budgets", since, until)
    return BudgetsOut(since=since, until=until, lines=[_budget_line(x) for x in found])


@router.post(
    "/budgets",
    status_code=status.HTTP_201_CREATED,
    summary="Set a department's or cost center's budget for a period (a new version of it)",
)
def set_budget(
    body: BudgetIn,
    principal: Annotated[Principal, Depends(require_deployment(Permission.BUDGETS_MANAGE))],
    db: Db,
) -> dict[str, Any]:
    try:
        row = budgets.set_budget(
            db,
            body.org_unit_id,
            body.start_month,
            body.end_month,
            Actor(user_id=principal.user_id, actor=principal.actor),
            hours=body.hours,
            amount=body.amount,
            reason=body.reason,
        )
    except budgets.UnknownUnit as error:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, "No such department or cost center"
        ) from error
    except PlanRefused as error:
        db.rollback()
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT if error.invalid else status.HTTP_409_CONFLICT,
            detail={"code": error.code, "message": error.message},
        ) from error
    db.commit()
    return {
        "id": row.id,
        "org_unit_id": row.org_unit_id,
        "start_month": row.start_month,
        "end_month": row.end_month,
        "version": row.version,
        "hours": row.hours,
        "amount": row.amount,
        "currency": row.currency,
        "reason": row.reason,
    }


class DashboardMetricOut(BaseModel):
    key: str
    label: str
    unit: str
    formula: str
    # Null when unavailable, or when nothing was there to measure.
    value: float | None
    detail: dict[str, float]
    available: bool
    reason: str | None


class DashboardGroupOut(BaseModel):
    key: str
    label: str
    metrics: list[DashboardMetricOut]
    weeks: list[dict[str, Any]]


class DashboardOut(BaseModel):
    name: str
    since: date
    until: date
    weeks: list[date]
    group_by: str | None
    total: DashboardGroupOut
    groups: list[DashboardGroupOut]
    notes: list[str]
    extra: dict[str, Any]


class DashboardItemsOut(BaseModel):
    items: list[dict[str, Any]]
    truncated: bool


DashboardName = Literal["delivery", "security"]
DashboardGrouping = Literal["project", "team", "initiative"]


def _dashboard(
    db: Session,
    principal: Principal,
    name: str,
    since: date,
    until: date,
    group_by: str | None,
) -> dashboards.Dashboard:
    if Permission.FINDINGS_READ not in principal.permissions:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Dashboards need findings:read")
    if group_by in ("team", "initiative") and not principal.in_default_workspace:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Teams and initiatives belong to the default workspace",
        )
    build = dashboards.delivery if name == "delivery" else dashboards.security
    try:
        return build(db, since, until, group_by)
    except engine.ReportRefused as error:
        raise _refused(error) from error


def _group_out(group: dashboards.Group) -> DashboardGroupOut:
    return DashboardGroupOut(
        key=group.key,
        label=group.label,
        metrics=[
            DashboardMetricOut(
                key=m.key,
                label=m.label,
                unit=m.unit,
                formula=m.formula,
                value=m.value,
                detail=m.detail,
                available=m.available,
                reason=m.reason,
            )
            for m in group.metrics
        ],
        weeks=group.weeks,
    )


class DashboardDefinitionOut(BaseModel):
    name: str
    metrics: list[dict[str, str]]


@router.get(
    "/dashboards",
    response_model=list[DashboardDefinitionOut],
    summary="The dashboards' figures and how each is calculated",
)
def dashboard_definitions(principal: Signed) -> list[DashboardDefinitionOut]:
    if Permission.FINDINGS_READ not in principal.permissions:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Dashboards need findings:read")
    return [
        DashboardDefinitionOut(
            name=name,
            metrics=[
                {"key": m.key, "label": m.label, "unit": m.unit, "formula": m.formula}
                for m in specs
            ],
        )
        for name, specs in (("delivery", dashboards.DELIVERY), ("security", dashboards.SECURITY))
    ]


@router.get(
    "/dashboards/{name}",
    response_model=DashboardOut,
    summary="The delivery (DORA) or security and compliance dashboard over whole weeks",
)
def read_dashboard(
    name: DashboardName,
    principal: Signed,
    db: Db,
    since: date,
    until: date,
    group_by: DashboardGrouping | None = None,
) -> DashboardOut:
    found = _dashboard(db, principal, name, since, until, group_by)
    _audit(
        db,
        principal,
        "report.viewed",
        f"dashboard.{name}",
        found.window.since,
        found.window.until,
        group_by=group_by,
    )
    return DashboardOut(
        name=found.name,
        since=found.window.since,
        until=found.window.until,
        weeks=list(found.window.weeks),
        group_by=found.group_by,
        total=_group_out(found.total),
        groups=[_group_out(g) for g in found.groups],
        notes=found.notes,
        extra=found.extra,
    )


@router.get(
    "/dashboards/{name}/items",
    response_model=DashboardItemsOut,
    summary="The changes, deployments, incidents, findings or exceptions behind one figure",
)
def dashboard_items(
    name: DashboardName,
    principal: Signed,
    db: Db,
    since: date,
    until: date,
    metric: Annotated[str, Query(pattern="^[a-z_]{1,40}$")],
    group: Annotated[str, Query(pattern="^[a-z_]+(:[0-9]+)?$")] = "all",
    group_by: DashboardGrouping | None = None,
    week: date | None = None,
) -> DashboardItemsOut:
    found = _dashboard(db, principal, name, since, until, group_by)
    try:
        listed = dashboards.items(found, group, metric, week)
    except engine.ReportRefused as error:
        raise _refused(error) from error
    _audit(
        db,
        principal,
        "report.lines_viewed",
        f"dashboard.{name}",
        found.window.since,
        found.window.until,
        group_by=group_by,
        group=group,
        metric=metric,
        week=week.isoformat() if week else None,
    )
    return DashboardItemsOut(items=listed, truncated=len(listed) == dashboards.MAX_ITEMS)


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


@router.get(
    "/{key}/export",
    response_class=Response,
    summary="A report as a zip of CSV or of an .xlsx workbook, with a manifest",
    responses={200: {"content": {"application/zip": {}}}},
)
def export_report(
    key: Key,
    principal: Signed,
    db: Db,
    since: date,
    until: date,
    format: Literal["csv", "xlsx"] = "csv",
    group_by: GroupBy = [],  # noqa: B006
    filters: Filters = [],  # noqa: B006
) -> Response:
    access = _access(db, principal, key)
    definition = DEFINITIONS[key]
    wanted = _filters(filters)
    months, read = _read(db, key, since, until)
    try:
        result = engine.run(definition, read.facts, list(group_by), wanted, access)
        found, _ = engine.lines(definition, read.facts, wanted, access, limit=None)
    except engine.ReportRefused as error:
        raise _refused(error) from error
    data, filename, manifest = report_export.build(
        result,
        read,
        found,
        format,
        since=months[0],
        until=months[-1],
        requested_by=principal.actor,
        now=datetime.now(UTC),
    )
    _audit(
        db,
        principal,
        "report.exported",
        key,
        months[0],
        months[-1],
        format=format,
        group_by=list(group_by),
        filters=wanted,
        lines=len(found),
        sha256=next(f["sha256"] for f in manifest["files"] if f["name"] != "README.txt"),
    )
    return Response(
        data,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
