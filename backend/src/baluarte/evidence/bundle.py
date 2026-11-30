"""Evidence management records for an export (roadmap M15.6, docs/EVIDENCE_MANAGEMENT.md).

The audit-period evidence package and the issue register export both carry, for their controls
and period:

- ``framework_versions.csv``: every framework edition Baluarte knows, so each control reference
  names the edition it was made against;
- ``assessments.csv``: approved control assessments whose period overlaps the export's, including
  any later superseded (``superseded_by_id``), with the assessor and reviewer as ``user:<id>``;
- ``assessment_evidence.csv``: every citation of those assessments, with the digest fixed when it
  was cited, whether its target is in the export and, when not, why;
- ``evidence_items.csv``: the accepted evidence items for the controls and period, and every item
  an included assessment cites;
- ``evidence/files/<sha256>``: each included item's file, named by the SHA-256 of its bytes.

An item marked restricted is included only when the requester may read it (``evidence:review``,
or whoever added it); otherwise it is left out and its ID listed in ``withheld_items``. Observations
cited directly, or through a change, are added to the export's observations so their digests can
be checked. ``baluarte-verify-export`` checks all of it offline.
"""

import hashlib
import json
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

from sqlalchemy import ColumnElement, and_, or_, select, tuple_
from sqlalchemy.orm import Session

from baluarte.db.models import (
    AssessmentCitation,
    ChangeRecord,
    ControlAssessment,
    EvidenceItem,
    EvidenceItemControl,
    FrameworkControl,
    FrameworkVersion,
)
from baluarte.evidence import assessments as assessment_records
from baluarte.evidence import items as item_records

FILES_DIR = "evidence/files/"

FRAMEWORK_VERSION_COLUMNS = (
    "id",
    "framework",
    "version",
    "edition",
    "publisher",
    "licence_note",
    "text_redistributable",
    "current",
)
ASSESSMENT_COLUMNS = (
    "id",
    "framework",
    "framework_version",
    "control_id",
    "control_title",
    "period_start",
    "period_end",
    "conclusion",
    "narrative",
    "state",
    "assessor",
    "created_at",
    "submitted_at",
    "reviewed_by",
    "reviewed_at",
    "review_note",
    "development_review",
    "supersedes_id",
    "superseded_by_id",
)
CITATION_COLUMNS = (
    "assessment_id",
    "citation_id",
    "kind",
    "evidence_item_id",
    "observation_id",
    "change_record_id",
    "change_set_id",
    "snapshot",
    "digest",
    "rationale",
    "cited_at",
    "included",
    "absent_reason",
)
ITEM_COLUMNS = (
    "id",
    "kind",
    "title",
    "description",
    "controls",
    "period_start",
    "period_end",
    "valid_until",
    "freshness",
    "restricted",
    "state",
    "supersedes_id",
    "superseded_by_id",
    "file_sha256",
    "filename",
    "content_type",
    "size_bytes",
    "file_included",
    "file_removed_at",
    "removed_sha256",
    "url",
    "check_status",
    "checked_at",
    "check_http_status",
    "check_sha256",
    "added_by",
    "added_at",
    "submitted_at",
    "reviewed_by",
    "reviewed_at",
    "review_note",
    "development_review",
)
GAP_COLUMNS = (
    "framework",
    "framework_version",
    "control_id",
    "title",
    "automated_status",
    "gaps",
    "reasons",
    "accepted_items",
    "fresh_items",
    "collected_results",
    "assessment_id",
    "conclusion",
)
ABSENT_REASONS = {
    "restricted": "The evidence item is restricted and the requester may not read it.",
    "change_set_not_exported": "The change set is not in this export; the digest fixes which "
    "version was cited.",
}
LIMITATIONS = [
    "An assessment is a person's conclusion, reviewed by someone else (development mode "
    "excepted, recorded as development_review); it is not a certification.",
    "An evidence item is what a person added and a reviewer accepted. A reference is a link to "
    "a document kept elsewhere: its last check records what Baluarte fetched, not what the "
    "document says now.",
    "Restricted evidence items the requester may not read are left out and listed by ID.",
]


@dataclass(frozen=True)
class Reader:
    """Who the export is for: restricted items are included only for those who may read them."""

    user_id: int | None
    reviewer: bool


@dataclass
class Bundle:
    framework_versions: list[dict[str, Any]] = field(default_factory=list)
    assessments: list[dict[str, Any]] = field(default_factory=list)
    citations: list[dict[str, Any]] = field(default_factory=list)
    items: list[dict[str, Any]] = field(default_factory=list)
    # SHA-256 of each item file to copy into the export.
    files: list[str] = field(default_factory=list)
    # Observations the citations rest on, to add to the export's observations.
    observation_ids: set[int] = field(default_factory=set)
    change_set_ids: set[int] = field(default_factory=set)
    withheld_items: list[int] = field(default_factory=list)

    def summary(self) -> dict[str, Any]:
        absent = Counter(row["absent_reason"] for row in self.citations if not row["included"])
        return {
            "framework_versions": len(self.framework_versions),
            "assessments": len(self.assessments),
            "citations": len(self.citations),
            "evidence_items": len(self.items),
            "files": len(self.files),
            "files_directory": FILES_DIR,
            "withheld_items": self.withheld_items,
            "absent_citations": dict(sorted(absent.items())),
            "absent_reasons": ABSENT_REASONS,
        }


def _iso(value: date | datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def _user(user_id: int | None) -> str | None:
    return f"user:{user_id}" if user_id is not None else None


def snapshot_digest(snapshot: Any) -> str:
    """The digest a control-status citation records (``assessments._digest``)."""
    return hashlib.sha256(
        json.dumps(snapshot, sort_keys=True, separators=(",", ":"), default=str).encode()
    ).hexdigest()


def _overlaps(start: Any, end: Any, period: tuple[date, date] | None) -> ColumnElement[bool]:
    if period is None:
        return and_(True)
    lo, hi = period
    return and_(or_(start.is_(None), start <= hi), or_(end.is_(None), end >= lo))


def _control_rows(
    db: Session, framework: str | None, controls: Sequence[tuple[str, str]] | None
) -> list[int] | None:
    """The framework control rows in scope (every version), or None for every control. An empty
    ``controls`` means none."""
    if controls is not None and not controls:
        return []
    if framework is None and controls is None:
        return None
    statement = select(FrameworkControl.id).join(
        FrameworkVersion, FrameworkVersion.id == FrameworkControl.framework_version_id
    )
    if controls is not None:
        statement = statement.where(
            tuple_(FrameworkVersion.framework, FrameworkControl.control_id).in_(list(controls))
        )
    elif framework is not None:
        statement = statement.where(FrameworkVersion.framework == framework)
    return list(db.scalars(statement))


def collect(
    db: Session,
    *,
    reader: Reader,
    today: date,
    period: tuple[date, date] | None = None,
    framework: str | None = None,
    controls: Sequence[tuple[str, str]] | None = None,
) -> Bundle:
    """The records for an export's scope. ``controls`` (framework, control ID) narrows to those
    controls, else ``framework`` to one framework, else every control. ``today`` dates the
    items' freshness."""
    bundle = Bundle()
    for version in db.scalars(select(FrameworkVersion).order_by(FrameworkVersion.id)):
        bundle.framework_versions.append(
            {
                "id": version.id,
                "framework": version.framework,
                "version": version.version,
                "edition": version.edition,
                "publisher": version.publisher,
                "licence_note": version.licence_note,
                "text_redistributable": version.text_redistributable,
                "current": version.current,
            }
        )
    rows = _control_rows(db, framework, controls)

    # Approved assessments for the period.
    approved = select(ControlAssessment).where(
        ControlAssessment.state == "approved",
        _overlaps(ControlAssessment.period_start, ControlAssessment.period_end, period),
    )
    if rows is not None:
        approved = approved.where(ControlAssessment.framework_control_id.in_(rows))
    found = list(db.scalars(approved.order_by(ControlAssessment.id)))
    labels = assessment_records.labels(db, [a.framework_control_id for a in found])
    replaced = assessment_records.superseded_by(db, [a.id for a in found])
    cited = assessment_records.citations(db, [a.id for a in found])
    for a in found:
        label = labels[a.framework_control_id]
        bundle.assessments.append(
            {
                "id": a.id,
                "framework": label.framework,
                "framework_version": label.version,
                "control_id": label.control_id,
                "control_title": label.title,
                "period_start": _iso(a.period_start),
                "period_end": _iso(a.period_end),
                "conclusion": a.conclusion,
                "narrative": a.narrative,
                "state": a.state,
                "assessor": _user(a.assessor_user_id),
                "created_at": _iso(a.created_at),
                "submitted_at": _iso(a.submitted_at),
                "reviewed_by": _user(a.reviewed_by_user_id),
                "reviewed_at": _iso(a.reviewed_at),
                "review_note": a.review_note,
                "development_review": a.development_review,
                "supersedes_id": a.supersedes_id,
                "superseded_by_id": replaced.get(a.id),
            }
        )

    # Accepted items for the period, and every item an included assessment cites.
    citations: list[AssessmentCitation] = [c for a in found for c in cited[a.id]]
    cited_items = {c.evidence_item_id for c in citations if c.evidence_item_id is not None}
    statement = select(EvidenceItem).where(
        EvidenceItem.state == "accepted",
        _overlaps(EvidenceItem.period_start, EvidenceItem.period_end, period),
    )
    if rows is not None:
        statement = statement.where(
            EvidenceItem.id.in_(
                select(EvidenceItemControl.evidence_item_id).where(
                    EvidenceItemControl.framework_control_id.in_(rows)
                )
            )
        )
    chosen = {item.id: item for item in db.scalars(statement)}
    missing = cited_items - set(chosen)
    if missing:
        extra = db.scalars(select(EvidenceItem).where(EvidenceItem.id.in_(missing)))
        chosen.update({i.id: i for i in extra})
    included: set[int] = set()
    visible_items = []
    for item in sorted(chosen.values(), key=lambda i: i.id):
        if reader.user_id is not None and item_records.visible(
            item, reader.user_id, reader.reviewer
        ):
            visible_items.append(item)
            included.add(item.id)
        else:
            bundle.withheld_items.append(item.id)
    links = item_records.controls_of(db, [i.id for i in visible_items])
    newer = item_records.superseded_by(db, [i.id for i in visible_items])
    for item in visible_items:
        with_file = item.file_sha256 is not None
        if with_file and item.file_sha256 not in bundle.files:
            bundle.files.append(str(item.file_sha256))
        bundle.items.append(
            {
                "id": item.id,
                "kind": item.kind,
                "title": item.title,
                "description": item.description,
                "controls": ";".join(f"{f}/{v}:{c}" for f, v, c in links.get(item.id, [])),
                "period_start": _iso(item.period_start),
                "period_end": _iso(item.period_end),
                "valid_until": _iso(item.valid_until),
                "freshness": item_records.freshness(item, today),
                "restricted": item.restricted,
                "state": item.state,
                "supersedes_id": item.supersedes_id,
                "superseded_by_id": newer.get(item.id),
                "file_sha256": item.file_sha256,
                "filename": item.filename,
                "content_type": item.content_type,
                "size_bytes": item.size_bytes,
                "file_included": with_file,
                "file_removed_at": _iso(item.file_removed_at),
                "removed_sha256": item.removed_sha256,
                "url": item.url,
                "check_status": item.check_status,
                "checked_at": _iso(item.checked_at),
                "check_http_status": item.check_http_status,
                "check_sha256": item.check_sha256,
                "added_by": _user(item.added_by_user_id),
                "added_at": _iso(item.added_at),
                "submitted_at": _iso(item.submitted_at),
                "reviewed_by": _user(item.reviewed_by_user_id),
                "reviewed_at": _iso(item.reviewed_at),
                "review_note": item.review_note,
                "development_review": item.development_review,
            }
        )

    # Citations, and the observations they rest on.
    change_ids = [c.change_record_id for c in citations if c.change_record_id is not None]
    change_observations = (
        dict(
            db.execute(
                select(ChangeRecord.id, ChangeRecord.observation_id).where(
                    ChangeRecord.id.in_(change_ids)
                )
            ).all()
        )
        if change_ids
        else {}
    )
    for c in citations:
        observation_id = c.observation_id
        if c.change_record_id is not None:
            observation_id = change_observations.get(c.change_record_id)
        if observation_id is not None:
            bundle.observation_ids.add(observation_id)
        if c.change_set_id is not None:
            bundle.change_set_ids.add(c.change_set_id)
        absent = None
        if c.evidence_item_id is not None and c.evidence_item_id not in included:
            absent = "restricted"
        bundle.citations.append(
            {
                "assessment_id": c.assessment_id,
                "citation_id": c.id,
                "kind": c.kind,
                "evidence_item_id": c.evidence_item_id,
                "observation_id": observation_id,
                "change_record_id": c.change_record_id,
                "change_set_id": c.change_set_id,
                "snapshot": json.dumps(c.snapshot, sort_keys=True, separators=(",", ":"))
                if c.snapshot is not None
                else None,
                "digest": c.digest,
                "rationale": c.rationale,
                "cited_at": _iso(c.cited_at),
                "included": absent is None,
                "absent_reason": absent,
            }
        )
    return bundle


def mark_change_sets(bundle: Bundle, exported: set[int] | None) -> None:
    """Citations of change sets the export does not carry are marked absent. ``exported`` is
    the change sets the export holds, or None when it holds none."""
    for row in bundle.citations:
        if row["change_set_id"] is not None and row["change_set_id"] not in (exported or set()):
            row["included"] = False
            row["absent_reason"] = "change_set_not_exported"


def gap_rows(report: Any) -> list[dict[str, Any]]:
    """``evidence_gaps.csv`` from an evidence gaps report (``baluarte.evidence.gaps``)."""
    return [
        {
            "framework": report.framework,
            "framework_version": report.version,
            "control_id": c.control_id,
            "title": c.title,
            "automated_status": c.status,
            "gaps": ";".join(c.gaps),
            "reasons": ";".join(c.reasons),
            "accepted_items": c.accepted_items,
            "fresh_items": c.fresh_items,
            "collected_results": c.collected_results,
            "assessment_id": c.assessment_id,
            "conclusion": c.conclusion,
        }
        for c in report.controls
    ]
