"""GitHub sign-in (roadmap M23.3, docs/SIGN_IN.md).

``workspace.github_team_roles``: the GitHub organization teams that grant each role in a
workspace other than the default, {"admin": ["team-slug", ...]}. Kept apart from
``group_roles``, so a team and an identity provider group with the same name never grant each
other's roles. The default workspace's teams are in the GitHub sign-in settings.

The settings entered in the web UI are stored as ``github_signin`` and the OAuth App's client
secret as ``github_signin_client_secret``.

Revision ID: 0075
Revises: 0074
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0075"
down_revision: str | None = "0074"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SETTING_KEYS = (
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
    "finding_deadlines",
)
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
PATTERNS = (
    " OR name ~ '^connection_token:[1-9][0-9]*$'"
    " OR name ~ '^connection_webhook_secret:[1-9][0-9]*$'"
    " OR name ~ '^github_app_key:[1-9][0-9]*$'"
    " OR name ~ '^github_app_webhook_secret:[1-9][0-9]*$'"
    " OR name ~ '^connection_relay_token:[1-9][0-9]*$'"
)


def _in(values: Sequence[str]) -> str:
    return ", ".join(f"'{value}'" for value in values)


def _constraints(keys: Sequence[str], names: Sequence[str]) -> None:
    setting = op.f("ck_app_setting_key_allowed")
    op.drop_constraint(setting, "app_setting", type_="check")
    op.create_check_constraint(setting, "app_setting", f"key IN ({_in(keys)})")
    secret = op.f("ck_app_secret_name_allowed")
    op.drop_constraint(secret, "app_secret", type_="check")
    op.create_check_constraint(secret, "app_secret", f"name IN ({_in(names)}){PATTERNS}")


def upgrade() -> None:
    op.add_column("workspace", sa.Column("github_team_roles", JSONB(), nullable=True))
    op.create_check_constraint(
        op.f("ck_workspace_github_team_roles_object"),
        "workspace",
        "github_team_roles IS NULL OR jsonb_typeof(github_team_roles) = 'object'",
    )
    _constraints((*SETTING_KEYS, "github_signin"), (*SECRET_NAMES, "github_signin_client_secret"))


def downgrade() -> None:
    op.execute("DELETE FROM app_setting WHERE key = 'github_signin'")
    op.execute("DELETE FROM app_secret WHERE name = 'github_signin_client_secret'")
    _constraints(SETTING_KEYS, SECRET_NAMES)
    op.drop_constraint(op.f("ck_workspace_github_team_roles_object"), "workspace", type_="check")
    op.drop_column("workspace", "github_team_roles")
