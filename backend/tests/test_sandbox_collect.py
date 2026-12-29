"""Collect again in the sandbox (M27.6, docs/SANDBOX.md): the fictional providers read as if the
people asked made each sent change, so the next evaluation marks the request done."""

from datetime import UTC, datetime

import pytest
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session
from test_change_requests_api import client_as
from test_sandbox_seed import NOW, sandbox_db  # noqa: F401  (fixture)

from baluarte.auth.roles import Role
from baluarte.db.models import ChangeRequest, CollectionJob
from baluarte.policy.evaluation.runner import EVALUATE, evaluate
from baluarte.sandbox import collect
from baluarte.sandbox.providers import FictionalGitHub, FictionalGitLab
from baluarte.sandbox.seed import acting_for, run_jobs, seed


@pytest.mark.db
def test_a_sent_request_is_done_after_collecting_again(sandbox_db: Engine) -> None:  # noqa: F811
    assert seed(sandbox_db, NOW) is not None
    acting = acting_for(sandbox_db)
    try:
        jordan = acting.as_("jordan")
        page = jordan.call("GET", "/change-requests")
        settings = [r for r in page["items"] if r["kind"] == "setting"]
        visibility = next(r for r in settings if r["change"] == "Set visibility to private")
        other = next(r for r in settings if r["key"] != visibility["key"])
        sent = jordan.call("POST", "/change-requests/saved", {"key": visibility["key"]})
        jordan.call("POST", f"/change-requests/saved/{sent['id']}/sent", {"via": "text"})
        kept = jordan.call("POST", "/change-requests/saved", {"key": other["key"]})

        queued = jordan.call("POST", "/change-requests/sandbox-collect")
        # GitLab's three scheduled kinds, GitHub's one and Bitbucket's one.
        assert len(queued["job_ids"]) == 5
        # A second press in the same minute shares the jobs.
        assert jordan.call("POST", "/change-requests/sandbox-collect") == queued
    finally:
        acting.close()

    ran = run_jobs(sandbox_db, collect.handlers() | {EVALUATE: evaluate})
    assert ran[EVALUATE] >= 1
    with Session(sandbox_db) as db:
        assert (
            db.execute(
                select(CollectionJob.kind, CollectionJob.error).where(
                    CollectionJob.state != "succeeded"
                )
            ).all()
            == []
        )
        done = db.get(ChangeRequest, sent["id"])
        assert done is not None and done.state == "done" and done.done_at is not None
        # Only sent changes are made: a request saved but not sent stays open.
        still = db.get(ChangeRequest, kept["id"])
        assert still is not None and still.state == "open"


@pytest.mark.db
def test_the_fictional_providers_make_only_sent_changes(sandbox_db: Engine) -> None:  # noqa: F811
    assert seed(sandbox_db, NOW) is not None
    with Session(sandbox_db) as db:
        gitlab, github = collect.providers(db)
        assert collect.asked_changes(db) == set()
    # Read from the day the sandbox was seeded, so seeded changes keep their dates.
    assert abs((gitlab.now - datetime.now(UTC)).total_seconds()) < 3600
    assert any(p.visibility != "private" for p in gitlab.projects.values())
    assert any(r.visibility == "public" for r in github.repos.values())


@pytest.mark.db
def test_collect_again_is_only_in_the_sandbox(migrated_engine: Engine) -> None:
    client = client_as(migrated_engine, Role.ADMIN)
    response = client.post(
        "/api/v1/change-requests/sandbox-collect", headers={"X-CSRF-Token": "csrf"}
    )
    assert response.status_code == 404


def test_each_asked_change_is_made_where_it_was_asked() -> None:
    gitlab, github = FictionalGitLab(NOW), FictionalGitHub(NOW)
    project = next(p for p in gitlab.projects.values() if p.path == "tidewater/payments/checkout")
    asked = {
        collect.Asked("gitlab", rule_type, project.gitlab_id, project.path)
        for rule_type in (
            "gitlab.project.visibility",
            "gitlab.branch.default_protected",
            "gitlab.project.merge_request_approvals",
            "gitlab.project.privileged_members",
            "gitlab.project.access_tokens",
            "gitlab.group.two_factor_required",
        )
    } | {
        collect.Asked("github", rule_type, 9003, "tidewater-ledger/status-page")
        for rule_type in ("gitlab.project.visibility", "github.repository.security_features")
    }
    collect._make_gitlab(gitlab, asked)
    collect._make_github(github, asked)
    assert (project.visibility, project.protected, project.approvals_required) == (
        "private",
        True,
        2,
    )
    assert not project.author_approval and project.reset_on_push and project.blocked == ()
    assert len(project.maintainers) <= 2 and project.token_lifetime_days == 90
    payments = {g["full_path"]: g for g in gitlab.groups}
    assert payments["tidewater/payments"]["tfa"] and payments["tidewater"]["tfa"]
    assert not payments["tidewater/web"]["tfa"]
    status_page = github.repos["status-page"]
    assert status_page.visibility == "private" and status_page.dependabot
    assert FictionalGitLab(NOW).groups[2]["tfa"] is False  # module data is never changed
