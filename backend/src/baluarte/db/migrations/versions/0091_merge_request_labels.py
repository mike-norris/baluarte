"""A merge request's own labels, read with the issues it closes (M29.5, ADR-0032).

``merge_request_context.labels`` is NULL until read; existing rows fill in on the next daily
re-read.

Revision ID: 0091
Revises: 0090
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ARRAY

revision: str = "0091"
down_revision: str | None = "0090"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("merge_request_context", sa.Column("labels", ARRAY(sa.Text()), nullable=True))


def downgrade() -> None:
    op.drop_column("merge_request_context", "labels")
