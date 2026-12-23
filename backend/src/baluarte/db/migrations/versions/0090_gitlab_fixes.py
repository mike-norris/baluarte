"""The "Fix in GitLab" list: corrections approvers ask for, and the checks a person's *Done in
GitLab* starts (M29.4, ADR-0032).

- ``gitlab_time_correction``: what an approver asks GitLab to show for a person on an issue or
  merge request on a day; confirmed by a collection, or withdrawn.
- ``gitlab_fix_check``: a person said an item is done in GitLab; a collection of its projects
  confirms it or reopens it.
- ``collection_run.kind`` allows ``time_check``, a collection of some projects' time on request.

Revision ID: 0090
Revises: 0089
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ARRAY

revision: str = "0090"
down_revision: str | None = "0089"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

RUN_KINDS = (
    "capabilities",
    "groups",
    "projects",
    "security_policies",
    "changes",
    "labels",
    "time",
    "issues",
)


def _run_kinds(kinds: Sequence[str], validate: bool) -> None:
    op.drop_constraint(op.f("ck_collection_run_kind_allowed"), "collection_run", type_="check")
    allowed = ", ".join(f"'{kind}'" for kind in kinds)
    op.execute(
        "ALTER TABLE collection_run ADD CONSTRAINT ck_collection_run_kind_allowed "
        f"CHECK (kind IN ({allowed})){'' if validate else ' NOT VALID'}"
    )


def _fk(name: str, target: str, nullable: bool = True) -> sa.Column[int]:
    return sa.Column(name, sa.BigInteger(), sa.ForeignKey(target), nullable=nullable)


def upgrade() -> None:
    _run_kinds((*RUN_KINDS, "time_check"), validate=True)
    op.create_table(
        "gitlab_time_correction",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), primary_key=True),
        _fk("person_id", "person.id", nullable=False),
        _fk("project_id", "gitlab_project.id", nullable=False),
        sa.Column("item_kind", sa.Text(), nullable=False),
        sa.Column("item_iid", sa.BigInteger(), nullable=False),
        sa.Column("work_date", sa.Date(), nullable=False),
        sa.Column("minutes", sa.Integer(), nullable=False),
        sa.Column("note", sa.Text(), nullable=False),
        _fk("requested_by_user_id", "app_user.id"),
        sa.Column(
            "requested_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("withdrawn_at", sa.DateTime(timezone=True)),
        _fk("withdrawn_by_user_id", "app_user.id"),
        sa.Column("confirmed_at", sa.DateTime(timezone=True)),
        _fk("confirmed_run_id", "collection_run.id"),
        sa.CheckConstraint(
            "item_kind IN ('issue', 'merge_request')",
            name=op.f("ck_gitlab_time_correction_item_kind"),
        ),
        sa.CheckConstraint(
            "minutes BETWEEN 0 AND 1440", name=op.f("ck_gitlab_time_correction_minutes")
        ),
        sa.CheckConstraint(
            "withdrawn_at IS NULL OR confirmed_at IS NULL",
            name=op.f("ck_gitlab_time_correction_one_end"),
        ),
    )
    op.create_index("ix_gitlab_time_correction_person", "gitlab_time_correction", ["person_id"])
    op.create_table(
        "gitlab_fix_check",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), primary_key=True),
        _fk("person_id", "person.id", nullable=False),
        sa.Column("fix_key", sa.Text(), nullable=False),
        _fk("instance_id", "gitlab_instance.id", nullable=False),
        sa.Column("project_ids", ARRAY(sa.BigInteger()), nullable=False),
        sa.Column("read_from", sa.Date(), nullable=False),
        _fk("collection_job_id", "collection_job.id"),
        _fk("marked_by_user_id", "app_user.id"),
        sa.Column(
            "marked_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("outcome", sa.Text()),
        sa.Column("settled_at", sa.DateTime(timezone=True)),
        _fk("settled_run_id", "collection_run.id"),
        sa.CheckConstraint(
            "outcome IN ('confirmed', 'reopened')", name=op.f("ck_gitlab_fix_check_outcome")
        ),
        sa.CheckConstraint(
            "(outcome IS NULL) = (settled_at IS NULL)", name=op.f("ck_gitlab_fix_check_settled")
        ),
    )
    op.create_index("ix_gitlab_fix_check_person", "gitlab_fix_check", ["person_id", "fix_key"])
    op.create_index(
        "uq_gitlab_fix_check_open",
        "gitlab_fix_check",
        ["person_id", "fix_key", "instance_id"],
        unique=True,
        postgresql_where=sa.text("outcome IS NULL"),
    )


def downgrade() -> None:
    op.drop_index("uq_gitlab_fix_check_open", table_name="gitlab_fix_check")
    op.drop_index("ix_gitlab_fix_check_person", table_name="gitlab_fix_check")
    op.drop_table("gitlab_fix_check")
    op.drop_index("ix_gitlab_time_correction_person", table_name="gitlab_time_correction")
    op.drop_table("gitlab_time_correction")
    _run_kinds(RUN_KINDS, validate=False)
