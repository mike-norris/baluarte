"""Engineering and security dashboards (roadmap M19.4): DORA metrics only where their source data
exists, review and pipeline rates, findings, exceptions and rule results over whole weeks; grouped
by project, team or initiative and never by person; every figure lists the items behind it."""

import os
from datetime import UTC, datetime, time, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, insert, select
from sqlalchemy.orm import Session
from test_cost_classification import world
from test_exceptions import client_as
from test_manager_space import configure_gitlab
from test_people import user
from test_policy_schema import BASELINE

from baluarte.auth.roles import Role
from baluarte.db.models import (
    AuditEvent,
    ChangeRecord,
    Evaluation,
    EvaluationRun,
    Finding,
    GitLabProject,
    Observation,
    RegisterIssue,
)
from baluarte.evidence.observations import payload_digest
from baluarte.policy.store import save_version

pytestmark = [pytest.mark.db, pytest.mark.usefixtures("project_time_recorded_before_m29_3")]

DASH = "/api/v1/reports/dashboards"


@pytest.fixture(autouse=True)
def gitlab_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    configure_gitlab(monkeypatch, tmp_path)


class Seed:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine
        with Session(engine) as db:
            self.web = db.scalars(
                select(GitLabProject).where(GitLabProject.path_with_namespace == "acme/web")
            ).one()
            self.instance_id = self.web.instance_id

    def observation(self, db: Session, payload: dict[str, Any]) -> int:
        row = Observation(
            instance_id=self.instance_id,
            project_id=self.web.id,
            source="test",
            collected_at=datetime.now(UTC),
            collection_status="ok",
            payload=payload,
            payload_digest=payload_digest(payload),
        )
        db.add(row)
        db.flush()
        return row.id

    def change(
        self,
        kind: str,
        sha: str,
        at: datetime,
        *,
        iid: int | None = None,
        deployment: int | None = None,
        review: str | None = None,
        **payload: Any,
    ) -> None:
        with Session(self.engine) as db:
            body = {"kind": kind, "sha": sha, "iid": iid, "id": deployment, **payload}
            db.add(
                ChangeRecord(
                    instance_id=self.instance_id,
                    project_id=self.web.id,
                    kind=kind,
                    iid=iid,
                    deployment_id=deployment,
                    sha=sha,
                    shas=[sha],
                    changed_at=at,
                    observation_id=self.observation(db, body),
                    outcome="unknown",
                    review_outcome=review,
                )
            )
            db.commit()


def dashboard(api: TestClient, name: str, since: Any, until: Any, **params: Any) -> Any:
    response = api.get(
        f"{DASH}/{name}", params={"since": str(since), "until": str(until), **params}
    )
    assert response.status_code == 200, response.text
    return response.json()


def metrics(group: Any) -> dict[str, Any]:
    return {m["key"]: m for m in group["metrics"]}


def test_delivery_shows_dora_metrics_only_where_their_data_exists(migrated_engine: Engine) -> None:
    w = world(migrated_engine)
    monday = w["monday"]
    since, until = monday, monday + timedelta(days=13)
    reader = client_as(migrated_engine, user(migrated_engine, "reader"), Role.ANALYST)

    empty = metrics(dashboard(reader, "delivery", since, until)["total"])
    for key in ("deployment_frequency", "lead_time", "change_failure_rate", "time_to_restore"):
        assert not empty[key]["available"] and empty[key]["value"] is None
    assert "production" in empty["deployment_frequency"]["reason"]
    assert "incident" in empty["time_to_restore"]["reason"]

    s = Seed(migrated_engine)
    t1 = datetime.combine(monday, time(10), UTC)
    a, b, c = (os.urandom(20).hex() for _ in range(3))
    ok = {"status": "ok", "pipeline_status": "success"}
    s.change(
        "merge_request",
        a,
        t1,
        iid=1,
        review="pass",
        title="Add login",
        created_at=(t1 - timedelta(days=3)).isoformat(),
        pipeline=ok,
    )
    s.change("deployment", a, t1 + timedelta(hours=2), deployment=11, environment="production")
    s.change(
        "merge_request",
        b,
        t1 + timedelta(days=1),
        iid=2,
        title='Revert "Add login"',
        created_at=(t1 + timedelta(hours=23)).isoformat(),
        pipeline={"status": "ok", "pipeline_status": "failed"},
    )
    s.change(
        "deployment", b, t1 + timedelta(days=1, hours=1), deployment=12, environment="production"
    )
    # The environment goes back to the first commit: deployment 12 is rolled back.
    s.change("deployment", a, t1 + timedelta(days=2), deployment=13, environment="production")
    s.change(
        "direct_push",
        c,
        t1 + timedelta(days=3),
        review="fail",
        title="Hotfix",
        committed_at=(t1 + timedelta(days=3)).isoformat(),
        pipeline={"status": "none"},
    )
    with Session(migrated_engine) as db:
        db.add(
            RegisterIssue(
                project_id=s.web.id,
                issue_iid=40,
                instance_id=s.instance_id,
                issue_type="incident",
                state="closed",
                title="Login down",
                opened_at=t1 + timedelta(days=1),
                closed_at=t1 + timedelta(days=1, hours=5),
                observation_id=s.observation(db, {}),
            )
        )
        db.commit()

    found = dashboard(reader, "delivery", since, until, group_by="project")
    total = metrics(found["total"])
    assert found["since"] == str(monday) and len(found["weeks"]) == 2
    assert total["deployment_frequency"]["value"] == 1.5  # three deployments in two weeks
    # !1: three days and two hours to production; !2: two hours. Deployment 13 is not first.
    assert total["lead_time"]["detail"] == {"median": 38.0, "p85": 74.0, "samples": 2.0}
    # Deployment 11's change was reverted; deployment 12 was rolled back.
    assert total["change_failure_rate"]["value"] == 66.7
    assert total["time_to_restore"]["value"] == 5.0
    assert total["review_coverage"]["value"] == 50.0
    assert total["review_coverage"]["detail"]["unknown"] == 1.0
    assert total["pipeline_pass_rate"]["value"] == 33.3  # no pipeline is a failure
    assert [g["label"] for g in found["groups"]] == ["acme/web"]
    assert found["total"]["weeks"][0]["week"] == str(monday)
    assert found["total"]["weeks"][0]["deployment_frequency"] == 3

    failures = reader.get(
        f"{DASH}/delivery/items",
        params={
            "since": str(since),
            "until": str(until),
            "metric": "change_failure_rate",
            "group_by": "project",
            "group": f"project:{s.web.id}",
        },
    ).json()["items"]
    notes = {
        i["label"].split()[-1].strip("()")[:8]: i.get("note")
        for i in failures
        if i["figure"] == "failed_deployments"
    }
    assert notes == {
        a[:8]: "its change was reverted by 'Revert \"Add login\"'",
        b[:8]: "rolled back by deployment 13 to an earlier commit",
    }
    assert len([i for i in failures if i["figure"] == "deployments"]) == 3

    # Never by person; teams and initiatives group the same items.
    by_person = {"since": str(since), "until": str(until), "group_by": "person"}
    assert reader.get(f"{DASH}/delivery", params=by_person).status_code == 422
    teams = dashboard(reader, "delivery", since, until, group_by="team")
    assert [g["label"] for g in teams["groups"]] == ["No team"]
    plans = dashboard(reader, "delivery", since, until, group_by="initiative")
    assert [g["label"] for g in plans["groups"]] == ["Unassigned"]
    with Session(migrated_engine) as db:
        assert db.scalar(
            select(AuditEvent).where(AuditEvent.resource_id == "dashboard.delivery").limit(1)
        )


def test_security_shows_findings_and_rule_results_by_week(migrated_engine: Engine) -> None:
    w = world(migrated_engine)
    monday = w["monday"]
    since, until = monday, monday + timedelta(days=6)
    s = Seed(migrated_engine)
    t1 = datetime.combine(monday, time(10), UTC)
    with Session(migrated_engine) as db:
        policy = save_version(db, BASELINE).policy
        run = EvaluationRun(
            instance_id=s.instance_id,
            status="succeeded",
            started_at=t1,
            finished_at=t1 + timedelta(minutes=1),
        )
        db.add(run)
        db.flush()
        observation = s.observation(db, {})
        evaluations = []
        for n, outcome in enumerate(("pass", "pass", "pass", "fail", "unknown")):
            evaluations.append(
                db.execute(
                    insert(Evaluation)
                    .values(
                        instance_id=s.instance_id,
                        project_id=s.web.id,
                        evaluation_run_id=run.id,
                        observation_id=observation,
                        policy_id=policy.id,
                        policy_name=policy.name,
                        rule_id=f"rule-{n}",
                        rule_type="project_visibility",
                        severity="high",
                        outcome=outcome,
                        reason="test",
                        expected={},
                        observed={} if outcome != "unknown" else None,
                        unknown_reasons=[] if outcome != "unknown" else ["no_data"],
                        source="test",
                        capability_status="supported",
                        collection_kind="projects",
                        collection_status="ok",
                        ancestry="complete",
                    )
                    .returning(Evaluation.id)
                ).scalar_one()
            )
        for severity, resolved, due in (
            ("high", None, monday),
            ("low", t1 + timedelta(days=1), None),
        ):
            db.add(
                Finding(
                    project_id=s.web.id,
                    policy_id=policy.id,
                    policy_name=policy.name,
                    rule_id=f"rule-{severity}",
                    latest_evaluation_id=evaluations[3],
                    latest_outcome="fail" if resolved is None else "pass",
                    severity=severity,
                    state="open" if resolved is None else "resolved",
                    opened_at=t1,
                    resolved_at=resolved,
                    resolution="passed" if resolved else None,
                    due_on=due,
                    due_source="default" if due else None,
                )
            )
        db.commit()

    reader = client_as(migrated_engine, user(migrated_engine, "reader"), Role.ANALYST)
    found = dashboard(reader, "security", since, until, group_by="project")
    total = metrics(found["total"])
    assert total["findings_opened"]["value"] == 2.0
    assert total["findings_opened"]["detail"]["high"] == 1.0
    assert total["findings_resolved"]["value"] == 1.0
    assert total["findings_unresolved"]["value"] == 1.0
    assert total["findings_overdue"]["value"] == 1.0
    assert total["rule_pass_rate"]["value"] == 75.0  # unknown is not judged
    assert total["exceptions_active"]["value"] == 0.0
    assert {g["framework"] for g in found["extra"]["evidence_gaps"]} == {
        "soc2",
        "iso27001",
        "nist_800_53_moderate",
    }
    assert found["extra"]["rule_coverage"]["rule_types"] > 0
    overdue = reader.get(
        f"{DASH}/security/items",
        params={"since": str(since), "until": str(until), "metric": "findings_overdue"},
    ).json()["items"]
    assert [i["severity"] for i in overdue] == ["high"]
    bad = reader.get(
        f"{DASH}/security/items",
        params={"since": str(since), "until": str(until), "metric": "salary"},
    )
    assert bad.status_code == 422
    assert (
        reader.get(
            f"{DASH}/security",
            params={"since": str(since), "until": str(monday + timedelta(days=400))},
        ).status_code
        == 422
    )


def test_the_dashboards_list_their_figures_and_formulas(migrated_engine: Engine) -> None:
    reader = client_as(migrated_engine, user(migrated_engine, "reader"), Role.ANALYST)
    listed = reader.get(DASH)
    assert listed.status_code == 200
    found = {d["name"]: {m["key"]: m for m in d["metrics"]} for d in listed.json()}
    assert set(found) == {"delivery", "security"}
    assert {"deployment_frequency", "lead_time", "change_failure_rate", "time_to_restore"} <= set(
        found["delivery"]
    )
    assert "Revert" in found["delivery"]["change_failure_rate"]["formula"]
    assert found["security"]["rule_pass_rate"]["unit"] == "percent"
