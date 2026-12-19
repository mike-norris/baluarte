"""The ``policy.evaluate`` job: evaluate every project's effective policies and store the results.

Each page is committed on its own, so memory stays bounded and a failure keeps the pages already
stored. Every attempt opens an ``evaluation_run`` first so a failed evaluation shows in freshness.
An advisory lock per instance keeps two runs from updating the same findings at once.
"""

import logging
import uuid
from datetime import timedelta
from typing import Any, Literal

from sqlalchemy import Engine, and_, exists, func, or_, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from baluarte import change_requests
from baluarte.configuration.store import secret_stored
from baluarte.connections import (
    CONNECTION,
    evaluation_settings_for_job,
    is_primary,
    payload_for,
    token_name,
)
from baluarte.connections import active as active_connections
from baluarte.db.models import (
    CollectionJob,
    CollectionRun,
    EvaluationRun,
    Finding,
    GitLabInstance,
    GitLabProject,
)
from baluarte.integrations.gitlab.instances import instance_for
from baluarte.integrations.gitlab.settings import GitLabSettings
from baluarte.jobs import queue
from baluarte.jobs.queue import ClaimedJob
from baluarte.notifications import events as notification_events
from baluarte.policy.assignments import resolve_project
from baluarte.policy.evaluation.project import (
    capability_statuses,
    collection_contexts,
    evaluate_project,
)
from baluarte.policy.evaluation.store import (
    Tally,
    close_archived,
    close_excluded,
    close_removed,
    store_project,
)
from baluarte.policy.exceptions import expire_due
from baluarte.scope.exclusions import coverage
from baluarte.templates import auto
from baluarte.workspaces import configured_settings

logger = logging.getLogger(__name__)

EVALUATE = "policy.evaluate"
PAGE_SIZE = 200
# A missing project's findings resolve once this many project discoveries in a row missed it.
REMOVED_AFTER = 3
MAX_ATTEMPTS = 3
# First key of the two-key advisory lock that serializes evaluation writes per instance.
_LOCK_CLASS = 21021

INTERRUPTED = "interrupted: the worker stopped before the run finished"


def start_run(engine: Engine, instance_id: int, job: ClaimedJob | None) -> int:
    """Open a run, closing runs left ``running`` by attempts that are no longer running."""
    with Session(engine) as db:
        job_still_running = (
            select(CollectionJob.id)
            .where(
                CollectionJob.id == EvaluationRun.collection_job_id,
                CollectionJob.state == "running",
                CollectionJob.attempt == EvaluationRun.attempt,
            )
            .exists()
        )
        db.execute(
            update(EvaluationRun)
            .where(
                EvaluationRun.instance_id == instance_id,
                EvaluationRun.status == "running",
                or_(EvaluationRun.collection_job_id.is_(None), ~job_still_running),
            )
            .values(status="failed", finished_at=func.now(), error=INTERRUPTED)
        )
        run = EvaluationRun(
            instance_id=instance_id,
            collection_job_id=job.id if job else None,
            attempt=job.attempt if job else None,
        )
        db.add(run)
        db.commit()
        return run.id


def finish_run(
    engine: Engine,
    run_id: int,
    status: Literal["succeeded", "failed"],
    projects: int,
    tally: Tally,
    error: str | None = None,
) -> None:
    """Close the run. A run already closed as interrupted is left as it is."""
    with Session(engine) as db:
        db.execute(
            update(EvaluationRun)
            .where(EvaluationRun.id == run_id, EvaluationRun.status == "running")
            .values(
                status=status,
                finished_at=func.now(),
                projects=projects,
                counts=tally.counts(),
                error=error,
            )
        )
        db.commit()


def not_evaluated(project: GitLabProject) -> Literal["archived"] | None:
    """Why an inventory project is not evaluated, or None when it is.

    Archived projects are skipped: GitLab makes them read-only, so a baseline result
    could not lead to a change. Only active projects are skipped this way; a missing or
    inaccessible project's archived flag is from its last sighting.
    """
    if project.archived and project.state == "active":
        return "archived"
    return None


def removed(db: Session, project: GitLabProject) -> bool:
    """Whether a missing project has been missing from REMOVED_AFTER project discoveries.

    Counts the successful discoveries that started after it was last seen: each of them listed
    the provider's projects and confirmed this one was gone.
    """
    if project.state != "missing":
        return False
    missed = db.scalar(
        select(func.count())
        .select_from(CollectionRun)
        .where(
            CollectionRun.instance_id == project.instance_id,
            CollectionRun.kind == "projects",
            CollectionRun.status == "succeeded",
            CollectionRun.started_at > project.last_seen_at,
        )
    )
    return (missed or 0) >= REMOVED_AFTER


def _page(db: Session, instance_id: int, after_id: int) -> list[GitLabProject]:
    """Active, unarchived projects, and any other project with an open or excepted finding.

    So a finding on a project that left the inventory shows its latest result as unknown, and a
    finding on a project that was archived is resolved.
    """
    has_open_finding = exists().where(
        Finding.project_id == GitLabProject.id, Finding.state.in_(("open", "excepted"))
    )
    return list(
        db.scalars(
            select(GitLabProject)
            .where(
                GitLabProject.instance_id == instance_id,
                GitLabProject.id > after_id,
                or_(
                    and_(GitLabProject.state == "active", GitLabProject.archived.is_(False)),
                    has_open_finding,
                ),
            )
            .order_by(GitLabProject.id)
            .limit(PAGE_SIZE)
        )
    )


def evaluate_all(
    engine: Engine, settings: GitLabSettings, job: ClaimedJob | None = None
) -> tuple[int, Tally]:
    """Evaluate every project; returns the run ID and its counts.

    The run's ``projects`` counts projects evaluated: archived projects and projects out of
    monitoring (``baluarte.scope``) are skipped, and the findings they resolve are counted under
    ``findings.project_archived`` and ``findings.project_excluded``. Findings of a project missing
    from REMOVED_AFTER discoveries resolve as ``findings.project_removed``.
    """
    with Session(engine) as db:
        instance_id = instance_for(db, settings.url).id
        db.commit()
    run_id = start_run(engine, instance_id, job)
    tally = Tally()
    projects = 0
    try:
        with Session(engine) as db:
            # Exceptions past their expiry end before anything is judged against them.
            db.execute(select(func.pg_advisory_xact_lock(_LOCK_CLASS, instance_id)))
            expired, reopened = expire_due(db)
            db.commit()
            if reopened:
                tally.findings["exception_expired"] += reopened
            if expired:
                logger.info("policy exceptions expired: %s", expired)
        with Session(engine) as db:
            # Read once, so every page is judged against the same collection freshness.
            collections = collection_contexts(db, instance_id, settings)
            # The open findings before any page, to tell which this run opens (FR-024).
            before = _open_findings(db, instance_id)
        after_id = 0
        while True:
            with Session(engine) as db:
                db.execute(select(func.pg_advisory_xact_lock(_LOCK_CLASS, instance_id)))
                instance = db.get_one(GitLabInstance, instance_id)
                capabilities = capability_statuses(db, instance_id)
                page = _page(db, instance_id, after_id)
                if not page:
                    break
                # Read with each page, so an exclusion made or ended mid-run applies from here.
                scope = coverage(db, instance_id)
                for project in page:
                    if not_evaluated(project) == "archived":
                        close_archived(db, project, tally)
                        continue
                    if scope.of(project) is not None:
                        close_excluded(db, project, tally)
                        continue
                    if removed(db, project):
                        close_removed(db, project, tally)
                        continue
                    projects += 1
                    resolution = resolve_project(db, instance, project)
                    results = evaluate_project(
                        db,
                        project,
                        resolution,
                        collections,
                        capabilities,
                        provider=instance.provider,
                    )
                    store_project(db, instance_id, project, resolution, results, run_id, tally)
                db.commit()
                after_id = page[-1].id
    except Exception as exc:
        finish_run(
            engine, run_id, "failed", projects, tally, f"unexpected error: {type(exc).__name__}"
        )
        raise
    finish_run(engine, run_id, "succeeded", projects, tally)
    if before is not None:
        _notify_new_findings(engine, run_id, instance_id, before)
    _propose_drift_fixes(engine, instance_id)
    _close_done_requests(engine, instance_id)
    return run_id, tally


def _propose_drift_fixes(engine: Engine, instance_id: int) -> None:
    """Propose a change set fixing drift of auto-remediated settings. It is only
    proposed, never approved or applied, and a failure never fails the evaluation."""
    try:
        with Session(engine) as db:
            instance = db.get(GitLabInstance, instance_id)
            if instance is None or instance.removed_at is not None:
                return
            proposed = auto.propose(db, instance)
            db.commit()
            if proposed is not None:
                logger.info(
                    "proposed change set %s fixing template drift of connection %s",
                    proposed.id,
                    instance_id,
                )
    except Exception as exc:
        logger.warning(
            "automatic remediation of connection %s not proposed (%s)",
            instance_id,
            type(exc).__name__,
        )


def _close_done_requests(engine: Engine, instance_id: int) -> None:
    """Mark done the change requests whose findings are all resolved. A failure never fails the
    evaluation; the next run tries again."""
    try:
        with Session(engine) as db:
            done = change_requests.close_done(db, instance_id)
            db.commit()
            if done:
                logger.info("change requests done: %s", done)
    except Exception as exc:
        logger.warning("change requests not closed (%s)", type(exc).__name__)


def _open_findings(db: Session, instance_id: int) -> set[int] | None:
    """The open findings, when new findings are to be notified; None otherwise."""
    try:
        if not notification_events.watching_findings(db):
            return None
        return notification_events.open_findings(db, instance_id)
    except SQLAlchemyError as exc:
        db.rollback()
        logger.warning("notifications: open findings not read (%s)", type(exc).__name__)
        return None


def _notify_new_findings(engine: Engine, run_id: int, instance_id: int, before: set[int]) -> None:
    """Record the run's new findings for notification. A failure never fails the evaluation."""
    try:
        with Session(engine) as db:
            notification_events.notify_new_findings(db, run_id, instance_id, before)
            db.commit()
    except Exception as exc:
        logger.warning(
            "notifications: new findings of run %s not recorded (%s)", run_id, type(exc).__name__
        )


def evaluate(job: ClaimedJob, engine: Engine) -> None:
    settings = evaluation_settings_for_job(engine, job.payload)
    run_id, tally = evaluate_all(engine, settings, job)
    logger.info("policy evaluation run %s: %s", run_id, tally.counts(), extra={"job_id": job.id})


def queue_after_collection(
    db: Session, collection_run_id: int, payload: dict[str, Any] | None = None
) -> int:
    """Queue an evaluation for a finished project or security policy discovery; once per run.

    ``payload`` names the connection the run collected, so the evaluation covers it.
    """
    return queue.enqueue(
        db,
        EVALUATE,
        f"{EVALUATE}:after-run:{collection_run_id}",
        payload,
        max_attempts=MAX_ATTEMPTS,
    )


def _request(db: Session, reason: str, connection_id: int | None) -> int | None:
    """Queue one connection's evaluation unless one is already waiting for it."""
    for_connection = (
        CollectionJob.payload[CONNECTION].as_integer() == connection_id
        if connection_id is not None
        else ~CollectionJob.payload.has_key(CONNECTION)
    )
    waiting = db.scalars(
        select(CollectionJob.id)
        .where(CollectionJob.kind == EVALUATE, CollectionJob.state == "queued", for_connection)
        .limit(1)
    ).first()
    if waiting is not None:
        return None
    return queue.enqueue(
        db,
        EVALUATE,
        f"{EVALUATE}:{reason}:{uuid.uuid4().hex}",
        payload_for(connection_id),
        max_attempts=MAX_ATTEMPTS,
        # Let a burst of changes share one run.
        delay=timedelta(seconds=10),
    )


def request_connection_evaluation(db: Session, reason: str, connection_id: int) -> int | None:
    """Queue one connection's evaluation unless one is already waiting to start for it."""
    return _request(db, reason, connection_id)


def request_evaluation(db: Session, reason: str) -> int | None:
    """Queue an evaluation of every connection unless one is already waiting to start.

    A waiting evaluation will see this change. Returns the primary connection's new job ID, or
    None when a queued evaluation already covers it or there is no primary connection (one
    queued without it would fail). Added connections that are paused or have no token are left
    to their next collection.
    """
    primary = configured_settings()
    job_id = _request(db, reason, None) if primary is not None else None
    for connection in active_connections(db):
        if (
            connection.paused
            or is_primary(connection, primary)
            or not secret_stored(db, token_name(connection.id))
        ):
            continue
        _request(db, reason, connection.id)
    return job_id
