"""Control assessments of the organization's own controls.

``control_assessment`` names either a framework control or an own control with the control's
version in force when the assessment was started (``ck_control_assessment_one_control``). The
transition trigger also keeps the own control and its version as submitted (M27.3, ADR-0030).

Revision ID: 0082
Revises: 0081
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0082"
down_revision: str | None = "0081"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ASSESSMENT = "control_assessment"

CONTENT = (
    "id",
    "workspace_id",
    "framework_control_id",
    "period_start",
    "period_end",
    "conclusion",
    "narrative",
    "supersedes_id",
    "assessor",
    "assessor_user_id",
    "created_at",
    "submitted_at",
)


def _transition(content: Sequence[str]) -> str:
    new = ", ".join(f"NEW.{column}" for column in content)
    old = ", ".join(f"OLD.{column}" for column in content)
    return f"""
CREATE OR REPLACE FUNCTION baluarte_control_assessment_transition() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        IF OLD.state = 'draft' THEN
            RETURN OLD;
        END IF;
        RAISE EXCEPTION 'only a draft assessment can be deleted'
            USING ERRCODE = 'restrict_violation';
    END IF;
    IF (NEW.id, NEW.workspace_id, NEW.assessor, NEW.assessor_user_id, NEW.created_at)
       IS DISTINCT FROM
       (OLD.id, OLD.workspace_id, OLD.assessor, OLD.assessor_user_id, OLD.created_at) THEN
        RAISE EXCEPTION 'who made an assessment cannot change'
            USING ERRCODE = 'restrict_violation';
    END IF;
    IF OLD.state = 'draft' THEN
        IF NEW.state IN ('draft', 'submitted') THEN
            RETURN NEW;
        END IF;
        RAISE EXCEPTION 'a draft assessment is submitted before it is reviewed'
            USING ERRCODE = 'restrict_violation';
    END IF;
    IF ({new}) IS DISTINCT FROM ({old}) THEN
        RAISE EXCEPTION 'a submitted assessment cannot change; make a new one'
            USING ERRCODE = 'restrict_violation';
    END IF;
    IF OLD.state = 'submitted' AND NEW.state IN ('approved', 'rejected') THEN
        RETURN NEW;
    END IF;
    RAISE EXCEPTION 'an assessment cannot change from % to %', OLD.state, NEW.state
        USING ERRCODE = 'restrict_violation';
END;
$$
"""


def upgrade() -> None:
    op.alter_column(ASSESSMENT, "framework_control_id", nullable=True)
    op.add_column(ASSESSMENT, sa.Column("own_control_id", sa.BigInteger(), nullable=True))
    op.add_column(ASSESSMENT, sa.Column("own_control_version_id", sa.BigInteger(), nullable=True))
    op.create_foreign_key(
        op.f(f"fk_{ASSESSMENT}_own_control_id_own_control"),
        ASSESSMENT,
        "own_control",
        ["own_control_id"],
        ["id"],
    )
    op.create_foreign_key(
        op.f(f"fk_{ASSESSMENT}_own_control_version_id_own_control_version"),
        ASSESSMENT,
        "own_control_version",
        ["own_control_version_id"],
        ["id"],
    )
    op.create_check_constraint(
        op.f(f"ck_{ASSESSMENT}_one_control"),
        ASSESSMENT,
        "(framework_control_id IS NULL) <> (own_control_id IS NULL) "
        "AND (own_control_id IS NULL) = (own_control_version_id IS NULL)",
    )
    op.create_index(
        "ix_control_assessment_own_control", ASSESSMENT, ["workspace_id", "own_control_id", "id"]
    )
    op.execute(_transition((*CONTENT, "own_control_id", "own_control_version_id")))


def downgrade() -> None:
    op.execute(_transition(CONTENT))
    op.drop_index("ix_control_assessment_own_control", table_name=ASSESSMENT)
    op.drop_constraint(op.f(f"ck_{ASSESSMENT}_one_control"), ASSESSMENT, type_="check")
    op.drop_column(ASSESSMENT, "own_control_version_id")
    op.drop_column(ASSESSMENT, "own_control_id")
    op.alter_column(ASSESSMENT, "framework_control_id", nullable=False)
