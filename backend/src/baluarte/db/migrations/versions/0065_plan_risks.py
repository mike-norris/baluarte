"""Dependencies, risks, assumptions and delivery status (roadmap M18.3, docs/PORTFOLIO.md).

- ``plan_dependency``: between initiatives and milestones, ``blocks`` or ``relates``. Ended once,
  never deleted.
- ``plan_risk`` and ``plan_assumption``: never deleted; changes kept in ``plan_record_change``
  (append-only).
- ``plan_status``: a manager's delivery status reports. Append-only.

Revision ID: 0065
Revises: 0064
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0065"
down_revision: str | None = "0064"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DEPENDENCY_FUNCTION = """
CREATE FUNCTION baluarte_plan_dependency_transition() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'dependencies cannot be deleted; end them instead'
            USING ERRCODE = 'restrict_violation';
    END IF;
    IF OLD.ended_at IS NOT NULL OR NEW.ended_at IS NULL THEN
        RAISE EXCEPTION 'only an open dependency can be ended, once'
            USING ERRCODE = 'restrict_violation';
    END IF;
    IF (NEW.id, NEW.item_id, NEW.depends_on_id, NEW.kind, NEW.reason, NEW.created_by,
        NEW.created_by_user_id, NEW.created_at)
       IS DISTINCT FROM
       (OLD.id, OLD.item_id, OLD.depends_on_id, OLD.kind, OLD.reason, OLD.created_by,
        OLD.created_by_user_id, OLD.created_at) THEN
        RAISE EXCEPTION 'a dependency cannot be rewritten'
            USING ERRCODE = 'restrict_violation';
    END IF;
    RETURN NEW;
END;
$$
"""

KEEP_FUNCTION = """
CREATE FUNCTION baluarte_plan_record_keep() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'risks and assumptions cannot be deleted; close them instead'
            USING ERRCODE = 'restrict_violation';
    END IF;
    IF (NEW.id, NEW.item_id, NEW.created_by, NEW.created_by_user_id, NEW.created_at)
       IS DISTINCT FROM
       (OLD.id, OLD.item_id, OLD.created_by, OLD.created_by_user_id, OLD.created_at) THEN
        RAISE EXCEPTION 'a risk or assumption keeps its item and creator'
            USING ERRCODE = 'restrict_violation';
    END IF;
    RETURN NEW;
END;
$$
"""

APPEND_ONLY = """
CREATE FUNCTION baluarte_plan_append_only() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION '% rows cannot be changed or deleted', TG_TABLE_NAME
        USING ERRCODE = 'restrict_violation';
END;
$$
"""


def _created() -> list[sa.Column]:  # type: ignore[type-arg]
    return [
        sa.Column("created_by", sa.Text(), nullable=False),
        sa.Column("created_by_user_id", sa.BigInteger(), sa.ForeignKey("app_user.id")),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    ]


def _item() -> sa.Column:  # type: ignore[type-arg]
    return sa.Column("item_id", sa.BigInteger(), sa.ForeignKey("plan_item.id"), nullable=False)


def _trigger(table: str, function: str) -> None:
    op.execute(
        f"CREATE TRIGGER {table}_transition BEFORE UPDATE OR DELETE ON {table} "
        f"FOR EACH ROW EXECUTE FUNCTION {function}()"
    )


def upgrade() -> None:
    op.execute(DEPENDENCY_FUNCTION)
    op.execute(KEEP_FUNCTION)
    op.execute(APPEND_ONLY)

    op.create_table(
        "plan_dependency",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        _item(),
        sa.Column("depends_on_id", sa.BigInteger(), sa.ForeignKey("plan_item.id"), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text()),
        *_created(),
        sa.Column("ended_by", sa.Text()),
        sa.Column("ended_by_user_id", sa.BigInteger(), sa.ForeignKey("app_user.id")),
        sa.Column("ended_at", sa.DateTime(timezone=True)),
        sa.Column("end_reason", sa.Text()),
        sa.CheckConstraint(
            "kind IN ('blocks', 'relates')", name=op.f("ck_plan_dependency_kind_allowed")
        ),
        sa.CheckConstraint("item_id <> depends_on_id", name=op.f("ck_plan_dependency_not_itself")),
        sa.CheckConstraint(
            "(ended_at IS NULL) = (ended_by IS NULL)", name=op.f("ck_plan_dependency_ended_by_whom")
        ),
        sa.CheckConstraint(
            "reason IS NULL OR length(reason) <= 2000",
            name=op.f("ck_plan_dependency_reason_length"),
        ),
        sa.CheckConstraint(
            "end_reason IS NULL OR length(end_reason) <= 2000",
            name=op.f("ck_plan_dependency_end_reason_length"),
        ),
    )
    op.create_index(op.f("ix_plan_dependency_item_id"), "plan_dependency", ["item_id"])
    op.create_index(op.f("ix_plan_dependency_depends_on_id"), "plan_dependency", ["depends_on_id"])
    op.create_index(
        "uq_plan_dependency_open",
        "plan_dependency",
        ["item_id", "depends_on_id"],
        unique=True,
        postgresql_where=sa.text("ended_at IS NULL"),
    )
    _trigger("plan_dependency", "baluarte_plan_dependency_transition")

    op.create_table(
        "plan_risk",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        _item(),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("owner_user_id", sa.BigInteger(), sa.ForeignKey("app_user.id")),
        sa.Column("likelihood", sa.Text(), nullable=False),
        sa.Column("impact", sa.Text(), nullable=False),
        sa.Column("mitigation", sa.Text()),
        sa.Column("state", sa.Text(), server_default="open", nullable=False),
        sa.Column("state_reason", sa.Text()),
        sa.Column("review_on", sa.Date()),
        *_created(),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "likelihood IN ('low', 'medium', 'high')",
            name=op.f("ck_plan_risk_likelihood_allowed"),
        ),
        sa.CheckConstraint(
            "impact IN ('low', 'medium', 'high')", name=op.f("ck_plan_risk_impact_allowed")
        ),
        sa.CheckConstraint(
            "state IN ('open', 'mitigated', 'accepted', 'closed')",
            name=op.f("ck_plan_risk_state_allowed"),
        ),
        sa.CheckConstraint(
            "length(title) BETWEEN 1 AND 200", name=op.f("ck_plan_risk_title_length")
        ),
        sa.CheckConstraint(
            "mitigation IS NULL OR length(mitigation) <= 10000",
            name=op.f("ck_plan_risk_mitigation_length"),
        ),
        sa.CheckConstraint(
            "state <> 'accepted' OR state_reason IS NOT NULL",
            name=op.f("ck_plan_risk_accepted_with_reason"),
        ),
        sa.CheckConstraint(
            "state_reason IS NULL OR length(state_reason) <= 2000",
            name=op.f("ck_plan_risk_state_reason_length"),
        ),
    )
    op.create_index(op.f("ix_plan_risk_item_id"), "plan_risk", ["item_id"])
    _trigger("plan_risk", "baluarte_plan_record_keep")

    op.create_table(
        "plan_assumption",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        _item(),
        sa.Column("statement", sa.Text(), nullable=False),
        sa.Column("owner_user_id", sa.BigInteger(), sa.ForeignKey("app_user.id")),
        sa.Column("check_by", sa.Date()),
        sa.Column("state", sa.Text(), server_default="open", nullable=False),
        *_created(),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "state IN ('open', 'held', 'broken')", name=op.f("ck_plan_assumption_state_allowed")
        ),
        sa.CheckConstraint(
            "length(statement) BETWEEN 1 AND 2000",
            name=op.f("ck_plan_assumption_statement_length"),
        ),
    )
    op.create_index(op.f("ix_plan_assumption_item_id"), "plan_assumption", ["item_id"])
    _trigger("plan_assumption", "baluarte_plan_record_keep")

    op.create_table(
        "plan_record_change",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("record_type", sa.Text(), nullable=False),
        sa.Column("record_id", sa.BigInteger(), nullable=False),
        sa.Column("field", sa.Text(), nullable=False),
        sa.Column("before", postgresql.JSONB()),
        sa.Column("after", postgresql.JSONB()),
        sa.Column("reason", sa.Text()),
        sa.Column("changed_by", sa.Text(), nullable=False),
        sa.Column("changed_by_user_id", sa.BigInteger(), sa.ForeignKey("app_user.id")),
        sa.Column(
            "changed_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "record_type IN ('risk', 'assumption')",
            name=op.f("ck_plan_record_change_record_type_allowed"),
        ),
        sa.CheckConstraint(
            "reason IS NULL OR length(reason) <= 2000",
            name=op.f("ck_plan_record_change_reason_length"),
        ),
    )
    op.create_index(
        "ix_plan_record_change_record", "plan_record_change", ["record_type", "record_id"]
    )
    _trigger("plan_record_change", "baluarte_plan_append_only")

    op.create_table(
        "plan_status",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        _item(),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("note", sa.Text()),
        sa.Column("reported_by", sa.Text(), nullable=False),
        sa.Column("reported_by_user_id", sa.BigInteger(), sa.ForeignKey("app_user.id")),
        sa.Column(
            "reported_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "status IN ('on_track', 'at_risk', 'off_track')",
            name=op.f("ck_plan_status_status_allowed"),
        ),
        sa.CheckConstraint(
            "note IS NULL OR length(note) <= 2000", name=op.f("ck_plan_status_note_length")
        ),
    )
    op.create_index("ix_plan_status_item_reported", "plan_status", ["item_id", "reported_at"])
    _trigger("plan_status", "baluarte_plan_append_only")


def downgrade() -> None:
    for table in (
        "plan_status",
        "plan_record_change",
        "plan_assumption",
        "plan_risk",
        "plan_dependency",
    ):
        op.execute(f"DROP TRIGGER {table}_transition ON {table}")
        op.drop_table(table)
    op.execute("DROP FUNCTION baluarte_plan_append_only()")
    op.execute("DROP FUNCTION baluarte_plan_record_keep()")
    op.execute("DROP FUNCTION baluarte_plan_dependency_transition()")
