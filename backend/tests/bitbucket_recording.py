"""Recordings of a real Bitbucket Cloud workspace (roadmap M31.1).

``record`` makes every read the Bitbucket adapter will make, only ``GET`` requests, and keeps each
exchange as Bitbucket sent it. ``redact`` replaces what identifies people or one workspace: the
workspace, its repositories' prefix, people's names, nicknames, account IDs and e-mail addresses,
every UUID, and avatar links. ``RecordedBitbucket`` answers from the saved recordings, so the
tests that use them stay offline.
"""

import json
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit

import httpx

RECORDINGS = Path(__file__).parent / "recordings" / "bitbucket"
WORKSPACE = "testworkspace"
"""The test workspace's slug in every recording."""
REPOSITORY_PREFIX = "bb-"
"""What the test repositories' shared prefix becomes."""

API = "https://api.bitbucket.org/2.0"
KEPT_HEADERS = ("content-type",)
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
UUID = re.compile(r"\{[0-9a-fA-F-]{36}\}")
RAW_AUTHOR = re.compile(r"^(?P<name>[^<\n]+?)\s*<[^>\n]*>$")
AVATAR = "https://avatar.example.invalid/"
PAGE = 100
PULL_REQUEST_PAGE = 50
"""Pull request listings and activity refuse a larger ``pagelen``: ``400 Invalid pagelen``."""
PULL_REQUEST_STATES = {"state": ["MERGED", "OPEN", "DECLINED"]}
# How change collection lists merged pull requests: newest first.
MERGED_PULL_REQUESTS = {"state": "MERGED", "sort": "-updated_on"}


def request_key(method: str, url: str) -> str:
    """``GET /2.0/path?sorted=query``: how a request is found in the recordings."""
    parts = urlsplit(url)
    query = urlencode(sorted(parse_qsl(parts.query, keep_blank_values=True)))
    return f"{method} {parts.path}" + (f"?{query}" if query else "")


@dataclass
class Exchange:
    request: str
    status: int
    headers: dict[str, str]
    body: Any


@dataclass
class Recorder:
    """Sends GET requests with the account's email and API token; keeps every exchange."""

    client: httpx.Client
    exchanges: list[Exchange] = field(default_factory=list)

    def get(self, path: str, params: dict[str, Any] | None = None) -> httpx.Response:
        response = self.client.get(
            path if path.startswith("http") else f"{API}/{path}", params=params
        )
        if response.request.method != "GET":  # pragma: no cover - the recorder only reads
            raise RuntimeError("the recorder only sends GET requests")
        try:
            body = response.json()
        except ValueError:
            body = response.text or None
        headers = {k: v for k, v in response.headers.items() if k.lower() in KEPT_HEADERS}
        self.exchanges.append(
            Exchange(
                request_key("GET", str(response.request.url)), response.status_code, headers, body
            )
        )
        return response

    def pages(
        self, path: str, params: dict[str, Any] | None = None, size: int = PAGE
    ) -> Iterator[dict[str, Any]]:
        """Every item of a paged listing, following ``next``."""
        response = self.get(path, {"pagelen": size, **(params or {})})
        while response.status_code == 200:
            body = response.json()
            yield from body.get("values", [])
            if not body.get("next"):
                return
            response = self.get(body["next"])


def record(client: httpx.Client, workspace: str) -> list[Exchange]:
    """Every read the adapter makes of ``workspace``, in a fixed order."""
    rec = Recorder(client)
    rec.get("user")
    rec.get(f"workspaces/{workspace}")
    list(rec.pages(f"workspaces/{workspace}/projects"))
    list(rec.pages(f"workspaces/{workspace}/members"))
    list(rec.pages(f"workspaces/{workspace}/permissions/repositories"))
    list(rec.pages(f"workspaces/{workspace}/hooks"))
    for repo in list(rec.pages(f"repositories/{workspace}")):
        base = f"repositories/{workspace}/{repo['slug']}"
        rec.get(base)
        branch = (repo.get("mainbranch") or {}).get("name") or "main"
        list(rec.pages(f"{base}/branch-restrictions"))
        rec.get(f"{base}/effective-branching-model")
        rec.get(f"{base}/refs/branches/{branch}")
        list(rec.pages(f"{base}/permissions-config/users"))
        list(rec.pages(f"{base}/commits/{branch}"))
        list(rec.pages(f"{base}/hooks"))
        for pr in list(rec.pages(f"{base}/pullrequests", PULL_REQUEST_STATES, PULL_REQUEST_PAGE)):
            rec.get(f"{base}/pullrequests/{pr['id']}")
            list(rec.pages(f"{base}/pullrequests/{pr['id']}/activity", size=PULL_REQUEST_PAGE))
            list(rec.pages(f"{base}/pullrequests/{pr['id']}/statuses", size=PULL_REQUEST_PAGE))
        for pr in list(rec.pages(f"{base}/pullrequests", MERGED_PULL_REQUESTS, PULL_REQUEST_PAGE)):
            list(rec.pages(f"{base}/pullrequests/{pr['id']}/commits", size=PULL_REQUEST_PAGE))
        rec.get(f"{base}/pipelines_config")  # 404 until Pipelines is first turned on
        for run in list(rec.pages(f"{base}/pipelines", {"sort": "-created_on"})):
            list(rec.pages(f"{base}/pipelines/{run['uuid']}/steps"))
        list(rec.pages(f"{base}/environments"))
        list(rec.pages(f"{base}/deployments"))
    return rec.exchanges


@dataclass
class _Names:
    """Stable stand-ins, numbered in order of first appearance."""

    workspace: str
    prefix: str
    people: dict[str, str] = field(default_factory=dict)
    nicknames: dict[str, str] = field(default_factory=dict)
    accounts: dict[str, str] = field(default_factory=dict)
    emails: dict[str, str] = field(default_factory=dict)
    uuids: dict[str, str] = field(default_factory=dict)

    def person(self, value: str) -> str:
        return self.people.setdefault(value, f"Member {len(self.people) + 1}")

    def nickname(self, value: str) -> str:
        return self.nicknames.setdefault(value, f"member-{len(self.nicknames) + 1}")

    def account(self, value: str) -> str:
        return self.accounts.setdefault(value, f"account-{len(self.accounts) + 1}")

    def email(self, value: str) -> str:
        return self.emails.setdefault(value, f"member-{len(self.emails) + 1}@example.invalid")

    def uuid(self, value: str) -> str:
        stand_in = f"{{00000000-0000-4000-8000-{len(self.uuids) + 1:012d}}}"
        return self.uuids.setdefault(value.lower(), stand_in)


def _gather(value: Any, names: _Names) -> None:
    """Learn every name first, so a URL that mentions one is rewritten like the field."""
    if isinstance(value, dict):
        if value.get("type") == "user":
            if isinstance(value.get("display_name"), str):
                names.person(value["display_name"])
            for key in ("nickname", "username"):
                if isinstance(value.get(key), str):
                    names.nickname(value[key])
            if isinstance(value.get("account_id"), str):
                names.account(value["account_id"])
        raw = value.get("raw")
        if value.get("type") == "author" and isinstance(raw, str):
            if found := RAW_AUTHOR.match(raw):
                names.person(found.group("name").strip())
        for item in value.values():
            _gather(item, names)
    elif isinstance(value, list):
        for item in value:
            _gather(item, names)
    elif isinstance(value, str):
        for found in EMAIL.findall(value):
            names.email(found)
        for found in UUID.findall(value):
            names.uuid(found)


def _text(value: str, names: _Names) -> str:
    value = EMAIL.sub(lambda m: names.email(m.group(0)), value)
    value = UUID.sub(lambda m: names.uuid(m.group(0)), value)
    # Bitbucket also writes UUIDs URL-encoded in links: %7B…%7D.
    for real, stand_in in names.uuids.items():
        inner, replaced = real[1:-1], stand_in[1:-1]
        value = re.sub(re.escape(inner), replaced, value, flags=re.IGNORECASE)
    value = re.sub(rf"(?<![\w-]){re.escape(names.workspace)}(?![\w-])", WORKSPACE, value)
    value = re.sub(rf"(?<![\w-]){re.escape(names.prefix)}", REPOSITORY_PREFIX, value)
    # Display names first: a nickname is often part of one.
    for real, stand_in in sorted(names.people.items(), key=lambda kv: -len(kv[0])):
        value = value.replace(real, stand_in)
    for table in (names.accounts, names.nicknames):
        for real, stand_in in sorted(table.items(), key=lambda kv: -len(kv[0])):
            value = re.sub(rf"(?<![\w-]){re.escape(real)}(?![\w-])", stand_in, value)
    return value


def _apply(value: Any, names: _Names, key: str = "") -> Any:
    if isinstance(value, dict):
        if key == "avatar" and "href" in value:
            return {**value, "href": AVATAR}
        return {k: _apply(v, names, k) for k, v in value.items()}
    if isinstance(value, list):
        return [_apply(item, names, key) for item in value]
    if isinstance(value, str):
        return _text(value, names)
    return value


def redact(exchanges: Iterable[Exchange], workspace: str, prefix: str) -> list[dict[str, Any]]:
    """The exchanges with the workspace, people and UUIDs replaced, ready to save."""
    names = _Names(workspace, prefix)
    kept = list(exchanges)
    for exchange in kept:
        _gather(exchange.body, names)
    return [
        {
            "request": _text(exchange.request, names),
            "status": exchange.status,
            "headers": {k: _text(v, names) for k, v in exchange.headers.items()},
            "body": _apply(exchange.body, names),
        }
        for exchange in kept
    ]


def save(recordings: list[dict[str, Any]], name: str) -> Path:
    RECORDINGS.mkdir(parents=True, exist_ok=True)
    path = RECORDINGS / f"{name}.json"
    path.write_text(json.dumps(recordings, indent=1, sort_keys=True) + "\n")
    return path


def load(name: str) -> list[dict[str, Any]]:
    return list(json.loads((RECORDINGS / f"{name}.json").read_text()))


class RecordedBitbucket:
    """Bitbucket as recorded: the last answer to each request; anything else is a listed 404."""

    def __init__(self, *names: str) -> None:
        self.answers: dict[str, dict[str, Any]] = {}
        for name in names:
            for recording in load(name):
                self.answers[recording["request"]] = recording
        self.requests: list[httpx.Request] = []
        self.unanswered: list[str] = []
        self.transport = httpx.MockTransport(self.handle)

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        key = request_key(request.method, str(request.url))
        found = self.answers.get(key)
        if found is None:
            self.unanswered.append(key)
            return httpx.Response(404, json={"type": "error", "error": {"message": "Not found"}})
        return httpx.Response(found["status"], headers=found["headers"], json=found["body"])

    def body(self, path: str, **params: Any) -> Any:
        """The recorded body of ``GET /2.0/<path>``, with the test workspace's names."""
        key = request_key("GET", f"{API}/{path}?{urlencode(params, doseq=True)}")
        return self.answers[key]["body"]
