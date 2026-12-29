"""Recordings of a real GitHub organization (roadmap M22.1).

``GhCliTransport`` sends each request Baluarte makes through ``gh api``, so the token stays with
the GitHub CLI and never enters Baluarte or a recording. ``redact`` replaces what identifies people
or one organization: logins, names, e-mail addresses, numeric IDs and node IDs. ``RecordedGitHub``
answers from the saved recordings, so the tests that use them stay offline.
"""

import json
import re
import subprocess
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit

import httpx

RECORDINGS = Path(__file__).parent / "recordings" / "github"
ORGANIZATION = "testorg"
"""The test organization's login in every recording."""

API = "https://api.github.com"
KEPT_HEADERS = ("content-type", "link", "x-ratelimit-resource", "x-accepted-github-permissions")
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
BOTS = re.compile(r"\[bot\]$")
VOLATILE_PARAMS = frozenset({"since"})


def request_key(method: str, url: str) -> str:
    """``GET /path?sorted=query``: how a request is found in the recordings."""
    parts = urlsplit(url)
    pairs = parse_qsl(parts.query, keep_blank_values=True)
    # ``since`` is worked out from the time of the read, so it never matches a later replay.
    query = urlencode(sorted((k, v) for k, v in pairs if k not in VOLATILE_PARAMS))
    return f"{method} {parts.path}" + (f"?{query}" if query else "")


@dataclass
class Exchange:
    request: str
    status: int
    headers: dict[str, str]
    body: Any


class GhCliTransport(httpx.MockTransport):
    """Answers each request with ``gh api``; keeps every exchange, as GitHub sent it."""

    def __init__(self) -> None:
        super().__init__(self.handle)
        self.exchanges: list[Exchange] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        target = request.url.raw_path.decode()
        command = [
            "gh", "api", "--include", "--method", request.method,
            "-H", f"Accept: {request.headers.get('accept', 'application/vnd.github+json')}",
            "-H", "X-GitHub-Api-Version: 2022-11-28",
            target.lstrip("/"),
        ]  # fmt: skip
        done = subprocess.run(command, capture_output=True, text=True, check=False)  # noqa: S603
        head, _, body_text = done.stdout.replace("\r\n", "\n").partition("\n\n")
        lines = head.splitlines()
        if not lines or not lines[0].startswith("HTTP/"):
            raise RuntimeError(f"gh api gave no response for {target}: {done.stderr.strip()}")
        status = int(lines[0].split()[1])
        headers = {}
        for line in lines[1:]:
            name, _, value = line.partition(":")
            if name.strip().lower() in KEPT_HEADERS:
                headers[name.strip().lower()] = value.strip()
        body = json.loads(body_text) if body_text.strip() else None
        self.exchanges.append(
            Exchange(request_key(request.method, str(request.url)), status, headers, body)
        )
        return httpx.Response(status, headers=headers, json=body)


@dataclass
class _Names:
    """Stable stand-ins, numbered in order of first appearance."""

    organization: str
    logins: dict[str, str] = field(default_factory=dict)
    names: dict[str, str] = field(default_factory=dict)
    emails: dict[str, str] = field(default_factory=dict)
    ids: dict[int, int] = field(default_factory=dict)
    nodes: dict[str, str] = field(default_factory=dict)

    def login(self, value: str) -> str:
        if value == self.organization or BOTS.search(value):
            return ORGANIZATION if value == self.organization else value
        return self.logins.setdefault(value, f"member-{len(self.logins) + 1}")

    def name(self, value: str) -> str:
        if value in {"GitHub", "GitHub Actions", "dependabot[bot]", "github-actions[bot]"}:
            return value
        return self.names.setdefault(value, f"Member {len(self.names) + 1}")

    def email(self, value: str) -> str:
        if value.endswith("@github.com") and value.startswith("noreply"):
            return value
        return self.emails.setdefault(value, f"member-{len(self.emails) + 1}@example.invalid")

    def number(self, value: int) -> int:
        return self.ids.setdefault(value, 1000 + len(self.ids) + 1)

    def node(self, value: str) -> str:
        return self.nodes.setdefault(value, f"N_{len(self.nodes) + 1:05d}")


def _is_id_key(key: str) -> bool:
    return key == "id" or key.endswith("_id")


def _gather(value: Any, names: _Names, key: str = "") -> None:
    """First pass: learn every login, name, e-mail address and ID, so a string that mentions one
    (a URL, a path) can be rewritten the same way as the field that holds it."""
    if isinstance(value, dict):
        if isinstance(value.get("login"), str) and value.get("type") != "Organization":
            names.login(value["login"])
        if "email" in value or "login" in value or ("date" in value and "name" in value):
            if isinstance(value.get("name"), str):
                names.name(value["name"])
        for k, v in value.items():
            _gather(v, names, k)
    elif isinstance(value, list):
        for item in value:
            _gather(item, names, key)
    elif isinstance(value, bool):
        return
    elif isinstance(value, int) and _is_id_key(key) and value >= 100:
        names.number(value)
    elif isinstance(value, str):
        if key == "node_id":
            names.node(value)
        for found in EMAIL.findall(value):
            names.email(found)


def _text(value: str, names: _Names) -> str:
    value = EMAIL.sub(lambda m: names.email(m.group(0)), value)
    for real, stand_in in names.nodes.items():
        value = value.replace(real, stand_in)
    value = re.sub(rf"(?<![\w-]){re.escape(names.organization)}(?![\w-])", ORGANIZATION, value)
    for real, stand_in in sorted(names.logins.items(), key=lambda kv: -len(kv[0])):
        value = re.sub(rf"(?<![\w-]){re.escape(real)}(?![\w-])", stand_in, value)
    for real, stand_in in names.names.items():
        value = value.replace(real, stand_in)
    return re.sub(
        r"(?<![\w.])(\d{3,})(?![\w.])",
        lambda m: str(names.ids.get(int(m.group(1)), m.group(1))),
        value,
    )


# Short-lived credentials GitHub puts in repository bodies; never kept.
_SECRET_KEYS = {"temp_clone_token"}


def _apply(value: Any, names: _Names, key: str = "") -> Any:
    if key in _SECRET_KEYS and isinstance(value, str):
        return "redacted"
    if isinstance(value, dict):
        return {k: _apply(v, names, k) for k, v in value.items()}
    if isinstance(value, list):
        return [_apply(item, names, key) for item in value]
    if isinstance(value, bool) or value is None:
        return value
    if isinstance(value, int):
        return names.ids.get(value, value) if _is_id_key(key) else value
    if isinstance(value, str):
        return _text(value, names)
    return value


def redact(exchanges: Iterable[Exchange], organization: str) -> list[dict[str, Any]]:
    """The exchanges with the organization, people and IDs replaced, ready to save."""
    names = _Names(organization)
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


class RecordedGitHub:
    """GitHub as recorded: the last answer to each request; anything unrecorded is a 404, and
    listed, so a test can insist that nothing it asked for was missing."""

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
            return httpx.Response(404, json={"message": "Not Found"})
        return httpx.Response(found["status"], headers=found["headers"], json=found["body"])
