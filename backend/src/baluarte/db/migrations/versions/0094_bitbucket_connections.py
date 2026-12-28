"""Bitbucket Cloud connections (ADR-0034).

``gitlab_instance.provider`` also allows ``bitbucket``: a connection to one Bitbucket Cloud
workspace, authenticated with an Atlassian API token.

Revision ID: 0094
Revises: 0093
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0094"
down_revision: str | None = "0093"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NAME = "ck_gitlab_instance_provider_allowed"


def upgrade() -> None:
    op.drop_constraint(op.f(NAME), "gitlab_instance", type_="check")
    op.create_check_constraint(
        op.f(NAME), "gitlab_instance", "provider IN ('gitlab', 'github', 'bitbucket')"
    )


def downgrade() -> None:
    # Fails while a Bitbucket connection exists: its evidence is never deleted to downgrade.
    op.drop_constraint(op.f(NAME), "gitlab_instance", type_="check")
    op.create_check_constraint(op.f(NAME), "gitlab_instance", "provider IN ('gitlab', 'github')")
