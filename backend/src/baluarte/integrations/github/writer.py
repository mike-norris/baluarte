"""The GitHub writers for fixes (ADR-0027, docs/GITHUB_FIXES.md) and change sets (ADR-0028,
docs/GITHUB_CHANGE_SETS.md).

Each sends only its own requests, each once: redirects are not followed, and only the method, path
and status are logged. Its token is minted for one repository with repository administration
write. Reads, including the check after a write, go through ``GitHubClient`` with a collection
token. The fix writer's values are fixed here, so it can make a repository less visible but never
more, and can only add a ruleset. The change set writer changes only the settings change sets put
in force, and rulesets only by the name Baluarte gives its own; the caller retries.
"""

import logging
import re
from typing import Any, Self
from urllib.parse import quote

import httpx

from baluarte import __version__
from baluarte.configuration.write_tokens import switch_on
from baluarte.integrations.github.client import API_URL, API_VERSION, AppAuth, TokenAuth
from baluarte.integrations.gitlab.client import GitLabError
from baluarte.integrations.gitlab.writer import WriteResult
from baluarte.sandbox import refuse_network, sandbox_mode

__all__ = [
    "GITHUB_ISSUE_WRITES",
    "GITHUB_LABEL_WRITES",
    "GITHUB_TEMPLATE_WRITES",
    "GITHUB_WRITES",
    "RESTRICTED",
    "RULESET_RULES",
    "GitHubIssueWriter",
    "GitHubLabelWriter",
    "GitHubTemplateWriter",
    "GitHubWriter",
    "WriteResult",
    "ruleset_body",
    "ruleset_name",
]

logger = logging.getLogger(__name__)

GITHUB_WRITES = "BALUARTE_GITHUB_WRITES"
GITHUB_TEMPLATE_WRITES = "BALUARTE_GITHUB_TEMPLATE_WRITES"
GITHUB_LABEL_WRITES = "BALUARTE_GITHUB_LABEL_WRITES"
GITHUB_ISSUE_WRITES = "BALUARTE_GITHUB_ISSUE_WRITES"
# The visibility levels a repository may be restricted to; internal exists on Enterprise Cloud.
RESTRICTED = ("private", "internal")
FULL_NAME = re.compile(r"^[A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100}$")
_RULESET_ID = re.compile(r"^[0-9]{1,18}$")


def writes_enabled() -> bool:
    """Whether this deployment allows fixes on GitHub (``BALUARTE_GITHUB_WRITES``)."""
    return switch_on(GITHUB_WRITES)


def template_writes_enabled() -> bool:
    """Whether this deployment allows change sets on GitHub (docs/GITHUB_CHANGE_SETS.md)."""
    return switch_on(GITHUB_TEMPLATE_WRITES)


def label_writes_enabled() -> bool:
    """Whether this deployment allows label plans on GitHub (docs/GITHUB_CHANGE_SETS.md)."""
    return switch_on(GITHUB_LABEL_WRITES)


def issue_writes_enabled() -> bool:
    """Whether this deployment allows change requests to open GitHub issues
    (docs/CHANGES_TO_REQUEST.md)."""
    return switch_on(GITHUB_ISSUE_WRITES)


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


def _branch(branch: str) -> str:
    if not branch or any(c in branch for c in "*?[]\\") or branch.startswith("refs/"):
        raise ValueError("one branch by name, without wildcards")
    return branch


def _ruleset(ruleset_id: int) -> str:
    if not _RULESET_ID.fullmatch(str(ruleset_id)):
        raise ValueError("a ruleset ID is a positive number")
    return str(ruleset_id)


class _RepositoryWriter:
    def __init__(
        self,
        auth: AppAuth | TokenAuth,
        timeout_seconds: float = 15.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        # The sandbox writes only to its in-process fictional GitHub (change request issues).
        refuse_network("Writing to GitHub", transport)
        if isinstance(auth, AppAuth):
            if auth.repository_id is None:
                raise ValueError("a fix's token is minted for one repository")
        elif not sandbox_mode():
            raise ValueError("GitHub writes use the GitHub App")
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

    def _send(self, method: str, path: str, body: dict[str, Any] | None = None) -> WriteResult:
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
        retry_after = None
        try:
            retry_after = float(response.headers.get("retry-after", ""))
        except ValueError:
            pass
        return WriteResult(method, path, response.status_code, answer, retry_after=retry_after)


class GitHubWriter(_RepositoryWriter):
    """The two fix requests."""

    def restrict_visibility(self, full_name: str, visibility: str) -> WriteResult:
        if visibility not in RESTRICTED:
            raise ValueError("a repository is only ever restricted, to private or internal")
        return self._send("PATCH", f"/repos/{_full_name(full_name)}", {"visibility": visibility})

    def protect_branch(self, full_name: str, branch: str) -> WriteResult:
        """Add an active ruleset that keeps ``branch`` from deletion and force pushes and takes
        changes by pull request only, with no bypass."""
        body = ruleset_body(_branch(branch))
        return self._send("POST", f"/repos/{_full_name(full_name)}/rulesets", body)


SECURITY = ("secret_scanning", "secret_scanning_push_protection")
VISIBILITIES = ("private", "internal", "public")


class GitHubTemplateWriter(_RepositoryWriter):
    """The requests change sets send, each to one repository."""

    def set_visibility(self, full_name: str, visibility: str) -> WriteResult:
        if visibility not in VISIBILITIES:
            raise ValueError("visibility is private, internal or public")
        return self._send("PATCH", f"/repos/{_full_name(full_name)}", {"visibility": visibility})

    def set_topics(self, full_name: str, topics: list[str]) -> WriteResult:
        return self._send(
            "PUT", f"/repos/{_full_name(full_name)}/topics", {"names": sorted(topics)}
        )

    def set_security(self, full_name: str, features: dict[str, bool]) -> WriteResult:
        """Turn secret scanning or push protection on or off."""
        if not features or set(features) - set(SECURITY):
            raise ValueError(f"only {', '.join(SECURITY)}")
        body = {name: {"status": "enabled" if on else "disabled"} for name, on in features.items()}
        return self._send(
            "PATCH", f"/repos/{_full_name(full_name)}", {"security_and_analysis": body}
        )

    def set_vulnerability_alerts(self, full_name: str, on: bool) -> WriteResult:
        """Dependabot alerts, which Dependabot security updates need first."""
        method = "PUT" if on else "DELETE"
        return self._send(method, f"/repos/{_full_name(full_name)}/vulnerability-alerts")

    def set_security_updates(self, full_name: str, on: bool) -> WriteResult:
        method = "PUT" if on else "DELETE"
        return self._send(method, f"/repos/{_full_name(full_name)}/automated-security-fixes")

    def create_ruleset(
        self, full_name: str, branch: str, rules: list[dict[str, Any]]
    ) -> WriteResult:
        body = {**ruleset_body(_branch(branch)), "rules": rules}
        return self._send("POST", f"/repos/{_full_name(full_name)}/rulesets", body)

    def update_ruleset(
        self, full_name: str, ruleset_id: int, rules: list[dict[str, Any]]
    ) -> WriteResult:
        """Replace the rules of Baluarte's own ruleset; its name, target and bypass stay."""
        path = f"/repos/{_full_name(full_name)}/rulesets/{_ruleset(ruleset_id)}"
        return self._send("PUT", path, {"rules": rules})

    def delete_ruleset(self, full_name: str, ruleset_id: int) -> WriteResult:
        path = f"/repos/{_full_name(full_name)}/rulesets/{_ruleset(ruleset_id)}"
        return self._send("DELETE", path)


class GitHubLabelWriter(_RepositoryWriter):
    """The label plan requests: create a label, or change one in place. Nothing is deleted."""

    def create_label(
        self, full_name: str, name: str, color: str, description: str | None
    ) -> WriteResult:
        body = {"name": name, "color": _color(color), "description": description or ""}
        return self._send("POST", f"/repos/{_full_name(full_name)}/labels", body)

    def update_label(
        self,
        full_name: str,
        name: str,
        *,
        color: str,
        description: str,
        new_name: str | None = None,
    ) -> WriteResult:
        body = {"color": _color(color), "description": description}
        if new_name is not None:
            body["new_name"] = new_name
        path = f"/repos/{_full_name(full_name)}/labels/{quote(name, safe='')}"
        return self._send("PATCH", path, body)


class GitHubIssueWriter(_RepositoryWriter):
    """A change request opened as an issue: a title and a body, nothing else."""

    def create_issue(self, full_name: str, title: str, body: str) -> WriteResult:
        return self._send(
            "POST", f"/repos/{_full_name(full_name)}/issues", {"title": title, "body": body}
        )


def _color(color: str) -> str:
    """GitHub takes a label colour as six hex digits without ``#``."""
    value = color.removeprefix("#")
    if not re.fullmatch(r"[0-9A-Fa-f]{6}", value):
        raise ValueError("a label colour is six hex digits")
    return value
