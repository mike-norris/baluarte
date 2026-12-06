"""Webhook deliveries pulled from a relay (roadmap M22.5, docs/WEBHOOK_RELAY.md).

``webhook_relay``: at most one per connection. A deployment GitHub cannot reach has GitHub
deliver its webhooks to a relay outside the network; the worker pulls them from ``url`` with a
pull token sealed in ``app_secret`` as ``connection_relay_token:<connection id>``, never here.
``lease_owner`` and ``lease_until`` keep two workers from pulling the same relay at once; the
other columns say how the last pulls went, for the Webhook panel.

``webhook_delivery.via``: whether GitHub delivered it ``direct`` or it was pulled from the
``relay``.

Revision ID: 0072
Revises: 0071
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0072"
down_revision: str | None = "0071"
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
RELAY = "name ~ '^connection_relay_token:[1-9][0-9]*$'"


def _names(allowed: str) -> None:
    op.drop_constraint(op.f("ck_app_secret_name_allowed"), "app_secret", type_="check")
    op.create_check_constraint(op.f("ck_app_secret_name_allowed"), "app_secret", allowed)


def upgrade() -> None:
    op.create_table(
        "webhook_relay",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "instance_id", sa.BigInteger(), sa.ForeignKey("gitlab_instance.id"), nullable=False
        ),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("created_by", sa.Text(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "next_pull_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("lease_owner", sa.Text()),
        sa.Column("lease_until", sa.DateTime(timezone=True)),
        sa.Column("last_pulled_at", sa.DateTime(timezone=True)),
        sa.Column("last_success_at", sa.DateTime(timezone=True)),
        sa.Column("last_error", sa.Text()),
        sa.Column("waiting", sa.Integer()),
        sa.Column("pulled", sa.BigInteger(), server_default="0", nullable=False),
        sa.Column("refused", sa.BigInteger(), server_default="0", nullable=False),
        # Why the latest refused delivery was refused, and when: refusals are not recorded.
        sa.Column("last_refused_at", sa.DateTime(timezone=True)),
        sa.Column("last_refusal", sa.Text()),
        sa.UniqueConstraint("instance_id", name=op.f("uq_webhook_relay_instance_id")),
        sa.CheckConstraint("url ~ '^https://'", name=op.f("ck_webhook_relay_https")),
        sa.CheckConstraint(
            "pulled >= 0 AND refused >= 0 AND (waiting IS NULL OR waiting >= 0)",
            name=op.f("ck_webhook_relay_counts"),
        ),
    )
    op.add_column(
        "webhook_delivery",
        sa.Column("via", sa.Text(), server_default="direct", nullable=False),
    )
    op.create_check_constraint(
        op.f("ck_webhook_delivery_via_allowed"), "webhook_delivery", "via IN ('direct', 'relay')"
    )
    _names(f"name IN ({NAMED}) OR {PER_CONNECTION} OR {PER_APP} OR {RELAY}")


def downgrade() -> None:
    op.execute("DELETE FROM app_secret WHERE name LIKE 'connection\\_relay\\_token:%'")
    _names(f"name IN ({NAMED}) OR {PER_CONNECTION} OR {PER_APP}")
    op.drop_constraint(op.f("ck_webhook_delivery_via_allowed"), "webhook_delivery", type_="check")
    op.drop_column("webhook_delivery", "via")
    op.drop_table("webhook_relay")
