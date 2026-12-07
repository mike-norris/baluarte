"""Require MFA moves to the compliance profile and applies to every way of signing in (roadmap
M23.2, docs/SIGN_IN.md).

A ``require_mfa`` stored with the identity provider settings becomes the profile's setting. A
profile not chosen yet keeps it without frameworks, so it still counts as not chosen.

Revision ID: 0074
Revises: 0073
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0074"
down_revision: str | None = "0073"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        INSERT INTO app_setting (key, value, updated_by)
        SELECT 'operations',
               jsonb_build_object('settings', jsonb_build_object('require_mfa', true)),
               'migration:0074'
        FROM app_setting
        WHERE key = 'oidc' AND value->>'require_mfa' = 'true'
        ON CONFLICT (key) DO UPDATE
        SET value = jsonb_set(
            app_setting.value, '{settings}',
            coalesce(app_setting.value->'settings', '{}'::jsonb) || '{"require_mfa": true}'
        )
        """
    )
    op.execute("UPDATE app_setting SET value = value - 'require_mfa' WHERE key = 'oidc'")


def downgrade() -> None:
    op.execute(
        """
        UPDATE app_setting SET value = value || jsonb_build_object(
            'require_mfa',
            coalesce((SELECT (o.value->'settings'->>'require_mfa')::boolean
                      FROM app_setting o WHERE o.key = 'operations'), false)
        )
        WHERE key = 'oidc'
        """
    )
    op.execute(
        "UPDATE app_setting SET value = value #- '{settings,require_mfa}' WHERE key = 'operations'"
    )
