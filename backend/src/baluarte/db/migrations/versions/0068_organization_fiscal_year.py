"""Organization and fiscal dimensions (roadmap M19.1, docs/REPORTING.md).

- ``org_unit``: a department or cost center, a short code and a name, kept by administrators.
  Codes are unique per kind (any case). Kind, code and who created it never change; a unit is
  archived once, never deleted.
- ``person_org_unit``: a person's department or cost center from a date (``org_unit_id`` null:
  none from that date). Append-only; the latest row per kind on or before a date is in force.
- ``fiscal_calendar``: the month the fiscal year starts in, from a month. Append-only; the latest
  row on or before a month is in force, January before any row.

Revision ID: 0068
Revises: 0067
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0068"
down_revision: str | None = "0067"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

KINDS = "kind IN ('department', 'cost_center')"

UNIT_FUNCTION = """
CREATE FUNCTION baluarte_org_unit_transition() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'departments and cost centers cannot be deleted; archive them instead'
            USING ERRCODE = 'restrict_violation';
    END IF;
    IF (NEW.id, NEW.kind, NEW.code, NEW.created_by, NEW.created_by_user_id, NEW.created_at)
       IS DISTINCT FROM
       (OLD.id, OLD.kind, OLD.code, OLD.created_by, OLD.created_by_user_id, OLD.created_at) THEN
        RAISE EXCEPTION 'the kind, code and creator of a department or cost center cannot change'
            USING ERRCODE = 'restrict_violation';
    END IF;
    IF OLD.archived_at IS NOT NULL AND (NEW.archived_at, NEW.archived_by, NEW.archived_by_user_id,
       NEW.name) IS DISTINCT FROM (OLD.archived_at, OLD.archived_by, OLD.archived_by_user_id,
       OLD.name) THEN
        RAISE EXCEPTION 'an archived department or cost center cannot change'
            USING ERRCODE = 'restrict_violation';
    END IF;
    RETURN NEW;
END;
$$
"""

APPEND_ONLY_FUNCTION = """
CREATE FUNCTION baluarte_%TABLE%_append_only() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION '%WHAT% cannot be changed or deleted; add a newer one'
        USING ERRCODE = 'restrict_violation';
END;
$$
"""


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


def _trigger(table: str, suffix: str, body: str) -> None:
    op.execute(body)
    op.execute(
        f"CREATE TRIGGER {table}_{suffix} BEFORE UPDATE OR DELETE ON {table} "
        f"FOR EACH ROW EXECUTE FUNCTION baluarte_{table}_{suffix}()"
    )


def upgrade() -> None:
    op.create_table(
        "org_unit",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        *_who("created"),
        sa.Column("archived_by", sa.Text()),
        sa.Column("archived_by_user_id", sa.BigInteger(), sa.ForeignKey("app_user.id")),
        sa.Column("archived_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint(KINDS, name=op.f("ck_org_unit_kind_allowed")),
        sa.CheckConstraint(
            "code ~ '^[A-Za-z0-9][A-Za-z0-9._-]{0,31}$'", name=op.f("ck_org_unit_code_format")
        ),
        sa.CheckConstraint(
            "char_length(name) BETWEEN 1 AND 200", name=op.f("ck_org_unit_name_length")
        ),
        sa.CheckConstraint(
            "(archived_at IS NULL) = (archived_by IS NULL)",
            name=op.f("ck_org_unit_archived_by_whom"),
        ),
    )
    op.create_index(
        "uq_org_unit_kind_code", "org_unit", ["kind", sa.text("lower(code)")], unique=True
    )

    op.create_table(
        "person_org_unit",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("person_id", sa.BigInteger(), sa.ForeignKey("person.id"), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("org_unit_id", sa.BigInteger(), sa.ForeignKey("org_unit.id")),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("reason", sa.Text()),
        *_who("set"),
        sa.CheckConstraint(KINDS, name=op.f("ck_person_org_unit_kind_allowed")),
        sa.CheckConstraint(
            "reason IS NULL OR char_length(reason) <= 1000",
            name=op.f("ck_person_org_unit_reason_length"),
        ),
    )
    op.create_index(
        op.f("ix_person_org_unit_person_id"),
        "person_org_unit",
        ["person_id", "kind", "effective_from"],
    )
    op.create_index(op.f("ix_person_org_unit_org_unit_id"), "person_org_unit", ["org_unit_id"])

    op.create_table(
        "fiscal_calendar",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("start_month", sa.SmallInteger(), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("reason", sa.Text()),
        *_who("set"),
        sa.CheckConstraint(
            "start_month BETWEEN 1 AND 12", name=op.f("ck_fiscal_calendar_start_month_range")
        ),
        # The first month of a fiscal year under the new start.
        sa.CheckConstraint(
            "extract(day FROM effective_from) = 1 "
            "AND extract(month FROM effective_from) = start_month",
            name=op.f("ck_fiscal_calendar_starts_a_year"),
        ),
        sa.CheckConstraint(
            "reason IS NULL OR char_length(reason) <= 1000",
            name=op.f("ck_fiscal_calendar_reason_length"),
        ),
        sa.UniqueConstraint("effective_from", name=op.f("uq_fiscal_calendar_effective_from")),
    )

    _trigger("org_unit", "transition", UNIT_FUNCTION)
    for table, what in (
        ("person_org_unit", "department and cost center assignments"),
        ("fiscal_calendar", "fiscal calendars"),
    ):
        _trigger(
            table,
            "append_only",
            APPEND_ONLY_FUNCTION.replace("%TABLE%", table).replace("%WHAT%", what),
        )


def downgrade() -> None:
    for table, suffix in (
        ("fiscal_calendar", "append_only"),
        ("person_org_unit", "append_only"),
        ("org_unit", "transition"),
    ):
        op.execute(f"DROP TRIGGER {table}_{suffix} ON {table}")
        op.execute(f"DROP FUNCTION baluarte_{table}_{suffix}()")
        op.drop_table(table)
