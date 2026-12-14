"""The GitHub writer for fixes (ADR-0027, docs/GITHUB_FIXES.md).

It sends only the two fix requests, each once: never retried, redirects not followed, and only the
method, path and status logged. Its token is minted for one repository with repository
administration write. Reads, including the check after a write, go through ``GitHubClient`` with a
collection token. Values are fixed here rather than taken from the caller, so it can make a
repository less visible but never more, and can only add a ruleset, never change or remove one.
"""

import logging
import re
from typing import Any, Self

import httpx

from baluarte import __version__
from baluarte.configuration.write_tokens import switch_on
from baluarte.integrations.github.client import API_URL, API_VERSION, AppAuth
from baluarte.integrations.gitlab.client import GitLabError
from baluarte.integrations.gitlab.writer import WriteResult
from baluarte.sandbox import refuse

__all__ = [
    "GITHUB_TEMPLATE_WRITES",
    "GITHUB_WRITES",
    "RESTRICTED",
    "RULESET_RULES",
    "GitHubWriter",
    "WriteResult",
    "ruleset_body",
    "ruleset_name",
]

logger = logging.getLogger(__name__)

GITHUB_WRITES = "BALUARTE_GITHUB_WRITES"
GITHUB_TEMPLATE_WRITES = "BALUARTE_GITHUB_TEMPLATE_WRITES"
# The visibility levels a repository may be restricted to; internal exists on Enterprise Cloud.
RESTRICTED = ("private", "internal")
FULL_NAME = re.compile(r"^[A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100}$")


def writes_enabled() -> bool:
    """Whether this deployment allows fixes on GitHub (``BALUARTE_GITHUB_WRITES``)."""
    return switch_on(GITHUB_WRITES)


def template_writes_enabled() -> bool:
    """Whether this deployment allows change sets on GitHub (docs/GITHUB_CHANGE_SETS.md)."""
    return switch_on(GITHUB_TEMPLATE_WRITES)


def ruleset_name(branch: str) -> str:
    return f"Baluarte: protect {branch}"


# The rules the fix's ruleset applies, in the order it sends them.
RULESET_RULES = ("deletion", "non_fast_forward", "pull_request")


def ruleset_body(branch: str) -> dict[str, Any]:
    """The ruleset that keeps ``branch`` from deletion and force pushes and takes changes by pull
    request only (no required approvals), with no bypass."""
    return {
        "name": ruleset_name(branch),
        "target": "branch",
        "enforcement": "active",
        "conditions": {"ref_name": {"include": [f"refs/heads/{branch}"], "exclude": []}},
        "rules": [
            {"type": "deletion"},
            {"type": "non_fast_forward"},
            {
                "type": "pull_request",
                "parameters": {
                    "required_approving_review_count": 0,
                    "dismiss_stale_reviews_on_push": False,
                    "require_code_owner_review": False,
                    "require_last_push_approval": False,
                    "required_review_thread_resolution": False,
                },
            },
        ],
        "bypass_actors": [],
    }


def _full_name(full_name: str) -> str:
    if not FULL_NAME.fullmatch(full_name):
        raise ValueError("a repository is named owner/name")
    return full_name


class GitHubWriter:
    def __init__(
        self,
        auth: AppAuth,
        timeout_seconds: float = 15.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        refuse("Writing to GitHub")
        if auth.repository_id is None:
            raise ValueError("a fix's token is minted for one repository")
        self._auth = auth
        self._http = httpx.Client(
            base_url=API_URL,
            headers={
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": API_VERSION,
                "User-Agent": f"baluarte/{__version__}",
            },
            timeout=httpx.Timeout(timeout_seconds),
            follow_redirects=False,
            transport=transport,
        )

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def _send(self, method: str, path: str, body: dict[str, Any]) -> WriteResult:
        try:
            authorization = self._auth.header(self._http)
        except GitLabError as error:
            return WriteResult(method, path, None, error=f"no token to write with: {error}")
        try:
            response = self._http.request(
                method, path, json=body, headers={"Authorization": authorization}
            )
        except httpx.TransportError as error:
            logger.warning("github: %s %s failed (%s)", method, path, type(error).__name__)
            return WriteResult(
                method, path, None, error=f"could not reach GitHub ({type(error).__name__})"
            )
        try:
            answer = response.json()
        except ValueError:
            answer = None
        logger.info("github: %s %s -> %s", method, path, response.status_code)
        return WriteResult(method, path, response.status_code, answer)

    def restrict_visibility(self, full_name: str, visibility: str) -> WriteResult:
        if visibility not in RESTRICTED:
            raise ValueError("a repository is only ever restricted, to private or internal")
        return self._send("PATCH", f"/repos/{_full_name(full_name)}", {"visibility": visibility})

    def protect_branch(self, full_name: str, branch: str) -> WriteResult:
        """Add an active ruleset that keeps ``branch`` from deletion and force pushes and takes
        changes by pull request only, with no bypass."""
        if not branch or any(c in branch for c in "*?[]\\") or branch.startswith("refs/"):
            raise ValueError("one branch by name, without wildcards")
        return self._send("POST", f"/repos/{_full_name(full_name)}/rulesets", ruleset_body(branch))
