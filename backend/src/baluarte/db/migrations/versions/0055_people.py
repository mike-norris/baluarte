"""People for time capture (roadmap M16.1, docs/TIME_CAPTURE.md#people-m161).

- ``app_user.username``: the sign-in's ``preferred_username`` claim, kept current at each
  sign-in, so a link to a provider username can be suggested. Never linked by itself.
- ``person``: someone whose time is recorded, linked to one Baluarte user or none, with a time
  zone. Deployment-wide, like the timesheet period. Never deleted; deactivated instead.
- ``person_identity``: a provider username on a connection, confirmed by an administrator. Only
  an open link may be ended, once; one open link per connection and username (any case).
- ``person_source``: the source of record for a person's issue time from a date: ``provider``
  (imported logs count) or ``baluarte`` (native entries count). Append-only; the latest row on or
  before a date is in force.
- ``person_approver``: a person's time approver, ``primary`` or ``backup``, with history. Only an
  open assignment may be ended, once; one open assignment per person and role.

Revision ID: 0055
Revises: 0054
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0055"
down_revision: str | None = "0054"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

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

FIXED_FUNCTION = """
CREATE FUNCTION baluarte_%TABLE%_transition() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION '%WHAT% cannot be changed or deleted; add a newer one'
        USING ERRCODE = 'restrict_violation';
END;
$$
"""

PERSON_FUNCTION = """
CREATE FUNCTION baluarte_person_transition() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'people cannot be deleted; deactivate them instead'
            USING ERRCODE = 'restrict_violation';
    END IF;
    IF (NEW.id, NEW.created_by, NEW.created_by_user_id, NEW.created_at)
       IS DISTINCT FROM (OLD.id, OLD.created_by, OLD.created_by_user_id, OLD.created_at) THEN
        RAISE EXCEPTION 'who created a person and when cannot change'
            USING ERRCODE = 'restrict_violation';
    END IF;
    RETURN NEW;
END;
$$
"""

IDENTITY_COLUMNS = (
    "id",
    "person_id",
    "instance_id",
    "username",
    "confirmed_by",
    "confirmed_by_user_id",
    "confirmed_at",
)
APPROVER_COLUMNS = (
    "id",
    "person_id",
    "approver_user_id",
    "role",
    "assigned_by",
    "assigned_by_user_id",
    "assigned_at",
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
    op.add_column("app_user", sa.Column("username", sa.Text()))

    op.create_table(
        "person",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("user_id", sa.BigInteger(), sa.ForeignKey("app_user.id")),
        sa.Column("display_name", sa.Text(), nullable=False),
        sa.Column("time_zone", sa.Text(), server_default="UTC", nullable=False),
        sa.Column("active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        *_who("created"),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "length(display_name) BETWEEN 1 AND 200", name=op.f("ck_person_display_name_length")
        ),
    )
    op.create_index(op.f("uq_person_user_id"), "person", ["user_id"], unique=True)
    _trigger("person", PERSON_FUNCTION)

    op.create_table(
        "person_identity",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("person_id", sa.BigInteger(), sa.ForeignKey("person.id"), nullable=False),
        sa.Column(
            "instance_id", sa.BigInteger(), sa.ForeignKey("gitlab_instance.id"), nullable=False
        ),
        sa.Column("username", sa.Text(), nullable=False),
        *_who("confirmed"),
        *_ended(),
        sa.CheckConstraint(
            "length(username) BETWEEN 1 AND 255", name=op.f("ck_person_identity_username_length")
        ),
        sa.CheckConstraint(
            "(ended_at IS NULL) = (ended_by IS NULL)", name=op.f("ck_person_identity_ended_by_whom")
        ),
    )
    op.create_index(op.f("ix_person_identity_person_id"), "person_identity", ["person_id"])
    op.create_index(
        "uq_person_identity_open",
        "person_identity",
        ["instance_id", sa.text("lower(username)")],
        unique=True,
        postgresql_where=sa.text("ended_at IS NULL"),
    )
    _end_only("person_identity", "provider links", "provider link", IDENTITY_COLUMNS)

    op.create_table(
        "person_source",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("person_id", sa.BigInteger(), sa.ForeignKey("person.id"), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("reason", sa.Text()),
        *_who("set"),
        sa.CheckConstraint(
            "source IN ('provider', 'baluarte')", name=op.f("ck_person_source_source_allowed")
        ),
    )
    op.create_index(
        op.f("ix_person_source_person_id"), "person_source", ["person_id", "effective_from"]
    )
    _trigger("person_source", FIXED_FUNCTION, WHAT="sources of record")

    op.create_table(
        "person_approver",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("person_id", sa.BigInteger(), sa.ForeignKey("person.id"), nullable=False),
        sa.Column(
            "approver_user_id", sa.BigInteger(), sa.ForeignKey("app_user.id"), nullable=False
        ),
        sa.Column("role", sa.Text(), nullable=False),
        *_who("assigned"),
        *_ended(),
        sa.CheckConstraint(
            "role IN ('primary', 'backup')", name=op.f("ck_person_approver_role_allowed")
        ),
        sa.CheckConstraint(
            "(ended_at IS NULL) = (ended_by IS NULL)", name=op.f("ck_person_approver_ended_by_whom")
        ),
    )
    op.create_index(op.f("ix_person_approver_person_id"), "person_approver", ["person_id"])
    op.create_index(
        op.f("ix_person_approver_approver_user_id"), "person_approver", ["approver_user_id"]
    )
    op.create_index(
        "uq_person_approver_open",
        "person_approver",
        ["person_id", "role"],
        unique=True,
        postgresql_where=sa.text("ended_at IS NULL"),
    )
    _end_only("person_approver", "approver assignments", "approver assignment", APPROVER_COLUMNS)


def downgrade() -> None:
    for table in ("person_approver", "person_source", "person_identity", "person"):
        op.execute(f"DROP TRIGGER {table}_transition ON {table}")
        op.execute(f"DROP FUNCTION baluarte_{table}_transition()")
        op.drop_table(table)
    op.drop_column("app_user", "username")
