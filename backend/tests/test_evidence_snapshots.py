"""Evidence snapshots (roadmap M27.5): a project's settings as last read, saved as a PDF on a
draft file evidence item and marked as a snapshot."""

import hashlib
from collections.abc import Iterator
from pathlib import Path

import pytest
from gitlab_fake import TOKEN, URL, FakeGitLab, paged, project
from gitlab_fake import settings as fake_settings
from sqlalchemy import Engine, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session
from test_evidence_items import CC81, ITEMS, analyst, auditor, client, upload

from baluarte.auth.roles import Role
from baluarte.db.models import EvidenceCapture, EvidenceItem, Observation
from baluarte.evidence.snapshots import SETTINGS_SOURCES
from baluarte.integrations.gitlab.client import GitLabClient
from baluarte.integrations.gitlab.projects import PROJECT_SOURCES, discover_projects
from baluarte.integrations.gitlab.runs import finish_run, start_run

pytestmark = pytest.mark.db

SNAPSHOTS = f"{ITEMS}/snapshots"


@pytest.fixture
def discovered(
    migrated_engine: Engine, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> Iterator[Engine]:
    token = tmp_path / "gitlab-token"
    token.write_text(TOKEN)
    monkeypatch.setenv("BALUARTE_GITLAB_URL", URL)
    monkeypatch.setenv("BALUARTE_GITLAB_TOKEN_FILE", str(token))
    monkeypatch.delenv("BALUARTE_GITLAB_TOKEN", raising=False)
    fake = FakeGitLab()
    fake.set("/projects", paged("/projects", [[project(12, "ops/tool", 2, visibility="public")]]))
    run_id = start_run(migrated_engine, URL, "projects", None)
    discover_projects(GitLabClient(fake_settings(), transport=fake.transport), migrated_engine, URL)
    finish_run(migrated_engine, run_id, "succeeded", seen=1)
    yield migrated_engine


def test_a_snapshot_is_a_draft_pdf_of_the_settings_as_read(discovered: Engine) -> None:
    api = analyst(discovered)

    response = api.post(
        SNAPSHOTS, json={"gitlab_id": 12, "title": "Visibility of ops/tool", "controls": [CC81]}
    )

    assert response.status_code == 201, response.text
    item = response.json()
    assert (item["kind"], item["state"], item["content_type"]) == (
        "file",
        "draft",
        "application/pdf",
    )
    assert item["filename"].startswith("snapshot-ops-tool-")
    assert item["controls"][0]["control_id"] == "CC8.1"
    capture = item["capture"]
    assert (capture["method"], capture["subject"], capture["page_url"]) == (
        "snapshot",
        "ops/tool",
        None,
    )
    # The project itself, from discovery's listing, is always among them.
    assert PROJECT_SOURCES[0] in {s["source"] for s in capture["sources"]}
    with Session(discovered) as db:
        for source in capture["sources"]:
            assert source["source"] in SETTINGS_SOURCES
            observation = db.get(Observation, source["observation_id"])
            assert observation is not None
            assert observation.payload_digest == source["payload_digest"]
    pdf = api.get(f"{ITEMS}/{item['id']}/file")
    assert pdf.status_code == 200
    assert pdf.content.startswith(b"%PDF-")
    assert hashlib.sha256(pdf.content).hexdigest() == item["sha256"]

    # The snapshot's file can't be swapped for another.
    replaced = upload(api, item["id"])
    assert replaced.status_code == 409
    assert replaced.json()["detail"]["code"] == "captured"


def test_a_decided_snapshot_s_capture_never_changes(discovered: Engine) -> None:
    api = analyst(discovered)
    item = api.post(
        SNAPSHOTS, json={"gitlab_id": 12, "title": "Visibility", "controls": [CC81]}
    ).json()
    assert api.post(f"{ITEMS}/{item['id']}/submit").status_code == 200
    assert auditor(discovered).post(f"{ITEMS}/{item['id']}/accept", json={}).status_code == 200

    for statement in (
        "UPDATE evidence_capture SET subject = 'other' WHERE evidence_item_id = :id",
        "DELETE FROM evidence_capture WHERE evidence_item_id = :id",
    ):
        with pytest.raises(DBAPIError, match=r"cannot|only"):
            with discovered.begin() as connection:
                connection.execute(text(statement), {"id": item["id"]})


def test_deleting_a_draft_snapshot_removes_its_capture(discovered: Engine) -> None:
    api = analyst(discovered)
    item = api.post(SNAPSHOTS, json={"gitlab_id": 12, "title": "Visibility"}).json()

    assert api.delete(f"{ITEMS}/{item['id']}").status_code == 204

    with Session(discovered) as db:
        assert db.get(EvidenceItem, item["id"]) is None
        assert db.scalars(select(EvidenceCapture)).all() == []


def test_snapshots_need_a_known_project_and_evidence_manage(discovered: Engine) -> None:
    assert (
        analyst(discovered)
        .post(SNAPSHOTS, json={"gitlab_id": 99, "title": "Visibility"})
        .status_code
        == 404
    )
    manager = client(discovered, 4, Role.MANAGER)
    assert manager.post(SNAPSHOTS, json={"gitlab_id": 12, "title": "Visibility"}).status_code == 403
