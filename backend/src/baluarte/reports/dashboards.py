"""Engineering and security dashboards (roadmap M19.4, docs/REPORTING.md).

Two dashboards over a window of whole weeks (Monday to Sunday, at most a year):

- **Delivery:** the four DORA metrics, each only where its source data exists and otherwise
  unavailable with the reason, beside the review and pipeline pass rates already judged on
  every change.
- **Security and compliance:** findings opened and resolved by severity, unresolved and overdue
  findings, exceptions active and expiring, and rule results from the evaluation history; with
  the rule coverage and evidence gaps of the deployment, which belong to no project.

Each can be grouped by project, team (the projects its members logged time on in the window) or
initiative (through plan links, the most specific link in force on the day), and never by
person: no figure names or ranks an engineer, and groups are listed by name. Every figure keeps
the items behind it (changes, deployments, issues, findings, exceptions), which ``items`` lists.

Projects excluded from monitoring are left out, as everywhere else.
"""

import re
import statistics
from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from itertools import pairwise
from typing import Any, Literal

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from baluarte.changes import assess
from baluarte.changes.settings import load as change_settings
from baluarte.db.models import (
    ChangeRecord,
    Evaluation,
    EvaluationRun,
    Finding,
    GitLabInstance,
    GitLabProject,
    Observation,
    PlanItem,
    PolicyException,
    RegisterIssue,
    TemplateException,
)
from baluarte.evidence import gaps
from baluarte.planning import links, money
from baluarte.policy import coverage as rule_coverage
from baluarte.reports import facts
from baluarte.reports.engine import ReportRefused
from baluarte.scope.exclusions import excluded_projects
from baluarte.workspaces import current_connection_id

Grouping = Literal["project", "team", "initiative"]
GROUPINGS: tuple[str, ...] = ("project", "team", "initiative")
MAX_DAYS = 371
MAX_ITEMS = 500
EXPIRING_DAYS = 14
ALL = ("all", "All")
NONE = "none"
REVERT = re.compile(r'^Revert "(?P<title>.+)"$')
FRAMEWORKS = ("soc2", "iso27001", "nist_800_53_moderate")

Value = tuple[str, str]


def week_of(day: date) -> date:
    return day - timedelta(days=day.weekday())


@dataclass(frozen=True)
class Window:
    since: date  # a Monday
    until: date  # a Sunday
    weeks: tuple[date, ...]

    @property
    def start(self) -> datetime:
        return datetime.combine(self.since, time.min, UTC)

    @property
    def end(self) -> datetime:
        return datetime.combine(self.until + timedelta(days=1), time.min, UTC)

    def week(self, moment: datetime | date) -> date | None:
        day = moment.astimezone(UTC).date() if isinstance(moment, datetime) else moment
        if day < self.since or day > self.until:
            return None
        return week_of(day)


def window(since: date, until: date) -> Window:
    """The whole weeks from the one holding ``since`` to the one holding ``until``."""
    if until < since:
        raise ReportRefused("window", "The window ends before it starts", invalid=True)
    first = week_of(since)
    last = week_of(until) + timedelta(days=6)
    if (last - first).days > MAX_DAYS:
        raise ReportRefused("window", "A dashboard covers at most a year", invalid=True)
    weeks = []
    day = first
    while day <= last:
        weeks.append(day)
        day += timedelta(days=7)
    return Window(first, last, tuple(weeks))


@dataclass
class Bucket:
    counts: Counter[str] = field(default_factory=Counter)
    durations: dict[str, list[float]] = field(default_factory=lambda: defaultdict(list))
    items: dict[str, list[dict[str, Any]]] = field(default_factory=lambda: defaultdict(list))


@dataclass
class Tally:
    """Counts, durations and items per group, for the whole window and per week."""

    labels: dict[str, str] = field(default_factory=dict)
    total: dict[str, Bucket] = field(default_factory=lambda: defaultdict(Bucket))
    weekly: dict[tuple[str, date], Bucket] = field(default_factory=lambda: defaultdict(Bucket))

    def add(
        self,
        groups: Iterable[Value],
        week: date | None,
        metric: str,
        item: dict[str, Any],
        *,
        hours: float | None = None,
        windowed: bool = True,
        count: int = 1,
    ) -> None:
        """Count ``item`` under ``metric`` in each group and the overall total. ``windowed``
        figures add up over the window; snapshot figures (taken at each week's end) only
        exist per week, and the window's figure is the last week's."""
        for key, label in [ALL, *groups]:
            self.labels[key] = label
            targets = [self.weekly[(key, week)]] if week is not None else []
            if windowed and week is not None:
                targets.append(self.total[key])
            for bucket in targets:
                bucket.counts[metric] += count
                if hours is not None:
                    bucket.durations[metric].append(hours)
                if len(bucket.items[metric]) < MAX_ITEMS:
                    bucket.items[metric].append(item)

    def touch(self, groups: Iterable[Value]) -> None:
        for key, label in groups:
            self.labels[key] = label


class Grouper:
    """Which groups a project, or a work item in a project, counts in."""

    def __init__(
        self,
        db: Session,
        group_by: str | None,
        win: Window,
        projects: dict[int, str],
    ) -> None:
        self.db = db
        self.group_by = group_by
        self.projects = projects
        self.items = (
            {i.id: i.name for i in db.scalars(select(PlanItem))} if group_by == "initiative" else {}
        )
        self._placed: dict[tuple[tuple[str, ...], date], Value] = {}
        self.teams: dict[int, set[Value]] = defaultdict(set)
        if group_by == "team":
            months = money.months_between(win.since.replace(day=1), win.until.replace(day=1))
            for fact in facts.hours(db, months).facts:
                if not (win.since <= fact.work_date <= win.until):
                    continue
                for project_key, _ in fact.values.get("project", []):
                    if not project_key.startswith("project:"):
                        continue
                    for team in fact.values.get("team", []):
                        if team[0] != NONE:
                            self.teams[int(project_key.split(":")[1])].add(team)

    def of(self, project_id: int, keys: Sequence[str] = (), day: date | None = None) -> list[Value]:
        if self.group_by is None:
            return []
        if self.group_by == "project":
            return [(f"project:{project_id}", self.projects.get(project_id, str(project_id)))]
        if self.group_by == "team":
            return sorted(self.teams.get(project_id) or {(NONE, "No team")})
        wanted = tuple(keys) or (f"project:{project_id}",)
        on = day or datetime.now(UTC).date()
        if (wanted, on) not in self._placed:
            link = links.placed(self.db, wanted, on)
            self._placed[(wanted, on)] = (
                (f"item:{link.item_id}", self.items.get(link.item_id, str(link.item_id)))
                if link is not None
                else (NONE, "Unassigned")
            )
        return [self._placed[(wanted, on)]]


def _projects(db: Session, instance_id: int | None) -> dict[int, str]:
    if instance_id is None:
        return {}
    excluded = excluded_projects(db, instance_id)
    return {
        pid: path
        for pid, path in db.execute(
            select(GitLabProject.id, GitLabProject.path_with_namespace).where(
                GitLabProject.instance_id == instance_id
            )
        ).all()
        if pid not in excluded
    }


def _percentile(values: Sequence[float], share: float) -> float:
    ordered = sorted(values)
    rank = max(1, -(-len(ordered) * share // 1))  # nearest rank
    return ordered[int(rank) - 1]


def _hours(later: datetime, earlier: datetime) -> float:
    return round((later - earlier).total_seconds() / 3600, 2)


def _time(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


# --- metrics -----------------------------------------------------------------------------------


@dataclass(frozen=True)
class MetricSpec:
    key: str
    label: str
    unit: Literal["count", "per_week", "hours", "percent"]
    formula: str


@dataclass
class Metric:
    key: str
    label: str
    unit: str
    formula: str
    value: float | None
    detail: dict[str, float]
    available: bool
    reason: str | None
    items: tuple[str, ...]  # the drill-down lists behind it


@dataclass
class Group:
    key: str
    label: str
    metrics: list[Metric]
    weeks: list[dict[str, Any]]


@dataclass
class Dashboard:
    name: str
    window: Window
    group_by: str | None
    total: Group
    groups: list[Group]
    notes: list[str]
    extra: dict[str, Any]
    tally: Tally


def _rate(part: int, whole: int) -> float | None:
    return round(100 * part / whole, 1) if whole else None


def _stats(values: Sequence[float]) -> tuple[float | None, dict[str, float]]:
    if not values:
        return None, {}
    return round(statistics.median(values), 2), {
        "median": round(statistics.median(values), 2),
        "p85": round(_percentile(values, 0.85), 2),
        "samples": float(len(values)),
    }


# --- delivery ----------------------------------------------------------------------------------

DELIVERY = (
    MetricSpec(
        "deployment_frequency",
        "Deployment frequency",
        "per_week",
        "Successful deployments to a production environment, divided by the weeks in the window.",
    ),
    MetricSpec(
        "lead_time",
        "Lead time for changes",
        "hours",
        "From a merge request's creation (a direct push's commit time) to the first production "
        "deployment of its commit; the median, with the 85th percentile.",
    ),
    MetricSpec(
        "change_failure_rate",
        "Change failure rate",
        "percent",
        "Production deployments later rolled back (the environment redeployed an earlier commit) "
        'or whose change was reverted (a change titled Revert "<title>"), over all production '
        "deployments.",
    ),
    MetricSpec(
        "time_to_restore",
        "Time to restore service",
        "hours",
        "From an incident's opening to its closing, for incidents closed in the window; the "
        "median, with the 85th percentile.",
    ),
    MetricSpec(
        "review_coverage",
        "Review coverage",
        "percent",
        "Changes approved by someone other than their author, over the changes whose review "
        "could be judged; direct pushes count as unreviewed.",
    ),
    MetricSpec(
        "pipeline_pass_rate",
        "Pipeline pass rate",
        "percent",
        "Changes whose pipeline succeeded, over the changes whose pipeline could be judged; a "
        "change with no pipeline fails.",
    ),
)


def _change_item(record: ChangeRecord, row: Any, path: str) -> dict[str, Any]:
    payload = {
        "kind": record.kind,
        "iid": record.iid,
        "sha": record.sha,
        "provider": row.provider,
        "id": record.deployment_id,
    }
    return {
        "kind": "deployment" if record.kind == "deployment" else "change",
        "id": record.id,
        "project": path,
        "label": f"{path} {assess.label(payload)}"
        + (f" {row.title}" if record.kind != "deployment" and row.title else ""),
        "at": record.changed_at.isoformat(),
    }


def delivery(db: Session, since: date, until: date, group_by: str | None) -> Dashboard:
    win = window(since, until)
    instance_id = current_connection_id(db)
    projects = _projects(db, instance_id)
    grouper = Grouper(db, group_by, win, projects)
    settings = change_settings(db)
    tally = Tally()
    notes: list[str] = []
    payload = Observation.payload
    rows = (
        db.execute(
            select(
                ChangeRecord,
                payload["title"].astext.label("title"),
                payload["provider"].astext.label("provider"),
                payload["created_at"].astext.label("created_at"),
                payload["committed_at"].astext.label("committed_at"),
                payload["environment"].astext.label("environment"),
                payload["pipeline"].label("pipeline"),
            )
            .join(Observation, Observation.id == ChangeRecord.observation_id)
            .where(ChangeRecord.project_id.in_(list(projects)))
            .order_by(ChangeRecord.changed_at, ChangeRecord.id)
        ).all()
        if projects
        else []
    )
    deploys = [r for r in rows if r[0].kind == "deployment"]
    changes = [r for r in rows if r[0].kind != "deployment"]
    by_sha: dict[tuple[int, str], Any] = {}
    for row in changes:
        for sha in row[0].shas or [row[0].sha]:
            by_sha.setdefault((row[0].project_id, sha), row)
    shipped: dict[int, Any] = {}  # deployment id -> change row
    first: dict[int, Any] = {}  # change id -> its first deployment row
    for row in deploys:
        change = by_sha.get((row[0].project_id, row[0].sha))
        if change is not None:
            shipped[row[0].id] = change
            first.setdefault(change[0].id, row)

    # Failures: a rollback (the environment redeploys a commit it ran before) or a revert.
    failed: dict[int, str] = {}
    sequences: dict[tuple[int, str], list[Any]] = defaultdict(list)
    for row in deploys:
        sequences[(row[0].project_id, row.environment or "")].append(row)
    for sequence in sequences.values():
        earlier: set[str] = set()
        for previous, current in pairwise(sequence):
            if current[0].sha != previous[0].sha and current[0].sha in earlier:
                failed.setdefault(
                    previous[0].id,
                    f"rolled back by deployment {current[0].deployment_id} to an earlier commit",
                )
            earlier.add(previous[0].sha)
    titled: dict[tuple[int, str], list[Any]] = defaultdict(list)
    for row in changes:
        if row.title:
            titled[(row[0].project_id, row.title)].append(row)
    for row in changes:
        match = REVERT.match(row.title or "")
        if match is None:
            continue
        candidates = [
            c
            for c in titled.get((row[0].project_id, match["title"]), [])
            if c[0].changed_at <= row[0].changed_at
        ]
        if not candidates:
            continue
        deployed = first.get(candidates[-1][0].id)
        if deployed is not None and deployed[0].changed_at <= row[0].changed_at:
            failed.setdefault(deployed[0].id, f"its change was reverted by {row.title!r}")

    def change_keys(record: ChangeRecord) -> list[str]:
        if record.kind == "merge_request" and record.iid is not None:
            return [
                f"merge_request:{record.project_id}:{record.iid}",
                f"project:{record.project_id}",
            ]
        return [f"project:{record.project_id}"]

    for row in deploys:
        record = row[0]
        week = win.week(record.changed_at)
        if week is None:
            continue
        path = projects.get(record.project_id, "")
        change = shipped.get(record.id)
        groups = grouper.of(
            record.project_id,
            change_keys(change[0]) if change is not None else (),
            record.changed_at.date(),
        )
        item = _change_item(record, row, path)
        tally.add(groups, week, "deployments", item)
        if record.id in failed:
            tally.add(groups, week, "failed_deployments", {**item, "note": failed[record.id]})
        if change is not None and first.get(change[0].id) is row:
            started = _time(change.created_at) or _time(change.committed_at)
            if started is not None:
                lead = _hours(record.changed_at, started)
                tally.add(
                    groups,
                    week,
                    "lead_time",
                    {**_change_item(change[0], change, path), "note": f"{lead} hours"},
                    hours=lead,
                )
    for row in changes:
        record = row[0]
        week = win.week(record.changed_at)
        if week is None:
            continue
        path = projects.get(record.project_id, "")
        groups = grouper.of(record.project_id, change_keys(record), record.changed_at.date())
        item = _change_item(record, row, path)
        review = record.review_outcome or "unknown"
        tally.add(groups, week, f"review_{review}", item)
        verdict, reason = assess.pipeline(
            {
                "kind": record.kind,
                "iid": record.iid,
                "sha": record.sha,
                "provider": row.provider,
                "pipeline": row.pipeline,
            }
        )
        tally.add(groups, week, f"pipeline_{verdict}", {**item, "note": reason})

    # Incidents: issues of type incident, or with a configured incident label.
    incident_filter = [func.lower(RegisterIssue.issue_type) == "incident"]
    if settings.incident_labels:
        incident_filter.append(RegisterIssue.labels.overlap(list(settings.incident_labels)))
    incidents = (
        db.scalars(
            select(RegisterIssue).where(
                RegisterIssue.project_id.in_(list(projects)), or_(*incident_filter)
            )
        ).all()
        if projects
        else []
    )
    for issue in incidents:
        path = projects.get(issue.project_id, "")
        keys = [f"issue:{issue.project_id}:{issue.issue_iid}", f"project:{issue.project_id}"]
        item = {
            "kind": "incident",
            "id": issue.issue_iid,
            "project": path,
            "label": f"{path}#{issue.issue_iid} {issue.title or ''}".strip(),
            "url": issue.web_url,
        }
        if issue.opened_at is not None and (week := win.week(issue.opened_at)) is not None:
            groups = grouper.of(issue.project_id, keys, issue.opened_at.date())
            tally.add(groups, week, "incidents_opened", {**item, "at": issue.opened_at.isoformat()})
        if (
            issue.closed_at is not None
            and issue.opened_at is not None
            and (week := win.week(issue.closed_at)) is not None
        ):
            restore = _hours(issue.closed_at, issue.opened_at)
            groups = grouper.of(issue.project_id, keys, issue.closed_at.date())
            tally.add(
                groups,
                week,
                "incidents_restored",
                {**item, "at": issue.closed_at.isoformat(), "note": f"{restore} hours"},
                hours=restore,
            )

    environments = ", ".join(settings.production_environments)
    unavailable = {
        "deployments": None
        if deploys
        else "No successful production deployments are recorded for the monitored projects "
        f"(production environments: {environments}).",
        "incidents": None
        if incidents
        else "The issue register holds no incidents for the monitored projects: an incident is "
        "an issue of type incident"
        + (
            f", or labelled {', '.join(settings.incident_labels)}"
            if settings.incident_labels
            else ", or one with an incident label set in the change evidence settings"
        )
        + ", in a workspace with an issue register.",
        "changes": None if changes else "No changes are recorded for the monitored projects.",
    }
    if deploys and not shipped:
        notes.append(
            "No recorded deployment deployed the commit of a recorded change, so lead time is "
            "unavailable; a deployment of a tag or of commits older than the change history "
            "is not matched."
        )
    notes.append(
        "Incidents are not linked to deployments, so the change failure rate counts rollbacks "
        "and reverts only."
    )

    def measure(bucket: Bucket, weeks: int) -> list[Metric]:
        c, d = bucket.counts, bucket.durations
        deployed = c["deployments"]
        lead, lead_detail = _stats(d["lead_time"])
        restore, restore_detail = _stats(d["incidents_restored"])
        reviewed = c["review_pass"] + c["review_fail"]
        piped = c["pipeline_pass"] + c["pipeline_fail"]
        no_lead = unavailable["deployments"] or (
            None if shipped else "No deployment deployed a recorded change's commit."
        )
        values: dict[str, tuple[float | None, dict[str, float], str | None, tuple[str, ...]]] = {
            "deployment_frequency": (
                round(deployed / weeks, 2) if weeks else None,
                {"deployments": float(deployed), "weeks": float(weeks)},
                unavailable["deployments"],
                ("deployments",),
            ),
            "lead_time": (lead, lead_detail, no_lead, ("lead_time",)),
            "change_failure_rate": (
                _rate(c["failed_deployments"], deployed),
                {"failed": float(c["failed_deployments"]), "deployments": float(deployed)},
                unavailable["deployments"],
                ("failed_deployments", "deployments"),
            ),
            "time_to_restore": (
                restore,
                {**restore_detail, "opened": float(c["incidents_opened"])},
                unavailable["incidents"],
                ("incidents_restored", "incidents_opened"),
            ),
            "review_coverage": (
                _rate(c["review_pass"], reviewed),
                {
                    "passed": float(c["review_pass"]),
                    "failed": float(c["review_fail"]),
                    "unknown": float(c["review_unknown"]),
                },
                unavailable["changes"],
                ("review_pass", "review_fail", "review_unknown"),
            ),
            "pipeline_pass_rate": (
                _rate(c["pipeline_pass"], piped),
                {
                    "passed": float(c["pipeline_pass"]),
                    "failed": float(c["pipeline_fail"]),
                    "unknown": float(c["pipeline_unknown"]),
                },
                unavailable["changes"],
                ("pipeline_pass", "pipeline_fail", "pipeline_unknown"),
            ),
        }
        out = []
        for spec in DELIVERY:
            value, detail, reason, items = values[spec.key]
            out.append(
                Metric(
                    spec.key,
                    spec.label,
                    spec.unit,
                    spec.formula,
                    value if reason is None else None,
                    detail,
                    reason is None,
                    reason,
                    items,
                )
            )
        return out

    return _assemble("delivery", win, group_by, tally, measure, notes, {})


# --- security and compliance -------------------------------------------------------------------

SECURITY = (
    MetricSpec("findings_opened", "Findings opened", "count", "Findings first seen in the window."),
    MetricSpec(
        "findings_resolved", "Findings resolved", "count", "Findings resolved in the window."
    ),
    MetricSpec(
        "findings_unresolved",
        "Unresolved findings",
        "count",
        "Findings opened and not yet resolved at the end of the week; one under an exception "
        "counts until it passes.",
    ),
    MetricSpec(
        "findings_overdue",
        "Overdue findings",
        "count",
        "Unresolved findings past their due date at the end of the week, without an exception.",
    ),
    MetricSpec(
        "exceptions_active",
        "Exceptions active",
        "count",
        "Approved policy and template exceptions in force at the end of the week.",
    ),
    MetricSpec(
        "exceptions_expiring",
        "Exceptions expiring",
        "count",
        f"Active exceptions that expire within {EXPIRING_DAYS} days of the end of the week.",
    ),
    MetricSpec(
        "rule_pass_rate",
        "Rule pass rate",
        "percent",
        "Rules that passed, over the rules judged pass or fail, in the latest evaluation run "
        "finished by the end of the week.",
    ),
)


def security(db: Session, since: date, until: date, group_by: str | None) -> Dashboard:
    win = window(since, until)
    instance_id = current_connection_id(db)
    projects = _projects(db, instance_id)
    grouper = Grouper(db, group_by, win, projects)
    tally = Tally()
    ids = list(projects)
    ends = {
        week: min(datetime.combine(week + timedelta(days=7), time.min, UTC), datetime.now(UTC))
        for week in win.weeks
    }

    found = (
        db.scalars(
            select(Finding).where(
                Finding.project_id.in_(ids),
                Finding.opened_at < win.end,
                or_(Finding.resolved_at.is_(None), Finding.resolved_at >= win.start),
            )
        ).all()
        if ids
        else []
    )
    for finding in found:
        path = projects.get(finding.project_id, "")
        groups = grouper.of(finding.project_id)
        item = {
            "kind": "finding",
            "id": finding.id,
            "project": path,
            "label": f"{path}: {finding.policy_name} / {finding.rule_id}",
            "severity": finding.severity,
        }
        if (week := win.week(finding.opened_at)) is not None:
            tally.add(groups, week, "findings_opened", item)
            tally.add(groups, week, f"findings_opened:{finding.severity}", item)
        if finding.resolved_at is not None and (week := win.week(finding.resolved_at)) is not None:
            tally.add(groups, week, "findings_resolved", item)
            tally.add(groups, week, f"findings_resolved:{finding.severity}", item)
        for week, end in ends.items():
            if week > end.date():
                continue
            if finding.opened_at < end and (
                finding.resolved_at is None or finding.resolved_at >= end
            ):
                tally.add(groups, week, "findings_unresolved", item, windowed=False)
                tally.add(
                    groups, week, f"findings_unresolved:{finding.severity}", item, windowed=False
                )
                if (
                    finding.due_on is not None
                    and finding.due_on < end.date()
                    and finding.exception_id is None
                ):
                    tally.add(
                        groups,
                        week,
                        "findings_overdue",
                        {**item, "note": f"due {finding.due_on}"},
                        windowed=False,
                    )

    excepted: list[tuple[str, PolicyException | TemplateException]] = []
    if ids:
        excepted.extend(
            ("policy", row)
            for row in db.scalars(
                select(PolicyException).where(
                    PolicyException.project_id.in_(ids),
                    PolicyException.decided_at.is_not(None),
                    PolicyException.state != "rejected",
                    PolicyException.decided_at < win.end,
                    PolicyException.expires_at >= win.start,
                )
            )
        )
        excepted.extend(
            ("template", row)
            for row in db.scalars(
                select(TemplateException).where(
                    TemplateException.project_id.in_(ids),
                    TemplateException.decided_at.is_not(None),
                    TemplateException.state != "rejected",
                    TemplateException.decided_at < win.end,
                    TemplateException.expires_at >= win.start,
                )
            )
        )
    for what, row in excepted:
        path = projects.get(row.project_id, "")
        subject = (
            f"{row.policy_name} / {row.rule_id}"
            if isinstance(row, PolicyException)
            else row.setting
        )
        item = {
            "kind": f"{what}_exception",
            "id": row.id,
            "project": path,
            "label": f"{path}: {subject}",
            "note": f"expires {row.expires_at:%Y-%m-%d}",
        }
        groups = grouper.of(row.project_id)
        for week, end in ends.items():
            assert row.decided_at is not None  # noqa: S101 - filtered above
            active = (
                row.decided_at <= end
                and end < row.expires_at
                and (row.ended_at is None or row.ended_at > end)
            )
            if not active:
                continue
            tally.add(groups, week, "exceptions_active", item, windowed=False)
            if row.expires_at <= end + timedelta(days=EXPIRING_DAYS):
                tally.add(groups, week, "exceptions_expiring", item, windowed=False)

    runs: dict[int, EvaluationRun] = {}
    for week, end in ends.items():
        run = (
            db.scalars(
                select(EvaluationRun)
                .where(
                    EvaluationRun.instance_id == instance_id,
                    EvaluationRun.status.in_(("succeeded", "partial")),
                    EvaluationRun.finished_at <= end,
                )
                .order_by(EvaluationRun.finished_at.desc())
                .limit(1)
            ).first()
            if instance_id is not None and ids
            else None
        )
        if run is None:
            continue
        runs[run.id] = run
        counted = db.execute(
            select(Evaluation.project_id, Evaluation.outcome, func.count())
            .where(Evaluation.evaluation_run_id == run.id, Evaluation.project_id.in_(ids))
            .group_by(Evaluation.project_id, Evaluation.outcome)
        ).all()
        per_project: dict[int, Counter[str]] = defaultdict(Counter)
        for project_id, outcome, number in counted:
            per_project[project_id][outcome] += number
        for project_id, outcomes in per_project.items():
            path = projects.get(project_id, "")
            note = ", ".join(f"{n} {o}" for o, n in sorted(outcomes.items()))
            item = {
                "kind": "evaluation_run",
                "id": run.id,
                "project": path,
                "label": f"{path}: {note}",
                "at": (run.finished_at or end).isoformat(),
            }
            groups = grouper.of(project_id)
            for outcome, number in outcomes.items():
                tally.add(groups, week, f"rules_{outcome}", item, windowed=False, count=number)

    extra: dict[str, Any] = {"evidence_gaps": [], "rule_coverage": None}
    instance = db.get(GitLabInstance, instance_id) if instance_id is not None else None
    covered = rule_coverage.coverage(db, instance)
    extra["rule_coverage"] = {
        "rule_types": len(covered.rule_types),
        "in_force": sum(1 for r in covered.rule_types if r.in_force),
        "controls_without_evidence": len(covered.controls),
    }
    last = min(win.until, datetime.now(UTC).date())
    for framework in FRAMEWORKS:
        report = gaps.report(db, framework, None, win.since, max(last, win.since))
        extra["evidence_gaps"].append(
            {
                "framework": framework,
                "version": report.version,
                "controls": len(report.controls),
                "gaps": gaps.summary(report.controls),
            }
        )

    def measure(bucket: Bucket, weeks: int) -> list[Metric]:
        c = bucket.counts
        judged = c["rules_pass"] + c["rules_fail"]
        no_runs = None if runs else "No evaluation run finished in the window."
        severities = ("critical", "high", "medium", "low")
        values: dict[str, tuple[float | None, dict[str, float], str | None, tuple[str, ...]]] = {
            "findings_opened": (
                float(c["findings_opened"]),
                {s: float(c[f"findings_opened:{s}"]) for s in severities},
                None,
                ("findings_opened",),
            ),
            "findings_resolved": (
                float(c["findings_resolved"]),
                {s: float(c[f"findings_resolved:{s}"]) for s in severities},
                None,
                ("findings_resolved",),
            ),
            "findings_unresolved": (
                float(c["findings_unresolved"]),
                {s: float(c[f"findings_unresolved:{s}"]) for s in severities},
                None,
                ("findings_unresolved",),
            ),
            "findings_overdue": (float(c["findings_overdue"]), {}, None, ("findings_overdue",)),
            "exceptions_active": (float(c["exceptions_active"]), {}, None, ("exceptions_active",)),
            "exceptions_expiring": (
                float(c["exceptions_expiring"]),
                {},
                None,
                ("exceptions_expiring",),
            ),
            "rule_pass_rate": (
                _rate(c["rules_pass"], judged),
                {
                    "passed": float(c["rules_pass"]),
                    "failed": float(c["rules_fail"]),
                    "unknown": float(c["rules_unknown"]),
                },
                no_runs,
                ("rules_fail", "rules_unknown", "rules_pass"),
            ),
        }
        out = []
        for spec in SECURITY:
            value, detail, reason, items = values[spec.key]
            out.append(
                Metric(
                    spec.key,
                    spec.label,
                    spec.unit,
                    spec.formula,
                    value if reason is None else None,
                    detail,
                    reason is None,
                    reason,
                    items,
                )
            )
        return out

    notes = [
        "Unresolved, overdue, exception and rule figures are taken at the end of each week; the "
        "window's figure is the last week's.",
        "Rule coverage and evidence gaps belong to the deployment, not to a project, so they are "
        "shown once and not grouped.",
    ]
    return _assemble("security", win, group_by, tally, measure, notes, extra, snapshot=True)


# --- assembly ----------------------------------------------------------------------------------


def _assemble(
    name: str,
    win: Window,
    group_by: str | None,
    tally: Tally,
    measure: Any,
    notes: list[str],
    extra: dict[str, Any],
    *,
    snapshot: bool = False,
) -> Dashboard:
    weeks = len(win.weeks)
    today = week_of(datetime.now(UTC).date())
    # Weeks that have not started yet are left out; one under way counts so far.

    def group(key: str, label: str) -> Group:
        series = []
        for week in win.weeks:
            if week > today:
                break
            figures = measure(tally.weekly.get((key, week), Bucket()), 1)
            series.append({"week": week.isoformat(), **{m.key: m.value for m in figures}})
        if snapshot:
            # The window's figure: the windowed counts, and the latest week's snapshots.
            latest = _latest(win)
            merged = Bucket()
            merged.counts.update(tally.total[key].counts)
            if latest is not None:
                for metric, n in tally.weekly[(key, latest)].counts.items():
                    if metric not in tally.total[key].counts:
                        merged.counts[metric] = n
            metrics = measure(merged, weeks)
        else:
            metrics = measure(tally.total.get(key, Bucket()), weeks)
        return Group(key, label, metrics, series)

    keys = sorted(
        (k for k in tally.labels if k != ALL[0]), key=lambda k: (k == NONE, tally.labels[k].lower())
    )
    return Dashboard(
        name=name,
        window=win,
        group_by=group_by,
        total=group(*ALL),
        groups=[group(k, tally.labels[k]) for k in keys] if group_by else [],
        notes=notes,
        extra=extra,
        tally=tally,
    )


def _latest(win: Window) -> date | None:
    """The window's last week that has started, whose end-of-week snapshot stands for the
    window."""
    today = week_of(datetime.now(UTC).date())
    return next((w for w in reversed(win.weeks) if w <= today), None)


def items(dashboard: Dashboard, group: str, metric: str, week: date | None) -> list[dict[str, Any]]:
    """The items behind one figure: of a group (``all`` for the total), for the window or one
    week. A snapshot figure of the window is its last week's."""
    spec = next((m for m in dashboard.total.metrics if m.key == metric), None)
    if spec is None:
        raise ReportRefused("metric", f"{metric} is not a figure of this dashboard", invalid=True)
    tally = dashboard.tally
    if group != ALL[0] and group not in tally.labels:
        raise ReportRefused("group", f"{group} is not a group of this dashboard", invalid=True)
    total = tally.total.get(group, Bucket())
    latest = _latest(dashboard.window)
    out: list[dict[str, Any]] = []
    seen: set[tuple[str, Any, str, str]] = set()
    for name in spec.items:
        if week is not None:
            bucket = tally.weekly.get((group, week_of(week)), Bucket())
        elif name in total.items or latest is None:
            bucket = total
        else:
            bucket = tally.weekly.get((group, latest), Bucket())
        for item in bucket.items.get(name, []):
            key = (item["kind"], item["id"], item.get("project", ""), name)
            if key in seen:
                continue
            seen.add(key)
            out.append({**item, "figure": name})
            if len(out) == MAX_ITEMS:
                return out
    return out
