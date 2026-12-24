"""Classification from labels (M29.2, ADR-0032): the approved label map classifies time by an
item's own label, else its epic's; finance's decisions on an item or epic still win; conflicts
stay pending; merge requests follow the issue they close; and the close records the map version."""

from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import Engine, select, update
from sqlalchemy.orm import Session
from test_cost_classification import get, send
from test_exceptions import client_as
from test_label_map import MAP, world
from test_people import user
from test_period_closing import close

from baluarte.auth.roles import Role
from baluarte.db.models import EpicContext, MergeRequestContext, PeriodCostLine
from baluarte.finance import classification as cls
from baluarte.finance import costs

pytestmark = [pytest.mark.db, pytest.mark.usefixtures("project_time_recorded_before_m29_3")]

MERGE_REQUESTS = (
    (40, "development", "acme/web!2"),  # closes #4
    (35, "development", "acme/web!13"),  # closes nothing known
)


def approve_map(engine: Engine, monday: Any) -> dict[str, Any]:
    money_id = user(engine, "money")
    money = client_as(engine, money_id, Role.FINANCE)
    books = client_as(engine, user(engine, "books"), Role.FINANCE)
    start = str(monday.replace(day=1) - timedelta(days=40))
    policy = send(
        money, "/policies", {"name": "Software", "body": "ASC 350-40", "effective_from": start}
    )
    policy_version = policy["versions"][0]["id"]
    version = send(
        money,
        "/label-maps",
        {
            "entries": MAP,
            "effective_from": start,
            "policy_version_id": policy_version,
            "rationale": "Build and run",
        },
    )
    send(books, f"/label-maps/{version['id']}/approve", {}, 200)
    return {
        "money": money,
        "money_id": money_id,
        "books": books,
        "start": start,
        "policy_version": policy_version,
        "version": version["id"],
    }


def decide(m: dict[str, Any], body: dict[str, Any]) -> None:
    proposal = send(
        m["money"], "/classifications", {"effective_from": m["start"], "rationale": "R", **body}
    )
    send(
        m["books"],
        f"/classifications/{proposal['id']}/approve",
        {"policy_version_id": m["policy_version"]},
        200,
    )


def applied(engine: Engine, monday: Any) -> dict[str, cls.Applied]:
    with Session(engine) as db:
        lines, _ = costs.calculate(db, monday, monday)
    return {line.reference or line.category or "?": line.applied for line in lines}


def closes(
    engine: Engine,
    w: dict[str, Any],
    iid: int,
    issues: list[int],
    labels: list[str] | None = None,
) -> None:
    with Session(engine) as db:
        db.add(
            MergeRequestContext(
                project_id=w["web"],
                merge_request_iid=iid,
                instance_id=w["instance"],
                closes_issue_iids=issues,
                labels=labels,
                observation_id=w["observation"],
            )
        )
        db.commit()


def test_the_label_map_classifies_time_by_item_then_epic(migrated_engine: Engine) -> None:
    w = world(migrated_engine, MERGE_REQUESTS)
    monday = w["monday"]
    closes(migrated_engine, w, 2, [4])

    # No approved map: classification is as it was, all pending here.
    before = applied(migrated_engine, monday)
    assert {a.state for a in before.values()} == {"pending"}
    assert {a.label_source for a in before.values()} == {None}

    m = approve_map(migrated_engine, monday)
    found = applied(migrated_engine, monday)
    summary = {
        ref: (a.state, a.source, a.treatment, a.capex_percent, a.label_source)
        for ref, a in found.items()
    }
    assert summary == {
        "acme/web#3": ("approved", "epic_label", "capex", 100, "epic_label"),
        "acme/web#4": ("approved", "label", "opex", 0, "label"),
        # A merge request without labels of its own follows the issue it closes.
        "acme/web!2": ("approved", "label", "opex", 0, "label"),
        "acme/web#6": ("pending", None, None, 0, "conflict"),
        "acme/web#7": ("pending", None, None, 0, "no_epic"),
        "acme/web#8": ("pending", None, None, 0, "epic_unclassified"),
        "acme/web#11": ("pending", None, None, 0, "epic_unknown"),
        "acme/web#10": ("pending", None, None, 0, "not_read"),
        "acme/web!13": ("pending", None, None, 0, "not_read"),
        "acme&9": ("pending", None, None, 0, "epic_unclassified"),
        "acme/ops": ("pending", None, None, 0, None),
        "meeting": ("pending", None, None, 0, None),
    }
    epic_label = found["acme/web#3"]
    assert epic_label.labels == ("Build",)
    assert (epic_label.label_map_version_id, epic_label.policy_version_id) == (
        m["version"],
        m["policy_version"],
    )
    assert found["acme/web#6"].labels == ("Build", "Run")

    # The API says the same, line by line and for one item.
    lines = {
        ln["reference"]: ln
        for ln in get(m["books"], "/costs", since=str(monday), until=str(monday))["lines"]
    }
    assert (lines["acme/web#3"]["classified_by"], lines["acme/web#3"]["label_map_version_id"]) == (
        "epic_label",
        m["version"],
    )
    assert lines["acme/web#6"]["label_source"] == "conflict"
    one = get(m["books"], "/classifications/applies", reference="acme/web#4", on=str(monday))
    assert (one["source"], one["treatment"], one["labels"]) == ("label", "opex", ["Run"])


def test_a_merge_request_is_classified_by_its_own_labels_once_read(
    migrated_engine: Engine,
) -> None:
    # Its own mapped label, read with its context, wins over the issue it closes.
    w = world(migrated_engine, MERGE_REQUESTS)
    monday = w["monday"]
    closes(migrated_engine, w, 2, [4], labels=["Build", "frontend"])
    closes(migrated_engine, w, 13, [], labels=[])
    approve_map(migrated_engine, monday)
    found = applied(migrated_engine, monday)
    assert (found["acme/web!2"].source, found["acme/web!2"].treatment) == ("label", "capex")
    assert found["acme/web!2"].labels == ("Build",)
    # Read, with no label and no issue it closes: flagged as having no epic, no longer unread.
    assert found["acme/web!13"].label_source == "no_epic"


def test_finance_decisions_still_win_and_conflicts_wait_for_them(migrated_engine: Engine) -> None:
    w = world(migrated_engine)
    monday = w["monday"]
    m = approve_map(migrated_engine, monday)

    # A preliminary phase makes unlabelled work OpEx, not labelled work.
    send(
        m["money"],
        "/phases",
        {
            "project": "acme/web",
            "phase": "preliminary",
            "effective_from": m["start"],
            "reason": "Pilot",
        },
    )
    found = applied(migrated_engine, monday)
    assert (found["acme/web#3"].source, found["acme/web#3"].treatment) == ("epic_label", "capex")
    assert (found["acme/web#7"].source, found["acme/web#7"].treatment) == ("phase", "opex")
    assert found["acme/web#6"].state == "pending"

    # Finance's issue classification beats the issue's label; its epic classification beats the
    # epic's label, not an item's own; the project never stands in for a conflict.
    decide(m, {"reference": "acme/web#4", "treatment": "capex"})
    decide(m, {"reference": "acme&5", "treatment": "mixed", "capex_percent": 60})
    decide(m, {"reference": "acme/web", "treatment": "capex"})
    found = applied(migrated_engine, monday)
    assert (found["acme/web#4"].source, found["acme/web#4"].treatment) == ("issue", "capex")
    assert (found["acme/web#3"].source, found["acme/web#3"].capex_percent) == ("epic", 60)
    assert found["acme/web#3"].label_map_version_id is None
    assert found["acme/web#6"].state == "pending"
    decide(m, {"reference": "acme/web#6", "treatment": "opex"})
    resolved = applied(migrated_engine, monday)["acme/web#6"]
    assert (resolved.source, resolved.treatment, resolved.label_source) == (
        "issue",
        "opex",
        "conflict",
    )


def priced(m: dict[str, Any]) -> None:
    send(m["money"], "/currency", {"currency": "USD"})
    people = {p["display_name"]: p["person_id"] for p in get(m["money"], "/people")["people"]}
    send(
        m["money"],
        "/rates",
        {
            "person_id": people["Dev"],
            "kind": "employee",
            "hourly_amount": "100",
            "currency": "USD",
            "loaded_factor": "1",
            "effective_from": m["start"],
        },
    )


def test_the_close_records_the_map_version_and_later_label_changes_post_adjustments(
    migrated_engine: Engine,
) -> None:
    w = world(migrated_engine)
    monday = w["monday"]
    m = approve_map(migrated_engine, monday)
    priced(m)
    month = monday.replace(day=1)
    first = close(migrated_engine, month, m["money_id"])
    with Session(migrated_engine) as db:
        frozen = {
            row.reference: row
            for row in db.scalars(select(PeriodCostLine).where(PeriodCostLine.close_id == first.id))
        }
    assert (frozen["acme/web#3"].classified_by, frozen["acme/web#3"].label_map_version_id) == (
        "epic_label",
        m["version"],
    )
    assert frozen["acme/web#3"].capex == frozen["acme/web#3"].reporting_amount
    assert frozen["acme/ops"].label_map_version_id is None

    # The epic is relabelled as run work after the close: the month keeps its figures and the
    # change waits as an adjustment for the next close.
    with Session(migrated_engine) as db:
        db.execute(
            update(EpicContext)
            .where(EpicContext.group_id == w["group"], EpicContext.epic_iid == 5)
            .values(labels=["Run"])
        )
        db.commit()
    pending = get(m["money"], "/periods")["pending_adjustments"]
    changed = [a for a in pending if a["reference"] == "acme/web#3"]
    assert len(changed) == 1
    assert changed[0]["capex_delta"].startswith("-200")
    assert changed[0]["opex_delta"].startswith("200")
