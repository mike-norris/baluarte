"""Finding owners and deadlines (roadmap M15.5): a default deadline per severity when a finding
opens, changed by the owner or a manager with a reason and kept in history, overdue findings
listed, counted and notified once per deadline, to the channels and to each owner."""

from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import Engine, select, text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session
from test_evaluation_store import HIGH, World
from test_exceptions import user
from test_manager_space import (  # noqa: F401  (fixtures)
    Results,
    as_user,
    engine,
    gitlab_env,
)

from baluarte.auth.roles import Role
from baluarte.db.models import (
    AppUser,
    AuditEvent,
    Finding,
    FindingAssignment,
    ManagerScope,
    Notification,
    NotificationDelivery,
)
from baluarte.notifications import delivery, events
from baluarte.notifications.channels import Message
from baluarte.notifications.settings import NotificationSettings
from baluarte.policy import deadlines
from baluarte.policy.deadlines import FindingDeadlines
from baluarte.workspaces import default_workspace_id

pytestmark = pytest.mark.db

FINDINGS = "/api/v1/findings"


def today() -> date:
    return datetime.now(UTC).date()


def test_a_finding_gets_its_severity_default_and_a_fresh_one_when_it_reopens(
    migrated_engine: Engine,
) -> None:
    world = World(migrated_engine)
    world.assign()
    project_id = world.project(1, "public")
    world.run()
    (opened,) = world.findings()
    assert opened.due_source == "default"
    assert opened.due_on == deadlines.default_due(
        opened.opened_at, opened.severity, FindingDeadlines()
    )

    # A higher severity moves a default deadline...
    world.assign(HIGH)
    world.run()
    (high,) = world.findings()
    assert high.severity == "high"
    assert high.due_on == deadlines.utc_day(opened.opened_at) + timedelta(days=30)

    # ...but not one a person set.
    with Session(migrated_engine) as db:
        db.execute(
            update(Finding).values(
                due_on=date(2099, 1, 1),
                due_source="person",
                opened_at=text("opened_at - interval '400 days'"),
            )
        )
        db.commit()
    world.observe(project_id, "private")
    world.run()
    (resolved,) = world.findings()
    assert (resolved.state, resolved.due_on) == ("resolved", date(2099, 1, 1))

    # Reopened, it starts again from the default with the settings in force.
    with Session(migrated_engine) as db:
        deadlines.save(db, FindingDeadlines(high=3), "user:admin")
        db.commit()
    world.observe(project_id, "public")
    world.run()
    (reopened,) = world.findings()
    assert reopened.state == "open"
    assert reopened.due_source == "default"
    assert reopened.opened_at > resolved.opened_at
    assert reopened.due_on == deadlines.utc_day(reopened.opened_at) + timedelta(days=3)


def make_findings(db_engine: Engine) -> dict[str, int]:
    """Three open findings: acme/team/web overdue, acme/api and other/site due later."""
    world = Results(db_engine)
    run = world.run(datetime.now(UTC) - timedelta(hours=1))
    world.result(run, 100, "fail", "high", finding=True)
    world.result(run, 101, "fail", "low", finding=True)
    world.result(run, 200, "fail", "critical", finding=True)
    with Session(db_engine) as db:
        ids = {
            path: finding_id
            for finding_id, path in db.execute(
                text(
                    "SELECT f.id, p.path_with_namespace FROM finding f "
                    "JOIN gitlab_project p ON p.id = f.project_id"
                )
            )
        }
        for path, due in (
            ("acme/team/web", today() - timedelta(days=1)),
            ("acme/api", today() + timedelta(days=10)),
            ("other/site", today() + timedelta(days=30)),
        ):
            db.execute(
                update(Finding)
                .where(Finding.id == ids[path])
                .values(due_on=due, due_source="default")
            )
        db.commit()
    return ids


def test_owners_and_managers_change_an_owner_or_deadline_with_a_reason(
    engine: Engine,  # noqa: F811
) -> None:
    ids = make_findings(engine)
    web = ids["acme/team/web"]
    ana, max_, ola = user(engine, "ana"), user(engine, "max"), user(engine, "ola")
    analyst = as_user(engine, ana, Role.ANALYST)
    manager = as_user(engine, max_, Role.MANAGER)
    admin = as_user(engine, user(engine, "root"), Role.ADMIN)
    url = f"{FINDINGS}/{web}/assignment"

    found = analyst.get(f"{FINDINGS}/{web}").json()
    assert (found["owner"], found["overdue"], found["can_assign"]) == (None, True, False)
    assert analyst.put(url, json={"owner_user_id": ana, "reason": "mine"}).status_code == 403
    # A manager without a scope over the group cannot either.
    assert manager.put(url, json={"owner_user_id": ana, "reason": "x"}).status_code == 403
    with Session(engine) as db:
        db.add(
            ManagerScope(
                workspace_id=default_workspace_id(db),
                instance_id=db.scalar(text("SELECT instance_id FROM gitlab_project LIMIT 1")),
                user_id=max_,
                group_gitlab_id=11,
                group_path="acme/team",
                assigned_by="user:root",
            )
        )
        db.commit()
    assert manager.get(f"{FINDINGS}/{web}").json()["can_assign"] is True
    assert manager.put(url, json={"owner_user_id": ana}).status_code == 422  # no reason
    changed = manager.put(url, json={"owner_user_id": ana, "reason": "Web team lead"})
    assert changed.status_code == 200, changed.text
    assert changed.json()["owner"] == {"id": ana, "name": "Ana"}
    assert changed.json()["due_source"] == "default"
    # The manager's groups do not hold other/site.
    other = f"{FINDINGS}/{ids['other/site']}/assignment"
    assert manager.put(other, json={"owner_user_id": ana, "reason": "x"}).status_code == 403

    # The owner moves the deadline and hands it on.
    later = (today() + timedelta(days=14)).isoformat()
    moved = analyst.put(url, json={"due_on": later, "reason": "Waiting on a vendor fix"})
    assert moved.status_code == 200, moved.text
    assert (moved.json()["due_on"], moved.json()["due_source"]) == (later, "person")
    assert moved.json()["overdue"] is False
    assert (
        analyst.put(url, json={"due_on": later, "reason": "again"}).json()["detail"]["code"]
        == "unchanged"
    )
    past = (today() - timedelta(days=1)).isoformat()
    assert analyst.put(url, json={"due_on": past, "reason": "x"}).status_code == 422
    assert analyst.put(url, json={"owner_user_id": 999999, "reason": "x"}).status_code == 422
    handed = analyst.put(url, json={"owner_user_id": ola, "reason": "Ola takes over"})
    assert handed.status_code == 200
    assert analyst.get(f"{FINDINGS}/{web}").json()["can_assign"] is False
    # An administrator may change any finding, and clear the owner.
    assert admin.put(url, json={"owner_user_id": None, "reason": "Unassigned"}).status_code == 200

    history = analyst.get(f"{FINDINGS}/{web}/assignments").json()["items"]
    assert [(h["reason"], h["changed_by"]["id"]) for h in history] == [
        ("Unassigned", history[0]["changed_by"]["id"]),
        ("Ola takes over", ana),
        ("Waiting on a vendor fix", ana),
        ("Web team lead", max_),
    ]
    assert history[2]["previous_due_on"] == (today() - timedelta(days=1)).isoformat()
    assert history[1]["owner"] == {"id": ola, "name": "Ola"}
    with Session(engine) as db:
        actions = list(
            db.scalars(select(AuditEvent.action).where(AuditEvent.action == "finding.assigned"))
        )
        assert len(actions) == 4
        with pytest.raises(DBAPIError, match="kept as it was made"):
            db.execute(update(FindingAssignment).values(reason="edited"))
        db.rollback()
        with pytest.raises(DBAPIError, match="kept as it was made"):
            db.execute(text("DELETE FROM finding_assignment"))
        db.rollback()

    candidates = analyst.get("/api/v1/finding-owners").json()["items"]
    assert {"id": ola, "name": "Ola"} in candidates
    assert all(set(candidate) == {"id", "name"} for candidate in candidates)


def test_resolved_findings_keep_their_owner_and_deadline(engine: Engine) -> None:  # noqa: F811
    ids = make_findings(engine)
    with Session(engine) as db:
        db.execute(
            update(Finding)
            .where(Finding.id == ids["acme/api"])
            .values(state="resolved", resolution="passed", resolved_at=datetime.now(UTC))
        )
        db.commit()
    admin = as_user(engine, user(engine, "root"), Role.ADMIN)
    response = admin.put(
        f"{FINDINGS}/{ids['acme/api']}/assignment", json={"owner_user_id": None, "reason": "x"}
    )
    assert response.json()["detail"]["code"] == "resolved"


def test_overdue_findings_are_filtered_and_counted(engine: Engine) -> None:  # noqa: F811
    ids = make_findings(engine)
    ana = user(engine, "ana")
    with Session(engine) as db:
        db.execute(update(Finding).where(Finding.id == ids["acme/api"]).values(owner_user_id=ana))
        db.commit()
    api = as_user(engine, ana, Role.MANAGER)

    def paths(query: str) -> list[str]:
        response = api.get(f"{FINDINGS}?{query}")
        assert response.status_code == 200, response.text
        return sorted(item["project"]["path"] for item in response.json()["items"])

    assert paths("overdue=true") == ["acme/team/web"]
    assert paths("overdue=false") == ["acme/api", "other/site"]
    assert paths("owner=me") == ["acme/api"]
    assert paths("owner=none") == ["acme/team/web", "other/site"]
    assert paths(f"owner={ana}") == ["acme/api"]
    assert api.get(f"{FINDINGS}?overdue=true&as_of=2026-01-01T00:00:00Z").status_code == 422

    rows = api.get("/api/v1/manager/overview").json()["rows"]
    overdue = {row["key"]["path"]: row["findings_overdue"] for row in rows}
    assert overdue == {"acme": 1, "other": 0}
    as_of = api.get("/api/v1/manager/overview?as_of=2099-01-01T00:00:00Z").json()["rows"]
    assert {row["findings_overdue"] for row in as_of} == {None}


def test_default_deadlines_are_set_by_administrators(engine: Engine) -> None:  # noqa: F811
    admin = as_user(engine, user(engine, "root"), Role.ADMIN)
    url = "/api/v1/settings/finding-deadlines"
    assert admin.get(url).json() == {"critical": 7, "high": 30, "medium": 90, "low": 180}
    assert (
        admin.put(url, json={"critical": 0, "high": 30, "medium": 90, "low": 180}).status_code
        == 422
    )
    saved = admin.put(url, json={"critical": 3, "high": 14, "medium": 60, "low": 120})
    assert saved.json()["critical"] == 3
    analyst = as_user(engine, user(engine, "ana"), Role.ANALYST)
    assert analyst.get(url).status_code == 403


class Recorder:
    def __init__(self) -> None:
        self.sent: list[tuple[str, tuple[str, ...], Message]] = []

    def __call__(self, channel: Any, settings: NotificationSettings, secrets: Any) -> Any:
        recorder = self

        class Sender:
            def send(self, message: Message) -> None:
                recorder.sent.append((channel, tuple(settings.email.recipients), message))

        return Sender()


def notifications_on(db_engine: Engine, notify_owners: bool = True) -> None:
    settings = NotificationSettings.model_validate(
        {
            "email": {
                "enabled": True,
                "host": "smtp.example.test",
                "from_address": "baluarte@example.test",
                "recipients": ["security@example.test"],
            },
            "events": {
                "findings_overdue": {
                    "enabled": True,
                    "channels": ["email"],
                    "notify_owners": notify_owners,
                }
            },
        }
    )
    with Session(db_engine) as db:
        db.execute(
            text(
                "INSERT INTO app_setting (key, value, updated_by) "
                "VALUES ('notifications', CAST(:value AS jsonb), 'test')"
            ),
            {"value": settings.model_dump_json()},
        )
        db.commit()


def test_overdue_findings_are_notified_once_per_deadline_to_channels_and_owners(
    engine: Engine,  # noqa: F811
) -> None:
    ids = make_findings(engine)
    ana, bo = user(engine, "ana"), user(engine, "bo")
    with Session(engine) as db:
        db.execute(update(AppUser).where(AppUser.id == ana).values(email="ana@example.test"))
        db.execute(
            update(Finding).where(Finding.id == ids["acme/team/web"]).values(owner_user_id=ana)
        )
        db.commit()
    notifications_on(engine)
    morning = datetime.now(UTC).replace(hour=9)
    with Session(engine) as db:
        assert "findings_overdue" in events.due(events.load(db), morning)
        assert events.compose_overdue(db, morning, "https://baluarte.example") is not None
        db.commit()
    recorder = Recorder()
    result = delivery.deliver(engine, sender_factory=recorder)
    assert result.sent == 2
    sent = {to: message for _channel, to, message in recorder.sent}
    team_message = sent[("security@example.test",)]
    owner_message = sent[("ana@example.test",)]
    assert team_message.subject == "[Baluarte] 1 finding overdue"
    assert "acme/team/web" in team_message.text and "Ana" not in team_message.text
    assert owner_message.subject == "[Baluarte] 1 finding of yours overdue"
    assert "owner=me" not in owner_message.text  # one listed, so no "more" link
    with Session(engine) as db:
        (row,) = db.scalars(
            select(NotificationDelivery).where(NotificationDelivery.channel == "owner_email")
        )
        assert row.recipient_user_id == ana
        # The next day nothing new: the key is recorded with no deliveries.
        assert events.compose_overdue(db, morning + timedelta(days=1)) is not None
        db.commit()
        assert db.scalar(select(Notification.id).order_by(Notification.id.desc())) is not None
    assert delivery.deliver(engine, sender_factory=recorder).sent == 0

    # A new deadline that passes is notified again; bo has no address, so only the channel.
    with Session(engine) as db:
        db.execute(
            update(Finding)
            .where(Finding.id == ids["acme/api"])
            .values(due_on=today() - timedelta(days=1), owner_user_id=bo)
        )
        db.commit()
        assert events.compose_overdue(db, morning + timedelta(days=2)) is not None
        db.commit()
    recorder.sent.clear()
    assert delivery.deliver(engine, sender_factory=recorder).sent == 1
    assert "acme/api" in recorder.sent[0][2].text
    assert "acme/team/web" not in recorder.sent[0][2].text
