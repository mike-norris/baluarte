"""Evidence management records for an export (docs/EVIDENCE_MANAGEMENT.md).

Restricted items are included only for those who may read them, otherwise listed in
``withheld_items``. Assessments of the organization's own controls read ``framework`` "own", the
control's version and its ID. Cited observations join the export's so their digests can be
checked offline by ``baluarte-verify-export``.
"""

import json
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

from sqlalchemy import ColumnElement, and_, or_, select, tuple_
from sqlalchemy.orm import Session

from baluarte.controls import own
from baluarte.db.models import (
    AssessmentCitation,
    ChangeRecord,
    ControlAssessment,
    EvidenceItem,
    EvidenceItemControl,
    EvidenceItemOwnControl,
    FrameworkControl,
    FrameworkVersion,
    OwnControl,
    OwnControlReview,
    OwnControlReviewEvidence,
    OwnControlVersion,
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
# Control reviews (M28, docs/CONTROL_REVIEWS.md): the accountable person's attestations.
REVIEW_COLUMNS = (
    "id",
    "control_id",
    "control_title",
    "control_version",
    "period_start",
    "period_end",
    "outcome",
    "note",
    "evidence_item_ids",
    "reviewed_by",
    "reviewed_at",
    "late",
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
    "maps_to",
    "reviews_due",
    "reviews_missed",
)
OWN = "own"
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
    "A control review is the accountable person's own statement that the control works or does "
    "not; it is not checked by anyone else.",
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
    reviews: list[dict[str, Any]] = field(default_factory=list)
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
            "control_reviews": len(self.reviews),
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


def _own_rows(
    db: Session, framework: str | None, controls: Sequence[tuple[str, str]] | None
) -> list[int] | None:
    """The own controls in scope, or None for every one: those whose version in force maps to
    one of ``controls``, else to ``framework``. An empty ``controls`` means none."""
    if controls is not None and not controls:
        return []
    if framework is None and controls is None:
        return None
    wanted = set(controls or ())

    def in_scope(f: str, c: str) -> bool:
        return (f, c) in wanted if controls is not None else f == framework

    return [
        owned.id
        for owned, version in own.versions_in_force(db)
        if any(in_scope(f, c) for f, c in version.framework_controls)
    ]


def _collect_reviews(
    db: Session, bundle: Bundle, own_rows: list[int] | None, period: tuple[date, date] | None
) -> set[int]:
    """Every review of an own control in scope whose period overlaps ``period``, into
    ``bundle.reviews``; returns the evidence items they cite."""
    statement = (
        select(OwnControlReview, OwnControl.key, OwnControlVersion.name, OwnControlVersion.version)
        .join(OwnControl, OwnControl.id == OwnControlReview.control_id)
        .join(OwnControlVersion, OwnControlVersion.id == OwnControlReview.own_control_version_id)
        .where(_overlaps(OwnControlReview.period_start, OwnControlReview.period_end, period))
        .order_by(OwnControlReview.id)
    )
    if own_rows is not None:
        statement = statement.where(OwnControlReview.control_id.in_(own_rows))
    found = db.execute(statement).all()
    evidence: dict[int, list[int]] = {}
    if found:
        for review_id, item_id in db.execute(
            select(OwnControlReviewEvidence.review_id, OwnControlReviewEvidence.evidence_item_id)
            .where(OwnControlReviewEvidence.review_id.in_([row[0].id for row in found]))
            .order_by(OwnControlReviewEvidence.evidence_item_id)
        ).all():
            evidence.setdefault(review_id, []).append(item_id)
    for review, key, name, version in found:
        bundle.reviews.append(
            {
                "id": review.id,
                "control_id": key,
                "control_title": name,
                "control_version": version,
                "period_start": _iso(review.period_start),
                "period_end": _iso(review.period_end),
                "outcome": review.outcome,
                "note": review.note,
                "evidence_item_ids": ";".join(str(i) for i in evidence.get(review.id, [])),
                "reviewed_by": _user(review.reviewed_by_user_id),
                "reviewed_at": _iso(review.created_at),
                "late": review.created_at.date() > review.period_end,
            }
        )
    return {item_id for ids in evidence.values() for item_id in ids}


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
    controls, else ``framework`` to one framework, else every control; own controls are in scope
    when they map to one in scope. ``today`` dates the items' freshness."""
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
    own_rows = _own_rows(db, framework, controls)

    # Approved assessments for the period.
    framework_scope: ColumnElement[bool] = ControlAssessment.framework_control_id.is_not(None)
    if rows is not None:
        framework_scope = ControlAssessment.framework_control_id.in_(rows)
    own_scope: ColumnElement[bool] = ControlAssessment.own_control_id.is_not(None)
    if own_rows is not None:
        own_scope = ControlAssessment.own_control_id.in_(own_rows)
    approved = select(ControlAssessment).where(
        or_(framework_scope, own_scope),
        ControlAssessment.state == "approved",
        _overlaps(ControlAssessment.period_start, ControlAssessment.period_end, period),
    )
    found = list(db.scalars(approved.order_by(ControlAssessment.id)))
    labels = assessment_records.labels(db, [a.framework_control_id for a in found])
    own_labels = assessment_records.own_labels(db, [a.own_control_version_id for a in found])
    replaced = assessment_records.superseded_by(db, [a.id for a in found])
    cited = assessment_records.citations(db, [a.id for a in found])
    for a in found:
        if a.framework_control_id is not None:
            label = labels[a.framework_control_id]
            framework_id, framework_version, control_id, control_title = (
                label.framework,
                label.version,
                label.control_id,
                label.title,
            )
        elif a.own_control_version_id is not None:
            mine = own_labels[a.own_control_version_id]
            framework_id, framework_version, control_id, control_title = (
                OWN,
                str(mine.version),
                mine.key,
                mine.name,
            )
        else:
            continue
        bundle.assessments.append(
            {
                "id": a.id,
                "framework": framework_id,
                "framework_version": framework_version,
                "control_id": control_id,
                "control_title": control_title,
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

    reviewed_items = _collect_reviews(db, bundle, own_rows, period)

    # Accepted items for the period, and every item an included assessment or review cites.
    citations: list[AssessmentCitation] = [c for a in found for c in cited[a.id]]
    cited_items = {c.evidence_item_id for c in citations if c.evidence_item_id is not None}
    cited_items |= reviewed_items
    statement = select(EvidenceItem).where(
        EvidenceItem.state == "accepted",
        _overlaps(EvidenceItem.period_start, EvidenceItem.period_end, period),
    )
    if rows is not None:
        statement = statement.where(
            or_(
                EvidenceItem.id.in_(
                    select(EvidenceItemControl.evidence_item_id).where(
                        EvidenceItemControl.framework_control_id.in_(rows)
                    )
                ),
                EvidenceItem.id.in_(
                    select(EvidenceItemOwnControl.evidence_item_id).where(
                        EvidenceItemOwnControl.own_control_id.in_(own_rows or [])
                    )
                ),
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
    own_links = item_records.own_controls_of(db, [i.id for i in visible_items])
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
                "controls": ";".join(
                    [
                        *(f"{f}/{v}:{c}" for f, v, c in links.get(item.id, [])),
                        *(f"{OWN}/{v}:{key}" for key, v, _ in own_links.get(item.id, [])),
                    ]
                ),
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
            "maps_to": ";".join(c.maps_to),
            "reviews_due": c.reviews_due,
            "reviews_missed": c.reviews_missed,
        }
        for c in report.controls
    ]
