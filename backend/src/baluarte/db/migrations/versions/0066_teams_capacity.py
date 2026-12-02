"""Teams, capacity and allocations (roadmap M18.4, docs/PORTFOLIO.md).

- ``team``: named sets of people with a lead. Archived, never deleted.
- ``team_member``: dated membership. Ended once, never deleted.
- ``plan_allocation``: a planned share of a person or team for an initiative per month.
  Withdrawn, never deleted or rewritten.

Revision ID: 0066
Revises: 0065
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0066"
down_revision: str | None = "0065"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TEAM_FUNCTION = """
CREATE FUNCTION baluarte_team_keep() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'teams cannot be deleted; archive them instead'
            USING ERRCODE = 'restrict_violation';
    END IF;
    IF (NEW.id, NEW.created_by, NEW.created_by_user_id, NEW.created_at)
       IS DISTINCT FROM (OLD.id, OLD.created_by, OLD.created_by_user_id, OLD.created_at) THEN
        RAISE EXCEPTION 'a team keeps its creator'
            USING ERRCODE = 'restrict_violation';
    END IF;
    RETURN NEW;
END;
$$
"""

MEMBER_FUNCTION = """
CREATE FUNCTION baluarte_team_member_transition() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'memberships cannot be deleted; end them instead'
            USING ERRCODE = 'restrict_violation';
    END IF;
    IF OLD.ended_at IS NOT NULL OR NEW.ended_at IS NULL OR NEW.end_on IS NULL THEN
        RAISE EXCEPTION 'only an open membership can be ended, once'
            USING ERRCODE = 'restrict_violation';
    END IF;
    IF (NEW.id, NEW.team_id, NEW.person_id, NEW.start_on, NEW.created_by,
        NEW.created_by_user_id, NEW.created_at)
       IS DISTINCT FROM
       (OLD.id, OLD.team_id, OLD.person_id, OLD.start_on, OLD.created_by,
        OLD.created_by_user_id, OLD.created_at) THEN
        RAISE EXCEPTION 'a membership cannot be rewritten'
            USING ERRCODE = 'restrict_violation';
    END IF;
    RETURN NEW;
END;
$$
"""

ALLOCATION_FUNCTION = """
CREATE FUNCTION baluarte_plan_allocation_transition() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'allocations cannot be deleted; withdraw them instead'
            USING ERRCODE = 'restrict_violation';
    END IF;
    IF OLD.withdrawn_at IS NOT NULL OR NEW.withdrawn_at IS NULL THEN
        RAISE EXCEPTION 'only a current allocation can be withdrawn, once'
            USING ERRCODE = 'restrict_violation';
    END IF;
    IF (NEW.id, NEW.item_id, NEW.month, NEW.person_id, NEW.team_id, NEW.percent, NEW.reason,
        NEW.created_by, NEW.created_by_user_id, NEW.created_at)
       IS DISTINCT FROM
       (OLD.id, OLD.item_id, OLD.month, OLD.person_id, OLD.team_id, OLD.percent, OLD.reason,
        OLD.created_by, OLD.created_by_user_id, OLD.created_at) THEN
        RAISE EXCEPTION 'an allocation cannot be rewritten; withdraw it and add another'
            USING ERRCODE = 'restrict_violation';
    END IF;
    RETURN NEW;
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


def _trigger(table: str, name: str, function: str) -> None:
    op.execute(
        f"CREATE TRIGGER {name} BEFORE UPDATE OR DELETE ON {table} "
        f"FOR EACH ROW EXECUTE FUNCTION {function}()"
    )


def upgrade() -> None:
    op.execute(TEAM_FUNCTION)
    op.execute(MEMBER_FUNCTION)
    op.execute(ALLOCATION_FUNCTION)

    op.create_table(
        "team",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("lead_person_id", sa.BigInteger(), sa.ForeignKey("person.id")),
        sa.Column("archived_at", sa.DateTime(timezone=True)),
        *_created(),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("length(name) BETWEEN 1 AND 100", name=op.f("ck_team_name_length")),
    )
    op.create_index("uq_team_name", "team", [sa.text("lower(name)")], unique=True)
    _trigger("team", "team_keep", "baluarte_team_keep")

    op.create_table(
        "team_member",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("team_id", sa.BigInteger(), sa.ForeignKey("team.id"), nullable=False),
        sa.Column("person_id", sa.BigInteger(), sa.ForeignKey("person.id"), nullable=False),
        sa.Column("start_on", sa.Date(), nullable=False),
        sa.Column("end_on", sa.Date()),
        *_created(),
        sa.Column("ended_by", sa.Text()),
        sa.Column("ended_by_user_id", sa.BigInteger(), sa.ForeignKey("app_user.id")),
        sa.Column("ended_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint(
            "end_on IS NULL OR end_on >= start_on - 1",
            name=op.f("ck_team_member_dates_in_order"),
        ),
    )
    op.create_index("ix_team_member_team_person", "team_member", ["team_id", "person_id"])
    op.create_index("ix_team_member_person", "team_member", ["person_id"])
    _trigger("team_member", "team_member_transition", "baluarte_team_member_transition")

    op.create_table(
        "plan_allocation",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("item_id", sa.BigInteger(), sa.ForeignKey("plan_item.id"), nullable=False),
        sa.Column("month", sa.Date(), nullable=False),
        sa.Column("person_id", sa.BigInteger(), sa.ForeignKey("person.id")),
        sa.Column("team_id", sa.BigInteger(), sa.ForeignKey("team.id")),
        sa.Column("percent", sa.Integer(), nullable=False),
        sa.Column("reason", sa.Text()),
        *_created(),
        sa.Column("withdrawn_by", sa.Text()),
        sa.Column("withdrawn_by_user_id", sa.BigInteger(), sa.ForeignKey("app_user.id")),
        sa.Column("withdrawn_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint(
            "(person_id IS NULL) <> (team_id IS NULL)",
            name=op.f("ck_plan_allocation_person_or_team"),
        ),
        sa.CheckConstraint(
            "percent > 0 AND percent <= 100", name=op.f("ck_plan_allocation_percent_range")
        ),
        sa.CheckConstraint(
            "extract(day FROM month) = 1", name=op.f("ck_plan_allocation_first_of_month")
        ),
        sa.CheckConstraint(
            "(withdrawn_at IS NULL) = (withdrawn_by IS NULL)",
            name=op.f("ck_plan_allocation_withdrawn_by_whom"),
        ),
        sa.CheckConstraint(
            "reason IS NULL OR length(reason) <= 2000",
            name=op.f("ck_plan_allocation_reason_length"),
        ),
    )
    op.create_index(op.f("ix_plan_allocation_item_id"), "plan_allocation", ["item_id"])
    op.create_index("ix_plan_allocation_month", "plan_allocation", ["month"])
    op.create_index(
        "uq_plan_allocation_current",
        "plan_allocation",
        ["item_id", "month", sa.text("coalesce(person_id, 0)"), sa.text("coalesce(team_id, 0)")],
        unique=True,
        postgresql_where=sa.text("withdrawn_at IS NULL"),
    )
    _trigger("plan_allocation", "plan_allocation_transition", "baluarte_plan_allocation_transition")


def downgrade() -> None:
    op.execute("DROP TRIGGER plan_allocation_transition ON plan_allocation")
    op.drop_table("plan_allocation")
    op.execute("DROP TRIGGER team_member_transition ON team_member")
    op.drop_table("team_member")
    op.execute("DROP TRIGGER team_keep ON team")
    op.drop_table("team")
    op.execute("DROP FUNCTION baluarte_plan_allocation_transition()")
    op.execute("DROP FUNCTION baluarte_team_member_transition()")
    op.execute("DROP FUNCTION baluarte_team_keep()")
