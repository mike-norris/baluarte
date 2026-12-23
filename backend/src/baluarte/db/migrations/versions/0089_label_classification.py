"""Classification from labels: merge request context and the map version on closed lines
(M29.2, ADR-0032).

Revision ID: 0089
Revises: 0088
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ARRAY

revision: str = "0089"
down_revision: str | None = "0088"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "merge_request_context",
        sa.Column(
            "project_id", sa.BigInteger(), sa.ForeignKey("gitlab_project.id"), primary_key=True
        ),
        sa.Column("merge_request_iid", sa.BigInteger(), primary_key=True),
        sa.Column(
            "instance_id", sa.BigInteger(), sa.ForeignKey("gitlab_instance.id"), nullable=False
        ),
        sa.Column(
            "closes_issue_iids",
            ARRAY(sa.BigInteger()),
            server_default=sa.text("'{}'::bigint[]"),
            nullable=False,
        ),
        sa.Column(
            "observation_id", sa.BigInteger(), sa.ForeignKey("observation.id"), nullable=False
        ),
        sa.Column(
            "read_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index("ix_merge_request_context_instance", "merge_request_context", ["instance_id"])
    # Closed lines are never changed (trigger); a new nullable column leaves them as they are.
    op.add_column(
        "period_cost_line",
        sa.Column("label_map_version_id", sa.BigInteger(), sa.ForeignKey("label_map_version.id")),
    )


def downgrade() -> None:
    op.drop_column("period_cost_line", "label_map_version_id")
    op.drop_index("ix_merge_request_context_instance", table_name="merge_request_context")
    op.drop_table("merge_request_context")
