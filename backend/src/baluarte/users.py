"""Lookups on Baluarte's user accounts shared by the API views."""

from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from baluarte.db.models import AppUser


def display_names(db: Session, user_ids: Iterable[int | None]) -> dict[int, str | None]:
    """Each named user's display name by ID; None IDs are skipped and none means no query."""
    wanted = {user_id for user_id in user_ids if user_id is not None}
    if not wanted:
        return {}
    return dict(
        db.execute(select(AppUser.id, AppUser.display_name).where(AppUser.id.in_(wanted))).all()
    )
