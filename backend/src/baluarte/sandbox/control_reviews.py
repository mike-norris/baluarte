"""Control review history for the sandbox (M28.5, docs/CONTROL_REVIEWS.md).

Reviews are scheduled from approval, so CM-01 and AC-03 are written as approved months ago and
their past reviews with their own dates. Rows are only inserted, as the append-only triggers
require, each with the audit event the application would have recorded."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from baluarte import audit
from baluarte.controls import reviews
from baluarte.controls.own import version_details
from baluarte.db.models import OwnControl, OwnControlReview, OwnControlVersion
from baluarte.organization import fiscal_history

# Three full quarters of history.
HISTORY_DAYS = 280
PROBLEM = (
    "Two payments repositories were public for a week after a migration; both are private again."
)


@dataclass(frozen=True)
class _Control:
    key: str
    name: str
    owner: str
    accountable: str
    frequency: str
    rule_types: tuple[str, ...]
    framework_controls: tuple[tuple[str, str], ...]
    justification: str


CONTROLS = (
    _Control(
        key="CM-01",
        name="Code changes are reviewed before release",
        owner="Head of Engineering",
        accountable="alex",
        frequency="quarterly",
        rule_types=("gitlab.change.reviewed", "gitlab.branch.default_protected"),
        framework_controls=(("soc2", "CC8.1"), ("iso27001", "A.8.32")),
        justification="Our change policy: every change is reviewed and lands through a "
        "protected default branch.",
    ),
    _Control(
        key="AC-03",
        name="Source code is visible only to its team",
        owner="Platform lead",
        accountable="morgan",
        frequency="monthly",
        rule_types=("gitlab.project.visibility",),
        framework_controls=(("soc2", "CC6.1"), ("iso27001", "A.8.4")),
        justification="Repositories are private or internal unless the CTO approves.",
    ),
)


def _at(day: date, hour: int = 10) -> datetime:
    return datetime.combine(day, time(hour), UTC)


def controls(engine: Engine, user_ids: Mapping[str, int], today: date) -> None:
    """CM-01 and AC-03, approved by Jordan Ellis ``HISTORY_DAYS`` ago."""
    approved = _at(today - timedelta(days=HISTORY_DAYS), 9)
    jordan = user_ids["jordan"]
    with Session(engine) as db:
        for spec in CONTROLS:
            owned = OwnControl(key=spec.key, created_at=approved)
            db.add(owned)
            db.flush()
            row = OwnControlVersion(
                control_id=owned.id,
                version=1,
                name=spec.name,
                owner=spec.owner,
                accountable_user_id=user_ids[spec.accountable],
                frequency=spec.frequency,
                rule_types=list(spec.rule_types),
                framework_controls=[list(pair) for pair in spec.framework_controls],
                justification=spec.justification,
                state="active",
                review_required=False,
                self_approved=True,
                proposed_by=f"user:{jordan}",
                proposed_by_user_id=jordan,
                decided_by=f"user:{jordan}",
                decided_by_user_id=jordan,
                decided_at=approved,
                created_at=approved,
            )
            db.add(row)
            db.flush()
            audit.record(
                db,
                actor=f"user:{jordan}",
                action="own_control.changed",
                resource_type="own_control",
                resource_id=str(owned.id),
                details={
                    **version_details(row, owned.key),
                    "state": row.state,
                    "changes_met": True,
                    "self_approved": True,
                    "sandbox_history": approved.date().isoformat(),
                },
            )
        db.commit()


def _review(
    db: Session,
    version: OwnControlVersion,
    owned: OwnControl,
    period: reviews.Period,
    on: date,
    outcome: reviews.Outcome,
    note: str | None = None,
) -> None:
    user_id = version.accountable_user_id
    row = OwnControlReview(
        control_id=owned.id,
        own_control_version_id=version.id,
        period_start=period.start,
        period_end=period.end,
        outcome=outcome,
        note=note,
        reviewed_by=f"user:{user_id}",
        reviewed_by_user_id=user_id,
        created_at=_at(on),
    )
    db.add(row)
    db.flush()
    audit.record(
        db,
        actor=f"user:{user_id}",
        action="own_control.reviewed",
        resource_type="own_control",
        resource_id=str(owned.id),
        details={
            "key": owned.key,
            "version": version.version,
            "period_start": period.start.isoformat(),
            "period_end": period.end.isoformat(),
            "outcome": outcome,
            "late": on > period.end,
            "evidence_item_ids": [],
            "sandbox_history": on.isoformat(),
        },
    )


def history(engine: Engine, today: date) -> None:
    """Past reviews: CM-01 every quarter but the last (one done late), AC-03 every month with
    the latest saying it does not work."""
    with Session(engine) as db:
        calendar = fiscal_history(db)
        for key in ("CM-01", "AC-03"):
            owned = db.scalars(select(OwnControl).where(OwnControl.key == key)).one()
            versions = list(
                db.scalars(
                    select(OwnControlVersion).where(OwnControlVersion.control_id == owned.id)
                )
            )
            ended = [
                period
                for period in reviews.schedule(reviews.control_terms(versions), today, calendar)
                if period.end < today
            ]
            version = versions[-1]
            if key == "CM-01":
                # The first quarter is reviewed a week late and the last is missed.
                for index, period in enumerate(ended[:-1]):
                    on = period.end + timedelta(days=7) if index == 0 else period.end
                    _review(db, version, owned, period, on, "works")
            else:
                for period in ended[:-1]:
                    on = max(period.start, period.end - timedelta(days=2))
                    _review(db, version, owned, period, on, "works")
                last = ended[-1]
                on = max(last.start, last.end - timedelta(days=1))
                _review(db, version, owned, last, on, "does_not_work", PROBLEM)
        db.commit()
