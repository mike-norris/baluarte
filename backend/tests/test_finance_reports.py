"""Finance reports and exports (roadmap M19.3): the capitalization schedule with adjustments
where posted, department and cost center budgets beside their actual, and CSV and .xlsx exports
with a manifest that verifies."""

import csv
import hashlib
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
from test_exceptions import client_as
from test_people import HEADERS, post, user
from test_period_closing import close
from test_reports import REPORTS, report, setup
from test_timesheets import SHEETS, TIME
from test_timesheets import send as raw

from baluarte.auth.roles import Role
from baluarte.db.models import AuditEvent
from baluarte.finance import periods

pytestmark = [pytest.mark.db, pytest.mark.usefixtures("project_time_recorded_before_m29_3")]


def unzip(data: bytes) -> dict[str, bytes]:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        return {name: archive.read(name) for name in archive.namelist()}


def export(api: TestClient, key: str, since: Any, until: Any, fmt: str, *group_by: str) -> Any:
    response = api.get(
        f"{REPORTS}/{key}/export",
        params={
            "since": str(since),
            "until": str(until),
            "format": fmt,
            "group_by": list(group_by),
        },
    )
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "application/zip"
    return unzip(response.content)


def test_the_capitalization_schedule_counts_adjustments_where_they_are_posted(
    migrated_engine: Engine,
) -> None:
    s = setup(migrated_engine)
    month, boss, money = s["month"], s["boss"], s["money"]
    money_id = user(migrated_engine, "closer")
    # Eve's week is submitted before the month closes and approved after it.
    eve_user = user(migrated_engine, "eve")
    eve = post(boss, "", {"display_name": "Eve", "time_zone": "UTC", "user_id": eve_user})["id"]
    post(boss, f"/{eve}/approvers", {"user_id": money_id, "role": "primary"})
    post(boss, f"/{eve}/sources", {"source": "baluarte", "effective_from": str(s["monday"])})
    eve_api = client_as(migrated_engine, eve_user, Role.ANALYST)
    body = {"work_date": str(s["monday"]), "minutes": 120, "category": "development",
            "reference": "acme/web"}  # fmt: skip
    raw(eve_api, "POST", f"{TIME}/records", body, 201)
    sheet = raw(eve_api, "POST", f"{SHEETS}/submit", {"on": str(s["monday"])}, 200)["current"]
    rate = {"person_id": eve, "kind": "employee", "hourly_amount": "100", "currency": "USD",
            "loaded_factor": "1", "effective_from": str(month - timedelta(days=31))}  # fmt: skip
    money.post("/api/v1/finance/rates", json=rate, headers=HEADERS)

    close(migrated_engine, month, money_id)
    approver = client_as(migrated_engine, money_id, Role.MANAGER)
    raw(approver, "POST", f"{SHEETS}/{sheet['id']}/approve", {}, 200)
    following = periods.next_month(month)
    close(migrated_engine, following, money_id)

    schedule = report(money, "capitalization", month, "month", "entry", until=following)
    rows = {
        tuple(k["label"] for k in g["keys"]): g["figures"]["measures"] for g in schedule["groups"]
    }
    # The closed month as frozen; Eve's two hours land in the month whose close posted them.
    assert rows[(f"{month:%Y-%m}", "Cost lines")]["provisional"] == "650.00"
    assert rows[(f"{following:%Y-%m}", "Adjustments to earlier months")]["hours"] == "2.0000"
    assert rows[(f"{following:%Y-%m}", "Adjustments to earlier months")]["provisional"] == (
        "200.0000"
    )
    assert {c["source"] for c in schedule["coverage"]} == {"closed"}
    adjusted = schedule["groups"][-1]
    lines = money.get(
        f"{REPORTS}/capitalization/lines",
        params={
            "since": str(month),
            "until": str(following),
            "filter": [f"{k['dimension']}:{k['key']}" for k in adjusted["keys"]],
        },
    ).json()["lines"]
    assert [x["detail"]["adjusts"] for x in lines] == [f"{month:%Y-%m}"]
    assert lines[0]["detail"]["posted_in"] == f"{following:%Y-%m}"
    presets = {d["key"]: d["presets"] for d in money.get(REPORTS).json()}
    assert presets["capitalization"][0]["key"] == "by_project"
    assert any(p["group_by"] == ["department", "worker"] for p in presets["cost"])


def test_finance_budgets_departments_and_cost_centers_against_actual(
    migrated_engine: Engine,
) -> None:
    s = setup(migrated_engine)
    month, money = s["month"], s["money"]
    eng, ops = s["units"]["ENG"], s["units"]["OPS"]
    budget = {"org_unit_id": eng, "start_month": str(month), "end_month": str(month),
              "hours": "10", "amount": "1000"}  # fmt: skip
    made = money.post(f"{REPORTS}/budgets", json=budget, headers=HEADERS)
    assert made.status_code == 201, made.text
    assert made.json()["version"] == 1
    # Periods never overlap; a new version of the same period needs a reason.
    wider = {**budget, "end_month": str(periods.next_month(month))}
    assert money.post(f"{REPORTS}/budgets", json=wider, headers=HEADERS).status_code == 409
    again = money.post(f"{REPORTS}/budgets", json=budget, headers=HEADERS)
    assert again.json()["detail"]["code"] == "reason"
    again = money.post(f"{REPORTS}/budgets", json={**budget, "amount": "900", "reason": "Cut"},
                       headers=HEADERS)  # fmt: skip
    assert again.json()["version"] == 2
    small = {"org_unit_id": ops, "start_month": str(month), "end_month": str(month), "hours": "1"}
    money.post(f"{REPORTS}/budgets", json=small, headers=HEADERS)
    lead = client_as(migrated_engine, user(migrated_engine, "plan"), Role.MANAGER)
    assert lead.post(f"{REPORTS}/budgets", json=small, headers=HEADERS).status_code == 403

    window = {"since": str(month), "until": str(month)}
    lines = {x["label"]: x for x in money.get(f"{REPORTS}/budgets", params=window).json()["lines"]}
    # ENG: Dev 3.5 h, Ann 1 h, Bob 1.5 h, all provisional at 100 USD.
    assert (lines["ENG · Eng"]["hours"], lines["ENG · Eng"]["provisional"]) == ("6.0000", "600.00")
    assert lines["ENG · Eng"]["remaining_amount"] == "300.0000"
    assert lines["ENG · Eng"]["remaining_hours"] == "4.0000"
    assert lines["ENG · Eng"]["version"] == 2
    assert lines["OPS · Ops"]["remaining_hours"] == "0.5000"
    # Below finance, the actual is withheld as in the cost report: OPS is one person, and ENG
    # would then reveal OPS as the total less ENG.
    seen = {x["label"]: x for x in lead.get(f"{REPORTS}/budgets", params=window).json()["lines"]}
    assert seen["OPS · Ops"]["withheld"] and seen["OPS · Ops"]["actual"] is None
    assert seen["ENG · Eng"]["withheld"] and seen["ENG · Eng"]["remaining_amount"] is None
    assert seen["ENG · Eng"]["hours"] == "6.0000"
    with Session(migrated_engine) as db:
        assert "org_budget.set" in set(db.scalars(select(AuditEvent.action)).all())


def test_exports_hold_the_same_figures_in_csv_and_xlsx_and_verify(migrated_engine: Engine) -> None:
    s = setup(migrated_engine)
    month, money = s["month"], s["money"]
    shown = report(money, "cost", month, "department")
    files = export(money, "cost", month, month, "csv", "department")
    assert set(files) == {
        "summary.csv",
        "lines.csv",
        "coverage.csv",
        "definition.json",
        "README.txt",
        "manifest.json",
        "SHA256SUMS",
    }
    manifest = json.loads(files["manifest.json"])
    for entry in manifest["files"]:
        assert hashlib.sha256(files[entry["name"]]).hexdigest() == entry["sha256"]
    for line in files["SHA256SUMS"].decode().splitlines():
        digest, name = line.split("  ")
        assert hashlib.sha256(files[name]).hexdigest() == digest
    summary = list(csv.DictReader(io.StringIO(files["summary.csv"].decode())))
    assert summary[-1]["department"] == "Total"
    assert Decimal(summary[-1]["provisional"]) == Decimal(shown["total"]["measures"]["provisional"])
    lines = list(csv.DictReader(io.StringIO(files["lines.csv"].decode())))
    assert len(lines) == shown["total"]["lines"]
    assert sum(Decimal(x["money_reporting_amount"]) for x in lines) == Decimal("650")
    assert manifest["total"]["provisional"] == summary[-1]["provisional"]

    book = export(money, "cost", month, month, "xlsx", "department")
    assert "report.xlsx" in book and "summary.csv" not in book
    sheets = unzip(book["report.xlsx"])["xl/workbook.xml"].decode()
    for name in ("Summary", "Lines", "Coverage", "Definition"):
        assert f'name="{name}"' in sheets
    assert json.loads(book["manifest.json"])["total"] == manifest["total"]

    # Below finance the export holds what the reader sees: no people, no amounts per line.
    lead = client_as(migrated_engine, user(migrated_engine, "plan"), Role.MANAGER)
    theirs = export(lead, "cost", month, month, "csv", "department")
    rows = list(csv.DictReader(io.StringIO(theirs["lines.csv"].decode())))
    assert rows and all(not r["person"] and "money_reporting_amount" not in r for r in rows)
    withheld = list(csv.DictReader(io.StringIO(theirs["summary.csv"].decode())))
    assert all(r["provisional"] == "" for r in withheld[:-1])
    assert withheld[-1]["provisional"] == "650.00"
    with Session(migrated_engine) as db:
        assert "report.exported" in set(db.scalars(select(AuditEvent.action)).all())


def test_time_per_person_turned_off_hides_people_in_reports(
    migrated_engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    s = setup(migrated_engine)
    monkeypatch.setenv("BALUARTE_TIME_PER_PERSON", "false")
    refused = report(s["boss"], "hours", s["month"], "person", expected=403)
    assert refused["detail"]["code"] == "forbidden"
    assert report(s["boss"], "hours", s["month"], "department")["groups"]
