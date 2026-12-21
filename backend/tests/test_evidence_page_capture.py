"""Page capture (roadmap M27.5): one frame of a browser tab a person shared, stored as a draft
file item's file with the address they confirmed."""

import hashlib
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session
from test_evidence_items import CC81, ITEMS, PDF, add, analyst, auditor, upload

from baluarte.db.models import AuditEvent

pytestmark = pytest.mark.db

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
PAGE = "https://gitlab.example.com/groups/ops/-/settings/repository"


def capture(api: TestClient, item_id: int, content: bytes = PNG, **params: str) -> Any:
    return api.put(
        f"{ITEMS}/{item_id}/capture",
        params={"page_url": PAGE, "page_title": "Repository settings · ops", **params},
        content=content,
        headers={"Content-Type": "application/octet-stream"},
    )


def test_a_page_capture_is_stored_with_its_confirmed_address(migrated_engine: Engine) -> None:
    api = analyst(migrated_engine)
    item = add(api, title="Push rules of ops", controls=[CC81])

    response = capture(api, item["id"])

    assert response.status_code == 200, response.text
    found = response.json()
    assert found["content_type"] == "image/png"
    assert found["filename"].startswith("page-capture-")
    assert found["sha256"] == hashlib.sha256(PNG).hexdigest()
    assert {k: found["capture"][k] for k in ("method", "subject", "page_url", "sources")} == {
        "method": "page",
        "subject": "Repository settings · ops",
        "page_url": PAGE,
        "sources": [],
    }
    with Session(migrated_engine) as db:
        event = db.scalars(
            select(AuditEvent).where(AuditEvent.action == "evidence_item.page_captured")
        ).one()
        assert event.details["page_url"] == PAGE

    # Neither the capture nor its file can be replaced.
    assert capture(api, item["id"]).status_code == 409
    assert upload(api, item["id"]).status_code == 409

    # It stands alone: submitted and accepted like any other item.
    assert api.post(f"{ITEMS}/{item['id']}/submit").status_code == 200
    accepted = auditor(migrated_engine).post(f"{ITEMS}/{item['id']}/accept", json={})
    assert accepted.status_code == 200
    assert accepted.json()["capture"]["method"] == "page"


def test_a_capture_needs_a_png_and_a_web_address(migrated_engine: Engine) -> None:
    api = analyst(migrated_engine)
    item = add(api)

    not_png = capture(api, item["id"], content=PDF)
    assert (not_png.status_code, not_png.json()["detail"]["code"]) == (422, "file_type")
    not_web = capture(api, item["id"], page_url="javascript:alert(1)")
    assert (not_web.status_code, not_web.json()["detail"]["code"]) == (422, "page_url")
    untitled = capture(api, item["id"], page_title="")
    assert untitled.json()["capture"]["subject"] == "gitlab.example.com"


def test_only_whoever_added_a_draft_captures_for_it(migrated_engine: Engine) -> None:
    item = add(analyst(migrated_engine))

    assert capture(analyst(migrated_engine, 3), item["id"]).status_code == 403
