"""Settings → Check-in (M30.3, ADR-0033): the level, what the next check-in sends, an example of
each level, the registry's token and the last attempt."""

from datetime import datetime
from typing import Annotated, Any, Literal, cast

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from baluarte import checkin
from baluarte.auth.dependencies import Principal, database, require_deployment
from baluarte.auth.roles import Permission
from baluarte.sandbox import sandbox_mode
from baluarte.settings import development_mode

router = APIRouter(prefix="/settings/check-in", tags=["settings"])

Admin = Annotated[Principal, Depends(require_deployment(Permission.SETTINGS_MANAGE))]
Database = Annotated[Session, Depends(database)]
NotSent = Literal["sandbox", "development_mode"]


class CheckInInfo(BaseModel):
    level: checkin.Level
    level_changed_at: datetime | None
    level_changed_by: str | None
    # Why this deployment never checks in; None when it does.
    not_sent: NotSent | None
    registry_url: str
    next_body: dict[str, Any]
    examples: dict[checkin.Level, dict[str, Any]]
    token: str | None
    registered_at: datetime | None
    last_attempt_at: datetime | None
    last_outcome: str | None
    last_error: str | None
    last_success_at: datetime | None


class CheckInUpdate(BaseModel):
    level: checkin.Level


def _not_sent() -> NotSent | None:
    if sandbox_mode():
        return "sandbox"
    if development_mode():
        return "development_mode"
    return None


def _info(db: Session) -> CheckInInfo:
    row = checkin.state(db)
    level = cast(checkin.Level, row.level)
    return CheckInInfo(
        level=level,
        level_changed_at=row.level_changed_at,
        level_changed_by=row.level_changed_by,
        not_sent=_not_sent(),
        registry_url=checkin.REGISTRY_URL,
        next_body=checkin.body(db, level, row.token),
        examples={each: checkin.example(each) for each in checkin.LEVELS},
        token=row.token,
        registered_at=row.registered_at,
        last_attempt_at=row.last_attempt_at,
        last_outcome=row.last_outcome,
        last_error=row.last_error,
        last_success_at=row.last_success_at,
    )


@router.get("", response_model=CheckInInfo, summary="The instance check-in")
def read_check_in(_: Admin, db: Database) -> CheckInInfo:
    return _info(db)


@router.put(
    "",
    response_model=CheckInInfo,
    summary="Choose the check-in level",
    description="Limited or Extended; the community edition has no Off. Audited as "
    "`checkin.level_changed`. Requires the `X-CSRF-Token` header.",
)
def write_check_in(body: CheckInUpdate, principal: Admin, db: Database) -> CheckInInfo:
    try:
        checkin.set_level(db, body.level, principal.actor)
    except checkin.LevelInvalid as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Unknown level") from exc
    db.commit()
    return _info(db)
