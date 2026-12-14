"""Write access for fixes on GitHub (M24.1, ADR-0027, docs/GITHUB_FIXES.md).

Narrowed installation tokens, the Administration write probe, the switch, the writer and what the
connections API reports. GitHub is scripted; nothing here reaches github.com.
"""

import json
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from sqlalchemy import Engine
from sqlalchemy.orm import Session
from test_connections import client_as
from test_connections import environment as environment  # the fixture
from test_github import _key, add, github

from baluarte import connections
from baluarte.auth.roles import Role
from baluarte.configuration.crypto import load_secret_box
from baluarte.db.models import GitLabInstance
from baluarte.integrations.github.capabilities import FIX_PROBE, detect
from baluarte.integrations.github.client import (
    FIX_PERMISSIONS,
    AppAuth,
    Forbidden,
    GitHubClient,
    TokenAuth,
)
from baluarte.integrations.github.writer import (
    GitHubWriter,
    ruleset_name,
    template_writes_enabled,
    writes_enabled,
)
from baluarte.sandbox import SandboxRefused
from baluarte.settings import ConfigurationError

NOW = datetime(2026, 12, 8, 12, tzinfo=UTC)


def _app_routes(granted: dict[str, str], minted: list[Any]) -> dict[str, Any]:
    def mint(request: httpx.Request) -> httpx.Response:
        minted.append(json.loads(request.content))
        expires = (NOW + timedelta(hours=1)).isoformat().replace("+00:00", "Z")
        return httpx.Response(201, json={"token": "ghs_narrowed", "expires_at": expires})

    return {
        "GET /app/installations/88": {"id": 88, "permissions": granted},
        "POST /app/installations/88/access_tokens": mint,
    }


GRANTED_WRITE = {"administration": "write", "metadata": "read", "contents": "read"}
GRANTED_READ = {"administration": "read", "metadata": "read", "contents": "read"}


def test_a_fix_token_is_for_one_repository_and_administration_write_only() -> None:
    pem, _ = _key()
    minted: list[Any] = []
    fake = github(**_app_routes(GRANTED_WRITE, minted))
    auth = AppAuth(77, 88, pem, clock=lambda: NOW).for_repository(1)
    with GitHubWriter(auth, transport=fake.transport) as writer:
        assert writer.restrict_visibility("acme/web", "private").status == 404
    assert minted == [{"permissions": FIX_PERMISSIONS, "repository_ids": [1]}]
    assert FIX_PERMISSIONS == {"administration": "write", "metadata": "read"}


def test_a_fix_token_is_refused_before_asking_when_administration_is_read_only() -> None:
    pem, _ = _key()
    minted: list[Any] = []
    fake = github(**_app_routes(GRANTED_READ, minted))
    auth = AppAuth(77, 88, pem, clock=lambda: NOW).for_repository(1)
    with GitHubWriter(auth, transport=fake.transport) as writer:
        result = writer.restrict_visibility("acme/web", "private")
    assert result.status is None and "Administration" in (result.error or "")
    assert minted == []
    assert [r.method for r in fake.requests] == ["GET"]


def test_a_collection_token_is_refused_when_nothing_it_reads_is_granted() -> None:
    pem, _ = _key()
    fake = github(**_app_routes({"workflows": "write"}, []))
    with (
        GitHubClient(AppAuth(77, 88, pem, clock=lambda: NOW), transport=fake.transport) as client,
        pytest.raises(Forbidden),
    ):
        client.get_json("/orgs/acme")


@pytest.mark.parametrize(
    ("granted", "status"), [(GRANTED_WRITE, "supported"), (GRANTED_READ, "forbidden")]
)
def test_the_probe_reports_whether_the_app_may_write_administration(
    granted: dict[str, str], status: str
) -> None:
    pem, _ = _key()
    fake = github(**_app_routes(granted, []))
    with GitHubClient(AppAuth(77, 88, pem, clock=lambda: NOW), transport=fake.transport) as c:
        snapshot = detect(c, "acme", NOW)
    assert snapshot.status == "ok"
    assert snapshot.probes[FIX_PROBE].status == status


def test_a_token_connection_is_never_probed_for_fixes() -> None:
    with GitHubClient(TokenAuth("github_pat_example"), transport=github().transport) as c:
        snapshot = detect(c, "acme", NOW)
    assert snapshot.probes[FIX_PROBE].status == "skipped"


def test_the_writer_sends_each_fix_once_with_fixed_values() -> None:
    pem, _ = _key()
    sent: list[httpx.Request] = []

    def refuse(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        return httpx.Response(502, json={"message": "Bad gateway"})

    def moved(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        return httpx.Response(307, headers={"location": "https://elsewhere.example/"})

    fake = github(
        **_app_routes(GRANTED_WRITE, []),
        **{"PATCH /repos/acme/web": refuse, "POST /repos/acme/web/rulesets": moved},
    )
    auth = AppAuth(77, 88, pem, clock=lambda: NOW).for_repository(2)
    with GitHubWriter(auth, transport=fake.transport) as writer:
        patched = writer.restrict_visibility("acme/web", "private")
        ruleset = writer.protect_branch("acme/web", "main")
        with pytest.raises(ValueError):
            writer.restrict_visibility("acme/web", "public")
        with pytest.raises(ValueError):
            writer.protect_branch("acme/web", "release/*")
        with pytest.raises(ValueError):
            writer.protect_branch("acme/../web", "main")
    # Never retried, redirects not followed.
    assert (patched.status, ruleset.status) == (502, 307)
    assert len(sent) == 2
    assert json.loads(sent[0].content) == {"visibility": "private"}
    body = json.loads(sent[1].content)
    assert body["name"] == ruleset_name("main") == "Baluarte: protect main"
    assert (body["target"], body["enforcement"], body["bypass_actors"]) == ("branch", "active", [])
    assert body["conditions"] == {"ref_name": {"include": ["refs/heads/main"], "exclude": []}}
    assert [rule["type"] for rule in body["rules"]] == [
        "deletion",
        "non_fast_forward",
        "pull_request",
    ]
    assert body["rules"][2]["parameters"]["required_approving_review_count"] == 0
    assert all(r.headers["Authorization"] == "Bearer ghs_narrowed" for r in sent)


def test_the_writer_needs_a_repository_token_and_is_refused_in_the_sandbox(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pem, _ = _key()
    with pytest.raises(ValueError):
        GitHubWriter(AppAuth(77, 88, pem))
    monkeypatch.setenv("BALUARTE_SANDBOX", "true")
    with pytest.raises(SandboxRefused):
        GitHubWriter(AppAuth(77, 88, pem).for_repository(1))


def test_the_switch_is_off_by_default_strict_and_off_in_the_sandbox(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("BALUARTE_GITHUB_WRITES", raising=False)
    assert not writes_enabled()
    monkeypatch.setenv("BALUARTE_GITHUB_WRITES", "true")
    assert writes_enabled()
    monkeypatch.setenv("BALUARTE_SANDBOX", "true")
    assert not writes_enabled()
    monkeypatch.delenv("BALUARTE_SANDBOX")
    monkeypatch.setenv("BALUARTE_GITHUB_WRITES", "yes")
    with pytest.raises(ConfigurationError):
        writes_enabled()


def test_the_change_set_switch_is_its_own(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BALUARTE_GITHUB_WRITES", "true")
    monkeypatch.delenv("BALUARTE_GITHUB_TEMPLATE_WRITES", raising=False)
    assert writes_enabled() and not template_writes_enabled()
    monkeypatch.setenv("BALUARTE_GITHUB_TEMPLATE_WRITES", "true")
    monkeypatch.setenv("BALUARTE_GITHUB_WRITES", "false")
    assert template_writes_enabled() and not writes_enabled()
    monkeypatch.setenv("BALUARTE_SANDBOX", "true")
    assert not template_writes_enabled()


def _make_app(engine: Engine, connection_id: int, fix_probe: str | None) -> None:
    pem, _ = _key()
    with Session(engine) as db:
        row = db.get(GitLabInstance, connection_id)
        assert row is not None
        row.auth_kind, row.app_id, row.installation_id = "app", 77, 88
        if fix_probe is not None:
            row.capability_snapshot = {"probes": {FIX_PROBE: {"status": fix_probe}}}
        box = load_secret_box()
        assert box is not None
        connections.store_token(db, connection_id, pem, box, "test")
        db.commit()


def test_fix_credentials_come_only_from_app_connections(
    migrated_engine: Engine, environment: None
) -> None:
    token_id = add(migrated_engine).json()["id"]
    with Session(migrated_engine) as db, pytest.raises(connections.ConnectionRefused):
        connections.github_fix_auth(db, token_id, load_secret_box(), 1)

    app_id = add(migrated_engine, organization="other").json()["id"]
    _make_app(migrated_engine, app_id, None)
    with Session(migrated_engine) as db:
        auth = connections.github_fix_auth(db, app_id, load_secret_box(), 5)
    assert (auth.installation_id, auth.repository_id) == (88, 5)


def test_connections_report_whether_fixes_are_allowed(
    migrated_engine: Engine, environment: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    token_id = add(migrated_engine).json()["id"]
    read_id = add(migrated_engine, organization="reader").json()["id"]
    write_id = add(migrated_engine, organization="writer").json()["id"]
    _make_app(migrated_engine, read_id, "forbidden")
    _make_app(migrated_engine, write_id, "supported")
    http = client_as(migrated_engine, Role.ADMIN)

    def fixes(field: str = "fixes") -> dict[int, Any]:
        listed = http.get("/api/v1/connections").json()["connections"]
        return {c["id"]: c[field] for c in listed}

    monkeypatch.delenv("BALUARTE_GITHUB_WRITES", raising=False)
    monkeypatch.delenv("BALUARTE_GITHUB_TEMPLATE_WRITES", raising=False)
    off = fixes()
    assert off[token_id] == {
        "writes_enabled": False,
        "app": False,
        "permission": "unknown",
        "allowed": False,
    }
    assert off[read_id]["permission"] == "read"
    assert off[write_id] == {
        "writes_enabled": False,
        "app": True,
        "permission": "write",
        "allowed": False,
    }

    monkeypatch.setenv("BALUARTE_GITHUB_WRITES", "true")
    on = fixes()
    assert [on[token_id]["allowed"], on[read_id]["allowed"], on[write_id]["allowed"]] == [
        False,
        False,
        True,
    ]
    assert not fixes("change_sets")[write_id]["allowed"]

    monkeypatch.setenv("BALUARTE_GITHUB_TEMPLATE_WRITES", "true")
    sets = fixes("change_sets")
    assert [sets[token_id]["allowed"], sets[read_id]["allowed"], sets[write_id]] == [
        False,
        False,
        {"writes_enabled": True, "app": True, "permission": "write", "allowed": True},
    ]
