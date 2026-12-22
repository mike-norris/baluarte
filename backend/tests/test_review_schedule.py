"""The fixed review schedule of an own control (M28.2): periods by frequency and fiscal calendar,
starting when a control is first scheduled, never moved by what was reviewed."""

from datetime import date

from baluarte.controls.reviews import (
    Period,
    PeriodState,
    PeriodStatus,
    Standing,
    Terms,
    period_of,
    schedule,
)
from baluarte.db.models import FiscalCalendar
from baluarte.evidence.report import _reviews_text

JULY = [FiscalCalendar(start_month=7, effective_from=date(2020, 7, 1))]


def spans(periods: list[Period]) -> list[tuple[str, str]]:
    return [(p.start.isoformat(), p.end.isoformat()) for p in periods]


def test_periods_are_weeks_months_and_fiscal_quarters_halves_and_years() -> None:
    day = date(2026, 12, 22)  # a Tuesday

    assert spans([period_of("weekly", day, [])]) == [("2026-12-21", "2026-12-27")]
    assert spans([period_of("monthly", day, [])]) == [("2026-12-01", "2026-12-31")]
    assert spans([period_of("quarterly", day, [])]) == [("2026-10-01", "2026-12-31")]
    assert spans([period_of("semiannual", day, [])]) == [("2026-07-01", "2026-12-31")]
    assert spans([period_of("annual", day, [])]) == [("2026-01-01", "2026-12-31")]
    assert spans([period_of("quarterly", day, JULY)]) == [("2026-10-01", "2026-12-31")]
    assert spans([period_of("semiannual", day, JULY)]) == [("2026-07-01", "2026-12-31")]
    assert spans([period_of("semiannual", date(2027, 2, 1), JULY)]) == [
        ("2027-01-01", "2027-06-30")
    ]
    assert spans([period_of("annual", day, JULY)]) == [("2026-07-01", "2027-06-30")]


def test_the_schedule_starts_when_first_scheduled_and_runs_to_the_next_period() -> None:
    terms = [Terms(date(2026, 5, 10), "quarterly")]

    assert spans(schedule(terms, date(2026, 12, 22), [])) == [
        ("2026-05-10", "2026-06-30"),
        ("2026-07-01", "2026-09-30"),
        ("2026-10-01", "2026-12-31"),
        ("2027-01-01", "2027-03-31"),
    ]


def test_a_change_of_frequency_applies_from_the_next_period() -> None:
    terms = [Terms(date(2026, 10, 5), "monthly"), Terms(date(2026, 11, 20), "quarterly")]

    assert spans(schedule(terms, date(2026, 12, 22), [])) == [
        ("2026-10-05", "2026-10-31"),
        ("2026-11-01", "2026-11-30"),
        ("2026-12-01", "2026-12-31"),
        ("2027-01-01", "2027-03-31"),
    ]


def test_time_without_a_schedule_is_skipped_and_an_ended_one_has_no_next_period() -> None:
    terms = [
        Terms(date(2026, 1, 15), None),
        Terms(date(2026, 3, 3), "monthly"),
        Terms(date(2026, 4, 10), None),
        Terms(date(2026, 6, 2), "monthly"),
    ]
    stopped = [Terms(date(2026, 9, 1), "monthly"), Terms(date(2026, 10, 15), None)]

    assert spans(schedule(terms, date(2026, 6, 20), [])) == [
        ("2026-03-03", "2026-03-31"),
        ("2026-04-01", "2026-04-30"),
        ("2026-06-02", "2026-06-30"),
        ("2026-07-01", "2026-07-31"),
    ]
    assert spans(schedule(stopped, date(2026, 12, 22), [])) == [
        ("2026-09-01", "2026-09-30"),
        ("2026-10-01", "2026-10-31"),
    ]
    assert schedule([], date(2026, 12, 22), []) == []


def test_the_auditor_report_counts_reviews_whose_period_ended_in_its_period() -> None:
    def status(start: date, end: date, state: PeriodState) -> PeriodStatus:
        return PeriodStatus(Period(start, end, "monthly"), state, (), ())

    found = Standing(
        unit="monthly",
        accountable_user_id=1,
        periods=[
            status(date(2026, 9, 1), date(2026, 9, 30), "reviewed"),
            status(date(2026, 10, 1), date(2026, 10, 31), "overdue"),
            status(date(2026, 11, 1), date(2026, 11, 30), "reviewed"),
            status(date(2026, 12, 1), date(2026, 12, 31), "due"),
        ],
        reviews=[],
        problem=None,
    )
    today = date(2026, 12, 22)

    assert _reviews_text(found, date(2026, 10, 1), date(2026, 12, 31), today) == "1 of 2, 1 missed"
    assert _reviews_text(found, date(2026, 9, 1), date(2026, 9, 30), today) == "1 of 1"
    assert _reviews_text(found, date(2026, 12, 1), date(2026, 12, 31), today) == "None due"
    unscheduled = Standing(None, None, [], [], None)
    assert _reviews_text(unscheduled, date(2026, 1, 1), today, today) == "Not scheduled"
