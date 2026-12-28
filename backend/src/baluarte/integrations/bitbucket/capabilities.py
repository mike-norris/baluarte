"""Bitbucket Cloud capability detection (docs/BITBUCKET_INTEGRATION.md).

Records what Bitbucket answers, in the GitLab snapshot's shape, so freshness and the Connections
page report every provider the same way. Members' two-step verification is never reported by
Bitbucket's API, so that probe is always ``unsupported``.
"""

from datetime import UTC, datetime
from typing import Any

from baluarte.integrations.bitbucket.client import PAGE_SIZE, BitbucketClient
from baluarte.integrations.gitlab.capabilities import (
    CapabilitySnapshot,
    Probe,
    ProbeStatus,
    TokenUser,
)
from baluarte.integrations.gitlab.client import Forbidden, GitLabError, NotFound, Unauthorized

CORE_PROBES = (
    "workspace.read",
    "repos.list",
    "repos.visibility",
    "repos.default_branch",
    "branch_restrictions.read",
)
VERSION = "bitbucket.org"


def _failed(endpoint: str, error: GitLabError) -> Probe:
    status: ProbeStatus
    if isinstance(error, Unauthorized | Forbidden):
        status = "forbidden"
    elif isinstance(error, NotFound):
        status = "not_found"
    else:
        status = "error"
    return Probe(status=status, endpoint=endpoint, http_status=error.status, detail=str(error))


def _get(
    client: BitbucketClient, endpoint: str, path: str, params: dict[str, Any] | None = None
) -> tuple[Any, Probe]:
    try:
        body = client.get_json(path, params)
    except GitLabError as error:
        return None, _failed(endpoint, error)
    return body, Probe(status="supported", endpoint=endpoint, http_status=200)


def _first_page(
    client: BitbucketClient, endpoint: str, path: str
) -> tuple[list[Any] | None, Probe]:
    body, probe = _get(client, endpoint, path, {"pagelen": PAGE_SIZE})
    values = body.get("values") if isinstance(body, dict) else None
    if probe.status == "supported" and not isinstance(values, list):
        return None, Probe(status="error", endpoint=endpoint, detail="no page of values")
    return values, probe


def _field(endpoint: str, sample: Any, name: str) -> Probe:
    if not isinstance(sample, dict):
        return Probe(status="skipped", endpoint=endpoint, detail="no visible repository to inspect")
    if name in sample:
        return Probe(status="supported", endpoint=endpoint)
    return Probe(status="error", endpoint=endpoint, detail=f"response has no {name!r} field")


def detect(
    client: BitbucketClient, workspace: str, now: datetime | None = None
) -> CapabilitySnapshot:
    checked_at = now or datetime.now(UTC)
    probes: dict[str, Probe] = {}
    user, probes["user.read"] = _get(client, "GET /user", "/user")
    _, probes["workspace.read"] = _get(client, "GET /workspaces/:ws", f"/workspaces/{workspace}")
    if probes["workspace.read"].status != "supported":
        return CapabilitySnapshot(
            status="failed",
            checked_at=checked_at,
            version=VERSION,
            edition=None,
            tier=None,
            error=probes["workspace.read"].detail,
            probes=probes,
        )
    repos, probes["repos.list"] = _first_page(
        client, "GET /repositories/:ws", f"/repositories/{workspace}"
    )
    sample = repos[0] if repos else None
    probes["repos.visibility"] = _field("GET /repositories/:ws", sample, "is_private")
    probes["repos.default_branch"] = _field("GET /repositories/:ws", sample, "mainbranch")
    _, probes["members.list"] = _first_page(
        client, "GET /workspaces/:ws/members", f"/workspaces/{workspace}/members"
    )
    _, probes["permissions.read"] = _first_page(
        client,
        "GET /workspaces/:ws/permissions/repositories",
        f"/workspaces/{workspace}/permissions/repositories",
    )
    endpoint = "GET /repositories/:ws/:repo/branch-restrictions"
    slug = sample.get("slug") if isinstance(sample, dict) else None
    if isinstance(slug, str):
        _, probes["branch_restrictions.read"] = _first_page(
            client, endpoint, f"/repositories/{workspace}/{slug}/branch-restrictions"
        )
    else:
        probes["branch_restrictions.read"] = Probe(
            status="skipped", endpoint=endpoint, detail="no repository to read"
        )
    probes["members.two_factor"] = Probe(
        status="unsupported",
        endpoint="GET /user",
        detail="Bitbucket does not report members' two-step verification",
    )

    token_user = None
    if isinstance(user, dict):
        name = user.get("nickname") or user.get("username")
        # Bitbucket has no administrator view: the token sees what its account can read.
        token_user = TokenUser(username=name if isinstance(name, str) else None, is_admin=False)
    core = all(probes[name].status == "supported" for name in CORE_PROBES)
    return CapabilitySnapshot(
        status="ok" if core else "partial",
        checked_at=checked_at,
        version=VERSION,
        edition=None,
        tier=None,
        error=None,
        probes=probes,
        token_user=token_user,
    )


__all__ = ["CORE_PROBES", "detect"]
