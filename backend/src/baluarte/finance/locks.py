"""Closed months lock what takes effect inside them (roadmap M17.4).

Months close in order, so every day up to the last day of the latest month in force is closed.
No rate, exchange rate, classification or phase may take effect on such a day: it would change a
closed month's figures. Changes take effect from the first open day instead, and anything that
still alters a closed month (a late approval, a correction, an ended rate) is posted as an
adjustment when the next month closes.
"""

from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from baluarte.db.models import PeriodClose
from baluarte.people import PeopleRefused


def month_end(month: date) -> date:
    return (month.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)


def closed_through(db: Session) -> date | None:
    """The last closed day: the end of the latest month with a close in force, or None."""
    latest = db.scalar(select(func.max(PeriodClose.month)).where(PeriodClose.reopened_at.is_(None)))
    return month_end(latest) if latest is not None else None


def any_closed(db: Session) -> bool:
    return (
        db.scalar(select(PeriodClose.id).where(PeriodClose.reopened_at.is_(None)).limit(1))
        is not None
    )


def check_open(db: Session, day: date, what: str) -> None:
    """Refuse ``what`` taking effect on ``day`` when that day is in a closed month."""
    through = closed_through(db)
    if through is not None and day <= through:
        raise PeopleRefused(
            "closed_period",
            f"{what} cannot take effect on {day}: months up to {through} are closed. "
            f"Use {through + timedelta(days=1)} or later.",
        )
