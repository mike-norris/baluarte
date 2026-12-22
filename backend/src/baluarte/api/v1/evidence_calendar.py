"""The evidence calendar (M28.4, ADR-0031, docs/CONTROL_REVIEWS.md#evidence-calendar): what is
due when, as a list and as CSV."""

import csv
import io
from datetime import date, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from baluarte.auth.dependencies import Principal, database, require
from baluarte.auth.roles import Permission
from baluarte.controls import calendar
from baluarte.controls.calendar import Kind
from baluarte.evidence.export import cell
from baluarte.policy.deadlines import today

router = APIRouter(tags=["control reviews"])

Days = Annotated[int, Query(ge=1, le=calendar.MAX_DAYS)]
CSV_COLUMNS = ("Date", "Overdue", "Kind", "Item", "Detail", "Link")
KIND_LABELS: dict[Kind, str] = {
    "review": "Control review",
    "evidence": "Evidence freshness",
    "met_outside": "Met outside Baluarte",
    "out_of_scope": "Out of scope",
    "exception": "Exception ends",
}


class EntryOut(BaseModel):
    kind: Kind
    on: date
    title: str
    detail: str
    path: str
    overdue: bool


class CalendarOut(BaseModel):
    today: date
    until: date
    entries: list[EntryOut]


def _entries(principal: Principal, db: Session, days: int) -> tuple[date, list[calendar.Entry]]:
    day = today(db)
    seen = calendar.Visible(
        evidence=Permission.EVIDENCE_READ in principal.permissions,
        evidence_reviewer=Permission.EVIDENCE_REVIEW in principal.permissions,
        user_id=principal.user_id,
        compliance=Permission.COMPLIANCE_READ in principal.permissions,
    )
    return day, calendar.entries(db, day, days, seen)


@router.get(
    "/evidence-calendar",
    summary="The evidence calendar",
    description="Control reviews, evidence whose freshness ends, controls met outside Baluarte "
    "or out of scope that reach their review date, and exceptions ending, within `days` (default "
    "90) and anything overdue, by date. Evidence needs `evidence:read`; operating profile "
    "exceptions need `compliance:read`.",
)
def evidence_calendar(
    principal: Annotated[Principal, Depends(require(Permission.FINDINGS_READ))],
    db: Annotated[Session, Depends(database)],
    days: Days = calendar.DEFAULT_DAYS,
) -> CalendarOut:
    day, found = _entries(principal, db, days)
    return CalendarOut(
        today=day,
        until=day + timedelta(days=days),
        entries=[EntryOut(**entry.__dict__) for entry in found],
    )


@router.get(
    "/evidence-calendar.csv",
    summary="Export the evidence calendar as CSV",
    description="The same entries as the evidence calendar, one row each.",
    responses={200: {"content": {"text/csv": {}}}},
)
def evidence_calendar_csv(
    principal: Annotated[Principal, Depends(require(Permission.FINDINGS_READ))],
    db: Annotated[Session, Depends(database)],
    days: Days = calendar.DEFAULT_DAYS,
) -> Response:
    _, found = _entries(principal, db, days)
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(CSV_COLUMNS)
    for entry in found:
        writer.writerow(
            cell(value)
            for value in (
                entry.on.isoformat(),
                "yes" if entry.overdue else "",
                KIND_LABELS[entry.kind],
                entry.title,
                entry.detail,
                entry.path,
            )
        )
    return Response(
        content=out.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="evidence-calendar.csv"',
            "Cache-Control": "no-store",
        },
    )
