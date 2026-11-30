"""Native time: entries, timers and work categories (roadmap M16.3, docs/TIME_CAPTURE.md).

- ``work_category``: kinds of work, seeded with development, review, meeting, support, training,
  administration and leave. ``needs_work_item`` says an entry must name what it is for;
  ``is_leave`` that it records leave of a type. The key never changes; never deleted.
- ``time_record``: time a person records in Baluarte, on a work date in their time zone, to the
  minute. What it is for is a project, an issue or merge request in one, an epic in a group, or
  nothing. Changed while open; removed by marking it, never deleted (trigger). Who made and last
  changed it is kept; each change is audited.
- ``time_timer``: a running timer, at most one per person. Stopping one writes an entry per local
  day it ran; a stopped timer never changes and is never deleted (trigger).

Revision ID: 0057
Revises: 0056
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0057"
down_revision: str | None = "0056"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TARGET_CHECK = (
    "(target_kind IS NULL AND project_id IS NULL AND group_id IS NULL AND item_iid IS NULL)"
    " OR (target_kind = 'project' AND project_id IS NOT NULL AND group_id IS NULL"
    " AND item_iid IS NULL)"
    " OR (target_kind IN ('issue', 'merge_request') AND project_id IS NOT NULL"
    " AND group_id IS NULL AND item_iid IS NOT NULL)"
    " OR (target_kind = 'epic' AND group_id IS NOT NULL AND project_id IS NULL"
    " AND item_iid IS NOT NULL)"
)

CATEGORY_FUNCTION = """
CREATE FUNCTION baluarte_work_category_transition() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'work categories cannot be deleted; archive them instead'
            USING ERRCODE = 'restrict_violation';
    END IF;
    IF (NEW.id, NEW.key, NEW.is_leave, NEW.created_by, NEW.created_at)
       IS DISTINCT FROM (OLD.id, OLD.key, OLD.is_leave, OLD.created_by, OLD.created_at) THEN
        RAISE EXCEPTION 'only the name of a work category, whether it needs a work item and '
            'whether it is archived can change'
            USING ERRCODE = 'restrict_violation';
    END IF;
    RETURN NEW;
END;
$$
"""

RECORD_FUNCTION = """
CREATE FUNCTION baluarte_time_record_transition() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'time records cannot be deleted; remove them instead'
            USING ERRCODE = 'restrict_violation';
    END IF;
    IF OLD.removed_at IS NOT NULL THEN
        RAISE EXCEPTION 'a removed time record cannot change'
            USING ERRCODE = 'restrict_violation';
    END IF;
    IF (NEW.id, NEW.person_id, NEW.source, NEW.timer_id, NEW.created_by, NEW.created_by_user_id,
        NEW.created_at)
       IS DISTINCT FROM
       (OLD.id, OLD.person_id, OLD.source, OLD.timer_id, OLD.created_by, OLD.created_by_user_id,
        OLD.created_at) THEN
        RAISE EXCEPTION 'whose time record it is and how it was made cannot change'
            USING ERRCODE = 'restrict_violation';
    END IF;
    RETURN NEW;
END;
$$
"""

TIMER_FUNCTION = """
CREATE FUNCTION baluarte_time_timer_transition() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'timers cannot be deleted' USING ERRCODE = 'restrict_violation';
    END IF;
    IF OLD.stopped_at IS NOT NULL OR NEW.stopped_at IS NULL THEN
        RAISE EXCEPTION 'a timer can only be stopped, once'
            USING ERRCODE = 'restrict_violation';
    END IF;
    IF (NEW.id, NEW.person_id, NEW.started_at, NEW.category_id, NEW.target_kind, NEW.project_id,
        NEW.group_id, NEW.item_iid, NEW.description, NEW.started_by_user_id)
       IS DISTINCT FROM
       (OLD.id, OLD.person_id, OLD.started_at, OLD.category_id, OLD.target_kind, OLD.project_id,
        OLD.group_id, OLD.item_iid, OLD.description, OLD.started_by_user_id) THEN
        RAISE EXCEPTION 'a timer cannot be rewritten' USING ERRCODE = 'restrict_violation';
    END IF;
    RETURN NEW;
END;
$$
"""


def _target() -> list[sa.Column]:  # type: ignore[type-arg]
    return [
        sa.Column("target_kind", sa.Text()),
        sa.Column("project_id", sa.BigInteger(), sa.ForeignKey("gitlab_project.id")),
        sa.Column("group_id", sa.BigInteger(), sa.ForeignKey("gitlab_group.id")),
        sa.Column("item_iid", sa.BigInteger()),
        sa.Column("description", sa.Text()),
    ]


def _trigger(table: str, function: str) -> None:
    op.execute(function)
    op.execute(
        f"CREATE TRIGGER {table}_transition BEFORE UPDATE OR DELETE ON {table} "
        f"FOR EACH ROW EXECUTE FUNCTION baluarte_{table}_transition()"
    )


def upgrade() -> None:
    category = op.create_table(
        "work_category",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("key", sa.Text(), nullable=False, unique=True),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("needs_work_item", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("is_leave", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True)),
        sa.Column("created_by", sa.Text(), nullable=False),
        sa.Column("created_by_user_id", sa.BigInteger(), sa.ForeignKey("app_user.id")),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "key ~ '^[a-z][a-z0-9_]{0,39}$'", name=op.f("ck_work_category_key_format")
        ),
        sa.CheckConstraint(
            "length(name) BETWEEN 1 AND 100", name=op.f("ck_work_category_name_length")
        ),
        sa.CheckConstraint(
            "NOT (is_leave AND needs_work_item)", name=op.f("ck_work_category_leave_has_no_item")
        ),
    )
    op.bulk_insert(
        category,
        [
            {
                "key": key,
                "name": name,
                "needs_work_item": item,
                "is_leave": leave,
                "created_by": "system",
            }
            for key, name, item, leave in (
                ("development", "Development", True, False),
                ("review", "Review", True, False),
                ("meeting", "Meeting", False, False),
                ("support", "Support", False, False),
                ("training", "Training", False, False),
                ("administration", "Administration", False, False),
                ("leave", "Leave", False, True),
            )
        ],
    )
    _trigger("work_category", CATEGORY_FUNCTION)

    op.create_table(
        "time_timer",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("person_id", sa.BigInteger(), sa.ForeignKey("person.id"), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "category_id", sa.BigInteger(), sa.ForeignKey("work_category.id"), nullable=False
        ),
        *_target(),
        sa.Column("started_by_user_id", sa.BigInteger(), sa.ForeignKey("app_user.id")),
        sa.Column("stopped_at", sa.DateTime(timezone=True)),
        sa.Column("stop_reason", sa.Text()),
        sa.Column("stopped_by_user_id", sa.BigInteger(), sa.ForeignKey("app_user.id")),
        sa.CheckConstraint(TARGET_CHECK, name=op.f("ck_time_timer_target_shape")),
        sa.CheckConstraint(
            "target_kind IS NULL OR target_kind IN ('project', 'issue', 'merge_request', 'epic')",
            name=op.f("ck_time_timer_target_kind"),
        ),
        sa.CheckConstraint(
            "description IS NULL OR length(description) <= 1000",
            name=op.f("ck_time_timer_description_length"),
        ),
        sa.CheckConstraint(
            "(stopped_at IS NULL) = (stop_reason IS NULL) AND (stop_reason IS NULL OR "
            "stop_reason IN ('stopped', 'replaced', 'expired', 'discarded'))",
            name=op.f("ck_time_timer_stop_reason"),
        ),
        sa.CheckConstraint(
            "stopped_at IS NULL OR stopped_at >= started_at",
            name=op.f("ck_time_timer_stops_after_start"),
        ),
    )
    op.create_index(
        "uq_time_timer_running",
        "time_timer",
        ["person_id"],
        unique=True,
        postgresql_where=sa.text("stopped_at IS NULL"),
    )
    _trigger("time_timer", TIMER_FUNCTION)

    op.create_table(
        "time_record",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("person_id", sa.BigInteger(), sa.ForeignKey("person.id"), nullable=False),
        sa.Column("work_date", sa.Date(), nullable=False),
        sa.Column("minutes", sa.Integer(), nullable=False),
        sa.Column(
            "category_id", sa.BigInteger(), sa.ForeignKey("work_category.id"), nullable=False
        ),
        sa.Column("leave_type_id", sa.BigInteger(), sa.ForeignKey("leave_type.id")),
        *_target(),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("timer_id", sa.BigInteger(), sa.ForeignKey("time_timer.id")),
        # The timer ran more than a day and was stopped at the end of its first day.
        sa.Column("flagged", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("created_by", sa.Text(), nullable=False),
        sa.Column("created_by_user_id", sa.BigInteger(), sa.ForeignKey("app_user.id")),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("updated_by", sa.Text(), nullable=False),
        sa.Column("updated_by_user_id", sa.BigInteger(), sa.ForeignKey("app_user.id")),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("removed_by", sa.Text()),
        sa.Column("removed_by_user_id", sa.BigInteger(), sa.ForeignKey("app_user.id")),
        sa.Column("removed_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("minutes BETWEEN 1 AND 1440", name=op.f("ck_time_record_minutes_range")),
        sa.CheckConstraint(TARGET_CHECK, name=op.f("ck_time_record_target_shape")),
        sa.CheckConstraint(
            "target_kind IS NULL OR target_kind IN ('project', 'issue', 'merge_request', 'epic')",
            name=op.f("ck_time_record_target_kind"),
        ),
        sa.CheckConstraint(
            "description IS NULL OR length(description) <= 1000",
            name=op.f("ck_time_record_description_length"),
        ),
        sa.CheckConstraint(
            "source IN ('manual', 'timer') AND (source = 'timer') = (timer_id IS NOT NULL)",
            name=op.f("ck_time_record_source_allowed"),
        ),
        sa.CheckConstraint(
            "(removed_at IS NULL) = (removed_by IS NULL)",
            name=op.f("ck_time_record_removed_by_whom"),
        ),
    )
    op.create_index("ix_time_record_person_day", "time_record", ["person_id", "work_date"])
    op.create_index(op.f("ix_time_record_timer_id"), "time_record", ["timer_id"])
    _trigger("time_record", RECORD_FUNCTION)


def downgrade() -> None:
    for table in ("time_record", "time_timer", "work_category"):
        op.execute(f"DROP TRIGGER {table}_transition ON {table}")
        op.execute(f"DROP FUNCTION baluarte_{table}_transition()")
        op.drop_table(table)
