"""How the shared rule types are judged on Bitbucket Cloud (docs/BITBUCKET_INTEGRATION.md).

A rule type or setting Bitbucket has no equivalent for is ``unsupported``, never ``pass``.

- Default branch protection: a push, merge, force-push or deletion restriction on the default
  branch. Bitbucket enforces these on every plan.
- Approvals: merge checks block a merge only on a paid plan with *Prevent a merge with unresolved
  merge checks* on. Bitbucket does not report the plan, so the rule is ``unsupported`` until an
  administrator acknowledges the workspace is on a paid plan. Bitbucket lets an author approve
  their own pull request and has no committer or per-pull-request override setting, so those
  flags are ``unsupported``.
- Privileged members: members with the repository ``admin`` permission. Bitbucket does not report
  whether an account is active.
- Two-factor: Bitbucket does not report whether members use two-step verification, and only its
  enterprise plans can require it.
"""

from dataclasses import replace
from typing import Any

from baluarte.integrations.bitbucket.settings import BRANCH_SOURCE, MEMBERS_SOURCE
from baluarte.policy.evaluation.access import (
    MERGE_REQUEST_APPROVALS,
    PRIVILEGED_MEMBERS,
    TWO_FACTOR_REQUIRED,
)
from baluarte.policy.evaluation.changes import (
    CHANGE_DEPLOYED_AFTER_REVIEW,
    CHANGE_PIPELINE_PASSED,
    CHANGE_REVIEWED,
    PRIVILEGED_ACTIVE,
)
from baluarte.policy.evaluation.default_branch import DEFAULT_BRANCH_PROTECTED
from baluarte.policy.evaluation.engine import ProjectFacts, ProjectObservation, RuleEvaluator
from baluarte.policy.evaluation.github import not_on
from baluarte.policy.evaluation.visibility import VISIBILITY
from baluarte.policy.schema import (
    ChangePipelinePassedRule,
    MergeRequestApprovalsRule,
    PrivilegedMembersRule,
    Rule,
)

BRANCH_CAPABILITY = "branch_restrictions.read"
MEMBERS_CAPABILITY = "permissions.read"
# The repository's visibility, as listed or looked up (``discovery.REPOSITORY_SOURCES``).
VISIBILITY_SOURCE = "bitbucket_repository.visibility"
_NO_EQUIVALENT = {
    "forbid_author_approval": "authors cannot approve their own pull requests",
    "forbid_committer_approval": "committers cannot approve",
    "forbid_override": "approval rules cannot be changed per pull request",
}
FREE_PLAN = (
    "Bitbucket Free does not enforce merge checks, so required approvals only warn and never "
    "block a merge. If the workspace is on a paid plan, an administrator can acknowledge it on "
    "the Connections page."
)


def _observation(project: ProjectFacts, source: str) -> ProjectObservation | None:
    return project.bitbucket.get(source)


def _read_at(source: str) -> Any:
    def observed_at(project: ProjectFacts) -> Any:
        observation = _observation(project, source)
        return observation.collected_at if observation is not None else project.last_seen_at

    return observed_at


def _not_read(project: ProjectFacts, source: str, what: str) -> str | None:
    observation = _observation(project, source)
    if observation is None:
        return f"The {what} of repository {project.path} have not been read yet."
    if observation.status != "ok":
        detail = f": {observation.error}" if observation.error else ""
        return (
            f"The {what} of repository {project.path} could not be read "
            f"({observation.status}){detail}."
        )
    return None


# Default branch -------------------------------------------------------------------------------


def _branch(project: ProjectFacts) -> dict[str, Any] | None:
    observation = _observation(project, BRANCH_SOURCE)
    if project.default_branch is None or observation is None or observation.status != "ok":
        return None
    payload = observation.payload
    if payload is None or payload.get("branch") != project.default_branch:
        return None
    if not isinstance(payload.get("protected"), bool):
        return None
    return payload


def _branch_unknown(project: ProjectFacts) -> str:
    if project.default_branch is None:
        return (
            f"Repository {project.path} has no default branch (it is empty), so there is no branch."
        )
    not_read = _not_read(project, BRANCH_SOURCE, "branch restrictions")
    if not_read is not None:
        return not_read
    observation = _observation(project, BRANCH_SOURCE)
    read = ((observation.payload if observation else None) or {}).get("branch")
    return (
        f"The branch restrictions of repository {project.path} were last read for branch {read}, "
        f"but the main branch is now {project.default_branch}; they are read again at the next "
        "collection."
    )


DEFAULT_BRANCH_PROTECTED_BITBUCKET = replace(
    DEFAULT_BRANCH_PROTECTED,
    source=BRANCH_SOURCE,
    capability=BRANCH_CAPABILITY,
    observe=_branch,
    value_unknown=_branch_unknown,
    observed_at=_read_at(BRANCH_SOURCE),
)


# Approvals ------------------------------------------------------------------------------------


def _approvals_rule(rule: Rule) -> MergeRequestApprovalsRule:
    if not isinstance(rule, MergeRequestApprovalsRule):
        raise TypeError(f"not an approvals rule: {rule.type}")
    return rule


def _approvals_unsupported(rule: Rule, project: ProjectFacts) -> str | None:
    if not project.paid_plan:
        return FREE_PLAN
    found = _approvals_rule(rule)
    missing = [wording for flag, wording in _NO_EQUIVALENT.items() if getattr(found, flag)]
    if missing:
        return (
            "Bitbucket has no setting equivalent to the policy's requirement that "
            f"{' and that '.join(missing)}."
        )
    return None


def _plural(count: int) -> str:
    return f"{count} approval" + ("" if count == 1 else "s")


def _approvals_judge(rule: Rule, observed: Any) -> tuple[bool, str]:
    found = _approvals_rule(rule)
    branch = observed["branch"]
    required = observed.get("required_approvals") or 0
    enforced = observed.get("merge_checks_enforced") is True
    problems = []
    if required < found.min_approvals:
        problems.append(
            f"pull requests to {branch} need {_plural(required)}, fewer than the "
            f"{found.min_approvals} required"
        )
    elif not enforced:
        problems.append(
            "merge checks only warn: Prevent a merge with unresolved merge checks is off"
        )
    if found.reset_approvals_on_push and not observed.get("reset_approvals_on_change"):
        problems.append("a change to the pull request does not reset its approvals")
    if problems:
        return False, "Merge checks fall short: " + "; ".join(problems) + "."
    return True, (
        f"Pull requests to {branch} need {_plural(required)} before they can be merged, and the "
        "merge checks meet the policy."
    )


MERGE_REQUEST_APPROVALS_BITBUCKET = replace(
    MERGE_REQUEST_APPROVALS,
    source=BRANCH_SOURCE,
    capability=BRANCH_CAPABILITY,
    observe=_branch,
    judge=_approvals_judge,
    value_unknown=_branch_unknown,
    undecided=lambda _rule, _observed: None,
    unsupported=_approvals_unsupported,
    observed_at=_read_at(BRANCH_SOURCE),
)


# Privileged members ---------------------------------------------------------------------------


def _members(project: ProjectFacts) -> dict[str, Any] | None:
    observation = _observation(project, MEMBERS_SOURCE)
    if observation is None or observation.status != "ok" or observation.payload is None:
        return None
    if not isinstance(observation.payload.get("privileged"), list):
        return None
    return observation.payload


def _members_judge(rule: Rule, observed: Any) -> tuple[bool, str]:
    if not isinstance(rule, PrivilegedMembersRule):
        raise TypeError(f"not a privileged members rule: {rule.type}")
    count = len(observed["privileged"])
    holders = f"{count} member{' holds' if count == 1 else 's hold'} the admin permission"
    if count > rule.max_privileged:
        return False, f"{holders}; the policy allows at most {rule.max_privileged}."
    return True, f"{holders} (at most {rule.max_privileged} allowed)."


def _members_unsupported(rule: Rule, _project: ProjectFacts) -> str | None:
    if isinstance(rule, PrivilegedMembersRule) and rule.forbid_inactive_accounts:
        return "Bitbucket does not report whether a member's account is active."
    return None


PRIVILEGED_MEMBERS_BITBUCKET = replace(
    PRIVILEGED_MEMBERS,
    source=MEMBERS_SOURCE,
    capability=MEMBERS_CAPABILITY,
    observe=_members,
    judge=_members_judge,
    value_unknown=lambda project: (
        _not_read(project, MEMBERS_SOURCE, "permissions")
        or f"Bitbucket did not list the permissions of repository {project.path}."
    ),
    undecided=lambda _rule, _observed: None,
    unsupported=_members_unsupported,
    observed_at=_read_at(MEMBERS_SOURCE),
)


TWO_FACTOR_REQUIRED_BITBUCKET = replace(
    not_on(TWO_FACTOR_REQUIRED, "Bitbucket"),
    unsupported=lambda _rule, _project: (
        "Bitbucket does not report whether members use two-step verification, and only its "
        "enterprise plans can require it."
    ),
)


VISIBILITY_BITBUCKET = replace(
    VISIBILITY,
    source=VISIBILITY_SOURCE,
    value_unknown=lambda project: f"Bitbucket did not report a visibility for {project.path}.",
)


def _no_test_reports(rule: Rule, _project: ProjectFacts) -> str | None:
    if isinstance(rule, ChangePipelinePassedRule) and rule.require_tests:
        return (
            "Baluarte does not read Bitbucket Pipelines test reports, so the policy's requirement "
            "of a clean test report cannot be checked; runs are judged without it when "
            "require_tests is false."
        )
    return None


CHANGE_PIPELINE_PASSED_BITBUCKET = replace(CHANGE_PIPELINE_PASSED, unsupported=_no_test_reports)


EVALUATORS: tuple[RuleEvaluator, ...] = (
    VISIBILITY_BITBUCKET,
    DEFAULT_BRANCH_PROTECTED_BITBUCKET,
    MERGE_REQUEST_APPROVALS_BITBUCKET,
    PRIVILEGED_MEMBERS_BITBUCKET,
    CHANGE_REVIEWED,
    CHANGE_PIPELINE_PASSED_BITBUCKET,
    CHANGE_DEPLOYED_AFTER_REVIEW,
    PRIVILEGED_ACTIVE,
)
# Rule types Bitbucket cannot judge, with the reason why.
UNSUPPORTED: tuple[RuleEvaluator, ...] = (TWO_FACTOR_REQUIRED_BITBUCKET,)
