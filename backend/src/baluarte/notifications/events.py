"""What produces a notification, each at most once.

Each notification's ``dedup_key`` names its event and is unique, so the first worker to record an
event wins and the others record nothing. Collection health keys name the notification before
them, so unhealthy and recovered alternate and every worker agrees which comes next. Daily and
weekly events run from 08:00 UTC; a day with nothing to report records its key with no
deliveries. Owner and per-person copies go on the ``owner_email`` channel to that person alone.
Nothing is recorded for an event that is off or goes to no channel that is on.
"""

import hashlib
import logging
from collections import Counter
from collections.abc import Iterable, Sequence
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, aliased

from baluarte.db.models import (
    AppUser,
    ComplianceException,
    Evaluation,
    EvaluationRun,
    Finding,
    GitLabProject,
    IssuePlan,
    LabelPlan,
    Notification,
    NotificationDelivery,
    PolicyException,
    RemediationPlan,
    TemplateException,
)
from baluarte.notifications import messages
from baluarte.notifications.channels import Message
from baluarte.notifications.settings import (
    SEVERITY_ORDER,
    Channel,
    EventName,
    NotificationSettings,
    load,
)
from baluarte.workspaces import current_workspace_id, workspace_of

logger = logging.getLogger(__name__)

# Scheduled messages go out from this hour (UTC); the digest on Mondays.
SEND_HOUR = 8
EXPIRING_DAYS = 7
MAX_LISTED = 10
OUTCOMES = ("pass", "fail", "unknown", "unsupported", "excepted")


def body_digest(message: Message) -> str:
    return hashlib.sha256(f"{message.subject}\n{message.text}".encode()).hexdigest()


def record(
    db: Session,
    event_type: str,
    dedup_key: str,
    message: Message,
    channels: Sequence[Channel],
    workspace_id: int | None = None,
) -> int | None:
    """Record a notification and a pending delivery per channel; None when the key exists.

    ``workspace_id`` is the workspace the event happened in; by default the request's, or the
    default workspace in a job. The caller commits.
    """
    notification_id = db.execute(
        insert(Notification)
        .values(
            workspace_id=workspace_id if workspace_id is not None else current_workspace_id(db),
            event_type=event_type,
            dedup_key=dedup_key,
            subject=message.subject,
            body_text=message.text,
            body_html=message.html,
            body_digest=body_digest(message),
        )
        .on_conflict_do_nothing(index_elements=["dedup_key"])
        .returning(Notification.id)
    ).scalar_one_or_none()
    if notification_id is None:
        return None
    for channel in channels:
        db.add(NotificationDelivery(notification_id=notification_id, channel=channel))
    db.flush()
    logger.info(
        "notification %s (%s) recorded for %s",
        notification_id,
        event_type,
        ", ".join(channels) or "no channel",
        extra={"event": "notifications.recorded", "notification_type": event_type},
    )
    return notification_id


def exists(db: Session, dedup_key: str) -> bool:
    return db.scalar(select(Notification.id).where(Notification.dedup_key == dedup_key)) is not None


# New findings ----------------------------------------------------------------------------------


def _at_least(severity: str) -> list[str]:
    return list(SEVERITY_ORDER[SEVERITY_ORDER.index(severity) :])


def watching_findings(db: Session) -> bool:
    return bool(load(db).channels_for("new_findings"))


def open_findings(db: Session, instance_id: int) -> set[int]:
    """IDs of the instance's open findings: taken before a run, to tell which it opened."""
    return set(
        db.scalars(
            select(Finding.id)
            .join(GitLabProject, GitLabProject.id == Finding.project_id)
            .where(GitLabProject.instance_id == instance_id, Finding.state == "open")
        )
    )


def _path(row: Any) -> str:
    """A project's path; a personal project's path names its owner, so it is not shown."""
    if row.namespace_kind == "user":
        return f"personal project {row.gitlab_id}"
    return str(row.path_with_namespace)


def notify_new_findings(
    db: Session,
    run_id: int,
    instance_id: int,
    before: set[int],
    base: str | None = None,
) -> int | None:
    """Record the findings the run opened (new or reopened) at or above the threshold."""
    settings = load(db)
    channels = settings.channels_for("new_findings")
    if not channels:
        return None
    threshold = settings.events.new_findings.min_severity
    rows = db.execute(
        select(
            Finding.id,
            Finding.severity,
            GitLabProject.path_with_namespace,
            GitLabProject.namespace_kind,
            GitLabProject.gitlab_id,
            Finding.policy_name,
            Finding.rule_id,
        )
        .join(GitLabProject, GitLabProject.id == Finding.project_id)
        .where(
            GitLabProject.instance_id == instance_id,
            Finding.state == "open",
            Finding.severity.in_(_at_least(threshold)),
        )
    ).all()
    opened = [row for row in rows if row.id not in before]
    if not opened:
        return None
    opened.sort(key=lambda row: (-SEVERITY_ORDER.index(row.severity), _path(row), row.rule_id))
    listed = [
        messages.FindingLine(row.id, row.severity, _path(row), row.policy_name, row.rule_id)
        for row in opened[:MAX_LISTED]
    ]
    message = messages.new_findings(
        base if base is not None else messages.public_url(), run_id, threshold, len(opened), listed
    )
    return record(
        db,
        "new_findings",
        f"findings:{run_id}",
        message,
        channels,
        workspace_of(db, instance_id),
    )


# Collection health -----------------------------------------------------------------------------

COLLECTION_EVENTS = ("collection_unhealthy", "collection_recovered")


def notify_collection_health(db: Session, alert: Any, base: str | None = None) -> int | None:
    """Record the transition to ``alert`` (a ``CollectionAlert`` or None), if it is one."""
    channels = load(db).channels_for("collection_health")
    if not channels:
        return None
    latest = db.execute(
        select(Notification.id, Notification.event_type)
        .where(Notification.event_type.in_(COLLECTION_EVENTS))
        .order_by(Notification.id.desc())
        .limit(1)
    ).first()
    unhealthy_now = latest is not None and latest.event_type == "collection_unhealthy"
    url = base if base is not None else messages.public_url()
    if alert is not None and not unhealthy_now:
        message = messages.collection_unhealthy(url, alert.kinds, alert.last_run_at)
        key = f"collection:unhealthy:after-{latest.id if latest is not None else 0}"
        return record(db, "collection_unhealthy", key, message, channels)
    if alert is None and unhealthy_now and latest is not None:
        since = db.scalar(select(Notification.created_at).where(Notification.id == latest.id))
        message = messages.collection_recovered(url, since)
        return record(
            db, "collection_recovered", f"collection:recovered:{latest.id}", message, channels
        )
    return None


# Review queue and expiring items ---------------------------------------------------------------


def _system_principal() -> Any:
    from baluarte.auth.dependencies import Principal
    from baluarte.auth.roles import Role

    return Principal(
        user_id=0,
        subject="system:notifications",
        email=None,
        display_name=None,
        roles=frozenset({Role.ADMIN}),
        session_id=0,
        session_expires_at=datetime.max.replace(tzinfo=UTC),
        csrf_token="",
    )


def review_counts(db: Session, older_than: datetime | None) -> tuple[dict[str, int], list[str]]:
    """Review queue items proposed before ``older_than`` (all when None), by kind, and the kinds
    with more waiting than one page (the counts are then a lower bound)."""
    from baluarte.api.v1 import reviews

    result = reviews.queue(_system_principal(), db, reviews.NOTIFIED)
    counts: Counter[str] = Counter(
        item.kind for item in result.items if older_than is None or item.proposed_at < older_than
    )
    return {kind: counts[kind] for kind in reviews.NOTIFIED if counts[kind]}, list(result.partial)


def expiring(db: Session, now: datetime, days: int = EXPIRING_DAYS) -> dict[str, int]:
    """Approved exceptions and live plans that expire within ``days``, by kind."""
    until = now + timedelta(days=days)
    counts: dict[str, int] = {}

    def count(statement: Any) -> int:
        return int(db.scalar(statement) or 0)

    counts["exception"] = count(
        select(func.count()).where(
            PolicyException.state == "approved",
            PolicyException.expires_at > now,
            PolicyException.expires_at <= until,
        )
    )
    today = now.astimezone(UTC).date()
    counts["control_exception"] = count(
        select(func.count()).where(
            ComplianceException.state == "approved",
            ComplianceException.expires_on > today,
            ComplianceException.expires_on <= until.astimezone(UTC).date(),
        )
    )
    for kind, model in (
        ("label_plan", LabelPlan),
        ("issue_plan", IssuePlan),
        ("remediation_plan", RemediationPlan),
    ):
        counts[kind] = count(
            select(func.count()).where(
                model.state.in_(("submitted", "approved")),
                model.expires_at > now,
                model.expires_at <= until,
            )
        )
    return {kind: value for kind, value in counts.items() if value}


def review_key(day: date) -> str:
    return f"review:{day.isoformat()}"


def digest_key(day: date) -> str:
    year, week, _ = day.isocalendar()
    return f"digest:{year}-W{week:02d}"


def compose_review(db: Session, now: datetime, base: str | None = None) -> int | None:
    """Record today's review reminder, unless it is recorded or the event goes nowhere."""
    settings = load(db)
    channels = settings.channels_for("review_waiting")
    day = now.astimezone(UTC).date()
    if not channels or exists(db, review_key(day)):
        return None
    days = settings.events.review_waiting.older_than_days
    waiting, partial = review_counts(db, now - timedelta(days=days))
    soon = expiring(db, now)
    message = messages.review_waiting(
        base if base is not None else messages.public_url(), day, days, waiting, partial, soon
    )
    # A quiet day is recorded without deliveries, so it is composed once.
    send_to = channels if waiting or soon else []
    return record(db, "review_waiting", review_key(day), message, send_to)


# Overdue findings ------------------------------------------------------------------------------


def overdue_key(day: date) -> str:
    return f"overdue:{day.isoformat()}"


def owner_overdue_key(day: date, user_id: int) -> str:
    return f"overdue:{day.isoformat()}:owner:{user_id}"


def compose_overdue(db: Session, now: datetime, base: str | None = None) -> int | None:
    """Record today's notice of findings that became overdue, to the channels and to each owner.

    Notified once per deadline (``finding.overdue_notified_on``), so a new deadline is notified
    again once it passes. Owners get only theirs, at their account's address when it is sent.
    """
    from baluarte.policy import deadlines

    settings = load(db)
    channels = settings.channels_for("findings_overdue")
    owners_on = settings.owners_notified()
    day = now.astimezone(UTC).date()
    if not (channels or owners_on) or exists(db, overdue_key(day)):
        return None
    rows = db.execute(
        select(
            Finding,
            GitLabProject.path_with_namespace,
            GitLabProject.namespace_kind,
            GitLabProject.gitlab_id,
        )
        .join(GitLabProject, GitLabProject.id == Finding.project_id)
        .outerjoin(PolicyException, PolicyException.id == Finding.exception_id)
        .where(
            deadlines.overdue(day),
            Finding.overdue_notified_on.is_distinct_from(Finding.due_on),
        )
        .with_for_update(of=Finding, skip_locked=True)
    ).all()
    rows = sorted(
        rows,
        key=lambda row: (
            -SEVERITY_ORDER.index(row[0].severity),
            row[0].due_on,
            _path(row),
            row[0].rule_id,
        ),
    )
    url = base if base is not None else messages.public_url()

    def lines(found: Sequence[Any]) -> list[messages.OverdueLine]:
        return [
            messages.OverdueLine(
                row[0].id,
                row[0].severity,
                _path(row),
                row[0].policy_name,
                row[0].rule_id,
                row[0].due_on,
            )
            for row in found[:MAX_LISTED]
        ]

    message = messages.findings_overdue(url, day, len(rows), lines(rows))
    notification_id = record(
        db, "findings_overdue", overdue_key(day), message, channels if rows else []
    )
    if notification_id is None:
        return None
    if owners_on:
        by_owner: dict[int, list[Any]] = {}
        for row in rows:
            if row[0].owner_user_id is not None:
                by_owner.setdefault(row[0].owner_user_id, []).append(row)
        with_address = set(
            db.scalars(
                select(AppUser.id).where(AppUser.id.in_(by_owner), AppUser.email.is_not(None))
            )
        )
        for owner_id, own in sorted(by_owner.items()):
            if owner_id not in with_address:
                continue
            owner_message = messages.findings_overdue(url, day, len(own), lines(own), own=True)
            record_for_owner(db, owner_overdue_key(day, owner_id), owner_message, owner_id)
    for row in rows:
        row[0].overdue_notified_on = row[0].due_on
    db.flush()
    return notification_id


def record_for_owner(
    db: Session,
    dedup_key: str,
    message: Message,
    user_id: int,
    event: EventName = "findings_overdue",
) -> int | None:
    """A notification to one person, sent through the email channel to their address."""
    notification_id = db.execute(
        insert(Notification)
        .values(
            workspace_id=current_workspace_id(db),
            event_type=event,
            dedup_key=dedup_key,
            subject=message.subject,
            body_text=message.text,
            body_html=message.html,
            body_digest=body_digest(message),
        )
        .on_conflict_do_nothing(index_elements=["dedup_key"])
        .returning(Notification.id)
    ).scalar_one_or_none()
    if notification_id is None:
        return None
    db.add(
        NotificationDelivery(
            notification_id=notification_id, channel="owner_email", recipient_user_id=user_id
        )
    )
    db.flush()
    return notification_id


def expiring_key(day: date) -> str:
    return f"expiring:{day.isoformat()}"


def person_expiring_key(day: date, user_id: int) -> str:
    return f"expiring:{day.isoformat()}:user:{user_id}"


def _expiring_exceptions(db: Session, now: datetime, until: datetime) -> list[Any]:
    """Approved policy and template exceptions ending by ``until`` and not yet notified, with
    no reassessment waiting, locked, as (row, project path, kind)."""
    found: list[Any] = []
    kinds: list[tuple[Any, str]] = [(PolicyException, "policy"), (TemplateException, "template")]
    for model, kind in kinds:
        waiting = aliased(model)
        rows = db.execute(
            select(
                model,
                GitLabProject.path_with_namespace,
                GitLabProject.namespace_kind,
                GitLabProject.gitlab_id,
            )
            .join(GitLabProject, GitLabProject.id == model.project_id)
            .where(
                model.state == "approved",
                model.expires_at > now,
                model.expires_at <= until,
                model.expiry_notified_at.is_(None),
                ~select(waiting.id)
                .where(waiting.reassesses_id == model.id, waiting.state == "requested")
                .exists(),
            )
            .with_for_update(of=model, skip_locked=True)
        ).all()
        found.extend((row[0], _path(row), kind) for row in rows)
    return sorted(found, key=lambda item: (item[0].expires_at, item[2], item[0].id))


def compose_expiring(db: Session, now: datetime, base: str | None = None) -> int | None:
    """Record today's notice of approved exceptions ending soon, to the channels and to each
    exception's requester and approver.

    Each exception is notified once (``expiry_notified_at``); one whose reassessment already waits
    is left out. People get only theirs, at their account's address when it is sent.
    """
    settings = load(db)
    channels = settings.channels_for("exceptions_expiring")
    people_on = settings.people_notified()
    days = settings.events.exceptions_expiring.days
    day = now.astimezone(UTC).date()
    if not (channels or people_on) or exists(db, expiring_key(day)):
        return None
    rows = _expiring_exceptions(db, now, now + timedelta(days=days))
    url = base if base is not None else messages.public_url()

    def lines(found: Sequence[Any]) -> list[messages.ExpiringLine]:
        return [
            messages.ExpiringLine(
                kind,
                row.id,
                path,
                f"{row.policy_name} {row.rule_id}" if kind == "policy" else row.setting,
                row.expires_at,
                f"/exceptions/{row.id}" if kind == "policy" else "/governance/templates",
            )
            for row, path, kind in found[:MAX_LISTED]
        ]

    message = messages.exceptions_expiring(url, day, days, len(rows), lines(rows))
    notification_id = record(
        db, "exceptions_expiring", expiring_key(day), message, channels if rows else []
    )
    if notification_id is None:
        return None
    if people_on:
        by_person: dict[int, list[Any]] = {}
        for item in rows:
            row = item[0]
            for user_id in {row.requested_by_user_id, row.decided_by_user_id} - {None}:
                by_person.setdefault(user_id, []).append(item)
        with_address = set(
            db.scalars(
                select(AppUser.id).where(AppUser.id.in_(by_person), AppUser.email.is_not(None))
            )
        )
        for user_id, own in sorted(by_person.items()):
            if user_id not in with_address:
                continue
            person_message = messages.exceptions_expiring(
                url, day, days, len(own), lines(own), own=True
            )
            record_for_owner(
                db,
                person_expiring_key(day, user_id),
                person_message,
                user_id,
                "exceptions_expiring",
            )
    for row, _path, _kind in rows:
        row.expiry_notified_at = now
    db.flush()
    return notification_id


def _results(db: Session, before: datetime | None = None) -> tuple[datetime | None, dict[str, int]]:
    """The latest successful run's results, or the latest that started before ``before``."""
    from baluarte.scope.exclusions import coverage

    query = select(EvaluationRun).where(EvaluationRun.status == "succeeded")
    if before is not None:
        query = query.where(EvaluationRun.started_at < before)
    run = db.scalars(
        query.order_by(EvaluationRun.started_at.desc(), EvaluationRun.id.desc()).limit(1)
    ).first()
    if run is None:
        return None, {}
    rows = db.execute(
        select(Evaluation.outcome, func.count())
        .join(GitLabProject, GitLabProject.id == Evaluation.project_id)
        .where(
            Evaluation.evaluation_run_id == run.id,
            coverage(db, run.instance_id).project_included(),
        )
        .group_by(Evaluation.outcome)
    ).all()
    found = {outcome: int(count) for outcome, count in rows}
    return run.finished_at, {outcome: found[outcome] for outcome in OUTCOMES if found.get(outcome)}


def _controls(db: Session) -> tuple[dict[str, int] | None, bool]:
    from baluarte.compliance import posture

    try:
        with db.begin_nested():
            result = posture.evaluate(db)
    except Exception as exc:
        logger.warning("notifications: the compliance posture failed (%s)", type(exc).__name__)
        return None, True
    if not result.frameworks:
        return None, False
    return result.summary(), False


def compose_digest(db: Session, now: datetime, base: str | None = None) -> int | None:
    """Record this week's digest, unless it is recorded or the event goes nowhere."""
    settings = load(db)
    channels = settings.channels_for("weekly_digest")
    day = now.astimezone(UTC).date()
    key = digest_key(day)
    if not channels or exists(db, key):
        return None
    evaluated_at, results = _results(db)
    week_ago = now - timedelta(days=7)
    _, week_ago_results = _results(db, week_ago)
    opened = db.scalar(
        select(func.count()).where(Finding.first_seen_at >= week_ago, Finding.first_seen_at < now)
    )
    fixed = db.scalar(
        select(func.count()).where(
            Finding.state == "resolved", Finding.resolved_at >= week_ago, Finding.resolved_at < now
        )
    )
    findings = {
        str(severity): int(count)
        for severity, count in db.execute(
            select(Finding.severity, func.count())
            .where(Finding.state == "open")
            .group_by(Finding.severity)
        )
    }
    controls, controls_error = _controls(db)
    queue, partial = review_counts(db, None)
    digest = messages.Digest(
        week=key.removeprefix("digest:"),
        evaluated_at=evaluated_at,
        results=results,
        findings=findings,
        controls=controls,
        controls_error=controls_error,
        queue=queue,
        queue_partial=partial,
        expiring=expiring(db, now),
        opened=int(opened or 0),
        fixed=int(fixed or 0),
        week_ago_results=week_ago_results,
    )
    message = messages.weekly_digest(base if base is not None else messages.public_url(), digest)
    return record(db, "weekly_digest", key, message, channels)


def missing_key(day: date) -> str:
    return f"timesheets-missing:{day.isoformat()}"


def person_missing_key(person_id: int, start: date, user_id: int) -> str:
    return f"timesheet-missing:{person_id}:{start.isoformat()}:user:{user_id}"


def compose_missing(db: Session, now: datetime, base: str | None = None) -> int | None:
    """Record today's notice of missing timesheets, to the channels, and email each person and
    their approver and backup once per missing timesheet. Periods are looked at for the last
    90 days."""
    from baluarte.db.models import Person
    from baluarte.people import approvers
    from baluarte.timecapture import missing

    settings = load(db)
    event = settings.events.timesheets_missing
    channels = settings.channels_for("timesheets_missing")
    people_on = settings.timesheet_people_notified()
    day = now.astimezone(UTC).date()
    if not (channels or people_on) or exists(db, missing_key(day)):
        return None
    person_ids = list(db.scalars(select(Person.id).where(Person.active.is_(True))))
    found = [
        item
        for item in missing.statuses(
            db,
            person_ids,
            day - timedelta(days=missing.DEFAULT_DAYS),
            day,
            grace_days=event.grace_days,
        )
        if item.missing
    ]
    counts = Counter((item.period_start, item.period_end) for item in found)
    listed = [
        messages.MissingLine(start, end, count) for (start, end), count in sorted(counts.items())
    ]
    url = base if base is not None else messages.public_url()
    notification_id = record(
        db,
        "timesheets_missing",
        missing_key(day),
        messages.timesheets_missing(url, day, listed),
        channels if found else [],
    )
    if notification_id is None:
        return None
    if people_on and found:
        assigned = approvers(db, sorted({item.person_id for item in found}))
        recipients: set[int] = set()
        wanted: list[tuple[int, int, bool, Any]] = []
        for item in found:
            if item.user_id is not None:
                wanted.append((item.person_id, item.user_id, True, item))
            for row in assigned[item.person_id]:
                if row.ended_at is None and row.approver_user_id != item.user_id:
                    wanted.append((item.person_id, row.approver_user_id, False, item))
            recipients |= {user_id for _, user_id, _, _ in wanted}
        with_address = set(
            db.scalars(
                select(AppUser.id).where(AppUser.id.in_(recipients), AppUser.email.is_not(None))
            )
        )
        for person_id, user_id, own, item in wanted:
            if user_id not in with_address:
                continue
            record_for_owner(
                db,
                person_missing_key(person_id, item.period_start, user_id),
                messages.timesheet_missing(url, item.period_start, item.period_end, own),
                user_id,
                event="timesheets_missing",
            )
    return notification_id


def control_reviews_key(day: date) -> str:
    return f"control-reviews:{day.isoformat()}"


def person_review_key(control_id: int, start: date, overdue: bool, user_id: int) -> str:
    stage = "overdue" if overdue else "due"
    return f"control-review:{stage}:{control_id}:{start.isoformat()}:user:{user_id}"


def compose_control_reviews(db: Session, now: datetime, base: str | None = None) -> int | None:
    """Record today's counted notice of control reviews to the channels, and email each
    accountable person once when a review becomes due and once when it becomes overdue."""
    from baluarte.controls import reviews

    settings = load(db)
    channels = settings.channels_for("control_reviews")
    people_on = settings.reviewers_notified()
    day = now.astimezone(UTC).date()
    if not (channels or people_on) or exists(db, control_reviews_key(day)):
        return None
    rows = reviews.standings(db, day)
    overdue = sum(1 for row in rows if row.owed and row.standing.overdue)
    no_one = sum(1 for row in rows if row.no_one_to_ask)
    url = base if base is not None else messages.public_url()
    notification_id = record(
        db,
        "control_reviews",
        control_reviews_key(day),
        messages.control_reviews(url, day, overdue, no_one),
        channels if overdue or no_one else [],
    )
    if notification_id is None or not people_on:
        return notification_id
    owed = [row for row in rows if row.owed]
    users = {row.standing.accountable_user_id for row in owed}
    with_address = set(
        db.scalars(select(AppUser.id).where(AppUser.id.in_(users), AppUser.email.is_not(None)))
    )
    for row in owed:
        user_id = row.standing.accountable_user_id
        if user_id not in with_address:
            continue
        periods = [*row.standing.overdue]
        if row.standing.due is not None:
            periods.append(row.standing.due)
        for status in periods:
            late = status.state == "overdue"
            record_for_owner(
                db,
                person_review_key(row.control.id, status.period.start, late, user_id),
                messages.control_review_due(
                    url,
                    row.control.id,
                    row.control.key,
                    status.period.start,
                    status.period.end,
                    late,
                ),
                user_id,
                event="control_reviews",
            )
    return notification_id


def due(settings: NotificationSettings, now: datetime) -> list[EventName]:
    """The scheduled events whose time has come today (whether or not already recorded)."""
    moment = now.astimezone(UTC)
    if moment.hour < SEND_HOUR:
        return []
    found: list[EventName] = []
    if settings.channels_for("review_waiting"):
        found.append("review_waiting")
    if moment.weekday() == 0 and settings.channels_for("weekly_digest"):
        found.append("weekly_digest")
    if settings.channels_for("findings_overdue") or settings.owners_notified():
        found.append("findings_overdue")
    if settings.channels_for("exceptions_expiring") or settings.people_notified():
        found.append("exceptions_expiring")
    if settings.channels_for("timesheets_missing") or settings.timesheet_people_notified():
        found.append("timesheets_missing")
    if settings.channels_for("control_reviews") or settings.reviewers_notified():
        found.append("control_reviews")
    return found


def scheduled_keys(events: Iterable[EventName], now: datetime) -> list[str]:
    day = now.astimezone(UTC).date()
    keys = {
        "review_waiting": review_key(day),
        "weekly_digest": digest_key(day),
        "findings_overdue": overdue_key(day),
        "exceptions_expiring": expiring_key(day),
        "timesheets_missing": missing_key(day),
        "control_reviews": control_reviews_key(day),
    }
    return [keys[event] for event in events]
