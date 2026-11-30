"""Calendars for time capture (roadmap M16.2, docs/TIME_CAPTURE.md#calendars-m162).

- ``time_period``: the timesheet period for the whole deployment from a date, ``weekly`` (with the
  ISO weekday it starts on, 1 Monday to 7 Sunday) or ``monthly``. Append-only; the latest row on or
  before a day is in force, weekly from Monday when there is none. ``effective_from`` is the first
  day of a period of the new kind (checked by the application and the trigger).
- ``work_schedule``: expected minutes for each weekday. Never changed once made, apart from being
  archived; a different schedule is assigned instead.
- ``holiday_calendar`` and ``holiday``: dated days off in a named calendar. A holiday is removed by
  ending it, never deleted; one open holiday per calendar and day.
- ``leave_type``: kinds of leave, seeded with vacation, sick and unpaid. Its key never changes.
- ``person_schedule`` and ``person_calendar``: the schedule and holiday calendar a person follows
  from a date. Append-only; the latest row on or before a day is in force.

Revision ID: 0056
Revises: 0055
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0056"
down_revision: str | None = "0055"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
APPEND_ONLY = ("time_period", "person_schedule", "person_calendar")

FIXED_FUNCTION = """
CREATE FUNCTION baluarte_%TABLE%_transition() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION '%WHAT% cannot be changed or deleted; add a newer one'
        USING ERRCODE = 'restrict_violation';
END;
$$
"""

SCHEDULE_FUNCTION = """
CREATE FUNCTION baluarte_work_schedule_transition() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'work schedules cannot be deleted; archive them instead'
            USING ERRCODE = 'restrict_violation';
    END IF;
    IF (%NEW%) IS DISTINCT FROM (%OLD%) THEN
        RAISE EXCEPTION 'a work schedule cannot change; make a new one and assign it'
            USING ERRCODE = 'restrict_violation';
    END IF;
    RETURN NEW;
END;
$$
"""

HOLIDAY_FUNCTION = """
CREATE FUNCTION baluarte_holiday_transition() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'holidays cannot be deleted; remove them instead'
            USING ERRCODE = 'restrict_violation';
    END IF;
    IF OLD.removed_at IS NOT NULL OR NEW.removed_at IS NULL THEN
        RAISE EXCEPTION 'only a holiday in the calendar can be removed'
            USING ERRCODE = 'restrict_violation';
    END IF;
    IF (NEW.id, NEW.calendar_id, NEW.day, NEW.name, NEW.added_by, NEW.added_by_user_id,
        NEW.added_at)
       IS DISTINCT FROM
       (OLD.id, OLD.calendar_id, OLD.day, OLD.name, OLD.added_by, OLD.added_by_user_id,
        OLD.added_at) THEN
        RAISE EXCEPTION 'a holiday cannot be rewritten'
            USING ERRCODE = 'restrict_violation';
    END IF;
    RETURN NEW;
END;
$$
"""

KEYED_FUNCTION = """
CREATE FUNCTION baluarte_%TABLE%_transition() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION '%WHAT% cannot be deleted; archive them instead'
            USING ERRCODE = 'restrict_violation';
    END IF;
    IF (NEW.id, NEW.%KEY%, NEW.created_by, NEW.created_at)
       IS DISTINCT FROM (OLD.id, OLD.%KEY%, OLD.created_by, OLD.created_at) THEN
        RAISE EXCEPTION 'only the name of %ONE% and whether it is archived can change'
            USING ERRCODE = 'restrict_violation';
    END IF;
    RETURN NEW;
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


def _trigger(table: str, function: str, **values: str) -> None:
    body = function.replace("%TABLE%", table)
    for key, value in values.items():
        body = body.replace(f"%{key}%", value)
    op.execute(body)
    op.execute(
        f"CREATE TRIGGER {table}_transition BEFORE UPDATE OR DELETE ON {table} "
        f"FOR EACH ROW EXECUTE FUNCTION baluarte_{table}_transition()"
    )


def upgrade() -> None:
    op.create_table(
        "time_period",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("week_starts_on", sa.SmallInteger()),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("reason", sa.Text()),
        *_who("set"),
        sa.CheckConstraint(
            "kind IN ('weekly', 'monthly')", name=op.f("ck_time_period_kind_allowed")
        ),
        sa.CheckConstraint(
            "(kind = 'weekly') = (week_starts_on IS NOT NULL) "
            "AND (week_starts_on IS NULL OR week_starts_on BETWEEN 1 AND 7)",
            name=op.f("ck_time_period_week_start"),
        ),
        sa.CheckConstraint(
            "CASE WHEN kind = 'monthly' THEN extract(day FROM effective_from) = 1 "
            "ELSE extract(isodow FROM effective_from) = week_starts_on END",
            name=op.f("ck_time_period_starts_a_period"),
        ),
    )
    op.create_index(op.f("ix_time_period_effective_from"), "time_period", ["effective_from"])

    op.create_table(
        "work_schedule",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("name", sa.Text(), nullable=False),
        *[sa.Column(f"{d}_minutes", sa.Integer(), nullable=False) for d in DAYS],
        sa.Column("archived_at", sa.DateTime(timezone=True)),
        *_who("created"),
        sa.CheckConstraint(
            "length(name) BETWEEN 1 AND 100", name=op.f("ck_work_schedule_name_length")
        ),
        sa.CheckConstraint(
            " AND ".join(f"{d}_minutes BETWEEN 0 AND 1440" for d in DAYS),
            name=op.f("ck_work_schedule_minutes_range"),
        ),
    )
    columns = ("id", "name", *(f"{d}_minutes" for d in DAYS), "created_by", "created_at")
    _trigger(
        "work_schedule",
        SCHEDULE_FUNCTION,
        NEW=", ".join(f"NEW.{c}" for c in columns),
        OLD=", ".join(f"OLD.{c}" for c in columns),
    )

    op.create_table(
        "holiday_calendar",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True)),
        *_who("created"),
        sa.CheckConstraint(
            "length(name) BETWEEN 1 AND 100", name=op.f("ck_holiday_calendar_name_length")
        ),
    )
    _trigger(
        "holiday_calendar", KEYED_FUNCTION, WHAT="holiday calendars", ONE="a calendar", KEY="id"
    )

    op.create_table(
        "holiday",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "calendar_id", sa.BigInteger(), sa.ForeignKey("holiday_calendar.id"), nullable=False
        ),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        *_who("added"),
        sa.Column("removed_by", sa.Text()),
        sa.Column("removed_by_user_id", sa.BigInteger(), sa.ForeignKey("app_user.id")),
        sa.Column("removed_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("length(name) BETWEEN 1 AND 100", name=op.f("ck_holiday_name_length")),
        sa.CheckConstraint(
            "(removed_at IS NULL) = (removed_by IS NULL)", name=op.f("ck_holiday_removed_by_whom")
        ),
    )
    op.create_index(
        "uq_holiday_open",
        "holiday",
        ["calendar_id", "day"],
        unique=True,
        postgresql_where=sa.text("removed_at IS NULL"),
    )
    _trigger("holiday", HOLIDAY_FUNCTION)

    leave_type = op.create_table(
        "leave_type",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("key", sa.Text(), nullable=False, unique=True),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("paid", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True)),
        *_who("created"),
        sa.CheckConstraint("key ~ '^[a-z][a-z0-9_]{0,39}$'", name=op.f("ck_leave_type_key_format")),
        sa.CheckConstraint(
            "length(name) BETWEEN 1 AND 100", name=op.f("ck_leave_type_name_length")
        ),
    )
    op.bulk_insert(
        leave_type,
        [
            {"key": "vacation", "name": "Vacation", "paid": True, "created_by": "system"},
            {"key": "sick", "name": "Sick leave", "paid": True, "created_by": "system"},
            {"key": "unpaid", "name": "Unpaid leave", "paid": False, "created_by": "system"},
        ],
    )
    _trigger("leave_type", KEYED_FUNCTION, WHAT="leave types", ONE="a leave type", KEY="key")

    op.create_table(
        "person_schedule",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("person_id", sa.BigInteger(), sa.ForeignKey("person.id"), nullable=False),
        sa.Column(
            "schedule_id", sa.BigInteger(), sa.ForeignKey("work_schedule.id"), nullable=False
        ),
        sa.Column("effective_from", sa.Date(), nullable=False),
        *_who("set"),
    )
    op.create_index(
        op.f("ix_person_schedule_person_id"), "person_schedule", ["person_id", "effective_from"]
    )

    op.create_table(
        "person_calendar",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("person_id", sa.BigInteger(), sa.ForeignKey("person.id"), nullable=False),
        # Null: from this date the person follows no holiday calendar.
        sa.Column("calendar_id", sa.BigInteger(), sa.ForeignKey("holiday_calendar.id")),
        sa.Column("effective_from", sa.Date(), nullable=False),
        *_who("set"),
    )
    op.create_index(
        op.f("ix_person_calendar_person_id"), "person_calendar", ["person_id", "effective_from"]
    )

    for table, what in (
        ("time_period", "timesheet periods"),
        ("person_schedule", "schedule assignments"),
        ("person_calendar", "calendar assignments"),
    ):
        _trigger(table, FIXED_FUNCTION, WHAT=what)


def downgrade() -> None:
    for table in (
        "person_calendar",
        "person_schedule",
        "leave_type",
        "holiday",
        "holiday_calendar",
        "work_schedule",
        "time_period",
    ):
        op.execute(f"DROP TRIGGER {table}_transition ON {table}")
        op.execute(f"DROP FUNCTION baluarte_{table}_transition()")
        op.drop_table(table)
