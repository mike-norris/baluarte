"""Post-merge reviews (M32.3, ADR-0035).

``post_merge_review``: a review of a change after it merged without the review its baseline
requires, with the reviewer's provider usernames when they recorded it and the SHA-256 of the
canonical review. One per change; append-only.

Revision ID: 0096
Revises: 0095
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0096"
down_revision: str | None = "0095"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

APPEND_ONLY = """
CREATE FUNCTION baluarte_post_merge_review_append_only() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'post-merge reviews cannot be changed or deleted'
        USING ERRCODE = 'restrict_violation';
END;
$$
"""


def upgrade() -> None:
    op.create_table(
        "post_merge_review",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "instance_id", sa.BigInteger(), sa.ForeignKey("gitlab_instance.id"), nullable=False
        ),
        sa.Column(
            "project_id", sa.BigInteger(), sa.ForeignKey("gitlab_project.id"), nullable=False
        ),
        sa.Column(
            "change_record_id",
            sa.BigInteger(),
            sa.ForeignKey("change_record.id"),
            nullable=False,
        ),
        sa.Column("reviewer", sa.Text(), nullable=False),
        sa.Column("reviewer_user_id", sa.BigInteger(), nullable=False),
        sa.Column("reviewer_usernames", JSONB(), nullable=False),
        sa.Column("note", sa.Text(), nullable=False),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("digest", sa.Text(), nullable=False),
        sa.UniqueConstraint("change_record_id", name=op.f("uq_post_merge_review_change_record_id")),
        sa.CheckConstraint(
            "length(note) BETWEEN 1 AND 2000", name=op.f("ck_post_merge_review_note_length")
        ),
        sa.CheckConstraint(
            "digest ~ '^[0-9a-f]{64}$'", name=op.f("ck_post_merge_review_digest_sha256")
        ),
    )
    op.create_index(
        "ix_post_merge_review_project", "post_merge_review", ["project_id", "reviewed_at"]
    )
    op.execute(APPEND_ONLY)
    op.execute(
        "CREATE TRIGGER post_merge_review_append_only BEFORE UPDATE OR DELETE ON "
        "post_merge_review FOR EACH ROW EXECUTE FUNCTION baluarte_post_merge_review_append_only()"
    )


def downgrade() -> None:
    op.drop_table("post_merge_review")
    op.execute("DROP FUNCTION baluarte_post_merge_review_append_only()")
