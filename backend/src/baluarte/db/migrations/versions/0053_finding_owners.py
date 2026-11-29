"""Finding owners and deadlines (roadmap M15.5, docs/EVIDENCE_MANAGEMENT.md).

- ``finding``: ``owner_user_id``, ``opened_at`` (when it last opened), ``due_on`` and
  ``due_source`` (``default`` from the severity, or ``person``), and ``overdue_notified_on``.
  Findings not resolved get a default deadline from when they were first seen, with the default
  days (critical 7, high 30, medium 90, low 180); ``opened_at`` starts as ``first_seen_at``.
- ``finding_assignment``: each change a person made to an owner or deadline, with the reason.
  Rows never change or go away (trigger).
- ``app_setting`` accepts ``finding_deadlines``, the default days per severity.
- Notifications: the ``findings_overdue`` event, and the ``owner_email`` channel, whose delivery
  names the person it goes to (``recipient_user_id``).

Revision ID: 0053
Revises: 0052
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0053"
down_revision: str | None = "0052"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ASSIGNMENT = "finding_assignment"
# Findings not resolved get the default deadline from when they were first seen.
BACKFILL_DEADLINES = """
UPDATE finding SET due_source = 'default',
       due_on = (first_seen_at AT TIME ZONE 'UTC')::date
                + CASE severity WHEN 'critical' THEN 7 WHEN 'high' THEN 30
                                WHEN 'medium' THEN 90 ELSE 180 END
 WHERE state <> 'resolved'
"""
EVENTS_BEFORE = (
    "new_findings",
    "collection_unhealthy",
    "collection_recovered",
    "review_waiting",
    "weekly_digest",
)
EVENTS = (*EVENTS_BEFORE, "findings_overdue")
SETTING_KEYS_BEFORE = (
    "oidc",
    "gitlab",
    "governance",
    "operations",
    "audit_shipping",
    "change_evidence",
    "label_write_token",
    "time_tracking",
    "notifications",
    "remediation_write_token",
    "template_write_token",
)
SETTING_KEYS = (*SETTING_KEYS_BEFORE, "finding_deadlines")


def _in(values: Sequence[str]) -> str:
    return ", ".join(f"'{value}'" for value in values)


APPEND_ONLY = """
CREATE FUNCTION baluarte_finding_assignment_fixed() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'a change to a finding''s owner or deadline is kept as it was made'
        USING ERRCODE = 'restrict_violation';
END;
$$
"""


def _setting_keys(keys: Sequence[str]) -> None:
    name = op.f("ck_app_setting_key_allowed")
    op.drop_constraint(name, "app_setting", type_="check")
    op.create_check_constraint(name, "app_setting", f"key IN ({_in(keys)})")


def upgrade() -> None:
    _setting_keys(SETTING_KEYS)
    op.add_column("finding", sa.Column("owner_user_id", sa.BigInteger(), nullable=True))
    op.add_column(
        "finding",
        sa.Column(
            "opened_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )
    op.add_column("finding", sa.Column("due_on", sa.Date(), nullable=True))
    op.add_column("finding", sa.Column("due_source", sa.Text(), nullable=True))
    op.add_column("finding", sa.Column("overdue_notified_on", sa.Date(), nullable=True))
    op.create_foreign_key(
        op.f("fk_finding_owner_user_id_app_user"), "finding", "app_user", ["owner_user_id"], ["id"]
    )
    op.execute("UPDATE finding SET opened_at = first_seen_at")
    op.execute(BACKFILL_DEADLINES)
    op.create_check_constraint(
        op.f("ck_finding_due_source_allowed"), "finding", "due_source IN ('default', 'person')"
    )
    op.create_check_constraint(
        op.f("ck_finding_due_has_source"), "finding", "(due_on IS NULL) = (due_source IS NULL)"
    )
    op.create_index(
        "ix_finding_owner",
        "finding",
        ["owner_user_id"],
        postgresql_where=sa.text("owner_user_id IS NOT NULL"),
    )

    op.create_table(
        ASSIGNMENT,
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("finding_id", sa.BigInteger(), nullable=False),
        sa.Column("previous_owner_user_id", sa.BigInteger(), nullable=True),
        sa.Column("owner_user_id", sa.BigInteger(), nullable=True),
        sa.Column("previous_due_on", sa.Date(), nullable=True),
        sa.Column("due_on", sa.Date(), nullable=True),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("changed_by", sa.Text(), nullable=False),
        sa.Column("changed_by_user_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "changed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["finding_id"], ["finding.id"], name=op.f(f"fk_{ASSIGNMENT}_finding_id_finding")
        ),
        sa.ForeignKeyConstraint(
            ["previous_owner_user_id"],
            ["app_user.id"],
            name=op.f(f"fk_{ASSIGNMENT}_previous_owner_user_id_app_user"),
        ),
        sa.ForeignKeyConstraint(
            ["owner_user_id"], ["app_user.id"], name=op.f(f"fk_{ASSIGNMENT}_owner_user_id_app_user")
        ),
        sa.ForeignKeyConstraint(
            ["changed_by_user_id"],
            ["app_user.id"],
            name=op.f(f"fk_{ASSIGNMENT}_changed_by_user_id_app_user"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{ASSIGNMENT}")),
        sa.CheckConstraint(
            "length(reason) BETWEEN 1 AND 2000", name=op.f(f"ck_{ASSIGNMENT}_reason_length")
        ),
    )
    op.create_index("ix_finding_assignment_finding", ASSIGNMENT, ["finding_id", "id"])
    op.execute(APPEND_ONLY)
    op.execute(
        f"CREATE TRIGGER {ASSIGNMENT}_fixed BEFORE UPDATE OR DELETE ON {ASSIGNMENT} "
        "FOR EACH ROW EXECUTE FUNCTION baluarte_finding_assignment_fixed()"
    )

    op.drop_constraint(op.f("ck_notification_event_type_allowed"), "notification", type_="check")
    op.create_check_constraint(
        op.f("ck_notification_event_type_allowed"), "notification", f"event_type IN ({_in(EVENTS)})"
    )
    op.add_column(
        "notification_delivery", sa.Column("recipient_user_id", sa.BigInteger(), nullable=True)
    )
    op.create_foreign_key(
        op.f("fk_notification_delivery_recipient_user_id_app_user"),
        "notification_delivery",
        "app_user",
        ["recipient_user_id"],
        ["id"],
    )
    op.drop_constraint(
        op.f("ck_notification_delivery_channel_allowed"), "notification_delivery", type_="check"
    )
    op.create_check_constraint(
        op.f("ck_notification_delivery_channel_allowed"),
        "notification_delivery",
        "channel IN ('email', 'webhook', 'owner_email')",
    )
    op.create_check_constraint(
        op.f("ck_notification_delivery_recipient_for_owner_email"),
        "notification_delivery",
        "(channel = 'owner_email') = (recipient_user_id IS NOT NULL)",
    )


def downgrade() -> None:
    op.execute("DELETE FROM app_setting WHERE key = 'finding_deadlines'")
    _setting_keys(SETTING_KEYS_BEFORE)
    op.execute("DELETE FROM notification_delivery WHERE channel = 'owner_email'")
    op.execute("DELETE FROM notification WHERE event_type = 'findings_overdue'")
    op.drop_constraint(
        op.f("ck_notification_delivery_recipient_for_owner_email"),
        "notification_delivery",
        type_="check",
    )
    op.drop_constraint(
        op.f("ck_notification_delivery_channel_allowed"), "notification_delivery", type_="check"
    )
    op.create_check_constraint(
        op.f("ck_notification_delivery_channel_allowed"),
        "notification_delivery",
        "channel IN ('email', 'webhook')",
    )
    op.drop_constraint(
        op.f("fk_notification_delivery_recipient_user_id_app_user"),
        "notification_delivery",
        type_="foreignkey",
    )
    op.drop_column("notification_delivery", "recipient_user_id")
    op.drop_constraint(op.f("ck_notification_event_type_allowed"), "notification", type_="check")
    op.create_check_constraint(
        op.f("ck_notification_event_type_allowed"),
        "notification",
        f"event_type IN ({_in(EVENTS_BEFORE)})",
    )
    op.drop_table(ASSIGNMENT)
    op.execute("DROP FUNCTION baluarte_finding_assignment_fixed()")
    op.drop_index("ix_finding_owner", table_name="finding")
    op.drop_constraint(op.f("ck_finding_due_has_source"), "finding", type_="check")
    op.drop_constraint(op.f("ck_finding_due_source_allowed"), "finding", type_="check")
    op.drop_constraint(op.f("fk_finding_owner_user_id_app_user"), "finding", type_="foreignkey")
    for column in ("overdue_notified_on", "due_source", "due_on", "opened_at", "owner_user_id"):
        op.drop_column("finding", column)
