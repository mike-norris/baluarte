"""The Bitbucket collection job.

Each part is recorded as a collection run of the kind GitLab uses, so freshness and the
Connections page report every provider the same way.
"""

import logging
from collections.abc import Callable

import httpx
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from baluarte.changes import settings as change_settings
from baluarte.configuration.crypto import SecretUnavailable, load_secret_box
from baluarte.connections import (
    ConnectionRefused,
    bitbucket_connection,
    connection_of,
    payload_for,
)
from baluarte.db.models import GitLabInstance
from baluarte.evidence.observations import Provenance
from baluarte.integrations.bitbucket import changes as bitbucket_changes
from baluarte.integrations.bitbucket.capabilities import detect
from baluarte.integrations.bitbucket.client import BitbucketClient, Credential, workspace_of
from baluarte.integrations.bitbucket.discovery import discover_workspace
from baluarte.integrations.bitbucket.settings import read_settings, unread
from baluarte.integrations.gitlab import changes as gitlab_changes
from baluarte.integrations.gitlab.capabilities import observe_snapshot, record_snapshot
from baluarte.integrations.gitlab.client import GitLabError
from baluarte.integrations.gitlab.jobs import BITBUCKET_COLLECT as COLLECT
from baluarte.integrations.gitlab.jobs import SNAPSHOT_OUTCOMES
from baluarte.integrations.gitlab.runs import RunOutcome, finish_run, start_run
from baluarte.jobs.queue import ClaimedJob, JobError, PermanentJobError
from baluarte.policy.evaluation.runner import queue_after_collection
from baluarte.settings import ConfigurationError

logger = logging.getLogger(__name__)

__all__ = ["COLLECT", "make_collect"]

Handler = Callable[[ClaimedJob, Engine], None]


def collect_changes(
    engine: Engine,
    job: ClaimedJob,
    connection: GitLabInstance,
    credential: Credential,
    timeout: float,
    transport: httpx.BaseTransport | None,
) -> None:
    """The ``changes`` run: pull requests, Pipelines runs, direct pushes and deployments
    (``baluarte.integrations.bitbucket.changes``). A failure is recorded on the run; the rest of
    the collection still counts."""
    run_id = start_run(engine, connection.base_url, "changes", job)
    try:
        with Session(engine) as db:
            options = change_settings.load(db)
            db.commit()
        with BitbucketClient(credential, timeout_seconds=timeout, transport=transport) as client:
            result = gitlab_changes.collect(
                None,
                engine,
                connection.id,
                options,
                Provenance(run_id, job.id),
                reader=bitbucket_changes.reader(client),
                provider="Bitbucket",
            )
    except Exception as error:
        finish_run(engine, run_id, "failed", error=f"unexpected error: {type(error).__name__}")
        raise
    problems = []
    if result.failed_projects:
        problems.append(f"changes of {result.failed_projects} repositories could not be listed")
    failed_parts = sum(count for key, count in result.parts.items() if key.endswith(":failed"))
    if failed_parts:
        problems.append(f"{failed_parts} parts of changes could not be read")
    outcome: RunOutcome
    if result.rejected or (result.projects and result.failed_projects == result.projects):
        outcome = "failed"
    else:
        outcome = "partial" if problems else "succeeded"
    finish_run(
        engine,
        run_id,
        outcome,
        seen=result.projects,
        counts=result.as_counts(),
        error="; ".join(problems) or None,
    )


def make_collect(transport: httpx.BaseTransport | None = None) -> Handler:
    """Build the handler; tests pass a transport that stands in for Bitbucket."""

    def collect(job: ClaimedJob, engine: Engine) -> None:
        connection_id = connection_of(job.payload)
        if connection_id is None:
            raise PermanentJobError("A Bitbucket collection must name its connection")
        try:
            with Session(engine) as db:
                connection, credential, timeout = bitbucket_connection(
                    db, connection_id, load_secret_box()
                )
                db.expunge(connection)
        except (ConnectionRefused, ConfigurationError, SecretUnavailable) as error:
            raise PermanentJobError(str(error)) from error
        url = connection.base_url
        workspace = workspace_of(url)
        with BitbucketClient(credential, timeout_seconds=timeout, transport=transport) as client:
            run_id = start_run(engine, url, "capabilities", job)
            try:
                snapshot = detect(client, workspace)
                with Session(engine) as db:
                    instance = record_snapshot(db, url, snapshot)
                    db.flush()
                    observe_snapshot(db, instance.id, snapshot, Provenance(run_id, job.id))
                    db.commit()
            except Exception as error:
                finish_run(
                    engine, run_id, "failed", error=f"unexpected error: {type(error).__name__}"
                )
                raise
            failing = sorted(n for n, p in snapshot.probes.items() if p.status != "supported")
            finish_run(
                engine,
                run_id,
                SNAPSHOT_OUTCOMES[snapshot.status],
                seen=len(snapshot.probes),
                counts={"not_supported": failing},
                error=snapshot.error,
            )
            if snapshot.status == "failed":
                raise JobError(f"Bitbucket capability detection failed: {snapshot.error}")

            groups_run = start_run(engine, url, "groups", job)
            projects_run = start_run(engine, url, "projects", job)
            try:
                provenance = Provenance(projects_run, job.id)
                result = discover_workspace(client, engine, connection, provenance)
                settings = read_settings(client, engine, connection, provenance)
            except GitLabError as error:
                message = f"Bitbucket discovery failed: {error}"
                finish_run(engine, groups_run, "failed", error=message)
                finish_run(engine, projects_run, "failed", error=message)
                raise JobError(message) from error
            except Exception as error:
                message = f"unexpected error: {type(error).__name__}"
                finish_run(engine, groups_run, "failed", error=message)
                finish_run(engine, projects_run, "failed", error=message)
                raise
        finish_run(
            engine,
            groups_run,
            "succeeded",
            seen=1 + result.projects["listed"],
            counts={"workspace": workspace, "projects": result.projects},
        )
        repos = result.repositories
        problems = []
        if repos.reconciled["unchanged"]:
            problems.append(f"{repos.reconciled['unchanged']} repositories could not be confirmed")
        for part, what in (("branches", "branch restrictions"), ("permissions", "permissions")):
            if missed := unread(settings[part]):
                problems.append(f"the {what} of {missed} repositories were not read")
        finish_run(
            engine,
            projects_run,
            "partial" if problems else "succeeded",
            seen=repos.seen,
            counts={
                **repos.reconciled,
                "listed": dict(repos.listed),
                "members": result.members,
                **settings,
            },
            error="; ".join(problems) or None,
        )
        collect_changes(engine, job, connection, credential, timeout, transport)
        # The repositories, their settings and changes are new evidence: evaluate, once per run.
        with Session(engine) as db:
            queue_after_collection(db, projects_run, payload_for(connection.id))
            db.commit()
        logger.info(
            "bitbucket %s: %s repositories, %s members",
            workspace,
            repos.seen,
            result.members["listed"],
            extra={"job_id": job.id},
        )

    return collect
