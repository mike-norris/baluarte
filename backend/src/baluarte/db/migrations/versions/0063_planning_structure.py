"""Planning structure (roadmap M18.1, docs/PORTFOLIO.md#planning-structure-m181).

- ``plan_item``: portfolios, programs, initiatives and milestones, at fixed levels (trigger
  checks the parent's level). Never deleted.
- ``plan_item_change``: each field changed after creation. Append-only.
- ``product`` and ``plan_item_product``: product labels on initiatives.

Revision ID: 0063
Revises: 0062
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0063"
down_revision: str | None = "0062"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ITEM_FUNCTION = """
CREATE FUNCTION baluarte_plan_item_transition() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    parent_level text;
    expected text;
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'plan items cannot be deleted; mark them done or cancelled'
            USING ERRCODE = 'restrict_violation';
    END IF;
    IF TG_OP = 'UPDATE' AND (NEW.level IS DISTINCT FROM OLD.level
        OR NEW.created_by IS DISTINCT FROM OLD.created_by
        OR NEW.created_at IS DISTINCT FROM OLD.created_at) THEN
        RAISE EXCEPTION 'a plan item keeps its level and creator'
            USING ERRCODE = 'restrict_violation';
    END IF;
    IF NEW.parent_id IS NOT NULL THEN
        SELECT level INTO parent_level FROM plan_item WHERE id = NEW.parent_id;
        expected := CASE NEW.level
            WHEN 'program' THEN 'portfolio'
            WHEN 'initiative' THEN 'program'
            WHEN 'milestone' THEN 'initiative'
        END;
        IF parent_level IS DISTINCT FROM expected THEN
            RAISE EXCEPTION 'a % belongs to a %', NEW.level, expected
                USING ERRCODE = 'check_violation';
        END IF;
    END IF;
    RETURN NEW;
END;
$$
"""

APPEND_ONLY = """
CREATE FUNCTION baluarte_plan_item_change_transition() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'plan item changes cannot be changed or deleted'
        USING ERRCODE = 'restrict_violation';
END;
$$
"""


def _who(prefix: str) -> list[sa.Column]:  # type: ignore[type-arg]
    return [
        sa.Column(f"{prefix}_by", sa.Text(), nullable=False),
        sa.Column(f"{prefix}_by_user_id", sa.BigInteger(), sa.ForeignKey("app_user.id")),
        sa.Column(
            f"{prefix}_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    ]


def upgrade() -> None:
    op.create_table(
        "plan_item",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("level", sa.Text(), nullable=False),
        sa.Column("parent_id", sa.BigInteger(), sa.ForeignKey("plan_item.id")),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column("owner_user_id", sa.BigInteger(), sa.ForeignKey("app_user.id")),
        sa.Column("state", sa.Text(), server_default="proposed", nullable=False),
        sa.Column("priority", sa.Text(), server_default="medium", nullable=False),
        sa.Column("start_on", sa.Date()),
        sa.Column("target_on", sa.Date()),
        *_who("created"),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "level IN ('portfolio', 'program', 'initiative', 'milestone')",
            name=op.f("ck_plan_item_level_allowed"),
        ),
        sa.CheckConstraint(
            "state IN ('proposed', 'active', 'on_hold', 'done', 'cancelled')",
            name=op.f("ck_plan_item_state_allowed"),
        ),
        sa.CheckConstraint(
            "priority IN ('critical', 'high', 'medium', 'low')",
            name=op.f("ck_plan_item_priority_allowed"),
        ),
        sa.CheckConstraint("length(name) BETWEEN 1 AND 200", name=op.f("ck_plan_item_name_length")),
        sa.CheckConstraint(
            "description IS NULL OR length(description) <= 10000",
            name=op.f("ck_plan_item_description_length"),
        ),
        sa.CheckConstraint(
            "(level = 'portfolio') = (parent_id IS NULL)",
            name=op.f("ck_plan_item_parent_by_level"),
        ),
        sa.CheckConstraint(
            "start_on IS NULL OR target_on IS NULL OR start_on <= target_on",
            name=op.f("ck_plan_item_dates_in_order"),
        ),
    )
    op.create_index(op.f("ix_plan_item_parent_id"), "plan_item", ["parent_id"])
    op.execute(ITEM_FUNCTION)
    op.execute(
        "CREATE TRIGGER plan_item_transition BEFORE INSERT OR UPDATE OR DELETE ON plan_item "
        "FOR EACH ROW EXECUTE FUNCTION baluarte_plan_item_transition()"
    )

    op.create_table(
        "plan_item_change",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("item_id", sa.BigInteger(), sa.ForeignKey("plan_item.id"), nullable=False),
        sa.Column("field", sa.Text(), nullable=False),
        sa.Column("before", postgresql.JSONB()),
        sa.Column("after", postgresql.JSONB()),
        sa.Column("reason", sa.Text()),
        *_who("changed"),
        sa.CheckConstraint(
            "reason IS NULL OR length(reason) <= 2000",
            name=op.f("ck_plan_item_change_reason_length"),
        ),
    )
    op.create_index(op.f("ix_plan_item_change_item_id"), "plan_item_change", ["item_id"])
    op.execute(APPEND_ONLY)
    op.execute(
        "CREATE TRIGGER plan_item_change_transition BEFORE UPDATE OR DELETE ON plan_item_change "
        "FOR EACH ROW EXECUTE FUNCTION baluarte_plan_item_change_transition()"
    )

    op.create_table(
        "product",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True)),
        *_who("created"),
        sa.CheckConstraint("length(name) BETWEEN 1 AND 100", name=op.f("ck_product_name_length")),
    )
    op.create_index("uq_product_name", "product", [sa.text("lower(name)")], unique=True)

    op.create_table(
        "plan_item_product",
        sa.Column("item_id", sa.BigInteger(), sa.ForeignKey("plan_item.id"), primary_key=True),
        sa.Column("product_id", sa.BigInteger(), sa.ForeignKey("product.id"), primary_key=True),
    )


def downgrade() -> None:
    op.drop_table("plan_item_product")
    op.drop_table("product")
    op.execute("DROP TRIGGER plan_item_change_transition ON plan_item_change")
    op.execute("DROP FUNCTION baluarte_plan_item_change_transition()")
    op.drop_table("plan_item_change")
    op.execute("DROP TRIGGER plan_item_transition ON plan_item")
    op.execute("DROP FUNCTION baluarte_plan_item_transition()")
    op.drop_table("plan_item")
