"""The person accountable for an own control.

- ``own_control_version.accountable_user_id``: the Baluarte account asked to review the control
  (M28.1, ADR-0031). A recorded value like the other user IDs on a version, not a foreign key; the
  version trigger now also keeps it from changing.

Revision ID: 0085
Revises: 0084
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0085"
down_revision: str | None = "0084"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# What a version said, as in 0080; it never changes.
SAID = (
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


def _transition(said: Sequence[str]) -> str:
    return f"""
CREATE OR REPLACE FUNCTION baluarte_own_control_version_transition() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'own control versions cannot be deleted'
            USING ERRCODE = 'restrict_violation';
    END IF;
    IF ({_row("NEW", said)}) IS DISTINCT FROM ({_row("OLD", said)}) THEN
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
    op.add_column(
        "own_control_version", sa.Column("accountable_user_id", sa.BigInteger(), nullable=True)
    )
    op.execute(_transition((*SAID, "accountable_user_id")))


def downgrade() -> None:
    op.execute(_transition(SAID))
    op.drop_column("own_control_version", "accountable_user_id")
