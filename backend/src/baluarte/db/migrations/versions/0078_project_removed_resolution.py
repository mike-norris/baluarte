"""Findings on removed projects close.

Adds ``project_removed`` as a finding resolution: a project GitLab or GitHub no longer returns,
missing from three project discoveries in a row, has its open and excepted findings resolved
(docs/EVALUATION.md, ADR-0030).

Revision ID: 0078
Revises: 0077
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0078"
down_revision: str | None = "0077"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_BEFORE = ("passed", "no_longer_applies", "project_archived", "project_excluded")


def _resolutions(*resolutions: str, validate: bool = True) -> None:
    op.drop_constraint(op.f("ck_finding_resolution_allowed"), "finding", type_="check")
    allowed = ", ".join(f"'{resolution}'" for resolution in resolutions)
    # NOT VALID on downgrade: findings already resolved as project_removed stay, and only new or
    # changed rows are checked.
    op.execute(
        "ALTER TABLE finding ADD CONSTRAINT ck_finding_resolution_allowed "
        f"CHECK (resolution IN ({allowed})){'' if validate else ' NOT VALID'}"
    )


def upgrade() -> None:
    _resolutions(*_BEFORE, "project_removed")


def downgrade() -> None:
    _resolutions(*_BEFORE, validate=False)
