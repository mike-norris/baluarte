"""Each repository's release protections, as evidence for release governance (M22.4).

Read in the ``changes`` run of ``github.collect``, after the changes, for every active,
unarchived repository in monitoring scope; every request is a GET
(docs/RELEASE_GOVERNANCE.md#github). The observation has GitLab's source
(``RELEASE_PROTECTION_SOURCE``) and parts, so the release checks and
``gitlab.deployment.triggerer_cannot_approve`` judge both providers:

- ``protected_tags``: the active tag rulesets that apply to the repository, its own and its
  organization's (``GET /repos/{owner}/{repo}/rulesets?targets=tag&includes_parents=true``, then
  each one for its conditions and rules). A ruleset protects tags when it restricts creating,
  updating or deleting them. ``name`` is the include pattern without ``refs/tags/`` (``~ALL`` is
  ``*``), with the ruleset's ``exclude`` patterns. Private repositories on GitHub Free have no
  rulesets: ``unsupported``.
- ``environments``: the repository's environments (``GET /repos/{owner}/{repo}/environments``):
  required reviewers (how many, and whether self-review is prevented) and the wait timer. GitHub
  needs one reviewer's approval, so ``required_approval_count`` is 1 with reviewers and 0
  without. Reviewers' names are left out.
- ``group_environments``: GitHub has none; always an empty list.
- ``pipeline_trigger_approval``: whether whoever started a run may approve its deployment to a
  production environment. ``allowed`` is true when a production environment that requires
  reviewers does not prevent self-review, false when every one prevents it, and null when no
  production environment requires reviewers (nobody approves).

Each part carries its own status; the observation is ``ok`` when every part was read and
``partial`` otherwise.
"""

from collections.abc import Callable, Sequence
from typing import Any

from sqlalchemy import Engine
from sqlalchemy.orm import Session

from baluarte.db.models import GitLabInstance
from baluarte.evidence.observations import Observed, Provenance, record
from baluarte.integrations.github.branches import _plan_refused
from baluarte.integrations.github.client import GitHubClient
from baluarte.integrations.github.repositories import targets
from baluarte.integrations.gitlab.client import (
    Forbidden,
    GitLabError,
    InvalidResponse,
    NotFound,
    RateLimited,
    Unauthorized,
)
from baluarte.integrations.gitlab.release_protections import PARTS, RELEASE_PROTECTION_SOURCE

# Rule types that keep a tag from being created, moved or deleted by anyone without bypass.
TAG_RULES = frozenset({"creation", "update", "deletion", "non_fast_forward"})


def _status(error: GitLabError) -> str:
    if _plan_refused(error):
        return "unsupported"
    if isinstance(error, Unauthorized | Forbidden):
        return "forbidden"
    if isinstance(error, NotFound):
        return "not_found"
    return "failed"


def _read(fetch: Callable[[], dict[str, Any]]) -> dict[str, Any]:
    try:
        return {"status": "ok", **fetch()}
    except RateLimited:
        raise
    except GitLabError as error:
        return {"status": _status(error), "error": str(error)}


def tag_pattern(pattern: str) -> str:
    """A ruleset ref pattern as a tag name pattern."""
    if pattern == "~ALL":
        return "*"
    return pattern.removeprefix("refs/tags/")


def summarise_ruleset(body: Any) -> list[dict[str, Any]]:
    """The tag patterns one ruleset protects; none when it is not active or restricts nothing."""
    if not isinstance(body, dict) or body.get("enforcement") != "active":
        return []
    if body.get("target") != "tag":
        return []
    rules = sorted(
        {
            rule["type"]
            for rule in body.get("rules") or []
            if isinstance(rule, dict) and rule.get("type") in TAG_RULES
        }
    )
    if not rules:
        return []
    conditions = body.get("conditions")
    ref_name = conditions.get("ref_name") if isinstance(conditions, dict) else None
    include = ref_name.get("include") if isinstance(ref_name, dict) else None
    exclude = ref_name.get("exclude") if isinstance(ref_name, dict) else None
    excluded = sorted(tag_pattern(item) for item in exclude or [] if isinstance(item, str))
    return [
        {
            "name": tag_pattern(item),
            "exclude": excluded,
            "rules": rules,
            "ruleset_id": body.get("id") if isinstance(body.get("id"), int) else None,
            "source_type": body.get("source_type")
            if isinstance(body.get("source_type"), str)
            else None,
            "create_access_levels": None,
        }
        for item in include or []
        if isinstance(item, str)
    ]


def summarise_environment(item: dict[str, Any]) -> dict[str, Any]:
    reviewers = 0
    prevent_self_review: bool | None = None
    wait_timer: int | None = None
    for rule in item.get("protection_rules") or []:
        if not isinstance(rule, dict):
            continue
        if rule.get("type") == "required_reviewers":
            reviewers = len(rule.get("reviewers") or [])
            value = rule.get("prevent_self_review")
            prevent_self_review = value if isinstance(value, bool) else None
        elif rule.get("type") == "wait_timer" and type(rule.get("wait_timer")) is int:
            wait_timer = rule["wait_timer"]
    policy = item.get("deployment_branch_policy")
    return {
        "name": item["name"],
        "required_approval_count": 1 if reviewers else 0,
        "reviewers": reviewers,
        "prevent_self_review": prevent_self_review,
        "wait_timer": wait_timer,
        "deployment_branch_policy": (
            {key: policy.get(key) for key in ("protected_branches", "custom_branch_policies")}
            if isinstance(policy, dict)
            else None
        ),
        "approval_rules": [],
        "deploy_access_levels": None,
    }


def trigger_approval(environments: dict[str, Any], production: Sequence[str]) -> dict[str, Any]:
    """Whether whoever starts a run may approve a production deployment (module docstring)."""
    if environments["status"] != "ok":
        return {"status": environments["status"], "error": environments.get("error")}
    reviewed = [
        item
        for item in environments["items"]
        if item["name"] in production and item["required_approval_count"]
    ]
    if not reviewed:
        return {"status": "ok", "allowed": None, "environments": []}
    return {
        "status": "ok",
        "allowed": any(item["prevent_self_review"] is not True for item in reviewed),
        "environments": sorted(item["name"] for item in reviewed),
    }


def read_protections(
    client: GitHubClient, row_id: int, full_name: str, production: Sequence[str]
) -> Observed:
    """One repository's release protections. Rate limits are raised, not recorded."""
    base = f"/repos/{full_name}"

    def tags() -> dict[str, Any]:
        listed = [
            entry
            for page in client.paginate(
                f"{base}/rulesets", {"targets": "tag", "includes_parents": "true"}
            )
            for entry in page
            if isinstance(entry, dict) and isinstance(entry.get("id"), int)
        ]
        items = []
        for entry in listed:
            if entry.get("target") not in (None, "tag") or entry.get("enforcement") != "active":
                continue
            body = client.get_json(f"{base}/rulesets/{entry['id']}", {"includes_parents": "true"})
            items.extend(summarise_ruleset(body))
        return {"items": sorted(items, key=lambda item: (item["name"], item["ruleset_id"] or 0))}

    def environments() -> dict[str, Any]:
        body = client.get_json(f"{base}/environments", {"per_page": 100})
        if not isinstance(body, dict) or not isinstance(body.get("environments"), list):
            raise InvalidResponse("GET .../environments did not list environments")
        items = [
            summarise_environment(item)
            for item in body["environments"]
            if isinstance(item, dict) and isinstance(item.get("name"), str)
        ]
        return {"items": sorted(items, key=lambda item: item["name"])}

    read_environments = _read(environments)
    payload = {
        "protected_tags": _read(tags),
        "environments": read_environments,
        "group_environments": {"status": "ok", "groups": []},
        "pipeline_trigger_approval": trigger_approval(read_environments, production),
    }
    complete = all(payload[name]["status"] in ("ok", "unsupported") for name in PARTS)
    return Observed(
        target_id=row_id,
        source=RELEASE_PROTECTION_SOURCE,
        source_ref=base,
        collection_status="ok" if complete else "partial",
        payload=payload,
    )


def read_release_protections(
    client: GitHubClient,
    engine: Engine,
    connection: GitLabInstance,
    production: Sequence[str],
    provenance: Provenance | None = None,
) -> dict[str, int]:
    """Read and record every eligible repository's release protections; counts by status."""
    counts: dict[str, int] = {}
    for row_id, full_name, _, in_scope in targets(engine, connection.id):
        if not in_scope:
            continue
        observed = read_protections(client, row_id, full_name, production)
        with Session(engine) as db:
            record(db, connection.id, "project_id", [observed], provenance)
            db.commit()
        counts[observed.collection_status] = counts.get(observed.collection_status, 0) + 1
    return counts
