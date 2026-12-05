"""Names in use (labels, assignees), for choosing one instead of typing it (roadmap M21.2).

They are GitLab's: Baluarte only knows those it has read on issues. Each list is distinct,
sorted, filtered by what was typed (any case) and short, so it can answer a picker as one types.
"""

from typing import Any

from sqlalchemy import ColumnElement, func, select
from sqlalchemy.orm import InstrumentedAttribute, Session

# Most names a picker lists at once.
MAX_NAMES = 100


def _contains(text: str) -> str:
    return "%" + text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def distinct_names(
    db: Session,
    names_column: InstrumentedAttribute[list[str]],
    *where: ColumnElement[Any],
    q: str | None = None,
    limit: int = 20,
) -> list[str]:
    """Distinct names in an array column (``labels``, ``assignees``) of rows matching ``where``."""
    names = select(func.unnest(names_column).label("name")).where(*where).subquery()
    statement = select(names.c.name).distinct()
    if q and q.strip():
        statement = statement.where(names.c.name.ilike(_contains(q.strip()), escape="\\"))
    return list(db.scalars(statement.order_by(names.c.name).limit(min(limit, MAX_NAMES))))


def distinct_values(
    db: Session,
    column: InstrumentedAttribute[str | None],
    *where: ColumnElement[Any],
    q: str | None = None,
    limit: int = 20,
) -> list[str]:
    """Distinct non-empty values of a text column (``milestone``) of rows matching ``where``."""
    statement = select(column).distinct().where(*where, column.is_not(None), column != "")
    if q and q.strip():
        statement = statement.where(column.ilike(_contains(q.strip()), escape="\\"))
    return [
        value
        for value in db.scalars(statement.order_by(column).limit(min(limit, MAX_NAMES)))
        if value is not None
    ]
