"""Change evidence from Bitbucket Cloud (docs/CHANGE_EVIDENCE.md), read-only.

Changes are recorded in GitLab's shape (``baluarte.integrations.gitlab.changes``) so rules,
cursors and evidence checks are shared: pull requests as ``merge_request``, Pipelines runs as the
``pipeline``, deployments as ``deployment``.

Bitbucket quirks this works around:

- A pull request names commits by a 12-character hash. They are resolved to full hashes already
  read: the branch's commits, the pull request's commits or a Pipelines run's. A squash-merged
  source commit off the branch, with no run, stays short.
- A pull request has no merge time: it is the activity update that fulfilled it.
- Who approved is the pull request's participants with ``approved``; when, from the activity.
  Bitbucket lets an author approve their own pull request; the rules judge that.
- Direct pushes are first-parent commits of the main branch that no merged pull request brought:
  its merge commit, its source commit, or (merged by fast-forward) one of its commits.
- Pipelines runs are listed once per repository and matched to commits by hash; the newest run of
  a commit is its pipeline. Test reports are not read, so ``tests_status`` is ``none``.
- Deployments carry no ID but a UUID, and their environment by UUID; production is matched by
  environment name, ignoring case. Bitbucket has no deployment approvals, releases or tag
  deployments to read, so those parts are ``not_supported``.
"""

from collections.abc import Callable, Iterable, Mapping
from datetime import datetime, timedelta
from functools import partial
from typing import Any
from urllib.parse import quote, urlparse

from baluarte.changes import assess
from baluarte.changes.settings import ChangeEvidenceSettings
from baluarte.integrations.bitbucket.client import (
    PULL_REQUEST_PAGE_SIZE,
    BitbucketClient,
    provider_id,
)
from baluarte.integrations.gitlab.changes import (
    COMMIT_OVERLAP,
    DEPLOYMENT_OVERLAP,
    MAX_REREAD,
    Known,
    Parts,
    ProjectChanges,
    _history_since,
    deployments_part,
    parse_time,
)
from baluarte.integrations.gitlab.project_reads import ProjectTarget

PROVIDER = "bitbucket"
# A completed run's result, as GitLab's pipeline status the change rules judge.
_RESULTS = {
    "SUCCESSFUL": "success",
    "FAILED": "failed",
    "ERROR": "failed",
    "STOPPED": "canceled",
    "EXPIRED": "canceled",
}
NOT_SUPPORTED = {
    "status": "not_supported",
    "error": "Bitbucket does not record deployment approvals, releases or tag deployments",
}


def _text(value: Any) -> str | None:
    return value if isinstance(value, str) else None


def _object(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _login(user: Any) -> str | None:
    return _text(user.get("nickname")) if isinstance(user, dict) else None


def _hash(value: Any) -> str | None:
    return _text(_object(value).get("hash"))


def _web_path(body: Mapping[str, Any]) -> str | None:
    href = _text(_object(_object(body.get("links")).get("html")).get("href"))
    return (urlparse(href).path or None) if href else None


def _later(current: str | None, moment: str) -> str:
    """The later of two timestamps, compared as times: Bitbucket's precision varies."""
    if current is None:
        return moment
    first, second = parse_time(current), parse_time(moment)
    if first is None or second is None:
        return current if first is not None else moment
    return moment if second > first else current


def merged_at(activity: Iterable[Any]) -> str | None:
    """When the pull request was merged: the activity update that fulfilled it."""
    found: str | None = None
    for entry in activity:
        update = _object(_object(entry).get("update"))
        status = _object(_object(update.get("changes")).get("status"))
        moment = _text(update.get("date"))
        if (status.get("new") == "fulfilled" or update.get("state") == "MERGED") and moment:
            found = _later(found, moment)
    return found


def last_push_at(activity: Iterable[Any]) -> str | None:
    """When the source branch last moved after the pull request opened: the latest activity update
    whose source commit differs from the update before it."""
    updates = []
    for entry in activity:
        update = _object(_object(entry).get("update"))
        moment = _text(update.get("date"))
        commit = _hash(_object(update.get("source")).get("commit"))
        if moment and commit and (when := parse_time(moment)) is not None:
            updates.append((when, moment, commit))
    found: str | None = None
    previous: str | None = None
    for _, moment, commit in sorted(updates):
        if previous is not None and commit != previous:
            found = moment
        previous = commit
    return found


def approvals_part(
    body: Mapping[str, Any], activity: Iterable[Any], author: str | None
) -> dict[str, Any]:
    """Who approves the pull request now (its participants), dated by their latest approval;
    ``stale_by`` names those whose latest approval came before the last push."""
    activity = list(activity)
    dates: dict[str, str] = {}
    for entry in activity:
        approval = _object(_object(entry).get("approval"))
        login, moment = _login(approval.get("user")), _text(approval.get("date"))
        if login and moment:
            dates[login] = _later(dates.get(login), moment)
    approved = []
    for participant in body.get("participants") or []:
        if not isinstance(participant, dict) or participant.get("approved") is not True:
            continue
        login = _login(participant.get("user"))
        approved.append(
            {
                "username": login,
                "approved_at": dates.get(login or "") or _text(participant.get("participated_on")),
            }
        )
    approved.sort(key=lambda entry: (entry["username"] or "", entry["approved_at"] or ""))
    names = [entry["username"] for entry in approved]
    known = author is not None and all(isinstance(name, str) for name in names)
    pushed = parse_time(last_push_at(activity))
    stale: list[str] = []
    if pushed is not None:
        stale = sorted(
            entry["username"]
            for entry in approved
            if entry["username"]
            and (approved_on := parse_time(entry["approved_at"])) is not None
            and approved_on < pushed
        )
    return {
        "status": "ok",
        "approved_by": approved,
        "stale_by": stale,
        # Required approvals are a branch restriction, judged by
        # ``gitlab.project.merge_request_approvals``.
        "approvals_required": None,
        "approvals_left": None,
        "self_approved": (author in names) if known else None,
        "committer_approved": None,
    }


def run_status(run: Mapping[str, Any]) -> str:
    state = _object(run.get("state"))
    if state.get("name") != "COMPLETED":
        return "running"
    return _RESULTS.get(str(_object(state.get("result")).get("name")), "failed")


def pipeline_part(runs: list[dict[str, Any]]) -> dict[str, Any]:
    """A commit's newest Pipelines run, as GitLab's pipeline."""
    if not runs:
        return {"status": "none"}
    run = max(runs, key=lambda item: item.get("build_number") or 0)
    target = _object(run.get("target"))
    return {
        "status": "ok",
        "id": run.get("build_number"),
        "pipeline_status": run_status(run),
        "source": _text(_object(run.get("trigger")).get("name")),
        "sha": _hash(target.get("commit")),
        "finished_at": _text(run.get("completed_on")),
        "runs": [
            {
                "id": item.get("build_number"),
                "ref": _text(_object(item.get("target")).get("ref_name")),
                "status": run_status(item),
            }
            for item in sorted(runs, key=lambda item: item.get("build_number") or 0)
        ],
        "tests": None,
        "tests_status": "none",
        "tests_error": None,
    }


def first_parents(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The branch's first-parent history among ``items`` (newest first, as listed)."""
    listed = [item for item in items if isinstance(item.get("hash"), str)]
    if not listed:
        return []
    by_hash = {item["hash"]: item for item in listed}
    chain: list[dict[str, Any]] = []
    current: dict[str, Any] | None = listed[0]
    while current is not None and len(chain) < len(listed):
        chain.append(current)
        parents = current.get("parents")
        first = _hash(parents[0]) if isinstance(parents, list) and parents else None
        current = by_hash.get(first) if first else None
    return chain


def _initial(body: Mapping[str, Any]) -> bool:
    parents = body.get("parents")
    return isinstance(parents, list) and not parents


def _author_name(body: Mapping[str, Any]) -> str | None:
    """The commit author's name, never their e-mail address."""
    author = _object(body.get("author"))
    name = _text(_object(author.get("user")).get("display_name"))
    if name:
        return name
    raw = _text(author.get("raw")) or ""
    return raw.split("<", 1)[0].strip() or None


class BitbucketReader:
    """Reads one repository's changes from Bitbucket; no database transaction is open meanwhile."""

    def __init__(
        self,
        client: BitbucketClient,
        parts: Parts,
        settings: ChangeEvidenceSettings,
        now: datetime,
    ) -> None:
        self.client = client
        self.parts = parts
        self.settings = settings
        self.now = now
        self.full: dict[str, str] = {}

    def _newest_first(
        self, path: str, params: dict[str, Any], key: str, since: datetime, page_size: int = 100
    ) -> list[dict[str, Any]]:
        """Items of a newest-first listing, until one older than ``since`` (by ``key``)."""
        found: list[dict[str, Any]] = []
        for page in self.client.paginate(path, params, page_size=page_size):
            for item in page:
                if not isinstance(item, dict):
                    continue
                moment = parse_time(_text(item.get(key)))
                if moment is not None and moment < since:
                    return found
                found.append(item)
        return found

    def _all(self, path: str, page_size: int = 100) -> list[dict[str, Any]]:
        return [
            item
            for page in self.client.paginate(path, page_size=page_size)
            for item in page
            if isinstance(item, dict)
        ]

    def _listing(self, name: str, fetch: Callable[[], list[dict[str, Any]]]) -> dict[str, Any]:
        return self.parts.read(name, lambda: {"status": "ok", "items": fetch()})

    def resolve(self, short: str | None) -> str | None:
        """A short hash as a full hash already read; kept short when none matches."""
        if short is None:
            return None
        found = self.full.get(short) or next(
            (full for full in self.full.values() if full.startswith(short)), None
        )
        return found or short

    def read(self, target: ProjectTarget, known: Known) -> ProjectChanges:
        branch = target.default_branch
        if branch is None:
            raise ValueError(f"repository {target.path} has no default branch")
        cursor = known.cursor
        history_since = _history_since(known, self.now, self.settings)
        result = ProjectChanges(target=target, history_since=history_since)
        base = f"/repositories/{target.path}"
        reread_since = self.now - timedelta(days=self.settings.redeploy_days)
        merged_since = (
            cursor.last_merged_at if cursor is not None and cursor.last_merged_at else history_since
        )
        list_since = max(history_since, min(merged_since, reread_since))
        commits_since = max(
            history_since,
            (cursor.last_commit_at - COMMIT_OVERLAP)
            if cursor is not None and cursor.last_commit_at is not None
            else history_since,
        )

        # The branch's commits first: they resolve pull requests' short hashes.
        commits = self._listing(
            "commits",
            partial(
                self._newest_first,
                f"{base}/commits/{quote(branch, safe='')}",
                {},
                "date",
                min(commits_since, list_since),
            ),
        )
        if commits["status"] == "ok":
            for body in commits["items"]:
                full = _text(body.get("hash"))
                if full:
                    self.full[full[:12]] = full

        pipelines = self._listing(
            "pipelines",
            partial(
                self._newest_first,
                f"{base}/pipelines",
                {"sort": "-created_on"},
                "created_on",
                history_since,
            ),
        )
        runs: dict[str, list[dict[str, Any]]] = {}
        for run in pipelines.get("items", []):
            sha = _hash(_object(run.get("target")).get("commit"))
            if sha:
                runs.setdefault(sha, []).append(run)
                self.full.setdefault(sha[:12], sha)

        def pipeline(sha: str | None) -> dict[str, Any]:
            if pipelines["status"] != "ok":
                return {"status": pipelines["status"], "error": pipelines.get("error")}
            return pipeline_part(runs.get(sha, []) if sha else [])

        deployments, deployment_state = self.deployments(base, known, history_since, result)

        listed = self._listing(
            "merge_requests",
            partial(
                self._newest_first,
                f"{base}/pullrequests",
                {"state": "MERGED", "sort": "-updated_on"},
                "updated_on",
                list_since,
                PULL_REQUEST_PAGE_SIZE,
            ),
        )
        result.listed["merge_requests"] = {"status": listed["status"], "error": listed.get("error")}
        if listed["status"] != "ok":
            result.error = f"pull requests could not be listed: {listed.get('error')}"
            return result
        mr_shas = set(known.merge_request_shas)
        numbers = [body.get("id") for body in listed["items"]]
        numbers += [
            number
            for number, (_merged, complete) in sorted(known.merge_requests.items())
            if not complete and number not in numbers
        ][:MAX_REREAD]
        seen: set[int] = set()
        for number in numbers:
            if not isinstance(number, int) or number in seen:
                continue
            seen.add(number)
            payload = self.pull_request(base, number, branch, history_since)
            if payload is None:
                continue
            merged = parse_time(payload["merged_at"])
            recorded = known.merge_requests.get(number)
            if recorded is not None and recorded[1] and merged and merged < reread_since:
                continue
            payload["pipeline"] = pipeline(payload["sha"])
            payload["deployments"] = deployments_part(
                assess.shas(payload), deployments.values(), deployment_state
            )
            mr_shas.update(assess.shas(payload))
            mr_shas.update(payload.pop("_commits"))
            result.changes.append(payload)
            if merged and (result.last_merged_at is None or merged > result.last_merged_at):
                result.last_merged_at = merged

        # Direct pushes: first-parent commits no pull request brought.
        result.listed["commits"] = {"status": commits["status"], "error": commits.get("error")}
        if commits["status"] == "ok":
            latest: datetime | None = None
            for body in first_parents(commits["items"]):
                sha = body["hash"]
                committed = parse_time(_text(body.get("date")))
                if committed is None or committed < commits_since:
                    continue
                if latest is None or committed > latest:
                    latest = committed
                initial = _initial(body)
                if sha in mr_shas or (known.pushes.get(sha) is True and not initial):
                    continue
                message = _text(body.get("message")) or ""
                result.changes.append(
                    {
                        "kind": "direct_push",
                        "provider": PROVIDER,
                        "sha": sha,
                        "title": message.splitlines()[0] if message else None,
                        # The account that pushed is not reported.
                        "author": None,
                        "author_name": _author_name(body),
                        "committed_at": _text(body.get("date")),
                        "branch": branch,
                        "pipeline": pipeline(sha),
                        **({"initial": True} if initial else {}),
                    }
                )
            result.last_commit_at = latest
        return result

    def pull_request(
        self, base: str, number: int, branch: str, history_since: datetime
    ) -> dict[str, Any] | None:
        """A merged pull request into ``branch``, with its approvals and commits; None when it
        is not one, or could not be read."""
        path = f"{base}/pullrequests/{number}"
        found = self.parts.read(
            "merge_requests", lambda: {"status": "ok", "body": self.client.get_json(path)}
        )
        body = found.get("body")
        if found["status"] != "ok" or not isinstance(body, dict):
            return None
        destination = _object(_object(body.get("destination")).get("branch"))
        if body.get("state") != "MERGED" or destination.get("name") != branch:
            return None
        activity = self._listing(
            "approvals", partial(self._all, f"{path}/activity", PULL_REQUEST_PAGE_SIZE)
        )
        items = activity.get("items", [])
        merged = merged_at(items) or _text(body.get("updated_on"))
        moment = parse_time(merged)
        if moment is None or moment < history_since:
            return None
        author = _login(body.get("author"))
        commits = self._listing(
            "commit_merge_requests", partial(self._all, f"{path}/commits", PULL_REQUEST_PAGE_SIZE)
        )
        own = [sha for item in commits.get("items", []) if (sha := _text(item.get("hash")))]
        self.full.update({sha[:12]: sha for sha in own})
        return {
            "kind": "merge_request",
            "provider": PROVIDER,
            "iid": number,
            "title": _text(body.get("title")),
            "web_path": _web_path(body),
            "author": author,
            "merged_by": _login(body.get("closed_by")),
            "created_at": _text(body.get("created_on")),
            "merged_at": merged,
            "target_branch": branch,
            "sha": self.resolve(_hash(_object(body.get("source")).get("commit"))),
            "merge_commit_sha": self.resolve(_hash(body.get("merge_commit"))),
            "squash_commit_sha": None,
            "approvals": (
                approvals_part(body, items, author)
                if activity["status"] == "ok"
                else {"status": activity["status"], "error": activity.get("error")}
            ),
            "_commits": own,
        }

    def deployments(
        self, base: str, known: Known, history_since: datetime, result: ProjectChanges
    ) -> tuple[dict[int, dict[str, Any]], dict[str, Any]]:
        """Successful production deployments since the cursor; and whether they could be read."""
        cursor = known.cursor
        since = max(
            history_since,
            (cursor.last_deployed_at - DEPLOYMENT_OVERLAP)
            if cursor is not None and cursor.last_deployed_at is not None
            else history_since,
        )
        deployments = dict(known.deployments)
        environments = self._listing("deployments", lambda: self._all(f"{base}/environments"))
        listed = (
            self._listing("deployments", lambda: self._all(f"{base}/deployments"))
            if environments["status"] == "ok"
            else environments
        )
        state = {"status": listed["status"], "error": listed.get("error")}
        result.listed["deployments"] = state
        if listed["status"] != "ok":
            return deployments, state
        production = {name.lower() for name in self.settings.production_environments}
        names = {_text(item.get("uuid")): _text(item.get("name")) for item in environments["items"]}
        for body in listed["items"]:
            payload = deployment_payload(body, names)
            if payload is None or (payload["environment"] or "").lower() not in production:
                continue
            finished = parse_time(payload["finished_at"])
            if finished is None or finished < since or payload["id"] in deployments:
                continue
            deployments[payload["id"]] = payload
            result.changes.append(payload)
            if result.last_deployed_at is None or finished > result.last_deployed_at:
                result.last_deployed_at = finished
        return deployments, state


def deployment_payload(
    body: Mapping[str, Any], environments: Mapping[str | None, str | None]
) -> dict[str, Any] | None:
    """A successful deployment, in GitLab's shape; None for any other."""
    uuid = _text(body.get("uuid"))
    state = _object(body.get("state"))
    if uuid is None or _object(state.get("status")).get("name") != "SUCCESSFUL":
        return None
    release = _object(body.get("release")) or _object(body.get("deployable"))
    sha = _hash(release.get("commit"))
    deployment_id = provider_id(uuid)
    if sha is None or deployment_id is None:
        return None
    return {
        "kind": "deployment",
        "provider": PROVIDER,
        "id": deployment_id,
        "iid": None,
        "environment": environments.get(_text(_object(body.get("environment")).get("uuid"))),
        "status": "success",
        "ref": None,
        "sha": sha,
        "created_at": _text(release.get("created_on")),
        "finished_at": _text(state.get("completed_on")),
        "deployer": _login(state.get("deployer")),
        "tag": None,
        "pipeline_id": None,
        "trigger": dict(NOT_SUPPORTED),
        "deployment_approvals": dict(NOT_SUPPORTED),
        "release": {"status": "none"},
    }


def reader(
    client: BitbucketClient,
) -> Callable[[Parts, ChangeEvidenceSettings, datetime], BitbucketReader]:
    return lambda parts, settings, now: BitbucketReader(client, parts, settings, now)
