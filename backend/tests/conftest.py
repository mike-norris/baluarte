import os
import secrets
from collections.abc import Iterator

import pytest
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import URL, make_url

from baluarte.configuration import effective
from baluarte.db.migrate import upgrade


@pytest.fixture(autouse=True)
def no_stored_settings(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Settings come only from the environment unless a test points the store at a database."""
    monkeypatch.setattr(effective, "engine_provider", lambda: None)
    effective.invalidate()
    yield
    effective.invalidate()


@pytest.fixture
def project_time_recorded_before_m29_3(monkeypatch: pytest.MonkeyPatch) -> None:
    """Native time may name a project alone, as entries made before M29.3 do (ADR-0032)."""
    from baluarte.timecapture import records

    monkeypatch.setattr(records, "_check_not_project", lambda target, kept=None: None)


def _admin_url() -> URL:
    raw = os.environ.get("BALUARTE_TEST_DATABASE_URL", "")
    if not raw:
        message = "BALUARTE_TEST_DATABASE_URL is not set"
        if os.environ.get("BALUARTE_REQUIRE_DB_TESTS") == "1":
            pytest.fail(message)
        pytest.skip(message)
    return make_url(raw).set(drivername="postgresql+psycopg")


@pytest.fixture
def database_url() -> Iterator[URL]:
    """URL of a new, empty database that is dropped after the test."""
    admin_url = _admin_url()
    name = f"baluarte_test_{secrets.token_hex(6)}"
    admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.execute(text(f'CREATE DATABASE "{name}"'))
    try:
        yield admin_url.set(database=name)
    finally:
        with admin.connect() as connection:
            connection.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()


@pytest.fixture
def empty_engine(database_url: URL) -> Iterator[Engine]:
    engine = create_engine(database_url)
    yield engine
    engine.dispose()


@pytest.fixture(scope="session")
def migrated_template() -> Iterator[str]:
    """A database migrated once per test session, copied for each test that needs one."""
    admin_url = _admin_url()
    name = f"baluarte_template_{secrets.token_hex(6)}"
    admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.execute(text(f'CREATE DATABASE "{name}"'))
    engine = create_engine(admin_url.set(database=name))
    try:
        upgrade(engine)
        engine.dispose()
        yield name
    finally:
        engine.dispose()
        with admin.connect() as connection:
            connection.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()


@pytest.fixture
def migrated_engine(database_url: URL, migrated_template: str) -> Iterator[Engine]:
    """The test's database, replaced by a copy of the migrated template."""
    admin = create_engine(_admin_url(), isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.execute(text(f'DROP DATABASE "{database_url.database}"'))
        connection.execute(
            text(f'CREATE DATABASE "{database_url.database}" TEMPLATE "{migrated_template}"')
        )
    admin.dispose()
    engine = create_engine(database_url)
    yield engine
    engine.dispose()
