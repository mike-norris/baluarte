"""Exceptions reassessed before they expire (roadmap M15.5b, docs/EVIDENCE_MANAGEMENT.md).

For ``policy_exception`` and ``template_exception``:

- ``reassesses_id``: a request that reassesses an approved exception cites it. While the old one
  is in force, its reassessment may wait for a decision beside it; approving the reassessment
  ends the old one as ``replaced``. Only one reassessment of an exception waits at a time.
- ``replaced``: a new state, reached only from ``approved``, before ``expires_at``, while a
  reassessment citing it is requested (trigger).
- ``expiry_notified_at``: when its requester and approver were told it expires soon. Set once.

The transition triggers keep ``reassesses_id`` fixed, allow ``approved -> replaced`` and allow
setting ``expiry_notified_at`` once without changing anything else. ``notification`` accepts the
``exceptions_expiring`` event.

Revision ID: 0054
Revises: 0053
"""

import importlib.util
from collections.abc import Sequence
from pathlib import Path

import sqlalchemy as sa
from alembic import op

revision: str = "0054"
down_revision: str | None = "0053"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

STATES_BEFORE = ("requested", "approved", "rejected", "revoked", "expired")
STATES = (*STATES_BEFORE, "replaced")
EVENTS_BEFORE = (
    "new_findings",
    "collection_unhealthy",
    "collection_recovered",
    "review_waiting",
    "weekly_digest",
    "findings_overdue",
)
EVENTS = (*EVENTS_BEFORE, "exceptions_expiring")

# table: (label in messages, what was requested, the active index's columns, original migration)
TABLES = {
    "policy_exception": (
        "policy exception",
        "NEW.id, NEW.instance_id, NEW.project_id, NEW.policy_name, NEW.rule_id, "
        "NEW.justification, NEW.requested_by_user_id, NEW.requested_at, NEW.expires_at, "
        "NEW.reassesses_id",
        ["project_id", "policy_name", "rule_id"],
        "0010_policy_exceptions.py",
    ),
    "template_exception": (
        "template exception",
        "NEW.id, NEW.workspace_id, NEW.instance_id, NEW.project_id, NEW.setting, "
        "NEW.justification, NEW.requested_by_user_id, NEW.requested_at, NEW.expires_at, "
        "NEW.reassesses_id",
        ["project_id", "setting"],
        "0039_template_exceptions.py",
    ),
}
DECISION = (
    "NEW.decided_by_user_id, NEW.decided_at, NEW.decision_note, NEW.development_decision, "
    "NEW.ended_by_user_id, NEW.ended_at, NEW.end_note"
)
ACTIVE = "state = 'approved' OR (state = 'requested' AND reassesses_id IS NULL)"


def _old(text: str) -> str:
    return text.replace("NEW.", "OLD.")


FUNCTION = """
CREATE OR REPLACE FUNCTION baluarte_%TABLE%_transition() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION '%TABLE% rows cannot be deleted'
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;
    IF (%REQUESTED%) IS DISTINCT FROM (%OLD_REQUESTED%) THEN
        RAISE EXCEPTION 'what a %LABEL% requested cannot change'
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;
    IF OLD.expiry_notified_at IS NOT NULL
       AND NEW.expiry_notified_at IS DISTINCT FROM OLD.expiry_notified_at THEN
        RAISE EXCEPTION 'a %LABEL% expiry notice is recorded once'
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;
    IF NEW.state = OLD.state THEN
        IF (%DECISION%) IS DISTINCT FROM (%OLD_DECISION%) THEN
            RAISE EXCEPTION 'a %LABEL% changes only with its state'
                USING ERRCODE = 'integrity_constraint_violation';
        END IF;
        RETURN NEW;
    END IF;
    IF OLD.state = 'requested' AND NEW.state IN ('approved', 'rejected') THEN
        IF OLD.decided_at IS NOT NULL OR NEW.ended_at IS NOT NULL THEN
            RAISE EXCEPTION 'invalid %LABEL% decision'
                USING ERRCODE = 'integrity_constraint_violation';
        END IF;
        IF NEW.state = 'approved' AND OLD.expires_at <= now() THEN
            RAISE EXCEPTION 'an expired %LABEL% cannot be approved'
                USING ERRCODE = 'integrity_constraint_violation';
        END IF;
        RETURN NEW;
    END IF;
    IF (OLD.state IN ('requested', 'approved') AND NEW.state IN ('revoked', 'expired'))
       OR (OLD.state = 'approved' AND NEW.state = 'replaced') THEN
        IF (%DECIDED%) IS DISTINCT FROM (%OLD_DECIDED%) THEN
            RAISE EXCEPTION 'a %LABEL% decision cannot change'
                USING ERRCODE = 'integrity_constraint_violation';
        END IF;
        IF NEW.state = 'expired' AND OLD.expires_at > now() THEN
            RAISE EXCEPTION 'a %LABEL% cannot expire before expires_at'
                USING ERRCODE = 'integrity_constraint_violation';
        END IF;
        IF NEW.state = 'replaced' THEN
            IF OLD.expires_at <= now() THEN
                RAISE EXCEPTION 'an expired %LABEL% cannot be replaced'
                    USING ERRCODE = 'integrity_constraint_violation';
            END IF;
            IF NOT EXISTS (
                SELECT 1 FROM %TABLE% WHERE reassesses_id = OLD.id AND state = 'requested'
            ) THEN
                RAISE EXCEPTION 'a %LABEL% is replaced only by its reassessment'
                    USING ERRCODE = 'integrity_constraint_violation';
            END IF;
        END IF;
        RETURN NEW;
    END IF;
    RAISE EXCEPTION '%LABEL% cannot change from % to %', OLD.state, NEW.state
        USING ERRCODE = 'integrity_constraint_violation';
END;
$$
"""


def _function(table: str) -> str:
    label, requested, _columns, _origin = TABLES[table]
    decided = "NEW.decided_by_user_id, NEW.decided_at, NEW.decision_note, NEW.development_decision"
    # Placeholders filled from the fixed names above; nothing comes from input.
    values = {
        "%TABLE%": table,
        "%LABEL%": label,
        "%OLD_REQUESTED%": _old(requested),
        "%REQUESTED%": requested,
        "%OLD_DECISION%": _old(DECISION),
        "%DECISION%": DECISION,
        "%OLD_DECIDED%": _old(decided),
        "%DECIDED%": decided,
    }
    text = FUNCTION
    for placeholder, value in values.items():
        text = text.replace(placeholder, value)
    return text


def _original_function(table: str) -> str:
    path = Path(__file__).with_name(TABLES[table][3])
    spec = importlib.util.spec_from_file_location(f"original_{table}", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    function: str = module.TRANSITION_FUNCTION
    return function.replace("CREATE FUNCTION", "CREATE OR REPLACE FUNCTION", 1)


def _in(values: Sequence[str]) -> str:
    return ", ".join(f"'{value}'" for value in values)


def _check(table: str, name: str, condition: str) -> None:
    op.drop_constraint(op.f(f"ck_{table}_{name}"), table, type_="check")
    op.create_check_constraint(op.f(f"ck_{table}_{name}"), table, condition)


def _events(values: Sequence[str]) -> None:
    _check("notification", "event_type_allowed", f"event_type IN ({_in(values)})")


def upgrade() -> None:
    for table, (_label, _requested, columns, _origin) in TABLES.items():
        op.add_column(table, sa.Column("reassesses_id", sa.BigInteger(), nullable=True))
        op.add_column(
            table, sa.Column("expiry_notified_at", sa.DateTime(timezone=True), nullable=True)
        )
        op.create_foreign_key(
            op.f(f"fk_{table}_reassesses_id_{table}"), table, table, ["reassesses_id"], ["id"]
        )
        op.create_check_constraint(
            op.f(f"ck_{table}_reassesses_another"), table, "reassesses_id <> id"
        )
        _check(table, "state_allowed", f"state IN ({_in(STATES)})")
        _check(
            table,
            "ended_has_time",
            "(state IN ('revoked', 'expired', 'replaced')) = (ended_at IS NOT NULL)",
        )
        op.drop_index(f"uq_{table}_active", table_name=table)
        op.create_index(
            f"uq_{table}_active", table, columns, unique=True, postgresql_where=sa.text(ACTIVE)
        )
        op.create_index(
            f"uq_{table}_reassessment",
            table,
            ["reassesses_id"],
            unique=True,
            postgresql_where=sa.text("state = 'requested'"),
        )
        op.execute(_function(table))
    _events(EVENTS)


def downgrade() -> None:
    bind = op.get_bind()
    for table in TABLES:
        waiting = bind.execute(
            sa.select(sa.func.count())
            .select_from(sa.table(table))
            .where(sa.column("reassesses_id").is_not(None), sa.column("state") == "requested")
        ).scalar_one()
        if waiting:
            raise RuntimeError(
                f"{waiting} {table} reassessments wait for a decision; decide them first"
            )
    op.execute("DELETE FROM notification WHERE event_type = 'exceptions_expiring'")
    _events(EVENTS_BEFORE)
    for table, (_label, _requested, columns, _origin) in TABLES.items():
        # A replaced exception ended early, like a revoked one, but has no person who ended it.
        op.execute(f"ALTER TABLE {table} DISABLE TRIGGER USER")
        op.execute(
            sa.update(sa.table(table, sa.column("state")))
            .where(sa.column("state") == "replaced")
            .values(state="expired")
        )
        op.execute(f"ALTER TABLE {table} ENABLE TRIGGER USER")
        op.execute(_original_function(table))
        op.drop_index(f"uq_{table}_reassessment", table_name=table)
        op.drop_index(f"uq_{table}_active", table_name=table)
        op.create_index(
            f"uq_{table}_active",
            table,
            columns,
            unique=True,
            postgresql_where=sa.text("state IN ('requested', 'approved')"),
        )
        _check(
            table,
            "ended_has_time",
            "(state IN ('revoked', 'expired')) = (ended_at IS NOT NULL)",
        )
        _check(table, "state_allowed", f"state IN ({_in(STATES_BEFORE)})")
        op.drop_constraint(op.f(f"ck_{table}_reassesses_another"), table, type_="check")
        op.drop_constraint(op.f(f"fk_{table}_reassesses_id_{table}"), table, type_="foreignkey")
        op.drop_column(table, "expiry_notified_at")
        op.drop_column(table, "reassesses_id")
