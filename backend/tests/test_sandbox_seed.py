"""The sandbox seed (roadmap M20.2, docs/SANDBOX.md): fictional providers read by the real
collection jobs, evaluated by the rule engine, and what the personas decided, through the API."""

from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session
from test_setup import write_key

from baluarte import sandbox
from baluarte.db.models import (
    AuditEvent,
    ChangeRecord,
    CollectionJob,
    ControlAssessment,
    EvidenceItem,
    Finding,
    GitLabProject,
    PolicyException,
    RegisterIssue,
    TemplateChangeSet,
)
from baluarte.sandbox.seed import seed
from baluarte.settings import ConfigurationError

NOW = datetime(2026, 12, 3, tzinfo=UTC)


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
        assert count(db, GitLabProject) == 11  # 8 GitLab projects, 3 GitHub repositories
        states = dict(db.execute(select(Finding.state, func.count()).group_by(Finding.state)).all())
        assert states["open"] >= 10 and states["excepted"] == 2
        open_findings = db.scalars(select(Finding).where(Finding.state == "open")).all()
        assert all(f.owner_user_id is not None for f in open_findings)
        assert sum(f.due_on == NOW.date() for f in open_findings) == 1
        kinds = dict(
            db.execute(select(ChangeRecord.kind, func.count()).group_by(ChangeRecord.kind)).all()
        )
        assert kinds["merge_request"] >= 15 and kinds["direct_push"] == 1
        assert count(db, RegisterIssue) >= 9
        assert count(db, PolicyException, PolicyException.state == "approved") == 2
        assert sorted(db.scalars(select(EvidenceItem.state))) == ["accepted", "submitted"]
        assert db.scalars(select(ControlAssessment.state)).all() == ["approved"]
        assert db.scalars(select(TemplateChangeSet.state)).all() == ["proposed"]
        # Decisions were made by the personas, through the API.
        actors = set(
            db.scalars(select(AuditEvent.actor).where(AuditEvent.action.like("%approved%")))
        )
        assert actors and all(actor.startswith("user:") for actor in actors)
    # Seeding again leaves it as it is.
    assert seed(sandbox_db, NOW) is None


@pytest.mark.db
def test_only_a_sandbox_is_seeded(migrated_engine: Engine, monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(ConfigurationError):
        seed(migrated_engine, NOW)
    monkeypatch.setenv("BALUARTE_SANDBOX", "true")
    with pytest.raises(RuntimeError, match="marked"):
        seed(migrated_engine, NOW)
