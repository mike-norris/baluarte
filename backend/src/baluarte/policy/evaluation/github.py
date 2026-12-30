"""How the shared rule types are judged on GitHub (docs/GITHUB_INTEGRATION.md#rule-types).

A rule type or setting GitHub has no equivalent for is ``unsupported``, never ``pass``.

- Approvals: GitHub never lets an author approve their own pull request, so
  ``forbid_author_approval`` always holds; ``forbid_committer_approval`` and ``forbid_override``
  have no equivalent.
- Two-factor: GitHub removes non-compliant members when the requirement is turned on, so
  ``max_grace_hours`` always holds.
- Branch rules are ``unsupported`` where the plan has no branch protection (private repositories
  on GitHub Free).
- Security features GitHub did not report (``security_and_analysis`` needs admin rights) are
  ``unknown``; code scanning without GitHub Advanced Security is ``unsupported``.
- GitHub has no test report API, so ``pipeline_passed`` with ``require_tests`` is ``unsupported``.
- ``gitlab.deployment.triggerer_cannot_approve`` maps to **Prevent self-review** on production
  environments' required reviewers; with no such environment nobody approves a deployment, so the
  rule is ``unsupported`` (docs/RELEASE_GOVERNANCE.md#github).
"""

from dataclasses import replace
from typing import Any

from baluarte.integrations.github.branches import BRANCH_SOURCE
from baluarte.integrations.github.discovery import ORG_SOURCE
from baluarte.integrations.github.repositories import MEMBERS_SOURCE, SECURITY_SOURCE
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
    RELEASE_FOLLOWS_PRACTICE,
)
from baluarte.policy.evaluation.default_branch import DEFAULT_BRANCH_PROTECTED
from baluarte.policy.evaluation.deployments import TRIGGERER_CANNOT_APPROVE
from baluarte.policy.evaluation.deployments import _part as _triggerer_part
from baluarte.policy.evaluation.engine import ProjectFacts, ProjectObservation, RuleEvaluator
from baluarte.policy.evaluation.labels import LABELS_CONSISTENT
from baluarte.policy.evaluation.visibility import VISIBILITY
from baluarte.policy.schema import (
    ChangePipelinePassedRule,
    GitHubSecurityFeaturesRule,
    MergeRequestApprovalsRule,
    PrivilegedMembersRule,
    Rule,
    TwoFactorRequiredRule,
)

PROVIDER = "github"
BRANCH_CAPABILITY = "branch_protection.read"
TWO_FACTOR_CAPABILITY = "org.two_factor"
# Approval flags GitHub has no equivalent for.
_NO_EQUIVALENT = {
    "forbid_committer_approval": "committers cannot approve",
    "forbid_override": "approval rules cannot be changed per pull request",
}


def _branch_observation(project: ProjectFacts) -> ProjectObservation | None:
    return project.github.get(BRANCH_SOURCE)


def _branch(project: ProjectFacts) -> dict[str, Any] | None:
    observation = _branch_observation(project)
    if project.default_branch is None or observation is None or observation.status != "ok":
        return None
    payload = observation.payload
    if payload is None or payload.get("branch") != project.default_branch:
        return None
    if not isinstance(payload.get("protected"), bool):
        return None
    return payload


def _plan_refused(_rule: Rule, project: ProjectFacts) -> str | None:
    observation = _branch_observation(project)
    if observation is not None and observation.status == "unsupported":
        return (
            f"GitHub does not offer branch protection for repository {project.path} on its "
            "plan (private repositories need GitHub Pro, Team or Enterprise)."
        )
    return None


def _branch_unknown(project: ProjectFacts) -> str:
    path = project.path
    observation = _branch_observation(project)
    if project.default_branch is None:
        return f"Repository {path} has no default branch (it is empty), so there is no branch."
    if observation is None:
        return f"The default-branch settings of repository {path} have not been read yet."
    if observation.status != "ok":
        detail = f": {observation.error}" if observation.error else ""
        return (
            f"The default-branch settings of repository {path} could not be read "
            f"({observation.status}){detail}."
        )
    read = (observation.payload or {}).get("branch")
    return (
        f"The settings of repository {path} were last read for branch {read}, but the default "
        f"branch is now {project.default_branch}; they are read again at the next collection."
    )


def _observed_at(project: ProjectFacts) -> Any:
    observation = _branch_observation(project)
    return observation.collected_at if observation is not None else project.last_seen_at


DEFAULT_BRANCH_PROTECTED_GITHUB = replace(
    DEFAULT_BRANCH_PROTECTED,
    source=BRANCH_SOURCE,
    capability=BRANCH_CAPABILITY,
    observe=_branch,
    value_unknown=_branch_unknown,
    unsupported=_plan_refused,
    observed_at=_observed_at,
)


def _review_settings(observed: dict[str, Any]) -> tuple[int, bool]:
    """(required approving reviews, whether a push dismisses stale approvals)."""
    required = 0
    dismiss = False
    classic = observed.get("classic")
    reviews = classic.get("reviews") if isinstance(classic, dict) else None
    if isinstance(reviews, dict):
        count = reviews.get("required_approving_review_count")
        required = max(required, count if isinstance(count, int) else 0)
        dismiss = dismiss or reviews.get("dismiss_stale_reviews") is True
    for rule in observed.get("ruleset_rules", []):
        if not isinstance(rule, dict) or rule.get("type") != "pull_request":
            continue
        parameters = rule.get("parameters") or {}
        count = parameters.get("required_approving_review_count")
        required = max(required, count if isinstance(count, int) else 0)
        dismiss = dismiss or parameters.get("dismiss_stale_reviews_on_push") is True
    return required, dismiss


def _approvals_rule(rule: Rule) -> MergeRequestApprovalsRule:
    if not isinstance(rule, MergeRequestApprovalsRule):
        raise TypeError(f"not an approvals rule: {rule.type}")
    return rule


def _approvals_unsupported(rule: Rule, project: ProjectFacts) -> str | None:
    refused = _plan_refused(rule, project)
    if refused is not None:
        return refused
    found = _approvals_rule(rule)
    missing = [wording for flag, wording in _NO_EQUIVALENT.items() if getattr(found, flag)]
    if missing:
        return (
            "GitHub has no setting equivalent to the policy's requirement that "
            f"{' and that '.join(missing)}."
        )
    return None


def _plural(count: int) -> str:
    return f"{count} approving review" + ("" if count == 1 else "s")


def _approvals_judge(rule: Rule, observed: Any) -> tuple[bool, str]:
    found = _approvals_rule(rule)
    branch = observed["branch"]
    required, dismiss = _review_settings(observed)
    problems = []
    if required < found.min_approvals:
        problems.append(
            f"pull requests to {branch} need {_plural(required)}, fewer than the "
            f"{found.min_approvals} required"
        )
    if found.reset_approvals_on_push and not dismiss:
        problems.append("a new push does not dismiss approving reviews")
    if problems:
        return False, "Review settings fall short: " + "; ".join(problems) + "."
    return True, (
        f"Pull requests to {branch} need {_plural(required)}, and the review settings meet the "
        "policy."
    )


MERGE_REQUEST_APPROVALS_GITHUB = replace(
    MERGE_REQUEST_APPROVALS,
    source=BRANCH_SOURCE,
    capability=BRANCH_CAPABILITY,
    observe=_branch,
    judge=_approvals_judge,
    value_unknown=_branch_unknown,
    undecided=lambda _rule, _observed: None,
    unsupported=_approvals_unsupported,
    observed_at=_observed_at,
)


def _organization(project: ProjectFacts) -> ProjectObservation | None:
    return project.github.get(ORG_SOURCE)


def _two_factor(project: ProjectFacts) -> dict[str, Any] | None:
    observation = _organization(project)
    if observation is None or observation.status != "ok" or observation.payload is None:
        return None
    if not isinstance(observation.payload.get("require_two_factor_authentication"), bool):
        return None
    return observation.payload


def _two_factor_judge(rule: Rule, observed: Any) -> tuple[bool, str]:
    if not isinstance(rule, TwoFactorRequiredRule):
        raise TypeError(f"not a two-factor rule: {rule.type}")
    organization = observed.get("full_path")
    if observed["require_two_factor_authentication"]:
        return True, (
            f"Organization {organization} requires two-factor authentication; GitHub removes "
            "members without it, so there is no grace period."
        )
    return False, f"Organization {organization} does not require two-factor authentication."


def _two_factor_unknown(project: ProjectFacts) -> str:
    observation = _organization(project)
    if observation is None:
        return f"The organization of repository {project.path} has not been read yet."
    if observation.status != "ok":
        return f"The organization of repository {project.path} could not be read."
    return (
        "GitHub did not report whether the organization requires two-factor authentication; it "
        "shows this only to organization owners."
    )


def _organization_at(project: ProjectFacts) -> Any:
    observation = _organization(project)
    return observation.collected_at if observation is not None else project.last_seen_at


TWO_FACTOR_REQUIRED_GITHUB = replace(
    TWO_FACTOR_REQUIRED,
    collection="groups",
    source=ORG_SOURCE,
    capability=TWO_FACTOR_CAPABILITY,
    observe=_two_factor,
    judge=_two_factor_judge,
    value_unknown=_two_factor_unknown,
    unknown_reason=lambda _project: "value_unknown",
    undecided=lambda _rule, _observed: None,
    observed_at=_organization_at,
)

# The repository's visibility, as listed or looked up (``REPOSITORY_SOURCES``).
VISIBILITY_SOURCE = "github_repository.visibility"
VISIBILITY_GITHUB = replace(
    VISIBILITY,
    source=VISIBILITY_SOURCE,
    value_unknown=lambda project: f"GitHub did not report a visibility for {project.path}.",
)

SECURITY_FEATURES_TYPE = "github.repository.security_features"
_FEATURE_NAMES = {
    "secret_scanning": "secret scanning",
    "secret_scanning_push_protection": "secret scanning push protection",
    "dependabot_security_updates": "Dependabot security updates",
    "code_scanning": "code scanning",
}


def _security_rule(rule: Rule) -> GitHubSecurityFeaturesRule:
    if not isinstance(rule, GitHubSecurityFeaturesRule):
        raise TypeError(f"not a security features rule: {rule.type}")
    return rule


def _repository_payload(
    project: ProjectFacts, source: str, key: str, kind: type
) -> dict[str, Any] | None:
    """The payload of a read of ``source`` that succeeded and holds ``key`` as a ``kind``."""
    observation = project.github.get(source)
    if observation is None or observation.status != "ok" or observation.payload is None:
        return None
    if not isinstance(observation.payload.get(key), kind):
        return None
    return observation.payload


def _repository_unknown(project: ProjectFacts, source: str, what: str) -> str:
    observation = project.github.get(source)
    if observation is None:
        return f"The {what} of repository {project.path} have not been read yet."
    detail = f": {observation.error}" if observation.error else ""
    return (
        f"The {what} of repository {project.path} could not be read ({observation.status}){detail}."
    )


def _repository_at(project: ProjectFacts, source: str) -> Any:
    observation = project.github.get(source)
    return observation.collected_at if observation is not None else project.last_seen_at


def _security(project: ProjectFacts) -> dict[str, Any] | None:
    return _repository_payload(project, SECURITY_SOURCE, "features", dict)


def _feature_status(observed: dict[str, Any], feature: str) -> Any:
    return observed["features"].get(feature)


def _security_undecided(rule: Rule, observed: Any) -> str | None:
    unreported = [
        _FEATURE_NAMES[feature]
        for feature in _security_rule(rule).features
        if _feature_status(observed, feature) not in ("enabled", "disabled", "unsupported")
    ]
    if not unreported:
        return None
    return (
        f"GitHub did not report {', '.join(unreported)} for the repository; it reports security "
        "settings only to a token with admin rights on it."
    )


def _security_unsupported(rule: Rule, project: ProjectFacts) -> str | None:
    observed = _security(project)
    if observed is None:
        return None
    if any(
        _feature_status(observed, feature) == "unsupported"
        for feature in _security_rule(rule).features
    ):
        return (
            f"GitHub does not offer code scanning for repository {project.path}: GitHub Advanced "
            "Security is not enabled for it."
        )
    return None


def _security_judge(rule: Rule, observed: Any) -> tuple[bool, str]:
    features = _security_rule(rule).features
    off = [_FEATURE_NAMES[f] for f in features if _feature_status(observed, f) != "enabled"]
    if off:
        return False, f"Not enabled: {', '.join(off)}."
    return True, f"Enabled: {', '.join(_FEATURE_NAMES[f] for f in features)}."


def _security_unknown(project: ProjectFacts) -> str:
    return _repository_unknown(project, SECURITY_SOURCE, "security features")


def _security_at(project: ProjectFacts) -> Any:
    return _repository_at(project, SECURITY_SOURCE)


SECURITY_FEATURES = RuleEvaluator(
    rule_type=SECURITY_FEATURES_TYPE,
    collection="projects",
    source=SECURITY_SOURCE,
    capability=None,
    expected=lambda rule: {"features": list(_security_rule(rule).features)},
    observe=_security,
    judge=_security_judge,
    value_unknown=_security_unknown,
    observed_at=_security_at,
    undecided=_security_undecided,
    unsupported=_security_unsupported,
)


def _no_test_reports(rule: Rule, _project: ProjectFacts) -> str | None:
    if isinstance(rule, ChangePipelinePassedRule) and rule.require_tests:
        return (
            "GitHub has no test report API, so the policy's requirement of a clean test report "
            "cannot be checked; workflow runs are judged without it when require_tests is false."
        )
    return None


CHANGE_PIPELINE_PASSED_GITHUB = replace(CHANGE_PIPELINE_PASSED, unsupported=_no_test_reports)


def _self_review_judge(_rule: Rule, observed: Any) -> tuple[bool, str]:
    if observed["allowed"]:
        return (
            False,
            "A production environment lets whoever started a workflow run approve its deployment "
            "(Prevent self-review is off), so a tag's pusher can approve their own release.",
        )
    return True, "Every production environment that requires reviewers prevents self-review."


def _self_review_unknown(project: ProjectFacts) -> str:
    part = _triggerer_part(project)
    if project.release is None or project.release.protections is None:
        return (
            f"The release protections of repository {project.path} have not been read yet; they "
            "are read with change evidence."
        )
    if part is None:
        return f"The release protections of repository {project.path} do not include reviewers."
    detail = f": {part['error']}" if part.get("error") else ""
    return (
        f"The environments of repository {project.path} could not be read "
        f"({part.get('status')}){detail}."
    )


def _no_reviewers(_rule: Rule, project: ProjectFacts) -> str | None:
    part = _triggerer_part(project)
    if part is not None and part.get("status") == "ok" and part.get("allowed") is None:
        return (
            f"No production environment of repository {project.path} requires reviewers, so "
            "nobody approves its deployments; the release check judges whether approval is "
            "required."
        )
    return None


TRIGGERER_CANNOT_APPROVE_GITHUB = replace(
    TRIGGERER_CANNOT_APPROVE,
    judge=_self_review_judge,
    value_unknown=_self_review_unknown,
    unsupported=_no_reviewers,
)


# Privileged members ---------------------------------------------------------------------------


def _members(project: ProjectFacts) -> dict[str, Any] | None:
    return _repository_payload(project, MEMBERS_SOURCE, "privileged", list)


def _members_judge(rule: Rule, observed: Any) -> tuple[bool, str]:
    if not isinstance(rule, PrivilegedMembersRule):
        raise TypeError(f"not a privileged members rule: {rule.type}")
    count = len(observed["privileged"])
    holders = f"{count} collaborator{' holds' if count == 1 else 's hold'} admin or maintain"
    if count > rule.max_privileged:
        return False, f"{holders}; the policy allows at most {rule.max_privileged}."
    return True, f"{holders} (at most {rule.max_privileged} allowed)."


def _members_unsupported(rule: Rule, _project: ProjectFacts) -> str | None:
    if isinstance(rule, PrivilegedMembersRule) and rule.forbid_inactive_accounts:
        return "GitHub does not report whether a collaborator's account is active."
    return None


def _members_unknown(project: ProjectFacts) -> str:
    return _repository_unknown(project, MEMBERS_SOURCE, "collaborators")


PRIVILEGED_MEMBERS_GITHUB = replace(
    PRIVILEGED_MEMBERS,
    source=MEMBERS_SOURCE,
    capability=None,
    observe=_members,
    judge=_members_judge,
    value_unknown=_members_unknown,
    undecided=lambda _rule, _observed: None,
    unsupported=_members_unsupported,
    observed_at=lambda project: _repository_at(project, MEMBERS_SOURCE),
)


EVALUATORS: tuple[RuleEvaluator, ...] = (
    VISIBILITY_GITHUB,
    DEFAULT_BRANCH_PROTECTED_GITHUB,
    MERGE_REQUEST_APPROVALS_GITHUB,
    TWO_FACTOR_REQUIRED_GITHUB,
    PRIVILEGED_MEMBERS_GITHUB,
    LABELS_CONSISTENT,
    SECURITY_FEATURES,
    CHANGE_REVIEWED,
    CHANGE_PIPELINE_PASSED_GITHUB,
    CHANGE_DEPLOYED_AFTER_REVIEW,
    PRIVILEGED_ACTIVE,
    RELEASE_FOLLOWS_PRACTICE,
    TRIGGERER_CANNOT_APPROVE_GITHUB,
)


def not_on(evaluator: RuleEvaluator, provider: str) -> RuleEvaluator:
    """``evaluator``'s rule type on a provider that cannot judge it: always ``unsupported``."""
    targets = "projects" if provider == "GitLab" else "repositories"
    message = f"Baluarte does not evaluate {evaluator.rule_type} on {provider} {targets}."
    return replace(
        evaluator,
        collection="projects",
        capability=None,
        observe=lambda _project: None,
        observe_rule=None,
        undecided=lambda _rule, _observed: None,
        unsupported=lambda _rule, _project: message,
    )
