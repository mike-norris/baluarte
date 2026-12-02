"""Links from plans to provider work (roadmap M18.2, docs/PORTFOLIO.md#links-to-provider-work-m182).

``plan_link``: a GitLab or GitHub project, epic, issue or merge or pull request linked to an
initiative or milestone, effective-dated. One open link per work item and scope. Ended once,
never deleted (trigger).

Revision ID: 0064
Revises: 0063
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0064"
down_revision: str | None = "0063"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FUNCTION = """
CREATE FUNCTION baluarte_plan_link_transition() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'links cannot be deleted; end them instead'
            USING ERRCODE = 'restrict_violation';
    END IF;
    IF OLD.ended_at IS NOT NULL OR NEW.ended_at IS NULL THEN
        RAISE EXCEPTION 'only an open link can be ended, once'
            USING ERRCODE = 'restrict_violation';
    END IF;
    IF (NEW.id, NEW.item_id, NEW.scope, NEW.target_kind, NEW.target_key, NEW.instance_id,
        NEW.project_id, NEW.group_id, NEW.iid, NEW.reference, NEW.effective_from, NEW.reason,
        NEW.created_by, NEW.created_by_user_id, NEW.created_at)
       IS DISTINCT FROM
       (OLD.id, OLD.item_id, OLD.scope, OLD.target_kind, OLD.target_key, OLD.instance_id,
        OLD.project_id, OLD.group_id, OLD.iid, OLD.reference, OLD.effective_from, OLD.reason,
        OLD.created_by, OLD.created_by_user_id, OLD.created_at) THEN
        RAISE EXCEPTION 'a link cannot be rewritten'
            USING ERRCODE = 'restrict_violation';
    END IF;
    RETURN NEW;
END;
$$
"""


def upgrade() -> None:
    op.create_table(
        "plan_link",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("item_id", sa.BigInteger(), sa.ForeignKey("plan_item.id"), nullable=False),
        sa.Column("scope", sa.Text(), nullable=False),
        sa.Column("target_kind", sa.Text(), nullable=False),
        sa.Column("target_key", sa.Text(), nullable=False),
        sa.Column(
            "instance_id", sa.BigInteger(), sa.ForeignKey("gitlab_instance.id"), nullable=False
        ),
        sa.Column("project_id", sa.BigInteger(), sa.ForeignKey("gitlab_project.id")),
        sa.Column("group_id", sa.BigInteger(), sa.ForeignKey("gitlab_group.id")),
        sa.Column("iid", sa.BigInteger()),
        sa.Column("reference", sa.Text(), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_to", sa.Date()),
        sa.Column("reason", sa.Text()),
        sa.Column("created_by", sa.Text(), nullable=False),
        sa.Column("created_by_user_id", sa.BigInteger(), sa.ForeignKey("app_user.id")),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("ended_by", sa.Text()),
        sa.Column("ended_by_user_id", sa.BigInteger(), sa.ForeignKey("app_user.id")),
        sa.Column("ended_at", sa.DateTime(timezone=True)),
        sa.Column("end_reason", sa.Text()),
        sa.CheckConstraint(
            "scope IN ('initiative', 'milestone')", name=op.f("ck_plan_link_scope_allowed")
        ),
        sa.CheckConstraint(
            "target_kind IN ('project', 'epic', 'issue', 'merge_request')",
            name=op.f("ck_plan_link_target_kind_allowed"),
        ),
        sa.CheckConstraint(
            "effective_to IS NULL OR effective_to >= effective_from - 1",
            name=op.f("ck_plan_link_dates_in_order"),
        ),
        sa.CheckConstraint(
            "(ended_at IS NULL) = (ended_by IS NULL)"
            " AND (ended_at IS NULL) = (effective_to IS NULL)",
            name=op.f("ck_plan_link_ended_by_whom"),
        ),
        sa.CheckConstraint(
            "reason IS NULL OR length(reason) <= 2000", name=op.f("ck_plan_link_reason_length")
        ),
        sa.CheckConstraint(
            "end_reason IS NULL OR length(end_reason) <= 2000",
            name=op.f("ck_plan_link_end_reason_length"),
        ),
    )
    op.create_index(op.f("ix_plan_link_item_id"), "plan_link", ["item_id"])
    op.create_index("ix_plan_link_target_key", "plan_link", ["target_key"])
    op.create_index(
        "uq_plan_link_open",
        "plan_link",
        ["scope", "target_key"],
        unique=True,
        postgresql_where=sa.text("ended_at IS NULL"),
    )
    op.execute(FUNCTION)
    op.execute(
        "CREATE TRIGGER plan_link_transition BEFORE UPDATE OR DELETE ON plan_link "
        "FOR EACH ROW EXECUTE FUNCTION baluarte_plan_link_transition()"
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER plan_link_transition ON plan_link")
    op.execute("DROP FUNCTION baluarte_plan_link_transition()")
    op.drop_table("plan_link")
