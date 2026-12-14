"""What a change set may write on GitHub (docs/GITHUB_CHANGE_SETS.md#settings-on-github-m252).

Protection and approvals are written only to Baluarte's own ruleset for the default branch, so a
branch that classic protection or another ruleset covers is left to people (``manual``). Topics
are written ``key-value``, since GitHub topics allow only lowercase letters, digits and hyphens;
tag keys and values are already lowercase, but may hold ``.`` or ``_``, which GitHub refuses.
"""

import re
from collections.abc import Iterable
from typing import Any

from baluarte.integrations.github.branches import BRANCH_SOURCE
from baluarte.integrations.github.writer import ruleset_name
from baluarte.policy.evaluation.engine import ProjectFacts

BRANCH_KEYS = frozenset(
    {
        "default_branch_protected",
        "merge_requests.min_approvals",
        "merge_requests.reset_approvals_on_push",
    }
)
CODE_SCANNING = "code_scanning"
CODE_SCANNING_MANUAL = (
    "Code scanning is turned on in GitHub, where a setup and its languages are chosen; "
    "Baluarte does not enable it."
)
_TOPIC = re.compile(r"^[a-z0-9][a-z0-9-]{0,49}$")


def topic_of(key: str, value: str) -> str | None:
    """The GitHub topic for a tag, or None when GitHub would refuse it."""
    topic = f"{key}-{value}"
    return topic if _TOPIC.match(topic) else None


def managed(topic: str, keys: Iterable[str]) -> bool:
    """Whether a GitHub topic belongs to one of the tag keys being synchronized."""
    return any(topic.startswith(f"{key}-") for key in keys)


def _branch(project: ProjectFacts | None) -> dict[str, Any] | None:
    if project is None:
        return None
    observation = project.github.get(BRANCH_SOURCE)
    if observation is None or observation.status != "ok":
        return None
    payload = observation.payload
    if payload is None or payload.get("branch") != project.default_branch:
        return None
    return payload


def branch_skip(project: ProjectFacts | None) -> tuple[str, str] | None:
    """``(code, reason)`` when protection and approvals cannot be written to Baluarte's own
    ruleset, or None when they can."""
    payload = _branch(project)
    if payload is None:
        return None  # The judge already reports why the evidence cannot tell.
    branch = str(payload["branch"])
    if payload.get("classic") is not None:
        return (
            "manual",
            f"Classic branch protection covers {branch}. Baluarte changes only its own ruleset, "
            "so change this on GitHub.",
        )
    rules = payload.get("ruleset_rules") or []
    listed = payload.get("rulesets")
    if listed is None:
        if rules:
            return (
                "unknown",
                "The repository's rulesets could not be listed, so Baluarte's own ruleset "
                "cannot be told from the others.",
            )
        return None
    names = {entry.get("id"): entry.get("name") for entry in listed}
    ours = ruleset_name(branch)
    ids = {rule.get("ruleset_id") for rule in rules}
    others = sorted(
        {str(names.get(id_) or f"ruleset {id_}") for id_ in ids if names.get(id_) != ours}
    )
    if others:
        return (
            "manual",
            f"Another ruleset covers {branch} ({', '.join(others)}). Baluarte changes only its "
            "own ruleset, so change this on GitHub.",
        )
    return None
