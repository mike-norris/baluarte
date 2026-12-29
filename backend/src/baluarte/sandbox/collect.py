"""Collection in the sandbox: the fictional providers, as if the people asked made each change.

A sent request's change is made before reading, so evaluation marks the request done as in a
live deployment. So is each item a person marked *Done in GitLab* (M29.4): the missing week is
logged, the correction made, the issue labelled. Nothing leaves the process (docs/SANDBOX.md).
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime

from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from baluarte import connections
from baluarte.db.models import (
    ChangeRequest,
    ChangeRequestFinding,
    Evaluation,
    Finding,
    GitLabFixCheck,
    GitLabInstance,
    GitLabProject,
    GitLabTimeCorrection,
    PersonIdentity,
)
from baluarte.integrations.bitbucket.jobs import COLLECT as BITBUCKET_COLLECT
from baluarte.integrations.github.jobs import COLLECT as GITHUB_COLLECT
from baluarte.integrations.github.jobs import COLLECT_ISSUES as GITHUB_COLLECT_ISSUES
from baluarte.integrations.gitlab.jobs import (
    COLLECT_CHANGES,
    COLLECT_ISSUES,
    COLLECT_LABELS,
    COLLECT_TIME,
    DISCOVER_SECURITY_POLICIES,
    SCHEDULED_KINDS,
    collection_kinds,
)
from baluarte.jobs import queue
from baluarte.jobs.handlers import Handler
from baluarte.jobs.queue import ClaimedJob
from baluarte.sandbox.providers import (
    FIX_LABEL,
    FictionalBitbucket,
    FictionalGitHub,
    FictionalGitLab,
)

# Requests whose change counts as made: sent, and those already marked done.
SENT = ("sent", "done")
# The jobs that read a provider, and with them everything collection queues after itself.
COLLECT_KINDS = (
    *SCHEDULED_KINDS,
    DISCOVER_SECURITY_POLICIES,
    COLLECT_CHANGES,
    COLLECT_LABELS,
    COLLECT_ISSUES,
    COLLECT_TIME,
    GITHUB_COLLECT,
    GITHUB_COLLECT_ISSUES,
    BITBUCKET_COLLECT,
)


@dataclass(frozen=True)
class Asked:
    """One change a sent request asked for: a rule type on one project or repository."""

    provider: str
    rule_type: str
    project_id: int
    path: str


def asked_changes(db: Session) -> set[Asked]:
    rows = db.execute(
        select(
            GitLabInstance.provider,
            Evaluation.rule_type,
            GitLabProject.gitlab_id,
            GitLabProject.path_with_namespace,
        )
        .select_from(ChangeRequest)
        .join(ChangeRequestFinding, ChangeRequestFinding.request_id == ChangeRequest.id)
        .join(Finding, Finding.id == ChangeRequestFinding.finding_id)
        .join(Evaluation, Evaluation.id == Finding.latest_evaluation_id)
        .join(GitLabProject, GitLabProject.id == Finding.project_id)
        .join(GitLabInstance, GitLabInstance.id == GitLabProject.instance_id)
        .where(ChangeRequest.state.in_(SENT))
        .distinct()
    )
    return {Asked(*row) for row in rows}


def _ancestors(path: str) -> set[str]:
    parts = path.split("/")[:-1]
    return {"/".join(parts[:end]) for end in range(1, len(parts) + 1)}


def _make_gitlab(gitlab: FictionalGitLab, asked: Iterable[Asked]) -> None:
    for change in asked:
        if change.provider != "gitlab":
            continue
        project = gitlab.projects.get(change.project_id)
        if project is None:
            continue
        match change.rule_type:
            case "gitlab.project.visibility":
                project.visibility = "private"
            case "gitlab.branch.default_protected":
                project.protected = True
            case "gitlab.project.merge_request_approvals":
                project.approvals_required = max(project.approvals_required, 2)
                project.author_approval = False
                project.committer_approval = False
                project.reset_on_push = True
            case "gitlab.project.privileged_members":
                project.maintainers = project.maintainers[:2]
                project.blocked = ()
            case "gitlab.project.access_tokens":
                project.token_lifetime_days = 90
            case "gitlab.group.two_factor_required":
                groups = _ancestors(project.path)
                for group in gitlab.groups:
                    if group["full_path"] in groups:
                        group["tfa"] = True
                        group["grace"] = min(group["grace"], 24)


def _make_fixes(db: Session, gitlab: FictionalGitLab) -> None:
    """Make in GitLab what each item marked *Done in GitLab* asked for."""
    for check in db.scalars(select(GitLabFixCheck).order_by(GitLabFixCheck.id)):
        username = db.scalar(
            select(PersonIdentity.username).where(
                PersonIdentity.person_id == check.person_id,
                PersonIdentity.instance_id == check.instance_id,
            )
        )
        kind, _, rest = check.fix_key.partition(":")
        if kind == "missing" and username:
            gitlab.filled.add((username, date.fromisoformat(rest)))
        elif kind == "correction" and username:
            correction = db.get(GitLabTimeCorrection, int(rest))
            project = db.get(GitLabProject, correction.project_id) if correction else None
            if correction and project:
                key = (
                    username,
                    project.gitlab_id,
                    correction.item_kind,
                    correction.item_iid,
                    correction.work_date,
                )
                gitlab.corrected[key] = correction.minutes
        elif kind == "label":
            project_id, _, iid = rest.partition(":issue:")
            project = db.get(GitLabProject, int(project_id)) if iid else None
            fictional = gitlab.projects.get(project.gitlab_id) if project else None
            for issue in fictional.issues if fictional else []:
                if issue["iid"] == int(iid) and FIX_LABEL not in issue["labels"]:
                    issue["labels"] = [*issue["labels"], FIX_LABEL]


def _make_github(github: FictionalGitHub, asked: Iterable[Asked]) -> None:
    for change in asked:
        if change.provider != "github":
            continue
        repo = github.repos.get(change.path.rsplit("/", 1)[-1])
        if repo is None:
            continue
        match change.rule_type:
            case "gitlab.project.visibility":
                repo.visibility = "private"
            case "gitlab.branch.default_protected":
                repo.protected_reviews = repo.protected_reviews or 1
            case "github.repository.security_features":
                repo.secret_scanning = True
                repo.push_protection = True
                repo.dependabot = True


def providers(db: Session) -> tuple[FictionalGitLab, FictionalGitHub]:
    """The fictional providers as on the seed day (seeded data is dated from it), changes made."""
    seeded = db.scalar(select(func.min(GitLabInstance.created_at)))
    when = (seeded or datetime.now(UTC)).astimezone(UTC)
    gitlab, github = FictionalGitLab(when), FictionalGitHub(when)
    asked = asked_changes(db)
    _make_gitlab(gitlab, asked)
    _make_fixes(db, gitlab)
    _make_github(github, asked)
    return gitlab, github


def handlers() -> dict[str, Handler]:
    """Collection handlers reading the fictional providers, rebuilt for each job."""
    from baluarte.sandbox.seed import handlers as seeded_handlers

    def fictional(kind: str) -> Handler:
        def handle(job: ClaimedJob, engine: Engine) -> None:
            with Session(engine) as db:
                gitlab, github = providers(db)
            # Bitbucket is read only: no request changes it.
            seeded_handlers(gitlab, github, FictionalBitbucket(github.now))[kind](job, engine)

        return handle

    return {kind: fictional(kind) for kind in COLLECT_KINDS}


def collect(db: Session, minute: str) -> list[int]:
    """Queue collection of every sandbox connection; requests in the same minute share jobs."""
    job_ids: list[int] = []
    for row in db.scalars(
        select(GitLabInstance)
        .where(GitLabInstance.removed_at.is_(None))
        .order_by(GitLabInstance.id)
    ):
        kinds = collection_kinds(row.provider)
        job_ids += [
            queue.enqueue(
                db,
                kind,
                f"{kind}:sandbox-collect-{row.id}:{minute}",
                connections.payload_for(row.id),
                max_attempts=3,
            )
            for kind in kinds
        ]
    return job_ids
