"""The ``control_reviews`` notification (M28.3, docs/CONTROL_REVIEWS.md).

Revision ID: 0087
Revises: 0086
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0087"
down_revision: str | None = "0086"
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
    "timesheets_missing",
)
EVENTS = (*EVENTS_BEFORE, "control_reviews")


def _events(values: Sequence[str]) -> None:
    allowed = ", ".join(f"'{value}'" for value in values)
    op.drop_constraint(op.f("ck_notification_event_type_allowed"), "notification", type_="check")
    op.create_check_constraint(
        op.f("ck_notification_event_type_allowed"), "notification", f"event_type IN ({allowed})"
    )


def upgrade() -> None:
    _events(EVENTS)


def downgrade() -> None:
    op.execute("DELETE FROM notification WHERE event_type = 'control_reviews'")
    _events(EVENTS_BEFORE)
