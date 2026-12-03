"""``baluarte-sandbox``: prepare the sandbox's database (roadmap M20, docs/SANDBOX.md).

``baluarte-sandbox init`` marks an empty, migrated database as the sandbox's. It runs only with
``BALUARTE_SANDBOX=true``, and the database refuses it once it holds users, connections, people
or audit events. Running it again on a sandbox database does nothing.

``baluarte-sandbox seed`` marks the database the same way, then fills it with fictional data
dated from the start of today (UTC): ``baluarte.sandbox.seed``. A database that already holds a
connection is left as it is.
"""

import argparse
import logging
import sys
from datetime import UTC, datetime

from sqlalchemy import Engine, create_engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from baluarte.config import database_url
from baluarte.db.migrate import wait_for_database
from baluarte.sandbox import database_environment, install_outbound_guard, mark_sandbox
from baluarte.sandbox.acting import ActingRefused
from baluarte.settings import ConfigurationError, configure_logging_from_env

logger = logging.getLogger(__name__)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="baluarte-sandbox", description="Prepare the Baluarte sandbox's database."
    )
    parser.add_argument(
        "command",
        choices=["init", "seed"],
        help="init: mark an empty database as the sandbox; seed: mark it and fill it",
    )
    parser.add_argument(
        "--timeout", type=float, default=120.0, help="seconds to wait for the database"
    )
    args = parser.parse_args(argv)
    configure_logging_from_env()
    try:
        engine = create_engine(database_url(), connect_args={"connect_timeout": 5})
        wait_for_database(engine, args.timeout)
        with Session(engine) as db:
            mark_sandbox(db)
            db.commit()
            held = database_environment(db)
    except ConfigurationError as exc:
        print(f"baluarte-sandbox: {exc}", file=sys.stderr)
        return 2
    except SQLAlchemyError as exc:
        # Most likely the database already holds data: it refuses to become the sandbox.
        print(
            "baluarte-sandbox: the database refused to become the sandbox "
            f"({type(exc).__name__}); the sandbox needs its own, empty database",
            file=sys.stderr,
        )
        return 1
    print(f"database environment: {held}")
    if args.command == "seed":
        return _seed(engine)
    return 0


def _seed(engine: Engine) -> int:
    from baluarte.sandbox.seed import seed

    # The fictional providers answer in-process; anything else would be refused.
    install_outbound_guard()
    # The personas' requests stay in-process; logged as HTTP they would look like calls out.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    today = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    try:
        seeded = seed(engine, today)
    except ActingRefused as exc:
        print(f"baluarte-sandbox: seeding stopped: {exc}", file=sys.stderr)
        return 1
    if seeded is None:
        print("already seeded: left as it is")
        return 0
    if seeded.unanswered:
        logger.warning("sandbox: unanswered provider requests: %s", ", ".join(seeded.unanswered))
    print(
        f"seeded for {today.date().isoformat()}: "
        + ", ".join(f"{count} {kind}" for kind, count in sorted(seeded.jobs.items()))
    )
    return 0
