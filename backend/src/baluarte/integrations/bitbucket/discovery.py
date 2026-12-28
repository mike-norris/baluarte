"""Bitbucket discovery: the workspace, its projects, repositories and members (read-only).

Stored in the provider-neutral rows (ADR-0014): the workspace is the top group, each Bitbucket
project a group under it, and each repository a project in its Bitbucket project's group.
Bitbucket identifies everything by UUID; rows are keyed on ``provider_id`` of it. The workspace's
and projects' evidence keeps the UUID; a repository's keeps its path. Repositories are reconciled
by the shared engine; projects and members not listed again become ``missing``.
"""

from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import Engine, func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from baluarte.db.models import GitLabGroup, GitLabInstance, GitLabProject, ProviderMembership
from baluarte.evidence.observations import Observed, Provenance, record
from baluarte.integrations.bitbucket.client import BitbucketClient, provider_id, workspace_of
from baluarte.integrations.gitlab.client import InvalidResponse
from baluarte.integrations.gitlab.discovery import Discovery, ResourceKind, discover

WORKSPACE_SOURCE = "GET /workspaces/:ws"
PROJECTS_SOURCE = "GET /workspaces/:ws/projects"
REPOS_SOURCE = "GET /repositories/:ws"
# A repository as listed, or looked up again by its path.
REPOSITORY_SOURCES = (REPOS_SOURCE, "GET /repositories/:ws/:id")
GROUP_FIELDS = ("gitlab_id", "parent_gitlab_id", "full_path", "name", "visibility")


def _visibility(item: dict[str, Any]) -> str | None:
    private = item.get("is_private")
    if not isinstance(private, bool):
        return None
    return "private" if private else "public"


def _repo_row(instance_id: int, repo: dict[str, Any], workspace_id: int) -> dict[str, Any]:
    repo_id = provider_id(repo.get("uuid"))
    full_name = repo.get("full_name")
    if repo_id is None or not isinstance(full_name, str):
        raise InvalidResponse("Bitbucket returned a repository without a uuid or full_name")
    project = repo.get("project")
    namespace = provider_id(project.get("uuid")) if isinstance(project, dict) else None
    branch = repo.get("mainbranch")
    default_branch = branch.get("name") if isinstance(branch, dict) else None
    return {
        "instance_id": instance_id,
        "gitlab_id": repo_id,
        "namespace_gitlab_id": namespace or workspace_id,
        "namespace_kind": "group",
        "path_with_namespace": full_name,
        "name": str(repo.get("name") or full_name.rsplit("/", 1)[-1]),
        "visibility": _visibility(repo),
        # Bitbucket Cloud has no archived repositories.
        "archived": False,
        "default_branch": default_branch if isinstance(default_branch, str) else None,
        "topics": None,
        "state": "active",
    }


@dataclass(frozen=True)
class _Repositories(ResourceKind):
    """Repositories, looked up again by their stored path: Bitbucket cannot look one up by the
    numeric ID Baluarte keys it on."""

    paths: dict[int, str] = field(default_factory=dict)

    def ref(self, gitlab_id: int) -> str:
        known = self.paths.get(gitlab_id)
        return f"/repositories/{known}" if known else super().ref(gitlab_id)


def repositories(workspace: str, workspace_id: int, paths: dict[int, str]) -> ResourceKind:
    return _Repositories(
        name="repository",
        model=GitLabProject,
        list_path=f"/repositories/{workspace}",
        list_params={},
        lookup_params={},
        to_row=lambda instance_id, repo: _repo_row(instance_id, repo, workspace_id),
        refreshed=(
            "namespace_gitlab_id",
            "namespace_kind",
            "path_with_namespace",
            "name",
            "visibility",
            "archived",
            "default_branch",
        ),
        target="project_id",
        evidence_fields=(
            "gitlab_id",
            "path_with_namespace",
            "name",
            "namespace_gitlab_id",
            "namespace_kind",
            "visibility",
            "archived",
            "default_branch",
        ),
        lookup_path="/repositories/:ws",
        list_source_name=REPOS_SOURCE,
        paths=paths,
    )


@dataclass
class BitbucketDiscovery:
    instance_id: int
    workspace_id: int
    repositories: Discovery
    projects: dict[str, int] = field(default_factory=lambda: {"listed": 0, "missing": 0})
    members: dict[str, int] = field(default_factory=lambda: {"listed": 0, "missing": 0})


def _group_row(
    instance_id: int, item: dict[str, Any], parent: int | None, full_path: str
) -> dict[str, Any]:
    group_id = provider_id(item.get("uuid"))
    if group_id is None:
        raise InvalidResponse(f"Bitbucket returned {full_path} without a uuid")
    return {
        "instance_id": instance_id,
        "gitlab_id": group_id,
        "parent_gitlab_id": parent,
        "full_path": full_path,
        "name": str(item.get("name") or full_path),
        "visibility": _visibility(item),
        # Bitbucket does not report two-step verification for members (ADR-0034).
        "require_two_factor_authentication": None,
        "state": "active",
    }


def _upsert_group(
    db: Session,
    instance_id: int,
    row: dict[str, Any],
    uuid: str,
    source: str,
    source_ref: str,
    provenance: Provenance | None,
) -> None:
    statement = pg_insert(GitLabGroup).values(row)
    group_id = db.execute(
        statement.on_conflict_do_update(
            index_elements=[GitLabGroup.instance_id, GitLabGroup.gitlab_id],
            set_={
                "parent_gitlab_id": statement.excluded.parent_gitlab_id,
                "full_path": statement.excluded.full_path,
                "name": statement.excluded.name,
                "visibility": statement.excluded.visibility,
                "state": "active",
                "last_seen_at": func.now(),
                "last_error": None,
                "last_error_at": None,
            },
        ).returning(GitLabGroup.id)
    ).scalar_one()
    payload = {key: row[key] for key in GROUP_FIELDS} | {"uuid": uuid}
    record(
        db,
        instance_id,
        "group_id",
        [
            Observed(
                target_id=group_id,
                source=source,
                source_ref=source_ref,
                collection_status="ok",
                payload=payload,
            )
        ],
        provenance,
    )


def _missing(db: Session, model: Any, instance_id: int, started: Any, *where: Any) -> int:
    result = db.execute(
        update(model)
        .where(
            model.instance_id == instance_id,
            model.state == "active",
            model.last_seen_at < started,
            *where,
        )
        .values(state="missing")
    )
    return int(getattr(result, "rowcount", 0) or 0)


def discover_workspace(
    client: BitbucketClient,
    engine: Engine,
    connection: GitLabInstance,
    provenance: Provenance | None = None,
) -> BitbucketDiscovery:
    """Read the workspace, then its projects, repositories and members."""
    slug = workspace_of(connection.base_url)
    workspace = client.get_json(f"/workspaces/{slug}")
    if not isinstance(workspace, dict):
        raise InvalidResponse("GET /workspaces/{workspace} did not return a workspace")
    workspace_row = _group_row(connection.id, workspace, None, slug)
    workspace_id = int(workspace_row["gitlab_id"])
    projects = {"listed": 0, "missing": 0}

    with Session(engine) as db:
        started = db.execute(select(func.now())).scalar_one()
        _upsert_group(
            db,
            connection.id,
            workspace_row,
            str(workspace.get("uuid")),
            WORKSPACE_SOURCE,
            f"/workspaces/{slug}",
            provenance,
        )
        for page in client.paginate(f"/workspaces/{slug}/projects"):
            for item in page:
                if not isinstance(item, dict) or not isinstance(item.get("key"), str):
                    continue
                row = _group_row(connection.id, item, workspace_id, f"{slug}/{item['key']}")
                _upsert_group(
                    db,
                    connection.id,
                    row,
                    str(item.get("uuid")),
                    PROJECTS_SOURCE,
                    f"/workspaces/{slug}/projects/{item['key']}",
                    provenance,
                )
                projects["listed"] += 1
        projects["missing"] = _missing(
            db,
            GitLabGroup,
            connection.id,
            started,
            GitLabGroup.parent_gitlab_id == workspace_id,
        )
        paths = dict(
            db.execute(
                select(GitLabProject.gitlab_id, GitLabProject.path_with_namespace).where(
                    GitLabProject.instance_id == connection.id
                )
            ).all()
        )
        db.commit()

    repos = discover(
        client, engine, connection.base_url, repositories(slug, workspace_id, paths), provenance
    )
    result = BitbucketDiscovery(connection.id, workspace_id, repos, projects)

    with Session(engine) as db:
        started = db.execute(select(func.now())).scalar_one()
        listed = 0
        for page in client.paginate(f"/workspaces/{slug}/members"):
            rows = []
            for membership in page:
                user = membership.get("user") if isinstance(membership, dict) else None
                user_id = provider_id(user.get("uuid")) if isinstance(user, dict) else None
                if user_id is None or not isinstance(user, dict):
                    continue
                login = user.get("nickname") or user.get("display_name") or user.get("uuid")
                rows.append(
                    {
                        "instance_id": connection.id,
                        "subject_kind": "organization",
                        "subject_provider_id": workspace_id,
                        "user_provider_id": user_id,
                        "login": str(login),
                        "role": "member",
                        "state": "active",
                    }
                )
            if not rows:
                continue
            statement = pg_insert(ProviderMembership).values(rows)
            db.execute(
                statement.on_conflict_do_update(
                    constraint="uq_provider_membership_member",
                    set_={
                        "login": statement.excluded.login,
                        "role": statement.excluded.role,
                        "state": "active",
                        "last_seen_at": func.now(),
                    },
                )
            )
            listed += len(rows)
        result.members["listed"] = listed
        result.members["missing"] = _missing(db, ProviderMembership, connection.id, started)
        db.commit()
    return result
