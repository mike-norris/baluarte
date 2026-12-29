"""The sandbox seed (roadmap M20.2, docs/SANDBOX.md): fictional providers read by the real
collection jobs, evaluated by the rule engine, and what the personas decided, through the API."""

from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session
from test_github_rules import outcomes as rule_outcomes
from test_settings_store import write_key

from baluarte import sandbox
from baluarte.controls import reviews
from baluarte.db.models import (
    AuditEvent,
    ChangeRecord,
    CollectionJob,
    ControlAssessment,
    CostAdjustment,
    CostClassification,
    EvidenceItem,
    Finding,
    GitLabFixCheck,
    GitLabProject,
    LabelMapVersion,
    OwnControl,
    PeriodClose,
    Person,
    PlanBudget,
    PlanItem,
    PolicyException,
    RegisterIssue,
    Team,
    TemplateChangeSet,
    TimeEntry,
    Timesheet,
)
from baluarte.finance import labels, work_items
from baluarte.policy.changes import Actor
from baluarte.sandbox import collect as sandbox_collect
from baluarte.sandbox.seed import run_jobs, seed
from baluarte.settings import ConfigurationError
from baluarte.timecapture import gitlab_fixes

# The start of today: deadlines and timesheets are checked against the real date.
NOW = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)


@pytest.fixture
def sandbox_db(migrated_engine: Engine, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Engine:
    monkeypatch.setenv("BALUARTE_SANDBOX", "true")
    monkeypatch.delenv("BALUARTE_PUBLIC_URL", raising=False)
    key = tmp_path / "secret-key"
    write_key(key)
    monkeypatch.setenv("BALUARTE_SECRET_KEY_FILE", str(key))
    monkeypatch.delenv("BALUARTE_SECRET_KEY_PREVIOUS_FILE", raising=False)
    with Session(migrated_engine) as db:
        sandbox.mark_sandbox(db)
        db.commit()
    return migrated_engine


def count(db: Session, model: type, *where: object) -> int:
    return int(db.scalar(select(func.count()).select_from(model).where(*where)) or 0)


@pytest.mark.db
def test_the_seed_tells_a_whole_governance_story(sandbox_db: Engine) -> None:
    seeded = seed(sandbox_db, NOW)
    assert seeded is not None
    # Every request the collectors sent was answered, and every job finished.
    assert seeded.unanswered == []
    with Session(sandbox_db) as db:
        assert (
            db.execute(
                select(CollectionJob.kind, CollectionJob.error).where(
                    CollectionJob.state != "succeeded"
                )
            ).all()
            == []
        )
        # 8 GitLab projects, 3 GitHub repositories, 3 Bitbucket repositories.
        assert count(db, GitLabProject) == 14
        states = dict(db.execute(select(Finding.state, func.count()).group_by(Finding.state)).all())
        assert states["open"] >= 10 and states["excepted"] == 2
        open_findings = db.scalars(select(Finding).where(Finding.state == "open")).all()
        assert all(f.owner_user_id is not None for f in open_findings)
        assert sum(f.due_on == seeded.due_today for f in open_findings) == 1
        kinds = dict(
            db.execute(select(ChangeRecord.kind, func.count()).group_by(ChangeRecord.kind)).all()
        )
        assert kinds["merge_request"] >= 15 and kinds["direct_push"] == 2
        assert count(db, RegisterIssue) >= 9
        assert count(db, PolicyException, PolicyException.state == "approved") == 2
        assert sorted(db.scalars(select(EvidenceItem.state))) == ["accepted", "submitted"]
        assert sorted(db.scalars(select(ControlAssessment.state))) == ["approved", "submitted"]
        assert (
            db.scalar(
                select(func.count(ControlAssessment.id)).where(
                    ControlAssessment.own_control_id.is_not(None)
                )
            )
            == 1
        )
        assert db.scalars(select(TemplateChangeSet.state)).all() == ["proposed"]
    # Bitbucket (M31.5): a Free workspace, so approval counts are unsupported.
    judged = {
        (path.rsplit("/", 1)[-1], rule): row.outcome
        for (path, rule), row in rule_outcomes(sandbox_db, seeded.bitbucket_id).items()
    }
    assert {rule for (_, rule), outcome in judged.items() if outcome == "unsupported"} == {
        "two-approvals"
    }
    assert {key for key, outcome in judged.items() if outcome == "fail"} == {
        ("brand-site", "private-repositories"),
        ("brand-site", "protected-default-branch"),
        ("ops-scripts", "protected-default-branch"),
        ("ops-scripts", "few-admins"),
        ("ops-scripts", "reviewed-changes"),
        ("ops-scripts", "green-pipelines"),
    }
    with Session(sandbox_db) as db:
        # Control reviews (M28.5): CM-01 missed its last quarter, AC-03's owner reports a problem.
        keys = dict(db.execute(select(OwnControl.key, OwnControl.id)).all())
        cm01 = reviews.standing(db, keys["CM-01"], seeded.due_today)
        ac03 = reviews.standing(db, keys["AC-03"], seeded.due_today)
        assert cm01.unit == "quarterly" and len(cm01.overdue) == 1 and cm01.problem is None
        assert len(cm01.reviews) >= 2 and cm01.due is not None
        assert any(r.created_at.date() > r.period_end for r in cm01.reviews)
        assert ac03.unit == "monthly" and ac03.overdue == [] and ac03.problem is not None
        hr02 = reviews.standing(db, keys["HR-02"], seeded.due_today)
        assert hr02.accountable_user_id is None and hr02.periods == []  # no one to ask
        # Decisions were made by the personas, through the API.
        actors = set(
            db.scalars(select(AuditEvent.actor).where(AuditEvent.action.like("%approved%")))
        )
        assert actors and all(actor.startswith("user:") for actor in actors)
        # People and money (M20.3).
        assert count(db, Person) == 12
        assert count(db, TimeEntry) > 500  # the engineers' time logged in GitLab
        sheets = dict(
            db.execute(select(Timesheet.state, func.count()).group_by(Timesheet.state)).all()
        )
        assert sheets["approved"] > 50 and sheets["submitted"] == 1
        assert sheets["rejected"] == 1 and sheets.get("superseded", 0) >= 1
        assert count(db, PeriodClose) == 2
        assert count(db, CostAdjustment) >= 1
        classes = dict(
            db.execute(
                select(CostClassification.state, func.count()).group_by(CostClassification.state)
            ).all()
        )
        assert classes == {"approved": 4, "proposed": 1}
        assert count(db, PlanItem) == 7 and count(db, Team) == 3 and count(db, PlanBudget) == 1
        # The label map (M29.5): Fran proposed it, Riley approved it.
        version = db.scalars(select(LabelMapVersion)).one()
        assert version.state == "approved"
        assert version.proposed_by_user_id != version.decided_by_user_id
        today = NOW.date()
        mapped = work_items.as_map(work_items.entries(db, [version.id])[version.id])
        covered = labels.coverage(db, mapped, version.effective_from, today)
        assert covered.item_minutes > 0 and covered.unused == ["migration"]
        sources = {f.reference: f.source for f in covered.items + covered.epics}
        assert sources.get("tidewater/platform/api#205") == "conflict"
        assert sources.get("tidewater/platform&4") == "epic_unclassified"
        # Merge requests' own labels are read too, whichever source recorded their time.
        assert "not_read" not in sources.values()
        # Omar's time lives in GitLab: Morgan asked for a correction, a week is missing, and an
        # issue of theirs has no finance label.
        omar = db.scalars(select(Person).where(Person.display_name == "Omar Haddad")).one()
        listed = gitlab_fixes.fixes(db, omar, today)
        assert {f.kind for f in listed} == {"correction", "missing_time", "label"}
        assert listed[0].requested_by == "Morgan Lee"
        by = Actor(user_id=omar.user_id, actor=f"user:{omar.user_id}")
        for fix in listed:
            gitlab_fixes.mark_done(db, omar, fix.key, by)
        db.commit()
        assert {f.state for f in gitlab_fixes.fixes(db, omar, today)} == {"checking"}
    # The sandbox makes each change in its GitLab; the next collection confirms them.
    run_jobs(sandbox_db, sandbox_collect.handlers())
    with Session(sandbox_db) as db:
        omar = db.get_one(Person, omar.id)
        assert gitlab_fixes.fixes(db, omar, today) == []
        outcomes = db.scalars(select(GitLabFixCheck.outcome)).all()
        assert outcomes and set(outcomes) == {"confirmed"}
    # Seeding again leaves it as it is.
    assert seed(sandbox_db, NOW) is None


@pytest.mark.db
def test_only_a_sandbox_is_seeded(migrated_engine: Engine, monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(ConfigurationError):
        seed(migrated_engine, NOW)
    monkeypatch.setenv("BALUARTE_SANDBOX", "true")
    with pytest.raises(RuntimeError, match="marked"):
        seed(migrated_engine, NOW)
