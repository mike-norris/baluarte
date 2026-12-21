"""Evidence items for the organization's own controls.

- ``evidence_item_own_control``: an own control an evidence item supports, with the control's
  version in force when it was linked. Like ``evidence_item_control``, links are added or removed
  only while the item is a draft (the same trigger function) (M27.3, ADR-0030).

Revision ID: 0081
Revises: 0080
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0081"
down_revision: str | None = "0080"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

LINK = "evidence_item_own_control"


def upgrade() -> None:
    op.create_table(
        LINK,
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("evidence_item_id", sa.BigInteger(), nullable=False),
        sa.Column("own_control_id", sa.BigInteger(), nullable=False),
        sa.Column("own_control_version_id", sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(
            ["evidence_item_id"],
            ["evidence_item.id"],
            name=op.f(f"fk_{LINK}_evidence_item_id_evidence_item"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["own_control_id"],
            ["own_control.id"],
            name=op.f(f"fk_{LINK}_own_control_id_own_control"),
        ),
        sa.ForeignKeyConstraint(
            ["own_control_version_id"],
            ["own_control_version.id"],
            name=op.f(f"fk_{LINK}_own_control_version_id_own_control_version"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{LINK}")),
        sa.UniqueConstraint(
            "evidence_item_id",
            "own_control_id",
            name=op.f(f"uq_{LINK}_evidence_item_id_own_control_id"),
        ),
    )
    op.create_index("ix_evidence_item_own_control_control", LINK, ["own_control_id"])
    op.execute(
        f"CREATE TRIGGER {LINK}_draft_only BEFORE INSERT OR UPDATE OR DELETE ON {LINK} "
        "FOR EACH ROW EXECUTE FUNCTION baluarte_evidence_item_control_draft_only()"
    )


def downgrade() -> None:
    op.drop_table(LINK)
