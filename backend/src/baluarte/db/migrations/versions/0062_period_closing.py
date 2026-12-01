"""Period closing (roadmap M17.4, docs/LABOR_COST.md#period-closing-m174).

- ``period_close``: a calendar month closed by finance, with its totals and the digest of its
  frozen lines. Reopening sets ``reopened_*`` once; otherwise never changed or deleted. One close
  in force per month.
- ``period_cost_line``: each cost line as it stood when its month closed. Append-only.
- ``cost_adjustment``: a change to a closed month's cost, posted when a later month closes.
  Append-only.

Revision ID: 0062
Revises: 0061
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0062"
down_revision: str | None = "0061"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FIXED_FUNCTION = """
CREATE FUNCTION baluarte_%TABLE%_transition() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION '%WHAT% cannot be changed or deleted'
        USING ERRCODE = 'restrict_violation';
END;
$$
"""

CLOSE_FUNCTION = """
CREATE FUNCTION baluarte_period_close_transition() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'closes cannot be deleted; reopen the month instead'
            USING ERRCODE = 'restrict_violation';
    END IF;
    IF OLD.reopened_at IS NOT NULL OR NEW.reopened_at IS NULL THEN
        RAISE EXCEPTION 'only a close in force can be reopened, once'
            USING ERRCODE = 'restrict_violation';
    END IF;
    IF (NEW.id, NEW.month, NEW.reporting_currency, NEW.totals, NEW.lines, NEW.adjustments,
        NEW.digest, NEW.note, NEW.closed_by, NEW.closed_by_user_id, NEW.closed_at)
       IS DISTINCT FROM
       (OLD.id, OLD.month, OLD.reporting_currency, OLD.totals, OLD.lines, OLD.adjustments,
        OLD.digest, OLD.note, OLD.closed_by, OLD.closed_by_user_id, OLD.closed_at) THEN
        RAISE EXCEPTION 'a close cannot be rewritten'
            USING ERRCODE = 'restrict_violation';
    END IF;
    RETURN NEW;
END;
$$
"""


def _trigger(table: str, function: str, **values: str) -> None:
    body = function.replace("%TABLE%", table)
    for key, value in values.items():
        body = body.replace(f"%{key}%", value)
    op.execute(body)
    op.execute(
        f"CREATE TRIGGER {table}_transition BEFORE UPDATE OR DELETE ON {table} "
        f"FOR EACH ROW EXECUTE FUNCTION baluarte_{table}_transition()"
    )


def _money(name: str) -> sa.Column:  # type: ignore[type-arg]
    return sa.Column(name, sa.Numeric(18, 4))


def upgrade() -> None:
    op.create_table(
        "period_close",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("month", sa.Date(), nullable=False),
        sa.Column("reporting_currency", sa.Text()),
        sa.Column("totals", postgresql.JSONB(), nullable=False),
        sa.Column("lines", sa.Integer(), nullable=False),
        sa.Column("adjustments", sa.Integer(), nullable=False),
        sa.Column("digest", sa.Text(), nullable=False),
        sa.Column("note", sa.Text()),
        sa.Column("closed_by", sa.Text(), nullable=False),
        sa.Column("closed_by_user_id", sa.BigInteger(), sa.ForeignKey("app_user.id")),
        sa.Column(
            "closed_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("reopened_by", sa.Text()),
        sa.Column("reopened_by_user_id", sa.BigInteger(), sa.ForeignKey("app_user.id")),
        sa.Column("reopened_at", sa.DateTime(timezone=True)),
        sa.Column("reopen_reason", sa.Text()),
        sa.CheckConstraint(
            "extract(day FROM month) = 1", name=op.f("ck_period_close_month_first_day")
        ),
        sa.CheckConstraint("digest ~ '^[0-9a-f]{64}$'", name=op.f("ck_period_close_digest_hex")),
        sa.CheckConstraint(
            "note IS NULL OR length(note) <= 2000", name=op.f("ck_period_close_note_length")
        ),
        sa.CheckConstraint(
            "(reopened_at IS NULL) = (reopened_by IS NULL)"
            " AND (reopened_at IS NULL) = (reopen_reason IS NULL)",
            name=op.f("ck_period_close_reopened_by_whom"),
        ),
        sa.CheckConstraint(
            "reopen_reason IS NULL OR length(reopen_reason) BETWEEN 1 AND 2000",
            name=op.f("ck_period_close_reopen_reason_length"),
        ),
    )
    op.create_index(op.f("ix_period_close_month"), "period_close", ["month"])
    op.create_index(
        "uq_period_close_in_force",
        "period_close",
        ["month"],
        unique=True,
        postgresql_where=sa.text("reopened_at IS NULL"),
    )
    _trigger("period_close", CLOSE_FUNCTION)

    op.create_table(
        "period_cost_line",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("close_id", sa.BigInteger(), sa.ForeignKey("period_close.id"), nullable=False),
        sa.Column("line_key", sa.Text(), nullable=False),
        sa.Column(
            "timesheet_line_id",
            sa.BigInteger(),
            sa.ForeignKey("timesheet_line.id"),
            nullable=False,
        ),
        sa.Column("timesheet_id", sa.BigInteger(), sa.ForeignKey("timesheet.id"), nullable=False),
        sa.Column("timesheet_version", sa.Integer(), nullable=False),
        sa.Column("line_digest", sa.Text(), nullable=False),
        sa.Column("person_id", sa.BigInteger(), sa.ForeignKey("person.id"), nullable=False),
        sa.Column("work_date", sa.Date(), nullable=False),
        sa.Column("minutes", sa.Integer(), nullable=False),
        sa.Column("hours", sa.Numeric(12, 4), nullable=False),
        sa.Column("category", sa.Text()),
        sa.Column("reference", sa.Text()),
        sa.Column("state", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text()),
        sa.Column("rate_id", sa.BigInteger(), sa.ForeignKey("labor_rate.id")),
        sa.Column("hourly_amount", sa.Numeric(14, 4)),
        sa.Column("rate_currency", sa.Text()),
        sa.Column("loaded_factor", sa.Numeric(6, 4)),
        _money("amount"),
        sa.Column("exchange_rate_id", sa.BigInteger(), sa.ForeignKey("exchange_rate.id")),
        sa.Column("exchange_rate", sa.Numeric(20, 10)),
        _money("reporting_amount"),
        sa.Column("treatment", sa.Text()),
        sa.Column("capex_percent", sa.SmallInteger(), nullable=False),
        sa.Column("classified_by", sa.Text()),
        sa.Column("classification_id", sa.BigInteger(), sa.ForeignKey("cost_classification.id")),
        sa.Column(
            "policy_version_id",
            sa.BigInteger(),
            sa.ForeignKey("capitalization_policy_version.id"),
        ),
        sa.Column("phase", sa.Text()),
        _money("capex"),
        _money("opex"),
        sa.CheckConstraint(
            "state IN ('actual', 'provisional', 'unpriced')",
            name=op.f("ck_period_cost_line_state_allowed"),
        ),
        sa.UniqueConstraint(
            "close_id", "line_key", name=op.f("uq_period_cost_line_close_id_line_key")
        ),
    )
    op.create_index(op.f("ix_period_cost_line_close_id"), "period_cost_line", ["close_id"])
    _trigger("period_cost_line", FIXED_FUNCTION, WHAT="closed cost lines")

    op.create_table(
        "cost_adjustment",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("close_id", sa.BigInteger(), sa.ForeignKey("period_close.id"), nullable=False),
        sa.Column("month", sa.Date(), nullable=False),
        sa.Column("line_key", sa.Text(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("person_id", sa.BigInteger(), sa.ForeignKey("person.id"), nullable=False),
        sa.Column("work_date", sa.Date(), nullable=False),
        sa.Column("reference", sa.Text()),
        sa.Column("category", sa.Text()),
        sa.Column("previous_line_id", sa.BigInteger(), sa.ForeignKey("period_cost_line.id")),
        sa.Column("timesheet_line_id", sa.BigInteger(), sa.ForeignKey("timesheet_line.id")),
        sa.Column("timesheet_version", sa.Integer()),
        sa.Column("previous_state", sa.Text()),
        sa.Column("state", sa.Text()),
        sa.Column("hours_delta", sa.Numeric(12, 4), nullable=False),
        sa.Column("amount_delta", sa.Numeric(18, 4), nullable=False),
        sa.Column("capex_delta", sa.Numeric(18, 4), nullable=False),
        sa.Column("opex_delta", sa.Numeric(18, 4), nullable=False),
        sa.Column("provisional_delta", sa.Numeric(18, 4), nullable=False),
        sa.CheckConstraint(
            "kind IN ('added', 'changed', 'removed')",
            name=op.f("ck_cost_adjustment_kind_allowed"),
        ),
        sa.CheckConstraint(
            "extract(day FROM month) = 1", name=op.f("ck_cost_adjustment_month_first_day")
        ),
    )
    op.create_index(op.f("ix_cost_adjustment_close_id"), "cost_adjustment", ["close_id"])
    op.create_index(op.f("ix_cost_adjustment_month"), "cost_adjustment", ["month"])
    _trigger("cost_adjustment", FIXED_FUNCTION, WHAT="cost adjustments")


def downgrade() -> None:
    for table in ("cost_adjustment", "period_cost_line", "period_close"):
        op.execute(f"DROP TRIGGER {table}_transition ON {table}")
        op.execute(f"DROP FUNCTION baluarte_{table}_transition()")
        op.drop_table(table)
