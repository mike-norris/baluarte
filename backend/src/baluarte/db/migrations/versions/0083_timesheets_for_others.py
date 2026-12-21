"""Timesheets decided by their own person, and approvals by someone who changed the entries.

Approvers and administrators decide their own timesheet, recorded as ``self``; an approval
notes when the decider also entered, changed or removed the person's entries
(docs/TIME_CAPTURE.md#time-for-others).

Revision ID: 0083
Revises: 0082
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0083"
down_revision: str | None = "0082"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

STATES = "state IN ('approved', 'rejected', 'superseded')"


def _fields(roles: str) -> str:
    return (
        f"({STATES}) = (decided_at IS NOT NULL)"
        f" AND (decided_as IS NULL OR decided_as IN ({roles}))"
        " AND (state <> 'rejected' OR decision_reason IS NOT NULL)"
    )


def _replace(roles: str) -> None:
    op.drop_constraint(op.f("ck_timesheet_decision_fields"), "timesheet", type_="check")
    op.create_check_constraint(op.f("ck_timesheet_decision_fields"), "timesheet", _fields(roles))


def upgrade() -> None:
    _replace("'primary', 'backup', 'administrator', 'self'")
    op.add_column(
        "timesheet_decision",
        sa.Column("changed_by_decider", sa.Boolean(), server_default=sa.false(), nullable=False),
    )


def downgrade() -> None:
    op.drop_column("timesheet_decision", "changed_by_decider")
    _replace("'primary', 'backup', 'administrator'")
