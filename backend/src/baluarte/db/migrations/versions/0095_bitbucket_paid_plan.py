"""A Bitbucket connection's paid-plan acknowledgement (ADR-0034).

Bitbucket does not report a workspace's plan. Merge checks (required approvals and builds) block
a merge only on a paid plan, so Baluarte assumes Free until an administrator acknowledges the
workspace is on a paid plan.

Revision ID: 0095
Revises: 0094
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0095"
down_revision: str | None = "0094"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "gitlab_instance",
        sa.Column("paid_plan", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )


def downgrade() -> None:
    op.drop_column("gitlab_instance", "paid_plan")
