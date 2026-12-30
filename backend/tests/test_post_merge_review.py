"""Post-merge review (M32.3, ADR-0035): a compensating control for plans that cannot require
approval before a merge."""

import csv
import io
import json
import zipfile
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from gitlab_fake import URL
from sqlalchemy import Engine, select, text
from sqlalchemy.orm import Session
from test_change_evidence import Changes, package, period
from test_change_evidence import gitlab_env as gitlab_env  # the fixture
from test_change_requests_api import client_as

from baluarte.auth.roles import Role
from baluarte.db.models import AppUser, AuditEvent, ChangeRecord, Person, PersonIdentity
from baluarte.evidence import verify as verify_tool
from baluarte.policy.assignments import Target, assign
from baluarte.policy.store import save_version

pytestmark = pytest.mark.db

POLICY = """\
apiVersion: baluarte.io/v1alpha1
kind: GitLabBaseline
metadata:
  name: post-merge
spec:
  scope:
    groups: ["*"]
  rules:
    - id: week
      type: gitlab.change.reviewed
      window_days: 30
      post_merge_review_days: 7
    - id: day
      type: gitlab.change.reviewed
      window_days: 30
      post_merge_review_days: 1
"""


@pytest.fixture
def world(migrated_engine: Engine) -> Changes:
    # Merge request 2 (by ops, approved by ops) and a direct push fail review; the changes
    # merged two days ago.
    world = Changes(migrated_engine)
    world.collect()
    with Session(migrated_engine) as db:
        policy = save_version(db, POLICY).policy
        target = Target(target_type="instance", target_id=world.instance_id, path=URL, state=None)
        assign(db, world.instance_id, policy, target)
        db.commit()
    return world


def person(engine: Engine, name: str, *usernames: str) -> int:
    """A user whose person an administrator linked to provider usernames."""
    with Session(engine) as db:
        user = AppUser(issuer="https://idp.example", subject=name, display_name=name.title())
        db.add(user)
        db.flush()
        linked = Person(user_id=user.id, display_name=name.title(), created_by="user:0")
        db.add(linked)
        db.flush()
        instance_id = db.scalar(text("SELECT id FROM gitlab_instance"))
        for username in usernames:
            db.add(
                PersonIdentity(
                    person_id=linked.id,
                    instance_id=instance_id,
                    username=username,
                    confirmed_by="user:0",
                )
            )
        db.commit()
        return user.id


def review(client: TestClient, change_id: int, note: str = "Read the diff; fine.") -> Any:
    return client.post(
        f"/api/v1/changes/{change_id}/post-merge-review",
        json={"note": note},
        headers={"X-CSRF-Token": "csrf"},
    )


def test_an_unreviewed_merge_fails_with_its_review_deadline(world: Changes) -> None:
    week = world.results(world.run())["week"]
    assert week.outcome == "fail"
    assert week.observed is not None
    assert (week.observed["failed"], week.observed["reviewed_after_merge"]) == (2, 0)
    assert week.observed["review_due"] is not None
    assert "a post-merge review is due by" in week.reason
    # A baseline without the option keeps its value as before.
    plain = world.results(world.run())["changes-reviewed"]
    assert plain.observed is not None and "reviewed_after_merge" not in plain.observed


def test_the_author_cannot_record_the_review(world: Changes) -> None:
    ops = person(world.engine, "ops", "ops")
    change = world.record("merge_request", 2)

    response = review(client_as(world.engine, Role.MANAGER, user_id=ops), change.id)

    assert response.status_code == 409
    assert "authored or merged this change (as ops)" in response.json()["detail"]


def test_an_independent_review_in_time_is_reviewed_after_merge(world: Changes) -> None:
    quinn = person(world.engine, "quinn", "quinn")
    client = client_as(world.engine, Role.MANAGER, user_id=quinn)
    change = world.record("merge_request", 2)

    response = review(client, change.id)
    assert response.status_code == 201, response.text
    body = response.json()
    assert (body["reviewer"], body["reviewer_usernames"], body["digest_valid"]) == (
        f"user:{quinn}",
        ["quinn"],
        True,
    )
    assert review(client, change.id).status_code == 409  # one review per change

    results = world.results(world.run())
    week = results["week"]
    assert week.observed is not None
    # The direct push still fails: GitLab names no author for it, so it cannot be reviewed.
    assert (week.observed["failed"], week.observed["reviewed_after_merge"]) == (1, 1)
    assert week.observed["post_merge_reviews"][0]["id"] == change.id
    with Session(world.engine) as db:
        push = db.scalars(select(ChangeRecord).where(ChangeRecord.kind == "direct_push")).one()
    refused = review(client, push.id)
    assert refused.status_code == 409
    assert "author is not recorded" in refused.json()["detail"]
    # Two days after the merge is late for a one-day deadline: still a failure, saying so.
    day = results["day"]
    assert day.observed is not None
    assert (day.observed["failed"], day.observed["reviewed_after_merge"]) == (2, 0)
    assert "came after the" in day.reason

    detail = client.get(f"/api/v1/changes/{change.id}").json()
    assert detail["post_merge_review"]["note"] == "Read the diff; fine."
    assert detail["post_merge_review"]["reviewer_name"] == "Quinn"
    with Session(world.engine) as db:
        event = db.scalars(
            select(AuditEvent).where(AuditEvent.action == "change.post_merge_reviewed")
        ).one()
    assert (event.actor, event.resource_id) == (f"user:{quinn}", str(change.id))


def test_auditors_cannot_record_a_review(world: Changes) -> None:
    change = world.record("merge_request", 2)
    response = review(client_as(world.engine, Role.AUDITOR, user_id=5), change.id)
    assert response.status_code == 403


def test_a_tampered_review_never_counts(world: Changes) -> None:
    quinn = person(world.engine, "quinn", "quinn")
    client = client_as(world.engine, Role.ANALYST, user_id=quinn)
    change = world.record("merge_request", 2)
    assert review(client, change.id).status_code == 201
    with world.engine.begin() as connection:
        connection.execute(text("SET LOCAL session_replication_role = replica"))
        connection.execute(
            text("UPDATE post_merge_review SET reviewed_at = reviewed_at - interval '1 day'")
        )

    week = world.results(world.run())["week"]
    assert week.observed is not None
    assert (week.observed["failed"], week.observed["reviewed_after_merge"]) == (2, 0)
    assert (
        client.get(f"/api/v1/changes/{change.id}").json()["post_merge_review"]["digest_valid"]
        is False
    )
    with pytest.raises(Exception, match="cannot be changed or deleted"):
        with world.engine.begin() as connection:
            connection.execute(text("DELETE FROM post_merge_review"))


def test_audit_packages_list_post_merge_reviews_and_verify_them(
    world: Changes, tmp_path: Path
) -> None:
    quinn = person(world.engine, "quinn", "quinn")
    change = world.record("merge_request", 2)
    client = client_as(world.engine, Role.ADMIN, user_id=quinn)
    assert review(client, change.id, note="=SUM(A1) looks odd but fine").status_code == 201
    world.run()

    response = package(world.engine, **period(), sample={"size": 2, "seed": 7})
    assert response.status_code == 200, response.text
    archive = zipfile.ZipFile(io.BytesIO(response.content))
    rows = list(csv.DictReader(io.StringIO(archive.read("post_merge_reviews.csv").decode())))
    assert [(row["change_id"], row["author"], row["reviewer_usernames"]) for row in rows] == [
        (str(change.id), "ops", '["quinn"]')
    ]
    assert 1.5 < float(rows[0]["days_after_merge"]) < 3
    assert json.loads(archive.read("manifest.json"))["export_format"] == (
        "baluarte.evidence-package/v4"
    )
    stored = tmp_path / "package.zip"
    stored.write_bytes(response.content)
    report, _ = verify_tool.verify(str(stored))
    assert report.failures == []

    edited = tmp_path / "edited.zip"
    with zipfile.ZipFile(edited, "w") as out:
        for name in archive.namelist():
            data = archive.read(name)
            if name == "post_merge_reviews.csv":
                data = data.replace(b"looks odd but fine", b"looks fine")
            out.writestr(name, data)
    report, _ = verify_tool.verify(str(edited))
    assert any("does not match its digest" in failure for failure in report.failures)
