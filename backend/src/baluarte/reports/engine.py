"""The report engine (roadmap M19.2): groups facts by up to two dimensions, sums measures,
applies the reader's access, and lists the lines behind any figure.

Access:

- People: only readers who may see people group, filter or drill by person. Hours readers with
  ``time:read_people`` see the people they approve (administrators and finance see everyone);
  other people are grouped as Other people and unnamed in drill-downs.
- Money: finance sees every amount, person and line. Below finance, an amount from fewer than
  three people is withheld, and so are enough of its siblings (the groups under the same parent:
  the total, or the first dimension's value) that the withheld ones always cover three people or
  more, so no parent less its shown children reveals one or two people's pay. Drill-downs below
  finance list each line's work and hours, never its person, rate or amount.
"""

import itertools
from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from baluarte.people import PeopleRefused
from baluarte.reports.definitions import Definition
from baluarte.reports.facts import Fact, Value

MIN_PEOPLE = 3
MAX_GROUP_BY = 2
MAX_LINES = 5000
OTHERS: Value = ("others", "Other people")


class ReportRefused(PeopleRefused):
    pass


@dataclass(frozen=True)
class Access:
    # Every amount, person and line (costs:read for cost; everyone's time for hours).
    finance: bool
    # Group, filter and drill by person.
    people: bool
    # The people the reader may name; None: everyone.
    person_scope: frozenset[int] | None = None


@dataclass
class Cell:
    measures: dict[str, Decimal] = field(default_factory=dict)
    people: set[int] = field(default_factory=set)
    line_keys: list[str] = field(default_factory=list)
    withheld: bool = False

    def add(self, fact: Fact) -> None:
        for key, value in fact.measures.items():
            self.measures[key] = self.measures.get(key, Decimal(0)) + value
        self.people.add(fact.person_id)
        self.line_keys.append(fact.line_key)


@dataclass
class Group:
    keys: list[tuple[str, Value]]
    cell: Cell


@dataclass
class Result:
    definition: Definition
    group_by: list[str]
    filters: dict[str, str]
    groups: list[Group]
    total: Cell


def _check(
    definition: Definition, group_by: Sequence[str], filters: dict[str, str], access: Access
) -> None:
    if len(group_by) > MAX_GROUP_BY:
        raise ReportRefused("group_by", f"Group by at most {MAX_GROUP_BY} dimensions", invalid=True)
    if len(set(group_by)) != len(group_by):
        raise ReportRefused("group_by", "Group by each dimension once", invalid=True)
    for key in [*group_by, *filters]:
        dimension = definition.dimension(key)
        if dimension is None:
            raise ReportRefused(
                "dimension", f"{definition.title} has no dimension {key}", invalid=True
            )
        if dimension.personal and not access.people:
            raise ReportRefused(
                "forbidden", f"Reporting {definition.title.lower()} by person is not allowed"
            )


def _value(fact: Fact, key: str, access: Access) -> list[Value]:
    found = fact.values.get(key, [])
    if key == "person" and access.person_scope is not None:
        return [v if fact.person_id in access.person_scope else OTHERS for v in found]
    return found


def _matches(fact: Fact, filters: dict[str, str], access: Access) -> bool:
    return all(
        any(k == want for k, _ in _value(fact, dim, access)) for dim, want in filters.items()
    )


def _withhold(
    definition: Definition, groups: list[Group], total: Cell, group_by: list[str]
) -> None:
    """Withhold money from fewer than three people, then enough siblings under each parent that
    the withheld children cover three people or more."""
    if not any(m.money for m in definition.measures):
        return
    for cell in [total, *(g.cell for g in groups)]:
        cell.withheld = 0 < len(cell.people) < MIN_PEOPLE
    families: list[list[Group]] = [groups]
    if len(group_by) == MAX_GROUP_BY:
        by_first: dict[str, list[Group]] = {}
        for g in groups:
            by_first.setdefault(g.keys[0][1][0], []).append(g)
        families = list(by_first.values())
    for family in families:
        while True:
            hidden: set[int] = set()
            for g in family:
                if g.cell.withheld:
                    hidden |= g.cell.people
            shown = [g for g in family if not g.cell.withheld]
            if not (0 < len(hidden) < MIN_PEOPLE) or not shown:
                break
            smallest = min(
                shown, key=lambda g: (len(g.cell.people), g.cell.measures.get("hours", 0))
            )
            smallest.cell.withheld = True


def run(
    definition: Definition,
    facts: Sequence[Fact],
    group_by: list[str],
    filters: dict[str, str],
    access: Access,
) -> Result:
    _check(definition, group_by, filters, access)
    total = Cell()
    cells: dict[tuple[Value, ...], Cell] = {}
    for fact in facts:
        if not _matches(fact, filters, access):
            continue
        total.add(fact)
        for combo in itertools.product(*(_value(fact, d, access) for d in group_by)):
            cells.setdefault(combo, Cell()).add(fact)
    groups = [
        Group(keys=list(zip(group_by, combo, strict=True)), cell=cell)
        for combo, cell in sorted(cells.items(), key=lambda kv: [v[1].lower() for v in kv[0]])
    ]
    if not access.finance:
        _withhold(definition, groups, total, group_by)
    return Result(definition, group_by, filters, groups, total)


def lines(
    definition: Definition,
    facts: Sequence[Fact],
    filters: dict[str, str],
    access: Access,
    limit: int | None = MAX_LINES,
) -> tuple[list[dict[str, Any]], bool]:
    """The lines behind a figure: every fact matching ``filters`` (a group's keys), with how it
    counted, as far as the reader may see. Also whether the list was cut at ``MAX_LINES``."""
    _check(definition, [], filters, access)
    money = any(m.money for m in definition.measures)
    out: list[dict[str, Any]] = []
    for fact in facts:
        if not _matches(fact, filters, access):
            continue
        if limit is not None and len(out) == limit:
            return out, True
        named = access.people and (
            access.person_scope is None or fact.person_id in access.person_scope
        )
        if money and not access.finance:
            named = False
        detail = {k: v for k, v in fact.detail.items() if k != "money"}
        row: dict[str, Any] = {
            "line_key": fact.line_key if named else None,
            "timesheet_line_id": fact.timesheet_line_id if named else None,
            "work_date": fact.work_date,
            "person_id": fact.person_id if named else None,
            "person": fact.values["person"][0][1] if named else None,
            "hours": fact.hours,
            "detail": detail,
        }
        if money and access.finance:
            row["money"] = fact.detail.get("money")
            row["measures"] = fact.measures
        out.append(row)
    return out, False
