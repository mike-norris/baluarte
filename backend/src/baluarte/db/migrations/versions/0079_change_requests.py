"""Change requests.

A change asked of an administrator, saved from Changes to request, with the findings it clears
and how it was sent; set done by an evaluation once none of its findings is open (M27.2,
ADR-0030).

Revision ID: 0079
Revises: 0078
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0079"
down_revision: str | None = "0078"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _user(column: str, nullable: bool = True) -> sa.Column[int]:
    return sa.Column(
        column,
        sa.BigInteger(),
        sa.ForeignKey("app_user.id", name=op.f(f"fk_change_request_{column}_app_user")),
        nullable=nullable,
    )


def upgrade() -> None:
    op.create_table(
        "change_request",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "workspace_id",
            sa.BigInteger(),
            sa.ForeignKey("workspace.id", name=op.f("fk_change_request_workspace_id_workspace")),
            nullable=False,
        ),
        sa.Column(
            "instance_id",
            sa.BigInteger(),
            sa.ForeignKey(
                "gitlab_instance.id", name=op.f("fk_change_request_instance_id_gitlab_instance")
            ),
            nullable=False,
        ),
        sa.Column("key", sa.Text(), nullable=False),
        sa.Column("change", sa.Text(), nullable=False),
        sa.Column("who", sa.Text(), nullable=False),
        sa.Column("who_scope", sa.Text(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("severity", sa.Text(), nullable=False),
        sa.Column("clears_on", sa.Date()),
        sa.Column("state", sa.Text(), server_default="open", nullable=False),
        _user("created_by_user_id", nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("sent_via", sa.Text()),
        _user("sent_by_user_id"),
        sa.Column("sent_at", sa.DateTime(timezone=True)),
        sa.Column("issue_url", sa.Text()),
        sa.Column("done_at", sa.DateTime(timezone=True)),
        _user("withdrawn_by_user_id"),
        sa.Column("withdrawn_at", sa.DateTime(timezone=True)),
        sa.Column("withdraw_note", sa.Text()),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_change_request")),
        sa.CheckConstraint(
            "kind IN ('setting', 'past_activity')", name=op.f("ck_change_request_kind_allowed")
        ),
        sa.CheckConstraint(
            "state IN ('open', 'sent', 'done', 'withdrawn')",
            name=op.f("ck_change_request_state_allowed"),
        ),
        sa.CheckConstraint(
            "sent_via IN ('text', 'export', 'gitlab_issue', 'github_issue')",
            name=op.f("ck_change_request_sent_via_allowed"),
        ),
        sa.CheckConstraint(
            "(sent_via IS NULL) = (sent_at IS NULL)", name=op.f("ck_change_request_sent_complete")
        ),
        sa.CheckConstraint(
            "state <> 'sent' OR sent_at IS NOT NULL", name=op.f("ck_change_request_sent_has_time")
        ),
        sa.CheckConstraint(
            "(state = 'done') = (done_at IS NOT NULL)", name=op.f("ck_change_request_done_has_time")
        ),
        sa.CheckConstraint(
            "(state = 'withdrawn') = (withdrawn_at IS NOT NULL)"
            " AND (withdrawn_at IS NULL) = (withdrawn_by_user_id IS NULL)",
            name=op.f("ck_change_request_withdrawn_complete"),
        ),
    )
    op.create_index(op.f("ix_change_request_workspace_id"), "change_request", ["workspace_id"])
    op.create_index(op.f("ix_change_request_instance_id"), "change_request", ["instance_id"])
    op.create_index(
        "uq_change_request_active",
        "change_request",
        ["instance_id", "key"],
        unique=True,
        postgresql_where=sa.text("state IN ('open', 'sent')"),
    )
    op.create_table(
        "change_request_finding",
        sa.Column(
            "request_id",
            sa.BigInteger(),
            sa.ForeignKey(
                "change_request.id",
                name=op.f("fk_change_request_finding_request_id_change_request"),
                ondelete="CASCADE",
            ),
            nullable=False,
        ),
        sa.Column(
            "finding_id",
            sa.BigInteger(),
            sa.ForeignKey("finding.id", name=op.f("fk_change_request_finding_finding_id_finding")),
            nullable=False,
        ),
        sa.Column("place", sa.Text(), nullable=False),
        sa.Column("url", sa.Text()),
        sa.Column("detail", sa.Text()),
        sa.Column("clears_on", sa.Date()),
        sa.PrimaryKeyConstraint("request_id", "finding_id", name=op.f("pk_change_request_finding")),
    )
    op.create_index(
        op.f("ix_change_request_finding_finding_id"), "change_request_finding", ["finding_id"]
    )


def downgrade() -> None:
    op.drop_table("change_request_finding")
    op.drop_table("change_request")
