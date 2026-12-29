"""The sandbox seed (docs/SANDBOX.md).

Fills a sandbox database through the domain code and the real collection jobs, so the data passes
the same checks as real data. Runs once; a database that already holds a connection is left as it
is. Dates are relative to ``now``.
"""

import logging
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime

from sqlalchemy import Engine, func, select, update
from sqlalchemy.orm import Session

from baluarte import connections
from baluarte.db.models import CollectionJob, GitLabInstance
from baluarte.integrations.bitbucket.jobs import COLLECT as BITBUCKET_COLLECT
from baluarte.integrations.bitbucket.jobs import make_collect as make_bitbucket_collect
from baluarte.integrations.github.jobs import COLLECT as GITHUB_COLLECT
from baluarte.integrations.github.jobs import COLLECT_ISSUES as GITHUB_COLLECT_ISSUES
from baluarte.integrations.github.jobs import make_collect as make_github_collect
from baluarte.integrations.github.jobs import (
    make_collect_issues as make_github_collect_issues,
)
from baluarte.integrations.gitlab.jobs import (
    COLLECT_CHANGES,
    COLLECT_ISSUES,
    COLLECT_LABELS,
    COLLECT_TIME,
    DETECT_CAPABILITIES,
    DISCOVER_GROUPS,
    DISCOVER_PROJECTS,
    DISCOVER_SECURITY_POLICIES,
    make_collect_changes,
    make_collect_issues,
    make_collect_labels,
    make_collect_time,
    make_detect_capabilities,
    make_discover_groups,
    make_discover_projects,
    make_discover_security_policies,
)
from baluarte.jobs import queue
from baluarte.jobs.handlers import Handler
from baluarte.jobs.worker import Worker
from baluarte.policy.assignments import Target, assign
from baluarte.policy.deadlines import today as database_today
from baluarte.policy.evaluation.runner import EVALUATE, evaluate
from baluarte.policy.store import save_version
from baluarte.sandbox import (
    SANDBOX,
    control_reviews,
    database_environment,
    governance,
    money,
    sandbox_mode,
    workforce,
)
from baluarte.sandbox.acting import Acting
from baluarte.sandbox.personas import PERSONAS, auth_settings
from baluarte.sandbox.providers import (
    BITBUCKET_EMAIL,
    BITBUCKET_TOKEN,
    BITBUCKET_WORKSPACE,
    GITHUB_ORGANIZATION,
    GITHUB_TOKEN,
    GITLAB_TOKEN,
    GITLAB_URL,
    FictionalBitbucket,
    FictionalGitHub,
    FictionalGitLab,
)
from baluarte.settings import ConfigurationError

logger = logging.getLogger(__name__)

ACTOR = "sandbox-seed"
MAX_JOBS = 200

GITLAB_BASELINE = """\
apiVersion: baluarte.io/v1alpha1
kind: GitLabBaseline
metadata:
  name: tidewater-baseline
  description: Tidewater Ledger's minimum for every GitLab project (sandbox)
spec:
  scope:
    groups: ["*"]
  rules:
    - id: private-projects
      type: gitlab.project.visibility
      allowed: [private]
      severity: high
    - id: protected-default-branch
      type: gitlab.branch.default_protected
      required: true
      severity: high
    - id: two-approvals
      type: gitlab.project.merge_request_approvals
      min_approvals: 2
      forbid_author_approval: true
      reset_approvals_on_push: true
    - id: few-maintainers
      type: gitlab.project.privileged_members
      max_privileged: 4
      forbid_inactive_accounts: true
    - id: two-factor
      type: gitlab.group.two_factor_required
      max_grace_hours: 48
      severity: critical
    - id: short-lived-tokens
      type: gitlab.project.access_tokens
      max_lifetime_days: 365
    - id: reviewed-changes
      type: gitlab.change.reviewed
      window_days: 30
      severity: high
    - id: green-pipelines
      type: gitlab.change.pipeline_passed
      window_days: 30
      require_tests: true
    - id: reviewed-deployments
      type: gitlab.change.deployed_after_review
      window_days: 30
"""

GITHUB_BASELINE = """\
apiVersion: baluarte.io/v1alpha1
kind: GitLabBaseline
metadata:
  name: tidewater-github
  description: Tidewater Ledger's minimum for GitHub repositories (sandbox)
spec:
  scope:
    groups: ["*"]
  rules:
    - id: private-repositories
      type: gitlab.project.visibility
      allowed: [private]
    - id: protected-default-branch
      type: gitlab.branch.default_protected
      required: true
      severity: high
    - id: reviewed-changes
      type: gitlab.change.reviewed
      window_days: 30
    - id: security-features
      type: github.repository.security_features
      features: [secret_scanning, secret_scanning_push_protection, dependabot_security_updates]
"""


BITBUCKET_BASELINE = """\
apiVersion: baluarte.io/v1alpha1
kind: GitLabBaseline
metadata:
  name: tidewater-bitbucket
  description: Tidewater Ledger's minimum for Bitbucket repositories (sandbox)
spec:
  scope:
    groups: ["*"]
  rules:
    - id: private-repositories
      type: gitlab.project.visibility
      allowed: [private]
    - id: protected-default-branch
      type: gitlab.branch.default_protected
      required: true
      severity: high
    - id: two-approvals
      type: gitlab.project.merge_request_approvals
      min_approvals: 2
    - id: few-admins
      type: gitlab.project.privileged_members
      max_privileged: 2
    - id: reviewed-changes
      type: gitlab.change.reviewed
      window_days: 30
    - id: green-pipelines
      type: gitlab.change.pipeline_passed
      window_days: 30
"""


@dataclass
class Seeded:
    gitlab_id: int | None = None
    github_id: int | None = None
    bitbucket_id: int | None = None
    jobs: Mapping[str, int] = field(default_factory=dict)
    unanswered: list[str] = field(default_factory=list)
    # The day the first GitLab finding is due: the database's today when owners were set.
    due_today: date | None = None


def handlers(
    gitlab: FictionalGitLab, github: FictionalGitHub, bitbucket: FictionalBitbucket
) -> dict[str, Handler]:
    """The collection and evaluation jobs, reading the fictional providers."""
    lab = gitlab.transport
    hub = github.transport
    return {
        DETECT_CAPABILITIES: make_detect_capabilities(lab),
        DISCOVER_GROUPS: make_discover_groups(lab),
        DISCOVER_PROJECTS: make_discover_projects(lab),
        DISCOVER_SECURITY_POLICIES: make_discover_security_policies(lab),
        COLLECT_CHANGES: make_collect_changes(lab),
        COLLECT_LABELS: make_collect_labels(lab),
        COLLECT_ISSUES: make_collect_issues(lab),
        COLLECT_TIME: make_collect_time(lab),
        GITHUB_COLLECT: make_github_collect(hub),
        GITHUB_COLLECT_ISSUES: make_github_collect_issues(hub),
        BITBUCKET_COLLECT: make_bitbucket_collect(bitbucket.transport),
        EVALUATE: evaluate,
    }


def _connections(db: Session) -> tuple[int, int, int]:
    gitlab = connections.add(
        db,
        name="Tidewater GitLab",
        url=GITLAB_URL,
        token=GITLAB_TOKEN,
        timeout_seconds=15,
        sync_interval_minutes=0,
        allow_private_network=False,
        actor=ACTOR,
    )
    github = connections.add_github(
        db,
        name="Tidewater GitHub",
        organization=GITHUB_ORGANIZATION,
        auth_kind="token",
        secret=GITHUB_TOKEN,
        app_id=None,
        installation_id=None,
        timeout_seconds=15,
        sync_interval_minutes=0,
        actor=ACTOR,
    )
    bitbucket = connections.add_bitbucket(
        db,
        name="Tidewater Bitbucket",
        workspace=BITBUCKET_WORKSPACE,
        email=BITBUCKET_EMAIL,
        token=BITBUCKET_TOKEN,
        timeout_seconds=15,
        sync_interval_minutes=0,
        actor=ACTOR,
    )
    db.flush()
    return gitlab.id, github.id, bitbucket.id


def _baseline(db: Session, connection_id: int, source: str) -> None:
    saved = save_version(db, source)
    assign(
        db,
        connection_id,
        saved.policy,
        Target(target_type="instance", target_id=connection_id, path="", state=None),
    )


def run_jobs(engine: Engine, jobs: Mapping[str, Handler]) -> dict[str, int]:
    """Run queued jobs of these kinds until none is left; how many of each ran."""
    worker = Worker(engine, jobs)
    ran: dict[str, int] = {}
    for _ in range(MAX_JOBS):
        with Session(engine) as db:
            # Evaluations wait a few seconds so a burst of changes shares one run; the seed is
            # the only one making changes, so it runs them at once.
            db.execute(
                update(CollectionJob)
                .where(CollectionJob.kind.in_(jobs), CollectionJob.state == "queued")
                .values(run_after=func.now())
            )
            db.commit()
        if not worker.run_once():
            break
    with Session(engine) as db:
        for kind, count in db.execute(
            select(CollectionJob.kind, func.count()).group_by(CollectionJob.kind)
        ):
            ran[kind] = count
    return ran


def acting_for(engine: Engine) -> Acting:
    """The personas, acting on this engine's database through the API."""
    from baluarte.api.v1.ready import optional_engine
    from baluarte.auth.dependencies import database_engine
    from baluarte.main import create_app

    app = create_app()
    app.dependency_overrides[database_engine] = lambda: engine
    app.dependency_overrides[optional_engine] = lambda: engine
    # The sandbox's own address, so session cookies are kept as the browser keeps them.
    acting = Acting(app, base_url=auth_settings().public_url)
    # Everyone signs in once, so each has an account others can name.
    for persona in PERSONAS:
        acting.as_(persona.key)
    return acting


def seed_governance(engine: Engine, now: datetime) -> Seeded:
    """Connections, collection and evaluation."""
    gitlab = FictionalGitLab(now)
    github = FictionalGitHub(now)
    bitbucket = FictionalBitbucket(now)
    result = Seeded()
    with Session(engine) as db:
        result.gitlab_id, result.github_id, result.bitbucket_id = _connections(db)
        _baseline(db, result.gitlab_id, GITLAB_BASELINE)
        _baseline(db, result.github_id, GITHUB_BASELINE)
        _baseline(db, result.bitbucket_id, BITBUCKET_BASELINE)
        for kind in (DETECT_CAPABILITIES, DISCOVER_GROUPS, DISCOVER_PROJECTS):
            queue.enqueue(
                db, kind, f"sandbox-seed:{kind}", connections.payload_for(result.gitlab_id)
            )
        for kind, connection in (
            (GITHUB_COLLECT, result.github_id),
            (BITBUCKET_COLLECT, result.bitbucket_id),
        ):
            queue.enqueue(db, kind, f"sandbox-seed:{kind}", connections.payload_for(connection))
        db.commit()
    jobs = handlers(gitlab, github, bitbucket)
    acting = acting_for(engine)
    try:
        governance.register_rules(acting)
        run_jobs(engine, jobs)
        governance.exceptions(acting, result.gitlab_id, now)
        run_jobs(engine, jobs)
        # The API checks deadlines against the database's clock, so "due today" must use it too:
        # ``now`` may be from before midnight when a seed runs across it.
        with Session(engine) as db:
            result.due_today = database_today(db)
        governance.finding_owners(
            acting, result.gitlab_id, result.github_id, result.bitbucket_id, result.due_today
        )
        for name in ("jordan", "alex", "morgan"):
            acting.as_(name)  # signs in, which records their user IDs
        control_reviews.controls(engine, acting.user_ids, result.due_today)
        governance.own_controls(acting, now.date())
        items = governance.evidence(acting, now.date())
        governance.assessment(acting, now.date(), items)
        control_reviews.history(engine, result.due_today)
        governance.templates(acting, result.gitlab_id)
        run_jobs(engine, jobs)
        seed_people_and_money(engine, acting, result.gitlab_id, now)
    finally:
        acting.close()
    result.jobs = run_jobs(engine, jobs)
    result.unanswered = sorted(set(gitlab.unanswered + github.unanswered + bitbucket.unanswered))
    return result


def seed_people_and_money(engine: Engine, acting: Acting, gitlab_id: int, now: datetime) -> None:
    """People, time, rates, classifications, closing and the portfolio."""
    people = workforce.organize(acting, gitlab_id, now)
    workforce.record_time(acting, people)
    workforce.submit_weeks(acting, engine, people, now)
    money.finance(acting, people)
    money.close_with_adjustment(acting, people)
    money.label_map(acting, people)
    workforce.ask_for_correction(acting, engine, people)
    money.portfolio(acting, people, gitlab_id, now)
    # Time recorded in Baluarte on merge requests and issues needs their context from GitLab: one
    # more time collection, run with the seed's last jobs.
    with Session(engine) as db:
        queue.enqueue(
            db,
            COLLECT_TIME,
            f"sandbox-seed:{COLLECT_TIME}:after-people",
            connections.payload_for(gitlab_id),
        )
        db.commit()


def seed(engine: Engine, now: datetime) -> Seeded | None:
    """Seed a marked, empty sandbox database; None when it already holds a connection."""
    if not sandbox_mode():
        raise ConfigurationError(f"only a deployment with {SANDBOX}=true is seeded")
    with Session(engine) as db:
        if database_environment(db) != "sandbox":
            raise RuntimeError("Only a database marked as the sandbox's is seeded")
        if db.scalar(select(func.count()).select_from(GitLabInstance)):
            return None
    return seed_governance(engine, now)
