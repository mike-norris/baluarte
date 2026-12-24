"""The sandbox's money: rates, classifications, closing, the label map and the portfolio.

One classification is left pending so the current month has provisional costs, and a correction
in a closed month shows an adjustment posted at the next close. Fran proposes a label map from the
first open month, after previewing what it classifies and flags; Riley approves it.
"""

from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

from baluarte.sandbox.acting import Acting
from baluarte.sandbox.workforce import DANA, Workforce, _record

# Loaded hourly rates: (amount, currency, kind, loaded factor).
RATES: dict[str, tuple[str, str, str, str]] = {
    "Dana Kim": ("68", "USD", "employee", "1.30"),
    "Sam Patel": ("74", "USD", "employee", "1.30"),
    "Priya Nair": ("82", "USD", "employee", "1.30"),
    "Jonas Weber": ("70", "USD", "employee", "1.30"),
    "Li Wei": ("88", "USD", "employee", "1.30"),
    "Omar Haddad": ("79", "USD", "employee", "1.30"),
    "Grace Otieno": ("92", "USD", "employee", "1.30"),
    "Tomas Silva": ("85", "EUR", "contractor", "1.00"),
}

POLICY = """\
Tidewater Ledger capitalization policy (fictional, sandbox).

Work on internal-use software in the application development phase is capitalized:
design, coding, testing and data conversion for new features. Preliminary research, training,
maintenance and meetings are expensed. Mixed work is split by the percentage approved for it.
"""


def _month(day: date) -> date:
    return day.replace(day=1)


def _next_month(day: date) -> date:
    return (day.replace(day=28) + timedelta(days=4)).replace(day=1)


def finance(acting: Acting, workforce: Workforce) -> None:
    since = workforce.window[0].isoformat()
    fran = acting.as_("fran")
    fran.call("POST", "/finance/currency", {"currency": "USD", "reason": "Group reporting"})
    fran.call(
        "POST",
        "/finance/exchange-rates",
        {
            "currency": "EUR",
            "rate": "1.0850",
            "effective_from": since,
            "source": "Fictional monthly average (sandbox)",
        },
    )
    for name, (amount, currency, kind, factor) in RATES.items():
        fran.call(
            "POST",
            "/finance/rates",
            {
                "person_id": workforce.people[name],
                "kind": kind,
                "hourly_amount": amount,
                "currency": currency,
                "loaded_factor": factor,
                "effective_from": since,
            },
        )
    policy = fran.call(
        "POST",
        "/finance/policies",
        {"name": "Capitalization policy", "body": POLICY, "effective_from": since},
    )
    version = policy["versions"][0]["id"]
    for project, phase in (
        ("tidewater/payments/ledger", "development"),
        ("tidewater/payments/checkout", "development"),
        ("tidewater/platform/api", "post_implementation"),
        ("tidewater/platform/infra", "post_implementation"),
    ):
        fran.call(
            "POST",
            "/finance/phases",
            {"project": project, "phase": phase, "effective_from": since},
        )

    morgan = acting.as_("morgan")
    proposals: list[tuple[dict[str, Any], bool]] = []
    for body, approve in (
        (
            {
                "reference": "tidewater/payments/ledger",
                "treatment": "mixed",
                "capex_percent": 70,
                "rationale": "New real-time ledger; about 30% is upkeep of the batch ledger.",
            },
            True,
        ),
        (
            {
                "reference": "tidewater/platform/api",
                "treatment": "opex",
                "rationale": "The API is in production; work on it is maintenance.",
            },
            True,
        ),
        (
            {
                "reference": "tidewater/platform/infra",
                "treatment": "opex",
                "rationale": "Infrastructure upkeep.",
            },
            True,
        ),
        (
            {
                "category": "meeting",
                "treatment": "opex",
                "always_opex": True,
                "rationale": "Meetings are never capitalized.",
            },
            True,
        ),
        (
            {
                "reference": "tidewater/payments/checkout",
                "treatment": "capex",
                "rationale": "Checkout conversion is new functionality; awaiting finance review.",
            },
            False,
        ),
    ):
        proposed = morgan.call(
            "POST", "/finance/classifications", {**body, "effective_from": since}
        )
        proposals.append((proposed, approve))
    fran = acting.as_("fran")
    for proposed, approve in proposals:
        if approve:
            fran.call(
                "POST",
                f"/finance/classifications/{proposed['id']}/approve",
                {"policy_version_id": version, "note": "Agrees with the policy"},
            )


def close_with_adjustment(acting: Acting, workforce: Workforce) -> None:
    """Close the oldest month, correct a week in it, then close the next month."""
    first = _month(workforce.window[0])
    acting.as_("fran").call(
        "POST", "/finance/periods", {"month": f"{first:%Y-%m}", "note": "Month-end close"}
    )
    # Dana's first whole week in that month.
    monday = min(day for day in workforce.dana_weeks if day >= first)
    dana = acting.as_("dana")
    dana.call(
        "POST",
        f"/time-capture/timesheets/{workforce.dana_weeks[monday]}/correct",
        {"reason": "Forgot an afternoon of ledger work on Wednesday"},
    )
    _record(dana, monday + timedelta(days=2), ("development", DANA[0][1], 120, DANA[0][3]))
    sheet = dana.call("POST", "/time-capture/timesheets/submit", {"on": monday.isoformat()})
    acting.as_("morgan").call(
        "POST",
        f"/time-capture/timesheets/{sheet['current']['id']}/approve",
        {"reason": "Correction checked"},
    )
    second = _next_month(first)
    acting.as_("fran").call(
        "POST",
        "/finance/periods",
        {"month": f"{second:%Y-%m}", "note": "Month-end close; includes a correction"},
    )


# The label map: GitLab labels that mean CapEx, OpEx or a mixed share. "migration" is used on no
# work yet, so the coverage lists it as unused.
LABEL_MAP = (
    {"label": "feature", "treatment": "capex"},
    {"label": "maintenance", "treatment": "opex"},
    {"label": "bug", "treatment": "opex"},
    {"label": "migration", "treatment": "mixed", "capex_percent": 60},
)


def label_map(acting: Acting, workforce: Workforce) -> None:
    """Fran previews and proposes the label map from the first open month; Riley approves it."""
    opened = _next_month(_next_month(_month(workforce.window[0])))
    fran = acting.as_("fran")
    policy = fran.call("GET", "/finance/policies")[0]["versions"][0]["id"]
    entries = list(LABEL_MAP)
    fran.call("POST", "/finance/label-maps/preview", {"entries": entries})
    proposed = fran.call(
        "POST",
        "/finance/label-maps",
        {
            "entries": entries,
            "effective_from": opened.isoformat(),
            "policy_version_id": policy,
            "rationale": "Teams label features and upkeep in GitLab; the epics carry them down.",
        },
    )
    acting.as_("riley").call(
        "POST",
        f"/finance/label-maps/{proposed['id']}/approve",
        {"note": "Matches the capitalization policy"},
    )


def portfolio(acting: Acting, workforce: Workforce, gitlab: int, now: datetime) -> None:
    start = workforce.window[0]
    today = now.date()
    morgan = acting.as_("morgan")
    owner = acting.user_ids["morgan"]

    def item(level: str, name: str, parent: int | None = None, **extra: Any) -> int:
        body = {"level": level, "name": name, "parent_id": parent, "owner_user_id": owner}
        return int(morgan.call("POST", "/portfolio/items", body | extra)["id"])

    products = {
        name: morgan.call("POST", "/portfolio/products", {"name": name})["id"]
        for name in ("Payments", "Platform")
    }
    top = item("portfolio", "Tidewater 2027", state="active")
    payments = item("program", "Payments modernisation", top, state="active", priority="high")
    platform = item("program", "Platform reliability", top, state="active")
    ledger = item(
        "initiative",
        "Real-time ledger",
        payments,
        state="active",
        priority="critical",
        description="Replace the nightly batch ledger with real-time double-entry posting.",
        start_on=start.isoformat(),
        target_on=(today + timedelta(days=120)).isoformat(),
    )
    checkout = item(
        "initiative",
        "Checkout conversion",
        payments,
        state="proposed",
        start_on=_next_month(today).isoformat(),
        target_on=(today + timedelta(days=180)).isoformat(),
    )
    resilience = item(
        "initiative",
        "API resilience",
        platform,
        state="active",
        start_on=start.isoformat(),
        target_on=(today + timedelta(days=60)).isoformat(),
    )
    item(
        "milestone",
        "Refund rounding shipped",
        ledger,
        state="active",
        target_on=(today + timedelta(days=14)).isoformat(),
    )
    for target, product in (
        (ledger, "Payments"),
        (checkout, "Payments"),
        (resilience, "Platform"),
    ):
        morgan.call(
            "PUT", f"/portfolio/items/{target}/products", {"product_ids": [products[product]]}
        )
    for target, reference in (
        (ledger, "tidewater/payments/ledger"),
        (checkout, "tidewater/payments/checkout"),
        (resilience, "tidewater/platform/api"),
        (resilience, "tidewater/platform/infra"),
    ):
        morgan.call(
            "POST",
            f"/portfolio/items/{target}/links",
            {"reference": reference, "connection_id": gitlab, "effective_from": start.isoformat()},
        )
    morgan.call(
        "POST",
        f"/portfolio/items/{checkout}/dependencies",
        {"depends_on_id": ledger, "kind": "blocks", "reason": "Checkout posts to the new ledger"},
    )
    morgan.call(
        "POST",
        f"/portfolio/items/{ledger}/risks",
        {
            "title": "Settlement bank cut-over slips",
            "owner_user_id": owner,
            "likelihood": "medium",
            "impact": "high",
            "mitigation": "Run both ledgers in parallel for a month before the cut-over.",
            "review_on": (today + timedelta(days=21)).isoformat(),
        },
    )
    morgan.call(
        "POST",
        f"/portfolio/items/{ledger}/assumptions",
        {
            "statement": "The new settlement bank's API is ready by the end of next month.",
            "owner_user_id": owner,
            "check_by": (today + timedelta(days=30)).isoformat(),
        },
    )
    morgan.call(
        "POST",
        f"/portfolio/items/{ledger}/status",
        {"status": "at_risk", "note": "Tests failing on batch settlement; see !89."},
    )
    morgan.call(
        "POST",
        f"/portfolio/items/{resilience}/status",
        {"status": "on_track", "note": "Rate limiting and retries shipped."},
    )

    people = workforce.people
    teams = {}
    for name, lead, members in (
        ("Platform", "Priya Nair", ("Priya Nair", "Omar Haddad", "Sam Patel")),
        ("Payments", "Grace Otieno", ("Grace Otieno", "Li Wei", "Dana Kim", "Tomas Silva")),
        ("Checkout", "Jonas Weber", ("Jonas Weber",)),
    ):
        team = morgan.call(
            "POST", "/portfolio/teams", {"name": name, "lead_person_id": people[lead]}
        )
        teams[name] = team["id"]
        for member in members:
            morgan.call(
                "POST",
                f"/portfolio/teams/{team['id']}/members",
                {"person_id": people[member], "start_on": start.isoformat()},
            )
    month = _month(today)
    for _ in range(3):
        for target, team, percent in (
            (ledger, "Payments", 70),
            (checkout, "Checkout", 80),
            (resilience, "Platform", 60),
        ):
            morgan.call(
                "POST",
                f"/portfolio/items/{target}/allocations",
                {"month": month.isoformat(), "team_id": teams[team], "percent": percent},
            )
        month = _next_month(month)

    fran = acting.as_("fran")
    fran.call(
        "POST",
        f"/portfolio/items/{ledger}/budgets",
        {
            "start_month": _month(start).isoformat(),
            "end_month": _month(today + timedelta(days=120)).isoformat(),
            "hours": str(Decimal(6000)),
            "amount": str(Decimal(620000)),
            "reason": "Approved in the annual plan",
        },
    )
