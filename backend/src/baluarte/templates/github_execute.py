"""Applying change set items to GitHub repositories (docs/GITHUB_CHANGE_SETS.md).

Reads use the connection's collection token; each repository is written with a token for that
repository alone. Protection and approvals are written only to Baluarte's own ruleset, found by
its name: a branch that classic protection or another ruleset covers is left to people. Turning
on Dependabot security updates first turns on Dependabot alerts when they are off, and rolling
back turns off only what the set turned on.
"""

from typing import Any
from urllib.parse import quote

from baluarte.db.models import TemplateChangeItem
from baluarte.integrations.github.branches import plan_refused
from baluarte.integrations.github.client import GitHubClient
from baluarte.integrations.github.repositories import code_scanning
from baluarte.integrations.github.writer import (
    SECURITY,
    GitHubTemplateWriter,
    ruleset_body,
    ruleset_name,
)
from baluarte.integrations.gitlab.client import GitLabError, NotFound
from baluarte.integrations.gitlab.writer import WriteResult
from baluarte.templates.execute_model import Live, Manual, Write
from baluarte.templates.github import BRANCH_KEYS, CODE_SCANNING

UPDATES = "dependabot_security_updates"
# GitHub refuses a second visibility change until the first has finished.
_VISIBILITY_BUSY = "previous visibility change is still in progress"
_PULL_REQUEST = ruleset_body("main")["rules"][2]["parameters"]
_ON = {"enabled": True, "disabled": False}


def retryable(result: WriteResult) -> bool:
    message = result.body.get("message") if isinstance(result.body, dict) else None
    return result.status == 422 and _VISIBILITY_BUSY in str(message or "").lower()


# GitHub can report the old security settings for a few seconds after accepting a change.
SETTLE = (2.0, 4.0, 8.0)


def _repository(client: GitHubClient, full_name: str) -> dict[str, Any]:
    body = client.get_json(f"/repos/{full_name}")
    if not isinstance(body, dict):
        raise GitLabError(f"GET /repos/{full_name} did not return an object")
    return body


def _list(client: GitHubClient, path: str) -> list[dict[str, Any]]:
    return [item for page in client.paginate(path) for item in page if isinstance(item, dict)]


def _enabled(repo: dict[str, Any], name: str) -> bool | None:
    reported = repo.get("security_and_analysis")
    entry = reported.get(name) if isinstance(reported, dict) else None
    status = entry.get("status") if isinstance(entry, dict) else None
    return _ON.get(str(status))


def _alerts(client: GitHubClient, full_name: str) -> bool:
    try:
        client.get(f"/repos/{full_name}/vulnerability-alerts")  # 204 when on
    except NotFound:
        return False
    return True


def _security(
    client: GitHubClient, repo: dict[str, Any], item: TemplateChangeItem, branch: str
) -> Live:
    full_name = item.project_path
    enabled: list[str] = []
    for feature in sorted(set(item.after or []) | set(item.before or [])):
        if feature == CODE_SCANNING:
            status, _ = code_scanning(client, full_name, branch)
            on = _ON.get(str(status))
        else:
            on = _enabled(repo, feature)
        if on is None:
            return Live(problem=f"GitHub did not report {feature.replace('_', ' ')}.")
        if on:
            enabled.append(feature)
    detail: dict[str, Any] = {}
    if UPDATES in set(item.after or []) - set(item.before or []):
        detail["alerts"] = _alerts(client, full_name)
    return Live(enabled, detail)


def _branch_rules(client: GitHubClient, full_name: str, branch: str) -> dict[str, Any]:
    """Who covers the branch: classic protection, Baluarte's ruleset, and the other rulesets."""
    quoted = quote(branch, safe="/")
    try:
        classic: Any = client.get_json(f"/repos/{full_name}/branches/{quoted}/protection")
    except NotFound:
        classic = None
    rules = _list(client, f"/repos/{full_name}/rules/branches/{quoted}")
    names = {r.get("id"): r.get("name") for r in _list(client, f"/repos/{full_name}/rulesets")}
    ours_name = ruleset_name(branch)
    ours_id = next((i for i, name in names.items() if name == ours_name), None)
    ours = None
    if isinstance(ours_id, int):
        body = client.get_json(f"/repos/{full_name}/rulesets/{ours_id}")
        listed = body.get("rules") if isinstance(body, dict) else None
        ours = {"id": ours_id, "rules": listed if isinstance(listed, list) else []}
    others = sorted(
        {
            str(names.get(rule.get("ruleset_id")) or f"ruleset {rule.get('ruleset_id')}")
            for rule in rules
            if rule.get("ruleset_id") != ours_id
        }
    )
    counts = [0]
    dismiss = False
    reviews = classic.get("required_pull_request_reviews") if isinstance(classic, dict) else None
    if isinstance(reviews, dict):
        counts.append(int(reviews.get("required_approving_review_count") or 0))
        dismiss = reviews.get("dismiss_stale_reviews") is True
    for rule in rules:
        parameters = rule.get("parameters")
        if rule.get("type") == "pull_request" and isinstance(parameters, dict):
            counts.append(int(parameters.get("required_approving_review_count") or 0))
            dismiss = dismiss or parameters.get("dismiss_stale_reviews_on_push") is True
    return {
        "branch": branch,
        "protected": classic is not None or bool(rules),
        "approvals": max(counts),
        "dismiss": dismiss,
        "classic": classic is not None,
        "others": others,
        "ruleset": ours,
    }


def read_live(client: GitHubClient, item: TemplateChangeItem) -> Live:
    repo = _repository(client, item.project_path)
    if repo.get("archived") is True:
        return Live(problem="The repository is now archived.")
    key = item.setting
    if key == "visibility":
        return Live(repo.get("visibility"))
    if key == "topics":
        topics = repo.get("topics")
        if not isinstance(topics, list):
            return Live(problem="GitHub did not report the repository's topics.")
        return Live(sorted({t for t in topics if isinstance(t, str)}))
    branch = repo.get("default_branch")
    if not isinstance(branch, str) or not branch:
        return Live(problem="The repository has no default branch.")
    if key == "security_features":
        return _security(client, repo, item, branch)
    if key not in BRANCH_KEYS:
        return Live(problem=f"{key} is not changed by change sets on GitHub.")
    try:
        found = _branch_rules(client, item.project_path, branch)
    except GitLabError as error:
        if plan_refused(error):
            return Live(problem=f"GitHub does not offer branch rules here on this plan ({error}).")
        raise
    value = {
        "default_branch_protected": found["protected"],
        "merge_requests.min_approvals": found["approvals"],
        "merge_requests.reset_approvals_on_push": found["dismiss"],
    }[key]
    return Live(value, found)


def _with_pull_request(rules: list[dict[str, Any]], **parameters: Any) -> list[dict[str, Any]]:
    """``rules`` with the pull_request rule's parameters changed, adding the rule if missing."""
    kept = [_rule(rule) for rule in rules if rule.get("type") != "pull_request"]
    current = next((r for r in rules if r.get("type") == "pull_request"), None)
    existing = current.get("parameters") if isinstance(current, dict) else None
    merged = {**_PULL_REQUEST, **(existing if isinstance(existing, dict) else {}), **parameters}
    return [*kept, {"type": "pull_request", "parameters": merged}]


def _rule(rule: dict[str, Any]) -> dict[str, Any]:
    """A rule as GitHub takes it back: its type and parameters only."""
    kept: dict[str, Any] = {"type": rule.get("type")}
    if isinstance(rule.get("parameters"), dict):
        kept["parameters"] = rule["parameters"]
    return kept


def forward(
    writer: GitHubTemplateWriter, item: TemplateChangeItem, live: Live
) -> tuple[Write | Manual, dict[str, Any]]:
    """The writes that make the setting ``after``, and what rollback needs to undo them."""
    full_name, key, after = item.project_path, item.setting, item.after
    previous: dict[str, Any] = {"value": live.value}
    if key == "visibility":
        return (lambda: writer.set_visibility(full_name, after)), previous
    if key == "topics":
        return (lambda: writer.set_topics(full_name, list(after))), previous
    if key == "security_features":
        plan = _enable(writer, full_name, live, set(after) - set(live.value))
        return plan, {**previous, **live.detail}
    detail = live.detail
    previous["ruleset"] = detail["ruleset"]
    branch = detail["branch"]
    if detail["classic"] or detail["others"]:
        who = ["classic branch protection"] if detail["classic"] else []
        return Manual(
            f"{branch} is covered by {', '.join(who + detail['others'])}; Baluarte changes only "
            "its own ruleset. Change it on GitHub."
        ), previous
    ours = detail["ruleset"]
    if key == "default_branch_protected":
        if after:
            rules = ruleset_body(branch)["rules"]
            return (lambda: writer.create_ruleset(full_name, branch, rules)), previous
        if ours is None:
            return Manual(f"{branch} is protected by a rule Baluarte did not create."), previous
        return (lambda: writer.delete_ruleset(full_name, ours["id"])), previous
    change = (
        {"required_approving_review_count": int(after)}
        if key == "merge_requests.min_approvals"
        else {"dismiss_stale_reviews_on_push": bool(after)}
    )
    if ours is None:
        rules = _with_pull_request([], **change)
        return (lambda: writer.create_ruleset(full_name, branch, rules)), previous
    rules = _with_pull_request(ours["rules"], **change)
    return (lambda: writer.update_ruleset(full_name, ours["id"], rules)), previous


def _enable(
    writer: GitHubTemplateWriter, full_name: str, live: Live, missing: set[str]
) -> Write | Manual:
    if CODE_SCANNING in missing:
        return Manual("Code scanning is turned on in GitHub; Baluarte does not enable it.")
    scanning = {name: True for name in SECURITY if name in missing}

    def send() -> list[WriteResult]:
        sent: list[WriteResult] = []
        if scanning:
            sent.append(writer.set_security(full_name, scanning))
        if UPDATES in missing and all(result.ok for result in sent):
            if not live.detail.get("alerts"):
                sent.append(writer.set_vulnerability_alerts(full_name, True))
            if all(result.ok for result in sent):
                sent.append(writer.set_security_updates(full_name, True))
        return sent

    return send


def backward(writer: GitHubTemplateWriter, item: TemplateChangeItem, live: Live) -> Write | Manual:
    """The writes that put the setting back to the value it had before it was applied."""
    full_name, key = item.project_path, item.setting
    previous = item.previous or {}
    before = previous.get("value", item.before)
    if key == "visibility":
        return lambda: writer.set_visibility(full_name, before)
    if key == "topics":
        return lambda: writer.set_topics(full_name, list(before))
    if key == "security_features":
        added = set(item.after) - set(before)
        scanning = {name: False for name in SECURITY if name in added}
        alerts_added = UPDATES in added and previous.get("alerts") is False

        def undo() -> list[WriteResult]:
            sent: list[WriteResult] = []
            if UPDATES in added:
                sent.append(writer.set_security_updates(full_name, False))
            if alerts_added:
                sent.append(writer.set_vulnerability_alerts(full_name, False))
            if scanning:
                sent.append(writer.set_security(full_name, scanning))
            return sent

        return undo
    detail = live.detail
    branch = detail["branch"]
    ours, had = detail["ruleset"], previous.get("ruleset")
    if detail["classic"] or detail["others"]:
        return Manual(f"{branch} is now also covered by another rule; left as it is.")
    if had is None:
        if ours is None:
            return Manual("Baluarte's ruleset is gone; nothing to undo.")
        return lambda: writer.delete_ruleset(full_name, ours["id"])
    rules = [_rule(rule) for rule in had["rules"]]
    if ours is None:
        return lambda: writer.create_ruleset(full_name, branch, rules)
    return lambda: writer.update_ruleset(full_name, ours["id"], rules)
