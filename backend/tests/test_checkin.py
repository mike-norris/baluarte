"""The instance check-in (M30.2 and M30.3, ADR-0033)."""

import json
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session
from test_change_requests_api import client_as

from baluarte import __version__, checkin
from baluarte.auth.dependencies import CSRF_HEADER
from baluarte.auth.roles import Role
from baluarte.db.models import AuditEvent, GitLabInstance, InstanceCheckIn, Workspace
from baluarte.db.models import CollectionJob as Job
from baluarte.jobs.handlers import HANDLERS, for_sandbox
from baluarte.jobs.queue import ClaimedJob, PermanentJobError

pytestmark = pytest.mark.db

TOKEN = "0d6b8a4e-2f1c-4b7e-9a3d-5c8e1f2a4b6c"


@pytest.fixture(autouse=True)
def public_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(checkin, "public_url", lambda: "https://baluarte.corp.example:8443")


class Registry:
    """A fake registry: answers each request in turn and keeps what it was sent."""

    def __init__(self, *answers: httpx.Response | Exception) -> None:
        self.answers = list(answers)
        self.sent: list[dict[str, Any]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        assert request.url == httpx.URL(checkin.REGISTRY_URL)
        assert request.method == "POST"
        self.sent.append(json.loads(request.content))
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    @property
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self)


def answer(status: str, token: str = TOKEN) -> httpx.Response:
    return httpx.Response(200, json={"token": token, "status": status})


def row(engine: Engine) -> InstanceCheckIn:
    with Session(engine, expire_on_commit=False) as db:
        found = db.get(InstanceCheckIn, 1)
        assert found is not None
        return found


def test_a_new_deployment_starts_at_limited(migrated_engine: Engine) -> None:
    state = row(migrated_engine)
    assert (state.level, state.token, state.last_attempt_at) == ("limited", None, None)


def test_limited_sends_the_host_name_version_and_token_only(migrated_engine: Engine) -> None:
    with Session(migrated_engine) as db:
        assert checkin.body(db, "limited", None) == {
            "contract": "baluarte-checkin/v1",
            "token": None,
            "level": "limited",
            "version": __version__,
            "host": "baluarte.corp.example",
        }


def test_extended_adds_counts_and_names(migrated_engine: Engine) -> None:
    with Session(migrated_engine) as db:
        workspace = db.scalars(select(Workspace)).first()
        assert workspace is not None
        for number, provider, removed in (
            (1, "github", None),
            (2, "github", None),
            (3, "gitlab", datetime.now(UTC)),
        ):
            db.add(
                GitLabInstance(
                    workspace_id=workspace.id,
                    provider=provider,
                    base_url=f"https://git{number}.example",
                    auth_kind="token",
                    removed_at=removed,
                )
            )
        db.commit()
        sent = checkin.body(db, "extended", TOKEN)
    assert sent["repositories"] == 0
    assert sent["git_systems"] == ["github"]
    assert sent["frameworks"] == []
    assert set(sent) == {
        "contract",
        "token",
        "level",
        "version",
        "host",
        "repositories",
        "git_systems",
        "frameworks",
    }


def test_registers_then_checks_in_with_the_token(migrated_engine: Engine) -> None:
    registry = Registry(answer("registered"), answer("checked_in"))

    assert checkin.check_in(migrated_engine, registry.transport) == "registered"
    first = row(migrated_engine)
    assert first.token == TOKEN
    assert first.registered_at is not None
    assert first.last_body == registry.sent[0]
    assert registry.sent[0]["token"] is None

    assert checkin.check_in(migrated_engine, registry.transport) == "checked_in"
    assert registry.sent[1]["token"] == TOKEN
    second = row(migrated_engine)
    assert second.registered_at == first.registered_at
    assert second.last_success_at is not None
    assert second.last_success_at > first.last_success_at  # type: ignore[operator]


def test_a_new_token_from_the_registry_replaces_the_old(migrated_engine: Engine) -> None:
    other = "7e1d2c3b-4a59-4687-b9c0-d1e2f3a4b5c6"
    registry = Registry(answer("registered"), answer("registered", other))
    checkin.check_in(migrated_engine, registry.transport)
    checkin.check_in(migrated_engine, registry.transport)
    assert row(migrated_engine).token == other


@pytest.mark.parametrize(
    ("failure", "error"),
    [
        (httpx.Response(429, json={"error": "too many registrations"}), "HTTP 429"),
        (httpx.Response(302, headers={"Location": "https://elsewhere.example"}), "HTTP 302"),
        (httpx.Response(200, json={"status": "checked_in"}), "unexpected answer"),
        (
            httpx.Response(200, json={"token": "not-a-uuid", "status": "checked_in"}),
            "unexpected answer",
        ),
        (httpx.Response(200, text="<html>"), "unexpected answer"),
        (httpx.ConnectError("no route"), "ConnectError"),
        (httpx.ReadTimeout("slow"), "ReadTimeout"),
    ],
)
def test_a_failed_check_in_is_recorded_and_keeps_the_token(
    migrated_engine: Engine, failure: httpx.Response | Exception, error: str
) -> None:
    registry = Registry(answer("registered"), failure)
    checkin.check_in(migrated_engine, registry.transport)

    assert checkin.check_in(migrated_engine, registry.transport) == "failed"
    state = row(migrated_engine)
    assert (state.last_outcome, state.last_error, state.token) == ("failed", error, TOKEN)
    assert state.last_success_at is not None
    assert len(registry.sent) == 2


def test_the_schedule_queues_one_check_in_a_day(migrated_engine: Engine) -> None:
    now = [0.0]
    schedule = checkin.CheckInSchedule(migrated_engine, check_every=10, clock=lambda: now[0])
    schedule()
    now[0] = 20.0
    schedule()
    with Session(migrated_engine) as db:
        jobs = db.scalars(select(Job).where(Job.kind == checkin.CHECK_IN)).all()
    assert len(jobs) == 1
    assert jobs[0].max_attempts == 1
    assert jobs[0].run_after > jobs[0].created_at


def test_development_mode_never_queues_a_check_in(
    migrated_engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("BALUARTE_DEVELOPMENT_MODE", "true")
    checkin.CheckInSchedule(migrated_engine)()
    with Session(migrated_engine) as db:
        assert db.scalars(select(Job).where(Job.kind == checkin.CHECK_IN)).first() is None


def test_the_sandbox_refuses_a_check_in(migrated_engine: Engine) -> None:
    assert HANDLERS[checkin.CHECK_IN] is checkin.handle_check_in
    job = ClaimedJob(
        id=1,
        kind=checkin.CHECK_IN,
        idempotency_key="k",
        payload={},
        attempt=1,
        max_attempts=1,
        lease_owner="test",
    )
    with pytest.raises(PermanentJobError):
        for_sandbox(HANDLERS)[checkin.CHECK_IN](job, migrated_engine)


def test_administrators_see_the_next_body_and_examples(migrated_engine: Engine) -> None:
    response = client_as(migrated_engine, Role.ADMIN).get("/api/v1/settings/check-in")

    assert response.status_code == 200, response.text
    info = response.json()
    assert info["level"] == "limited"
    assert info["not_sent"] is None
    assert info["registry_url"] == checkin.REGISTRY_URL
    assert info["next_body"]["host"] == "baluarte.corp.example"
    assert "repositories" not in info["next_body"]
    assert set(info["examples"]) == {"limited", "extended"}
    assert "repositories" in info["examples"]["extended"]
    assert "repositories" not in info["examples"]["limited"]


def test_changing_the_level_is_audited_and_has_no_off(migrated_engine: Engine) -> None:
    client = client_as(migrated_engine, Role.ADMIN)
    headers = {CSRF_HEADER: "csrf"}

    response = client.put("/api/v1/settings/check-in", json={"level": "extended"}, headers=headers)
    assert response.status_code == 200, response.text
    assert response.json()["level"] == "extended"
    assert "frameworks" in response.json()["next_body"]

    off = client.put("/api/v1/settings/check-in", json={"level": "off"}, headers=headers)
    assert off.status_code == 422

    with Session(migrated_engine) as db:
        (event,) = db.scalars(
            select(AuditEvent).where(AuditEvent.action == "checkin.level_changed")
        ).all()
    assert event.details == {"level": "extended", "previous": "limited"}
    assert row(migrated_engine).level_changed_by == event.actor


def test_only_administrators_see_or_change_it(migrated_engine: Engine) -> None:
    for role in (Role.ANALYST, Role.AUDITOR, Role.FINANCE, Role.MANAGER):
        client = client_as(migrated_engine, role)
        assert client.get("/api/v1/settings/check-in").status_code == 403
        assert (
            client.put(
                "/api/v1/settings/check-in",
                json={"level": "extended"},
                headers={CSRF_HEADER: "csrf"},
            ).status_code
            == 403
        )


def test_the_sandbox_and_development_mode_say_they_send_nothing(
    migrated_engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("BALUARTE_DEVELOPMENT_MODE", "true")
    info = client_as(migrated_engine, Role.ADMIN).get("/api/v1/settings/check-in").json()
    assert info["not_sent"] == "development_mode"
