"""Report definitions (roadmap M19.2): what each report sums, how, from what, and its limits.

The API returns a report's definition with every result, so a figure is never shown without its
formula, sources and limitations.
"""

from dataclasses import dataclass
from typing import Literal

Unit = Literal["hours", "money", "count"]


@dataclass(frozen=True)
class Dimension:
    key: str
    label: str
    description: str
    # Only readers who may see people (finance for money; time:read_people for time).
    personal: bool = False
    # A line can fall in several groups (a person in two teams): groups may add up to more
    # than the total.
    overlapping: bool = False


@dataclass(frozen=True)
class Measure:
    key: str
    label: str
    unit: Unit
    formula: str
    # Money: withheld below finance when too few people are behind it.
    money: bool = False


@dataclass(frozen=True)
class Preset:
    """A named grouping of a report, offered as a starting point."""

    key: str
    title: str
    group_by: tuple[str, ...]


@dataclass(frozen=True)
class Definition:
    key: str
    title: str
    description: str
    dimensions: tuple[Dimension, ...]
    measures: tuple[Measure, ...]
    sources: tuple[str, ...]
    limitations: tuple[str, ...]
    presets: tuple[Preset, ...] = ()

    def dimension(self, key: str) -> Dimension | None:
        return next((d for d in self.dimensions if d.key == key), None)


PERSON = Dimension("person", "Person", "The person whose timesheet holds the line.", personal=True)
TEAM = Dimension(
    "team",
    "Team",
    "The teams the person was a member of on the work date (M18.4); No team otherwise.",
    overlapping=True,
)
DEPARTMENT = Dimension(
    "department", "Department", "The person's department on the work date (M19.1)."
)
COST_CENTER = Dimension(
    "cost_center", "Cost center", "The person's cost center on the work date (M19.1)."
)
PROJECT = Dimension(
    "project", "Project", "The project of the time's issue, or No project for other work."
)
EPIC = Dimension("epic", "Epic", "The epic of the time's issue, if any.")
CATEGORY = Dimension(
    "category", "Work category", "The work category of time outside issues, such as meetings."
)
INITIATIVE = Dimension(
    "initiative",
    "Initiative",
    "The initiative the work is linked to on the work date, most specific link first (M18.2).",
)
PROGRAM = Dimension("program", "Program", "The program holding that initiative.")
PORTFOLIO = Dimension("portfolio", "Portfolio", "The portfolio holding that program.")
MONTH = Dimension("month", "Month", "The calendar month of the work date.")
FISCAL_QUARTER = Dimension(
    "fiscal_quarter", "Fiscal quarter", "The fiscal quarter of the work date's month (M19.1)."
)
FISCAL_YEAR = Dimension(
    "fiscal_year", "Fiscal year", "The fiscal year of the work date's month (M19.1)."
)
APPROVAL = Dimension(
    "approval", "Approval state", "Approved, or submitted and waiting for a decision."
)
CLASSIFICATION = Dimension(
    "classification",
    "Classification",
    "CapEx, OpEx or a split as classified on the work date (M17.2); Pending while the "
    "classification waits for approval; Unpriced without a rate or exchange rate.",
)
WORKER = Dimension(
    "worker",
    "Employee or contractor",
    "The kind of the person's rate on the work date; No rate without one.",
)

COMMON = (
    PERSON,
    TEAM,
    DEPARTMENT,
    COST_CENTER,
    PROJECT,
    EPIC,
    CATEGORY,
    INITIATIVE,
    PROGRAM,
    PORTFOLIO,
    MONTH,
    FISCAL_QUARTER,
    FISCAL_YEAR,
)

HOURS = Definition(
    key="hours",
    title="Hours",
    description="Time in submitted and approved timesheets, by any dimension.",
    dimensions=(*COMMON, APPROVAL),
    measures=(
        Measure(
            "hours",
            "Hours",
            "hours",
            "Sum over lines of rounded minutes / 60, each line kept to 4 decimal places.",
        ),
        Measure("lines", "Lines", "count", "Number of timesheet lines."),
        Measure("people", "People", "count", "Number of distinct people with a line."),
    ),
    sources=(
        "Timesheet lines of the current version of each period, approved or submitted (M16.4).",
        "People's teams, departments and cost centers on each work date (M18.4, M19.1).",
        "Links from work to initiatives in force on each work date (M18.2).",
    ),
    limitations=(
        "Time not yet submitted is not included; the Timesheets page lists missing time.",
        "Leave is included as hours, under its category.",
        "A person in two teams counts in both: team groups may add up to more than the total.",
    ),
)

COST = Definition(
    key="cost",
    title="Labor cost",
    description="Approved time priced and classified (M17), by any dimension.",
    dimensions=(*COMMON, CLASSIFICATION, WORKER),
    measures=(
        Measure(
            "hours",
            "Hours",
            "hours",
            "Sum over lines of rounded minutes / 60, priced or not.",
        ),
        Measure(
            "unpriced_hours",
            "Unpriced hours",
            "hours",
            "Hours of lines with no rate, reporting currency or exchange rate on the work date.",
        ),
        Measure(
            "actual",
            "Actual",
            "money",
            "Sum of line amounts whose classification is approved. A line's amount is hours x "
            "hourly amount x loaded factor x exchange rate, rounded half-even once.",
            money=True,
        ),
        Measure(
            "provisional",
            "Provisional",
            "money",
            "Sum of line amounts whose classification is pending.",
            money=True,
        ),
        Measure(
            "capex",
            "CapEx",
            "money",
            "Sum of actual line amounts x CapEx percentage, each rounded once.",
            money=True,
        ),
        Measure("opex", "OpEx", "money", "Actual less CapEx, line by line.", money=True),
        Measure("lines", "Lines", "count", "Number of cost lines."),
        Measure("people", "People", "count", "Number of distinct people with a line."),
    ),
    sources=(
        "Closed months: the lines frozen when the month closed (M17.4).",
        "Open months: approved time priced today at the rates, exchange rates and "
        "classifications in force on each work date (M17.3).",
        "People's teams, departments and cost centers, and links to initiatives, on each work "
        "date (M18.4, M19.1, M18.2).",
    ),
    limitations=(
        "Only approved time is priced; time waiting for approval is listed as outstanding.",
        "Open months are provisional and can change until they close.",
        "Adjustments posted when a later month closes are not spread back over earlier months.",
        "Below finance, money from fewer than three people is withheld, and so are enough "
        "other groups that the withheld ones always cover three people or more. Comparing "
        "reports grouped differently can still narrow a withheld figure.",
        "A person in two teams counts in both: team groups may add up to more than the total.",
    ),
    presets=(
        Preset("labor_by_department", "Labor cost by department", ("department", "worker")),
        Preset("labor_by_cost_center", "Labor cost by cost center", ("cost_center", "worker")),
        Preset(
            "labor_by_team", "Labor cost by team and classification", ("team", "classification")
        ),
        Preset("reconciliation", "Reconciliation by fiscal quarter", ("fiscal_quarter", "project")),
    ),
)

ENTRY = Dimension(
    "entry",
    "Entry",
    "Cost lines of the period, or adjustments to earlier, closed months posted by the period's "
    "close.",
)

CAPITALIZATION = Definition(
    key="capitalization",
    title="Capitalization schedule",
    description="CapEx and OpEx per period, with adjustments to closed months where posted.",
    dimensions=(*COMMON, ENTRY),
    measures=(
        Measure("hours", "Hours", "hours", "Sum of line hours, plus adjustments' hour changes."),
        Measure(
            "capex",
            "CapEx",
            "money",
            "Sum of actual line amounts x CapEx percentage, each rounded once, plus adjustments' "
            "CapEx changes.",
            money=True,
        ),
        Measure(
            "opex",
            "OpEx",
            "money",
            "Actual less CapEx, line by line, plus adjustments' OpEx changes.",
            money=True,
        ),
        Measure(
            "provisional",
            "Provisional",
            "money",
            "Sum of amounts whose classification is pending, plus adjustments' changes to them.",
            money=True,
        ),
        Measure("lines", "Entries", "count", "Number of cost lines and adjustments."),
        Measure("people", "People", "count", "Number of distinct people with an entry."),
    ),
    sources=(
        *COST.sources,
        "Adjustments posted by each closed month's close, for earlier months (M17.4).",
    ),
    limitations=(
        "Adjustments count in the period whose close posted them, not the month they adjust; "
        "the lines list each one's adjusted month.",
        *COST.limitations[1:],
    ),
    presets=(
        Preset("by_project", "By project and month", ("project", "month")),
        Preset(
            "by_initiative", "By initiative and fiscal quarter", ("initiative", "fiscal_quarter")
        ),
        Preset("by_epic", "By epic and fiscal year", ("epic", "fiscal_year")),
    ),
)

DEFINITIONS = {d.key: d for d in (HOURS, COST, CAPITALIZATION)}
