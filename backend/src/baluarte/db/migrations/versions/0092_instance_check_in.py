"""The instance check-in (M30.2, ADR-0033): one row with the level, the registry's token and the
last attempt. It starts at the Limited level.

Revision ID: 0092
Revises: 0091
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0092"
down_revision: str | None = "0091"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UUID = "^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"


def upgrade() -> None:
    when = sa.DateTime(timezone=True)
    op.create_table(
        "instance_check_in",
        sa.Column("id", sa.Integer(), primary_key=True, server_default=sa.text("1")),
        sa.Column("level", sa.Text(), nullable=False, server_default="limited"),
        sa.Column("level_changed_at", when, nullable=True),
        sa.Column("level_changed_by", sa.Text(), nullable=True),
        sa.Column("token", sa.Text(), nullable=True),
        sa.Column("registered_at", when, nullable=True),
        sa.Column("last_attempt_at", when, nullable=True),
        sa.Column("last_outcome", sa.Text(), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("last_success_at", when, nullable=True),
        sa.Column("last_body", JSONB(), nullable=True),
        sa.CheckConstraint("id = 1", name=op.f("ck_instance_check_in_single_row")),
        sa.CheckConstraint(
            "level IN ('limited', 'extended')", name=op.f("ck_instance_check_in_level_allowed")
        ),
        sa.CheckConstraint(
            "last_outcome IS NULL OR last_outcome IN "
            "('registered', 'checked_in', 'reactivated', 'failed')",
            name=op.f("ck_instance_check_in_last_outcome_allowed"),
        ),
        sa.CheckConstraint(
            f"token IS NULL OR token ~ '{UUID}'", name=op.f("ck_instance_check_in_token_uuid")
        ),
    )
    op.execute("INSERT INTO instance_check_in (id) VALUES (1)")


def downgrade() -> None:
    op.drop_table("instance_check_in")
