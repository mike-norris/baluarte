"""The sandbox's fictional providers (docs/SANDBOX.md).

Answer the collectors' read-only requests through ``httpx.MockTransport``, so the real collection
jobs run and nothing leaves the process. Deterministic for a given ``now``. Some settings are
deliberately weak so evaluation finds something to show.
"""

import hashlib
import json
import random
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any

import httpx

GITLAB_URL = "https://gitlab.tidewater.invalid"
GITHUB_ORGANIZATION = "tidewater-ledger-sandbox"
GITHUB_URL = f"https://github.com/{GITHUB_ORGANIZATION}"
# Neither secret is used: the fictional providers accept any request.
GITLAB_TOKEN = "sandbox-fictional-gitlab-token"  # noqa: S105 (fictional, never sent)
GITHUB_TOKEN = "sandbox-fictional-github-token"  # noqa: S105 (fictional, never sent)

Json = Any


def _iso(moment: datetime) -> str:
    return moment.isoformat().replace("+00:00", "Z")


def _sha(seed: str) -> str:
    """A stable, fictional 40-character commit SHA."""
    return hashlib.sha1(seed.encode(), usedforsecurity=False).hexdigest()


def _json(body: Json, status: int = 200) -> httpx.Response:
    return httpx.Response(status, json=body)


NOT_FOUND = {"message": "404 Not Found"}


# People who work in the fictional providers. Usernames match the sandbox people.
USERS: dict[str, str] = {
    "alex.rivera": "Alex Rivera",
    "morgan.lee": "Morgan Lee",
    "dana.kim": "Dana Kim",
    "sam.patel": "Sam Patel",
    "priya.nair": "Priya Nair",
    "jonas.weber": "Jonas Weber",
    "li.wei": "Li Wei",
    "omar.haddad": "Omar Haddad",
    "grace.otieno": "Grace Otieno",
    "tomas.silva": "Tomas Silva",
    "deploy-bot": "Deploy Bot",
}


def _user(username: str) -> dict[str, Any]:
    return {"id": 1000 + list(USERS).index(username), "username": username, "name": USERS[username]}


# GitLab


@dataclass
class Change:
    """A merge request merged into main, and what followed it."""

    iid: int
    title: str
    author: str
    approvers: tuple[str, ...]
    merged_days_ago: float
    pipeline: str = "success"
    failed_tests: int = 0
    deployed: bool = True


@dataclass
class GitLabProjectData:
    gitlab_id: int
    path: str
    group_id: int
    visibility: str = "private"
    default_branch: str | None = "main"
    archived: bool = False
    protected: bool = True
    approvals_required: int = 2
    author_approval: bool = False
    committer_approval: bool = False
    reset_on_push: bool = True
    maintainers: tuple[str, ...] = ("alex.rivera", "morgan.lee")
    developers: tuple[str, ...] = ("dana.kim", "priya.nair", "jonas.weber")
    blocked: tuple[str, ...] = ()
    token_lifetime_days: int | None = 90
    changes: list[Change] = field(default_factory=list)
    # Commits pushed straight to main, by days ago.
    direct_pushes: tuple[float, ...] = ()
    # A production deployment of an earlier change, by days ago (a rollback).
    rollback_days_ago: float | None = None
    issues: list[dict[str, Any]] = field(default_factory=list)


GROUPS: list[dict[str, Any]] = [
    {"id": 10, "full_path": "tidewater", "parent_id": None, "tfa": True, "grace": 24},
    {"id": 11, "full_path": "tidewater/platform", "parent_id": 10, "tfa": False, "grace": 48},
    {"id": 12, "full_path": "tidewater/payments", "parent_id": 10, "tfa": False, "grace": 48},
    {"id": 13, "full_path": "tidewater/web", "parent_id": 10, "tfa": False, "grace": 48},
]


def _issue(
    iid: int,
    title: str,
    labels: list[str],
    author: str,
    created_days_ago: float,
    closed_days_ago: float | None = None,
    assignee: str | None = None,
    kind: str = "issue",
) -> dict[str, Any]:
    return {
        "iid": iid,
        "title": title,
        "labels": labels,
        "author": author,
        "created_days_ago": created_days_ago,
        "closed_days_ago": closed_days_ago,
        "assignee": assignee,
        "type": kind,
    }


def gitlab_projects() -> list[GitLabProjectData]:
    return [
        GitLabProjectData(
            101,
            "tidewater/platform/api",
            11,
            changes=[
                Change(
                    41, "Rate limit the public API", "dana.kim", ("alex.rivera", "morgan.lee"), 26
                ),
                Change(
                    42, "Rotate signing keys monthly", "priya.nair", ("alex.rivera", "li.wei"), 19
                ),
                Change(
                    43, "Add audit fields to accounts", "jonas.weber", ("morgan.lee", "li.wei"), 12
                ),
                Change(
                    44, "Retry webhook deliveries", "dana.kim", ("alex.rivera", "priya.nair"), 6
                ),
                Change(45, "Cache currency rates", "li.wei", ("dana.kim", "morgan.lee"), 2),
            ],
            rollback_days_ago=5,
            issues=[
                _issue(
                    201,
                    "Quarterly access review for production",
                    ["compliance::access-review"],
                    "morgan.lee",
                    70,
                    55,
                    "alex.rivera",
                ),
                _issue(
                    202,
                    "Access review: remove leavers from api",
                    ["compliance::access-review"],
                    "morgan.lee",
                    40,
                    33,
                    "alex.rivera",
                ),
                _issue(
                    203,
                    "Elevated error rate after webhook release",
                    ["incident", "severity::2"],
                    "omar.haddad",
                    5,
                    4,
                    "dana.kim",
                    "incident",
                ),
                _issue(
                    204,
                    "Change request: rotate database credentials",
                    ["change-request"],
                    "alex.rivera",
                    9,
                    None,
                    "jonas.weber",
                ),
                _issue(
                    205, "Improve API docs examples", ["docs"], "sam.patel", 30, None, "sam.patel"
                ),
            ],
        ),
        GitLabProjectData(
            102,
            "tidewater/platform/infra",
            11,
            approvals_required=1,
            author_approval=True,
            token_lifetime_days=400,
            changes=[
                Change(
                    17, "Terraform: tighten security groups", "omar.haddad", ("alex.rivera",), 22
                ),
                Change(18, "Upgrade Kubernetes node pools", "omar.haddad", ("omar.haddad",), 9),
                Change(19, "Add backup retention policy", "tomas.silva", ("alex.rivera",), 3),
            ],
            issues=[
                _issue(
                    61,
                    "Disaster recovery test, Q4",
                    ["compliance::dr-test"],
                    "alex.rivera",
                    50,
                    41,
                    "omar.haddad",
                ),
                _issue(
                    62,
                    "Backup restore drill failed for ledger replica",
                    ["incident", "severity::3"],
                    "tomas.silva",
                    16,
                    14,
                    "omar.haddad",
                    "incident",
                ),
            ],
        ),
        GitLabProjectData(
            103,
            "tidewater/payments/ledger",
            12,
            maintainers=(
                "alex.rivera",
                "morgan.lee",
                "li.wei",
                "grace.otieno",
                "tomas.silva",
                "omar.haddad",
            ),
            blocked=("former.contractor",),
            changes=[
                Change(
                    88,
                    "Double-entry check on refunds",
                    "grace.otieno",
                    ("li.wei", "morgan.lee"),
                    24,
                ),
                Change(
                    89,
                    "Settle in batches of 500",
                    "li.wei",
                    ("grace.otieno", "alex.rivera"),
                    15,
                    failed_tests=2,
                    pipeline="failed",
                ),
                Change(90, "Reconcile FX fees nightly", "grace.otieno", ("li.wei",), 8),
                Change(
                    91,
                    "Fix rounding on partial refunds",
                    "tomas.silva",
                    ("grace.otieno", "li.wei"),
                    1,
                    deployed=False,
                ),
            ],
            direct_pushes=(11,),
            issues=[
                _issue(
                    301,
                    "Change request: new settlement bank",
                    ["change-request"],
                    "morgan.lee",
                    35,
                    28,
                    "grace.otieno",
                ),
                _issue(
                    302,
                    "Ledger totals off by one cent",
                    ["incident", "severity::1"],
                    "grace.otieno",
                    11,
                    10,
                    "li.wei",
                    "incident",
                ),
                _issue(
                    303,
                    "Segregation of duties for payouts",
                    ["compliance::sod"],
                    "alex.rivera",
                    20,
                    None,
                    "morgan.lee",
                ),
            ],
        ),
        GitLabProjectData(
            104,
            "tidewater/payments/checkout",
            12,
            visibility="internal",
            protected=False,
            approvals_required=1,
            reset_on_push=False,
            changes=[
                Change(12, "Apple Pay button", "jonas.weber", ("dana.kim",), 17),
                Change(13, "3-D Secure fallback", "jonas.weber", ("jonas.weber",), 4),
            ],
        ),
        GitLabProjectData(105, "tidewater/web/storefront", 13, visibility="public"),
        GitLabProjectData(106, "tidewater/web/docs", 13, visibility="public", approvals_required=1),
        GitLabProjectData(107, "tidewater/platform/legacy-batch", 11, archived=True),
        GitLabProjectData(108, "tidewater/payments/fraud-models", 12, default_branch=None),
    ]


# Engineers whose time comes from GitLab (the person's source of record is the provider), and
# the projects they log it on. Omar logs nothing for a week, so missing time has something to
# show.
ENGINEERS: dict[str, tuple[int, ...]] = {
    "priya.nair": (101, 102),
    "jonas.weber": (104, 101),
    "li.wei": (103, 101),
    "omar.haddad": (102,),
    "grace.otieno": (103,),
    "tomas.silva": (103, 102),
}
SUMMARIES = (
    "Implementation",
    "Code review",
    "Fixing tests",
    "Pairing on the design",
    "Investigating a bug",
    "Writing the migration",
)


def time_window(now: datetime) -> tuple[date, date]:
    """The first day of the month three months back, and yesterday: three whole months and
    the current month so far."""
    first = now.date().replace(day=1)
    for _ in range(3):
        first = (first - timedelta(days=1)).replace(day=1)
    return first, now.date() - timedelta(days=1)


def _nth_weekday(year: int, month: int, weekday: int, nth: int) -> date:
    """The ``nth`` given weekday of the month (0 is Monday); ``nth`` -1 is the last."""
    if nth > 0:
        first = date(year, month, 1)
        return first + timedelta(days=(weekday - first.weekday()) % 7 + 7 * (nth - 1))
    following = date(year + month // 12, month % 12 + 1, 1)
    last = following - timedelta(days=1)
    return last - timedelta(days=(last.weekday() - weekday) % 7)


def holidays(start: date, end: date) -> list[tuple[date, str]]:
    """United States federal holidays observed by Tidewater between ``start`` and ``end``."""
    found = []
    for year in range(start.year, end.year + 1):
        thanksgiving = _nth_weekday(year, 11, 3, 4)
        for day, name in (
            (date(year, 1, 1), "New Year's Day"),
            (_nth_weekday(year, 5, 0, -1), "Memorial Day"),
            (date(year, 7, 4), "Independence Day"),
            (_nth_weekday(year, 9, 0, 1), "Labor Day"),
            (thanksgiving, "Thanksgiving"),
            (thanksgiving + timedelta(days=1), "Day after Thanksgiving"),
            (date(year, 12, 25), "Christmas Day"),
        ):
            if start <= day <= end and day.weekday() < 5:
                found.append((day, name))
    return sorted(found)


def missing_week(now: datetime) -> date:
    """The Monday of the week Omar logged nothing: two weeks before the current week."""
    today = now.date()
    return today - timedelta(days=today.weekday() + 14)


def time_logs(projects: dict[int, "GitLabProjectData"], now: datetime) -> list[dict[str, Any]]:
    start, end = time_window(now)
    gap = missing_week(now)
    off = {day for day, _ in holidays(start, end)}
    logs: list[dict[str, Any]] = []
    day = start
    while day <= end:
        if day.weekday() < 5 and day not in off:
            for username, owned in ENGINEERS.items():
                if username == "omar.haddad" and gap <= day < gap + timedelta(days=7):
                    continue
                pick = random.Random(f"{username}:{day.isoformat()}")  # noqa: S311 (fictional data)
                total = pick.choice((480, 480, 480, 480, 480, 480, 420))
                first = pick.randrange(150, total - 60, 30)
                for index, minutes in enumerate((first, total - first)):
                    p = projects[owned[index % len(owned)]]
                    logs.append(_timelog(p, username, day, minutes, pick, len(logs) + 1))
        day += timedelta(days=1)
    return sorted(logs, key=lambda log: (log["spentAt"], log["id"]))


def _timelog(
    p: "GitLabProjectData",
    username: str,
    day: date,
    minutes: int,
    pick: random.Random,
    number: int,
) -> dict[str, Any]:
    def work(iid: int, labels: list[str]) -> dict[str, Any]:
        return {
            "iid": str(iid),
            "labels": {"nodes": [{"title": label} for label in labels]},
            "milestone": None,
        }

    issue = None
    merge_request = None
    if p.issues and (not p.changes or pick.random() < 0.5):
        chosen = pick.choice(p.issues)
        issue = work(chosen["iid"], chosen["labels"])
    elif p.changes:
        merge_request = work(pick.choice(p.changes).iid, [])
    else:
        issue = work(1, [])
    spent = datetime(day.year, day.month, day.day, 17, 0, tzinfo=UTC)
    return {
        "id": f"gid://gitlab/Timelog/{p.gitlab_id * 100000 + number}",
        "spentAt": _iso(spent),
        "timeSpent": minutes * 60,
        "summary": pick.choice(SUMMARIES),
        "user": {"username": username, "name": USERS[username]},
        "issue": issue,
        "mergeRequest": merge_request,
        "_project": p.gitlab_id,
    }


class FictionalGitLab:
    """Tidewater Ledger's GitLab, read-only but for change request issues."""

    def __init__(self, now: datetime) -> None:
        self.now = now
        self.projects = {p.gitlab_id: p for p in gitlab_projects()}
        self.groups = [dict(group) for group in GROUPS]
        self.unanswered: list[str] = []
        self._logs: list[dict[str, Any]] | None = None

    def at(self, days_ago: float) -> str:
        return _iso(self.now - timedelta(days=days_ago))

    @property
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)

    # Bodies

    def group(self, data: dict[str, Any]) -> dict[str, Any]:
        path = data["full_path"]
        return {
            "id": data["id"],
            "full_path": path,
            "name": path.rsplit("/", 1)[-1].title(),
            "parent_id": data["parent_id"],
            "visibility": "private",
            "require_two_factor_authentication": data["tfa"],
            "two_factor_grace_period": data["grace"],
            "web_url": f"{GITLAB_URL}/groups/{path}",
        }

    def project(self, p: GitLabProjectData) -> dict[str, Any]:
        namespace = p.path.rsplit("/", 1)[0]
        return {
            "id": p.gitlab_id,
            "path_with_namespace": p.path,
            "name": p.path.rsplit("/", 1)[-1],
            "namespace": {"id": p.group_id, "kind": "group", "full_path": namespace},
            "visibility": p.visibility,
            "archived": p.archived,
            "default_branch": p.default_branch,
            "empty_repo": p.default_branch is None,
            "web_url": f"{GITLAB_URL}/{p.path}",
            "created_at": self.at(400),
            "last_activity_at": self.at(1),
            "topics": [],
            "allow_pipeline_trigger_approve_deployment": p.gitlab_id != 101,
        }

    def members(self, p: GitLabProjectData) -> list[dict[str, Any]]:
        found: list[dict[str, Any]] = []
        for name in p.maintainers:
            level = 50 if name == "alex.rivera" else 40
            found.append(_user(name) | {"access_level": level, "state": "active"})
        for name in p.developers:
            found.append(_user(name) | {"access_level": 30, "state": "active"})
        for name in p.blocked:
            found.append(
                {"id": 1900, "username": name, "name": "Former Contractor"}
                | {"access_level": 40, "state": "blocked"}
            )
        return found

    def tokens(self, p: GitLabProjectData) -> list[dict[str, Any]]:
        if p.token_lifetime_days is None:
            return []
        created = self.now - timedelta(days=30)
        return [
            {
                "id": 5000 + p.gitlab_id,
                "name": "ci-deploy",
                "scopes": ["read_api", "read_registry"],
                "access_level": 40,
                "active": True,
                "revoked": False,
                "created_at": _iso(created),
                "expires_at": (created + timedelta(days=p.token_lifetime_days)).date().isoformat(),
                "last_used_at": self.at(1),
                "user_id": 1950,
            }
        ]

    def approval_settings(self, p: GitLabProjectData) -> dict[str, Any]:
        return {
            "approvals_before_merge": 0,
            "reset_approvals_on_push": p.reset_on_push,
            "disable_overriding_approvers_per_merge_request": True,
            "merge_requests_author_approval": p.author_approval,
            "merge_requests_disable_committers_approval": not p.committer_approval,
            "require_password_to_approve": False,
            "require_reauthentication_to_approve": False,
        }

    def approval_rules(self, p: GitLabProjectData) -> list[dict[str, Any]]:
        return [
            {
                "id": 700 + p.gitlab_id,
                "name": "Reviewers",
                "rule_type": "any_approver",
                "approvals_required": p.approvals_required,
                "applies_to_all_protected_branches": True,
                "protected_branches": [],
            }
        ]

    # Change history

    def merge_request(self, p: GitLabProjectData, c: Change) -> dict[str, Any]:
        return {
            "id": p.gitlab_id * 1000 + c.iid,
            "iid": c.iid,
            "project_id": p.gitlab_id,
            "title": c.title,
            "web_url": f"{GITLAB_URL}/{p.path}/-/merge_requests/{c.iid}",
            "author": _user(c.author),
            "merge_user": _user(c.approvers[0]),
            "created_at": self.at(c.merged_days_ago + 2),
            "merged_at": self.at(c.merged_days_ago),
            "updated_at": self.at(c.merged_days_ago),
            "target_branch": "main",
            "source_branch": f"change-{c.iid}",
            "state": "merged",
            "sha": _sha(f"{p.path}!{c.iid}:head"),
            "merge_commit_sha": _sha(f"{p.path}!{c.iid}:merge"),
            "squash_commit_sha": None,
        }

    def commits(self, p: GitLabProjectData) -> list[dict[str, Any]]:
        """First-parent commits on main, newest first."""
        found = [
            {
                "id": _sha(f"{p.path}!{c.iid}:merge"),
                "title": f"Merge branch 'change-{c.iid}' into 'main'",
                "author_name": USERS[c.approvers[0]],
                "author_email": f"{c.approvers[0]}@tidewater.invalid",
                "committed_date": self.at(c.merged_days_ago),
            }
            for c in p.changes
        ]
        found += [
            {
                "id": _sha(f"{p.path}:push:{days}"),
                "title": "Hotfix: raise settlement timeout",
                "author_name": USERS["tomas.silva"],
                "author_email": "tomas.silva@tidewater.invalid",
                "committed_date": self.at(days),
            }
            for days in p.direct_pushes
        ]
        return sorted(found, key=lambda c: c["committed_date"], reverse=True)

    def pipeline_for(self, p: GitLabProjectData, sha: str) -> dict[str, Any] | None:
        for c in p.changes:
            if sha in (_sha(f"{p.path}!{c.iid}:head"), _sha(f"{p.path}!{c.iid}:merge")):
                return {
                    "id": p.gitlab_id * 10000 + c.iid,
                    "sha": sha,
                    "ref": "main",
                    "status": c.pipeline,
                    "source": "push",
                    "finished_at": self.at(c.merged_days_ago),
                    "web_url": f"{GITLAB_URL}/{p.path}/-/pipelines/{p.gitlab_id * 10000 + c.iid}",
                }
        for days in p.direct_pushes:
            if sha == _sha(f"{p.path}:push:{days}"):
                return {
                    "id": p.gitlab_id * 10000 + 999,
                    "sha": sha,
                    "ref": "main",
                    "status": "success",
                    "source": "push",
                    "finished_at": self.at(days),
                }
        return None

    def pipeline_by_id(self, p: GitLabProjectData, pipeline_id: int) -> dict[str, Any] | None:
        for c in p.changes:
            if pipeline_id == p.gitlab_id * 10000 + c.iid:
                return self.pipeline_for(p, _sha(f"{p.path}!{c.iid}:merge"))
        if pipeline_id == p.gitlab_id * 10000 + 999 and p.direct_pushes:
            return self.pipeline_for(p, _sha(f"{p.path}:push:{p.direct_pushes[0]}"))
        return None

    def test_summary(self, p: GitLabProjectData, pipeline_id: int) -> dict[str, Any]:
        failed = next(
            (c.failed_tests for c in p.changes if pipeline_id == p.gitlab_id * 10000 + c.iid), 0
        )
        total = 240 + pipeline_id % 37
        return {
            "total": {
                "count": total,
                "success": total - failed,
                "failed": failed,
                "skipped": 0,
                "error": 0,
            },
            "test_suites": [{"name": "unit", "total_count": total, "failed_count": failed}],
        }

    def deployments(self, p: GitLabProjectData) -> list[dict[str, Any]]:
        found: list[dict[str, Any]] = []
        number = 0
        for c in p.changes:
            if not c.deployed:
                continue
            number += 1
            found.append(
                self._deployment(
                    p, number, _sha(f"{p.path}!{c.iid}:merge"), c.merged_days_ago - 0.1
                )
            )
        for days in p.direct_pushes:
            number += 1
            found.append(self._deployment(p, number, _sha(f"{p.path}:push:{days}"), days - 0.05))
        if p.rollback_days_ago is not None:
            # Redeploying the change before the newest one deployed by then.
            earlier = [c for c in p.changes if c.merged_days_ago > p.rollback_days_ago + 1]
            if earlier:
                number += 1
                target = earlier[-1]
                found.append(
                    self._deployment(
                        p, number, _sha(f"{p.path}!{target.iid}:merge"), p.rollback_days_ago
                    )
                )
        return sorted(found, key=lambda d: d["updated_at"], reverse=True)

    def _deployment(
        self, p: GitLabProjectData, number: int, sha: str, days_ago: float
    ) -> dict[str, Any]:
        pipeline = self.pipeline_for(p, sha)
        return {
            "id": p.gitlab_id * 100 + number,
            "iid": number,
            "ref": "main",
            "sha": sha,
            "status": "success",
            "created_at": self.at(days_ago + 0.02),
            "updated_at": self.at(days_ago),
            "user": _user("deploy-bot"),
            "environment": {"name": "production"},
            "deployable": {
                "name": "deploy",
                "tag": False,
                "finished_at": self.at(days_ago),
                "pipeline": {"id": pipeline["id"]} if pipeline else None,
            },
            "approvals": [],
            "pending_approval_count": 0,
        }

    def change_for_commit(self, p: GitLabProjectData, sha: str) -> list[dict[str, Any]]:
        for c in p.changes:
            if sha in (_sha(f"{p.path}!{c.iid}:merge"), _sha(f"{p.path}!{c.iid}:head")):
                return [self.merge_request(p, c)]
        return []

    def issue(self, p: GitLabProjectData, data: dict[str, Any]) -> dict[str, Any]:
        closed = data["closed_days_ago"]
        updated = closed if closed is not None else max(data["created_days_ago"] - 3, 0.5)
        assignee = data["assignee"]
        return {
            "id": p.gitlab_id * 1000 + data["iid"],
            "iid": data["iid"],
            "project_id": p.gitlab_id,
            "title": data["title"],
            "description": f"{data['title']}. Fictional sandbox issue.",
            "state": "closed" if closed is not None else "opened",
            "issue_type": data["type"],
            "type": data["type"].upper(),
            "labels": data["labels"],
            "author": _user(data["author"]),
            "assignees": [_user(assignee)] if assignee else [],
            "milestone": None,
            "web_url": f"{GITLAB_URL}/{p.path}/-/issues/{data['iid']}",
            "confidential": False,
            "created_at": self.at(data["created_days_ago"]),
            "updated_at": self.at(updated),
            "closed_at": self.at(closed) if closed is not None else None,
            "time_stats": {"time_estimate": 0, "total_time_spent": 0},
        }

    # Routing

    def handle(self, request: httpx.Request) -> httpx.Response:
        opened = re.fullmatch(r"/api/v4/projects/(\d+)/issues", request.url.path)
        if request.method == "POST" and opened:
            return self.open_issue(int(opened[1]), request)
        if request.method not in ("GET", "POST") or (
            request.method == "POST" and request.url.path != "/api/graphql"
        ):
            return _json({"message": "405 Method Not Allowed"}, 405)
        path = request.url.path
        if path == "/api/graphql":
            return self.graphql(request)
        path = path.removeprefix("/api/v4")
        answer = self.route(path, request.url.params)
        if answer is None:
            self.unanswered.append(path)
            return _json(NOT_FOUND, 404)
        return answer

    def open_issue(self, project_id: int, request: httpx.Request) -> httpx.Response:
        """The one write the sandbox answers: a change request opened as an issue. Nothing is
        kept; the issue number comes from its title."""
        project = self.projects.get(project_id)
        if project is None:
            return _json(NOT_FOUND, 404)
        title = httpx.QueryParams(request.content.decode()).get("title", "")
        iid = 500 + int(hashlib.sha256(title.encode()).hexdigest()[:4], 16) % 400
        return _json(
            {
                "id": 70000 + iid,
                "iid": iid,
                "project_id": project_id,
                "title": title,
                "web_url": f"{GITLAB_URL}/{project.path}/-/issues/{iid}",
            },
            201,
        )

    def route(self, path: str, params: httpx.QueryParams) -> httpx.Response | None:
        if path == "/version":
            return _json({"version": "17.11.2-ee", "revision": "sandbox", "enterprise": True})
        if path == "/personal_access_tokens/self":
            return _json(
                {
                    "id": 9,
                    "name": "baluarte-read",
                    "scopes": ["read_api"],
                    "active": True,
                    "revoked": False,
                    "expires_at": (self.now + timedelta(days=200)).date().isoformat(),
                }
            )
        if path == "/user":
            return _json(
                {"id": 1999, "username": "baluarte-reader", "state": "active", "bot": True}
            )
        if path in ("/license", "/application/settings", "/application/statistics"):
            return _json({"message": "403 Forbidden"}, 403)
        if path == "/groups":
            return _json([self.group(g) for g in self.groups])
        if found := re.fullmatch(r"/groups/(\d+)", path):
            group = next((g for g in self.groups if g["id"] == int(found[1])), None)
            return _json(self.group(group)) if group else None
        if re.fullmatch(r"/groups/\d+/(labels|protected_environments)", path):
            return _json([])
        if path == "/projects":
            return _json([self.project(p) for p in self.projects.values()])
        if path == "/users":
            name = params.get("username", "")
            return _json([_user(name)] if name in USERS else [])
        found = re.fullmatch(r"/projects/(\d+)(/.*)?", path)
        if found is None:
            return None
        p = self.projects.get(int(found[1]))
        if p is None:
            return None
        return self.project_route(p, found[2] or "", params)

    def project_route(
        self, p: GitLabProjectData, rest: str, params: httpx.QueryParams
    ) -> httpx.Response | None:
        simple: dict[str, Callable[[], Json]] = {
            "": lambda: self.project(p),
            "/protected_branches": lambda: (
                [{"id": 1, "name": p.default_branch, "allow_force_push": False}]
                if p.protected and p.default_branch
                else []
            ),
            "/approvals": lambda: self.approval_settings(p),
            "/approval_rules": lambda: self.approval_rules(p),
            "/members/all": lambda: self.members(p),
            "/access_tokens": lambda: self.tokens(p),
            "/merge_requests": lambda: [
                self.merge_request(p, c) for c in sorted(p.changes, key=lambda c: c.merged_days_ago)
            ],
            "/repository/commits": lambda: self.commits(p),
            "/deployments": lambda: self.deployments(p),
            "/protected_tags": lambda: [],
            "/protected_environments": lambda: [
                {"name": "production", "deploy_access_levels": [], "required_approval_count": 0}
            ],
            "/labels": lambda: [],
            "/releases": lambda: [],
            "/issues": lambda: [self.issue(p, i) for i in p.issues],
            "/environments": lambda: [{"id": 1, "name": "production", "tier": "production"}],
        }
        if rest in simple:
            return _json(simple[rest]())
        if rest == "/pipelines":
            pipeline = self.pipeline_for(p, params.get("sha", ""))
            return _json([pipeline] if pipeline else [])
        if found := re.fullmatch(r"/pipelines/(\d+)", rest):
            pipeline = self.pipeline_by_id(p, int(found[1]))
            return _json(pipeline) if pipeline else None
        if found := re.fullmatch(r"/pipelines/(\d+)/test_report_summary", rest):
            return _json(self.test_summary(p, int(found[1])))
        if found := re.fullmatch(r"/merge_requests/(\d+)(/\w+)?", rest):
            change = next((c for c in p.changes if c.iid == int(found[1])), None)
            if change is None:
                return None
            if found[2] is None:
                return _json(self.merge_request(p, change))
            if found[2] == "/approvals":
                return _json(
                    {
                        "approved": True,
                        "approved_by": [
                            {
                                "user": _user(name),
                                "approved_at": self.at(change.merged_days_ago + 0.5),
                            }
                            for name in change.approvers
                        ],
                    }
                )
            if found[2] == "/closes_issues":
                return _json([])
            if found[2] == "/pipelines":
                pipeline = self.pipeline_for(p, _sha(f"{p.path}!{change.iid}:head"))
                return _json([pipeline] if pipeline else [])
            return None
        if found := re.fullmatch(r"/repository/commits/(\w+)/merge_requests", rest):
            return _json(self.change_for_commit(p, found[1]))
        if found := re.fullmatch(r"/repository/commits/(\w+)", rest):
            commit = next((c for c in self.commits(p) if c["id"] == found[1]), None)
            return _json(commit) if commit else None
        if found := re.fullmatch(r"/deployments/(\d+)", rest):
            deployment = next((d for d in self.deployments(p) if d["id"] == int(found[1])), None)
            return _json(deployment) if deployment else None
        if re.fullmatch(
            r"/issues/\d+/(notes|links|related_merge_requests|resource_\w+_events)", rest
        ):
            return _json([])
        if found := re.fullmatch(r"/issues/(\d+)/closed_by", rest):
            # Each closed change request was closed by the newest merged change.
            data = next((i for i in p.issues if i["iid"] == int(found[1])), None)
            if data is None or data["closed_days_ago"] is None or not p.changes:
                return _json([])
            return _json([self.merge_request(p, p.changes[-1])])
        if found := re.fullmatch(r"/issues/(\d+)", rest):
            data = next((i for i in p.issues if i["iid"] == int(found[1])), None)
            return _json(self.issue(p, data)) if data else None
        return None

    def timelogs(self, path: str) -> list[dict[str, Any]]:
        """Time the engineers logged in GitLab on this project, oldest first."""
        p = next((p for p in self.projects.values() if p.path == path), None)
        if p is None:
            return []
        return [log for log in self._timelogs() if log["_project"] == p.gitlab_id]

    def _timelogs(self) -> list[dict[str, Any]]:
        if self._logs is None:
            self._logs = time_logs(self.projects, self.now)
        return self._logs

    def graphql(self, request: httpx.Request) -> httpx.Response:
        """Security policy and time queries: no policies; time logged by the engineers who log
        it in GitLab (``ENGINEERS``)."""
        from baluarte.integrations.gitlab.security_policies import FIELDS

        if request.method == "GET":
            query = request.url.params.get("query", "")
            variables = json.loads(request.url.params.get("variables", "{}"))
        else:
            body = json.loads(request.content or b"{}")
            query = str(body.get("query", ""))
            variables = body.get("variables") or {}
        empty = {"nodes": [], "pageInfo": {"hasNextPage": False, "endCursor": None}}
        if "project(fullPath" in query and "timelogs" in query:
            start, end = variables.get("start"), variables.get("end")
            nodes = [
                {k: v for k, v in log.items() if not k.startswith("_")}
                for log in self.timelogs(str(variables.get("path")))
                if (start is None or log["spentAt"] >= start)
                and (end is None or log["spentAt"] <= end)
            ]
            offset = int(variables.get("after") or 0)
            size = 1 if "first: 1)" in query else 100
            more = offset + size < len(nodes)
            page = {
                "nodes": nodes[offset : offset + size],
                "pageInfo": {
                    "hasNextPage": more,
                    "endCursor": str(offset + size) if more else None,
                },
            }
            return _json({"data": {"project": {"timelogs": page}}})
        if "project(fullPath" in query and "workItems" in query:
            return _json({"data": {"project": {"workItems": empty}}})
        if "group(fullPath" in query and "workItems(" in query:
            return _json({"data": {"group": {"workItems": empty}}})
        if "group(fullPath" in query and "epics(" in query:
            return _json({"data": {"group": {"epics": empty}}})
        root = "target" if "target:" in query else "group"
        found: dict[str, Any] = {"securityPolicyProject": None}
        for policy_type, name in FIELDS.items():
            if f"{policy_type}: {name}(" in query:
                found[policy_type] = empty
        return _json({"data": {root: found}})


# GitHub


@dataclass
class GitHubRepo:
    repo_id: int
    name: str
    visibility: str = "private"
    protected_reviews: int | None = 1
    secret_scanning: bool = True
    push_protection: bool = True
    dependabot: bool = True
    code_scanning: bool = True
    pulls: list[Change] = field(default_factory=list)


def github_repos() -> list[GitHubRepo]:
    return [
        GitHubRepo(
            9001,
            "mobile-app",
            protected_reviews=2,
            pulls=[
                Change(310, "Biometric sign-in", "sam.patel", ("dana.kim", "priya.nair"), 21),
                Change(311, "Offline payment queue", "sam.patel", ("dana.kim",), 10),
                Change(312, "Accessibility labels", "priya.nair", ("sam.patel",), 3),
            ],
        ),
        GitHubRepo(
            9002,
            "data-pipelines",
            protected_reviews=None,
            push_protection=False,
            code_scanning=False,
            pulls=[
                Change(57, "Nightly ledger export", "li.wei", (), 14),
                Change(58, "Partition events by day", "li.wei", ("grace.otieno",), 5),
            ],
        ),
        GitHubRepo(9003, "status-page", visibility="public", dependabot=False),
    ]


class FictionalGitHub:
    """Tidewater Ledger's GitHub organization, read-only but for change request issues."""

    def __init__(self, now: datetime) -> None:
        self.now = now
        self.repos = {r.name: r for r in github_repos()}
        self.unanswered: list[str] = []

    def at(self, days_ago: float) -> str:
        return _iso(self.now - timedelta(days=days_ago))

    @property
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)

    def open_issue(self, name: str, request: httpx.Request) -> httpx.Response:
        """A change request opened as an issue. Nothing is kept; the number comes from the title."""
        repo = self.repos.get(name)
        if repo is None:
            return _json({"message": "Not Found"}, 404)
        title = str(json.loads(request.content or b"{}").get("title", ""))
        number = 500 + int(hashlib.sha256(title.encode()).hexdigest()[:4], 16) % 400
        return _json(
            {
                "id": 80000 + number,
                "number": number,
                "title": title,
                "html_url": f"{GITHUB_URL}/{name}/issues/{number}",
            },
            201,
        )

    def repo(self, r: GitHubRepo) -> dict[str, Any]:
        def status(on: bool) -> dict[str, str]:
            return {"status": "enabled" if on else "disabled"}

        return {
            "id": r.repo_id,
            "name": r.name,
            "full_name": f"{GITHUB_ORGANIZATION}/{r.name}",
            "owner": {"id": 8800, "login": GITHUB_ORGANIZATION},
            "visibility": r.visibility,
            "private": r.visibility != "public",
            "archived": False,
            "default_branch": "main",
            "html_url": f"{GITHUB_URL}/{r.name}",
            "security_and_analysis": {
                "secret_scanning": status(r.secret_scanning),
                "secret_scanning_push_protection": status(r.push_protection),
                "dependabot_security_updates": status(r.dependabot),
            },
        }

    def _github_user(self, username: str) -> dict[str, Any]:
        found = _user(username)
        return {"id": found["id"], "login": username}

    def pull(self, r: GitHubRepo, c: Change, *, single: bool = False) -> dict[str, Any]:
        """A pull request as GitHub lists it; only the pull request itself says who merged it."""
        merger = {"merged_by": self._github_user(c.approvers[0] if c.approvers else c.author)}
        return {
            **(merger if single else {}),
            "number": c.iid,
            "title": c.title,
            "html_url": f"{GITHUB_URL}/{r.name}/pull/{c.iid}",
            "user": self._github_user(c.author),
            "created_at": self.at(c.merged_days_ago + 1),
            "updated_at": self.at(c.merged_days_ago),
            "closed_at": self.at(c.merged_days_ago),
            "merged_at": self.at(c.merged_days_ago),
            "state": "closed",
            "base": {"ref": "main"},
            "head": {"sha": _sha(f"{r.name}#{c.iid}:head")},
            "merge_commit_sha": _sha(f"{r.name}#{c.iid}:merge"),
        }

    def commits(self, r: GitHubRepo) -> list[dict[str, Any]]:
        ordered = sorted(r.pulls, key=lambda c: c.merged_days_ago)
        found = []
        for index, c in enumerate(ordered):
            parent = (
                _sha(f"{r.name}#{ordered[index + 1].iid}:merge")
                if index + 1 < len(ordered)
                else _sha(f"{r.name}:root")
            )
            found.append(
                {
                    "sha": _sha(f"{r.name}#{c.iid}:merge"),
                    "commit": {
                        "message": f"{c.title} (#{c.iid})",
                        "author": {"name": USERS[c.author], "date": self.at(c.merged_days_ago)},
                        "committer": {"name": "GitHub", "date": self.at(c.merged_days_ago)},
                    },
                    "author": self._github_user(c.author),
                    "parents": [{"sha": parent}],
                }
            )
        return found

    def deployments(self, r: GitHubRepo) -> list[dict[str, Any]]:
        return [
            {
                "id": r.repo_id * 100 + c.iid,
                "sha": _sha(f"{r.name}#{c.iid}:merge"),
                "ref": "main",
                "environment": "production",
                "created_at": self.at(c.merged_days_ago - 0.1),
                "creator": self._github_user("deploy-bot"),
            }
            for c in sorted(r.pulls, key=lambda c: c.merged_days_ago)
        ]

    def handle(self, request: httpx.Request) -> httpx.Response:
        opened = re.fullmatch(rf"/repos/{GITHUB_ORGANIZATION}/([^/]+)/issues", request.url.path)
        if request.method == "POST" and opened:
            return self.open_issue(opened[1], request)
        if request.method != "GET":
            return _json({"message": "Not Found"}, 404)
        answer = self.route(request.url.path, request.url.params)
        if answer is None:
            self.unanswered.append(request.url.path)
            return _json({"message": "Not Found"}, 404)
        return answer

    def route(self, path: str, params: httpx.QueryParams) -> httpx.Response | None:
        org = f"/orgs/{GITHUB_ORGANIZATION}"
        members = [
            self._github_user(n)
            for n in ("sam.patel", "dana.kim", "priya.nair", "li.wei", "grace.otieno")
        ]
        if path == "/user":
            return _json({"login": "tidewater-reader"})
        if path == f"/user/memberships/orgs/{GITHUB_ORGANIZATION}":
            return _json({"role": "member", "state": "active"})
        if path == org:
            return _json(
                {
                    "id": 8800,
                    "login": GITHUB_ORGANIZATION,
                    "name": "Tidewater Ledger (sandbox)",
                    "two_factor_requirement_enabled": True,
                }
            )
        if path == f"{org}/repos":
            return _json([self.repo(r) for r in self.repos.values()])
        if path == f"{org}/teams":
            return _json([{"id": 71, "slug": "mobile", "name": "Mobile", "privacy": "closed"}])
        if path == f"{org}/members":
            role = params.get("role")
            if role == "admin":
                return _json(members[:1])
            return _json(members[1:] if role == "member" else members)
        if path == f"{org}/teams/mobile/members":
            role = params.get("role")
            return _json(members[:1] if role == "maintainer" else members[1:3])
        found = re.fullmatch(rf"/repos/{GITHUB_ORGANIZATION}/([\w.-]+)(/.*)?", path)
        if found is None:
            return None
        r = self.repos.get(found[1])
        if r is None:
            return None
        return self.repo_route(r, found[2] or "", params)

    def repo_route(
        self, r: GitHubRepo, rest: str, params: httpx.QueryParams
    ) -> httpx.Response | None:
        if rest == "":
            return _json(self.repo(r))
        if rest == "/branches/main/protection":
            if r.protected_reviews is None:
                return _json({"message": "Branch not protected"}, 404)
            return _json(
                {
                    "required_pull_request_reviews": {
                        "required_approving_review_count": r.protected_reviews,
                        "dismiss_stale_reviews": True,
                    },
                    "enforce_admins": {"enabled": True},
                    "allow_force_pushes": {"enabled": False},
                }
            )
        if rest == "/rules/branches/main":
            return _json([])
        if rest == "/code-scanning/analyses":
            if not r.code_scanning:
                return _json({"message": "no analysis found"}, 404)
            return _json([{"id": r.repo_id, "ref": "refs/heads/main", "created_at": self.at(1)}])
        if rest == "/labels":
            return _json([])
        if rest == "/pulls":
            return _json(
                [self.pull(r, c) for c in sorted(r.pulls, key=lambda c: c.merged_days_ago)]
            )
        if found := re.fullmatch(r"/pulls/(\d+)", rest):
            change = next((c for c in r.pulls if c.iid == int(found[1])), None)
            if change is not None:
                return httpx.Response(200, json=self.pull(r, change, single=True))
        if found := re.fullmatch(r"/pulls/(\d+)/reviews", rest):
            change = next((c for c in r.pulls if c.iid == int(found[1])), None)
            if change is None:
                return None
            return _json(
                [
                    {
                        "id": r.repo_id * 1000 + change.iid * 10 + index,
                        "user": self._github_user(name),
                        "state": "APPROVED",
                        "submitted_at": self.at(change.merged_days_ago + 0.3),
                    }
                    for index, name in enumerate(change.approvers)
                ]
            )
        if rest == "/commits":
            return _json(self.commits(r))
        if found := re.fullmatch(r"/commits/(\w+)/pulls", rest):
            return _json(
                [self.pull(r, c) for c in r.pulls if found[1] == _sha(f"{r.name}#{c.iid}:merge")]
            )
        if rest == "/deployments":
            return _json(list(reversed(self.deployments(r))))
        if found := re.fullmatch(r"/deployments/(\d+)/statuses", rest):
            deployment = next((d for d in self.deployments(r) if d["id"] == int(found[1])), None)
            if deployment is None:
                return None
            return _json([{"state": "success", "created_at": deployment["created_at"]}])
        if rest == "/actions/runs":
            sha = params.get("head_sha", "")
            runs = [
                {
                    "id": r.repo_id * 1000 + c.iid,
                    "workflow_id": 1,
                    "name": "ci",
                    "head_sha": sha,
                    "status": "completed",
                    "conclusion": "success",
                    "created_at": self.at(c.merged_days_ago + 0.2),
                    "updated_at": self.at(c.merged_days_ago + 0.1),
                }
                for c in r.pulls
                if sha == _sha(f"{r.name}#{c.iid}:head")
            ]
            return _json({"total_count": len(runs), "workflow_runs": runs})
        if rest == "/issues":
            return _json([])
        # Release evidence: fictional deployments ship the default branch from no
        # workflow run; no tag rulesets, and a production environment without reviewers.
        if rest == "/git/ref/heads/main":
            return _json({"ref": "refs/heads/main", "object": {"type": "commit"}})
        if rest.startswith("/git/ref/tags/"):
            return _json({"message": "Not Found"}, 404)
        if rest == "/rulesets":
            return _json([])
        if rest == "/environments":
            return _json(
                {
                    "total_count": 1,
                    "environments": [
                        {
                            "name": "production",
                            "protection_rules": [],
                            "deployment_branch_policy": None,
                        }
                    ],
                }
            )
        return None
