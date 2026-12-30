"""Check an evidence export offline: ``baluarte-verify-export <file> [--manifest-sha256 HEX]``.

Standard library only and no database, so an auditor can run it anywhere (also as
``python3 verify.py <file>``, Python 3.9 or later). ``--manifest-sha256`` compares the manifest
with the ``evidence.export_completed`` audit event: the only check an edit of both the package
and its manifest cannot pass. Older export formats are checked against what their own manifest
lists.

Exit status: 0 when every check passes, 1 when any fails, 2 when the file cannot be read.
Warnings (evidence already invalid when exported, withheld payloads) do not fail it.
"""

# Annotations are not evaluated, so the file also runs on an auditor's older Python 3.
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import random
import sys
import zipfile
from collections.abc import Iterable
from typing import Any

ROW_FILES = (".csv", ".jsonl")
UNLISTED = ("manifest.json", "SHA256SUMS")
# Contents an export format must have beyond what its manifest lists: exceptions from v2.
REQUIRED = {
    "baluarte.evidence-export/v2": {"zip": "exceptions.csv", "json": "exceptions"},
    "baluarte.evidence-export/v3": {"zip": "exceptions.csv", "json": "exceptions"},
    "baluarte.evidence-export/v4": {"zip": "exceptions.csv", "json": "exceptions"},
    "baluarte.evidence-export/v5": {"zip": "exceptions.csv", "json": "exceptions"},
    "baluarte.evidence-export/v6": {"zip": "exceptions.csv", "json": "exceptions"},
    "baluarte.evidence-package/v1": {"zip": "exceptions.csv"},
    "baluarte.evidence-package/v2": {"zip": "exceptions.csv"},
    "baluarte.evidence-package/v3": {"zip": "exceptions.csv"},
    "baluarte.evidence-package/v4": {"zip": "exceptions.csv"},
}
# What an audit-period package must hold besides the exceptions.
PACKAGE_FILES = ("changes.csv", "change_sample.csv", "change_evidence.jsonl")
# What a package of format v2 also holds: template change sets.
CHANGE_SET_FILES = ("change_sets.csv", "change_set_items.csv")
# Formats with change sets (package v2 on) and with evidence management (package v3, register v2).
CHANGE_SET_FORMATS = (
    "baluarte.evidence-package/v2",
    "baluarte.evidence-package/v3",
    "baluarte.evidence-package/v4",
)
EVIDENCE_FORMATS = (
    "baluarte.evidence-package/v3",
    "baluarte.evidence-package/v4",
    "baluarte.register-export/v2",
)
# What a CSV export puts an apostrophe before, so a spreadsheet does not run it as a formula.
FORMULA_START = ("=", "+", "-", "@", "\t", "\r")
# Package v4 on: post-merge reviews (M32.3).
POST_MERGE_FORMATS = ("baluarte.evidence-package/v4",)
EVIDENCE_FILES = (
    "framework_versions.csv",
    "assessments.csv",
    "assessment_evidence.csv",
    "evidence_items.csv",
)
EVIDENCE_DIR = "evidence/files/"
# The change kinds the sample is drawn from (baluarte.evidence.sampling).
SAMPLED_KINDS = ("merge_request", "direct_push")
# What an issue register export must hold.
REGISTER_FILES = (
    "issues.csv",
    "issue_controls.csv",
    "mapping_evidence.csv",
    "decisions.csv",
    "observations.jsonl",
    "files.csv",
    "gaps.csv",
    "redactions.csv",
)
# What an audit release must hold.
RELEASE_FILES = (
    "README.txt",
    "release.json",
    "merge_requests.csv",
    "observations.jsonl",
    "reports.csv",
    "gaps.csv",
)
# The members of a JSON export that are neither sections nor the manifest.
METADATA = ("format", "export_id", "generated_at", "instance", "scope", "freshness")


def canonical(value: Any) -> bytes:
    """Sorted keys, no insignificant whitespace, non-ASCII unescaped, UTF-8."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class Report:
    def __init__(self) -> None:
        self.failures: list[str] = []
        self.warnings: list[str] = []
        self.passed = 0

    def check(self, ok: bool, message: str) -> bool:
        if ok:
            self.passed += 1
        else:
            self.failures.append(message)
        return ok

    def warn(self, message: str) -> None:
        self.warnings.append(message)


def _rows(name: str, data: bytes) -> int:
    if name.endswith(".jsonl"):
        return sum(1 for line in data.splitlines() if line.strip())
    records = list(csv.reader(io.StringIO(data.decode("utf-8"), newline="")))
    return max(len(records) - 1, 0)


def _sums(text: str) -> dict[str, str]:
    sums: dict[str, str] = {}
    for line in text.splitlines():
        if line.strip():
            digest, _, name = line.partition("  ")
            sums[name] = digest
    return sums


def verify_zip(archive: zipfile.ZipFile, report: Report) -> tuple[dict[str, Any], list[Any]]:
    names = archive.namelist()
    for name in UNLISTED:
        if name not in names:
            raise ValueError(f"{name} is missing: this is not a complete Baluarte export")
    contents = {name: archive.read(name) for name in names}
    sums = _sums(contents["SHA256SUMS"].decode("utf-8"))
    for name in names:
        if name == "SHA256SUMS":
            continue
        listed = sums.get(name)
        if report.check(listed is not None, f"{name}: not listed in SHA256SUMS"):
            report.check(listed == sha256(contents[name]), f"{name}: does not match SHA256SUMS")
    for name in sums:
        report.check(name in contents, f"{name}: listed in SHA256SUMS but missing")

    manifest: dict[str, Any] = json.loads(contents["manifest.json"])
    if manifest.get("environment") == "sandbox":
        report.warn("this export comes from the Baluarte sandbox: fictional data, not evidence")
    listed_files = {entry["name"]: entry for entry in manifest.get("files", [])}
    for name, data in contents.items():
        if name in UNLISTED:
            continue
        entry = listed_files.get(name)
        if entry is None:
            report.check(False, f"{name}: not listed in the manifest")
            continue
        report.check(entry["sha256"] == sha256(data), f"{name}: does not match the manifest")
        report.check(entry["bytes"] == len(data), f"{name}: size differs from the manifest")
        if name.endswith(ROW_FILES):
            report.check(
                entry["rows"] == _rows(name, data), f"{name}: row count differs from the manifest"
            )
    for name in listed_files:
        report.check(name in contents, f"{name}: listed in the manifest but missing")

    if "export.json" in contents:
        meta = json.loads(contents["export.json"])
        report.check(
            meta.get("export_id") == manifest.get("export_id"),
            "export.json: export ID differs from the manifest",
        )
    observations = [
        json.loads(line)
        for line in contents.get("observations.jsonl", b"").splitlines()
        if line.strip()
    ]
    if isinstance(manifest.get("evidence_package"), dict):
        verify_package(contents, manifest["evidence_package"], report)
        if manifest.get("export_format") in CHANGE_SET_FORMATS:
            verify_change_sets(contents, report)
        if manifest.get("export_format") in POST_MERGE_FORMATS:
            verify_post_merge_reviews(contents, report)
    if isinstance(manifest.get("register_export"), dict):
        verify_register(contents, observations, report)
    if manifest.get("export_format") in EVIDENCE_FORMATS:
        member = manifest.get("evidence_package") or manifest.get("register_export") or {}
        verify_evidence(contents, observations, member.get("evidence_management") or {}, report)
    if isinstance(manifest.get("release_export"), dict):
        verify_release(contents, observations, report)
    if "timesheets.csv" in contents:
        verify_timesheets(
            _csv_rows(contents["timesheets.csv"]),
            _jsonl(contents.get("timesheet_lines.jsonl", b"")),
            report,
        )
    return manifest, observations


def draw(population: Iterable[int], size: int, seed: int) -> list[int]:
    """The sample, drawn as baluarte.evidence.sampling draws it."""
    ordered = sorted(set(population))
    if size >= len(ordered):
        return ordered
    return sorted(random.Random(seed).sample(ordered, size))  # noqa: S311


def _jsonl(data: bytes) -> list[Any]:
    return [json.loads(line) for line in data.splitlines() if line.strip()]


def _csv_rows(data: bytes) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(data.decode("utf-8"), newline="")))


# The fields of a timesheet line its digest covers (baluarte.timecapture.timesheets.Line).
LINE_FIELDS = (
    "kind",
    "source_id",
    "work_date",
    "minutes",
    "category",
    "leave_type",
    "target_kind",
    "reference",
    "description",
    "timelog_id",
    "summary_sha256",
)


def _plain_sha(value: Any) -> str:
    """As timesheets are hashed: JSON with keys sorted and no insignificant whitespace."""
    text = json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(text.encode()).hexdigest()


def verify_timesheets(
    sheets: list[dict[str, Any]], lines: list[dict[str, Any]], report: Report
) -> None:
    """Recompute each line's digest, and each timesheet's digest from its lines in order."""
    by_sheet: dict[int, list[str]] = {}
    for line in sorted(lines, key=lambda row: int(row["id"])):
        content = {name: line.get(name) for name in LINE_FIELDS}
        expected = _plain_sha({**content, "rounded_minutes": line.get("rounded_minutes")})
        report.check(
            expected == line.get("digest"),
            f"timesheet line {line.get('id')}: does not match its digest",
        )
        by_sheet.setdefault(int(line["timesheet_id"]), []).append(str(line.get("digest")))
    for sheet in sheets:
        ident = int(sheet["id"])
        expected = _plain_sha(
            {
                "person_id": int(sheet["person_id"]),
                "period_start": sheet["period_start"],
                "period_end": sheet["period_end"],
                "version": int(sheet["version"]),
                "round_minutes": int(sheet["round_minutes"]),
                "lines": by_sheet.get(ident, []),
            }
        )
        report.check(
            expected == sheet.get("digest"), f"timesheet {ident}: does not match its lines"
        )


def verify_change_sets(contents: dict[str, bytes], report: Report) -> None:
    """Every change set item belongs to a listed change set, and every run was started by
    someone other than the set's approvers unless marked as a development execution."""
    for name in CHANGE_SET_FILES:
        if not report.check(name in contents, f"{name}: required by an evidence package v2"):
            return
    sets = {row["id"]: row for row in _csv_rows(contents["change_sets.csv"])}
    for item in _csv_rows(contents["change_set_items.csv"]):
        report.check(
            item["change_set_id"] in sets,
            f"change_set_items.csv: item of change set {item['change_set_id']} without its set",
        )
    for ident, row in sets.items():
        approvers = {row["first_approved_by"], row["decided_by"]} - {""}
        for run in json.loads(row["runs"] or "[]"):
            report.check(
                run.get("development_execution") is True or run.get("by") not in approvers,
                f"change set {ident}: a {run.get('kind')} run was started by an approver",
            )


def status_digest(snapshot: Any) -> str:
    """The digest an automated status citation records for its snapshot."""
    return sha256(json.dumps(snapshot, sort_keys=True, separators=(",", ":")).encode("utf-8"))


def verify_evidence(
    contents: dict[str, bytes],
    observations: list[Any],
    summary: dict[str, Any],
    report: Report,
) -> None:
    """Evidence files against their names, citations against what they cite, and reviewers
    never their own assessors outside development mode."""
    for name in EVIDENCE_FILES:
        if not report.check(name in contents, f"{name}: required by the export format"):
            return
    stored = {}
    for name, data in contents.items():
        if name.startswith(EVIDENCE_DIR):
            sha = name[len(EVIDENCE_DIR) :]
            report.check(sha == sha256(data), f"{name}: content does not match its name")
            stored[sha] = data
    items = {row["id"]: row for row in _csv_rows(contents["evidence_items.csv"])}
    held = set()
    for ident, item in items.items():
        if item["file_included"] == "true":
            sha = item["file_sha256"]
            held.add(sha)
            if report.check(
                sha in stored, f"evidence item {ident}: its file {EVIDENCE_DIR}{sha} is missing"
            ):
                report.check(
                    item["size_bytes"] == str(len(stored[sha])),
                    f"evidence item {ident}: its file's size differs",
                )
    for sha in stored:
        report.check(sha in held, f"{EVIDENCE_DIR}{sha}: no evidence item holds it")
    withheld = {str(i) for i in summary.get("withheld_items") or []}
    for ident in withheld:
        report.check(ident not in items, f"evidence item {ident}: listed as withheld but included")

    assessments = {row["id"]: row for row in _csv_rows(contents["assessments.csv"])}
    for ident, row in assessments.items():
        reviewer = row["reviewed_by"]
        report.check(reviewer != "", f"assessment {ident}: approved without a reviewer")
        report.check(
            row["development_review"] == "true" or reviewer != row["assessor"],
            f"assessment {ident}: reviewed by its own assessor outside development mode",
        )

    observed = {str(o.get("id")): o for o in observations}
    sets = (
        {row["id"]: row for row in _csv_rows(contents["change_sets.csv"])}
        if "change_sets.csv" in contents
        else {}
    )
    reasons = summary.get("absent_reasons") or {}
    for row in _csv_rows(contents["assessment_evidence.csv"]):
        ident = f"citation {row['citation_id']} of assessment {row['assessment_id']}"
        report.check(row["assessment_id"] in assessments, f"{ident}: its assessment is missing")
        if row["included"] != "true":
            reason = row["absent_reason"]
            report.check(reason in reasons, f"{ident}: absent without a known reason")
            if reason == "restricted":
                report.check(
                    row["evidence_item_id"] in withheld,
                    f"{ident}: its item is restricted but not listed as withheld",
                )
            continue
        kind = row["kind"]
        digest = row["digest"]
        if kind == "evidence_item":
            cited = items.get(row["evidence_item_id"])
            if cited is None:
                report.check(False, f"{ident}: the evidence item is missing")
                continue
            if cited["kind"] == "file":
                report.check(
                    digest in {cited["file_sha256"], cited["removed_sha256"]} - {""},
                    f"{ident}: the digest differs from the item's file",
                )
            elif digest and digest != cited["check_sha256"]:
                report.warn(f"{ident}: the linked document has changed since it was cited")
        elif kind in ("observation", "change_record"):
            observation = observed.get(row["observation_id"])
            if observation is None:
                report.check(False, f"{ident}: the observation it rests on is missing")
                continue
            report.check(
                digest == (observation.get("payload_digest") or ""),
                f"{ident}: the digest differs from the observation's",
            )
        elif kind == "change_set":
            found = sets.get(row["change_set_id"])
            if found is None:
                report.check(False, f"{ident}: the change set is missing")
            else:
                report.check(
                    digest == found["digest"], f"{ident}: the digest differs from the change set's"
                )
        elif kind == "control_status":
            snapshot = json.loads(row["snapshot"]) if row["snapshot"] else None
            report.check(
                snapshot is not None and digest == status_digest(snapshot),
                f"{ident}: the status snapshot does not match its digest",
            )
        else:
            report.check(False, f"{ident}: unknown kind {kind}")


def verify_package(contents: dict[str, bytes], package: dict[str, Any], report: Report) -> None:
    """The change evidence digests, and the sample redrawn from its seed."""
    for name in PACKAGE_FILES:
        if not report.check(name in contents, f"{name}: required by an evidence package"):
            return
    evidence = _jsonl(contents["change_evidence.jsonl"])
    for observation in evidence:
        ident = f"change observation {observation.get('id')}"
        if observation.get("payload_withheld"):
            report.warn(f"{ident}: payload withheld from the package, not verifiable")
            continue
        payload = observation.get("payload")
        stored = observation.get("payload_digest")
        if payload is None:
            report.check(stored is None, f"{ident}: digest without a payload")
            continue
        matches = stored == sha256(canonical(payload))
        if observation.get("digest_valid") is False:
            report.warn(f"{ident}: its payload no longer matched its digest when exported")
            report.check(not matches, f"{ident}: digest_valid false but it matches")
        else:
            report.check(matches, f"{ident}: payload does not match payload_digest")
    population = [
        int(row["id"]) for row in _csv_rows(contents["changes.csv"]) if row["kind"] in SAMPLED_KINDS
    ]
    sample = package.get("sample", {})
    report.check(
        sample.get("population") == len(population),
        "changes.csv: the population differs from the manifest's sample",
    )
    redrawn = draw(population, int(sample.get("requested_size", 0)), int(sample.get("seed", 0)))
    report.check(
        redrawn == sample.get("change_ids"),
        "change sample: redrawing with the manifest's seed gives a different sample",
    )
    listed = [int(row["change_id"]) for row in _csv_rows(contents["change_sample.csv"])]
    report.check(listed == sample.get("change_ids"), "change_sample.csv: differs from the manifest")
    evidenced = {observation.get("change_id") for observation in evidence}
    for change_id in listed:
        report.check(change_id in evidenced, f"change {change_id}: sampled but without evidence")


def verify_post_merge_reviews(contents: dict[str, bytes], report: Report) -> None:
    """Each post-merge review against its digest, for a change of the package."""
    name = "post_merge_reviews.csv"
    if not report.check(name in contents, f"{name}: required by an evidence package v4"):
        return
    changes = {row["id"] for row in _csv_rows(contents["changes.csv"])}
    for row in _csv_rows(contents[name]):
        ident = f"post-merge review {row.get('id')}"
        report.check(row.get("change_id") in changes, f"{ident}: its change is not in changes.csv")
        note = row.get("note") or ""
        # The note as written, or without the apostrophe the export adds before a formula.
        notes = {note, note[1:]} if note[:1] == "'" and note[1:2] in FORMULA_START else {note}
        review = {
            "change_record_id": int(row["change_id"]),
            "reviewer_user_id": int(row["reviewer_user_id"]),
            "reviewer_usernames": sorted(json.loads(row.get("reviewer_usernames") or "[]")),
            "reviewed_at": row.get("reviewed_at"),
        }
        matches = row.get("digest") in {sha256(canonical({**review, "note": n})) for n in notes}
        if row.get("digest_valid") == "false":
            report.warn(f"{ident}: it no longer matched its digest when exported")
            report.check(not matches, f"{ident}: digest_valid false but it matches")
        else:
            report.check(matches, f"{ident}: does not match its digest")


def verify_register(contents: dict[str, bytes], observations: list[Any], report: Report) -> None:
    """Captured files against their names, and the issue-to-control index against itself."""
    for name in REGISTER_FILES:
        if not report.check(name in contents, f"{name}: required by a register export"):
            return
    stored = {}
    for name, data in contents.items():
        if name.startswith("files/"):
            sha = name[len("files/") :]
            report.check(sha == sha256(data), f"{name}: content does not match its name")
            stored[sha] = data
    listed = {row["sha256"]: row for row in _csv_rows(contents["files.csv"])}
    for sha, row in listed.items():
        if report.check(sha in stored, f"files.csv: {sha} listed but files/{sha} missing"):
            report.check(int(row["size_bytes"]) == len(stored[sha]), f"files/{sha}: size differs")
    for sha in stored:
        report.check(sha in listed, f"files/{sha}: not listed in files.csv")
    missing = {
        row["ref"] for row in _csv_rows(contents["gaps.csv"]) if row["code"] == "file_missing"
    }
    captured = {}
    for observation in observations:
        captured[observation.get("id")] = observation
        payload = observation.get("payload") or {}
        for attachment in payload.get("attachments") or []:
            cited = attachment.get("sha256") if isinstance(attachment, dict) else None
            if cited:
                report.check(
                    cited in stored or cited in missing,
                    f"observation {observation.get('id')}: attachment {cited} neither in the "
                    "package nor listed as missing",
                )
    issues = {(row["project_id"], row["iid"]) for row in _csv_rows(contents["issues.csv"])}
    mappings = {}
    for row in _csv_rows(contents["issue_controls.csv"]):
        mappings[row["mapping_id"]] = row
        ident = f"mapping {row['mapping_id']}"
        report.check((row["project_id"], row["iid"]) in issues, f"{ident}: its issue is missing")
        report.check(
            int(row["observation_id"]) in captured, f"{ident}: the capture it cites is missing"
        )
    for row in _csv_rows(contents["mapping_evidence.csv"]):
        report.check(
            row["mapping_id"] in mappings,
            f"mapping_evidence.csv: item of mapping {row['mapping_id']} not in the index",
        )


def verify_release(contents: dict[str, bytes], observations: list[Any], report: Report) -> None:
    """Reports against their names and listing, and every cited observation present."""
    for name in RELEASE_FILES:
        if not report.check(name in contents, f"{name}: required by an audit release"):
            return
    stored = {}
    for name, data in contents.items():
        if name.startswith("reports/"):
            sha = name[len("reports/") :]
            report.check(sha == sha256(data), f"{name}: content does not match its name")
            stored[sha] = data
    fetched = {}
    for row in _csv_rows(contents["reports.csv"]):
        if row["status"] == "fetched":
            fetched[row["sha256"]] = row
            if report.check(
                row["sha256"] in stored,
                f"reports.csv: {row['sha256']} fetched but reports/{row['sha256']} missing",
            ):
                report.check(
                    int(row["size_bytes"]) == len(stored[row["sha256"]]),
                    f"reports/{row['sha256']}: size differs from reports.csv",
                )
    for sha in stored:
        report.check(sha in fetched, f"reports/{sha}: not listed as fetched in reports.csv")
    present = {observation.get("id") for observation in observations}
    release = json.loads(contents["release.json"])
    cited = [release.get("deployment", {}).get("observation_id")]
    protections = release.get("protections")
    if isinstance(protections, dict):
        cited.append(protections.get("observation_id"))
    cited += [int(row["observation_id"]) for row in _csv_rows(contents["merge_requests.csv"])]
    for ident in cited:
        report.check(ident in present, f"observation {ident}: cited but not in the package")


def verify_json(document: dict[str, Any], report: Report) -> tuple[dict[str, Any], list[Any]]:
    manifest = document.get("manifest")
    if not isinstance(manifest, dict):
        raise ValueError("the document has no manifest: this is not a complete Baluarte export")
    if manifest.get("environment") == "sandbox":
        report.warn("this export comes from the Baluarte sandbox: fictional data, not evidence")
    metadata = {key: document[key] for key in METADATA if key in document}
    report.check(
        manifest.get("metadata_sha256") == sha256(canonical(metadata)),
        "metadata: does not match the manifest",
    )
    sections = {entry["name"]: entry for entry in manifest.get("sections", [])}
    for name, entry in sections.items():
        rows = document.get(name)
        if not isinstance(rows, list):
            report.check(False, f"{name}: section missing")
            continue
        digest = hashlib.sha256()
        for row in rows:
            digest.update(canonical(row) + b"\n")
        report.check(entry["sha256"] == digest.hexdigest(), f"{name}: does not match the manifest")
        report.check(entry["rows"] == len(rows), f"{name}: row count differs from the manifest")
    known = set(METADATA) | set(sections) | {"counts", "manifest"}
    for name in document:
        report.check(name in known, f"{name}: not listed in the manifest")
    report.check(
        document.get("counts") == manifest.get("counts"), "counts: differ from the manifest"
    )
    sheets, lines = document.get("timesheets"), document.get("timesheet_lines")
    if isinstance(sheets, list) and isinstance(lines, list):
        verify_timesheets(sheets, lines, report)
    observations = document.get("observations")
    return manifest, observations if isinstance(observations, list) else []


def verify_observations(
    observations: Iterable[Any], manifest: dict[str, Any], report: Report
) -> None:
    invalid = 0
    for observation in observations:
        ident = observation.get("id")
        payload = observation.get("payload")
        stored = observation.get("payload_digest")
        if observation.get("digest_valid") is False:
            invalid += 1
            report.warn(
                f"observation {ident}: its payload no longer matched its digest when exported "
                "(digest_valid false)"
            )
        if observation.get("payload_withheld"):
            report.warn(f"observation {ident}: payload withheld from the export, not verifiable")
            continue
        if payload is None:
            report.check(stored is None, f"observation {ident}: digest without a payload")
            continue
        matches = stored == sha256(canonical(payload))
        if observation.get("digest_valid") is False:
            # Exported as stored: a match now means the payload or flag was edited afterwards.
            report.check(not matches, f"observation {ident}: digest_valid false but it matches")
        else:
            report.check(matches, f"observation {ident}: payload does not match payload_digest")
    summary = manifest.get("observations", {})
    report.check(
        summary.get("digest_invalid") == invalid,
        "observations: invalid digest count differs from the manifest",
    )


def verify_expected(manifest: dict[str, Any], report: Report) -> None:
    """Contents the manifest's export format promises, and the exceptions summary."""
    package = manifest.get("package")
    listed = {
        entry["name"]: entry
        for entry in manifest.get("files" if package == "zip" else "sections", [])
    }
    required = REQUIRED.get(str(manifest.get("export_format")), {}).get(str(package))
    if required is not None:
        report.check(required in listed, f"{required}: required by the export format but missing")
    summary = manifest.get("exceptions")
    if summary is not None and required in listed:
        report.check(
            summary.get("count") == listed[required]["rows"],
            "exceptions: count differs from the manifest's rows",
        )


def verify(path: str, manifest_sha256: str | None = None) -> tuple[Report, dict[str, Any]]:
    report = Report()
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as archive:
            manifest, observations = verify_zip(archive, report)
    else:
        with open(path, encoding="utf-8") as handle:
            document = json.load(handle)
        if not isinstance(document, dict):
            raise ValueError("not a Baluarte export")
        manifest, observations = verify_json(document, report)
    verify_observations(observations, manifest, report)
    verify_expected(manifest, report)
    if manifest_sha256 is not None:
        report.check(
            sha256(canonical(manifest)) == manifest_sha256.strip().lower(),
            "manifest: SHA-256 differs from the audit event",
        )
    return report, manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="baluarte-verify-export", description="Check a Baluarte evidence export offline."
    )
    parser.add_argument("file", help="the exported .zip or .json file")
    parser.add_argument(
        "--manifest-sha256",
        help="manifest_sha256 from the export's completion audit event",
    )
    args = parser.parse_args(argv)
    try:
        report, manifest = verify(args.file, args.manifest_sha256)
    except (OSError, ValueError, KeyError, TypeError, zipfile.BadZipFile) as error:
        print(f"ERROR: cannot verify {args.file}: {error}", file=sys.stderr)
        return 2
    print(f"export {manifest.get('export_id')} generated {manifest.get('generated_at')}")
    print(f"manifest sha256 {sha256(canonical(manifest))}")
    covered = manifest.get("population")
    if isinstance(covered, dict) and isinstance(covered.get("statement"), str):
        print(f"population {covered.get('basis')}: {covered['statement']}")
    for warning in report.warnings:
        print(f"WARN {warning}")
    for failure in report.failures:
        print(f"FAIL {failure}")
    if args.manifest_sha256 is None:
        print(
            "NOTE the manifest itself was not checked: pass --manifest-sha256 with the value from "
            "the export's completion audit event (evidence.export_completed, or "
            "register.export_completed for an issue register export, release.export_completed "
            "for an audit release)"
        )
    verdict = "FAILED" if report.failures else "OK"
    print(f"{verdict}: {report.passed} checks passed, {len(report.failures)} failed")
    return 1 if report.failures else 0


if __name__ == "__main__":
    sys.exit(main())
