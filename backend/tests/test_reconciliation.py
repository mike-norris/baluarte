"""Reconciliation and finance exports (roadmap M17.5): a month's cost by person and by project
and epic sums the same lines to the same total; the export carries every line with the ids of
its records, a manifest and digests, and is audited."""

import csv
import hashlib
import io
import json
import zipfile
from datetime import timedelta
from decimal import Decimal

import pytest
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session
from test_cost_classification import FIN, get, send, world
from test_exceptions import client_as
from test_people import user
from test_period_closing import close

from baluarte.auth.roles import Role
from baluarte.db.models import AuditEvent

pytestmark = [pytest.mark.db, pytest.mark.usefixtures("project_time_recorded_before_m29_3")]


def test_both_views_reconcile_and_the_export_traces_every_line(migrated_engine: Engine) -> None:
    w = world(migrated_engine)
    lead, monday = w["lead"], w["monday"]
    money_id = user(migrated_engine, "money")
    money = client_as(migrated_engine, money_id, Role.FINANCE)
    books = client_as(migrated_engine, user(migrated_engine, "books"), Role.FINANCE)
    month = monday.replace(day=1)
    start = str(month - timedelta(days=40))
    send(money, "/currency", {"currency": "USD"})
    dev = get(money, "/people")["people"][0]
    send(
        money,
        "/rates",
        {
            "person_id": dev["person_id"],
            "kind": "employee",
            "hourly_amount": "100",
            "currency": "USD",
            "effective_from": start,
        },
    )
    policy = send(money, "/policies", {"name": "P", "body": "ASC", "effective_from": start})
    proposal = send(
        lead,
        "/classifications",
        {"reference": "acme&5", "treatment": "capex", "effective_from": start, "rationale": "R"},
    )
    send(
        books,
        f"/classifications/{proposal['id']}/approve",
        {"policy_version_id": policy["versions"][0]["id"]},
        200,
    )

    # Pay stays with finance.
    assert (
        w["boss"].get(f"{FIN}/reconciliation", params={"month": f"{month:%Y-%m}"}).status_code
        == 403
    )
    assert lead.get(f"{FIN}/exports", params={"month": f"{month:%Y-%m}"}).status_code == 403
    assert money.get(f"{FIN}/reconciliation", params={"month": "2026-13"}).status_code == 422

    rec = get(money, "/reconciliation", month=f"{month:%Y-%m}")
    assert rec["source"] == "calculated"
    assert [g["label"] for g in rec["by_person"]] == ["Dev"]
    work = {g["label"]: g["totals"] for g in rec["by_work"]}
    assert set(work) == {"acme/web, epic acme&5", "acme/ops, no epic", "No project (meeting)"}
    assert Decimal(work["acme/web, epic acme&5"]["capex"]) == Decimal("200")
    assert Decimal(work["acme/ops, no epic"]["provisional"]) == Decimal("100")
    assert Decimal(rec["totals"]["amount"]) == Decimal("350")
    assert all(Decimal(v) == 0 for v in rec["difference"].values())
    assert sum(len(g["line_keys"]) for g in rec["by_work"]) == len(rec["lines"]) == 3
    assert rec["pending_approvals"] == 0

    # Closed: the frozen lines, the same totals.
    close(migrated_engine, month, money_id)
    closed = get(money, "/reconciliation", month=f"{month:%Y-%m}")
    assert closed["source"] == "closed" and closed["close_id"]
    assert closed["totals"] == rec["totals"]

    response = money.get(f"{FIN}/exports", params={"month": f"{month:%Y-%m}"})
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/zip"
    archive = zipfile.ZipFile(io.BytesIO(response.content))
    manifest = json.loads(archive.read("manifest.json"))
    assert manifest["export_format"] == "finance-export/v1"
    assert manifest["source"] == "closed"
    for entry in manifest["files"]:
        assert hashlib.sha256(archive.read(entry["name"])).hexdigest() == entry["sha256"]
    sums = archive.read("SHA256SUMS").decode().splitlines()
    assert any(line.endswith("  manifest.json") for line in sums)
    lines = list(csv.DictReader(io.StringIO(archive.read("lines.csv").decode())))
    assert len(lines) == 3
    for line in lines:
        assert line["timesheet_line_id"] and line["timesheet_id"] and line["rate_id"]
        assert line["frozen_line_id"]
    web = next(line for line in lines if line["reference"] == "acme/web#3")
    assert (web["classification_id"], web["policy_version_id"]) != ("", "")
    assert web["work_group"] == "acme/web, epic acme&5"
    jsonl = [json.loads(x) for x in archive.read("lines.jsonl").decode().splitlines()]
    assert {x["line_key"] for x in jsonl} == {x["line_key"] for x in lines}
    approvals = list(csv.DictReader(io.StringIO(archive.read("approvals.csv").decode())))
    assert {a["action"] for a in approvals} >= {"submitted", "approved"}
    assert "contains pay" in archive.read("README.txt").decode()

    with Session(migrated_engine) as db:
        event = db.scalars(select(AuditEvent).where(AuditEvent.action == "costs.exported")).one()
        assert event.details["sha256"] == hashlib.sha256(response.content).hexdigest()
        assert event.details["month"] == f"{month:%Y-%m}"
