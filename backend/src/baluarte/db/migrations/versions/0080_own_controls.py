"""The organization's own controls.

- ``own_control``: the organization's own control ID. A trigger refuses ``UPDATE`` and
  ``DELETE``.
- ``own_control_version``: what a control says, its rule types and framework controls, and how it
  is met, one row per version. A version that changes what counts as met waits for review while
  review is required. A trigger allows only ``proposed`` -> ``active`` | ``rejected`` and
  ``active`` -> ``superseded``, changes nothing a version said, and rejects ``DELETE`` (M27.3,
  ADR-0030).

Revision ID: 0080
Revises: 0079
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0080"
down_revision: str | None = "0079"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# What a version said; it never changes.
PROPOSED = (
    "id",
    "control_id",
    "version",
    "name",
    "description",
    "owner",
    "frequency",
    "rule_types",
    "framework_controls",
    "status_kind",
    "evidence_ref",
    "review_by",
    "retired",
    "justification",
    "review_required",
    "proposed_by",
    "proposed_by_user_id",
    "created_at",
)
DECISION = (
    "self_approved",
    "development_decision",
    "decided_by",
    "decided_by_user_id",
    "decided_at",
    "decision_note",
)


def _row(prefix: str, columns: Sequence[str]) -> str:
    return ", ".join(f"{prefix}.{column}" for column in columns)


CONTROL_IMMUTABLE = """
CREATE FUNCTION baluarte_own_control_immutable() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'an own control ID cannot be changed or deleted'
        USING ERRCODE = 'restrict_violation';
END;
$$
"""

VERSION_TRANSITION = f"""
CREATE FUNCTION baluarte_own_control_version_transition() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'own control versions cannot be deleted'
            USING ERRCODE = 'restrict_violation';
    END IF;
    IF ({_row("NEW", PROPOSED)}) IS DISTINCT FROM ({_row("OLD", PROPOSED)}) THEN
        RAISE EXCEPTION 'what an own control version said cannot change'
            USING ERRCODE = 'restrict_violation';
    END IF;
    IF OLD.state = 'proposed' AND NEW.state IN ('active', 'rejected') THEN
        RETURN NEW;
    END IF;
    IF OLD.state = 'active' AND NEW.state = 'superseded'
       AND ({_row("NEW", DECISION)}) IS NOT DISTINCT FROM ({_row("OLD", DECISION)}) THEN
        RETURN NEW;
    END IF;
    RAISE EXCEPTION 'own control version cannot change from % to %', OLD.state, NEW.state
        USING ERRCODE = 'restrict_violation';
END;
$$
"""


def upgrade() -> None:
    op.create_table(
        "own_control",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("key", sa.Text(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_own_control")),
        sa.UniqueConstraint("key", name=op.f("uq_own_control_key")),
        sa.CheckConstraint("length(key) BETWEEN 1 AND 64", name=op.f("ck_own_control_key_length")),
    )
    op.execute(CONTROL_IMMUTABLE)
    op.execute(
        "CREATE TRIGGER own_control_immutable BEFORE UPDATE OR DELETE ON own_control "
        "FOR EACH ROW EXECUTE FUNCTION baluarte_own_control_immutable()"
    )

    op.create_table(
        "own_control_version",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "control_id",
            sa.BigInteger(),
            sa.ForeignKey(
                "own_control.id", name=op.f("fk_own_control_version_control_id_own_control")
            ),
            nullable=False,
        ),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column("owner", sa.Text()),
        sa.Column("frequency", sa.Text()),
        sa.Column(
            "rule_types",
            postgresql.ARRAY(sa.Text()),
            server_default=sa.text("'{}'::text[]"),
            nullable=False,
        ),
        sa.Column(
            "framework_controls",
            postgresql.JSONB(),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("status_kind", sa.Text()),
        sa.Column("evidence_ref", sa.Text()),
        sa.Column("review_by", sa.Date()),
        sa.Column("retired", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("justification", sa.Text()),
        sa.Column("state", sa.Text(), nullable=False),
        sa.Column("review_required", sa.Boolean(), nullable=False),
        sa.Column("self_approved", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column(
            "development_decision", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column("proposed_by", sa.Text(), nullable=False),
        sa.Column("proposed_by_user_id", sa.BigInteger()),
        sa.Column("decided_by", sa.Text()),
        sa.Column("decided_by_user_id", sa.BigInteger()),
        sa.Column("decided_at", sa.DateTime(timezone=True)),
        sa.Column("decision_note", sa.Text()),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_own_control_version")),
        sa.UniqueConstraint(
            "control_id", "version", name=op.f("uq_own_control_version_control_id_version")
        ),
        sa.CheckConstraint(
            "frequency IN ('continuous', 'weekly', 'monthly', 'quarterly', 'semiannual', 'annual')",
            name=op.f("ck_own_control_version_frequency_allowed"),
        ),
        sa.CheckConstraint(
            "status_kind IN ('manual', 'not_applicable')",
            name=op.f("ck_own_control_version_status_kind_allowed"),
        ),
        sa.CheckConstraint(
            "state IN ('proposed', 'active', 'rejected', 'superseded')",
            name=op.f("ck_own_control_version_state_allowed"),
        ),
        sa.CheckConstraint(
            "length(name) BETWEEN 1 AND 200", name=op.f("ck_own_control_version_name_length")
        ),
        sa.CheckConstraint(
            "description IS NULL OR length(description) <= 4000",
            name=op.f("ck_own_control_version_description_length"),
        ),
        sa.CheckConstraint(
            "owner IS NULL OR length(owner) BETWEEN 1 AND 200",
            name=op.f("ck_own_control_version_owner_length"),
        ),
        sa.CheckConstraint(
            "justification IS NULL OR length(justification) BETWEEN 20 AND 2000",
            name=op.f("ck_own_control_version_justification_length"),
        ),
        sa.CheckConstraint(
            "evidence_ref IS NULL OR length(evidence_ref) BETWEEN 1 AND 500",
            name=op.f("ck_own_control_version_evidence_ref_length"),
        ),
        sa.CheckConstraint(
            "(status_kind IS NULL) = (review_by IS NULL)",
            name=op.f("ck_own_control_version_review_by_for_status"),
        ),
        sa.CheckConstraint(
            "status_kind IS DISTINCT FROM 'manual' OR evidence_ref IS NOT NULL",
            name=op.f("ck_own_control_version_manual_has_evidence"),
        ),
        sa.CheckConstraint(
            "(state = 'proposed') = (decided_at IS NULL)",
            name=op.f("ck_own_control_version_decided_unless_proposed"),
        ),
        sa.CheckConstraint(
            "(decided_at IS NULL) = (decided_by IS NULL)",
            name=op.f("ck_own_control_version_decision_complete"),
        ),
    )
    op.create_index(
        op.f("ix_own_control_version_control_id"), "own_control_version", ["control_id"]
    )
    op.create_index(
        "uq_own_control_version_proposed",
        "own_control_version",
        ["control_id"],
        unique=True,
        postgresql_where=sa.text("state = 'proposed'"),
    )
    op.execute(VERSION_TRANSITION)
    op.execute(
        "CREATE TRIGGER own_control_version_transition BEFORE UPDATE OR DELETE "
        "ON own_control_version FOR EACH ROW "
        "EXECUTE FUNCTION baluarte_own_control_version_transition()"
    )


def downgrade() -> None:
    op.drop_table("own_control_version")
    op.execute("DROP FUNCTION baluarte_own_control_version_transition()")
    op.drop_table("own_control")
    op.execute("DROP FUNCTION baluarte_own_control_immutable()")
