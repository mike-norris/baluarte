"""Which projects a draft baseline would fail, judged now against the collected data. Read-only.

The draft is never saved: its rules run through the same evaluators as a saved version
(:func:`baluarte.policy.evaluation.project.evaluate_rules`) for each active, unarchived, monitored
project its scope covers, as if it were applied to the whole connection. Exceptions belong to
saved rules, so none apply. At most ``MAX_PROJECTS`` projects are judged, by path.
"""

from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from baluarte.db.models import GitLabInstance, GitLabProject
from baluarte.policy.assignments import in_scope
from baluarte.policy.evaluation.model import PolicyRef, RuleResult
from baluarte.policy.evaluation.project import (
    capability_statuses,
    collection_contexts,
    evaluate_rules,
)
from baluarte.policy.loader import ParsedPolicy
from baluarte.scope.exclusions import coverage
from baluarte.workspaces import settings_of

MAX_PROJECTS = 500
MAX_LISTED = 100

Verdict = Literal["fail", "unknown", "pass"]


@dataclass(frozen=True)
class Failing:
    gitlab_id: int
    path: str
    rule_ids: list[str]


@dataclass
class RuleTally:
    rule_id: str
    fail: int = 0
    unknown: int = 0
    passed: int = 0


@dataclass
class Preview:
    evaluated_at: datetime
    # Projects the scope covers, and how many of them were judged.
    in_scope: int
    judged: int
    by_verdict: dict[Verdict, int]
    rules: list[RuleTally]
    # By path; at most MAX_LISTED.
    failing: list[Failing]


def _verdict(results: list[RuleResult]) -> Verdict:
    outcomes = {r.outcome for r in results}
    if "fail" in outcomes:
        return "fail"
    if outcomes & {"unknown", "unsupported"}:
        return "unknown"
    return "pass"


def preview(db: Session, instance: GitLabInstance, parsed: ParsedPolicy) -> Preview:
    spec = parsed.document.spec
    ref = PolicyRef(policy_id=0, name=parsed.name, version=0, yaml_digest=parsed.digest)
    in_force = [(ref, spec.rules)]
    excluded = coverage(db, instance.id)
    projects = [
        row
        for row in db.scalars(
            select(GitLabProject)
            .where(
                GitLabProject.instance_id == instance.id,
                GitLabProject.state == "active",
                GitLabProject.archived.is_(False),
            )
            .order_by(GitLabProject.path_with_namespace)
        )
        if excluded.of(row) is None
        and in_scope(spec.scope.groups, row.path_with_namespace.rsplit("/", 1)[0])
    ]
    collections = collection_contexts(db, instance.id, settings_of(instance))
    capabilities = capability_statuses(db, instance.id)
    evaluated_at: datetime = db.execute(select(func.now())).scalar_one()
    tallies = {rule.id: RuleTally(rule.id) for rule in spec.rules}
    verdicts: Counter[Verdict] = Counter()
    failing: list[Failing] = []
    judged = projects[:MAX_PROJECTS]
    for project in judged:
        results = evaluate_rules(
            db,
            project,
            # The draft is judged as if it applied to every project in scope, so no nearer
            # baseline can apply and groups that could not be followed don't matter.
            "complete",
            in_force,
            collections,
            capabilities,
            evaluated_at,
            instance.provider,
        )
        for result in results:
            tally = tallies[result.rule_id]
            if result.outcome == "fail":
                tally.fail += 1
            elif result.outcome == "pass":
                tally.passed += 1
            else:
                tally.unknown += 1
        verdict = _verdict(results)
        verdicts[verdict] += 1
        if verdict == "fail" and len(failing) < MAX_LISTED:
            failing.append(
                Failing(
                    gitlab_id=project.gitlab_id,
                    path=project.path_with_namespace,
                    rule_ids=[r.rule_id for r in results if r.outcome == "fail"],
                )
            )
    return Preview(
        evaluated_at=evaluated_at,
        in_scope=len(projects),
        judged=len(judged),
        by_verdict={v: verdicts[v] for v in ("fail", "unknown", "pass")},
        rules=list(tallies.values()),
        failing=failing,
    )
