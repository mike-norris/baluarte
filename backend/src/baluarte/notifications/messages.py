"""The text of each notification: plain text, and a simple HTML part for email.

Messages carry no personal data: no names or email addresses of people, only counts, project
paths, rule IDs and links. Links are built from Baluarte's address (``public_url``); without one
a message says where to look instead of linking.
"""

import html
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime

from baluarte.notifications.channels import Message
from baluarte.settings import ConfigurationError

PREFIX = "[Baluarte]"
SETTINGS_PATH = "/settings"

# Review queue kinds, as people read them.
KIND_TEXT: dict[str, tuple[str, str]] = {
    "baseline_change": ("baseline change", "baseline changes"),
    "taxonomy": ("label taxonomy", "label taxonomies"),
    "label_plan": ("label plan", "label plans"),
    "issue_plan": ("issue plan", "issue plans"),
    "remediation_plan": ("remediation plan", "remediation plans"),
    "exception": ("rule exception", "rule exceptions"),
    "scope_exclusion": ("monitoring exclusion", "monitoring exclusions"),
    "mapping_change": ("control mapping change", "control mapping changes"),
    "control_exception": ("compliance exception", "compliance exceptions"),
}
# Where each kind that expires is listed.
EXPIRING_PATH: dict[str, str] = {
    "exception": "/exceptions",
    "control_exception": "/own-security",
    "label_plan": "/labels/plans",
    "issue_plan": "/time/issue-plans",
    "remediation_plan": "/fixes",
}


def public_url() -> str | None:
    """Baluarte's address from the configuration in force, without a trailing slash."""
    from baluarte.configuration.effective import effective_auth_settings

    try:
        settings = effective_auth_settings()
    except ConfigurationError:
        return None
    if settings is None or not settings.public_url:
        return None
    return settings.public_url.rstrip("/")


def link(base: str | None, path: str) -> str | None:
    return f"{base}{path}" if base else None


@dataclass(frozen=True)
class Line:
    text: str
    url: str | None = None


@dataclass(frozen=True)
class Section:
    heading: str | None
    lines: Sequence[Line]


def render(subject: str, intro: str, sections: Sequence[Section], base: str | None) -> Message:
    footer = "Sent by Baluarte. Change what is sent under Settings → Notifications" + (
        f": {base}{SETTINGS_PATH}" if base else "."
    )
    if base is None:
        footer += " Links are left out because Baluarte's address is not configured."
    text = [intro, ""]
    parts = [f"<p>{html.escape(intro)}</p>"]
    for section in sections:
        if section.heading:
            text.append(section.heading)
            parts.append(f"<p><strong>{html.escape(section.heading)}</strong></p>")
        items = []
        for line in section.lines:
            text.append(f"- {line.text}" + (f": {line.url}" if line.url else ""))
            escaped = html.escape(line.text)
            items.append(
                f'<li><a href="{html.escape(line.url, quote=True)}">{escaped}</a></li>'
                if line.url
                else f"<li>{escaped}</li>"
            )
        parts.append("<ul>" + "".join(items) + "</ul>")
        text.append("")
    text.append(footer)
    parts.append(f'<p style="color:#555">{html.escape(footer)}</p>')
    body_html = (
        '<!doctype html><html><body style="font-family:sans-serif">'
        + "".join(parts)
        + "</body></html>"
    )
    return Message(
        subject=f"{PREFIX} {subject}", text="\n".join(text).strip() + "\n", html=body_html
    )


def _plural(count: int, one: str, many: str | None = None) -> str:
    return f"{count} {one if count == 1 else (many or one + 's')}"


def _kind(count: int, kind: str) -> str:
    one, many = KIND_TEXT.get(kind, (kind, kind))
    return _plural(count, one, many)


# Events ----------------------------------------------------------------------------------------


@dataclass(frozen=True)
class FindingLine:
    id: int
    severity: str
    project_path: str
    policy_name: str
    rule_id: str


def new_findings(
    base: str | None,
    run_id: int,
    min_severity: str,
    total: int,
    listed: Sequence[FindingLine],
) -> Message:
    above = "" if min_severity == "low" else f" at {min_severity} severity or above"
    lines = [
        Line(
            f"{item.severity}: {item.project_path}: {item.policy_name} {item.rule_id}",
            link(base, f"/findings/{item.id}"),
        )
        for item in listed
    ]
    if total > len(listed):
        lines.append(Line(f"and {total - len(listed)} more", link(base, "/findings")))
    return render(
        f"{_plural(total, 'new finding')}{above}",
        f"Evaluation run {run_id} opened {_plural(total, 'finding')}{above}.",
        [Section(None, lines)],
        base,
    )


@dataclass(frozen=True)
class OverdueLine:
    id: int
    severity: str
    project_path: str
    policy_name: str
    rule_id: str
    due_on: date


def findings_overdue(
    base: str | None, day: date, total: int, listed: Sequence[OverdueLine], own: bool = False
) -> Message:
    """Findings whose deadline passed since the last notice; ``own`` for the owner's copy."""
    lines = [
        Line(
            f"{item.severity}: {item.project_path}: {item.policy_name} {item.rule_id} "
            f"(due {item.due_on.isoformat()})",
            link(base, f"/findings/{item.id}"),
        )
        for item in listed
    ]
    where = "/findings?overdue=true" + ("&owner=me" if own else "")
    if total > len(listed):
        lines.append(Line(f"and {total - len(listed)} more", link(base, where)))
    whose = "of yours " if own else ""
    return render(
        f"{_plural(total, 'finding')} {whose}overdue",
        f"On {day.isoformat()}, {_plural(total, 'open finding')} {whose}passed "
        f"{'its' if total == 1 else 'their'} deadline.",
        [Section(None, lines)],
        base,
    )


@dataclass(frozen=True)
class ExpiringLine:
    kind: str  # "policy" or "template"
    id: int
    project_path: str
    what: str  # the policy and rule, or the template setting
    expires_at: datetime
    path: str  # where it is shown


def exceptions_expiring(
    base: str | None,
    day: date,
    days: int,
    total: int,
    listed: Sequence[ExpiringLine],
    own: bool = False,
) -> Message:
    """Approved exceptions ending within ``days``; ``own`` for a requester's or approver's copy."""
    lines = [
        Line(
            f"{item.kind} exception {item.id}: {item.project_path}: {item.what} "
            f"(ends {item.expires_at.astimezone(UTC).date().isoformat()})",
            link(base, item.path),
        )
        for item in listed
    ]
    if total > len(listed):
        lines.append(Line(f"and {total - len(listed)} more", link(base, "/exceptions")))
    whose = "you requested or approved " if own else ""
    return render(
        f"{_plural(total, 'exception')} {'of yours ' if own else ''}ending soon",
        f"On {day.isoformat()}, {_plural(total, 'approved exception')} {whose}"
        f"{'ends' if total == 1 else 'end'} within {_plural(days, 'day')}. To keep one, ask for "
        "it to be reassessed: a new request that someone else must approve. Nothing is "
        "extended on its own.",
        [Section(None, lines)],
        base,
    )


@dataclass(frozen=True)
class MissingLine:
    period_start: date
    period_end: date
    count: int


def timesheets_missing(base: str | None, day: date, listed: Sequence[MissingLine]) -> Message:
    """Timesheets not submitted after their period ended, counted by period, without names."""
    total = sum(item.count for item in listed)
    lines = [
        Line(
            f"{item.period_start.isoformat()} to {item.period_end.isoformat()}: "
            f"{_plural(item.count, 'timesheet')} missing",
            link(base, "/timesheets"),
        )
        for item in listed
    ]
    return render(
        f"{_plural(total, 'timesheet')} not submitted",
        f"On {day.isoformat()}, {_plural(total, 'timesheet')} "
        f"{'was' if total == 1 else 'were'} not submitted after the period ended.",
        [Section(None, lines)],
        base,
    )


def timesheet_missing(base: str | None, start: date, end: date, own: bool) -> Message:
    """One missing timesheet, to the person (``own``) or to one of their approvers."""
    period = f"{start.isoformat()} to {end.isoformat()}"
    if own:
        return render(
            f"Your timesheet for {period} is not submitted",
            f"Your timesheet for {period} has not been submitted. Record any missing time and "
            "submit it.",
            [Section(None, [Line("Open My time", link(base, "/my-time"))])],
            base,
        )
    return render(
        f"A timesheet for {period} is not submitted",
        f"A timesheet you approve, for {period}, has not been submitted.",
        [Section(None, [Line("Open Timesheets", link(base, "/timesheets"))])],
        base,
    )


def control_reviews(base: str | None, day: date, overdue: int, no_one: int) -> Message:
    """Own controls with a missed review, and those with no one to ask, counted, without names."""
    lines = []
    if overdue:
        lines.append(Line(f"{_plural(overdue, 'control')} with a missed review", None))
    if no_one:
        lines.append(Line(f"{_plural(no_one, 'control')} with no accountable person", None))
    return render(
        "Control reviews need attention",
        f"On {day.isoformat()}, some of your own controls need attention.",
        [Section(None, [*lines, Line("Open Control reviews", link(base, "/control-reviews"))])],
        base,
    )


def control_review_due(
    base: str | None, control_id: int, key: str, start: date, end: date, overdue: bool
) -> Message:
    """One review to its control's accountable person, once due and once overdue."""
    period = f"{start.isoformat()} to {end.isoformat()}"
    if overdue:
        subject = f"Your review of {key} for {period} is overdue"
        text = (
            f"The review of {key} for {period} was due by {end.isoformat()}. Review it as soon "
            "as you can; later due dates stay as they are."
        )
    else:
        subject = f"Review {key} for {period}"
        text = (
            f"You are accountable for {key}. Its review for {period} is due by {end.isoformat()}."
        )
    return render(
        subject,
        text,
        [Section(None, [Line(f"Open {key}", link(base, f"/own-controls/{control_id}"))])],
        base,
    )


def _when(moment: datetime | None) -> str:
    return moment.isoformat(timespec="minutes") if moment is not None else "unknown"


def collection_unhealthy(
    base: str | None, kinds: Sequence[str], last_run_at: datetime | None
) -> Message:
    """Baluarte's worker has stopped collecting. A lost connection to GitLab never sends this."""
    what = ", ".join(kinds) or "collection"
    return render(
        "Baluarte's worker has stopped",
        f"No GitLab collection of {what} has run since {_when(last_run_at)} (UTC). "
        "Check that Baluarte's worker is running.",
        [Section(None, [Line("Collection status", link(base, "/connections"))])],
        base,
    )


def collection_recovered(base: str | None, unhealthy_since: datetime | None) -> Message:
    return render(
        "Baluarte's worker is collecting again",
        "GitLab collection is running again"
        + (f"; it had stopped since {_when(unhealthy_since)} (UTC)." if unhealthy_since else "."),
        [Section(None, [Line("Collection status", link(base, "/connections"))])],
        base,
    )


def _expiring_lines(base: str | None, expiring: Mapping[str, int]) -> list[Line]:
    return [
        Line(
            _kind(count, kind),
            link(base, EXPIRING_PATH.get(kind, "/inbox")),
        )
        for kind, count in expiring.items()
        if count
    ]


def review_waiting(
    base: str | None,
    day: date,
    older_than_days: int,
    waiting: Mapping[str, int],
    partial: Sequence[str],
    expiring: Mapping[str, int],
) -> Message:
    total = sum(waiting.values())
    sections = []
    if total:
        sections.append(
            Section(
                f"Waiting for review for more than {_plural(older_than_days, 'day')}",
                [
                    Line(
                        ("at least " if kind in partial else "") + _kind(count, kind),
                        link(base, "/inbox"),
                    )
                    for kind, count in waiting.items()
                    if count
                ],
            )
        )
    soon = _expiring_lines(base, expiring)
    if soon:
        sections.append(Section("Expiring within 7 days", soon))
    parts = []
    if total:
        parts.append(f"{_plural(total, 'item')} waiting for review")
    if soon:
        parts.append(f"{_plural(sum(expiring.values()), 'item')} expiring soon")
    return render(
        " and ".join(parts) or "Nothing waiting for review",
        f"The review reminder for {day.isoformat()}.",
        sections,
        base,
    )


@dataclass(frozen=True)
class Digest:
    week: str
    evaluated_at: datetime | None
    results: Mapping[str, int]
    findings: Mapping[str, int]
    # None when no compliance framework is selected.
    controls: Mapping[str, int] | None
    controls_error: bool
    queue: Mapping[str, int]
    queue_partial: Sequence[str]
    expiring: Mapping[str, int]
    # What changed over the week, as "since your last visit" shows it on Home.
    opened: int = 0
    fixed: int = 0
    week_ago_results: Mapping[str, int] = field(default_factory=dict)


def pass_share(results: Mapping[str, int]) -> float | None:
    """Passing results as a share of all results, or None when there are none."""
    total = sum(results.values())
    return results.get("pass", 0) / total if total else None


def _week_lines(base: str | None, digest: Digest) -> list[Line]:
    lines = [
        Line(_plural(digest.opened, "new finding"), link(base, "/findings?state=open")),
        Line(
            _plural(digest.fixed, "finding fixed", "findings fixed"),
            link(base, "/findings?state=resolved"),
        ),
    ]
    now, before = pass_share(digest.results), pass_share(digest.week_ago_results)
    if now is not None and before is not None:
        change = round((now - before) * 100, 1)
        if change > 0:
            trend = f"up {change:g} points"
        elif change < 0:
            trend = f"down {-change:g} points"
        else:
            trend = "no change"
        lines.append(
            Line(
                f"rules passing: {now * 100:.0f}%, {trend} from a week ago", link(base, "/posture")
            )
        )
    elif now is not None:
        lines.append(Line(f"rules passing: {now * 100:.0f}%; no evaluation a week ago to compare"))
    return lines


def weekly_digest(base: str | None, digest: Digest) -> Message:
    sections = []
    if digest.evaluated_at is None:
        rules = [Line("No evaluation has finished yet", link(base, "/posture"))]
    else:
        rules = [
            Line(
                ", ".join(f"{count} {outcome}" for outcome, count in digest.results.items())
                or "no results",
                link(base, "/posture"),
            ),
            Line(f"latest evaluation finished at {_when(digest.evaluated_at)} (UTC)"),
        ]
    sections.append(Section("This week", _week_lines(base, digest)))
    sections.append(Section("Rule results", rules))
    open_total = sum(digest.findings.values())
    sections.append(
        Section(
            f"Open findings: {open_total}",
            [
                Line(f"{digest.findings.get(severity, 0)} {severity}", link(base, "/findings"))
                for severity in ("critical", "high", "medium", "low")
            ],
        )
    )
    if digest.controls_error:
        controls = [
            Line("The compliance posture could not be evaluated", link(base, "/own-security"))
        ]
    elif digest.controls is None:
        controls = [Line("No compliance framework is selected", link(base, "/own-security"))]
    else:
        controls = [
            Line(f"{digest.controls.get('not_met', 0)} not met", link(base, "/own-security")),
            Line(
                f"{digest.controls.get('needs_attestation', 0)} awaiting attestation",
                link(base, "/own-security"),
            ),
        ]
    sections.append(Section("Controls", controls))
    queue_total = sum(digest.queue.values())
    sections.append(
        Section(
            f"Review queue: {queue_total}",
            [
                Line(
                    ("at least " if kind in digest.queue_partial else "") + _kind(count, kind),
                    link(base, "/inbox"),
                )
                for kind, count in digest.queue.items()
                if count
            ]
            or [Line("nothing waiting", link(base, "/inbox"))],
        )
    )
    soon = _expiring_lines(base, digest.expiring)
    sections.append(Section("Expiring next week", soon or [Line("nothing")]))
    return render(
        f"Weekly digest {digest.week}",
        f"Baluarte's weekly digest for {digest.week}.",
        sections,
        base,
    )


def connection_test_message(base: str | None) -> Message:
    return render(
        "Test message",
        "This is a test message from Baluarte. Notifications to this channel work.",
        [Section(None, [Line("Notification settings", link(base, SETTINGS_PATH))])],
        base,
    )
