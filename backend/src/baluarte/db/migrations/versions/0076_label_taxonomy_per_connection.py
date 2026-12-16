"""Label taxonomy versions per connection.

Migration 0030 made a taxonomy's version, and its one proposed version, unique per workspace,
when a workspace held a single connection. A workspace can now hold a GitLab and a GitHub
connection, each with its own taxonomy numbered from 1, so both become unique per connection
within the workspace. Downgrading fails while two connections of a workspace share a version.

Revision ID: 0076
Revises: 0075
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0076"
down_revision: str | None = "0075"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _constraints(columns: list[str]) -> None:
    op.drop_constraint("uq_label_taxonomy_version", "label_taxonomy", type_="unique")
    op.create_unique_constraint(
        "uq_label_taxonomy_version", "label_taxonomy", [*columns, "version"]
    )
    op.drop_index("uq_label_taxonomy_proposed", table_name="label_taxonomy")
    op.create_index(
        "uq_label_taxonomy_proposed",
        "label_taxonomy",
        columns,
        unique=True,
        postgresql_where=sa.text("state = 'proposed'"),
    )


def upgrade() -> None:
    _constraints(["workspace_id", "instance_id"])


def downgrade() -> None:
    _constraints(["workspace_id"])
