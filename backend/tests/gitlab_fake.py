"""A scripted GitLab API for tests, served through httpx.MockTransport."""

import json
from collections.abc import Callable, Collection
from typing import Any

import httpx

from baluarte.integrations.gitlab.security_policies import FIELDS
from baluarte.integrations.gitlab.settings import GitLabSettings

TOKEN = "fake-gitlab-token-value"
URL = "https://gitlab.example.test"

Reply = httpx.Response | Callable[[httpx.Request], httpx.Response] | Exception


def healthy_routes() -> dict[str, list[Reply]]:
    return {
        "/api/v4/version": [
            httpx.Response(
                200, json={"version": "17.5.1-ee", "revision": "abc", "enterprise": True}
            )
        ],
        "/api/v4/personal_access_tokens/self": [
            httpx.Response(
                200,
                json={
                    "id": 9,
                    "name": "baluarte",
                    "scopes": ["read_api"],
                    "active": True,
                    "revoked": False,
                    "expires_at": "2027-06-30",
                },
            )
        ],
        "/api/v4/user": [
            httpx.Response(
                200, json={"id": 5, "username": "baluarte-bot", "state": "active", "bot": True}
            )
        ],
        "/api/v4/groups": [
            httpx.Response(
                200,
                json=[
                    {
                        "id": 1,
                        "full_path": "platform",
                        "visibility": "private",
                        "require_two_factor_authentication": False,
                        "two_factor_grace_period": 48,
                    }
                ],
            )
        ],
        "/api/v4/projects": [
            httpx.Response(
                200,
                json=[
                    {
                        "id": 42,
                        "path_with_namespace": "platform/api",
                        "visibility": "internal",
                        "default_branch": "main",
                    }
                ],
            )
        ],
        "/api/v4/groups/1/labels": [httpx.Response(200, json=[])],
        "/api/v4/projects/42/protected_branches": [
            httpx.Response(200, json=[{"id": 1, "name": "main"}])
        ],
        "/api/v4/projects/42/approvals": [httpx.Response(200, json={"approvals_before_merge": 0})],
        "/api/v4/projects/42/approval_rules": [httpx.Response(200, json=[])],
        "/api/v4/projects/42/members/all": [httpx.Response(200, json=[])],
        "/api/v4/projects/42/access_tokens": [httpx.Response(200, json=[])],
        "/api/v4/projects/42/merge_requests": [httpx.Response(200, json=[{"iid": 1}])],
        "/api/v4/projects/42/merge_requests/1/approvals": [
            httpx.Response(200, json={"approved": True, "approved_by": []})
        ],
        "/api/v4/projects/42/pipelines": [httpx.Response(200, json=[{"id": 7}])],
        "/api/v4/projects/42/pipelines/7/test_report_summary": [
            httpx.Response(200, json={"total": {"count": 0}, "test_suites": []})
        ],
        "/api/v4/projects/42/deployments": [httpx.Response(200, json=[])],
        "/api/v4/projects/42/repository/commits": [httpx.Response(200, json=[])],
        "/api/v4/license": [httpx.Response(403, json={"message": "403 Forbidden"})],
        "/api/graphql": [timelogs_graphql({"platform/api": []}, fallback=graphql())],  # type: ignore[arg-type]
    }


def policy_node(
    name: str,
    source: str,
    *,
    inherited: bool = False,
    enabled: bool = True,
    source_type: str = "group",
    updated_at: str = "2026-10-23T14:06:13Z",
    yaml: str | None = None,
    excluding_projects: Collection[str] = (),
) -> dict[str, Any]:
    """A security policy node as GitLab's GraphQL API returns it."""

    def paths(values: Collection[str]) -> dict[str, Any]:
        return {
            "nodes": [{"fullPath": value} for value in values],
            "pageInfo": {"hasNextPage": False},
        }

    source_node = (
        {
            "__typename": "GroupSecurityPolicySource",
            "inherited": inherited,
            "namespace": {"fullPath": source},
        }
        if source_type == "group"
        else {"__typename": "ProjectSecurityPolicySource", "project": {"fullPath": source}}
    )
    return {
        "name": name,
        "description": f"{name} description",
        "enabled": enabled,
        "yaml": yaml
        if yaml is not None
        else f"- name: {name}\n  enabled: {str(enabled).lower()}\n",
        "updatedAt": updated_at,
        "source": source_node,
        "policyScope": {
            "complianceFrameworks": {"nodes": [], "pageInfo": {"hasNextPage": False}},
            "includingProjects": paths(()),
            "excludingProjects": paths(excluding_projects),
            "includingGroups": paths(()),
            "excludingGroups": paths(()),
            "excludingArchivedProjects": False,
            "excludingPersonalProjects": False,
        },
    }


def graphql(
    policies: dict[str, dict[str, list[dict[str, Any]]]] | None = None,
    links: dict[str, str] | None = None,
    *,
    unsupported: Collection[str] = (),
    forbidden: Collection[str] = (),
    hidden: Collection[str] = (),
    truncated: Collection[str] = (),
) -> Reply:
    """Answer security policy queries like GitLab's GraphQL API.

    ``policies`` maps a group or project path to its policy nodes per type, ``links`` a path to
    its directly linked policy project. A query naming a field in ``unsupported`` fails as an
    unknown field; a path in ``forbidden`` is refused, one in ``hidden`` comes back null, and a
    path in ``truncated`` reports another page.
    """
    policies = policies or {}
    links = links or {}

    def errors(message: str) -> httpx.Response:
        return httpx.Response(200, json={"errors": [{"message": message}]})

    def reply(request: httpx.Request) -> httpx.Response:
        if request.method != "GET":
            return httpx.Response(405)
        query = request.url.params["query"]
        path = json.loads(request.url.params.get("variables", "{}")).get("path")
        for field in unsupported:
            if field + "(" in query:
                return errors(f"Field '{field}' doesn't exist on type 'Group'")
        root = "target" if "target:" in query else "group"
        if path in forbidden:
            return errors(
                "The resource that you are attempting to access does not exist or you don't "
                "have permission to perform this action"
            )
        if path in hidden:
            return httpx.Response(200, json={"data": {root: None}})
        found: dict[str, Any] = {
            "securityPolicyProject": {"fullPath": links[path]} if path in links else None
        }
        for policy_type, field in FIELDS.items():
            if f"{policy_type}: {field}(" in query:
                found[policy_type] = {
                    "nodes": policies.get(path, {}).get(policy_type, []),
                    "pageInfo": {"hasNextPage": path in truncated},
                }
        return httpx.Response(200, json={"data": {root: found}})

    return reply


class FakeGitLab:
    """Replies per path in order; the last reply for a path repeats. Unknown paths are 404."""

    def __init__(self, routes: dict[str, list[Reply]] | None = None) -> None:
        self.routes = healthy_routes() if routes is None else routes
        self.requests: list[httpx.Request] = []

    def set(self, path: str, *replies: Reply) -> None:
        self.routes["/api/v4" + path] = list(replies)

    def graphql(self, *replies: Reply) -> None:
        self.routes["/api/graphql"] = list(replies)

    def json(self, path: str, status: int = 200, body: Any = None) -> None:
        self.set(path, httpx.Response(status, json=body))

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        replies = self.routes.get(request.url.path)
        if not replies:
            return httpx.Response(404, json={"message": "404 Not Found"})
        reply = replies.pop(0) if len(replies) > 1 else replies[0]
        if isinstance(reply, Exception):
            raise reply
        if callable(reply):
            return reply(request)
        return reply

    @property
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handler)

    def paths(self) -> list[str]:
        return [request.url.path.removeprefix("/api/v4") for request in self.requests]


def settings(url: str = URL) -> GitLabSettings:
    return GitLabSettings(url=url, token=TOKEN, timeout_seconds=5.0)


def paged(path: str, pages: list[list[dict[str, Any]]], base: str = URL) -> Reply:
    """Serve ``pages`` with ``page`` query parameters and GitLab-style ``Link`` headers."""

    def reply(request: httpx.Request) -> httpx.Response:
        number = int(request.url.params.get("page", "1"))
        headers = {}
        if number < len(pages):
            following = f"{base}/api/v4{path}?page={number + 1}&per_page=100"
            headers["Link"] = (
                f'<{following}>; rel="next", <{base}/api/v4{path}?page=1>; rel="first"'
            )
        return httpx.Response(200, json=pages[number - 1], headers=headers)

    return reply


def group(
    gitlab_id: int, full_path: str, parent: int | None = None, **extra: Any
) -> dict[str, Any]:
    return {
        "id": gitlab_id,
        "full_path": full_path,
        "name": full_path.rsplit("/", 1)[-1],
        "parent_id": parent,
        "visibility": "private",
    } | extra


def project(
    gitlab_id: int, path: str, namespace_id: int, kind: str = "group", **extra: Any
) -> dict[str, Any]:
    return {
        "id": gitlab_id,
        "path_with_namespace": path,
        "name": path.rsplit("/", 1)[-1],
        "namespace": {"id": namespace_id, "kind": kind, "full_path": path.rsplit("/", 1)[0]},
        "visibility": "private",
        "archived": False,
        "default_branch": "main",
    } | extra


WRITE_TOKEN = "fake-label-write-token-value"


class LabelServer:
    """A GitLab that keeps group and project labels: reads, creates and edits change its state.

    Requests are recorded with the token that sent them. ``fail`` answers the next request to
    a (method, path) with a status instead, and ``ignore_writes`` accepts writes without
    changing anything, so a read-back does not match.
    """

    def __init__(self) -> None:
        self.labels: dict[tuple[str, int], list[dict[str, Any]]] = {}
        self.requests: list[tuple[str, str, str | None]] = []
        self.failures: dict[tuple[str, str], int] = {}
        self.ignore_writes = False
        self.read_status: dict[tuple[str, int], int] = {}
        self.token_info: dict[str, Any] = {
            "id": 7,
            "name": "label-writer",
            "scopes": ["api"],
            "active": True,
            "revoked": False,
            "expires_at": "2027-01-01",
        }
        self._next = 1000

    def define(self, owner: tuple[str, int], name: str, color: str, **extra: Any) -> int:
        self._next += 1
        label = {"id": self._next, "name": name, "color": color, "description": None} | extra
        self.labels.setdefault(owner, []).append(label)
        return self._next

    def fail(self, method: str, path: str, status: int) -> None:
        self.failures[(method, "/api/v4" + path)] = status

    def writes(self) -> list[tuple[str, str, str | None]]:
        return [r for r in self.requests if r[0] != "GET"]

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        token = request.headers.get("PRIVATE-TOKEN")
        self.requests.append((request.method, path, token))
        status = self.failures.pop((request.method, path), None)
        if status is not None:
            return httpx.Response(status, json={"message": f"{status} refused"})
        if path == "/api/v4/personal_access_tokens/self":
            return httpx.Response(200, json=self.token_info)
        parts = path.removeprefix("/api/v4/").split("/")
        if len(parts) < 3 or parts[0] not in ("groups", "projects") or parts[2] != "labels":
            return httpx.Response(404, json={"message": "404 Not Found"})
        owner = (parts[0].removesuffix("s"), int(parts[1]))
        found = self.labels.setdefault(owner, [])
        if request.method == "GET":
            refused = self.read_status.get(owner)
            if refused is not None:
                return httpx.Response(refused, json={"message": "refused"})
            extra = {"is_project_label": True} if owner[0] == "project" else {}
            return httpx.Response(200, json=[label | extra for label in found])
        form = dict(httpx.QueryParams(request.content.decode()))
        if request.method == "POST" and len(parts) == 3 and owner[0] == "group":
            if any(label["name"] == form.get("name") for label in found):
                return httpx.Response(400, json={"message": {"title": ["already exists"]}})
            self._next += 1
            created = {
                "id": self._next,
                "name": form["name"],
                "color": form["color"],
                "description": form.get("description") or None,
            }
            if not self.ignore_writes:
                found.append(created)
            return httpx.Response(201, json=created)
        if request.method == "PUT" and len(parts) == 4:
            label = next((item for item in found if str(item["id"]) == parts[3]), None)
            if label is None:
                return httpx.Response(404, json={"message": "404 Label Not Found"})
            changed = dict(label)
            if "new_name" in form:
                changed["name"] = form["new_name"]
            if "color" in form:
                changed["color"] = form["color"]
            if "description" in form:
                changed["description"] = form["description"] or None
            if not self.ignore_writes:
                label.update(changed)
            return httpx.Response(200, json=changed)
        return httpx.Response(405, json={"message": "405 Method Not Allowed"})

    @property
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handler)


def _work(iid: int, labels: Collection[str], milestone: str | None) -> dict[str, Any]:
    return {
        "iid": str(iid),
        "labels": {"nodes": [{"title": label} for label in labels]},
        "milestone": {"title": milestone} if milestone else None,
    }


def timelog(
    log_id: int,
    spent_at: str,
    seconds: int,
    username: str | None = "dev1",
    *,
    issue: int | None = None,
    merge_request: int | None = None,
    labels: Collection[str] = (),
    milestone: str | None = None,
    summary: str | None = "worked on it",
    name: str | None = None,
) -> dict[str, Any]:
    """A GraphQL Timelog node; ``name`` is the person's display name."""
    return {
        "id": f"gid://gitlab/Timelog/{log_id}",
        "spentAt": spent_at,
        "timeSpent": seconds,
        "summary": summary,
        "user": (
            ({"username": username, "name": name} if name else {"username": username})
            if username
            else None
        ),
        "issue": _work(issue, labels, milestone) if issue is not None else None,
        "mergeRequest": (
            _work(merge_request, labels, milestone) if merge_request is not None else None
        ),
    }


def timelogs_graphql(
    logs: dict[str, list[dict[str, Any]]],
    *,
    page_size: int = 2,
    forbidden: Collection[str] = (),
    hidden: Collection[str] = (),
    unsupported: bool = False,
    fallback: Callable[[httpx.Request], httpx.Response] | None = None,
) -> Reply:
    """Answer ``project(fullPath) { timelogs }`` queries like GitLab's GraphQL API over GET.

    ``logs`` maps a project path to its Timelog nodes. Nodes are filtered by ``startTime`` and
    ``endTime`` and served ``page_size`` at a time with cursors. Other queries go to ``fallback``.
    """

    def errors(message: str) -> httpx.Response:
        return httpx.Response(200, json={"errors": [{"message": message}]})

    def reply(request: httpx.Request) -> httpx.Response:
        if request.method != "GET":
            return httpx.Response(405)
        query = request.url.params["query"]
        if "timelogs(" not in query:
            return fallback(request) if fallback is not None else httpx.Response(404)
        if unsupported:
            return errors("Field 'timelogs' doesn't exist on type 'Project'")
        variables = json.loads(request.url.params.get("variables", "{}"))
        path = variables.get("path")
        if path in forbidden:
            return errors(
                "The resource that you are attempting to access does not exist or you don't "
                "have permission to perform this action"
            )
        if path in hidden or path not in logs:
            return httpx.Response(200, json={"data": {"project": None}})
        start, end = variables.get("start"), variables.get("end")
        nodes = sorted(
            (
                node
                for node in logs[path]
                if (start is None or node["spentAt"] >= start)
                and (end is None or node["spentAt"] <= end)
            ),
            key=lambda node: (node["spentAt"], node["id"]),
        )
        offset = int(variables.get("after") or 0)
        size = 1 if "first: 1)" in query else page_size
        more = offset + size < len(nodes)
        found = {
            "pageInfo": {"hasNextPage": more, "endCursor": str(offset + size) if more else None},
            "nodes": nodes[offset : offset + size],
        }
        return httpx.Response(200, json={"data": {"project": {"timelogs": found}}})

    return reply


def _ref(item: tuple[str, str, str] | None) -> dict[str, Any] | None:
    if item is None:
        return None
    kind, reference, title = item
    return {
        "iid": reference.rsplit("#", 1)[-1].rsplit("&", 1)[-1],
        "title": title,
        "webUrl": f"{URL}/{reference}",
        "reference": reference,
        "workItemType": {"name": kind},
    }


def work_item(
    iid: int,
    title: str | None = None,
    *,
    parent: tuple[str, str, str] | None = None,
    ancestors: Collection[tuple[str, str, str]] = (),
    milestone: str | None = None,
    iteration: dict[str, Any] | None = None,
    estimate: int = 0,
    kind: str = "Issue",
    labels: Collection[str] = (),
) -> dict[str, Any]:
    """A GraphQL WorkItem node with hierarchy, milestone, time tracking, iteration and labels
    widgets.

    ``parent`` and each of ``ancestors`` (top-level first) are (type, reference, title).
    """
    return {
        "iid": str(iid),
        "title": title or f"Issue {iid}",
        "webUrl": f"{URL}/issues/{iid}",
        "workItemType": {"name": kind},
        "widgets": [
            {"type": "ASSIGNEES"},
            {
                "type": "HIERARCHY",
                "parent": _ref(parent),
                "ancestors": {"nodes": [_ref(a) for a in ancestors]},
            },
            {"type": "MILESTONE", "milestone": {"title": milestone} if milestone else None},
            {"type": "TIME_TRACKING", "timeEstimate": estimate},
            {"type": "ITERATION", "iteration": iteration},
            {"type": "LABELS", "labels": {"nodes": [{"title": t} for t in labels]}},
        ],
    }


def epic_item(iid: int, title: str, labels: Collection[str] = ()) -> dict[str, Any]:
    """A group-level GraphQL WorkItem node for an epic, with its labels widget."""
    return {
        "iid": str(iid),
        "title": title,
        "webUrl": f"{URL}/groups/epics/{iid}",
        "widgets": [
            {"type": "HIERARCHY"},
            {"type": "LABELS", "labels": {"nodes": [{"title": t} for t in labels]}},
        ],
    }


def work_items_graphql(
    items: dict[str, list[dict[str, Any]]],
    *,
    iterations: bool = True,
    available: bool = True,
    epics: dict[str, list[dict[str, Any]]] | None = None,
    fallback: Callable[[httpx.Request], httpx.Response] | None = None,
) -> Reply:
    """Answer ``project(fullPath) { workItems(iids) }`` queries like GitLab's GraphQL API, and
    ``group(fullPath) { workItems(iids) }`` from ``epics`` (group path to epic nodes).

    Without ``iterations`` a query using the iteration widget fails as GitLab Free does; without
    ``available`` any work item query fails as an unknown field.
    """

    def errors(message: str) -> httpx.Response:
        return httpx.Response(200, json={"errors": [{"message": message}]})

    def reply(request: httpx.Request) -> httpx.Response:
        if request.method != "GET":
            return httpx.Response(405)
        query = request.url.params["query"]
        if "workItems(" not in query:
            return fallback(request) if fallback is not None else httpx.Response(404)
        if not available:
            return errors("Field 'workItems' doesn't exist on type 'Project'")
        if not iterations and "WorkItemWidgetIteration" in query:
            return errors(
                "No such type WorkItemWidgetIteration, so it can't be a fragment condition"
            )
        variables = json.loads(request.url.params.get("variables", "{}"))
        path = variables.get("path")
        if "group(fullPath" in query:
            groups = epics or {}
            if path not in groups:
                return httpx.Response(200, json={"data": {"group": None}})
            asked = set(variables.get("iids") or [])
            found = [node for node in groups[path] if node["iid"] in asked]
            return httpx.Response(200, json={"data": {"group": {"workItems": {"nodes": found}}}})
        if path not in items:
            return httpx.Response(200, json={"data": {"project": None}})
        wanted = set(variables.get("iids") or [])
        nodes = []
        for node in items[path]:
            if node["iid"] not in wanted:
                continue
            shown = dict(node)
            if not iterations:
                shown["widgets"] = [w for w in node["widgets"] if w["type"] != "ITERATION"]
            nodes.append(shown)
        return httpx.Response(200, json={"data": {"project": {"workItems": {"nodes": nodes}}}})

    return reply


def issue_with_time(
    iid: int, estimate: int, spent: int, updated_at: str = "2026-10-01T00:00:00Z", **extra: Any
) -> dict[str, Any]:
    """A REST issue with ``time_stats``."""
    return {
        "iid": iid,
        "state": "opened",
        "labels": [],
        "milestone": None,
        "updated_at": updated_at,
        "time_stats": {"time_estimate": estimate, "total_time_spent": spent},
    } | extra
