"""Initiative budgets (roadmap M18.5, docs/PORTFOLIO.md#time-budgets-and-cost-m185).

``plan_budget``: an initiative's budget for a period of months, in hours, in the reporting
currency, or both. Versioned: a change is a new version with a reason. Append-only (trigger).

Revision ID: 0067
Revises: 0066
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0067"
down_revision: str | None = "0066"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FUNCTION = """
CREATE FUNCTION baluarte_plan_budget_append_only() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'budget versions cannot be changed or deleted; add a new version'
        USING ERRCODE = 'restrict_violation';
END;
$$
"""


def upgrade() -> None:
    op.create_table(
        "plan_budget",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("item_id", sa.BigInteger(), sa.ForeignKey("plan_item.id"), nullable=False),
        sa.Column("start_month", sa.Date(), nullable=False),
        sa.Column("end_month", sa.Date(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("hours", sa.Numeric(12, 2)),
        sa.Column("amount", sa.Numeric(18, 4)),
        sa.Column("currency", sa.Text()),
        sa.Column("reason", sa.Text()),
        sa.Column("created_by", sa.Text(), nullable=False),
        sa.Column("created_by_user_id", sa.BigInteger(), sa.ForeignKey("app_user.id")),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint(
            "item_id",
            "start_month",
            "end_month",
            "version",
            name=op.f("uq_plan_budget_item_id_start_month_end_month_version"),
        ),
        sa.CheckConstraint(
            "extract(day FROM start_month) = 1", name=op.f("ck_plan_budget_start_first_of_month")
        ),
        sa.CheckConstraint(
            "extract(day FROM end_month) = 1", name=op.f("ck_plan_budget_end_first_of_month")
        ),
        sa.CheckConstraint("end_month >= start_month", name=op.f("ck_plan_budget_months_in_order")),
        sa.CheckConstraint("version >= 1", name=op.f("ck_plan_budget_version_positive")),
        sa.CheckConstraint(
            "hours IS NOT NULL OR amount IS NOT NULL", name=op.f("ck_plan_budget_hours_or_amount")
        ),
        sa.CheckConstraint(
            "hours IS NULL OR hours >= 0", name=op.f("ck_plan_budget_hours_not_negative")
        ),
        sa.CheckConstraint(
            "amount IS NULL OR amount >= 0", name=op.f("ck_plan_budget_amount_not_negative")
        ),
        sa.CheckConstraint(
            "(amount IS NULL) = (currency IS NULL)", name=op.f("ck_plan_budget_amount_currency")
        ),
        sa.CheckConstraint(
            "version = 1 OR reason IS NOT NULL", name=op.f("ck_plan_budget_change_has_reason")
        ),
        sa.CheckConstraint(
            "reason IS NULL OR length(reason) <= 2000", name=op.f("ck_plan_budget_reason_length")
        ),
    )
    op.create_index(op.f("ix_plan_budget_item_id"), "plan_budget", ["item_id"])
    op.execute(FUNCTION)
    op.execute(
        "CREATE TRIGGER plan_budget_append_only BEFORE UPDATE OR DELETE ON plan_budget "
        "FOR EACH ROW EXECUTE FUNCTION baluarte_plan_budget_append_only()"
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER plan_budget_append_only ON plan_budget")
    op.execute("DROP FUNCTION baluarte_plan_budget_append_only()")
    op.drop_table("plan_budget")
