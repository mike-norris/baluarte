"""Capitalization policies, CapEx/OpEx classifications and project phases (roadmap M17.2,
docs/LABOR_COST.md#classification-m172).

- ``capitalization_policy``: a named policy kept by finance; only its name and whether it is
  archived change, and it is never deleted.
- ``capitalization_policy_version``: a policy's text from a date, numbered from 1. Append-only.
- ``cost_classification``: how time on a project, epic, issue or work category is treated from a
  date, proposed by engineering and approved by finance citing a policy version. The proposal is
  kept beside the decision. Only the decision (once) and supersession (once) change; one open
  proposal and one approved classification per target and date.
- ``project_phase``: a project's phase from a date. Append-only.

Revision ID: 0061
Revises: 0060
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0061"
down_revision: str | None = "0060"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FIXED_FUNCTION = """
CREATE FUNCTION baluarte_%TABLE%_transition() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION '%WHAT% cannot be changed or deleted; add a newer one'
        USING ERRCODE = 'restrict_violation';
END;
$$
"""

POLICY_FUNCTION = """
CREATE FUNCTION baluarte_capitalization_policy_transition() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'capitalization policies cannot be deleted; archive them instead'
            USING ERRCODE = 'restrict_violation';
    END IF;
    IF (NEW.id, NEW.created_by, NEW.created_by_user_id, NEW.created_at)
       IS DISTINCT FROM (OLD.id, OLD.created_by, OLD.created_by_user_id, OLD.created_at) THEN
        RAISE EXCEPTION 'only the name of a policy and whether it is archived can change'
            USING ERRCODE = 'restrict_violation';
    END IF;
    RETURN NEW;
END;
$$
"""

CLASSIFICATION_FUNCTION = """
CREATE FUNCTION baluarte_cost_classification_transition() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'classifications cannot be deleted'
            USING ERRCODE = 'restrict_violation';
    END IF;
    IF (NEW.id, NEW.target_kind, NEW.target_key, NEW.project_id, NEW.group_id, NEW.item_iid,
        NEW.category_id, NEW.effective_from, NEW.always_opex, NEW.rationale,
        NEW.proposed_treatment, NEW.proposed_capex_percent, NEW.proposed_by,
        NEW.proposed_by_user_id, NEW.proposed_at)
       IS DISTINCT FROM
       (OLD.id, OLD.target_kind, OLD.target_key, OLD.project_id, OLD.group_id, OLD.item_iid,
        OLD.category_id, OLD.effective_from, OLD.always_opex, OLD.rationale,
        OLD.proposed_treatment, OLD.proposed_capex_percent, OLD.proposed_by,
        OLD.proposed_by_user_id, OLD.proposed_at) THEN
        RAISE EXCEPTION 'a classification cannot be rewritten; propose a new one'
            USING ERRCODE = 'restrict_violation';
    END IF;
    IF OLD.state = 'proposed' AND NEW.state IN ('approved', 'rejected', 'withdrawn') THEN
        RETURN NEW;
    END IF;
    IF OLD.state = 'approved' AND NEW.state = 'superseded'
       AND (NEW.treatment, NEW.capex_percent, NEW.decided_by, NEW.decided_by_user_id,
            NEW.decided_at, NEW.decision_note, NEW.policy_version_id, NEW.development_review)
           IS NOT DISTINCT FROM
           (OLD.treatment, OLD.capex_percent, OLD.decided_by, OLD.decided_by_user_id,
            OLD.decided_at, OLD.decision_note, OLD.policy_version_id, OLD.development_review)
    THEN
        RETURN NEW;
    END IF;
    RAISE EXCEPTION 'a classification moves only from proposed to decided, or approved to superseded'
        USING ERRCODE = 'restrict_violation';
END;
$$
"""


def _who(prefix: str, *, required: bool = True) -> list[sa.Column]:  # type: ignore[type-arg]
    return [
        sa.Column(f"{prefix}_by", sa.Text(), nullable=not required),
        sa.Column(f"{prefix}_by_user_id", sa.BigInteger(), sa.ForeignKey("app_user.id")),
        sa.Column(
            f"{prefix}_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now() if required else None,
            nullable=not required,
        ),
    ]


def _trigger(table: str, function: str, **values: str) -> None:
    body = function.replace("%TABLE%", table)
    for key, value in values.items():
        body = body.replace(f"%{key}%", value)
    op.execute(body)
    op.execute(
        f"CREATE TRIGGER {table}_transition BEFORE UPDATE OR DELETE ON {table} "
        f"FOR EACH ROW EXECUTE FUNCTION baluarte_{table}_transition()"
    )


def _percent(prefix: str) -> str:
    return (
        f"({prefix}treatment = 'capex' AND {prefix}capex_percent = 100)"
        f" OR ({prefix}treatment = 'opex' AND {prefix}capex_percent = 0)"
        f" OR ({prefix}treatment = 'mixed' AND {prefix}capex_percent BETWEEN 1 AND 99)"
    )


def upgrade() -> None:
    op.create_table(
        "capitalization_policy",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True)),
        *_who("created"),
        sa.CheckConstraint(
            "length(name) BETWEEN 1 AND 200", name=op.f("ck_capitalization_policy_name_length")
        ),
        sa.UniqueConstraint("name", name=op.f("uq_capitalization_policy_name")),
    )
    _trigger("capitalization_policy", POLICY_FUNCTION)

    op.create_table(
        "capitalization_policy_version",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "policy_id",
            sa.BigInteger(),
            sa.ForeignKey("capitalization_policy.id"),
            nullable=False,
        ),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        *_who("created"),
        sa.CheckConstraint(
            "version >= 1", name=op.f("ck_capitalization_policy_version_version_positive")
        ),
        sa.CheckConstraint(
            "length(body) BETWEEN 1 AND 20000",
            name=op.f("ck_capitalization_policy_version_body_length"),
        ),
        sa.UniqueConstraint(
            "policy_id",
            "version",
            name=op.f("uq_capitalization_policy_version_policy_id_version"),
        ),
    )
    op.create_index(
        op.f("ix_capitalization_policy_version_policy_id"),
        "capitalization_policy_version",
        ["policy_id"],
    )
    _trigger("capitalization_policy_version", FIXED_FUNCTION, WHAT="policy versions")

    op.create_table(
        "cost_classification",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("target_kind", sa.Text(), nullable=False),
        sa.Column("target_key", sa.Text(), nullable=False),
        sa.Column("project_id", sa.BigInteger(), sa.ForeignKey("gitlab_project.id")),
        sa.Column("group_id", sa.BigInteger(), sa.ForeignKey("gitlab_group.id")),
        sa.Column("item_iid", sa.BigInteger()),
        sa.Column("category_id", sa.BigInteger(), sa.ForeignKey("work_category.id")),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("treatment", sa.Text(), nullable=False),
        sa.Column("capex_percent", sa.SmallInteger(), nullable=False),
        sa.Column("always_opex", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.Column("proposed_treatment", sa.Text(), nullable=False),
        sa.Column("proposed_capex_percent", sa.SmallInteger(), nullable=False),
        sa.Column("state", sa.Text(), server_default=sa.text("'proposed'"), nullable=False),
        *_who("proposed"),
        *_who("decided", required=False),
        sa.Column("decision_note", sa.Text()),
        sa.Column(
            "policy_version_id",
            sa.BigInteger(),
            sa.ForeignKey("capitalization_policy_version.id"),
        ),
        sa.Column(
            "development_review", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column("superseded_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint(
            "target_kind IN ('project', 'epic', 'issue', 'category')",
            name=op.f("ck_cost_classification_target_kind_allowed"),
        ),
        sa.CheckConstraint(
            "treatment IN ('capex', 'opex', 'mixed')",
            name=op.f("ck_cost_classification_treatment_allowed"),
        ),
        sa.CheckConstraint(
            "state IN ('proposed', 'approved', 'rejected', 'withdrawn', 'superseded')",
            name=op.f("ck_cost_classification_state_allowed"),
        ),
        sa.CheckConstraint(
            "(target_kind = 'project' AND project_id IS NOT NULL AND group_id IS NULL"
            " AND item_iid IS NULL AND category_id IS NULL)"
            " OR (target_kind = 'issue' AND project_id IS NOT NULL AND item_iid IS NOT NULL"
            " AND group_id IS NULL AND category_id IS NULL)"
            " OR (target_kind = 'epic' AND group_id IS NOT NULL AND item_iid IS NOT NULL"
            " AND project_id IS NULL AND category_id IS NULL)"
            " OR (target_kind = 'category' AND category_id IS NOT NULL AND project_id IS NULL"
            " AND group_id IS NULL AND item_iid IS NULL)",
            name=op.f("ck_cost_classification_target_shape"),
        ),
        sa.CheckConstraint(_percent(""), name=op.f("ck_cost_classification_treatment_percent")),
        sa.CheckConstraint(
            _percent("proposed_"), name=op.f("ck_cost_classification_proposed_treatment_percent")
        ),
        sa.CheckConstraint(
            "NOT always_opex OR (target_kind = 'category' AND treatment = 'opex')",
            name=op.f("ck_cost_classification_always_opex_category"),
        ),
        sa.CheckConstraint(
            "length(rationale) BETWEEN 1 AND 4000",
            name=op.f("ck_cost_classification_rationale_length"),
        ),
        sa.CheckConstraint(
            "decision_note IS NULL OR length(decision_note) <= 4000",
            name=op.f("ck_cost_classification_note_length"),
        ),
        sa.CheckConstraint(
            "(state = 'proposed') = (decided_at IS NULL)"
            " AND (decided_at IS NULL) = (decided_by IS NULL)",
            name=op.f("ck_cost_classification_decided_by_whom"),
        ),
        sa.CheckConstraint(
            "state NOT IN ('approved', 'superseded') OR policy_version_id IS NOT NULL",
            name=op.f("ck_cost_classification_approved_cites_policy"),
        ),
        sa.CheckConstraint(
            "(state = 'superseded') = (superseded_at IS NOT NULL)",
            name=op.f("ck_cost_classification_superseded"),
        ),
    )
    op.create_index(
        op.f("ix_cost_classification_target_key"), "cost_classification", ["target_key"]
    )
    for state in ("proposed", "approved"):
        op.create_index(
            f"uq_cost_classification_{state}",
            "cost_classification",
            ["target_key", "effective_from"],
            unique=True,
            postgresql_where=sa.text(f"state = '{state}'"),
        )
    _trigger("cost_classification", CLASSIFICATION_FUNCTION)

    op.create_table(
        "project_phase",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "project_id", sa.BigInteger(), sa.ForeignKey("gitlab_project.id"), nullable=False
        ),
        sa.Column("phase", sa.Text(), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("reason", sa.Text()),
        *_who("set"),
        sa.CheckConstraint(
            "phase IN ('preliminary', 'development', 'post_implementation')",
            name=op.f("ck_project_phase_phase_allowed"),
        ),
        sa.CheckConstraint(
            "reason IS NULL OR length(reason) <= 1000",
            name=op.f("ck_project_phase_reason_length"),
        ),
        sa.UniqueConstraint(
            "project_id", "effective_from", name=op.f("uq_project_phase_project_id_effective_from")
        ),
    )
    op.create_index(op.f("ix_project_phase_project_id"), "project_phase", ["project_id"])
    _trigger("project_phase", FIXED_FUNCTION, WHAT="project phases")


def downgrade() -> None:
    for table in (
        "project_phase",
        "cost_classification",
        "capitalization_policy_version",
        "capitalization_policy",
    ):
        op.execute(f"DROP TRIGGER {table}_transition ON {table}")
        op.execute(f"DROP FUNCTION baluarte_{table}_transition()")
        op.drop_table(table)
