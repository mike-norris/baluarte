"""Acceptance for labor cost (roadmap M17.6, docs/LABOR_COST.md#acceptance-m176).

The requirements' time and finance workflow, end to end:

1. A developer records project time, and engineering approves it.
2. Finance approves the CapEx/OpEx allocation.
3. Baluarte calculates costs using effective rates, including a contractor in another currency.
4. A monthly report reconciles totals by developer and by project and epic.
5. Finance closes the month.
6. A later correction is posted as a traceable adjustment.
7. The closed month's figures are reproduced unchanged from the export.
"""

import csv
import io
import json
import zipfile
from datetime import timedelta
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session
from test_cost_classification import FIN, get, send, world
from test_exceptions import client_as
from test_people import post, user
from test_period_closing import close
from test_timesheets import SHEETS, TIME
from test_timesheets import send as call

from baluarte.auth.roles import Role
from baluarte.db.models import AppUser
from baluarte.finance import periods

pytestmark = [pytest.mark.db, pytest.mark.usefixtures("project_time_recorded_before_m29_3")]


def export(api: TestClient, month: str) -> zipfile.ZipFile:
    response = api.get(f"{FIN}/exports", params={"month": month})
    assert response.status_code == 200, response.text
    return zipfile.ZipFile(io.BytesIO(response.content))


def rows(archive: zipfile.ZipFile, name: str) -> list[dict[str, Any]]:
    return list(csv.DictReader(io.StringIO(archive.read(name).decode())))


def test_time_is_approved_priced_reconciled_closed_and_corrected(migrated_engine: Engine) -> None:
    # 1. Time recorded and approved by engineering. The developer's week is in the world: 2 h
    # on acme/web#3 (epic acme&5), 1 h on acme/ops, 30 minutes in a meeting. A contractor
    # records 4 h on the same issue, approved by the same lead.
    w = world(migrated_engine)
    boss, lead, monday = w["boss"], w["lead"], w["monday"]
    with Session(migrated_engine) as db:
        dev_id = db.scalar(select(AppUser.id).where(AppUser.subject == "dev"))
        lead_id = db.scalar(select(AppUser.id).where(AppUser.subject == "lead"))
    assert dev_id is not None and lead_id is not None
    dev = client_as(migrated_engine, dev_id, Role.ANALYST)
    hired_id = user(migrated_engine, "hired")
    hired_person = post(
        boss, "", {"display_name": "Hired", "time_zone": "UTC", "user_id": hired_id}
    )["id"]
    post(boss, f"/{hired_person}/approvers", {"user_id": lead_id, "role": "primary"})
    post(boss, f"/{hired_person}/sources", {"source": "baluarte", "effective_from": str(monday)})
    hired = client_as(migrated_engine, hired_id, Role.ANALYST)
    call(
        hired,
        "POST",
        f"{TIME}/records",
        {
            "work_date": str(monday),
            "minutes": 240,
            "category": "development",
            "reference": "acme/web#3",
        },
        201,
    )
    sheet = call(hired, "POST", f"{SHEETS}/submit", {"on": str(monday)}, 200)["current"]
    call(lead, "POST", f"{SHEETS}/{sheet['id']}/approve", {}, 200)

    money_id = user(migrated_engine, "money")
    money = client_as(migrated_engine, money_id, Role.FINANCE)
    books = client_as(migrated_engine, user(migrated_engine, "books"), Role.FINANCE)
    month = monday.replace(day=1)
    label = f"{month:%Y-%m}"
    start = str(month - timedelta(days=40))

    # 2. Engineering proposes, finance approves: the epic is CapEx, the ops project OpEx,
    # meetings always OpEx.
    policy = send(
        money, "/policies", {"name": "Software", "body": "ASC 350-40", "effective_from": start}
    )
    version = policy["versions"][0]["id"]
    for body in (
        {"reference": "acme&5", "treatment": "capex"},
        {"reference": "acme/ops", "treatment": "opex"},
        {"category": "meeting", "treatment": "opex", "always_opex": True},
    ):
        proposal = send(
            lead, "/classifications", {"effective_from": start, "rationale": "R", **body}
        )
        send(
            books, f"/classifications/{proposal['id']}/approve", {"policy_version_id": version}, 200
        )

    # 3. Rates in force: the developer at 100 USD loaded 1.2, the contractor at 80 EUR at 1.10.
    send(money, "/currency", {"currency": "USD"})
    people = {p["display_name"]: p["person_id"] for p in get(money, "/people")["people"]}
    for name, amount, currency, factor, kind in (
        ("Dev", "100", "USD", "1.2", "employee"),
        ("Hired", "80", "EUR", "1", "contractor"),
    ):
        send(
            money,
            "/rates",
            {
                "person_id": people[name],
                "kind": kind,
                "hourly_amount": amount,
                "currency": currency,
                "loaded_factor": factor,
                "effective_from": start,
            },
        )
    send(
        money,
        "/exchange-rates",
        {"currency": "EUR", "rate": "1.10", "effective_from": start, "source": "ECB"},
    )
    priced = get(money, "/costs", since=str(month), until=str(periods.month_end(month)))
    assert {line["state"] for line in priced["lines"]} == {"actual"}
    totals = priced["totals"]
    # Dev: 2 h x 120 = 240 CapEx, 1 h x 120 = 120 OpEx, 0.5 h x 120 = 60 OpEx.
    # Hired: 4 h x 80 EUR = 320 EUR x 1.10 = 352 USD CapEx.
    assert (Decimal(totals["capex"]), Decimal(totals["opex"])) == (Decimal("592"), Decimal("180"))

    # 4. The monthly report reconciles by developer and by project and epic.
    rec = get(money, "/reconciliation", month=label)
    by_person = {g["label"]: Decimal(g["totals"]["amount"]) for g in rec["by_person"]}
    by_work = {g["label"]: Decimal(g["totals"]["amount"]) for g in rec["by_work"]}
    assert by_person == {"Dev": Decimal("420"), "Hired": Decimal("352")}
    assert by_work == {
        "acme/web, epic acme&5": Decimal("592"),
        "acme/ops, no epic": Decimal("120"),
        "No project (meeting)": Decimal("60"),
    }
    assert sum(by_person.values()) == sum(by_work.values()) == Decimal(rec["totals"]["amount"])
    assert all(Decimal(v) == 0 for v in rec["difference"].values())

    # 5. Finance closes the month.
    first = close(migrated_engine, month, money_id)
    before = export(money, label)
    frozen = rows(before, "lines.csv")
    assert len(frozen) == 4

    # 6. A correction after the close: the developer's acme/ops time was 3 h, not 1 h. The
    # closed month does not change; the next close posts an adjustment pointing back to it.
    week = call(dev, "GET", f"{SHEETS}?on={monday}", None, 200)
    call(
        dev, "POST", f"{SHEETS}/{week['current']['id']}/correct", {"reason": "Missed ops time"}, 201
    )
    records = call(dev, "GET", f"{TIME}/records?start={monday}&end={monday}", None, 200)["items"]
    ops = next(r for r in records if (r["target"] or {}).get("reference") == "acme/ops")
    call(
        dev,
        "PUT",
        f"{TIME}/records/{ops['id']}",
        {
            "work_date": str(monday),
            "minutes": 180,
            "category": "development",
            "reference": "acme/ops",
        },
        200,
    )
    fixed = call(dev, "POST", f"{SHEETS}/submit", {"on": str(monday)}, 200)["current"]
    call(lead, "POST", f"{SHEETS}/{fixed['id']}/approve", {}, 200)
    pending = get(money, "/periods")["pending_adjustments"]
    assert [(a["kind"], a["reference"], Decimal(a["opex_delta"])) for a in pending] == [
        ("changed", "acme/ops", Decimal("240"))
    ]
    following = periods.next_month(month)
    close(migrated_engine, following, money_id)
    posted = get(money, f"/periods/{following:%Y-%m}")["posted"]
    assert len(posted) == 1
    adjustment = posted[0]
    assert adjustment["month"] == label
    assert adjustment["timesheet_version"] == fixed["version"]
    ops_line = next(line for line in frozen if line["reference"] == "acme/ops")
    assert adjustment["previous_line_id"] == int(ops_line["frozen_line_id"])

    # 7. The closed month's figures come back unchanged from the export, with the adjustment
    # beside them.
    after = export(money, label)
    assert rows(after, "lines.csv") == frozen
    assert rows(after, "by_person.csv") == rows(before, "by_person.csv")
    assert rows(after, "by_work.csv") == rows(before, "by_work.csv")
    manifest = json.loads(after.read("manifest.json"))
    assert manifest["close_id"] == first.id
    assert manifest["totals"] == json.loads(before.read("manifest.json"))["totals"]
    adjustments = rows(after, "adjustments.csv")
    assert [(a["kind"], a["opex_delta"]) for a in adjustments] == [("changed", "240.00")]
    assert manifest["counts"]["adjustments"] == 1
