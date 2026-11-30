"""Timesheets (roadmap M16.4, docs/TIME_CAPTURE.md#timesheets-m164).

- ``timesheet``: one version of a person's timesheet for a period. ``open`` versions are being
  filled; submitting copies the counted entries into ``timesheet_line`` and fixes them;
  ``approved`` and ``rejected`` versions are final. A rejected version is kept and a new open one
  follows; a correction of an approved version is a new version citing it, and approving it marks
  the old one ``superseded``. At most one version per person and period is open or submitted, and
  at most one approved. Only the state and its decision fields change, along legal transitions;
  never deleted (trigger).
- ``timesheet_line``: a counted entry as it stood at submission, native or imported, with the
  rounding applied and its digest. Added only while its timesheet is open; never changed or
  deleted (trigger).
- ``timesheet_decision``: who submitted, approved, rejected or corrected a version, when, as what,
  and why. Append-only (trigger).

Revision ID: 0058
Revises: 0057
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0058"
down_revision: str | None = "0057"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TIMESHEET_FUNCTION = """
CREATE FUNCTION baluarte_timesheet_transition() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'timesheets cannot be deleted' USING ERRCODE = 'restrict_violation';
    END IF;
    IF NOT (
        (OLD.state = 'open' AND NEW.state IN ('open', 'submitted'))
        OR (OLD.state = 'submitted' AND NEW.state IN ('approved', 'rejected'))
        OR (OLD.state = 'approved' AND NEW.state = 'superseded')
    ) THEN
        RAISE EXCEPTION 'a % timesheet cannot become %', OLD.state, NEW.state
            USING ERRCODE = 'restrict_violation';
    END IF;
    IF (NEW.id, NEW.person_id, NEW.period_start, NEW.period_end, NEW.version, NEW.corrects_id,
        NEW.correction_reason, NEW.created_by, NEW.created_at)
       IS DISTINCT FROM
       (OLD.id, OLD.person_id, OLD.period_start, OLD.period_end, OLD.version, OLD.corrects_id,
        OLD.correction_reason, OLD.created_by, OLD.created_at) THEN
        RAISE EXCEPTION 'a timesheet''s person, period and version cannot change'
            USING ERRCODE = 'restrict_violation';
    END IF;
    IF OLD.state <> 'open' AND (NEW.round_minutes, NEW.minutes, NEW.digest, NEW.submitted_at)
       IS DISTINCT FROM (OLD.round_minutes, OLD.minutes, OLD.digest, OLD.submitted_at) THEN
        RAISE EXCEPTION 'a submitted timesheet cannot change'
            USING ERRCODE = 'restrict_violation';
    END IF;
    RETURN NEW;
END;
$$
"""

LINE_FUNCTION = """
CREATE FUNCTION baluarte_timesheet_line_transition() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP <> 'INSERT' THEN
        RAISE EXCEPTION 'timesheet lines cannot be changed or deleted'
            USING ERRCODE = 'restrict_violation';
    END IF;
    IF (SELECT state FROM timesheet WHERE id = NEW.timesheet_id) <> 'open' THEN
        RAISE EXCEPTION 'lines are added only while a timesheet is open'
            USING ERRCODE = 'restrict_violation';
    END IF;
    RETURN NEW;
END;
$$
"""

DECISION_FUNCTION = """
CREATE FUNCTION baluarte_timesheet_decision_transition() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'timesheet decisions cannot be changed or deleted'
        USING ERRCODE = 'restrict_violation';
END;
$$
"""


def _trigger(table: str, function: str, events: str = "UPDATE OR DELETE") -> None:
    op.execute(function)
    op.execute(
        f"CREATE TRIGGER {table}_transition BEFORE {events} ON {table} "
        f"FOR EACH ROW EXECUTE FUNCTION baluarte_{table}_transition()"
    )


def upgrade() -> None:
    op.create_table(
        "timesheet",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("person_id", sa.BigInteger(), sa.ForeignKey("person.id"), nullable=False),
        sa.Column("period_start", sa.Date(), nullable=False),
        sa.Column("period_end", sa.Date(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("state", sa.Text(), nullable=False),
        # The approved version this one corrects, and why.
        sa.Column("corrects_id", sa.BigInteger(), sa.ForeignKey("timesheet.id")),
        sa.Column("correction_reason", sa.Text()),
        # Fixed at submission: the rounding applied, the rounded total and the digest of the lines.
        sa.Column("round_minutes", sa.SmallInteger()),
        sa.Column("minutes", sa.Integer()),
        sa.Column("digest", sa.Text()),
        sa.Column("submitted_at", sa.DateTime(timezone=True)),
        sa.Column("decided_at", sa.DateTime(timezone=True)),
        sa.Column("decided_by_user_id", sa.BigInteger(), sa.ForeignKey("app_user.id")),
        # primary, backup or administrator.
        sa.Column("decided_as", sa.Text()),
        sa.Column("decision_reason", sa.Text()),
        sa.Column("superseded_at", sa.DateTime(timezone=True)),
        sa.Column("created_by", sa.Text(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint("person_id", "period_start", "version"),
        sa.CheckConstraint(
            "state IN ('open', 'submitted', 'approved', 'rejected', 'superseded')",
            name=op.f("ck_timesheet_state_allowed"),
        ),
        sa.CheckConstraint("period_end >= period_start", name=op.f("ck_timesheet_period_order")),
        sa.CheckConstraint("version >= 1", name=op.f("ck_timesheet_version_positive")),
        sa.CheckConstraint(
            "(corrects_id IS NULL) = (correction_reason IS NULL)",
            name=op.f("ck_timesheet_correction_reason"),
        ),
        sa.CheckConstraint(
            "(state = 'open') = (submitted_at IS NULL)"
            " AND (submitted_at IS NULL) = (digest IS NULL)"
            " AND (digest IS NULL) = (minutes IS NULL)"
            " AND (digest IS NULL) = (round_minutes IS NULL)",
            name=op.f("ck_timesheet_submitted_fields"),
        ),
        sa.CheckConstraint(
            "(state IN ('approved', 'rejected', 'superseded')) = (decided_at IS NOT NULL)"
            " AND (decided_as IS NULL OR decided_as IN ('primary', 'backup', 'administrator'))"
            " AND (state <> 'rejected' OR decision_reason IS NOT NULL)",
            name=op.f("ck_timesheet_decision_fields"),
        ),
        sa.CheckConstraint(
            "(state = 'superseded') = (superseded_at IS NOT NULL)",
            name=op.f("ck_timesheet_superseded_at"),
        ),
    )
    op.create_index(
        "uq_timesheet_in_progress",
        "timesheet",
        ["person_id", "period_start"],
        unique=True,
        postgresql_where=sa.text("state IN ('open', 'submitted')"),
    )
    op.create_index(
        "uq_timesheet_approved",
        "timesheet",
        ["person_id", "period_start"],
        unique=True,
        postgresql_where=sa.text("state = 'approved'"),
    )
    op.create_index("ix_timesheet_state", "timesheet", ["state"])
    _trigger("timesheet", TIMESHEET_FUNCTION)

    op.create_table(
        "timesheet_line",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("timesheet_id", sa.BigInteger(), sa.ForeignKey("timesheet.id"), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("record_id", sa.BigInteger(), sa.ForeignKey("time_record.id")),
        sa.Column("time_entry_id", sa.BigInteger(), sa.ForeignKey("time_entry.id")),
        sa.Column("work_date", sa.Date(), nullable=False),
        sa.Column("minutes", sa.Integer(), nullable=False),
        sa.Column("rounded_minutes", sa.Integer(), nullable=False),
        sa.Column("category", sa.Text()),
        sa.Column("leave_type", sa.Text()),
        sa.Column("target_kind", sa.Text()),
        sa.Column("reference", sa.Text()),
        sa.Column("description", sa.Text()),
        # Imported logs: GitLab's ID and the digest of its summary, never the summary itself.
        sa.Column("timelog_id", sa.Text()),
        sa.Column("summary_sha256", sa.Text()),
        sa.Column("digest", sa.Text(), nullable=False),
        sa.CheckConstraint(
            "(kind = 'native' AND record_id IS NOT NULL AND time_entry_id IS NULL)"
            " OR (kind = 'imported' AND time_entry_id IS NOT NULL AND record_id IS NULL)",
            name=op.f("ck_timesheet_line_kind_source"),
        ),
        sa.CheckConstraint(
            "kind = 'imported' OR (minutes >= 0 AND rounded_minutes >= 0)",
            name=op.f("ck_timesheet_line_minutes_range"),
        ),
        sa.CheckConstraint("digest ~ '^[0-9a-f]{64}$'", name=op.f("ck_timesheet_line_digest_hex")),
    )
    op.create_index(op.f("ix_timesheet_line_timesheet_id"), "timesheet_line", ["timesheet_id"])
    _trigger("timesheet_line", LINE_FUNCTION, "INSERT OR UPDATE OR DELETE")

    op.create_table(
        "timesheet_decision",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("timesheet_id", sa.BigInteger(), sa.ForeignKey("timesheet.id"), nullable=False),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("actor", sa.Text(), nullable=False),
        sa.Column("user_id", sa.BigInteger(), sa.ForeignKey("app_user.id")),
        # For approvals and rejections: primary, backup or administrator.
        sa.Column("acting_as", sa.Text()),
        sa.Column("reason", sa.Text()),
        sa.Column("digest", sa.Text()),
        sa.Column(
            "decided_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "action IN ('submitted', 'approved', 'rejected', 'correction_opened')",
            name=op.f("ck_timesheet_decision_action_allowed"),
        ),
        sa.CheckConstraint(
            "reason IS NULL OR length(reason) <= 2000",
            name=op.f("ck_timesheet_decision_reason_length"),
        ),
    )
    op.create_index(
        op.f("ix_timesheet_decision_timesheet_id"), "timesheet_decision", ["timesheet_id"]
    )
    _trigger("timesheet_decision", DECISION_FUNCTION)


def downgrade() -> None:
    for table in ("timesheet_decision", "timesheet_line", "timesheet"):
        op.execute(f"DROP TRIGGER {table}_transition ON {table}")
        op.execute(f"DROP FUNCTION baluarte_{table}_transition()")
        op.drop_table(table)
