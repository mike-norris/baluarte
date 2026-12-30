"""Storing evaluation results and following findings (BAL-021).

A ``pass`` or ``fail`` is stored only when backed by the project's latest observation whose digest
and payload still match the value judged; otherwise it is stored as ``unknown``, so no compliance
claim rests on missing or altered evidence.

Findings follow a rule for a project by policy name, across versions. ``unknown`` and
``unsupported`` never open or resolve a finding. A rule that no longer applies resolves its
finding only when policy resolution was complete, since a gap in the group chain could hide the
policy. Once no exception is in force (BAL-033), an ``unknown`` result reopens an excepted
finding: a waived failure that can no longer be checked is not compliant.
"""

import logging
from collections import Counter
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any, Literal

from sqlalchemy import ColumnElement, func, select
from sqlalchemy.orm import Session

from baluarte.audit import details_digest
from baluarte.changes import post_merge
from baluarte.db.models import (
    ChangeRecord,
    Evaluation,
    Finding,
    GitLabGroup,
    GitLabProject,
    Observation,
    PolicyException,
)
from baluarte.evidence.observations import verify
from baluarte.integrations.bitbucket.discovery import (
    REPOSITORY_SOURCES as BITBUCKET_REPOSITORY_SOURCES,
)
from baluarte.integrations.bitbucket.settings import BRANCH_SOURCE as BITBUCKET_BRANCH_SOURCE
from baluarte.integrations.bitbucket.settings import MEMBERS_SOURCE as BITBUCKET_MEMBERS_SOURCE
from baluarte.integrations.github.branches import BRANCH_SOURCE as GITHUB_BRANCH_SOURCE
from baluarte.integrations.github.discovery import ORG_SOURCE as GITHUB_ORG_SOURCE
from baluarte.integrations.github.discovery import REPOSITORY_SOURCES as GITHUB_REPOSITORY_SOURCES
from baluarte.integrations.github.repositories import LABELS_SOURCE as GITHUB_LABELS_SOURCE
from baluarte.integrations.github.repositories import MEMBERS_SOURCE as GITHUB_MEMBERS_SOURCE
from baluarte.integrations.github.repositories import SECURITY_SOURCE as GITHUB_SECURITY_SOURCE
from baluarte.integrations.gitlab.branches import PROTECTION_SOURCE
from baluarte.integrations.gitlab.changes import CHANGE_READ_SOURCE, parse_time
from baluarte.integrations.gitlab.labels import PROJECT_SOURCE as LABELS_SOURCE
from baluarte.integrations.gitlab.projects import PROJECT_SOURCES
from baluarte.integrations.gitlab.release_protections import RELEASE_PROTECTION_SOURCE
from baluarte.integrations.gitlab.security_policies import PROJECT_SOURCE as SECURITY_POLICY_SOURCE
from baluarte.policy import deadlines
from baluarte.policy.assignments import Resolution
from baluarte.policy.evaluation import changes as change_rules
from baluarte.policy.evaluation import labels as label_rules
from baluarte.policy.evaluation.access import ACCESS_SOURCES
from baluarte.policy.evaluation.bitbucket import VISIBILITY_SOURCE as BITBUCKET_VISIBILITY_SOURCE
from baluarte.policy.evaluation.deployments import value_of as triggerer_value
from baluarte.policy.evaluation.engine import ChangeEntry
from baluarte.policy.evaluation.github import VISIBILITY_SOURCE as GITHUB_VISIBILITY_SOURCE
from baluarte.policy.evaluation.model import RuleResult, UnknownReason
from baluarte.policy.evaluation.security_policy import summarize
from baluarte.policy.exceptions import active_for_project

logger = logging.getLogger(__name__)

# Sources of the project's own fields (listing and lookup), from discovery.
INVENTORY_SOURCES: tuple[str, ...] = tuple(PROJECT_SOURCES)


def _whole(payload: dict[str, Any], result: RuleResult) -> Any:
    return payload


def _visibility(payload: dict[str, Any], result: RuleResult) -> Any:
    return payload.get("visibility")


def _security_policies(payload: dict[str, Any], result: RuleResult) -> Any:
    # The judged value is a summary of the payload; rebuild it the same way.
    return summarize(result.rule_type, result.target.path, payload)


@dataclass(frozen=True)
class Evidence:
    """Which observations can back a result, and how to read the judged value from one."""

    sources: tuple[str, ...]
    # The value in an observation's payload, compared with the judged value. None when it is
    # not known, so a pass or fail cannot be backed.
    value: Callable[[dict[str, Any], RuleResult], Any] | None
    # Observation statuses that can back a value. A security policy observation is "partial"
    # when some other policy type was not read in full; the rule's own type is checked when it
    # is judged and again when its value is rebuilt here.
    statuses: tuple[str, ...] = ("ok",)
    # Whose observation it is: the project's own, or (GitHub) its organization's.
    target: Literal["project", "organization"] = "project"


# Evidence by result ``source``. A rule type whose value lives elsewhere either adds an entry
# here or sets ``RuleResult.observation_source`` (its value is then the whole payload).
EVIDENCE: Mapping[str, Evidence] = {
    "gitlab_project.visibility": Evidence(INVENTORY_SOURCES, _visibility),
    # The default-branch protection rule judges the protection observation's payload itself.
    PROTECTION_SOURCE: Evidence((PROTECTION_SOURCE,), _whole),
    # Both GitLab security policy rules judge a summary of the project's policy observation.
    SECURITY_POLICY_SOURCE: Evidence(
        (SECURITY_POLICY_SOURCE,), _security_policies, ("ok", "partial")
    ),
    # The access-control rules each judge one observation's payload itself.
    **{source: Evidence((source,), _whole) for source in ACCESS_SOURCES},
    # GitHub: the repository as listed, its default-branch settings, its organization.
    GITHUB_VISIBILITY_SOURCE: Evidence(GITHUB_REPOSITORY_SOURCES, _visibility),
    GITHUB_SECURITY_SOURCE: Evidence((GITHUB_SECURITY_SOURCE,), _whole),
    GITHUB_MEMBERS_SOURCE: Evidence((GITHUB_MEMBERS_SOURCE,), _whole),
    GITHUB_BRANCH_SOURCE: Evidence((GITHUB_BRANCH_SOURCE,), _whole),
    GITHUB_ORG_SOURCE: Evidence((GITHUB_ORG_SOURCE,), _whole, target="organization"),
    # Bitbucket: the repository as listed, its branch restrictions, its permissions.
    BITBUCKET_VISIBILITY_SOURCE: Evidence(BITBUCKET_REPOSITORY_SOURCES, _visibility),
    BITBUCKET_BRANCH_SOURCE: Evidence((BITBUCKET_BRANCH_SOURCE,), _whole),
    BITBUCKET_MEMBERS_SOURCE: Evidence((BITBUCKET_MEMBERS_SOURCE,), _whole),
    # The pipeline-triggerer approval setting, one part of the release protections; the
    # observation is "partial" when another part was not read.
    RELEASE_PROTECTION_SOURCE: Evidence(
        (RELEASE_PROTECTION_SOURCE,),
        lambda payload, _result: triggerer_value(payload),
        ("ok", "partial"),
    ),
}


# The change rules judge many change observations, read with the project's change-read
# observation; ``backed_by_changes`` checks them.
CHANGE_EVIDENCE = Evidence((CHANGE_READ_SOURCE,), None, ("ok", "partial"))


# The label rule judges the label observations of the project and the groups above it, read with
# the project's own label observation; ``backed_by_labels`` checks them.
LABEL_EVIDENCE = Evidence((LABELS_SOURCE, GITHUB_LABELS_SOURCE), None)


def evidence_for(result: RuleResult) -> Evidence:
    if result.rule_type in change_rules.CHANGE_RULE_TYPES:
        return CHANGE_EVIDENCE
    if result.rule_type == label_rules.RULE_TYPE:
        return LABEL_EVIDENCE
    found = EVIDENCE.get(result.source)
    if found is not None:
        return found
    if result.observation_source is not None:
        return Evidence((result.observation_source,), _whole)
    # An unknown source: link the project's own observation, but nothing says where its value
    # is, so a pass or fail is stored as unknown.
    return Evidence(INVENTORY_SOURCES, None)


@dataclass
class Tally:
    """Counts for an evaluation run."""

    outcomes: Counter[str] = field(default_factory=Counter)
    findings: Counter[str] = field(default_factory=Counter)

    def counts(self) -> dict[str, Any]:
        return {"outcomes": dict(self.outcomes), "findings": dict(self.findings)}


def _latest_observation(
    db: Session, instance_id: int, project: GitLabProject, evidence: Evidence
) -> Observation | None:
    if evidence.target == "organization":
        organization = db.scalars(
            select(GitLabGroup.id).where(
                GitLabGroup.instance_id == instance_id,
                GitLabGroup.gitlab_id == project.namespace_gitlab_id,
            )
        ).first()
        if organization is None:
            return None
        target: ColumnElement[bool] = Observation.group_id == organization
    else:
        target = Observation.project_id == project.id
    return db.scalars(
        select(Observation)
        .where(
            Observation.instance_id == instance_id,
            target,
            Observation.source.in_(evidence.sources),
        )
        # A failed read (GitLab unreachable or erroring) does not hide the last good one.
        .order_by(
            (Observation.collection_status == "failed").asc(),
            Observation.collected_at.desc(),
            Observation.id.desc(),
        )
        .limit(1)
    ).first()


def _unbacked(result: RuleResult, reason: UnknownReason, text: str) -> RuleResult:
    return result.model_copy(
        update={
            "outcome": "unknown",
            "observed": None,
            "observed_at": None,
            "unknown_reasons": (reason,),
            "reason": text,
        }
    )


def backed(result: RuleResult, evidence: Evidence, observation: Observation | None) -> RuleResult:
    """The result, or ``unknown`` when a pass or fail is not supported by the observation."""
    if result.outcome not in ("pass", "fail"):
        return result
    path = result.target.path
    if (
        observation is None
        or observation.collection_status not in evidence.statuses
        or observation.payload is None
    ):
        return _unbacked(
            result,
            "evidence_missing",
            f"No stored observation of project {path} backs this value; it will be evaluated "
            "again after the next project discovery records one.",
        )
    if not verify(observation):
        # The row was changed after it was written (the trigger forbids UPDATE, so only a
        # privileged change can do this). Never let it back a compliance claim.
        logger.warning(
            "observation %s fails its digest check; result for %s stored as unknown",
            observation.id,
            path,
        )
        return _unbacked(
            result,
            "evidence_digest_mismatch",
            f"The stored observation of project {path} fails its integrity check (its SHA-256 "
            "digest does not match its payload), so it cannot back this value.",
        )
    if evidence is CHANGE_EVIDENCE or evidence is LABEL_EVIDENCE:
        # Its value is checked against many observations (``backed_by_changes``,
        # ``backed_by_labels``).
        return result
    if evidence.value is None or evidence.value(observation.payload, result) != result.observed:
        return _unbacked(
            result,
            "evidence_mismatch",
            f"The latest stored observation of project {path} does not match the inventory, "
            "so the value cannot be backed by evidence.",
        )
    return result


def combined_digest(observations: Sequence[Observation]) -> str:
    """SHA-256 of the canonical JSON of ``[[id, payload_digest], ...]`` in ID order: one value that
    changes if any observation a result rests on is swapped, added, dropped or altered."""
    return details_digest(
        {
            "observations": [
                [o.id, o.payload_digest] for o in sorted(observations, key=lambda o: o.id)
            ]
        }
    )


@dataclass(frozen=True)
class ManyEvidence:
    """The change observations a change-rule result rests on, and their combined digest."""

    observation_ids: list[int]
    digest: str


def backed_by_changes(
    db: Session, project_id: int, result: RuleResult, read: Observation | None
) -> tuple[RuleResult, ManyEvidence | None]:
    """A change-rule result, or ``unknown`` when the stored observations do not support it.

    The read observation must back it like any single observation; then every change in the
    window is read again from the store, each observation's digest is checked, and the observed
    value is rebuilt from them and compared with the one judged.
    """
    result = backed(result, CHANGE_EVIDENCE, read)
    if result.outcome not in ("pass", "fail") or read is None or read.payload is None:
        return result, None
    observed = result.observed
    start, end = parse_time(observed.get("from")), parse_time(observed.get("to"))
    if start is None or end is None:
        return _unbacked(
            result, "evidence_mismatch", "The judged window of changes was not recorded."
        ), None
    rows = db.execute(
        select(ChangeRecord.id, ChangeRecord.kind, ChangeRecord.changed_at, Observation)
        .join(Observation, Observation.id == ChangeRecord.observation_id)
        .where(
            ChangeRecord.project_id == project_id,
            ChangeRecord.changed_at >= end - timedelta(days=change_rules.MAX_WINDOW_DAYS),
            ChangeRecord.changed_at <= end,
        )
        .order_by(ChangeRecord.changed_at, ChangeRecord.id)
    ).all()
    observations = {row[3].id: row[3] for row in rows}
    entries = post_merge.with_reviews(
        db,
        [
            ChangeEntry(change_id, kind, changed_at, o.id, o.payload_digest, o.payload)
            for change_id, kind, changed_at, o in rows
        ],
        end,
    )
    used = change_rules.evidence_entries(result.rule_type, read.payload, entries, (start, end))
    path = result.target.path
    altered = [
        entry.observation_id for entry in used if not verify(observations[entry.observation_id])
    ]
    if altered:
        logger.warning(
            "change observations %s fail their digest check; result for %s stored as unknown",
            altered[:10],
            path,
        )
        return _unbacked(
            result,
            "evidence_digest_mismatch",
            f"{len(altered)} stored change observations of project {path} fail their integrity "
            "check, so they cannot back this value.",
        ), None
    # Observed facts beyond the changes, which the release and activity rules also judge.
    extra: dict[str, Any] | None = None
    extra_observation: Observation | None = None
    if result.rule_type == change_rules.ACTIVE_RULE_TYPE:
        # The privileged members are an observation of their own, named in the value.
        members_id = observed.get("members_observation_id")
        extra_observation = db.get(Observation, members_id) if isinstance(members_id, int) else None
        if (
            extra_observation is None
            or extra_observation.project_id != project_id
            or not verify(extra_observation)
        ):
            return _unbacked(
                result,
                "evidence_digest_mismatch",
                f"The privileged members observation of project {path} is missing or fails its "
                "integrity check, so it cannot back this value.",
            ), None
        extra = {"members": extra_observation.payload, "members_observation_id": members_id}
    if result.rule_type == change_rules.RELEASE_RULE_TYPE:
        # The practice is recorded in the value; the protections are an observation of their own.
        protections_id = observed.get("protections_observation_id")
        if protections_id is not None:
            extra_observation = db.get(Observation, protections_id)
            if (
                extra_observation is None
                or extra_observation.project_id != project_id
                or not verify(extra_observation)
            ):
                return _unbacked(
                    result,
                    "evidence_digest_mismatch",
                    f"The release protections observation of project {path} is missing or fails "
                    "its integrity check, so it cannot back this value.",
                ), None
        extra = {
            "practice": observed.get("practice"),
            "protections": extra_observation.payload if extra_observation is not None else None,
            "protections_observation_id": protections_id,
        }
    try:
        rebuilt = change_rules.summarise(
            result.rule_type, result.expected, read.payload, entries, (start, end), extra
        )
    except ValueError:
        rebuilt = None
    if rebuilt != observed:
        return _unbacked(
            result,
            "evidence_mismatch",
            f"The stored change observations of project {path} do not match the judged value.",
        ), None
    chosen = [observations[entry.observation_id] for entry in used]
    if extra_observation is not None:
        chosen.append(extra_observation)
    return result, ManyEvidence([o.id for o in chosen], combined_digest(chosen))


def backed_by_labels(
    db: Session, result: RuleResult, read: Observation | None
) -> tuple[RuleResult, ManyEvidence | None]:
    """A label-rule result, or ``unknown`` when its label observations do not support it.

    The project's own label observation must back it like any single observation; then every
    label observation the drift was computed from must still be stored with the digest judged,
    and pass its integrity check.
    """
    result = backed(result, LABEL_EVIDENCE, read)
    if result.outcome not in ("pass", "fail"):
        return result, None
    listed = [(int(pair[0]), pair[1]) for pair in result.observed.get("observations", [])]
    if not listed:
        return result, None
    rows = {
        row.id: row
        for row in db.scalars(
            select(Observation).where(Observation.id.in_([obs_id for obs_id, _ in listed]))
        )
    }
    path = result.target.path
    for obs_id, digest in listed:
        row = rows.get(obs_id)
        if row is None or row.payload_digest != digest:
            return _unbacked(
                result,
                "evidence_mismatch",
                f"The label observations judged for project {path} are no longer stored as "
                "they were judged.",
            ), None
        if not verify(row):
            logger.warning(
                "label observation %s fails its digest check; result for %s stored as unknown",
                obs_id,
                path,
            )
            return _unbacked(
                result,
                "evidence_digest_mismatch",
                f"A stored label observation of project {path} fails its integrity check, so it "
                "cannot back this value.",
            ), None
    chosen = [rows[obs_id] for obs_id, _ in listed]
    return result, ManyEvidence(
        [o.id for o in sorted(chosen, key=lambda o: o.id)], combined_digest(chosen)
    )


def excepted(result: RuleResult, exception: PolicyException | None) -> RuleResult:
    """A backed ``fail`` waived by ``exception``; every other result unchanged."""
    if result.outcome != "fail" or exception is None:
        return result
    until = exception.expires_at.strftime("%Y-%m-%d %H:%M UTC")
    return result.model_copy(
        update={
            "outcome": "excepted",
            "reason": f"{result.reason} Waived by approved exception {exception.id} until {until}.",
        }
    )


def _row(
    instance_id: int,
    project: GitLabProject,
    result: RuleResult,
    observation: Observation | None,
    run_id: int | None,
    exception_id: int | None,
    many: "ManyEvidence | None" = None,
) -> Evaluation:
    return Evaluation(
        instance_id=instance_id,
        project_id=project.id,
        evaluation_run_id=run_id,
        observation_id=observation.id if observation is not None else None,
        policy_id=result.policy.policy_id,
        policy_name=result.policy.name,
        rule_id=result.rule_id,
        rule_type=result.rule_type,
        severity=result.severity,
        outcome=result.outcome,
        reason=result.reason,
        unknown_reasons=list(result.unknown_reasons),
        expected=result.expected,
        observed=result.observed,
        source=result.source,
        observed_at=result.observed_at,
        capability_name=result.capability.name,
        capability_status=result.capability.status,
        collection_kind=result.collection.kind,
        collection_status=result.collection.status,
        collection_last_success_at=result.collection.last_success_at,
        ancestry=result.ancestry,
        exception_id=exception_id,
        evaluated_at=result.evaluated_at,
        observation_ids=many.observation_ids if many is not None else None,
        evidence_digest=many.digest if many is not None else None,
    )


def _follow(
    db: Session,
    project: GitLabProject,
    row: Evaluation,
    in_force: set[int],
    tally: Tally,
    defaults: deadlines.FindingDeadlines,
) -> None:
    finding = db.scalars(
        select(Finding)
        .where(
            Finding.project_id == project.id,
            Finding.policy_name == row.policy_name,
            Finding.rule_id == row.rule_id,
        )
        .with_for_update()
    ).first()
    if finding is None:
        if row.outcome in ("fail", "excepted"):
            excepted = row.outcome == "excepted"
            opened = Finding(
                project_id=project.id,
                policy_id=row.policy_id,
                policy_name=row.policy_name,
                rule_id=row.rule_id,
                latest_evaluation_id=row.id,
                latest_outcome=row.outcome,
                severity=row.severity,
                state="excepted" if excepted else "open",
                exception_id=row.exception_id,
                first_seen_at=row.evaluated_at,
                last_seen_at=row.evaluated_at,
            )
            deadlines.start(opened, row.evaluated_at, defaults)
            db.add(opened)
            tally.findings["excepted" if excepted else "opened"] += 1
        return
    finding.policy_id = row.policy_id
    finding.latest_evaluation_id = row.id
    finding.latest_outcome = row.outcome
    if row.outcome == "excepted":
        if finding.state != "excepted":
            tally.findings["excepted"] += 1
        reopened = finding.state == "resolved"
        finding.state = "excepted"
        finding.exception_id = row.exception_id
        _severity(finding, row.severity, defaults)
        if reopened:
            deadlines.start(finding, row.evaluated_at, defaults)
        finding.last_seen_at = row.evaluated_at
        finding.resolved_at = None
        finding.resolution = None
        return
    if finding.state == "excepted":
        if row.outcome in ("unknown", "unsupported") and finding.exception_id in in_force:
            # Still waived; the next decided result settles it.
            return
        # The exception ended (or the rule now passes): follow the finding as an open one.
        finding.state = "open"
        finding.exception_id = None
        tally.findings["exception_ended"] += 1
    if row.outcome == "fail":
        _severity(finding, row.severity, defaults)
        finding.last_seen_at = row.evaluated_at
        if finding.state == "resolved":
            finding.state = "open"
            finding.resolved_at = None
            finding.resolution = None
            deadlines.start(finding, row.evaluated_at, defaults)
            tally.findings["reopened"] += 1
    elif row.outcome == "pass" and finding.state == "open":
        finding.state = "resolved"
        finding.resolved_at = row.evaluated_at
        finding.resolution = "passed"
        tally.findings["resolved"] += 1


def _severity(finding: Finding, severity: str, defaults: deadlines.FindingDeadlines) -> None:
    if finding.severity != severity:
        finding.severity = severity
        deadlines.severity_changed(finding, defaults)


def _resolve_all(
    db: Session,
    project: GitLabProject,
    resolution: str,
    tally: Tally,
    keep: Collection[tuple[str, str]] = (),
) -> None:
    """Resolve the project's open and excepted findings, except those in ``keep``."""
    open_findings = db.scalars(
        select(Finding)
        .where(Finding.project_id == project.id, Finding.state.in_(("open", "excepted")))
        .with_for_update()
    ).all()
    stale = [f for f in open_findings if (f.policy_name, f.rule_id) not in keep]
    if not stale:
        return
    now = db.execute(select(func.now())).scalar_one()
    for finding in stale:
        finding.exception_id = None
        finding.state = "resolved"
        finding.resolved_at = now
        finding.resolution = resolution
        tally.findings[resolution] += 1


def _close_inapplicable(
    db: Session, project: GitLabProject, applied: set[tuple[str, str]], tally: Tally
) -> None:
    _resolve_all(db, project, "no_longer_applies", tally, keep=applied)


def close_archived(db: Session, project: GitLabProject, tally: Tally) -> None:
    """An archived project is not evaluated: resolve its open and excepted findings.

    No evaluation rows are written. If the project is unarchived, the next evaluation judges it
    again and a ``fail`` reopens the finding. The caller commits.
    """
    _resolve_all(db, project, "project_archived", tally)


def close_excluded(db: Session, project: GitLabProject, tally: Tally) -> None:
    """A project out of monitoring is not evaluated: resolve its open and excepted findings.

    Like :func:`close_archived`: when it is included again, the next evaluation judges it and a
    ``fail`` reopens the finding. The caller commits.
    """
    _resolve_all(db, project, "project_excluded", tally)


def close_removed(db: Session, project: GitLabProject, tally: Tally) -> None:
    """A project its provider no longer returns: resolve its open and excepted findings.

    Like :func:`close_archived`: if the project is found again, the next evaluation judges it and
    a ``fail`` reopens the finding. The caller commits.
    """
    _resolve_all(db, project, "project_removed", tally)


def store_project(
    db: Session,
    instance_id: int,
    project: GitLabProject,
    resolution: Resolution,
    results: Sequence[RuleResult],
    run_id: int | None,
    tally: Tally,
) -> list[Evaluation]:
    """Store a project's results and update its findings. The caller commits."""
    observations: dict[tuple[str, tuple[str, ...]], Observation | None] = {}
    exceptions = active_for_project(db, project.id)
    in_force = {exception.id for exception in exceptions.values()}
    defaults = deadlines.load(db)
    rows: list[Evaluation] = []
    for result in results:
        evidence = evidence_for(result)
        key = (evidence.target, evidence.sources)
        if key not in observations:
            observations[key] = _latest_observation(db, instance_id, project, evidence)
        observation = observations[key]
        many: ManyEvidence | None = None
        if evidence is CHANGE_EVIDENCE:
            result, many = backed_by_changes(db, project.id, result, observation)
        elif evidence is LABEL_EVIDENCE:
            result, many = backed_by_labels(db, result, observation)
        else:
            result = backed(result, evidence, observation)
        exception = exceptions.get((result.policy.name, result.rule_id))
        result = excepted(result, exception)
        exception_id = exception.id if result.outcome == "excepted" and exception else None
        row = _row(instance_id, project, result, observation, run_id, exception_id, many)
        db.add(row)
        db.flush()
        _follow(db, project, row, in_force, tally, defaults)
        tally.outcomes[row.outcome] += 1
        rows.append(row)
    if resolution.ancestry == "complete":
        _close_inapplicable(db, project, {(row.policy_name, row.rule_id) for row in rows}, tally)
    return rows
