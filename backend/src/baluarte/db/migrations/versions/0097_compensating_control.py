"""Compensating controls (M32.3, ADR-0035).

``compensating_control``: an own control linked to a baseline rule the provider cannot judge, so
the rule's ``unsupported`` results count as compensated while the control is covered. One open
link per rule; a link can only be ended, once.

Revision ID: 0097
Revises: 0096
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0097"
down_revision: str | None = "0096"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

END_ONLY = """
CREATE FUNCTION baluarte_compensating_control_end_only() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'UPDATE' AND OLD.ended_at IS NULL AND NEW.ended_at IS NOT NULL
        AND (NEW.id, NEW.policy_name, NEW.rule_id, NEW.own_control_id, NEW.justification,
             NEW.created_by, NEW.created_by_user_id, NEW.created_at)
            IS NOT DISTINCT FROM
            (OLD.id, OLD.policy_name, OLD.rule_id, OLD.own_control_id, OLD.justification,
             OLD.created_by, OLD.created_by_user_id, OLD.created_at)
    THEN
        RETURN NEW;
    END IF;
    RAISE EXCEPTION 'compensating controls can only be ended, once'
        USING ERRCODE = 'restrict_violation';
END;
$$
"""


def upgrade() -> None:
    op.create_table(
        "compensating_control",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("policy_name", sa.Text(), nullable=False),
        sa.Column("rule_id", sa.Text(), nullable=False),
        sa.Column(
            "own_control_id", sa.BigInteger(), sa.ForeignKey("own_control.id"), nullable=False
        ),
        sa.Column("justification", sa.Text(), nullable=False),
        sa.Column("created_by", sa.Text(), nullable=False),
        sa.Column("created_by_user_id", sa.BigInteger(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ended_by", sa.Text(), nullable=True),
        sa.Column("ended_by_user_id", sa.BigInteger(), nullable=True),
        sa.CheckConstraint(
            "length(justification) BETWEEN 20 AND 2000",
            name=op.f("ck_compensating_control_justification_length"),
        ),
        sa.CheckConstraint(
            "(ended_at IS NULL) = (ended_by IS NULL)",
            name=op.f("ck_compensating_control_ended_together"),
        ),
    )
    op.create_index(
        op.f("ix_compensating_control_own_control_id"), "compensating_control", ["own_control_id"]
    )
    op.create_index(
        "uq_compensating_control_open_rule",
        "compensating_control",
        ["policy_name", "rule_id"],
        unique=True,
        postgresql_where=sa.text("ended_at IS NULL"),
    )
    op.execute(END_ONLY)
    op.execute(
        "CREATE TRIGGER compensating_control_end_only BEFORE UPDATE OR DELETE ON "
        "compensating_control FOR EACH ROW EXECUTE FUNCTION "
        "baluarte_compensating_control_end_only()"
    )


def downgrade() -> None:
    op.drop_table("compensating_control")
    op.execute("DROP FUNCTION baluarte_compensating_control_end_only()")
