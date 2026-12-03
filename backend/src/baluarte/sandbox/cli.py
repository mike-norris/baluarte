"""``baluarte-sandbox``: prepare the sandbox's database (roadmap M20, docs/SANDBOX.md).

``baluarte-sandbox init`` marks an empty, migrated database as the sandbox's. It runs only with
``BALUARTE_SANDBOX=true``, and the database refuses it once it holds users, connections, people
or audit events. Running it again on a sandbox database does nothing.
"""

import argparse
import logging
import sys

from sqlalchemy import create_engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from baluarte.config import database_url
from baluarte.db.migrate import wait_for_database
from baluarte.sandbox import database_environment, mark_sandbox
from baluarte.settings import ConfigurationError, configure_logging_from_env

logger = logging.getLogger(__name__)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="baluarte-sandbox", description="Prepare the Baluarte sandbox's database."
    )
    parser.add_argument("command", choices=["init"], help="mark an empty database as the sandbox")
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
    return 0
