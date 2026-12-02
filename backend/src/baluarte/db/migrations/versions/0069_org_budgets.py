"""Department and cost center budgets (roadmap M19.3, docs/REPORTING.md).

``org_budget``: a department's or cost center's budget for a period of months, usually a fiscal
quarter or year, in hours, in the reporting currency, or both. Versioned: a change is a new
version with a reason. Append-only (trigger).

Revision ID: 0069
Revises: 0068
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0069"
down_revision: str | None = "0068"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FUNCTION = """
CREATE FUNCTION baluarte_org_budget_append_only() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'budget versions cannot be changed or deleted; add a new version'
        USING ERRCODE = 'restrict_violation';
END;
$$
"""


def upgrade() -> None:
    op.create_table(
        "org_budget",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("org_unit_id", sa.BigInteger(), sa.ForeignKey("org_unit.id"), nullable=False),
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
            "org_unit_id",
            "start_month",
            "end_month",
            "version",
            name=op.f("uq_org_budget_org_unit_id_start_month_end_month_version"),
        ),
        sa.CheckConstraint(
            "extract(day FROM start_month) = 1", name=op.f("ck_org_budget_start_first_of_month")
        ),
        sa.CheckConstraint(
            "extract(day FROM end_month) = 1", name=op.f("ck_org_budget_end_first_of_month")
        ),
        sa.CheckConstraint("end_month >= start_month", name=op.f("ck_org_budget_months_in_order")),
        sa.CheckConstraint("version >= 1", name=op.f("ck_org_budget_version_positive")),
        sa.CheckConstraint(
            "hours IS NOT NULL OR amount IS NOT NULL", name=op.f("ck_org_budget_hours_or_amount")
        ),
        sa.CheckConstraint(
            "hours IS NULL OR hours >= 0", name=op.f("ck_org_budget_hours_not_negative")
        ),
        sa.CheckConstraint(
            "amount IS NULL OR amount >= 0", name=op.f("ck_org_budget_amount_not_negative")
        ),
        sa.CheckConstraint(
            "(amount IS NULL) = (currency IS NULL)", name=op.f("ck_org_budget_amount_currency")
        ),
        sa.CheckConstraint(
            "version = 1 OR reason IS NOT NULL", name=op.f("ck_org_budget_change_has_reason")
        ),
        sa.CheckConstraint(
            "reason IS NULL OR length(reason) <= 2000", name=op.f("ck_org_budget_reason_length")
        ),
    )
    op.create_index(op.f("ix_org_budget_org_unit_id"), "org_budget", ["org_unit_id"])
    op.execute(FUNCTION)
    op.execute(
        "CREATE TRIGGER org_budget_append_only BEFORE UPDATE OR DELETE ON org_budget "
        "FOR EACH ROW EXECUTE FUNCTION baluarte_org_budget_append_only()"
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER org_budget_append_only ON org_budget")
    op.execute("DROP FUNCTION baluarte_org_budget_append_only()")
    op.drop_table("org_budget")
