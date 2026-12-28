"""Re-read default-branch commits once, so a repository's first commit is recognised.

A repository's first commit has no parents and could not have come from a merge request or
pull request; collection now records it as ``initial`` and the change rules pass it. Clearing
``change_cursor.last_commit_at`` makes the next collection list each project's commits again
from the start of its history; commits already recorded are skipped unless they are first
commits, which are recorded again.

Revision ID: 0093
Revises: 0092
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0093"
down_revision: str | None = "0092"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("UPDATE change_cursor SET last_commit_at = NULL")


def downgrade() -> None:
    # Nothing to undo: the next collection moves the cursor forward again.
    pass
