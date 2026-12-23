"""Labels on issue context, epic context and the label map (M29.1, ADR-0032).

Revision ID: 0088
Revises: 0087
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ARRAY

revision: str = "0088"
down_revision: str | None = "0087"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ENTRY_FUNCTION = """
CREATE FUNCTION baluarte_label_map_entry_transition() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'label map entries cannot be changed or deleted; propose a new version'
        USING ERRCODE = 'restrict_violation';
END;
$$
"""

VERSION_FUNCTION = """
CREATE FUNCTION baluarte_label_map_version_transition() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'label map versions cannot be deleted'
            USING ERRCODE = 'restrict_violation';
    END IF;
    IF (NEW.id, NEW.version, NEW.effective_from, NEW.policy_version_id, NEW.rationale,
        NEW.proposed_by, NEW.proposed_by_user_id, NEW.proposed_at)
       IS DISTINCT FROM
       (OLD.id, OLD.version, OLD.effective_from, OLD.policy_version_id, OLD.rationale,
        OLD.proposed_by, OLD.proposed_by_user_id, OLD.proposed_at) THEN
        RAISE EXCEPTION 'a label map version cannot be rewritten; propose a new one'
            USING ERRCODE = 'restrict_violation';
    END IF;
    IF OLD.state = 'proposed' AND NEW.state IN ('approved', 'rejected', 'withdrawn') THEN
        RETURN NEW;
    END IF;
    IF OLD.state = 'approved' AND NEW.state = 'superseded'
       AND (NEW.decided_by, NEW.decided_by_user_id, NEW.decided_at, NEW.decision_note,
            NEW.development_review)
           IS NOT DISTINCT FROM
           (OLD.decided_by, OLD.decided_by_user_id, OLD.decided_at, OLD.decision_note,
            OLD.development_review)
    THEN
        RETURN NEW;
    END IF;
    RAISE EXCEPTION 'a label map version moves only from proposed to decided, or approved to superseded'
        USING ERRCODE = 'restrict_violation';
END;
$$
"""


def _labels() -> sa.Column:  # type: ignore[type-arg]
    return sa.Column(
        "labels", ARRAY(sa.Text()), server_default=sa.text("'{}'::text[]"), nullable=False
    )


def _trigger(table: str, function: str) -> None:
    op.execute(function)
    op.execute(
        f"CREATE TRIGGER {table}_transition BEFORE UPDATE OR DELETE ON {table} "
        f"FOR EACH ROW EXECUTE FUNCTION baluarte_{table}_transition()"
    )


def upgrade() -> None:
    op.add_column("issue_context", _labels())

    op.create_table(
        "epic_context",
        sa.Column("group_id", sa.BigInteger(), sa.ForeignKey("gitlab_group.id"), primary_key=True),
        sa.Column("epic_iid", sa.BigInteger(), primary_key=True),
        sa.Column(
            "instance_id", sa.BigInteger(), sa.ForeignKey("gitlab_instance.id"), nullable=False
        ),
        sa.Column("title", sa.Text()),
        sa.Column("web_url", sa.Text()),
        _labels(),
        sa.Column(
            "observation_id", sa.BigInteger(), sa.ForeignKey("observation.id"), nullable=False
        ),
        sa.Column(
            "read_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index("ix_epic_context_instance", "epic_context", ["instance_id"])

    op.create_table(
        "label_map_version",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column(
            "policy_version_id",
            sa.BigInteger(),
            sa.ForeignKey("capitalization_policy_version.id"),
            nullable=False,
        ),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.Column("state", sa.Text(), server_default=sa.text("'proposed'"), nullable=False),
        sa.Column("proposed_by", sa.Text(), nullable=False),
        sa.Column("proposed_by_user_id", sa.BigInteger(), sa.ForeignKey("app_user.id")),
        sa.Column(
            "proposed_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("decided_by", sa.Text()),
        sa.Column("decided_by_user_id", sa.BigInteger(), sa.ForeignKey("app_user.id")),
        sa.Column("decided_at", sa.DateTime(timezone=True)),
        sa.Column("decision_note", sa.Text()),
        sa.Column(
            "development_review", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column("superseded_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("version", name=op.f("uq_label_map_version_version")),
        sa.CheckConstraint(
            "state IN ('proposed', 'approved', 'rejected', 'withdrawn', 'superseded')",
            name=op.f("ck_label_map_version_state_allowed"),
        ),
        sa.CheckConstraint(
            "length(rationale) BETWEEN 1 AND 4000",
            name=op.f("ck_label_map_version_rationale_length"),
        ),
        sa.CheckConstraint(
            "decision_note IS NULL OR length(decision_note) <= 4000",
            name=op.f("ck_label_map_version_note_length"),
        ),
        sa.CheckConstraint(
            "(state = 'proposed') = (decided_at IS NULL)"
            " AND (decided_at IS NULL) = (decided_by IS NULL)",
            name=op.f("ck_label_map_version_decided_by_whom"),
        ),
        sa.CheckConstraint(
            "(state = 'superseded') = (superseded_at IS NOT NULL)",
            name=op.f("ck_label_map_version_superseded"),
        ),
    )
    op.create_index(
        "uq_label_map_version_proposed",
        "label_map_version",
        ["state"],
        unique=True,
        postgresql_where=sa.text("state = 'proposed'"),
    )
    op.create_index(
        "uq_label_map_version_approved",
        "label_map_version",
        ["effective_from"],
        unique=True,
        postgresql_where=sa.text("state = 'approved'"),
    )
    _trigger("label_map_version", VERSION_FUNCTION)

    op.create_table(
        "label_map_entry",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "version_id", sa.BigInteger(), sa.ForeignKey("label_map_version.id"), nullable=False
        ),
        sa.Column("label", sa.Text(), nullable=False),
        sa.Column("label_key", sa.Text(), nullable=False),
        sa.Column("treatment", sa.Text(), nullable=False),
        sa.Column("capex_percent", sa.SmallInteger(), nullable=False),
        sa.UniqueConstraint(
            "version_id", "label_key", name=op.f("uq_label_map_entry_version_id_label_key")
        ),
        sa.CheckConstraint(
            "treatment IN ('capex', 'opex', 'mixed')",
            name=op.f("ck_label_map_entry_treatment_allowed"),
        ),
        sa.CheckConstraint(
            "(treatment = 'capex' AND capex_percent = 100)"
            " OR (treatment = 'opex' AND capex_percent = 0)"
            " OR (treatment = 'mixed' AND capex_percent BETWEEN 1 AND 99)",
            name=op.f("ck_label_map_entry_treatment_percent"),
        ),
        sa.CheckConstraint(
            "length(label) BETWEEN 1 AND 255", name=op.f("ck_label_map_entry_label_length")
        ),
        sa.CheckConstraint(
            "label_key = lower(label)", name=op.f("ck_label_map_entry_label_key_lower")
        ),
    )
    op.create_index(op.f("ix_label_map_entry_version_id"), "label_map_entry", ["version_id"])
    _trigger("label_map_entry", ENTRY_FUNCTION)


def downgrade() -> None:
    for table in ("label_map_entry", "label_map_version"):
        op.execute(f"DROP TRIGGER {table}_transition ON {table}")
        op.drop_table(table)
        op.execute(f"DROP FUNCTION baluarte_{table}_transition()")
    op.drop_index("ix_epic_context_instance", table_name="epic_context")
    op.drop_table("epic_context")
    op.drop_column("issue_context", "labels")
