"""The instance registry's SQL (deploy/registry/supabase/registry.sql, ADR-0033)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import URL

REGISTRY_SQL = Path(__file__).parents[2] / "deploy" / "registry" / "supabase" / "registry.sql"
CHECK_IN_SIGNATURE = (
    "public.baluarte_check_in(uuid, text, text, text, inet, integer, text[], text[])"
)
CHECK_IN = text(
    "select token, status from public.baluarte_check_in("
    "cast(:token as uuid), :level, :version, :host, cast(:ip as inet),"
    " :repositories, cast(:git_systems as text[]), cast(:frameworks as text[]))"
)

SUPABASE_ROLES = text(
    "do $$ declare r text; begin"
    " foreach r in array array['anon', 'authenticated', 'service_role'] loop"
    " if not exists (select 1 from pg_roles where rolname = r) then"
    " execute format('create role %I nologin', r); end if; end loop; end $$"
)


@pytest.fixture
def registry(database_url: URL) -> Iterator[Engine]:
    engine = create_engine(database_url, isolation_level="AUTOCOMMIT")
    with engine.connect() as connection:
        connection.execute(SUPABASE_ROLES)
        sql = REGISTRY_SQL.read_text()
        dbapi = connection.connection.dbapi_connection
        # Twice: the script must be safe to run again.
        for _ in range(2):
            dbapi.execute(sql)  # type: ignore[union-attr]
    yield engine
    engine.dispose()


def check_in(engine: Engine, **given: Any) -> tuple[Any, str]:
    values: dict[str, Any] = {
        "token": None,
        "level": "limited",
        "version": "0.9.0",
        "host": "baluarte.example.com",
        "ip": "203.0.113.7",
        "repositories": None,
        "git_systems": None,
        "frameworks": None,
    } | given
    with engine.connect() as connection:
        row = connection.execute(CHECK_IN, values).one()
    return row.token, row.status


def instance(engine: Engine, token: Any) -> Any:
    with engine.connect() as connection:
        return connection.execute(
            text("select * from public.baluarte_instance where token = :t"), {"t": token}
        ).one()


def test_registers_then_checks_in(registry: Engine) -> None:
    token, status = check_in(registry)
    assert status == "registered"
    assert token is not None

    again, status = check_in(registry, token=str(token), version="0.9.1", host="Other.Example")
    assert (again, status) == (token, "checked_in")
    row = instance(registry, token)
    assert row.check_ins == 2
    assert row.version == "0.9.1"
    assert row.host == "other.example"
    assert str(row.ip) == "203.0.113.7"


def test_unknown_token_registers_a_new_instance(registry: Engine) -> None:
    unknown = "6b4f0a3e-1c1d-4a52-9d0e-0f6f3b1e2c11"
    token, status = check_in(registry, token=unknown)
    assert status == "registered"
    assert str(token) != unknown


def test_limited_keeps_no_extended_fields(registry: Engine) -> None:
    token, _ = check_in(
        registry,
        level="extended",
        repositories=12,
        git_systems=["gitlab", "github", "gitlab", "<script>"],
        frameworks=["SOC 2", "ISO 27001"],
    )
    row = instance(registry, token)
    assert row.repositories == 12
    assert row.git_systems == ["github", "gitlab"]
    assert row.frameworks == ["ISO 27001", "SOC 2"]

    check_in(registry, token=str(token), repositories=12, git_systems=["gitlab"])
    row = instance(registry, token)
    assert (row.level, row.repositories, row.git_systems, row.frameworks) == (
        "limited",
        None,
        None,
        None,
    )


@pytest.mark.parametrize(
    "given",
    [
        {"level": "everything"},
        {"version": "0.9.0; drop table x"},
        {"host": "a b"},
        {"host": "x" * 254},
        {"level": "extended", "repositories": -1},
    ],
)
def test_refuses_a_body_that_does_not_fit(registry: Engine, given: dict[str, Any]) -> None:
    assert check_in(registry, **given) == (None, "refused")


def test_limits_registrations_per_address(registry: Engine) -> None:
    for _ in range(20):
        assert check_in(registry, ip="198.51.100.9")[1] == "registered"
    assert check_in(registry, ip="198.51.100.9") == (None, "too_many")
    assert check_in(registry, ip="198.51.100.10")[1] == "registered"


def test_archives_silent_instances_and_reactivates_them(registry: Engine) -> None:
    silent, _ = check_in(registry)
    recent, _ = check_in(registry)
    with registry.connect() as connection:
        connection.execute(
            text(
                "update public.baluarte_instance"
                " set last_seen_at = now() - interval '91 days' where token = :t"
            ),
            {"t": silent},
        )
        archived = connection.execute(text("select public.baluarte_archive_silent()")).scalar()
    assert archived == 1
    assert instance(registry, silent).archived_at is not None
    assert instance(registry, recent).archived_at is None

    assert check_in(registry, token=str(silent)) == (silent, "reactivated")
    assert instance(registry, silent).archived_at is None


def test_public_roles_cannot_read_or_call(registry: Engine) -> None:
    with registry.connect() as connection:
        for role in ("anon", "authenticated"):
            for privilege, target in (
                ("has_table_privilege", "'public.baluarte_instance', 'select'"),
                ("has_table_privilege", "'public.baluarte_instance', 'insert'"),
                ("has_function_privilege", f"'{CHECK_IN_SIGNATURE}', 'execute'"),
                ("has_function_privilege", "'public.baluarte_archive_silent()', 'execute'"),
            ):
                allowed = connection.execute(
                    text(f"select {privilege}('{role}', {target})")
                ).scalar()
                assert allowed is False, (role, privilege, target)
        assert connection.execute(
            text(
                f"select has_function_privilege('service_role', '{CHECK_IN_SIGNATURE}', 'execute')"
            )
        ).scalar()
