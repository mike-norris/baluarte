"""Cost calculation (roadmap M17.3): approved time priced at the rate in force, converted to the
reporting currency, split by the classification that applies, with decimal rounding once per
line and totals that are sums of lines."""

from datetime import timedelta
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session
from test_cost_classification import FIN, get, send, world
from test_exceptions import client_as
from test_people import HEADERS, user

from baluarte.auth.roles import Role
from baluarte.db.models import AuditEvent
from baluarte.finance.costs import hours_of, minor_units, to_currency


def test_rounding_is_decimal_half_even_to_the_minor_unit() -> None:
    assert hours_of(20) == Decimal("0.3333")
    assert hours_of(90) == Decimal("1.5000")
    assert to_currency(Decimal("1.005"), "USD") == Decimal("1.00")
    assert to_currency(Decimal("1.015"), "USD") == Decimal("1.02")
    assert to_currency(Decimal("1234.5"), "JPY") == Decimal("1234")
    assert to_currency(Decimal("1.2345"), "KWD") == Decimal("1.234")
    assert minor_units("EUR") == 2


pytestmark = [pytest.mark.db, pytest.mark.usefixtures("project_time_recorded_before_m29_3")]


def by_reference(body: dict[str, Any]) -> dict[str | None, dict[str, Any]]:
    return {line["reference"] or line["category"]: line for line in body["lines"]}


def test_approved_time_is_priced_converted_and_classified(migrated_engine: Engine) -> None:
    w = world(migrated_engine)
    lead, monday = w["lead"], w["monday"]
    money = client_as(migrated_engine, user(migrated_engine, "money"), Role.FINANCE)
    books = client_as(migrated_engine, user(migrated_engine, "books"), Role.FINANCE)
    start = str(monday - timedelta(days=30))
    window = {"since": str(monday), "until": str(monday + timedelta(days=6))}

    # Pay stays with finance.
    assert w["boss"].get(f"{FIN}/costs").status_code == 403
    assert lead.get(f"{FIN}/costs").status_code == 403

    # No rate yet: every line is unpriced, its hours still counted.
    body = get(money, "/costs", **window)
    assert body["totals"]["lines"] == 3
    assert Decimal(body["totals"]["hours"]) == Decimal("3.5")
    assert Decimal(body["totals"]["unpriced_hours"]) == Decimal("3.5")
    assert body["totals"]["unpriced_reasons"] == {"no_rate": 3}
    assert body["reporting_currency"] is None

    # A contractor paid in EUR, reported in USD: no exchange rate, still unpriced.
    send(money, "/currency", {"currency": "USD"})
    dev = get(money, "/people")["people"][0]
    send(
        money,
        "/rates",
        {
            "person_id": dev["person_id"],
            "kind": "contractor",
            "hourly_amount": "80",
            "currency": "EUR",
            "loaded_factor": "1.25",
            "effective_from": start,
        },
    )
    body = get(money, "/costs", **window)
    assert body["totals"]["unpriced_reasons"] == {"no_exchange_rate": 3}
    line = by_reference(body)["acme/web#3"]
    assert Decimal(line["amount"]) == Decimal("200.00")
    assert line["reporting_amount"] is None

    send(
        money,
        "/exchange-rates",
        {"currency": "EUR", "rate": "1.08", "effective_from": start, "source": "ECB"},
    )
    body = get(money, "/costs", **window)
    lines = by_reference(body)
    assert Decimal(lines["acme/web#3"]["reporting_amount"]) == Decimal("216.00")
    assert Decimal(lines["acme/ops"]["reporting_amount"]) == Decimal("108.00")
    assert Decimal(lines["meeting"]["reporting_amount"]) == Decimal("54.00")
    # Nothing classified: priced but provisional, never CapEx.
    assert {line["state"] for line in body["lines"]} == {"provisional"}
    assert Decimal(body["totals"]["provisional"]) == Decimal("378.00")
    assert Decimal(body["totals"]["capex"]) == 0

    # Classify: the project as CapEx, meetings always OpEx; acme/ops stays pending.
    policy = send(money, "/policies", {"name": "P", "body": "ASC", "effective_from": start})
    version = policy["versions"][0]["id"]

    def classify(body: dict[str, Any]) -> None:
        proposal = send(
            lead, "/classifications", {"effective_from": start, "rationale": "R", **body}
        )
        send(
            books, f"/classifications/{proposal['id']}/approve", {"policy_version_id": version}, 200
        )

    classify({"reference": "acme/web", "treatment": "capex"})
    classify({"category": "meeting", "treatment": "opex", "always_opex": True})
    body = get(money, "/costs", **window)
    lines = by_reference(body)
    assert (lines["acme/web#3"]["state"], lines["acme/web#3"]["classified_by"]) == (
        "actual",
        "project",
    )
    assert Decimal(lines["acme/web#3"]["capex"]) == Decimal("216.00")
    assert Decimal(lines["meeting"]["opex"]) == Decimal("54.00")
    assert lines["acme/ops"]["state"] == "provisional"
    totals = body["totals"]
    assert (Decimal(totals["actual"]), Decimal(totals["capex"]), Decimal(totals["opex"])) == (
        Decimal("270.00"),
        Decimal("216.00"),
        Decimal("54.00"),
    )
    assert Decimal(totals["provisional"]) == Decimal("108.00")

    # A mixed epic: CapEx rounded once, OpEx the rest, so the line still adds up.
    classify({"reference": "acme&5", "treatment": "mixed", "capex_percent": 33})
    line = by_reference(get(money, "/costs", **window))["acme/web#3"]
    assert line["classified_by"] == "epic"
    assert (Decimal(line["capex"]), Decimal(line["opex"])) == (Decimal("71.28"), Decimal("144.72"))
    assert Decimal(line["capex"]) + Decimal(line["opex"]) == Decimal(line["reporting_amount"])

    # Totals per person equal the overall totals; lines can be left out.
    summary = get(money, "/costs", with_lines="false", **window)
    assert summary["lines"] == []
    assert summary["people"][0]["totals"] == summary["totals"]
    assert summary["people"][0]["person"] == "Dev"
    backwards = {"since": str(monday), "until": str(monday - timedelta(days=1))}
    assert money.get(f"{FIN}/costs", params=backwards).status_code == 422
    refused = money.get(f"{FIN}/costs", params={"since": "2025-01-01", "until": "2026-12-31"})
    assert refused.status_code == 422

    # Each read is audited with its filters only.
    with Session(migrated_engine) as db:
        events = db.scalars(select(AuditEvent).where(AuditEvent.action == "costs.viewed")).all()
        assert events
        assert set(events[-1].details) == {"since", "until", "person_id"}
    assert money.post(f"{FIN}/costs", headers=HEADERS).status_code == 405
