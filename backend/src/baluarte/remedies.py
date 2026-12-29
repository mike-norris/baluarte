"""Changes to request: for each failing finding, the one change that clears it (ADR-0030, M27.1).

A remedy says, in plain words, what to change, who makes the change, where, and what kind of
change it is. Findings whose remedies share a ``key`` are one request: one change, made once or in
several places. Remedies are worked out from the finding's latest evaluation and never stored.
"""

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any, Literal
from urllib.parse import urlsplit

Kind = Literal["setting", "past_activity", "not_a_problem"]
Who = Literal[
    "instance_admin",
    "group_owner",
    "organization_owner",
    "policy_project_maintainer",
    "project_maintainer",
    "repository_admin",
    "nobody",
]
SEVERITY_RANK = {"critical": 4, "high": 3, "medium": 2, "low": 1, "info": 0}
_KIND_ORDER: dict[Kind, int] = {"setting": 0, "past_activity": 1, "not_a_problem": 2}
PAST_ACTIVITY = frozenset(
    {
        "gitlab.change.reviewed",
        "gitlab.change.pipeline_passed",
        "gitlab.change.deployed_after_review",
    }
)
_SCANS = {
    "secret_detection": "secret detection",
    "sast": "SAST",
    "sast_iac": "infrastructure-as-code SAST",
    "dependency_scanning": "dependency scanning",
    "container_scanning": "container scanning",
    "dast": "DAST",
}


@dataclass(frozen=True)
class Facts:
    """What a remedy is worked out from: one open finding and its latest evaluation."""

    finding_id: int
    severity: str
    rule_type: str
    outcome: str
    reason: str | None
    expected: Any
    observed: Any
    provider: str
    base_url: str
    project_path: str
    project_state: str
    # Past-activity rules: when the newest failing change happened.
    newest_failure: datetime | None = None

    @property
    def github(self) -> bool:
        return self.provider == "github"

    @property
    def expected_dict(self) -> dict[str, Any]:
        return self.expected or {}

    @property
    def observed_dict(self) -> dict[str, Any]:
        return self.observed if isinstance(self.observed, dict) else {}


@dataclass(frozen=True)
class Remedy:
    key: str
    change: str
    who: Who
    who_scope: str
    kind: Kind
    place: str
    url: str | None
    detail: str | None = None
    clears_on: date | None = None
    baluarte_fix: bool = False


@dataclass
class Place:
    label: str
    url: str | None
    finding_ids: list[int] = field(default_factory=list)
    detail: str | None = None
    clears_on: date | None = None


@dataclass
class Request:
    """Findings that one change clears."""

    key: str
    change: str
    who: Who
    who_scope: str
    kind: Kind
    severity: str
    baluarte_fix: bool
    places: list[Place] = field(default_factory=list)
    clears_on: date | None = None

    @property
    def finding_count(self) -> int:
        return sum(len(place.finding_ids) for place in self.places)


def _origin(base_url: str) -> str:
    parts = urlsplit(base_url)
    return f"{parts.scheme}://{parts.netloc}"


def _top(path: str) -> str:
    return path.split("/", 1)[0]


def _parent(path: str) -> str:
    return path.rsplit("/", 1)[0] if "/" in path else path


def _approvals(count: int) -> str:
    return f"{count} approval" if count == 1 else f"{count} approvals"


def _project_admin(facts: Facts) -> Who:
    return "repository_admin" if facts.github else "project_maintainer"


def _branch_rules_url(facts: Facts, project_url: str) -> str:
    return (
        f"{project_url}/settings/rules" if facts.github else f"{project_url}/-/settings/repository"
    )


def _two_factor(facts: Facts, origin: str) -> Remedy:
    hours = facts.expected_dict.get("max_grace_hours")
    top = _top(facts.project_path)
    if facts.github:
        return Remedy(
            key=f"two_factor:org:{origin}/{top}",
            change="Require two-factor authentication for everyone in the organization",
            who="organization_owner",
            who_scope=top,
            kind="setting",
            place=f"organization {top}",
            url=f"{origin}/organizations/{top}/settings/security",
        )
    grace = f" and set the grace period to {hours} hours or less" if hours is not None else ""
    if facts.observed_dict.get("enforced_by") == "instance":
        return Remedy(
            key=f"two_factor:instance:{origin}",
            change=f"Shorten the instance's two-factor authentication grace period to {hours} "
            "hours or less",
            who="instance_admin",
            who_scope=origin,
            kind="setting",
            place="the GitLab instance (Admin Area, Settings, General, Sign-in restrictions)",
            url=f"{origin}/admin/application_settings/general#js-signin-settings",
        )
    return Remedy(
        key=f"two_factor:group:{origin}/{top}",
        change=f"Require two-factor authentication for group {top}{grace}",
        who="group_owner",
        who_scope=top,
        kind="setting",
        place=f"group {top} (Settings, General, Permissions)",
        url=f"{origin}/groups/{top}/-/edit",
    )


def _merge_request_approvals(facts: Facts, project_url: str) -> Remedy:
    expected = facts.expected_dict
    parts = [f"Require {_approvals(int(expected.get('min_approvals', 1)))} on every merge request"]
    if expected.get("forbid_author_approval"):
        parts.append("stop authors approving their own")
    if expected.get("forbid_committer_approval"):
        parts.append("stop committers approving")
    if expected.get("reset_approvals_on_push"):
        parts.append("remove approvals when new commits are pushed")
    if expected.get("forbid_override"):
        parts.append("stop merge requests changing their approvers")
    change = parts[0] + (", and " + ", ".join(parts[1:]) if parts[1:] else "")
    if facts.github:
        return Remedy(
            key=f"approvals:github:{sorted(expected.items())}",
            change=change.replace("merge request", "pull request"),
            who="repository_admin",
            who_scope=facts.project_path,
            kind="setting",
            place=facts.project_path,
            url=f"{project_url}/settings/rules",
        )
    return Remedy(
        key=f"approvals:{sorted(expected.items())}",
        change=change,
        who="project_maintainer",
        who_scope=facts.project_path,
        kind="setting",
        place=facts.project_path,
        url=f"{project_url}/-/settings/merge_requests",
        detail="Add an approval rule for all eligible users with the approvals required.",
    )


def _privileged_members(facts: Facts, project_url: str) -> Remedy:
    expected = facts.expected_dict
    observed = facts.observed_dict
    most = expected.get("max_privileged")
    privileged = sorted(str(m.get("username")) for m in observed.get("privileged", []))
    inactive = sorted(str(m.get("username")) for m in observed.get("inactive", []))
    github = facts.github
    role = "admin" if github else "Maintainer or Owner"
    changes = []
    if most is not None and len(privileged) > most:
        changes.append(
            f"Reduce {role} access to {most} {'person' if most == 1 else 'people'} or fewer"
        )
    if inactive and expected.get("forbid_inactive_accounts"):
        changes.append("remove inactive accounts")
    change = ", and ".join(changes) or f"Review who holds {role} access"
    detail = f"{role} today: {', '.join(privileged)}." if privileged else None
    if inactive:
        detail = f"{detail or ''} Inactive: {', '.join(inactive)}.".strip()
    return Remedy(
        # Projects with the same people usually inherit them from one group.
        key=f"privileged:{most}:{_parent(facts.project_path)}:{','.join(privileged)}",
        change=change,
        who="repository_admin" if github else "group_owner",
        who_scope=_parent(facts.project_path),
        kind="setting",
        place=facts.project_path,
        url=f"{project_url}/settings/access" if github else f"{project_url}/-/project_members",
        detail=detail,
    )


def _idle_privileged(facts: Facts, project_url: str) -> Remedy:
    idle = sorted(str(m.get("username")) for m in facts.observed_dict.get("failing", []))
    github = facts.github
    role = "admin" if github else "Maintainer or Owner"
    return Remedy(
        key=f"idle:{_parent(facts.project_path)}:{','.join(idle)}",
        change=f"Remove {role} access from people who no longer use it",
        who="repository_admin" if github else "group_owner",
        who_scope=_parent(facts.project_path),
        kind="setting",
        place=facts.project_path,
        url=f"{project_url}/settings/access" if github else f"{project_url}/-/project_members",
        detail=f"No recent activity: {', '.join(idle)}." if idle else None,
    )


def _access_tokens(facts: Facts, project_url: str) -> Remedy:
    names = sorted(str(token.get("name")) for token in facts.observed_dict.get("tokens", []))
    return Remedy(
        key=f"tokens:{sorted(facts.expected_dict.items())}",
        change="Replace project access tokens that break the token rules",
        who="project_maintainer",
        who_scope=facts.project_path,
        kind="setting",
        place=facts.project_path,
        url=f"{project_url}/-/settings/access_tokens",
        detail=facts.reason if not names else f"{facts.reason} Tokens: {', '.join(names)}.",
    )


def _security_policy(facts: Facts, origin: str) -> Remedy:
    top = _top(facts.project_path)
    expected = facts.expected_dict
    url = f"{origin}/groups/{top}/-/security/policies"
    if facts.rule_type == "gitlab.security_policy.scan_execution":
        scans = [_SCANS.get(scan, scan) for scan in expected.get("scans", [])]
        return Remedy(
            key=f"scan_policy:{origin}/{top}:{','.join(expected.get('scans', []))}",
            change=f"Add a scan execution policy to group {top} that runs "
            f"{' and '.join(scans) or 'the required scans'} on every default branch",
            who="policy_project_maintainer",
            who_scope=top,
            kind="setting",
            place=f"group {top}'s security policy project",
            url=url,
        )
    extra = []
    if expected.get("forbid_author_approval"):
        extra.append("stops authors approving")
    if expected.get("forbid_committer_approval"):
        extra.append("stops committers approving")
    tail = f" and {' and '.join(extra)}" if extra else ""
    return Remedy(
        key=f"approval_policy:{origin}/{top}:{sorted(expected.items())}",
        change=f"Add an approval policy to group {top} that requires "
        f"{_approvals(int(expected.get('min_approvals', 1)))} on every merge request to "
        f"protected branches{tail}",
        who="policy_project_maintainer",
        who_scope=top,
        kind="setting",
        place=f"group {top}'s security policy project",
        url=url,
    )


_PAST = {
    "gitlab.change.reviewed": (
        "Past changes reached the default branch without review",
        "To stop new ones: require approval from someone other than the author, and allow "
        "changes only through merge requests.",
    ),
    "gitlab.change.pipeline_passed": (
        "Past changes reached the default branch without a passing pipeline",
        "To stop new ones: run a pipeline on every change and require it to pass before merging.",
    ),
    "gitlab.change.deployed_after_review": (
        "Past production deployments shipped changes that were not reviewed",
        "To stop new ones: deploy only reviewed merge requests, approved by someone other than "
        "the author.",
    ),
}


def _past_activity(facts: Facts, project_url: str) -> Remedy:
    change, prevent = _PAST[facts.rule_type]
    window = facts.expected_dict.get("window_days")
    clears_on = None
    if facts.newest_failure is not None and isinstance(window, int):
        clears_on = facts.newest_failure.date() + timedelta(days=window + 1)
    return Remedy(
        key=f"past:{facts.rule_type}",
        change=change,
        who=_project_admin(facts),
        who_scope=facts.project_path,
        kind="past_activity",
        place=facts.project_path,
        url=_branch_rules_url(facts, project_url),
        detail=f"{prevent} {facts.reason or ''}".strip(),
        clears_on=clears_on,
    )


def remedy(facts: Facts) -> Remedy | None:
    """The change that clears one open finding, or None when there is nothing to ask for yet."""
    origin = _origin(facts.base_url)
    project_url = f"{origin}/{facts.project_path}"
    if facts.outcome == "unknown":
        if facts.project_state != "missing":
            return None
        return Remedy(
            key=f"removed:{origin}",
            change="These projects no longer exist; their findings close by themselves after "
            "three project discoveries miss them",
            who="nobody",
            who_scope="",
            kind="not_a_problem",
            place=facts.project_path,
            url=None,
        )
    if facts.outcome != "fail":
        return None
    rule_type = facts.rule_type
    if rule_type == "gitlab.group.two_factor_required":
        return _two_factor(facts, origin)
    if rule_type == "gitlab.project.merge_request_approvals":
        return _merge_request_approvals(facts, project_url)
    if rule_type == "gitlab.project.privileged_members":
        return _privileged_members(facts, project_url)
    if rule_type == "gitlab.project.access_tokens":
        return _access_tokens(facts, project_url)
    if rule_type == "gitlab.change.privileged_active":
        return _idle_privileged(facts, project_url)
    if rule_type.startswith("gitlab.security_policy."):
        return _security_policy(facts, origin)
    if rule_type in PAST_ACTIVITY:
        return _past_activity(facts, project_url)
    if rule_type == "gitlab.project.visibility":
        allowed = facts.expected_dict.get("allowed") or []
        words = " or ".join(str(level) for level in allowed) or "a level the rule allows"
        return Remedy(
            key=f"visibility:{facts.provider}:{','.join(map(str, allowed))}",
            change=f"Set visibility to {words}",
            who=_project_admin(facts),
            who_scope=facts.project_path,
            kind="setting",
            place=facts.project_path,
            url=f"{project_url}/settings" if facts.github else f"{project_url}/edit",
            baluarte_fix=True,
        )
    if rule_type == "gitlab.branch.default_protected":
        return Remedy(
            key=f"protected_branch:{facts.provider}",
            change="Protect the default branch",
            who=_project_admin(facts),
            who_scope=facts.project_path,
            kind="setting",
            place=facts.project_path,
            url=_branch_rules_url(facts, project_url),
            baluarte_fix=True,
        )
    # Anything else: one request per rule and project, worded by the evaluation.
    return Remedy(
        key=f"other:{rule_type}:{facts.project_path}",
        change=facts.reason or "Change the setting this rule checks",
        who=_project_admin(facts),
        who_scope=facts.project_path,
        kind="setting",
        place=facts.project_path,
        url=project_url,
    )


def _later(first: date | None, second: date) -> date:
    return second if first is None else max(first, second)


def requests(rows: Iterable[Facts]) -> list[Request]:
    """Group open findings into requests, the most findings and the worst severity first."""
    by_key: dict[str, Request] = {}
    places: dict[tuple[str, str], Place] = {}
    for facts in rows:
        found = remedy(facts)
        if found is None:
            continue
        request = by_key.get(found.key)
        if request is None:
            request = by_key[found.key] = Request(
                key=found.key,
                change=found.change,
                who=found.who,
                who_scope=found.who_scope,
                kind=found.kind,
                severity=facts.severity,
                baluarte_fix=found.baluarte_fix,
            )
        elif SEVERITY_RANK.get(facts.severity, 0) > SEVERITY_RANK.get(request.severity, 0):
            request.severity = facts.severity
        place = places.get((found.key, found.place))
        if place is None:
            place = places[(found.key, found.place)] = Place(
                label=found.place, url=found.url, detail=found.detail
            )
            request.places.append(place)
        place.finding_ids.append(facts.finding_id)
        if found.clears_on is not None:
            place.clears_on = _later(place.clears_on, found.clears_on)
            request.clears_on = _later(request.clears_on, found.clears_on)
    for request in by_key.values():
        request.places.sort(key=lambda place: place.label)
        # One person makes a change in many places; name them by role when there are several.
        if len(request.places) > 1 and request.who in ("project_maintainer", "repository_admin"):
            request.who_scope = ""
    return sorted(
        by_key.values(),
        key=lambda r: (
            _KIND_ORDER[r.kind],
            -SEVERITY_RANK.get(r.severity, 0),
            -r.finding_count,
            r.key,
        ),
    )


def who_text(who: Who, scope: str) -> str:
    """Who makes a change, in words; ``scope`` names the group, organization or project."""
    match who:
        case "instance_admin":
            return "A GitLab instance administrator"
        case "group_owner":
            return f"An owner of group {scope}" if scope else "A group owner"
        case "organization_owner":
            return f"An owner of organization {scope}" if scope else "An organization owner"
        case "policy_project_maintainer":
            return (
                f"A maintainer of group {scope}'s security policy project"
                if scope
                else "A maintainer of the group's security policy project"
            )
        case "project_maintainer":
            return f"A maintainer of {scope}" if scope else "A maintainer of each project"
        case "repository_admin":
            return f"An admin of {scope}" if scope else "An admin of each repository"
        case "nobody":
            return "Nobody"


def day_text(day: date) -> str:
    return f"{day.day} {day:%b %Y}"


def finding_ref(finding_id: int, base: str | None) -> str:
    """A link to a finding when Baluarte's address ``base`` is known, else its number."""
    return f"{base}/findings/{finding_id}" if base else f"#{finding_id}"


def message(request: Request, base: str | None) -> tuple[str, str]:
    """The subject and plain-text body asking for a request's change; ``base`` is Baluarte's
    address, for links to the findings, when it is known."""
    count = request.finding_count
    lines = [
        request.change,
        "",
        f"Who: {who_text(request.who, request.who_scope)}.",
        f"Why: {count} open compliance finding{'' if count == 1 else 's'} "
        f"({request.severity} severity) clear once this is done.",
    ]
    if request.kind == "past_activity":
        lines.append(
            "These record past changes, which cannot be undone; they clear by themselves"
            + (f" on {day_text(request.clears_on)}" if request.clears_on else "")
            + ". The setting below stops new ones."
        )
    lines += ["", "Where:"]
    for place in request.places:
        lines.append(f"- {place.label}" + (f": {place.url}" if place.url else ""))
        if place.detail:
            lines.append(f"  {place.detail}")
        if place.clears_on and request.kind == "past_activity":
            lines.append(f"  Clears on {day_text(place.clears_on)}.")
        found = ", ".join(finding_ref(i, base) for i in sorted(place.finding_ids))
        lines.append(f"  Finding{'' if len(place.finding_ids) == 1 else 's'}: {found}")
    lines += ["", "Sent from Baluarte" + (f": {base}/changes-to-request" if base else ".")]
    return request.change, "\n".join(lines)
