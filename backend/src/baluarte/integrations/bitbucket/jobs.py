"""The Bitbucket collection job.

Each part is recorded as a collection run of the kind GitLab uses, so freshness and the
Connections page report every provider the same way.
"""

import logging
from collections.abc import Callable

import httpx
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from baluarte.configuration.crypto import SecretUnavailable, load_secret_box
from baluarte.connections import (
    ConnectionRefused,
    bitbucket_connection,
    connection_of,
    payload_for,
)
from baluarte.evidence.observations import Provenance
from baluarte.integrations.bitbucket.capabilities import detect
from baluarte.integrations.bitbucket.client import BitbucketClient, workspace_of
from baluarte.integrations.bitbucket.discovery import discover_workspace
from baluarte.integrations.gitlab.capabilities import observe_snapshot, record_snapshot
from baluarte.integrations.gitlab.client import GitLabError
from baluarte.integrations.gitlab.jobs import BITBUCKET_COLLECT as COLLECT
from baluarte.integrations.gitlab.jobs import SNAPSHOT_OUTCOMES
from baluarte.integrations.gitlab.runs import finish_run, start_run
from baluarte.jobs.queue import ClaimedJob, JobError, PermanentJobError
from baluarte.policy.evaluation.runner import queue_after_collection
from baluarte.settings import ConfigurationError

logger = logging.getLogger(__name__)

__all__ = ["COLLECT", "make_collect"]

Handler = Callable[[ClaimedJob, Engine], None]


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
                result = discover_workspace(
                    client, engine, connection, Provenance(projects_run, job.id)
                )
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
        unconfirmed = repos.reconciled["unchanged"]
        finish_run(
            engine,
            projects_run,
            "partial" if unconfirmed else "succeeded",
            seen=repos.seen,
            counts={**repos.reconciled, "listed": dict(repos.listed), "members": result.members},
            error=f"{unconfirmed} repositories could not be confirmed" if unconfirmed else None,
        )
        # The repositories are new evidence: evaluate, once per run.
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
