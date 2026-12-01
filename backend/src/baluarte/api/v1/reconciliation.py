"""Reconciliation and finance exports (roadmap M17.5,
docs/LABOR_COST.md#reconciliation-and-exports-m175).

A month's cost by person and by project and epic, over the same lines, so both add up to the
same total (``costs:read``), and the same as a zip of CSV and JSON Lines with a manifest
(``costs:export``, audited as ``costs.exported``). Deployment-wide, so only from the default
workspace.
"""

import hashlib
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from baluarte import audit
from baluarte.api.v1.people import _refused
from baluarte.auth.dependencies import Principal, database, require_deployment
from baluarte.auth.roles import Permission
from baluarte.finance import export, periods, reconcile
from baluarte.people import PeopleRefused

router = APIRouter(prefix="/finance", tags=["finance"])

Reader = Annotated[Principal, Depends(require_deployment(Permission.COSTS_READ))]
Exporter = Annotated[Principal, Depends(require_deployment(Permission.COSTS_EXPORT))]
Db = Annotated[Session, Depends(database)]
MonthQuery = Annotated[str, Query(pattern=r"^\d{4}-\d{2}$")]


class SumsOut(BaseModel):
    lines: int
    hours: Decimal
    amount: Decimal
    capex: Decimal
    opex: Decimal
    provisional: Decimal
    unpriced_hours: Decimal


class GroupOut(BaseModel):
    key: str
    label: str
    totals: SumsOut
    line_keys: list[str]


class ReconciliationOut(BaseModel):
    month: str
    # closed: the month's frozen lines; calculated: worked out from today's records.
    source: str
    close_id: int | None
    reporting_currency: str | None
    totals: SumsOut
    by_person: list[GroupOut]
    by_work: list[GroupOut]
    # By person less by work; zero, since both sum the same lines.
    difference: dict[str, Decimal]
    lines: list[dict[str, Any]]
    adjustments: list[dict[str, Any]]
    # Timesheet periods not approved, left out of the figures.
    outstanding: list[dict[str, Any]]
    # Periods with time missing (M16.5).
    missing: list[dict[str, Any]]
    # Timesheets overlapping the month waiting for approval.
    pending_approvals: int


def _month(value: str) -> date:
    try:
        return periods.month_of(value)
    except PeopleRefused as error:
        raise _refused(error) from error


def _group(g: reconcile.Group) -> GroupOut:
    return GroupOut(
        key=g.key, label=g.label, totals=SumsOut(**g.sums.json()), line_keys=g.line_keys
    )


@router.get(
    "/reconciliation",
    response_model=ReconciliationOut,
    summary="A month's cost by person and by project and epic",
)
def get_reconciliation(principal: Reader, db: Db, month: MonthQuery) -> ReconciliationOut:
    first = _month(month)
    rec = reconcile.reconcile(db, first, datetime.now(UTC).date())
    audit.record(
        db,
        actor=f"user:{principal.user_id}",
        action="costs.viewed",
        resource_type="costs",
        details={"month": month, "view": "reconciliation"},
    )
    db.commit()
    return ReconciliationOut(
        month=month,
        source=rec.source,
        close_id=rec.close_id,
        reporting_currency=rec.reporting_currency,
        totals=SumsOut(**rec.total.json()),
        by_person=[_group(g) for g in rec.by_person],
        by_work=[_group(g) for g in rec.by_work],
        difference=rec.difference,
        lines=rec.lines,
        adjustments=rec.adjustments,
        outstanding=rec.outstanding,
        missing=rec.missing,
        pending_approvals=reconcile.submitted(db, first),
    )


@router.get(
    "/exports",
    response_class=Response,
    summary="Download a month's cost lines and reconciliation",
    responses={200: {"content": {"application/zip": {}}}},
)
def get_export(principal: Exporter, db: Db, month: MonthQuery) -> Response:
    first = _month(month)
    now = datetime.now(UTC)
    rec = reconcile.reconcile(db, first, now.date())
    data, filename, manifest = export.build(db, rec, f"user:{principal.user_id}", now)
    audit.record(
        db,
        actor=f"user:{principal.user_id}",
        action="costs.exported",
        resource_type="costs",
        details={
            "month": month,
            "source": rec.source,
            "export_id": manifest["export_id"],
            "lines": manifest["counts"]["lines"],
            "sha256": hashlib.sha256(data).hexdigest(),
        },
    )
    db.commit()
    return Response(
        content=data,
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )
