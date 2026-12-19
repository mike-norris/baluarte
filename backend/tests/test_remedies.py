from datetime import UTC, date, datetime
from typing import Any

from baluarte.remedies import Facts, message, remedy, requests, who_text

GITLAB = "https://gitlab.example.test"


def facts(
    rule_type: str,
    *,
    finding_id: int = 1,
    project: str = "acme/web",
    outcome: str = "fail",
    expected: Any = None,
    observed: Any = None,
    severity: str = "high",
    provider: str = "gitlab",
    state: str = "active",
    newest_failure: datetime | None = None,
) -> Facts:
    return Facts(
        finding_id=finding_id,
        severity=severity,
        rule_type=rule_type,
        outcome=outcome,
        reason="Reason from the evaluation.",
        expected=expected or {},
        observed=observed,
        provider=provider,
        base_url=GITLAB if provider == "gitlab" else "https://github.com/acme",
        project_path=project,
        project_state=state,
        newest_failure=newest_failure,
    )


def two_factor(finding_id: int, project: str, enforced_by: str = "instance") -> Facts:
    return facts(
        "gitlab.group.two_factor_required",
        finding_id=finding_id,
        project=project,
        expected={"max_grace_hours": 48},
        observed={"enforced_by": enforced_by, "groups": []},
    )


def test_an_instance_setting_is_one_request_for_every_project() -> None:
    (request,) = requests([two_factor(1, "acme/web"), two_factor(2, "acme/api")])

    assert request.who == "instance_admin"
    assert request.kind == "setting"
    assert request.finding_count == 2
    assert "48 hours or less" in request.change
    (place,) = request.places
    assert place.url == f"{GITLAB}/admin/application_settings/general#js-signin-settings"


def test_a_group_two_factor_change_goes_to_the_top_group_owner() -> None:
    found = remedy(two_factor(1, "acme/team/web", enforced_by="none"))

    assert found is not None
    assert (found.who, found.who_scope) == ("group_owner", "acme")
    assert found.url == f"{GITLAB}/groups/acme/-/edit"


def test_github_two_factor_goes_to_the_organization_owner() -> None:
    found = remedy(facts("gitlab.group.two_factor_required", provider="github"))

    assert found is not None
    assert found.who == "organization_owner"
    assert found.url == "https://github.com/organizations/acme/settings/security"


def test_the_same_approval_change_on_several_projects_is_one_request() -> None:
    expected = {"min_approvals": 1, "forbid_author_approval": True}
    (request,) = requests(
        [
            facts("gitlab.project.merge_request_approvals", finding_id=1, expected=expected),
            facts(
                "gitlab.project.merge_request_approvals",
                finding_id=2,
                project="acme/api",
                expected=expected,
            ),
        ]
    )

    assert request.change.startswith("Require 1 approval on every merge request")
    assert "stop authors approving their own" in request.change
    assert [place.label for place in request.places] == ["acme/api", "acme/web"]
    # Several projects: the request names the role, not one project.
    assert (request.who, request.who_scope) == ("project_maintainer", "")


def test_security_policies_are_requested_from_the_group_policy_project() -> None:
    scans = facts(
        "gitlab.security_policy.scan_execution",
        expected={"scans": ["secret_detection", "sast"]},
    )
    approval = facts("gitlab.security_policy.approval", expected={"min_approvals": 1})

    found_scans, found_approval = remedy(scans), remedy(approval)

    assert found_scans is not None and found_approval is not None
    assert found_scans.who == "policy_project_maintainer"
    assert "secret detection and SAST" in found_scans.change
    assert found_scans.url == f"{GITLAB}/groups/acme/-/security/policies"
    assert "requires 1 approval on every merge request" in found_approval.change
    assert found_scans.key != found_approval.key


def test_privileged_members_inherited_from_one_group_are_one_request() -> None:
    observed = {"privileged": [{"username": "a"}, {"username": "b"}], "inactive": []}
    rows = [
        facts(
            "gitlab.project.privileged_members",
            finding_id=n,
            project=f"acme/data/p{n}",
            expected={"max_privileged": 1},
            observed=observed,
        )
        for n in (1, 2)
    ]

    (request,) = requests(rows)

    assert (request.who, request.who_scope) == ("group_owner", "acme/data")
    assert request.change == "Reduce Maintainer or Owner access to 1 person or fewer"
    assert request.places[0].detail == "Maintainer or Owner today: a, b."


def test_past_activity_clears_when_the_newest_failure_leaves_the_window() -> None:
    found = remedy(
        facts(
            "gitlab.change.reviewed",
            expected={"window_days": 90},
            newest_failure=datetime(2026, 12, 1, 15, tzinfo=UTC),
        )
    )

    assert found is not None
    assert found.kind == "past_activity"
    assert found.clears_on == date(2027, 3, 2)
    assert found.detail is not None and found.detail.startswith("To stop new ones")


def test_a_request_clears_on_its_latest_place() -> None:
    rows = [
        facts(
            "gitlab.change.reviewed",
            finding_id=n,
            project=f"acme/p{n}",
            expected={"window_days": 90},
            newest_failure=datetime(2026, 12, day, tzinfo=UTC),
        )
        for n, day in ((1, 1), (2, 10))
    ]

    (request,) = requests(rows)

    assert request.clears_on == date(2027, 3, 11)
    assert [place.clears_on for place in request.places] == [date(2027, 3, 2), date(2027, 3, 11)]


def test_baluarte_can_fix_visibility_and_branch_protection() -> None:
    visibility = remedy(facts("gitlab.project.visibility", expected={"allowed": ["private"]}))
    protection = remedy(facts("gitlab.branch.default_protected"))

    assert visibility is not None and visibility.baluarte_fix
    assert visibility.change == "Set visibility to private"
    assert protection is not None and protection.baluarte_fix


def test_missing_projects_are_not_a_problem_and_other_unknowns_ask_for_nothing() -> None:
    missing = remedy(facts("gitlab.project.visibility", outcome="unknown", state="missing"))
    unread = remedy(facts("gitlab.project.visibility", outcome="unknown"))

    assert missing is not None
    assert (missing.kind, missing.who, missing.url) == ("not_a_problem", "nobody", None)
    assert unread is None


def test_requests_put_settings_first_then_the_worst_and_largest() -> None:
    rows = [
        facts(
            "gitlab.change.reviewed",
            finding_id=1,
            expected={"window_days": 90},
            severity="critical",
        ),
        two_factor(2, "acme/web"),
        facts("gitlab.branch.default_protected", finding_id=3, severity="medium"),
        facts("gitlab.project.visibility", finding_id=4, outcome="unknown", state="missing"),
    ]

    assert [request.kind for request in requests(rows)] == [
        "setting",
        "setting",
        "past_activity",
        "not_a_problem",
    ]
    assert requests(rows)[0].severity == "high"


def test_an_unknown_rule_type_is_worded_by_its_evaluation() -> None:
    found = remedy(facts("gitlab.release.follows_practice"))

    assert found is not None
    assert found.change == "Reason from the evaluation."
    assert found.url == f"{GITLAB}/acme/web"


def test_who_is_named_by_role_and_scope() -> None:
    assert who_text("group_owner", "acme") == "An owner of group acme"
    assert who_text("project_maintainer", "") == "A maintainer of each project"
    assert who_text("instance_admin", GITLAB) == "A GitLab instance administrator"


def test_a_message_says_what_who_why_and_where() -> None:
    (request,) = requests([two_factor(1, "acme/web"), two_factor(2, "acme/api")])

    subject, body = message(request, "https://baluarte.example.test")

    assert subject == request.change
    assert body.splitlines()[:4] == [
        request.change,
        "",
        "Who: A GitLab instance administrator.",
        "Why: 2 open compliance findings (high severity) clear once this is done.",
    ]
    assert (
        "https://baluarte.example.test/findings/1, https://baluarte.example.test/findings/2" in body
    )
    assert body.endswith("Sent from Baluarte: https://baluarte.example.test/changes-to-request")


def test_a_past_activity_message_says_when_it_clears() -> None:
    newest = datetime(2026, 12, 1, tzinfo=UTC)
    (request,) = requests(
        [facts("gitlab.change.reviewed", expected={"window_days": 90}, newest_failure=newest)]
    )

    _, body = message(request, None)

    assert "cannot be undone; they clear by themselves on 2 Mar 2027." in body
    assert "  Finding: #1" in body
    assert body.endswith("Sent from Baluarte.")
