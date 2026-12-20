from datetime import UTC, datetime

import httpx
import pytest

from baluarte.integrations.gitlab.label_writer import LabelWriter
from baluarte.integrations.gitlab.settings import GitLabSettings
from baluarte.sandbox import SandboxRefused
from baluarte.sandbox.providers import GITLAB_URL, FictionalGitLab, gitlab_projects


def settings() -> GitLabSettings:
    return GitLabSettings(url=GITLAB_URL, token="read")


@pytest.fixture
def sandbox_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BALUARTE_SANDBOX", "true")


def test_the_fictional_gitlab_answers_an_issue_and_nothing_else(sandbox_on: None) -> None:
    gitlab = FictionalGitLab(datetime(2026, 12, 19, tzinfo=UTC))
    project = gitlab_projects()[0]
    with LabelWriter(settings(), "fictional", transport=gitlab.transport) as writer:
        opened = writer.create_issue(project.gitlab_id, "Protect the default branch", "Body")
        again = writer.create_issue(project.gitlab_id, "Protect the default branch", "Body")
        label = writer.create_group_label(1, "x", "#000000", None)

    assert opened.status == 201
    assert opened.body["web_url"].startswith(f"{GITLAB_URL}/{project.path}/-/issues/")
    assert again.body["iid"] == opened.body["iid"]
    assert label.status == 405


def test_the_sandbox_refuses_gitlab_writes_over_the_network(sandbox_on: None) -> None:
    with pytest.raises(SandboxRefused):
        LabelWriter(settings(), "token", transport=httpx.HTTPTransport())
