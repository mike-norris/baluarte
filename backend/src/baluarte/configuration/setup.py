"""First run (docs/SIGN_IN.md): the built-in administrator on a fresh install, and setup
completing when the first administrator signs in."""

import logging
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime

from sqlalchemy import Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from baluarte.auth.local import BUILTIN_USERNAME, ensure_builtin_admin
from baluarte.db.models import SetupState

logger = logging.getLogger(__name__)


def _row(db: Session, *, lock: bool = False) -> SetupState:
    row = db.get(SetupState, 1, with_for_update=lock)
    if row is None:  # the migration inserts it; recreate it if someone deleted it
        row = SetupState(id=1)
        db.add(row)
        db.flush()
    return row


def setup_complete(db: Session) -> bool:
    return _row(db).completed_at is not None


def complete_setup(db: Session, user_id: int) -> bool:
    """Record the first administrator's sign-in; True only the first time."""
    row = _row(db, lock=True)
    if row.completed_at is not None:
        return False
    row.completed_at = datetime.now(UTC)
    row.completed_by_user_id = user_id
    return True


def create_builtin_admin(engine: Engine) -> bool:
    """Create the built-in administrator if this is a fresh install. False when the database is
    not ready yet."""
    try:
        with Session(engine) as db:
            _row(db)
            created = ensure_builtin_admin(db)
            db.commit()
    except SQLAlchemyError as exc:
        logger.info(
            "setup: database not ready for the built-in administrator yet (%s)", type(exc).__name__
        )
        return False
    if created:
        logger.warning(
            "setup: sign in to the web UI as %r with the default password from the quickstart, "
            "then choose a new password; the default works only until then",
            BUILTIN_USERNAME,
        )
    return True


def create_builtin_admin_when_ready(
    engine_provider: Callable[[], Engine | None],
    attempts: int = 60,
    interval: float = 5.0,
) -> threading.Thread:
    """Create the built-in administrator in the background, retrying until migrations have
    run."""

    def run() -> None:
        for _ in range(attempts):
            engine = engine_provider()
            if engine is None or create_builtin_admin(engine):
                return
            time.sleep(interval)
        logger.warning("setup: the database was not ready; the next API start tries again")

    thread = threading.Thread(target=run, name="builtin-admin", daemon=True)
    thread.start()
    return thread
