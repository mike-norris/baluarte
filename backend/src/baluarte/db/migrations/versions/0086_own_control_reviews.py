"""Control reviews.

- ``own_control_review``: the accountable person's review of an own control for one period of its
  schedule, with the version in force, whether it works and a note. Append-only.
- ``own_control_review_evidence``: the evidence items a review cites; never changed (M28.2,
  ADR-0031).

Revision ID: 0086
Revises: 0085
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0086"
down_revision: str | None = "0085"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

APPEND_ONLY = """
CREATE FUNCTION baluarte_own_control_review_append_only() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'control reviews cannot be changed or deleted'
        USING ERRCODE = 'restrict_violation';
END;
$$
"""


def upgrade() -> None:
    op.create_table(
        "own_control_review",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("control_id", sa.BigInteger(), sa.ForeignKey("own_control.id"), nullable=False),
        sa.Column(
            "own_control_version_id",
            sa.BigInteger(),
            sa.ForeignKey("own_control_version.id"),
            nullable=False,
        ),
        sa.Column("period_start", sa.Date(), nullable=False),
        sa.Column("period_end", sa.Date(), nullable=False),
        sa.Column("outcome", sa.Text(), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("reviewed_by", sa.Text(), nullable=False),
        sa.Column("reviewed_by_user_id", sa.BigInteger(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "outcome IN ('works', 'does_not_work')",
            name=op.f("ck_own_control_review_outcome_allowed"),
        ),
        sa.CheckConstraint(
            "period_start <= period_end", name=op.f("ck_own_control_review_period_order")
        ),
        sa.CheckConstraint(
            "note IS NULL OR length(note) BETWEEN 1 AND 2000",
            name=op.f("ck_own_control_review_note_length"),
        ),
        sa.CheckConstraint(
            "outcome = 'works' OR note IS NOT NULL",
            name=op.f("ck_own_control_review_problem_has_note"),
        ),
    )
    op.create_index(
        "ix_own_control_review_control", "own_control_review", ["control_id", "period_start"]
    )
    op.create_table(
        "own_control_review_evidence",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "review_id", sa.BigInteger(), sa.ForeignKey("own_control_review.id"), nullable=False
        ),
        sa.Column(
            "evidence_item_id", sa.BigInteger(), sa.ForeignKey("evidence_item.id"), nullable=False
        ),
        sa.UniqueConstraint("review_id", "evidence_item_id"),
    )
    op.create_index(
        "ix_own_control_review_evidence_evidence_item_id",
        "own_control_review_evidence",
        ["evidence_item_id"],
    )
    op.execute(APPEND_ONLY)
    for table in ("own_control_review", "own_control_review_evidence"):
        op.execute(
            f"CREATE TRIGGER {table}_append_only BEFORE UPDATE OR DELETE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION baluarte_own_control_review_append_only()"
        )


def downgrade() -> None:
    op.drop_table("own_control_review_evidence")
    op.drop_table("own_control_review")
    op.execute("DROP FUNCTION baluarte_own_control_review_append_only()")
