"""Evidence management in exports (roadmap M15.6): the package v3 and register export v2 carry
framework versions, assessments, their citations and evidence items with their files, and
baluarte-verify-export checks them offline."""

import csv
import io
import json
import zipfile
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session
from test_assessments import ASSESSMENTS, NARRATIVE, own_control, own_start
from test_change_evidence import (  # noqa: F401
    Changes,
    gitlab_env,
    stamp,
    world,
)
from test_evidence_items import (
    ANA,
    BEA,
    CC81,
    CY,
    PDF,
    accepted,
    add,
    analyst,
    auditor,
    client,
    upload,
)
from test_own_controls import own_controls, person

from baluarte.auth.roles import Role
from baluarte.db.models import Observation
from baluarte.evidence import verify as verify_tool

pytestmark = pytest.mark.db

TODAY = datetime.now(UTC).date()
START = TODAY - timedelta(days=30)
REGISTER = "/api/v1/register/exports"


def rows(archive: zipfile.ZipFile, name: str) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(archive.read(name).decode(), newline="")))


def file_item(engine: Engine, **body: Any) -> dict[str, Any]:
    api = analyst(engine)
    item = add(api, valid_until=str(TODAY + timedelta(days=365)), **body)
    assert upload(api, item["id"]).status_code == 200
    assert api.post(f"/api/v1/evidence-items/{item['id']}/submit").status_code == 200
    response = auditor(engine).post(f"/api/v1/evidence-items/{item['id']}/accept", json={})
    assert response.status_code == 200, response.text
    return dict(response.json())


def assess(engine: Engine, citations: list[dict[str, Any]]) -> int:
    api = analyst(engine)
    response = api.post(
        ASSESSMENTS,
        json={
            "framework": "soc2",
            "control_id": "CC8.1",
            "period_start": str(START),
            "period_end": str(TODAY),
            "conclusion": "effective",
            "narrative": NARRATIVE,
        },
    )
    assert response.status_code == 201, response.text
    ident = response.json()["id"]
    for citation in citations:
        cited = api.post(f"{ASSESSMENTS}/{ident}/citations", json=citation)
        assert cited.status_code == 201, cited.text
    assert api.post(f"{ASSESSMENTS}/{ident}/submit").status_code == 200
    approved = auditor(engine).post(f"{ASSESSMENTS}/{ident}/approve", json={})
    assert approved.status_code == 200, approved.text
    return int(ident)


def package(engine: Engine, api: TestClient) -> zipfile.ZipFile:
    # The database clock, which stamps the evaluation run, can be ahead of this one.
    with engine.connect() as connection:
        now = connection.execute(select(func.now())).scalar_one()
    response = api.post(
        "/api/v1/evidence/packages",
        json={
            "from": stamp(now - timedelta(days=30)),
            "to": stamp(now),
            "framework": "soc2",
            "control_id": "CC8.1",
            "sample": {"size": 1},
        },
        headers={"X-CSRF-Token": "csrf"},
    )
    assert response.status_code == 200, response.text
    return zipfile.ZipFile(io.BytesIO(response.content))


def verified(archive: zipfile.ZipFile, tmp_path: Path) -> verify_tool.Report:
    path = tmp_path / "package.zip"
    with zipfile.ZipFile(path, "w") as copy:
        for name in archive.namelist():
            copy.writestr(name, archive.read(name))
    report, _ = verify_tool.verify(str(path))
    return report


def test_an_assessed_control_is_exported_and_verified_offline(
    world: Changes,  # noqa: F811
    tmp_path: Path,
) -> None:
    world.run()
    engine = world.engine
    minutes = file_item(engine)
    # An item that stopped being fresh before the period ended, on a control nothing else covers.
    stale = accepted(
        engine,
        kind="reference",
        url="https://wiki.example.test/access-review",
        valid_until=str(START + timedelta(days=5)),
        controls=[{"framework": "soc2", "control_id": "CC6.2"}],
    )
    with Session(engine) as db:
        observation = db.scalars(select(Observation.id).order_by(Observation.id)).first()
    assert observation is not None
    assessment = assess(
        engine,
        [
            {"kind": "evidence_item", "target_id": minutes["id"], "rationale": "The CAB minutes."},
            {"kind": "observation", "target_id": observation, "rationale": "Collected evidence."},
            {"kind": "control_status", "rationale": "The automated status."},
        ],
    )

    archive = package(engine, auditor(engine))
    names = set(archive.namelist())
    manifest = json.loads(archive.read("manifest.json"))
    assert manifest["export_format"] == "baluarte.evidence-package/v3"
    assert f"evidence/files/{minutes['sha256']}" in names
    assert archive.read(f"evidence/files/{minutes['sha256']}") == PDF

    [row] = rows(archive, "assessments.csv")
    assert row["id"] == str(assessment)
    assert row["assessor"] == f"user:{ANA}"
    assert row["reviewed_by"] == f"user:{BEA}"
    assert row["development_review"] == "false"
    cited = rows(archive, "assessment_evidence.csv")
    assert [c["kind"] for c in cited] == ["evidence_item", "observation", "control_status"]
    assert all(c["included"] == "true" for c in cited)
    items = {r["id"]: r for r in rows(archive, "evidence_items.csv")}
    assert items[str(minutes["id"])]["file_included"] == "true"
    # The stale item is for another control, so only the gaps report shows it.
    assert str(stale["id"]) not in items
    assert {r["framework"] for r in rows(archive, "framework_versions.csv")} >= {"soc2"}
    observed = {json.loads(line)["id"] for line in archive.read("observations.jsonl").splitlines()}
    assert observation in observed

    found = {r["control_id"]: r for r in rows(archive, "evidence_gaps.csv")}
    assert "stale" in found["CC6.2"]["gaps"].split(";")
    assert any("missing" in r["gaps"].split(";") for r in found.values())
    assert found["CC8.1"]["assessment_id"] == str(assessment)
    management = manifest["evidence_package"]["evidence_management"]
    assert management["evidence_gaps"]["by_gap"]["stale"] >= 1
    assert management["withheld_items"] == []

    report = verified(archive, tmp_path)
    assert report.failures == []
    assert report.passed > 0


def test_own_controls_mapped_to_the_scope_are_exported(
    world: Changes,  # noqa: F811
    tmp_path: Path,
) -> None:
    world.run()
    engine = world.engine
    own_control(engine, "CM-01", framework_controls=[CC81])
    own_control(engine, "AC-01")
    mapped = accepted(engine, controls=[], own_controls=["CM-01"], valid_until=None)
    unmapped = accepted(engine, controls=[], own_controls=["AC-01"], valid_until=None)
    api = analyst(engine)
    started = own_start(api, "CM-01", period_start=str(START), period_end=str(TODAY))
    assert started.status_code == 201, started.text
    ident = started.json()["id"]
    cited = api.post(
        f"{ASSESSMENTS}/{ident}/citations",
        json={"kind": "evidence_item", "target_id": mapped["id"], "rationale": "The minutes."},
    )
    assert cited.status_code == 201, cited.text
    assert api.post(f"{ASSESSMENTS}/{ident}/submit").status_code == 200
    assert auditor(engine).post(f"{ASSESSMENTS}/{ident}/approve", json={}).status_code == 200

    archive = package(engine, auditor(engine))
    [row] = rows(archive, "assessments.csv")
    assert (row["id"], row["framework"], row["framework_version"]) == (str(ident), "own", "1")
    assert (row["control_id"], row["control_title"]) == ("CM-01", "Control CM-01")
    items = {r["id"]: r for r in rows(archive, "evidence_items.csv")}
    assert items[str(mapped["id"])]["controls"] == "own/1:CM-01"
    assert str(unmapped["id"]) not in items
    own_gaps = [r for r in rows(archive, "evidence_gaps.csv") if r["framework"] == "own"]
    assert [(r["control_id"], r["maps_to"], r["gaps"]) for r in own_gaps] == [
        ("CM-01", "soc2:CC8.1", "")
    ]
    management = json.loads(archive.read("manifest.json"))["evidence_package"][
        "evidence_management"
    ]
    assert management["own_evidence_gaps"] == {
        "maps_to_framework": "soc2",
        "controls": 1,
        "by_gap": {"missing": 0, "stale": 0, "inaccessible": 0, "incomplete": 0},
    }
    assert verified(archive, tmp_path).failures == []


def test_restricted_items_are_left_out_for_those_who_may_not_read_them(
    world: Changes,  # noqa: F811
    tmp_path: Path,
) -> None:
    world.run()
    engine = world.engine
    secret = file_item(engine, restricted=True)
    assess(
        engine,
        [{"kind": "evidence_item", "target_id": secret["id"], "rationale": "The pen test."}],
    )

    # A reviewer sees it.
    seen = package(engine, auditor(engine))
    assert str(secret["id"]) in {r["id"] for r in rows(seen, "evidence_items.csv")}

    # Someone else without evidence:review does not; the omission is listed and verifies.
    other = package(engine, client(engine, CY, Role.ANALYST))
    assert str(secret["id"]) not in {r["id"] for r in rows(other, "evidence_items.csv")}
    assert not [n for n in other.namelist() if n.startswith("evidence/files/")]
    [citation] = rows(other, "assessment_evidence.csv")
    assert citation["included"] == "false"
    assert citation["absent_reason"] == "restricted"
    manifest = json.loads(other.read("manifest.json"))
    assert manifest["evidence_package"]["evidence_management"]["withheld_items"] == [secret["id"]]
    assert verified(other, tmp_path).failures == []


def test_the_register_export_carries_the_control_s_assessments(migrated_engine: Engine) -> None:
    minutes = file_item(migrated_engine)
    assess(
        migrated_engine,
        [{"kind": "evidence_item", "target_id": minutes["id"], "rationale": "The CAB minutes."}],
    )
    response = auditor(migrated_engine).post(
        REGISTER, json={"controls": [{"framework": "soc2", "control_id": "CC8.1"}]}
    )
    assert response.status_code == 200, response.text
    archive = zipfile.ZipFile(io.BytesIO(response.content))
    manifest = json.loads(archive.read("manifest.json"))
    assert manifest["export_format"] == "baluarte.register-export/v2"
    assert len(rows(archive, "assessments.csv")) == 1
    assert f"evidence/files/{minutes['sha256']}" in archive.namelist()
    report = verify_tool.Report()
    verify_tool.verify_zip(archive, report)
    assert report.failures == []


def contents_of(archive: zipfile.ZipFile) -> dict[str, bytes]:
    return {name: archive.read(name) for name in archive.namelist()}


def rewrite(data: bytes, change: Any) -> bytes:
    found = list(csv.DictReader(io.StringIO(data.decode(), newline="")))
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(found[0]), lineterminator="\n")
    writer.writeheader()
    for row in found:
        change(row)
        writer.writerow(row)
    return buffer.getvalue().encode()


def test_the_verifier_catches_self_review_bad_citations_and_altered_files(
    world: Changes,  # noqa: F811
) -> None:
    world.run()
    engine = world.engine
    minutes = file_item(engine)
    assess(
        engine,
        [
            {"kind": "evidence_item", "target_id": minutes["id"], "rationale": "The CAB minutes."},
            {"kind": "control_status", "rationale": "The automated status."},
        ],
    )
    archive = package(engine, auditor(engine))
    manifest = json.loads(archive.read("manifest.json"))
    summary = manifest["evidence_package"]["evidence_management"]

    def check(contents: dict[str, bytes]) -> list[str]:
        report = verify_tool.Report()
        verify_tool.verify_evidence(contents, [], summary, report)
        return report.failures

    assert check(contents_of(archive)) == []

    def self_review(row: dict[str, str]) -> None:
        row["reviewed_by"] = row["assessor"]

    contents = contents_of(archive)
    contents["assessments.csv"] = rewrite(contents["assessments.csv"], self_review)
    assert any("reviewed by its own assessor" in f for f in check(contents))

    def snapshot(row: dict[str, str]) -> None:
        if row["kind"] == "control_status":
            row["snapshot"] = row["snapshot"].replace('"status":', '"status_was":')

    contents = contents_of(archive)
    contents["assessment_evidence.csv"] = rewrite(contents["assessment_evidence.csv"], snapshot)
    assert any("status snapshot does not match" in f for f in check(contents))

    contents = contents_of(archive)
    contents[f"evidence/files/{minutes['sha256']}"] = PDF + b"x"
    failures = check(contents)
    assert any("does not match its name" in f for f in failures)
    assert any("size differs" in f for f in failures)

    contents = contents_of(archive)
    del contents[f"evidence/files/{minutes['sha256']}"]
    assert any("is missing" in f for f in check(contents))


def test_without_a_period_every_accepted_item_for_the_control_is_exported(
    migrated_engine: Engine,
) -> None:
    old = accepted(
        migrated_engine,
        period_start=str(date(2020, 1, 1)),
        period_end=str(date(2020, 3, 31)),
    )
    response = auditor(migrated_engine).post(
        REGISTER, json={"controls": [{"framework": "soc2", "control_id": "CC8.1"}]}
    )
    archive = zipfile.ZipFile(io.BytesIO(response.content))
    # Without a period, every accepted item for the control is in the export.
    assert str(old["id"]) in {r["id"] for r in rows(archive, "evidence_items.csv")}


def test_control_reviews_are_exported_with_the_evidence_they_cite(
    world: Changes,  # noqa: F811
    tmp_path: Path,
) -> None:
    world.run()
    engine = world.engine
    riley = person(engine, "Riley Moss")
    own_control(
        engine, "CM-01", framework_controls=[CC81], accountable_user_id=riley, frequency="monthly"
    )
    minutes = accepted(engine, controls=[], own_controls=["CM-01"], valid_until=None)
    reviewer = analyst(engine, riley)
    reviews_of = f"/api/v1/own-controls/{own_controls(engine)['CM-01']['id']}/reviews"
    start = reviewer.get(reviews_of).json()["periods"][0]["start"]
    recorded = reviewer.post(
        reviews_of,
        json={"period_start": start, "outcome": "works", "evidence_item_ids": [minutes["id"]]},
    )
    assert recorded.status_code == 201, recorded.text

    archive = package(engine, auditor(engine))
    [row] = rows(archive, "control_reviews.csv")
    assert (row["control_id"], row["outcome"], row["evidence_item_ids"]) == (
        "CM-01",
        "works",
        str(minutes["id"]),
    )
    assert row["reviewed_by"] == f"user:{riley}"
    assert str(minutes["id"]) in {r["id"] for r in rows(archive, "evidence_items.csv")}
    assert verified(archive, tmp_path).failures == []
