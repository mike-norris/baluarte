"""Each Bitbucket repository's settings, as evidence for the branch, review and member rules.

Read-only:

- **Branch restrictions** that apply to the default branch. Pushes, force pushes and deletion are
  enforced on every plan; merge checks (required approvals and passing builds) only warn on Free
  and block a merge only on a paid plan with *Prevent a merge with unresolved merge checks* on
  (``enforce_merge_checks``). A restriction applies by glob pattern or by branch type, through the
  repository's branching model.
- **Repository permissions**, listed once for the workspace: who holds ``admin``.

A repository whose settings could not be read is never treated as protected or unprotected.
"""

from collections.abc import Mapping
from fnmatch import fnmatchcase
from typing import Any

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from baluarte.db.models import GitLabInstance, GitLabProject
from baluarte.evidence.observations import Observed, Provenance, record
from baluarte.integrations.bitbucket.client import BitbucketClient, workspace_of
from baluarte.integrations.gitlab.client import (
    Forbidden,
    GitLabError,
    NotFound,
    RateLimited,
    Unauthorized,
)

BRANCH_SOURCE = "GET /repositories/:ws/:repo/branch-restrictions"
MEMBERS_SOURCE = "GET /workspaces/:ws/permissions/repositories"
# Restrictions Bitbucket enforces on every plan, by what each protects against.
PROTECTING = {
    "push": "push restriction",
    "restrict_merges": "merge restriction",
    "force": "no force pushes",
    "delete": "no deletion",
}
PERMISSIONS = ("admin", "write", "read")


def _status(error: GitLabError) -> str:
    if isinstance(error, Unauthorized | Forbidden):
        return "forbidden"
    if isinstance(error, NotFound):
        return "not_found"
    return "failed"


def _models(client: BitbucketClient, full_name: str) -> dict[str, str]:
    """The branching model's branch names by type (``development``, ``production``)."""
    body = client.get_json(f"/repositories/{full_name}/effective-branching-model")
    found: dict[str, str] = {}
    for kind in ("development", "production"):
        entry = body.get(kind) if isinstance(body, dict) else None
        branch = entry.get("branch") if isinstance(entry, dict) else None
        name = branch.get("name") if isinstance(branch, dict) else None
        if isinstance(name, str):
            found[kind] = name
    return found


def _applies(entry: dict[str, Any], branch: str, models: dict[str, str] | None) -> bool:
    if entry.get("branch_match_kind") == "branching_model":
        kind = entry.get("branch_type")
        return models is not None and isinstance(kind, str) and models.get(kind) == branch
    pattern = entry.get("pattern")
    return isinstance(pattern, str) and fnmatchcase(branch, pattern)


def _count(restrictions: list[dict[str, Any]], kind: str) -> int:
    values = [r["value"] for r in restrictions if r["kind"] == kind and isinstance(r["value"], int)]
    return max(values, default=0)


def read_branch(client: BitbucketClient, row_id: int, full_name: str, branch: str) -> Observed:
    """One repository's default-branch observation. Rate limits are raised, not recorded."""
    ref = f"/repositories/{full_name}/branch-restrictions"
    try:
        entries = [
            entry
            for page in client.paginate(ref)
            for entry in page
            if isinstance(entry, dict) and isinstance(entry.get("kind"), str)
        ]
        by_model = any(e.get("branch_match_kind") == "branching_model" for e in entries)
        models = _models(client, full_name) if by_model else None
    except RateLimited:
        raise
    except GitLabError as error:
        return Observed(row_id, BRANCH_SOURCE, ref, _status(error), error=str(error))
    # People and groups exempted from a restriction are left out of the evidence.
    restrictions = [
        {
            "kind": entry["kind"],
            "value": entry.get("value") if isinstance(entry.get("value"), int) else None,
            "match": entry.get("pattern")
            if entry.get("branch_match_kind") != "branching_model"
            else f"branch type {entry.get('branch_type')}",
        }
        for entry in entries
        if _applies(entry, branch, models)
    ]
    kinds = {r["kind"] for r in restrictions}
    names = sorted({PROTECTING[kind] for kind in kinds if kind in PROTECTING})
    return Observed(
        row_id,
        BRANCH_SOURCE,
        ref,
        "ok",
        payload={
            "branch": branch,
            "protected": bool(names),
            "rules": [{"name": name} for name in names],
            "restrictions": restrictions,
            "required_approvals": _count(restrictions, "require_approvals_to_merge"),
            "required_builds": _count(restrictions, "require_passing_builds_to_merge"),
            "merge_checks_enforced": "enforce_merge_checks" in kinds,
            "reset_approvals_on_change": "reset_pullrequest_approvals_on_change" in kinds,
        },
    )


def _permissions(client: BitbucketClient, workspace: str) -> dict[str, list[dict[str, str]]]:
    """Each repository's members and permission, by the repository's full name."""
    found: dict[str, list[dict[str, str]]] = {}
    for page in client.paginate(_members_ref(workspace)):
        for entry in page:
            repo = entry.get("repository") if isinstance(entry, dict) else None
            user = entry.get("user") if isinstance(entry, dict) else None
            permission = entry.get("permission") if isinstance(entry, dict) else None
            if not isinstance(repo, dict) or not isinstance(user, dict):
                continue
            name = repo.get("full_name")
            login = user.get("nickname") or user.get("display_name")
            if isinstance(name, str) and isinstance(login, str) and permission in PERMISSIONS:
                found.setdefault(name, []).append({"username": login, "permission": permission})
    return found


def _members_ref(workspace: str) -> str:
    return f"/workspaces/{workspace}/permissions/repositories"


def _members(row_id: int, workspace: str, members: list[dict[str, str]]) -> Observed:
    levels = {level: 0 for level in PERMISSIONS}
    for member in members:
        levels[member["permission"]] += 1
    return Observed(
        row_id,
        MEMBERS_SOURCE,
        _members_ref(workspace),
        "ok",
        payload={
            "privileged": sorted(
                ({"username": m["username"]} for m in members if m["permission"] == "admin"),
                key=lambda m: m["username"],
            ),
            # Bitbucket does not report whether an account is active.
            "inactive": [],
            "by_access_level": levels,
        },
    )


def _targets(engine: Engine, instance_id: int) -> list[tuple[int, str, str | None]]:
    with Session(engine) as db:
        return [
            (row.id, row.path_with_namespace, row.default_branch)
            for row in db.scalars(
                select(GitLabProject)
                .where(GitLabProject.instance_id == instance_id, GitLabProject.state == "active")
                .order_by(GitLabProject.id)
            )
        ]


def read_settings(
    client: BitbucketClient,
    engine: Engine,
    connection: GitLabInstance,
    provenance: Provenance | None = None,
) -> dict[str, dict[str, int]]:
    """Read and record every active repository's settings; counts by part and status."""
    workspace = workspace_of(connection.base_url)
    counts: dict[str, dict[str, int]] = {"branches": {}, "permissions": {}}
    targets = _targets(engine, connection.id)
    try:
        permissions: dict[str, list[dict[str, str]]] | None = _permissions(client, workspace)
        failure = None
    except RateLimited:
        raise
    except GitLabError as error:
        permissions, failure = None, error
    for row_id, full_name, branch in targets:
        observed = []
        if branch is not None:
            observed.append(read_branch(client, row_id, full_name, branch))
        if permissions is not None:
            observed.append(_members(row_id, workspace, permissions.get(full_name, [])))
        elif failure is not None:
            observed.append(
                Observed(
                    row_id,
                    MEMBERS_SOURCE,
                    _members_ref(workspace),
                    _status(failure),
                    error=str(failure),
                )
            )
        with Session(engine) as db:
            record(db, connection.id, "project_id", observed, provenance)
            db.commit()
        for item in observed:
            part = counts["branches" if item.source == BRANCH_SOURCE else "permissions"]
            part[item.collection_status] = part.get(item.collection_status, 0) + 1
    return counts


def unread(counts: Mapping[str, int]) -> int:
    """Repositories whose part was not read."""
    return sum(count for status, count in counts.items() if status != "ok")
