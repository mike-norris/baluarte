"""GitHub Apps created and installed from Baluarte (roadmap M22.3, docs/GITHUB_INTEGRATION.md).

``github_app_setup``: one row per *Create the App* an admin starts for an organization. It holds
the SHA-256 of the one-time ``state`` sent to GitHub, then the App GitHub created (``app_id``,
``slug``) once its manifest code is exchanged, then the connection made when the App is
installed. The App's private key and webhook secret are sealed in ``app_secret`` under the row's
id (``github_app_key:<id>``, ``github_app_webhook_secret:<id>``), never here.

Revision ID: 0071
Revises: 0070
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0071"
down_revision: str | None = "0070"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SECRET_NAMES = (
    "oidc_client_secret",
    "gitlab_token",
    "audit_shipping_es_api_key",
    "audit_shipping_es_password",
    "label_write_token",
    "notifications_smtp_password",
    "notifications_webhook_url",
    "remediation_write_token",
    "template_write_token",
)
NAMED = ", ".join(f"'{name}'" for name in SECRET_NAMES)
PER_CONNECTION = (
    "name ~ '^connection_token:[1-9][0-9]*$' OR name ~ '^connection_webhook_secret:[1-9][0-9]*$'"
)
PER_APP = (
    "name ~ '^github_app_key:[1-9][0-9]*$' OR name ~ '^github_app_webhook_secret:[1-9][0-9]*$'"
)


def _names(allowed: str) -> None:
    op.drop_constraint(op.f("ck_app_secret_name_allowed"), "app_secret", type_="check")
    op.create_check_constraint(op.f("ck_app_secret_name_allowed"), "app_secret", allowed)


def upgrade() -> None:
    op.create_table(
        "github_app_setup",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("workspace_id", sa.BigInteger(), sa.ForeignKey("workspace.id"), nullable=False),
        sa.Column("organization", sa.Text(), nullable=False),
        sa.Column("state_sha256", sa.Text(), nullable=False),
        sa.Column("requested_by", sa.Text(), nullable=False),
        sa.Column(
            "requested_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("app_id", sa.BigInteger()),
        sa.Column("slug", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True)),
        sa.Column("instance_id", sa.BigInteger(), sa.ForeignKey("gitlab_instance.id")),
        sa.Column("installation_id", sa.BigInteger()),
        sa.Column("installed_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("state_sha256", name=op.f("uq_github_app_setup_state_sha256")),
        sa.UniqueConstraint("app_id", name=op.f("uq_github_app_setup_app_id")),
        sa.CheckConstraint(
            "state_sha256 ~ '^[0-9a-f]{64}$'",
            name=op.f("ck_github_app_setup_state_sha256_sha256"),
        ),
        sa.CheckConstraint(
            "(app_id IS NULL) = (slug IS NULL) AND (app_id IS NULL) = (created_at IS NULL)",
            name=op.f("ck_github_app_setup_created_together"),
        ),
        sa.CheckConstraint(
            "(instance_id IS NULL) = (installation_id IS NULL) "
            "AND (instance_id IS NULL) = (installed_at IS NULL)",
            name=op.f("ck_github_app_setup_installed_together"),
        ),
        sa.CheckConstraint(
            "instance_id IS NULL OR app_id IS NOT NULL",
            name=op.f("ck_github_app_setup_installed_after_created"),
        ),
    )
    op.create_index(op.f("ix_github_app_setup_workspace_id"), "github_app_setup", ["workspace_id"])
    _names(f"name IN ({NAMED}) OR {PER_CONNECTION} OR {PER_APP}")


def downgrade() -> None:
    op.execute("DELETE FROM app_secret WHERE name LIKE 'github\\_app\\_%'")
    _names(f"name IN ({NAMED}) OR {PER_CONNECTION}")
    op.drop_table("github_app_setup")
