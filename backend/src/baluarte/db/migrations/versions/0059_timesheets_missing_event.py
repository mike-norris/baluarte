"""The ``timesheets_missing`` notification (roadmap M16.5, docs/TIME_CAPTURE.md).

Revision ID: 0059
Revises: 0058
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0059"
down_revision: str | None = "0058"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

EVENTS_BEFORE = (
    "new_findings",
    "collection_unhealthy",
    "collection_recovered",
    "review_waiting",
    "weekly_digest",
    "findings_overdue",
    "exceptions_expiring",
)
EVENTS = (*EVENTS_BEFORE, "timesheets_missing")


def _events(values: Sequence[str]) -> None:
    allowed = ", ".join(f"'{value}'" for value in values)
    op.drop_constraint(op.f("ck_notification_event_type_allowed"), "notification", type_="check")
    op.create_check_constraint(
        op.f("ck_notification_event_type_allowed"), "notification", f"event_type IN ({allowed})"
    )


def upgrade() -> None:
    _events(EVENTS)


def downgrade() -> None:
    op.execute("DELETE FROM notification WHERE event_type = 'timesheets_missing'")
    _events(EVENTS_BEFORE)
