"""Bitbucket Cloud as recorded from a real Free-plan workspace (roadmap M31.1).

Recording runs only when asked, with the account's e-mail address and an API token in files that
never enter the repository::

    BALUARTE_RECORD_BITBUCKET=<workspace>:<repository prefix> \\
    BALUARTE_BITBUCKET_EMAIL_FILE=../secrets/bitbucket_ro_email \\
    BALUARTE_BITBUCKET_TOKEN_FILE=../secrets/bitbucket_ro_token \\
    pytest tests/test_bitbucket_recorded.py -k record

Only the token file's first line is read. The other tests replay the saved recording offline.
"""

import os
import re
from pathlib import Path
from typing import Any

import httpx
import pytest
from bitbucket_recording import (
    API,
    EMAIL,
    REPOSITORY_PREFIX,
    UUID,
    WORKSPACE,
    RecordedBitbucket,
    load,
    record,
    redact,
    save,
)

NAME = "workspace"
RECORD = os.environ.get("BALUARTE_RECORD_BITBUCKET", "")


def _first_line(path: str) -> str:
    return Path(path).read_text().splitlines()[0].strip()


@pytest.mark.skipif(not RECORD, reason="records only when BALUARTE_RECORD_BITBUCKET is set")
def test_record_the_test_workspace() -> None:
    workspace, _, prefix = RECORD.partition(":")
    email = _first_line(os.environ["BALUARTE_BITBUCKET_EMAIL_FILE"])
    token = _first_line(os.environ["BALUARTE_BITBUCKET_TOKEN_FILE"])
    with httpx.Client(auth=(email, token), timeout=30) as client:
        exchanges = record(client, workspace)
    assert all(e.request.startswith("GET ") for e in exchanges)
    saved = redact(exchanges, workspace, prefix)
    text = repr(saved)
    assert workspace not in text
    assert prefix not in text
    assert email not in text
    assert token not in text
    save(saved, NAME)


@pytest.fixture(scope="module")
def recordings() -> list[dict[str, Any]]:
    return load(NAME)


def test_the_recording_names_no_one(recordings: list[dict[str, Any]]) -> None:
    text = repr(recordings)
    assert not [e for e in EMAIL.findall(text) if not e.endswith("@example.invalid")]
    assert all(u.startswith("{00000000-0000-4000-8000-") for u in UUID.findall(text))
    for recording in recordings:
        assert recording["request"].startswith("GET /2.0/")
        assert set(recording["headers"]) <= {"content-type"}


def test_every_read_was_answered(recordings: list[dict[str, Any]]) -> None:
    """Only ``pipelines_config`` may be missing: it is a 404 until Pipelines is first turned on."""
    failed = {r["request"]: r["status"] for r in recordings if r["status"] >= 400}
    assert all(k.endswith("/pipelines_config") and v == 404 for k, v in failed.items())


def test_the_replay_answers_as_recorded() -> None:
    bitbucket = RecordedBitbucket(NAME)
    with httpx.Client(transport=bitbucket.transport) as client:
        user = client.get(f"{API}/user").json()
        missing = client.get(f"{API}/repositories/{WORKSPACE}/not-recorded")
    assert user["type"] == "user"
    assert missing.status_code == 404
    assert bitbucket.unanswered == [f"GET /2.0/repositories/{WORKSPACE}/not-recorded"]


def _repositories(bitbucket: RecordedBitbucket) -> dict[str, dict[str, Any]]:
    listing = bitbucket.body(f"repositories/{WORKSPACE}", pagelen=100)
    return {r["slug"]: r for r in listing["values"]}


def _restrictions(bitbucket: RecordedBitbucket, slug: str) -> set[str]:
    body = bitbucket.body(f"repositories/{WORKSPACE}/{slug}/branch-restrictions", pagelen=100)
    return {r["kind"] for r in body["values"]}


def test_the_test_workspace_is_set_up_as_the_plan_says() -> None:
    """The cases ADR-0034's acceptance names, as Bitbucket reports them."""
    bitbucket = RecordedBitbucket(NAME)
    repos = _repositories(bitbucket)
    release, protected, self_merged, deploy = (
        f"{REPOSITORY_PREFIX}{name}" for name in ("release", "protected", "self", "deploy")
    )
    assert set(repos) == {release, protected, self_merged, deploy}
    assert repos[release]["is_private"] is False
    assert repos[protected]["is_private"] is True

    assert _restrictions(bitbucket, release) == set()
    assert _restrictions(bitbucket, protected) == {
        "push",
        "force",
        "delete",
        "require_approvals_to_merge",
        "require_passing_builds_to_merge",
    }

    commits = bitbucket.body(f"repositories/{WORKSPACE}/{release}/commits/main", pagelen=100)
    assert [len(c["parents"]) for c in commits["values"]][-1] == 0

    merged = bitbucket.body(
        f"repositories/{WORKSPACE}/{self_merged}/pullrequests",
        pagelen=50,
        state=["MERGED", "OPEN", "DECLINED"],
    )["values"]
    approved_by_author = []
    for pr in merged:
        detail = bitbucket.body(f"repositories/{WORKSPACE}/{self_merged}/pullrequests/{pr['id']}")
        author = detail["author"]["uuid"]
        approvers = {p["user"]["uuid"] for p in detail["participants"] if p["approved"]}
        approved_by_author.append(approvers == {author})
    assert sorted(approved_by_author) == [False, True]


def test_permissions_name_repository_admins() -> None:
    bitbucket = RecordedBitbucket(NAME)
    body = bitbucket.body(f"workspaces/{WORKSPACE}/permissions/repositories", pagelen=100)
    assert {p["permission"] for p in body["values"]} <= {"admin", "write", "read"}
    assert any(p["permission"] == "admin" for p in body["values"])


def test_the_redaction_keeps_links_joined_up(recordings: list[dict[str, Any]]) -> None:
    """A UUID in a URL is replaced the same way as the field that holds it."""
    text = repr(recordings)
    for found in set(re.findall(r"%7B([0-9a-f-]{36})%7D", text, flags=re.IGNORECASE)):
        assert found.startswith("00000000-0000-4000-8000-")
