"""Acknowledged messages of the attention strip (docs/UX_REVIEW.md, ADR-0029).

The strip itself is built in the browser from what each area already reports; only what a
person has put aside is stored, for themselves, so it stays hidden on every device.
"""

from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Path
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from baluarte.auth.dependencies import Principal, current_principal, database
from baluarte.db.models import AttentionAcknowledgement

router = APIRouter(prefix="/attention", tags=["attention"])

HIDDEN_FOR = timedelta(days=2)
KEY = r"^[a-z][a-z0-9_]{0,63}$"


class Acknowledgement(BaseModel):
    key: str
    # How serious the message was when acknowledged; a higher level shows it again.
    level: int
    until: datetime


class Acknowledgements(BaseModel):
    items: list[Acknowledgement]


class AcknowledgeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    level: int = Field(ge=0)


def _out(row: AttentionAcknowledgement) -> Acknowledgement:
    return Acknowledgement(key=row.key, level=row.level, until=row.until)


@router.get(
    "/acknowledgements",
    response_model=Acknowledgements,
    summary="Messages the caller has put aside",
    description="Only acknowledgements that have not yet run out.",
)
def list_acknowledgements(
    principal: Annotated[Principal, Depends(current_principal)],
    db: Annotated[Session, Depends(database)],
) -> Acknowledgements:
    rows = db.scalars(
        select(AttentionAcknowledgement)
        .where(
            AttentionAcknowledgement.user_id == principal.user_id,
            AttentionAcknowledgement.until > datetime.now(UTC),
        )
        .order_by(AttentionAcknowledgement.key)
    )
    return Acknowledgements(items=[_out(row) for row in rows])


@router.put(
    "/acknowledgements/{key}",
    response_model=Acknowledgement,
    summary="Put a message aside for two days",
    description="Requires the `X-CSRF-Token` header. Acknowledging again restarts the two days. "
    "The message shows again sooner if its level rises above `level`.",
)
def acknowledge(
    key: Annotated[str, Path(pattern=KEY)],
    body: AcknowledgeIn,
    principal: Annotated[Principal, Depends(current_principal)],
    db: Annotated[Session, Depends(database)],
) -> Acknowledgement:
    now = datetime.now(UTC)
    values = {"level": body.level, "until": now + HIDDEN_FOR, "acknowledged_at": now}
    db.execute(
        insert(AttentionAcknowledgement)
        .values(user_id=principal.user_id, key=key, **values)
        .on_conflict_do_update(index_elements=["user_id", "key"], set_=values)
    )
    db.commit()
    row = db.get_one(AttentionAcknowledgement, (principal.user_id, key))
    return _out(row)


@router.delete(
    "/acknowledgements/{key}",
    status_code=204,
    summary="Show a put-aside message again",
    description="Requires the `X-CSRF-Token` header.",
)
def unacknowledge(
    key: Annotated[str, Path(pattern=KEY)],
    principal: Annotated[Principal, Depends(current_principal)],
    db: Annotated[Session, Depends(database)],
) -> None:
    db.execute(
        delete(AttentionAcknowledgement).where(
            AttentionAcknowledgement.user_id == principal.user_id,
            AttentionAcknowledgement.key == key,
        )
    )
    db.commit()
