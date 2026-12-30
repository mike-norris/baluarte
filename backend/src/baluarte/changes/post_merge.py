"""Post-merge reviews (M32.3, ADR-0035): a compensating control for plans that cannot require
approval before a merge.

The reviewer must not be the change's author or merger, judged by the provider usernames linked
to the reviewer's person on the change's connection (M16). Provider APIs do not name committers
by username, so other committers are not checked. Reviews are append-only and digested, so a
result that counts one can be rebuilt and verified like any change observation.
"""

from collections.abc import Mapping, Sequence
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from baluarte.audit import details_digest
from baluarte.db.models import (
    MAX_POST_MERGE_NOTE,
    ChangeRecord,
    Observation,
    Person,
    PersonIdentity,
    PostMergeReview,
)
from baluarte.policy.evaluation.engine import ChangeEntry

REVIEWABLE_KINDS = ("merge_request", "direct_push")


class ReviewRefused(Exception):
    """The review cannot be recorded; the message says why."""


def digest_of(
    change_record_id: int,
    reviewer_user_id: int,
    reviewer_usernames: Sequence[str],
    note: str,
    reviewed_at: datetime,
) -> str:
    """Rebuilt offline from post_merge_reviews.csv by baluarte-verify-export."""
    return details_digest(
        {
            "change_record_id": change_record_id,
            "reviewer_user_id": reviewer_user_id,
            "reviewer_usernames": sorted(reviewer_usernames),
            "note": note,
            "reviewed_at": reviewed_at.astimezone(UTC).isoformat().replace("+00:00", "Z"),
        }
    )


def verified(review: PostMergeReview) -> bool:
    """Whether the stored review still matches its digest."""
    return review.digest == digest_of(
        review.change_record_id,
        review.reviewer_user_id,
        review.reviewer_usernames,
        review.note,
        review.reviewed_at,
    )


def as_fact(review: PostMergeReview) -> dict[str, Any]:
    """What a change rule judges and records about a review."""
    return {
        "id": review.id,
        "reviewer": review.reviewer,
        "reviewed_at": review.reviewed_at.astimezone(UTC).isoformat(),
        "digest": review.digest,
    }


def linked_usernames(db: Session, user_id: int, instance_id: int) -> list[str]:
    """The provider usernames an administrator linked to the user's person on a connection."""
    return sorted(
        db.scalars(
            select(PersonIdentity.username)
            .join(Person, Person.id == PersonIdentity.person_id)
            .where(
                Person.user_id == user_id,
                PersonIdentity.instance_id == instance_id,
                PersonIdentity.ended_at.is_(None),
            )
        ).all()
    )


def _involved(payload: Mapping[str, Any]) -> set[str]:
    names = (payload.get("author"), payload.get("merged_by"))
    return {name.lower() for name in names if isinstance(name, str)}


def record(
    db: Session,
    change: ChangeRecord,
    *,
    user_id: int,
    reviewer: str,
    note: str,
) -> PostMergeReview:
    """Record the user's post-merge review of a change, or raise ``ReviewRefused``."""
    note = note.strip()
    if not 1 <= len(note) <= MAX_POST_MERGE_NOTE:
        raise ReviewRefused(f"Say what you reviewed, in 1 to {MAX_POST_MERGE_NOTE} characters.")
    if change.kind not in REVIEWABLE_KINDS:
        raise ReviewRefused("Only merged changes and direct pushes are reviewed after merge.")
    existing = db.scalars(
        select(PostMergeReview).where(PostMergeReview.change_record_id == change.id)
    ).first()
    if existing is not None:
        raise ReviewRefused(
            f"{existing.reviewer} already reviewed this change on "
            f"{existing.reviewed_at.date().isoformat()}."
        )
    observation = db.get(Observation, change.observation_id)
    payload = observation.payload if observation is not None else None
    if not isinstance(payload, dict) or not isinstance(payload.get("author"), str):
        raise ReviewRefused(
            "The change's author is not recorded, so an independent review cannot be shown."
        )
    usernames = linked_usernames(db, user_id, change.instance_id)
    clash = sorted(_involved(payload) & {name.lower() for name in usernames})
    if clash:
        raise ReviewRefused(
            f"You authored or merged this change (as {', '.join(clash)}), so your review would "
            "not be independent."
        )
    reviewed_at = datetime.now(UTC)
    review = PostMergeReview(
        instance_id=change.instance_id,
        project_id=change.project_id,
        change_record_id=change.id,
        reviewer=reviewer,
        reviewer_user_id=user_id,
        reviewer_usernames=usernames,
        note=note,
        reviewed_at=reviewed_at,
        digest=digest_of(change.id, user_id, usernames, note, reviewed_at),
    )
    db.add(review)
    db.flush()
    return review


def reviews_for(db: Session, change_ids: Sequence[int]) -> dict[int, PostMergeReview]:
    """The post-merge review of each change that has one, by change ID."""
    if not change_ids:
        return {}
    rows = db.scalars(
        select(PostMergeReview).where(PostMergeReview.change_record_id.in_(change_ids))
    ).all()
    return {row.change_record_id: row for row in rows}


def with_reviews(
    db: Session, entries: Sequence[ChangeEntry], as_of: datetime
) -> tuple[ChangeEntry, ...]:
    """The entries, each with its post-merge review if recorded by ``as_of`` and still matching
    its digest."""
    found = reviews_for(db, [entry.change_id for entry in entries])
    return tuple(
        replace(entry, review=as_fact(review))
        if (review := found.get(entry.change_id)) is not None
        and review.reviewed_at <= as_of
        and verified(review)
        else entry
        for entry in entries
    )
