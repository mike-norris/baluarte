"""The finance role, the reporting currency, exchange rates and rates per person (roadmap M17.1,
docs/LABOR_COST.md#finance-role-and-rates-m171).

- ``user_session.roles`` may hold ``finance``.
- ``reporting_currency``: the one currency costs are reported in. Append-only; the latest row is in
  force.
- ``exchange_rate``: one unit of a currency in the reporting currency, from a date. Never rewritten
  or deleted, only ended, once, with a reason; one open rate per pair and date.
- ``labor_rate``: a person's hourly rate from a date, ``employee`` or ``contractor``, in a
  currency, with a loaded-cost factor. Never rewritten or deleted, only superseded by a later rate
  or ended, once, with a reason; one open rate per person and date.

Revision ID: 0060
Revises: 0059
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0060"
down_revision: str | None = "0059"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ROLES = ("admin", "analyst", "auditor", "manager")
CURRENCY = "^[A-Z]{3}$"

FIXED_FUNCTION = """
CREATE FUNCTION baluarte_%TABLE%_transition() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION '%WHAT% cannot be changed or deleted; add a newer one'
        USING ERRCODE = 'restrict_violation';
END;
$$
"""

END_ONLY_FUNCTION = """
CREATE FUNCTION baluarte_%TABLE%_transition() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION '%WHAT% cannot be deleted; end them instead'
            USING ERRCODE = 'restrict_violation';
    END IF;
    IF OLD.ended_at IS NOT NULL OR NEW.ended_at IS NULL THEN
        RAISE EXCEPTION 'only an open %ONE% can be ended'
            USING ERRCODE = 'restrict_violation';
    END IF;
    IF (%NEW%) IS DISTINCT FROM (%OLD%) THEN
        RAISE EXCEPTION 'a %ONE% cannot be rewritten'
            USING ERRCODE = 'restrict_violation';
    END IF;
    RETURN NEW;
END;
$$
"""

EXCHANGE_COLUMNS = (
    "id",
    "currency",
    "reporting_currency",
    "rate",
    "effective_from",
    "source",
    "created_by",
    "created_by_user_id",
    "created_at",
)
RATE_COLUMNS = (
    "id",
    "person_id",
    "kind",
    "hourly_amount",
    "currency",
    "loaded_factor",
    "effective_from",
    "note",
    "created_by",
    "created_by_user_id",
    "created_at",
)


def _roles(values: Sequence[str], validate: bool = True) -> None:
    name = op.f("ck_user_session_roles_allowed")
    op.drop_constraint(name, "user_session", type_="check")
    allowed = ", ".join(f"'{value}'" for value in values)
    op.execute(
        f"ALTER TABLE user_session ADD CONSTRAINT {name} "
        f"CHECK (cardinality(roles) > 0 AND roles <@ ARRAY[{allowed}]::text[])"
        f"{'' if validate else ' NOT VALID'}"
    )


def _who(prefix: str) -> list[sa.Column]:  # type: ignore[type-arg]
    return [
        sa.Column(f"{prefix}_by", sa.Text(), nullable=False),
        sa.Column(f"{prefix}_by_user_id", sa.BigInteger(), sa.ForeignKey("app_user.id")),
        sa.Column(
            f"{prefix}_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    ]


def _ended() -> list[sa.Column]:  # type: ignore[type-arg]
    return [
        sa.Column("ended_by", sa.Text()),
        sa.Column("ended_by_user_id", sa.BigInteger(), sa.ForeignKey("app_user.id")),
        sa.Column("ended_at", sa.DateTime(timezone=True)),
        sa.Column("end_reason", sa.Text()),
    ]


def _ended_check(table: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(
        "(ended_at IS NULL) = (ended_by IS NULL) AND (ended_at IS NULL) = (end_reason IS NULL)",
        name=op.f(f"ck_{table}_ended_by_whom"),
    )


def _trigger(table: str, function: str, **values: str) -> None:
    body = function.replace("%TABLE%", table)
    for key, value in values.items():
        body = body.replace(f"%{key}%", value)
    op.execute(body)
    op.execute(
        f"CREATE TRIGGER {table}_transition BEFORE UPDATE OR DELETE ON {table} "
        f"FOR EACH ROW EXECUTE FUNCTION baluarte_{table}_transition()"
    )


def _end_only(table: str, what: str, one: str, columns: Sequence[str]) -> None:
    _trigger(
        table,
        END_ONLY_FUNCTION,
        WHAT=what,
        ONE=one,
        NEW=", ".join(f"NEW.{c}" for c in columns),
        OLD=", ".join(f"OLD.{c}" for c in columns),
    )


def upgrade() -> None:
    _roles((*ROLES, "finance"))

    op.create_table(
        "reporting_currency",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("currency", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text()),
        *_who("set"),
        sa.CheckConstraint(
            f"currency ~ '{CURRENCY}'", name=op.f("ck_reporting_currency_currency_format")
        ),
        sa.CheckConstraint(
            "reason IS NULL OR length(reason) <= 1000",
            name=op.f("ck_reporting_currency_reason_length"),
        ),
    )
    _trigger("reporting_currency", FIXED_FUNCTION, WHAT="reporting currencies")

    op.create_table(
        "exchange_rate",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("currency", sa.Text(), nullable=False),
        sa.Column("reporting_currency", sa.Text(), nullable=False),
        sa.Column("rate", sa.Numeric(20, 10), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        *_who("created"),
        *_ended(),
        sa.CheckConstraint(
            f"currency ~ '{CURRENCY}'", name=op.f("ck_exchange_rate_currency_format")
        ),
        sa.CheckConstraint(
            f"reporting_currency ~ '{CURRENCY}' AND reporting_currency <> currency",
            name=op.f("ck_exchange_rate_reporting_currency_other"),
        ),
        sa.CheckConstraint("rate > 0", name=op.f("ck_exchange_rate_rate_positive")),
        sa.CheckConstraint(
            "length(source) BETWEEN 1 AND 500", name=op.f("ck_exchange_rate_source_length")
        ),
        _ended_check("exchange_rate"),
    )
    op.create_index(
        "uq_exchange_rate_open",
        "exchange_rate",
        ["currency", "reporting_currency", "effective_from"],
        unique=True,
        postgresql_where=sa.text("ended_at IS NULL"),
    )
    _end_only("exchange_rate", "exchange rates", "exchange rate", EXCHANGE_COLUMNS)

    op.create_table(
        "labor_rate",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("person_id", sa.BigInteger(), sa.ForeignKey("person.id"), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("hourly_amount", sa.Numeric(14, 4), nullable=False),
        sa.Column("currency", sa.Text(), nullable=False),
        sa.Column("loaded_factor", sa.Numeric(6, 4), server_default=sa.text("1"), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("note", sa.Text()),
        *_who("created"),
        *_ended(),
        sa.CheckConstraint(
            "kind IN ('employee', 'contractor')", name=op.f("ck_labor_rate_kind_allowed")
        ),
        sa.CheckConstraint(f"currency ~ '{CURRENCY}'", name=op.f("ck_labor_rate_currency_format")),
        sa.CheckConstraint("hourly_amount > 0", name=op.f("ck_labor_rate_amount_positive")),
        sa.CheckConstraint(
            "loaded_factor >= 1 AND loaded_factor <= 10", name=op.f("ck_labor_rate_factor_range")
        ),
        sa.CheckConstraint(
            "note IS NULL OR length(note) <= 1000", name=op.f("ck_labor_rate_note_length")
        ),
        _ended_check("labor_rate"),
    )
    op.create_index(op.f("ix_labor_rate_person_id"), "labor_rate", ["person_id"])
    op.create_index(
        "uq_labor_rate_open",
        "labor_rate",
        ["person_id", "effective_from"],
        unique=True,
        postgresql_where=sa.text("ended_at IS NULL"),
    )
    _end_only("labor_rate", "rates", "rate", RATE_COLUMNS)


def downgrade() -> None:
    for table in ("labor_rate", "exchange_rate", "reporting_currency"):
        op.execute(f"DROP TRIGGER {table}_transition ON {table}")
        op.execute(f"DROP FUNCTION baluarte_{table}_transition()")
        op.drop_table(table)
    # NOT VALID: sessions already holding the role stay until they expire; new ones are checked.
    _roles(ROLES, validate=False)
