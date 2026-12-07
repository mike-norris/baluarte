"""Local accounts and the built-in administrator (roadmap M23.1, docs/SIGN_IN.md).

``local_account``: a local account's username and scrypt password hash, lockout state and
whether it is the built-in administrator. ``local_role``: the roles an administrator gave it per
workspace. ``user_session.password_pending``: signed in, with a new password still to choose.

The setup code is gone: ``setup_session`` is dropped with the code columns of ``setup_state``,
which gains ``builtin_admin_created_at`` so the built-in administrator is created only once.

Revision ID: 0073
Revises: 0072
"""

from collections.abc import Sequence
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision: str = "0073"
down_revision: str | None = "0072"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ROLES = "'admin', 'analyst', 'auditor', 'manager', 'finance'"


def _now(name: str) -> sa.Column[datetime]:
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)


def upgrade() -> None:
    op.create_table(
        "local_account",
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("username", sa.Text(), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column(
            "must_change_password", sa.Boolean(), server_default=sa.text("true"), nullable=False
        ),
        sa.Column("builtin", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("disabled_at", sa.DateTime(timezone=True)),
        sa.Column("failed_attempts", sa.SmallInteger(), server_default="0", nullable=False),
        sa.Column("locked_until", sa.DateTime(timezone=True)),
        sa.Column("password_changed_at", sa.DateTime(timezone=True)),
        _now("created_at"),
        sa.CheckConstraint(
            "username = lower(username)", name=op.f("ck_local_account_username_lowercase")
        ),
        sa.CheckConstraint(
            "username ~ '^[a-z0-9][a-z0-9._-]{0,63}$'",
            name=op.f("ck_local_account_username_format"),
        ),
        sa.CheckConstraint(
            "failed_attempts >= 0", name=op.f("ck_local_account_failed_attempts_nonnegative")
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["app_user.id"],
            name=op.f("fk_local_account_user_id_app_user"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("user_id", name=op.f("pk_local_account")),
        sa.UniqueConstraint("username", name=op.f("uq_local_account_username")),
    )
    op.create_table(
        "local_role",
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("workspace_id", sa.BigInteger(), nullable=False),
        sa.Column("role", sa.Text(), nullable=False),
        sa.CheckConstraint(f"role IN ({ROLES})", name=op.f("ck_local_role_role_allowed")),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["local_account.user_id"],
            name=op.f("fk_local_role_user_id_local_account"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspace.id"],
            name=op.f("fk_local_role_workspace_id_workspace"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("user_id", "workspace_id", "role", name=op.f("pk_local_role")),
    )
    op.add_column(
        "user_session",
        sa.Column(
            "password_pending", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
    )
    op.create_check_constraint(
        op.f("ck_user_session_one_step_pending"),
        "user_session",
        "NOT (mfa_pending AND password_pending)",
    )

    op.drop_index(op.f("ix_setup_session_expires_at"), table_name="setup_session")
    op.drop_table("setup_session")
    op.drop_constraint(op.f("ck_setup_state_code_cleared"), "setup_state", type_="check")
    op.drop_constraint(op.f("ck_setup_state_code_digest_sha256"), "setup_state", type_="check")
    op.drop_constraint(
        op.f("ck_setup_state_failed_attempts_nonnegative"), "setup_state", type_="check"
    )
    for column in ("code_digest", "code_issued_at", "failed_attempts", "failures_since"):
        op.drop_column("setup_state", column)
    op.add_column("setup_state", sa.Column("builtin_admin_created_at", sa.DateTime(timezone=True)))


def downgrade() -> None:
    op.drop_column("setup_state", "builtin_admin_created_at")
    op.add_column("setup_state", sa.Column("code_digest", sa.Text()))
    op.add_column("setup_state", sa.Column("code_issued_at", sa.DateTime(timezone=True)))
    op.add_column(
        "setup_state",
        sa.Column("failed_attempts", sa.Integer(), server_default="0", nullable=False),
    )
    op.add_column("setup_state", sa.Column("failures_since", sa.DateTime(timezone=True)))
    op.create_check_constraint(
        op.f("ck_setup_state_failed_attempts_nonnegative"), "setup_state", "failed_attempts >= 0"
    )
    op.create_check_constraint(
        op.f("ck_setup_state_code_digest_sha256"), "setup_state", "code_digest ~ '^[0-9a-f]{64}$'"
    )
    op.create_check_constraint(
        op.f("ck_setup_state_code_cleared"),
        "setup_state",
        "completed_at IS NULL OR code_digest IS NULL",
    )
    op.create_table(
        "setup_session",
        sa.Column("token_digest", sa.Text(), nullable=False),
        _now("created_at"),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "token_digest ~ '^[0-9a-f]{64}$'", name=op.f("ck_setup_session_token_digest_sha256")
        ),
        sa.CheckConstraint(
            "expires_at > created_at", name=op.f("ck_setup_session_expires_after_created")
        ),
        sa.PrimaryKeyConstraint("token_digest", name=op.f("pk_setup_session")),
    )
    op.create_index(
        op.f("ix_setup_session_expires_at"), "setup_session", ["expires_at"], unique=False
    )
    op.drop_constraint(op.f("ck_user_session_one_step_pending"), "user_session", type_="check")
    op.drop_column("user_session", "password_pending")
    op.drop_table("local_role")
    op.drop_table("local_account")
