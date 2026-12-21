"""Evidence snapshots and page captures.

- ``evidence_capture``: how Baluarte made a file evidence item's file, a snapshot of a project's
  settings as last read or one frame of a page a person shared, with the address they confirmed.
  Written while the item is a draft, never changed, removed only with a draft (M27.5, ADR-0030).

Revision ID: 0084
Revises: 0083
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0084"
down_revision: str | None = "0083"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "evidence_capture"

DRAFT_ONLY = """
CREATE FUNCTION baluarte_evidence_capture_draft_only() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    item_state text;
BEGIN
    IF TG_OP = 'UPDATE' THEN
        RAISE EXCEPTION 'an evidence capture cannot change'
            USING ERRCODE = 'restrict_violation';
    END IF;
    SELECT state INTO item_state FROM evidence_item
     WHERE id = CASE WHEN TG_OP = 'DELETE' THEN OLD.evidence_item_id ELSE NEW.evidence_item_id END;
    -- A deleted draft takes its capture with it (ON DELETE CASCADE): no row is left to check.
    IF item_state IS NULL OR item_state = 'draft' THEN
        RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;
    END IF;
    RAISE EXCEPTION 'a capture is added or removed only while its evidence item is a draft'
        USING ERRCODE = 'restrict_violation';
END;
$$
"""


def upgrade() -> None:
    op.create_table(
        TABLE,
        sa.Column("evidence_item_id", sa.BigInteger(), nullable=False),
        sa.Column("method", sa.Text(), nullable=False),
        sa.Column("subject", sa.Text(), nullable=False),
        sa.Column("project_id", sa.BigInteger(), nullable=True),
        sa.Column("page_url", sa.Text(), nullable=True),
        sa.Column(
            "sources",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "captured_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "method IN ('snapshot', 'page')", name=op.f(f"ck_{TABLE}_method_allowed")
        ),
        sa.CheckConstraint(
            "(method = 'page') = (page_url IS NOT NULL)", name=op.f(f"ck_{TABLE}_page_has_url")
        ),
        sa.CheckConstraint(
            "(method = 'snapshot') = (project_id IS NOT NULL)",
            name=op.f(f"ck_{TABLE}_snapshot_has_project"),
        ),
        sa.CheckConstraint(
            "page_url IS NULL OR (length(page_url) <= 2000 AND page_url ~ '^https?://')",
            name=op.f(f"ck_{TABLE}_page_url_form"),
        ),
        sa.ForeignKeyConstraint(
            ["evidence_item_id"],
            ["evidence_item.id"],
            name=op.f(f"fk_{TABLE}_evidence_item_id_evidence_item"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["gitlab_project.id"],
            name=op.f(f"fk_{TABLE}_project_id_gitlab_project"),
        ),
        sa.PrimaryKeyConstraint("evidence_item_id", name=op.f(f"pk_{TABLE}")),
    )
    op.execute(DRAFT_ONLY)
    op.execute(
        f"CREATE TRIGGER {TABLE}_draft_only BEFORE INSERT OR UPDATE OR DELETE ON {TABLE} "
        "FOR EACH ROW EXECUTE FUNCTION baluarte_evidence_capture_draft_only()"
    )


def downgrade() -> None:
    op.drop_table(TABLE)
    op.execute("DROP FUNCTION baluarte_evidence_capture_draft_only()")
