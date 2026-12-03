"""The deployment's environment: live or sandbox (roadmap M20.1, docs/SANDBOX.md).

``deployment_environment``: one row saying whether this database holds live data or the
sandbox's fictional data. Every database starts as ``live``. Triggers refuse deleting or
truncating the row, and every change but one: ``live`` to ``sandbox`` while the database holds no
users, connections, people or audit events. Once marked, a database never changes back, so
sandbox mode can never run on live data, nor live mode on sandbox data.

Revision ID: 0070
Revises: 0069
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0070"
down_revision: str | None = "0069"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FUNCTION = """
CREATE FUNCTION baluarte_deployment_environment_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'UPDATE'
        AND OLD.environment = 'live'
        AND NEW.environment = 'sandbox'
        AND NEW.id = OLD.id
        AND NOT EXISTS (SELECT 1 FROM app_user)
        AND NOT EXISTS (SELECT 1 FROM gitlab_instance)
        AND NOT EXISTS (SELECT 1 FROM person)
        AND NOT EXISTS (SELECT 1 FROM audit_event)
    THEN
        RETURN NEW;
    END IF;
    RAISE EXCEPTION 'the deployment environment is set once, on an empty database, and never changed'
        USING ERRCODE = 'restrict_violation';
END;
$$
"""


def upgrade() -> None:
    op.create_table(
        "deployment_environment",
        sa.Column("id", sa.SmallInteger(), primary_key=True),
        sa.Column("environment", sa.Text(), nullable=False),
        sa.Column(
            "set_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("id = 1", name=op.f("ck_deployment_environment_one_row")),
        sa.CheckConstraint(
            "environment IN ('live', 'sandbox')",
            name=op.f("ck_deployment_environment_environment_known"),
        ),
    )
    op.execute("INSERT INTO deployment_environment (id, environment) VALUES (1, 'live')")
    op.execute(FUNCTION)
    op.execute(
        "CREATE TRIGGER deployment_environment_guard BEFORE UPDATE OR DELETE "
        "ON deployment_environment FOR EACH ROW "
        "EXECUTE FUNCTION baluarte_deployment_environment_guard()"
    )
    op.execute(
        "CREATE TRIGGER deployment_environment_no_truncate BEFORE TRUNCATE "
        "ON deployment_environment FOR EACH STATEMENT "
        "EXECUTE FUNCTION baluarte_deployment_environment_guard()"
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER deployment_environment_no_truncate ON deployment_environment")
    op.execute("DROP TRIGGER deployment_environment_guard ON deployment_environment")
    op.execute("DROP FUNCTION baluarte_deployment_environment_guard()")
    op.drop_table("deployment_environment")
