"""The sandbox's fictional providers (docs/SANDBOX.md).

Answer the collectors' read-only requests through ``httpx.MockTransport``, so the real collection
jobs run and nothing leaves the process. Deterministic for a given ``now``. Some settings are
deliberately weak so evaluation finds something to show.
"""

import hashlib
import json
import random
import re
from collections.abc import Callable, Collection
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
BITBUCKET_WORKSPACE = "tidewater-ledger-sandbox"
BITBUCKET_EMAIL = "reader@tidewater.invalid"
BITBUCKET_TOKEN = "sandbox-fictional-bitbucket-token"  # noqa: S105 (fictional, never sent)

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
    # Issues it closes; its time follows their treatment in the label map.
    closes: tuple[int, ...] = ()
    labels: tuple[str, ...] = ()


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


# Epics, by reference, with their labels. Issues take their epic's treatment unless they carry
# their own. Flagged: an epic with no finance label, an issue with neither epic nor label, and an
# issue whose finance labels disagree. infra#61 is Omar's: they label it in GitLab.
LEDGER = "tidewater/payments&1"
UPKEEP = "tidewater/platform&3"
OBSERVABILITY = "tidewater/platform&4"
EPICS: dict[str, tuple[str, list[str]]] = {
    LEDGER: ("Real-time ledger", ["feature"]),
    UPKEEP: ("Keep the platform running", ["maintenance"]),
    OBSERVABILITY: ("Observability", []),
}
# The label a person gives an issue in GitLab when Baluarte asks for one (sandbox only).
FIX_LABEL = "maintenance"


def _issue(
    iid: int,
    title: str,
    labels: list[str],
    author: str,
    created_days_ago: float,
    closed_days_ago: float | None = None,
    assignee: str | None = None,
    kind: str = "issue",
    epic: str | None = None,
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
        "epic": epic,
    }


def gitlab_projects() -> list[GitLabProjectData]:
    return [
        GitLabProjectData(
            101,
            "tidewater/platform/api",
            11,
            changes=[
                Change(
                    41,
                    "Rate limit the public API",
                    "dana.kim",
                    ("alex.rivera", "morgan.lee"),
                    26,
                    closes=(203,),
                ),
                Change(
                    42,
                    "Rotate signing keys monthly",
                    "priya.nair",
                    ("alex.rivera", "li.wei"),
                    19,
                    closes=(204,),
                ),
                Change(
                    43,
                    "Add audit fields to accounts",
                    "jonas.weber",
                    ("morgan.lee", "li.wei"),
                    12,
                    closes=(202,),
                ),
                Change(
                    44,
                    "Retry webhook deliveries",
                    "dana.kim",
                    ("alex.rivera", "priya.nair"),
                    6,
                    closes=(203,),
                ),
                Change(
                    45,
                    "Cache currency rates",
                    "li.wei",
                    ("dana.kim", "morgan.lee"),
                    2,
                    labels=("performance", "maintenance"),
                ),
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
                    epic=UPKEEP,
                ),
                _issue(
                    202,
                    "Access review: remove leavers from api",
                    ["compliance::access-review"],
                    "morgan.lee",
                    40,
                    33,
                    "alex.rivera",
                    epic=UPKEEP,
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
                    epic=OBSERVABILITY,
                ),
                _issue(
                    204,
                    "Change request: rotate database credentials",
                    ["change-request"],
                    "alex.rivera",
                    9,
                    None,
                    "jonas.weber",
                    epic=UPKEEP,
                ),
                # Two finance labels that disagree: flagged until one is removed.
                _issue(
                    205,
                    "Improve API docs examples",
                    ["docs", "feature", "maintenance"],
                    "sam.patel",
                    30,
                    None,
                    "sam.patel",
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
                    17,
                    "Terraform: tighten security groups",
                    "omar.haddad",
                    ("alex.rivera",),
                    22,
                    closes=(61,),
                ),
                Change(
                    18,
                    "Upgrade Kubernetes node pools",
                    "omar.haddad",
                    ("omar.haddad",),
                    9,
                    closes=(61,),
                ),
                Change(
                    19,
                    "Add backup retention policy",
                    "tomas.silva",
                    ("alex.rivera",),
                    3,
                    closes=(62,),
                ),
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
                    ["incident", "severity::3", "bug"],
                    "tomas.silva",
                    16,
                    14,
                    "omar.haddad",
                    "incident",
                    epic=UPKEEP,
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
                    closes=(302,),
                ),
                Change(
                    89,
                    "Settle in batches of 500",
                    "li.wei",
                    ("grace.otieno", "alex.rivera"),
                    15,
                    failed_tests=2,
                    pipeline="failed",
                    closes=(301,),
                ),
                Change(
                    90, "Reconcile FX fees nightly", "grace.otieno", ("li.wei",), 8, closes=(301,)
                ),
                Change(
                    91,
                    "Fix rounding on partial refunds",
                    "tomas.silva",
                    ("grace.otieno", "li.wei"),
                    1,
                    deployed=False,
                    closes=(302,),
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
                    epic=LEDGER,
                ),
                _issue(
                    302,
                    "Ledger totals off by one cent",
                    ["incident", "severity::1", "bug"],
                    "grace.otieno",
                    11,
                    10,
                    "li.wei",
                    "incident",
                    epic=LEDGER,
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
                Change(
                    13,
                    "3-D Secure fallback",
                    "jonas.weber",
                    ("jonas.weber",),
                    4,
                    labels=("feature",),
                ),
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


# (username, project, "issue" or "merge_request", iid, day) -> the minutes a person set in GitLab
# when asked.
Corrected = dict[tuple[str, int, str, int, date], int]
# Logs added in GitLab are numbered from here, so the generated logs keep their IDs.
ADDED = 90000


def time_logs(
    projects: dict[int, "GitLabProjectData"],
    now: datetime,
    filled: Collection[tuple[str, date]] = (),
    corrected: Corrected | None = None,
) -> list[dict[str, Any]]:
    """The engineers' time logs, with the (username, Monday) weeks ``filled`` after Baluarte found
    them missing and the ``corrected`` logs."""
    start, end = time_window(now)
    gap = missing_week(now)
    off = {day for day, _ in holidays(start, end)}
    logs: list[dict[str, Any]] = []
    added: list[dict[str, Any]] = []
    day = start
    while day <= end:
        if day.weekday() < 5 and day not in off:
            for username, owned in ENGINEERS.items():
                missing = username == "omar.haddad" and gap <= day < gap + timedelta(days=7)
                pick = random.Random(f"{username}:{day.isoformat()}")  # noqa: S311 (fictional data)
                # A filled-in week covers the whole schedule.
                total = 480 if missing else pick.choice((480, 480, 480, 480, 480, 480, 420))
                first = pick.randrange(150, total - 60, 30)
                for index, minutes in enumerate((first, total - first)):
                    p = projects[owned[index % len(owned)]]
                    if not missing:
                        logs.append(_timelog(p, username, day, minutes, pick, len(logs) + 1))
                    elif (username, gap) in filled:
                        added.append(_timelog(p, username, day, minutes, pick, ADDED + len(added)))
        day += timedelta(days=1)
    logs += added
    for (username, project, kind, iid, on), minutes in (corrected or {}).items():
        logs = _correct(logs, projects[project], username, kind, iid, on, minutes)
    return sorted(logs, key=lambda log: (log["spentAt"], log["id"]))


def _on(log: dict[str, Any], username: str, project: int, kind: str, iid: int, on: date) -> bool:
    item = log["issue" if kind == "issue" else "mergeRequest"]
    return (
        log["user"]["username"] == username
        and log["_project"] == project
        and item is not None
        and item["iid"] == str(iid)
        and log["spentAt"].startswith(on.isoformat())
    )


def _labels(titles: list[str]) -> dict[str, Any]:
    return {"nodes": [{"title": title} for title in titles]}


def _work(iid: int, labels: list[str]) -> dict[str, Any]:
    return {"iid": str(iid), "labels": _labels(labels), "milestone": None}


def _correct(
    logs: list[dict[str, Any]],
    p: "GitLabProjectData",
    username: str,
    kind: str,
    iid: int,
    on: date,
    minutes: int,
) -> list[dict[str, Any]]:
    """The logs with the person's time on the item that day set to ``minutes``: the first such log
    keeps its ID and takes the time; the others go."""
    mine = [log for log in logs if _on(log, username, p.gitlab_id, kind, iid, on)]
    kept = [log for log in logs if log not in mine]
    if minutes == 0:
        return kept
    if mine:
        return [*kept, {**mine[0], "timeSpent": minutes * 60}]
    pick = random.Random(f"{username}:{on.isoformat()}:{iid}")  # noqa: S311 (fictional data)
    log = _timelog(p, username, on, minutes, pick, ADDED + 5000 + len(logs))
    item = _work(iid, [])
    log["issue"], log["mergeRequest"] = (item, None) if kind == "issue" else (None, item)
    return [*kept, log]


def _timelog(
    p: "GitLabProjectData",
    username: str,
    day: date,
    minutes: int,
    pick: random.Random,
    number: int,
) -> dict[str, Any]:
    issue = None
    merge_request = None
    if p.issues and (not p.changes or pick.random() < 0.5):
        chosen = pick.choice(p.issues)
        issue = _work(chosen["iid"], chosen["labels"])
    elif p.changes:
        change = pick.choice(p.changes)
        merge_request = _work(change.iid, list(change.labels))
    else:
        issue = _work(1, [])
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
        # What people changed in GitLab when Baluarte asked.
        self.filled: set[tuple[str, date]] = set()
        self.corrected: Corrected = {}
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
            "labels": list(c.labels),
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
                return _json([self.issue(p, i) for i in p.issues if i["iid"] in change.closes])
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
            self._logs = time_logs(self.projects, self.now, self.filled, self.corrected)
        return self._logs

    def _epic(self, reference: str) -> dict[str, Any]:
        path, iid = reference.split("&")
        return {
            "iid": iid,
            "title": EPICS[reference][0],
            "webUrl": f"{GITLAB_URL}/groups/{path}/-/epics/{iid}",
            "reference": reference,
            "workItemType": {"name": "Epic"},
        }

    def work_items(self, path: str, iids: Collection[int]) -> list[dict[str, Any]]:
        """Issue context: each issue's type, labels and the epic above it."""
        p = next((p for p in self.projects.values() if p.path == path), None)
        found = []
        for data in p.issues if p else []:
            if data["iid"] not in iids:
                continue
            epic = self._epic(data["epic"]) if data["epic"] else None
            found.append(
                {
                    "iid": str(data["iid"]),
                    "title": data["title"],
                    "webUrl": f"{GITLAB_URL}/{path}/-/issues/{data['iid']}",
                    "workItemType": {"name": data["type"].title()},
                    "widgets": [
                        {
                            "type": "HIERARCHY",
                            "parent": epic,
                            "ancestors": {"nodes": [epic] if epic else []},
                        },
                        {"type": "MILESTONE", "milestone": None},
                        {"type": "TIME_TRACKING", "timeEstimate": 0},
                        {"type": "LABELS", "labels": _labels(data["labels"])},
                        {"type": "ITERATION", "iteration": None},
                    ],
                }
            )
        return found

    def epics(self, path: str, iids: Collection[int]) -> list[dict[str, Any]]:
        """The group's epics asked for, with their labels."""
        found = []
        for reference, (_, labels) in EPICS.items():
            epic = self._epic(reference)
            if reference.startswith(f"{path}&") and int(epic["iid"]) in iids:
                found.append({**epic, "widgets": [{"type": "LABELS", "labels": _labels(labels)}]})
        return found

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
        iids = {int(i) for i in variables.get("iids") or []}
        if "project(fullPath" in query and "workItems" in query:
            nodes = self.work_items(str(variables.get("path")), iids)
            return _json({"data": {"project": {"workItems": {**empty, "nodes": nodes}}}})
        if "group(fullPath" in query and ("workItems(" in query or "epics(" in query):
            name = "workItems" if "workItems(" in query else "epics"
            nodes = self.epics(str(variables.get("path")), iids)
            return _json({"data": {"group": {name: {**empty, "nodes": nodes}}}})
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
        if rest == "/collaborators":
            levels = {"sam.patel": "admin", "li.wei": "maintain"}
            return _json(
                [
                    {
                        **self._github_user(name),
                        "permissions": {levels.get(name, "push"): True},
                    }
                    for name in ("sam.patel", "dana.kim", "priya.nair", "li.wei")
                ]
            )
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


# Bitbucket Cloud

BITBUCKET_URL = f"https://bitbucket.org/{BITBUCKET_WORKSPACE}"
BITBUCKET_MEMBERS = ("sam.patel", "dana.kim", "priya.nair", "li.wei", "omar.haddad")
BITBUCKET_NOT_FOUND = {"type": "error", "error": {"message": "Not found"}}


def _uuid(seed: str) -> str:
    """A stable, fictional Bitbucket UUID in braces."""
    digest = hashlib.sha256(seed.encode()).hexdigest()
    return f"{{{digest[:8]}-{digest[8:12]}-4{digest[13:16]}-8{digest[17:20]}-{digest[20:32]}}}"


def _page(values: list[Any]) -> dict[str, Any]:
    return {"page": 1, "pagelen": max(len(values), 1), "size": len(values), "values": values}


@dataclass
class BitbucketRepo:
    slug: str
    private: bool = True
    # Branch restrictions on main: push and merge limits, approvals to merge.
    restricted: bool = True
    approvals: int | None = 1
    pipelines: bool = True
    admins: tuple[str, ...] = ("sam.patel",)
    pulls: list[Change] = field(default_factory=list)
    # Commits pushed straight to main: (title, author, days ago).
    pushes: list[tuple[str, str, float]] = field(default_factory=list)

    def merged(self) -> list[Change]:
        """Pull requests, newest merge first."""
        return sorted(self.pulls, key=lambda c: c.merged_days_ago)


def bitbucket_repos() -> list[BitbucketRepo]:
    return [
        BitbucketRepo(
            "payments-gateway",
            approvals=2,
            pulls=[
                Change(41, "Card tokenisation", "dana.kim", ("priya.nair", "sam.patel"), 12),
                Change(42, "Refund webhooks", "priya.nair", ("dana.kim",), 4),
            ],
        ),
        BitbucketRepo(
            "ops-scripts",
            restricted=False,
            approvals=None,
            pipelines=False,
            admins=("sam.patel", "li.wei", "omar.haddad"),
            pulls=[Change(7, "Rotate backup keys", "li.wei", ("li.wei",), 9)],
            pushes=[("Hotfix cron schedule", "omar.haddad", 2)],
        ),
        BitbucketRepo("brand-site", private=False, restricted=False, approvals=None),
    ]


class FictionalBitbucket:
    """Tidewater Ledger's Bitbucket Cloud workspace on the Free plan, read only."""

    def __init__(self, now: datetime) -> None:
        self.now = now
        self.repos = {r.slug: r for r in bitbucket_repos()}
        self.unanswered: list[str] = []

    def at(self, days_ago: float) -> str:
        return _iso(self.now - timedelta(days=days_ago))

    @property
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)

    def user(self, username: str) -> dict[str, Any]:
        return {
            "type": "user",
            "uuid": _uuid(f"user:{username}"),
            "account_id": f"sandbox-{username}",
            "nickname": username,
            "display_name": USERS[username],
        }

    def repo(self, r: BitbucketRepo) -> dict[str, Any]:
        return {
            "type": "repository",
            "uuid": _uuid(f"repo:{r.slug}"),
            "slug": r.slug,
            "name": r.slug,
            "full_name": f"{BITBUCKET_WORKSPACE}/{r.slug}",
            "is_private": r.private,
            "mainbranch": {"type": "branch", "name": "main"},
            "project": {"type": "project", "key": "TL", "uuid": _uuid("project:TL")},
            "links": {"html": {"href": f"{BITBUCKET_URL}/{r.slug}"}},
        }

    def restrictions(self, r: BitbucketRepo) -> list[dict[str, Any]]:
        if not r.restricted:
            return []
        kinds: list[tuple[str, int | None]] = [("push", None), ("force", None), ("delete", None)]
        if r.approvals:
            kinds.append(("require_approvals_to_merge", r.approvals))
        return [
            {
                "type": "branchrestriction",
                "id": index + 1,
                "kind": kind,
                "branch_match_kind": "glob",
                "pattern": "main",
                "value": value,
                "users": [],
                "groups": [],
            }
            for index, (kind, value) in enumerate(kinds)
        ]

    @staticmethod
    def merge_sha(r: BitbucketRepo, c: Change) -> str:
        return _sha(f"bitbucket:{r.slug}#{c.iid}:merge")

    @staticmethod
    def head_sha(r: BitbucketRepo, c: Change) -> str:
        return _sha(f"bitbucket:{r.slug}#{c.iid}:head")

    @staticmethod
    def environment_uuid(r: BitbucketRepo) -> str:
        return _uuid(f"environment:{r.slug}:production")

    def commit(self, sha: str, days: float, message: str, author: str, parents: list[str]) -> Json:
        return {
            "type": "commit",
            "hash": sha,
            "date": self.at(days),
            "message": message,
            "author": {"raw": USERS[author], "user": self.user(author)},
            "parents": [{"hash": parent} for parent in parents],
        }

    def commits(self, r: BitbucketRepo) -> list[dict[str, Any]]:
        """Main's commits, newest first: merges and direct pushes, on a root commit."""
        entries = [
            (c.merged_days_ago, self.merge_sha(r, c), f"Merged in pull request #{c.iid}", c.author)
            for c in r.pulls
        ]
        entries += [
            (days, _sha(f"bitbucket:{r.slug}:push:{title}"), title, author)
            for title, author, days in r.pushes
        ]
        parent = _sha(f"bitbucket:{r.slug}:root")
        found = [self.commit(parent, 400, "Initial commit", "sam.patel", [])]
        for days, sha, message, author in sorted(entries, reverse=True):
            found.append(self.commit(sha, days, message, author, [parent]))
            parent = sha
        return found[::-1]

    def pull(self, r: BitbucketRepo, c: Change) -> dict[str, Any]:
        return {
            "type": "pullrequest",
            "id": c.iid,
            "title": c.title,
            "state": "MERGED",
            "author": self.user(c.author),
            "closed_by": self.user(c.approvers[0] if c.approvers else c.author),
            "created_on": self.at(c.merged_days_ago + 1),
            "updated_on": self.at(c.merged_days_ago),
            "destination": {"branch": {"name": "main"}},
            "source": {"commit": {"hash": self.head_sha(r, c)[:12]}},
            "merge_commit": {"hash": self.merge_sha(r, c)[:12]},
            "participants": [
                {
                    "type": "participant",
                    "role": "REVIEWER",
                    "approved": True,
                    "state": "approved",
                    "participated_on": self.at(c.merged_days_ago + 0.3),
                    "user": self.user(name),
                }
                for name in c.approvers
            ],
            "links": {"html": {"href": f"{BITBUCKET_URL}/{r.slug}/pull-requests/{c.iid}"}},
        }

    def activity(self, c: Change) -> list[dict[str, Any]]:
        approvals = [
            {"approval": {"date": self.at(c.merged_days_ago + 0.3), "user": self.user(name)}}
            for name in c.approvers
        ]
        merge = {
            "update": {
                "state": "MERGED",
                "date": self.at(c.merged_days_ago),
                "changes": {"status": {"old": "open", "new": "fulfilled"}},
            }
        }
        return [*approvals, merge]

    def pipelines(self, r: BitbucketRepo) -> list[dict[str, Any]]:
        """Oldest first."""
        if not r.pipelines:
            return []
        return [
            {
                "type": "pipeline",
                "uuid": _uuid(f"pipeline:{r.slug}:{c.iid}"),
                "build_number": 100 + c.iid,
                "created_on": self.at(c.merged_days_ago - 0.05),
                "completed_on": self.at(c.merged_days_ago - 0.1),
                "state": {"name": "COMPLETED", "result": {"name": "SUCCESSFUL"}},
                "trigger": {"name": "PUSH"},
                # Run on the pull request's source commit, as a branch pipeline would.
                "target": {"ref_name": "main", "commit": {"hash": self.head_sha(r, c)}},
            }
            for c in reversed(r.merged())
        ]

    def environments(self, r: BitbucketRepo) -> list[dict[str, Any]]:
        if not r.pipelines:
            return []
        return [{"uuid": self.environment_uuid(r), "name": "Production"}]

    def deployments(self, r: BitbucketRepo) -> list[dict[str, Any]]:
        if not r.pipelines:
            return []
        return [
            {
                "type": "deployment",
                "uuid": _uuid(f"deployment:{r.slug}:{c.iid}"),
                "environment": {"uuid": self.environment_uuid(r)},
                "release": {
                    "commit": {"hash": self.merge_sha(r, c)},
                    "created_on": self.at(c.merged_days_ago - 0.1),
                },
                "state": {
                    "name": "COMPLETED",
                    "status": {"name": "SUCCESSFUL"},
                    "completed_on": self.at(c.merged_days_ago - 0.2),
                    "deployer": self.user("deploy-bot"),
                },
            }
            for c in r.merged()
        ]

    def handle(self, request: httpx.Request) -> httpx.Response:
        if request.method != "GET":
            return _json(BITBUCKET_NOT_FOUND, 404)
        path = request.url.path.removeprefix("/2.0")
        body = self.route(path)
        if body is None:
            self.unanswered.append(path)
            return _json(BITBUCKET_NOT_FOUND, 404)
        return _json(body)

    def route(self, path: str) -> Json | None:
        ws = BITBUCKET_WORKSPACE
        project = {"type": "project", "key": "TL", "name": "Tidewater", "uuid": _uuid("project:TL")}
        if path == "/user":
            # Bitbucket does not report two-step verification to other members.
            return {**self.user("sam.patel"), "has_2fa_enabled": None}
        if path == f"/workspaces/{ws}":
            return {
                "type": "workspace",
                "uuid": _uuid("workspace"),
                "slug": ws,
                "name": "Tidewater Ledger (sandbox)",
                "is_private": True,
                "forking_mode": "internal_only",
                "enforced_signed_commits": False,
            }
        if path == f"/workspaces/{ws}/projects":
            return _page([project])
        if path == f"/workspaces/{ws}/projects/TL":
            return project
        if path == f"/workspaces/{ws}/members":
            return _page(
                [{"type": "workspace_membership", "user": self.user(n)} for n in BITBUCKET_MEMBERS]
            )
        if path == f"/workspaces/{ws}/permissions/repositories":
            return _page(
                [
                    {
                        "type": "repository_permission",
                        "permission": "admin" if name in r.admins else "write",
                        "repository": self.repo(r),
                        "user": self.user(name),
                    }
                    for r in self.repos.values()
                    for name in BITBUCKET_MEMBERS
                ]
            )
        if path == f"/repositories/{ws}":
            return _page([self.repo(r) for r in self.repos.values()])
        found = re.fullmatch(rf"/repositories/{ws}/([\w.-]+)(/.*)?", path)
        r = self.repos.get(found[1]) if found else None
        if found is None or r is None:
            return None
        return self.repo_route(r, found[2] or "")

    def repo_route(self, r: BitbucketRepo, rest: str) -> Json | None:
        if rest == "":
            return self.repo(r)
        if rest == "/branch-restrictions":
            return _page(self.restrictions(r))
        if rest == "/effective-branching-model":
            return {
                "type": "project_branching_model",
                "development": {"name": "main", "use_mainbranch": True},
                "branch_types": [],
            }
        if rest == "/commits/main":
            return _page(self.commits(r))
        if rest == "/pipelines":
            return _page(self.pipelines(r))
        if rest == "/environments":
            return _page(self.environments(r))
        if rest == "/deployments":
            return _page(self.deployments(r))
        if rest == "/pullrequests":
            return _page([self.pull(r, c) for c in r.merged()])
        found = re.fullmatch(r"/pullrequests/(\d+)(/activity|/commits)?", rest)
        if found is None:
            return None
        change = next((c for c in r.pulls if c.iid == int(found[1])), None)
        if change is None:
            return None
        if found[2] == "/activity":
            return _page(self.activity(change))
        if found[2] == "/commits":
            return _page([{"type": "commit", "hash": self.merge_sha(r, change)}])
        return self.pull(r, change)
