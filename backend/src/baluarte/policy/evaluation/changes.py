"""Change rules, judged over a window of a project's recorded changes (docs/CHANGE_EVIDENCE.md).

A failing change makes the rule fail. Otherwise any change that cannot be judged, or any part of
the project's changes that could not be listed, makes it unknown: an unseen direct push or
deployment might be in the window. The value is also unknown when the history starts after the
window does. No changes in the window passes. The release practice in force is recorded in the
value so the result can be rebuilt (docs/RELEASE_GOVERNANCE.md).
"""

from collections.abc import Callable, Mapping, Sequence
from datetime import timedelta
from typing import Any

from baluarte.changes import assess
from baluarte.integrations.bitbucket.settings import MEMBERS_SOURCE as BITBUCKET_MEMBERS_SOURCE
from baluarte.integrations.github.repositories import MEMBERS_SOURCE as GITHUB_MEMBERS_SOURCE
from baluarte.integrations.gitlab.changes import CHANGE_READ_SOURCE, by_sha, iso, parse_time
from baluarte.policy.evaluation.engine import (
    ChangeEntry,
    ChangeHistory,
    ProjectFacts,
    ProjectObservation,
    RuleEvaluator,
)
from baluarte.policy.schema import (
    ChangeDeployedAfterReviewRule,
    ChangePipelinePassedRule,
    ChangePrivilegedActiveRule,
    ChangeReviewedRule,
    ReleaseFollowsPracticeRule,
    Rule,
)
from baluarte.releases import checks as release_checks
from baluarte.releases.practices import PracticeSettings

RELEASE_RULE_TYPE = "gitlab.release.follows_practice"
ACTIVE_RULE_TYPE = "gitlab.change.privileged_active"

MAX_LISTED = 50
# The longest window a rule may ask for; changes this far back are loaded.
MAX_WINDOW_DAYS = 365
CHANGE_RULE_TYPES = (
    "gitlab.change.reviewed",
    "gitlab.change.pipeline_passed",
    "gitlab.change.deployed_after_review",
    ACTIVE_RULE_TYPE,
    RELEASE_RULE_TYPE,
)


def _expected_reviewed(rule: Rule) -> dict[str, Any]:
    found = rule if isinstance(rule, ChangeReviewedRule) else None
    if found is None:
        raise TypeError(f"not a ChangeReviewedRule: {rule.type}")
    return {
        "window_days": found.window_days,
        "min_approvals": found.min_approvals,
        "forbid_self_approval": found.forbid_self_approval,
        "allow_direct_push": found.allow_direct_push,
        "forbid_stale_approval": found.forbid_stale_approval,
        "post_merge_review_days": found.post_merge_review_days,
    }


def _expected_pipeline(rule: Rule) -> dict[str, Any]:
    if not isinstance(rule, ChangePipelinePassedRule):
        raise TypeError(f"not a ChangePipelinePassedRule: {rule.type}")
    return {"window_days": rule.window_days, "require_tests": rule.require_tests}


def _expected_deployed(rule: Rule) -> dict[str, Any]:
    if not isinstance(rule, ChangeDeployedAfterReviewRule):
        raise TypeError(f"not a ChangeDeployedAfterReviewRule: {rule.type}")
    return {"window_days": rule.window_days, "forbid_author_deploy": rule.forbid_author_deploy}


def _expected_active(rule: Rule) -> dict[str, Any]:
    if not isinstance(rule, ChangePrivilegedActiveRule):
        raise TypeError(f"not a ChangePrivilegedActiveRule: {rule.type}")
    return {"window_days": rule.window_days}


def _expected_release(rule: Rule) -> dict[str, Any]:
    if not isinstance(rule, ReleaseFollowsPracticeRule):
        raise TypeError(f"not a ReleaseFollowsPracticeRule: {rule.type}")
    return {"window_days": rule.window_days}


EXPECTED: Mapping[str, Callable[[Rule], dict[str, Any]]] = {
    "gitlab.change.reviewed": _expected_reviewed,
    "gitlab.change.pipeline_passed": _expected_pipeline,
    "gitlab.change.deployed_after_review": _expected_deployed,
    ACTIVE_RULE_TYPE: _expected_active,
    RELEASE_RULE_TYPE: _expected_release,
}
# The kinds of change each rule judges, and the listing that must be complete to see them all.
KINDS: Mapping[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "gitlab.change.reviewed": (("merge_request", "direct_push"), ("merge_requests", "commits")),
    "gitlab.change.pipeline_passed": (
        ("merge_request", "direct_push"),
        ("merge_requests", "commits"),
    ),
    "gitlab.change.deployed_after_review": (("deployment",), ("deployments",)),
    ACTIVE_RULE_TYPE: (
        ("merge_request", "direct_push", "deployment"),
        ("merge_requests", "commits", "deployments"),
    ),
    RELEASE_RULE_TYPE: (("deployment",), ("deployments",)),
}


def _ok_read(history: ChangeHistory | None) -> dict[str, Any] | None:
    if history is None or history.read is None or history.read.payload is None:
        return None
    if history.read.status not in ("ok", "partial"):
        return None
    return history.read.payload


def _judge(
    rule_type: str, expected: Mapping[str, Any], default_branch: str | None
) -> Callable[[Mapping[str, Any], Mapping[str, Mapping[str, Any]]], assess.Judged]:
    def judge(payload: Mapping[str, Any], shas: Mapping[str, Mapping[str, Any]]) -> assess.Judged:
        if rule_type == "gitlab.change.reviewed":
            return assess.review(
                payload,
                expected["min_approvals"],
                expected["forbid_self_approval"],
                expected["allow_direct_push"],
                expected.get("forbid_stale_approval", False),
            )
        if rule_type == "gitlab.change.pipeline_passed":
            return assess.pipeline(payload, expected["require_tests"])
        return assess.deployed_change(
            payload, shas, default_branch, expected.get("forbid_author_deploy", False)
        )[1]

    return judge


def _gaps(read: Mapping[str, Any], listings: Sequence[str]) -> list[str]:
    """Why each listing the rule needs was not read in full."""
    found = read.get("listed")
    listed: Mapping[str, Any] = found if isinstance(found, dict) else {}
    return [
        f"{name.replace('_', ' ')} could not be listed ({listed.get(name)})"
        for name in listings
        if listed.get(name) != "ok"
    ]


def summarise(
    rule_type: str,
    expected: Mapping[str, Any],
    read: Mapping[str, Any],
    entries: Sequence[ChangeEntry],
    window: tuple[Any, Any],
    extra: Mapping[str, Any] | None = None,
) -> dict[str, Any] | None:
    """The observed value of a change rule over ``entries`` (every change loaded, oldest first)
    in ``window``; None when the window starts before the project's history does.

    The store rebuilds it from the stored observations, so it must depend only on its arguments.
    ``extra`` holds, for the release rule, the practice (``Resolved.as_dict``),
    ``protections`` and ``protections_observation_id``; for the activity rule, ``members`` and
    ``members_observation_id``.
    """
    start, end = window
    since = parse_time(read.get("history_since"))
    if since is None or start < since:
        return None
    if rule_type == RELEASE_RULE_TYPE:
        return _summarise_releases(expected, read, entries, window, extra or {})
    if rule_type == ACTIVE_RULE_TYPE:
        return _summarise_active(expected, read, entries, window, extra or {})
    kinds, listings = KINDS[rule_type]
    default_branch = read.get("default_branch")
    payloads = [entry.payload for entry in entries if isinstance(entry.payload, dict)]
    shas = by_sha(reversed(payloads))
    judge = _judge(rule_type, expected, default_branch)
    counts = {"pass": 0, "fail": 0, "unknown": 0}
    failing: list[dict[str, Any]] = []
    failing_reasons: list[str] = []
    unknown_reasons: list[str] = []
    total = 0
    post_merge_days = expected.get("post_merge_review_days")
    after_merge: list[dict[str, Any]] = []
    review_due: Any = None
    for entry in entries:
        if entry.kind not in kinds or not (start <= entry.changed_at <= end):
            continue
        total += 1
        payload = entry.payload or {}
        verdict, reason = judge(payload, shas)
        if verdict == "fail" and post_merge_days is not None:
            due = entry.changed_at + timedelta(days=post_merge_days)
            still_failing = _post_merge(entry.review, reason, due, end)
            if still_failing is None:
                after_merge.append({"id": entry.change_id, "review": entry.review})
                continue
            reason = still_failing
            if due >= end:
                review_due = min(review_due or due, due)
        counts[verdict] += 1
        if verdict == "fail":
            if len(failing) < MAX_LISTED:
                failing.append(
                    {
                        "id": entry.change_id,
                        "kind": entry.kind,
                        "iid": payload.get("iid") if entry.kind == "merge_request" else None,
                        "sha": payload.get("sha"),
                        "title": payload.get("title"),
                    }
                )
                failing_reasons.append(reason)
        elif verdict == "unknown" and len(unknown_reasons) < MAX_LISTED:
            unknown_reasons.append(reason)
    summary = {
        "window_days": expected["window_days"],
        "from": iso(start),
        "to": iso(end),
        "changes": total,
        "passed": counts["pass"],
        "failed": counts["fail"],
        "unknown": counts["unknown"],
        "failing": failing,
        "failing_total": counts["fail"],
        "gaps": _gaps(read, listings),
        # The first reasons of failing changes, else of unknown ones, to explain the outcome
        # without reading every change.
        "reasons": (failing_reasons or unknown_reasons)[:5],
    }
    if post_merge_days is not None:
        # Kept out of baselines without the option, so their values are as before.
        summary["reviewed_after_merge"] = len(after_merge)
        summary["post_merge_reviews"] = after_merge[:MAX_LISTED]
        summary["review_due"] = iso(review_due) if review_due is not None else None
    return summary


def _post_merge(review: dict[str, Any] | None, reason: str, due: Any, end: Any) -> str | None:
    """None when an independent review was recorded after merge by ``due``; else why the change
    still fails."""
    deadline = due.date().isoformat()
    if review is not None:
        reviewed_at = parse_time(review.get("reviewed_at"))
        if reviewed_at is not None and reviewed_at <= due:
            return None
        return (
            f"{reason}; its post-merge review on {str(review.get('reviewed_at'))[:10]} came after "
            f"the {deadline} deadline"
        )
    if due >= end:
        return f"{reason}; a post-merge review is due by {deadline}"
    return f"{reason}; no post-merge review by the {deadline} deadline"


def evidence_entries(
    rule_type: str, read: Mapping[str, Any], entries: Sequence[ChangeEntry], window: tuple[Any, Any]
) -> list[ChangeEntry]:
    """The changes a result rests on: every change of the rule's kinds in the window, and for
    deployments the changes they deployed."""
    start, end = window
    kinds, _ = KINDS[rule_type]
    # The activity rule reports each member's last activity, which may predate the window.
    low = None if rule_type == ACTIVE_RULE_TYPE else start
    used = [
        e
        for e in entries
        if e.kind in kinds and (low is None or low <= e.changed_at) and e.changed_at <= end
    ]
    if rule_type in ("gitlab.change.deployed_after_review", RELEASE_RULE_TYPE):
        payloads = {id(e.payload): e for e in entries if isinstance(e.payload, dict)}
        shas = by_sha(reversed([e.payload for e in entries if isinstance(e.payload, dict)]))
        for deployment in list(used):
            sha = (deployment.payload or {}).get("sha")
            found = shas.get(sha) if isinstance(sha, str) else None
            if found is not None and payloads[id(found)] not in used:
                used.append(payloads[id(found)])
    return sorted(used, key=lambda entry: entry.observation_id)


def window(history: ChangeHistory, window_days: int) -> tuple[Any, Any]:
    return history.as_of - timedelta(days=window_days), history.as_of


def _observe(rule_type: str) -> Callable[[Rule, ProjectFacts], Any]:
    def observe(rule: Rule, project: ProjectFacts) -> Any:
        history = project.changes
        read = _ok_read(history)
        if history is None or read is None:
            return None
        expected = EXPECTED[rule_type](rule)
        extra: dict[str, Any] | None = None
        if rule_type == ACTIVE_RULE_TYPE:
            members = _members(project)
            if members is None or members.payload is None:
                return None
            extra = {"members": members.payload, "members_observation_id": members.observation_id}
        if rule_type == RELEASE_RULE_TYPE:
            facts = project.release
            if facts is None or facts.practice is None:
                return None
            protections = facts.protections
            extra = {
                "practice": facts.practice,
                "protections": protections.payload if protections is not None else None,
                "protections_observation_id": (
                    protections.observation_id if protections is not None else None
                ),
            }
        return summarise(
            rule_type,
            expected,
            read,
            history.entries,
            window(history, expected["window_days"]),
            extra,
        )

    return observe


def _undecided(rule: Rule, observed: Any) -> str | None:
    if observed["failed"]:
        return None
    if observed["unknown"]:
        first = observed["reasons"][0] if observed["reasons"] else ""
        return (
            f"{observed['unknown']} of {observed['changes']} changes in the last "
            f"{observed['window_days']} days could not be judged; for example: {first}."
        )
    if observed["gaps"]:
        return (
            "Some changes may not have been seen: "
            + "; ".join(observed["gaps"])
            + ". They are read again at the next change collection."
        )
    return None


def _decide(what: str) -> Callable[[Rule, Any], tuple[bool, str]]:
    def judge(rule: Rule, observed: Any) -> tuple[bool, str]:
        days = observed["window_days"]
        if observed["failed"]:
            examples = "; ".join(observed["reasons"][:3])
            return False, (
                f"{observed['failed']} of {observed['changes']} {what} in the last {days} days "
                f"fall short: {examples}."
            )
        if not observed["changes"]:
            return True, f"No {what} in the last {days} days."
        after = observed.get("reviewed_after_merge")
        if after:
            return True, (
                f"All {observed['changes']} {what} in the last {days} days meet the policy; "
                f"{after} of them reviewed after merge."
            )
        return True, f"All {observed['changes']} {what} in the last {days} days meet the policy."

    return judge


def _members(project: ProjectFacts) -> ProjectObservation | None:
    """The project's privileged-members observation, when it was read."""
    if project.provider == "github":
        found = project.github.get(GITHUB_MEMBERS_SOURCE)
    elif project.provider == "bitbucket":
        found = project.bitbucket.get(BITBUCKET_MEMBERS_SOURCE)
    else:
        found = project.members
    return found if found is not None and found.status == "ok" else None


def _unknown_active(project: ProjectFacts) -> str:
    if _members(project) is None:
        return f"The privileged members of project {project.path} have not been read."
    return _unknown(project)


def _judge_active(rule: Rule, observed: Any) -> tuple[bool, str]:
    days, total, failed = observed["window_days"], observed["changes"], observed["failed"]
    if failed:
        who = (
            "the only privileged member has"
            if total == 1
            else f"{failed} of {total} privileged members have"
        )
        return False, (
            f"{who[0].upper()}{who[1:]} no recorded activity in the last {days} days: "
            + "; ".join(observed["reasons"][:3])
            + "."
        )
    if not total:
        return True, "No one holds privileged access."
    who = "The only privileged member" if total == 1 else f"All {total} privileged members"
    return True, f"{who} acted on a change in the last {days} days."


def _unknown_release(project: ProjectFacts) -> str:
    if project.release is None or project.release.practice is None:
        return (
            f"No release practice applies to project {project.path}; assign one in Governance, "
            "Release practices."
        )
    return _unknown(project)


def _unknown(project: ProjectFacts) -> str:
    history = project.changes
    if history is None or history.read is None:
        return f"The changes of project {project.path} have not been read yet."
    read = history.read
    if read.status not in ("ok", "partial") or read.payload is None:
        detail = f": {read.error}" if read.error else ""
        return f"The changes of project {project.path} could not be read ({read.status}){detail}."
    return (
        f"The change history of project {project.path} starts at "
        f"{read.payload.get('history_since')}, after the start of the rule's window; the window "
        "is judged once the history covers it."
    )


def _evaluator(rule_type: str, what: str) -> RuleEvaluator:
    return RuleEvaluator(
        rule_type=rule_type,
        collection="changes",
        source=CHANGE_READ_SOURCE,
        # Every part is read for every change and recorded with what GitLab answered, so a part
        # the token may not read makes those changes unknown on its own.
        capability=None,
        expected=EXPECTED[rule_type],
        observe=lambda project: None,
        observe_rule=_observe(rule_type),
        judge=_judge_active if rule_type == ACTIVE_RULE_TYPE else _decide(what),
        value_unknown={RELEASE_RULE_TYPE: _unknown_release, ACTIVE_RULE_TYPE: _unknown_active}.get(
            rule_type, _unknown
        ),
        observed_at=lambda project: (
            project.changes.read.collected_at
            if project.changes is not None and project.changes.read is not None
            else None
        ),
        undecided=_undecided,
    )


CHANGE_REVIEWED = _evaluator("gitlab.change.reviewed", "changes")
CHANGE_PIPELINE_PASSED = _evaluator("gitlab.change.pipeline_passed", "changes")
CHANGE_DEPLOYED_AFTER_REVIEW = _evaluator(
    "gitlab.change.deployed_after_review", "production deployments"
)
RELEASE_FOLLOWS_PRACTICE = _evaluator(RELEASE_RULE_TYPE, "production releases")
PRIVILEGED_ACTIVE = _evaluator(ACTIVE_RULE_TYPE, "privileged members")
CHANGE_EVALUATORS = (
    CHANGE_REVIEWED,
    CHANGE_PIPELINE_PASSED,
    CHANGE_DEPLOYED_AFTER_REVIEW,
    PRIVILEGED_ACTIVE,
    RELEASE_FOLLOWS_PRACTICE,
)


def _people(payload: Mapping[str, Any]) -> set[str]:
    """Who acted on a change: its author and merger, its approvers, and who deployed it."""
    found = payload.get("trigger")
    trigger: Mapping[str, Any] = found if isinstance(found, dict) else {}
    names = [
        payload.get("author"),
        payload.get("merged_by"),
        payload.get("deployer"),
        trigger.get("user"),
        trigger.get("triggered_by"),
        *(assess.approvers(payload) or []),
    ]
    return {name for name in names if isinstance(name, str)}


def _summarise_active(
    expected: Mapping[str, Any],
    read: Mapping[str, Any],
    entries: Sequence[ChangeEntry],
    window: tuple[Any, Any],
    extra: Mapping[str, Any],
) -> dict[str, Any]:
    start, end = window
    payload = extra.get("members")
    listed = payload.get("privileged") if isinstance(payload, dict) else None
    if not isinstance(listed, list):
        raise ValueError("the activity rule needs the privileged members")
    usernames = {
        m["username"] for m in listed if isinstance(m, dict) and isinstance(m.get("username"), str)
    }
    privileged = sorted(usernames)
    kinds, listings = KINDS[ACTIVE_RULE_TYPE]
    last: dict[str, Any] = {}
    for entry in entries:
        if entry.kind not in kinds or entry.changed_at > end or not isinstance(entry.payload, dict):
            continue
        for name in _people(entry.payload) & usernames:
            if name not in last or entry.changed_at > last[name]:
                last[name] = entry.changed_at
    since = read.get("history_since")
    failing = [
        {"username": name, "last_activity": iso(last[name]) if name in last else None}
        for name in privileged
        if name not in last or last[name] < start
    ]
    reasons = [
        f"{item['username']} last acted on {item['last_activity'][:10]}"
        if item["last_activity"]
        else f"{item['username']} has no recorded activity since {str(since)[:10]}, when "
        "Baluarte's change history starts"
        for item in failing
    ]
    return {
        "window_days": expected["window_days"],
        "from": iso(start),
        "to": iso(end),
        "members_observation_id": extra.get("members_observation_id"),
        "privileged": privileged,
        "changes": len(privileged),
        "passed": len(privileged) - len(failing),
        "failed": len(failing),
        "unknown": 0,
        "failing": failing[:MAX_LISTED],
        "failing_total": len(failing),
        "gaps": _gaps(read, listings),
        "reasons": reasons[:5],
    }


def _summarise_releases(
    expected: Mapping[str, Any],
    read: Mapping[str, Any],
    entries: Sequence[ChangeEntry],
    window: tuple[Any, Any],
    release: Mapping[str, Any],
) -> dict[str, Any]:
    start, end = window
    practice = release.get("practice")
    if not isinstance(practice, dict):
        raise ValueError("the release rule needs the practice in force")
    settings = PracticeSettings.model_validate(practice["settings"])
    protections = release.get("protections")
    default_branch = read.get("default_branch")
    payloads = [entry.payload for entry in entries if isinstance(entry.payload, dict)]
    shas = by_sha(reversed(payloads))
    counts = {"pass": 0, "fail": 0, "unknown": 0}
    failing: list[dict[str, Any]] = []
    failing_reasons: list[str] = []
    unknown_reasons: list[str] = []
    total = 0
    for entry in entries:
        payload = entry.payload or {}
        if entry.kind != "deployment" or not (start <= entry.changed_at <= end):
            continue
        if payload.get("environment") not in settings.environments:
            continue
        total += 1
        judged = release_checks.judge(
            payload,
            settings,
            protections if isinstance(protections, dict) else None,
            shas,
            default_branch,
        )
        counts[judged.verdict] += 1
        if judged.verdict == "fail":
            if len(failing) < MAX_LISTED:
                failing.append(
                    {
                        "id": entry.change_id,
                        "kind": entry.kind,
                        "iid": None,
                        "sha": payload.get("sha"),
                        "title": None,
                        "ref": payload.get("ref"),
                        "started_by": judged.started_by,
                        "approvers": judged.approvers,
                        "deployer": judged.deployer,
                    }
                )
                failing_reasons.append("; ".join(r for r in judged.reasons))
        elif judged.verdict == "unknown" and len(unknown_reasons) < MAX_LISTED:
            unknown_reasons.append("; ".join(judged.reasons))
    return {
        "window_days": expected["window_days"],
        "from": iso(start),
        "to": iso(end),
        "practice": practice,
        "protections_observation_id": release.get("protections_observation_id"),
        "changes": total,
        "passed": counts["pass"],
        "failed": counts["fail"],
        "unknown": counts["unknown"],
        "failing": failing,
        "failing_total": counts["fail"],
        "gaps": _gaps(read, ("deployments",)),
        "reasons": (failing_reasons or unknown_reasons)[:5],
    }
