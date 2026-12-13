"""Applying a GitHub plan's steps (ADR-0027, docs/GITHUB_FIXES.md#github-fixes-m242).

The same contract as the GitLab steps in ``baluarte.remediation.execute``: each step is read first
with a collection token, skipped when already as intended, left ``out_of_date`` when a
precondition changed, written once with a token for that repository alone, then read back. An
existing protection or ruleset is never changed.
"""

from typing import Any
from urllib.parse import quote

from baluarte.integrations.github.branches import plan_refused
from baluarte.integrations.github.client import GitHubClient
from baluarte.integrations.github.writer import (
    RULESET_RULES,
    GitHubWriter,
    WriteResult,
    ruleset_name,
)
from baluarte.integrations.gitlab.client import GitLabError, InvalidResponse, NotFound
from baluarte.remediation.execute import Audit, StepOutcome, verdict


def _repository(client: GitHubClient, full_name: str) -> dict[str, Any]:
    repository = client.get_json(f"/repos/{full_name}")
    if not isinstance(repository, dict):
        raise InvalidResponse(f"GET /repos/{full_name} did not return an object")
    return repository


def _read_back_failed(result: WriteResult, error: GitLabError) -> StepOutcome:
    return StepOutcome(
        "failed", f"The write was sent but could not be read back: {error}", result.status
    )


def _visibility(
    client: GitHubClient, writer: GitHubWriter, step: dict[str, Any], audit_write: Audit
) -> StepOutcome:
    full_name = step["target"]["project_path"]
    intended = step["intended"]["visibility"]
    planned = step["current"]["visibility"]
    repository = _repository(client, full_name)
    found = repository.get("visibility")
    observed = {"visibility": found}
    if found == intended:
        return StepOutcome("skipped", "Already as intended.", verified=True, observed=observed)
    if repository.get("archived") is True:
        return StepOutcome("out_of_date", "The repository is now archived.", observed=observed)
    if found != planned:
        return StepOutcome(
            "out_of_date",
            f"The visibility is now {found}, not {planned} as planned.",
            observed=observed,
        )
    result = writer.restrict_visibility(full_name, intended)
    audit_write(result)
    try:
        after = _repository(client, full_name).get("visibility")
    except GitLabError as error:
        return _read_back_failed(result, error)
    return verdict(result, after == intended, {"visibility": after})


def _branch_rules(client: GitHubClient, full_name: str, branch: str) -> list[dict[str, Any]]:
    path = f"/repos/{full_name}/rules/branches/{quote(branch, safe='/')}"
    return [rule for page in client.paginate(path) for rule in page if isinstance(rule, dict)]


def _ours(client: GitHubClient, full_name: str, branch: str) -> set[int]:
    """The IDs of the repository's rulesets named as Baluarte names the branch's."""
    name = ruleset_name(branch)
    return {
        ruleset["id"]
        for page in client.paginate(f"/repos/{full_name}/rulesets")
        for ruleset in page
        if isinstance(ruleset, dict)
        and ruleset.get("name") == name
        and isinstance(ruleset.get("id"), int)
    }


def _as_intended(rules: list[dict[str, Any]], ours: set[int]) -> bool:
    """Whether the branch's rules include every rule the fix adds, from a Baluarte ruleset."""
    applied = {rule.get("type") for rule in rules if rule.get("ruleset_id") in ours}
    return set(RULESET_RULES) <= applied


def _classic(client: GitHubClient, full_name: str, branch: str) -> bool:
    """Whether the branch has classic protection; GitHub answers 404 when it has none."""
    try:
        client.get_json(f"/repos/{full_name}/branches/{quote(branch, safe='/')}/protection")
    except NotFound:
        return False
    return True


def _observed(rules: list[dict[str, Any]], ours: set[int]) -> dict[str, Any]:
    return {
        "rules": sorted({str(rule.get("type")) for rule in rules}),
        "baluarte_rulesets": sorted(ours),
    }


def _protection(
    client: GitHubClient, writer: GitHubWriter, step: dict[str, Any], audit_write: Audit
) -> StepOutcome:
    full_name = step["target"]["project_path"]
    branch = step["intended"]["branch"]
    repository = _repository(client, full_name)
    rules = _branch_rules(client, full_name, branch)
    ours = _ours(client, full_name, branch)
    default_branch = repository.get("default_branch")
    observed = {"default_branch": default_branch, **_observed(rules, ours)}
    if default_branch == branch and _as_intended(rules, ours):
        return StepOutcome("skipped", "Already as intended.", verified=True, observed=observed)
    if repository.get("archived") is True:
        return StepOutcome("out_of_date", "The repository is now archived.", observed=observed)
    if default_branch != branch:
        return StepOutcome(
            "out_of_date",
            f"The default branch is now {default_branch}, not {branch}.",
            observed=observed,
        )
    if ours:
        return StepOutcome(
            "out_of_date",
            f"A ruleset named {ruleset_name(branch)!r} exists but does not apply as intended; "
            "rulesets are never changed.",
            observed=observed,
        )
    if rules:
        return StepOutcome(
            "out_of_date",
            f"{branch} is now covered by ruleset rules ({', '.join(observed['rules'])}); "
            "rulesets are never changed.",
            observed=observed,
        )
    if _classic(client, full_name, branch):
        return StepOutcome(
            "out_of_date",
            f"{branch} now has classic branch protection; protections are never replaced.",
            observed=observed,
        )
    result = writer.protect_branch(full_name, branch)
    audit_write(result)
    try:
        after = _branch_rules(client, full_name, branch)
        ours = _ours(client, full_name, branch)
    except GitLabError as error:
        return _read_back_failed(result, error)
    observed = {"default_branch": branch, **_observed(after, ours)}
    return verdict(result, _as_intended(after, ours), observed)


ACTIONS = {
    "restrict_project_visibility": _visibility,
    "protect_default_branch": _protection,
}


def apply_step(
    client: GitHubClient, writer: GitHubWriter, step: dict[str, Any], audit_write: Audit
) -> StepOutcome:
    """Apply one step: read, skip or write once, then read back with the collection token."""
    action = ACTIONS.get(step.get("action", ""))
    if action is None:
        return StepOutcome("failed", f"{step.get('action')!r} is not an allowlisted action.")
    try:
        return action(client, writer, step, audit_write)
    except GitLabError as error:
        if plan_refused(error):
            return StepOutcome(
                "out_of_date",
                f"GitHub does not offer this on the organization's plan for "
                f"{step['target']['project_path']} now ({error}); nothing was written.",
            )
        return StepOutcome("failed", f"{step['target']['project_path']} could not be read: {error}")
