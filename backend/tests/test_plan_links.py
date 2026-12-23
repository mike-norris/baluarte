"""Links to provider work (roadmap M18.2): initiatives and milestones link projects, epics,
issues and merge requests read-only; one open link per work item and scope; the most specific
link wins; links are effective-dated and ended, never deleted; delivery is read, never guessed."""

import os
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import Engine, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session
from test_cost_classification import world
from test_exceptions import client_as
from test_people import user
from test_planning_structure import call

from baluarte.auth.roles import Role
from baluarte.db.models import (
    AuditEvent,
    ChangeRecord,
    GitLabProject,
    Observation,
    RegisterIssue,
)
from baluarte.finance import classification as cls
from baluarte.planning import links

pytestmark = [pytest.mark.db, pytest.mark.usefixtures("project_time_recorded_before_m29_3")]


def seed_delivery(engine: Engine) -> None:
    """acme/web#3 closed and #4 open in the register; acme/web!7 merged."""
    with Session(engine) as db:
        web = db.scalars(
            select(GitLabProject).where(GitLabProject.path_with_namespace == "acme/web")
        ).one()
        observation = db.scalars(select(Observation).limit(1)).one()
        for iid, state in ((3, "closed"), (4, "opened")):
            db.add(
                RegisterIssue(
                    project_id=web.id,
                    issue_iid=iid,
                    instance_id=web.instance_id,
                    state=state,
                    title=f"Issue {iid}",
                    observation_id=observation.id,
                )
            )
        db.add(
            ChangeRecord(
                instance_id=web.instance_id,
                project_id=web.id,
                kind="merge_request",
                iid=7,
                sha=os.urandom(20).hex(),
                changed_at=datetime.now(UTC),
                observation_id=observation.id,
                outcome="pass",
            )
        )
        db.commit()


def test_work_links_to_one_initiative_at_a_time_and_delivery_is_read(
    migrated_engine: Engine,
) -> None:
    w = world(migrated_engine)
    monday: date = w["monday"]
    lead = client_as(migrated_engine, user(migrated_engine, "plan"), Role.MANAGER)
    reader = client_as(migrated_engine, user(migrated_engine, "ana"), Role.ANALYST)
    seed_delivery(migrated_engine)

    def make(level: str, name: str, parent: int | None = None) -> dict[str, Any]:
        body = {"level": level, "name": name, "parent_id": parent}
        return call(lead, "POST", "/items", body, 201)

    portfolio = make("portfolio", "Platform")
    program = make("program", "Payments", portfolio["id"])
    checkout = make("initiative", "Checkout", program["id"])
    ops = make("initiative", "Operations", program["id"])
    beta = make("milestone", "Beta", checkout["id"])
    start = str(monday - timedelta(days=30))

    def link(item: dict[str, Any], reference: str, expected: int = 201, **extra: Any) -> Any:
        body = {"reference": reference, "effective_from": start, **extra}
        return call(lead, "POST", f"/items/{item['id']}/links", body, expected)

    # Only initiatives and milestones link, only managers link, only known work links.
    assert (
        call(lead, "POST", f"/items/{program['id']}/links", {"reference": "acme/web"}, 422)[
            "detail"
        ]["code"]
        == "level"
    )
    assert reader.post(
        "/api/v1/portfolio/items/1/links", json={"reference": "acme/web"}
    ).status_code in (403, 422)
    assert link(checkout, "nope/nothing", 409)["detail"]["code"] == "unknown_item"
    assert link(checkout, "acme/web#3?", 422)["detail"]["code"] == "reference"

    project = link(checkout, "acme/web", reason="Checkout lives here")
    assert (project["target_kind"], project["target_key"]) == (
        "project",
        project["target_key"],
    )
    epic = link(ops, "acme&5")
    issue = link(ops, "acme/web#4")
    link(checkout, "acme/ops")

    # One open link per work item: linking it again names where it is.
    taken = link(ops, "acme/web", 409)
    assert taken["detail"]["code"] == "linked" and "Checkout" in taken["detail"]["message"]

    # The most specific link wins: issue, then epic, then project.
    with Session(migrated_engine) as db:
        ids = {p.path_with_namespace: p.id for p in db.scalars(select(GitLabProject))}
        group = db.scalar(text("SELECT id FROM gitlab_group WHERE full_path = 'acme'"))
        web, opsp = ids["acme/web"], ids["acme/ops"]

        def where(context: cls.WorkContext) -> int | None:
            found = links.initiative_for(db, context, monday)
            return found.item_id if found else None

        assert where(cls.WorkContext(project_id=web, issue_iid=4)) == ops["id"]
        assert (
            where(cls.WorkContext(project_id=web, issue_iid=3, epic_group_id=group, epic_iid=5))
            == ops["id"]
        )
        assert where(cls.WorkContext(project_id=web, issue_iid=9)) == checkout["id"]
        assert where(cls.WorkContext(project_id=opsp)) == checkout["id"]
        assert where(cls.WorkContext(category_id=1)) is None
        # Before the links started, nothing is placed.
        assert links.initiative_for(db, cls.WorkContext(project_id=web), date(2020, 1, 1)) is None

    # A milestone links only work its initiative holds on that date.
    assert link(beta, "acme/web!7")["target_kind"] == "merge_request"
    assert link(beta, "acme/web#4", 409)["detail"]["code"] == "outside_initiative"

    # Delivery: what was read, with unknown kept apart; each issue counted once, where it is.
    found = call(reader, "GET", f"/items/{checkout['id']}/delivery?on={monday}")
    # acme/web#3 sits under the epic linked to Operations; #4 is linked to Operations directly.
    assert (found["issues_open"], found["issues_closed"], found["merged"]) == (0, 0, 1)
    assert any("acme/ops" in note for note in found["notes"])
    other = call(reader, "GET", f"/items/{ops['id']}/delivery?on={monday}")
    assert (other["issues_open"], other["issues_closed"]) == (1, 1)
    assert any("acme&5" in note for note in other["notes"])
    milestone = call(reader, "GET", f"/items/{beta['id']}/delivery?on={monday}")
    assert milestone["merged"] == 1

    # Ending: in force through a date, with a reason; a new link starts after it.
    ended = call(
        lead,
        "POST",
        f"/links/{issue['id']}/end",
        {"effective_to": str(monday - timedelta(days=1)), "reason": "Moved to Checkout"},
    )
    assert ended["ended_by"] is not None
    again = {"effective_to": str(monday), "reason": "again"}
    assert call(lead, "POST", f"/links/{issue['id']}/end", again, 409)["detail"]["code"] == "ended"
    assert (
        link(checkout, "acme/web#4", 409, effective_from=str(monday - timedelta(days=2)))["detail"][
            "code"
        ]
        == "overlap"
    )
    moved = link(checkout, "acme/web#4", effective_from=str(monday))
    with Session(migrated_engine) as db:
        before = links.initiative_for(
            db, cls.WorkContext(project_id=web, issue_iid=4), monday - timedelta(days=1)
        )
        after = links.initiative_for(db, cls.WorkContext(project_id=web, issue_iid=4), monday)
        assert before is not None and before.item_id == ops["id"]
        assert after is not None and after.id == moved["id"]
    listed = call(reader, "GET", f"/items/{ops['id']}/links?include_ended=true")
    assert {row["id"] for row in listed} == {epic["id"], issue["id"]}
    assert [row["id"] for row in call(reader, "GET", f"/items/{ops['id']}/links")] == [epic["id"]]

    # Never deleted or rewritten.
    with Session(migrated_engine) as db:
        for statement in (
            "DELETE FROM plan_link WHERE id = :id",
            "UPDATE plan_link SET target_key = 'project:0' WHERE id = :id",
            "UPDATE plan_link SET end_reason = 'x' WHERE id = :id",
        ):
            with pytest.raises(DBAPIError):
                db.execute(text(statement), {"id": issue["id"]})
            db.rollback()
        actions = set(
            db.scalars(
                select(AuditEvent.action).where(AuditEvent.resource_type == "plan_link")
            ).all()
        )
    assert actions == {"plan_link.added", "plan_link.ended"}
    assert project["created_by"]["user_id"] is not None
