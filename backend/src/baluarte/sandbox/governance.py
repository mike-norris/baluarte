"""What the sandbox's people decided about governance (docs/SANDBOX.md).

Each step is a persona calling the API (``baluarte.sandbox.acting``), so records carry real
actors, pass the same checks and leave the same audit trail as anyone's. The change set is
proposed and never approved or applied.
"""

from datetime import date, datetime, timedelta
from typing import Any

from baluarte.sandbox.acting import Acting

TEMPLATE = """\
apiVersion: baluarte.io/v1alpha1
kind: ConfigurationTemplate
metadata:
  name: payments-repository
  description: Repositories that move money (sandbox)
spec:
  settings:
    visibility: private
    default_branch_protected: true
    merge_requests:
      min_approvals: 2
      forbid_author_approval: true
      reset_approvals_on_push: true
"""

ACCESS_REVIEW = """\
Tidewater Ledger: quarterly access review (fictional sandbox evidence)

Scope: GitLab groups tidewater/platform and tidewater/payments.
Reviewer: Morgan Lee. Approver: Alex Rivera.

- 42 accounts reviewed; 3 removed (two leavers, one contractor whose contract ended).
- Maintainer access on tidewater/payments/ledger reduced from 6 to 4 people (ticket 202).
- No shared accounts found.
"""


def register_rules(acting: Acting) -> None:
    sam = acting.as_("sam")
    for name, body in (
        ("Incidents", {"category": "engineering", "issue_types": ["incident"]}),
        (
            "Compliance activities",
            {
                "category": "engineering",
                "labels": [
                    "compliance::access-review",
                    "compliance::dr-test",
                    "compliance::sod",
                ],
            },
        ),
        ("Change requests", {"category": "engineering", "labels": ["change-request"]}),
    ):
        sam.call("POST", "/register/rules", {"name": name, **body})


def _open_findings(acting: Acting, connection: int) -> list[dict[str, Any]]:
    return list(acting.get("/findings", connection=connection, state="open", limit=200)["items"])


def manager_space(acting: Acting, connection: int) -> None:
    """Morgan manages the whole Tidewater group."""
    acting.as_("alex").call(
        "POST",
        "/manager/scopes",
        {"user_id": acting.user_ids["morgan"], "group_gitlab_ids": [10]},
        connection=connection,
    )


def finding_owners(acting: Acting, gitlab: int, github: int, today: date) -> None:
    """Owners for every open finding: Morgan for the GitLab groups, Alex (who administers the
    GitHub organization) for its repositories. The first GitLab one is due today."""
    manager_space(acting, gitlab)
    owners = [acting.user_ids["alex"], acting.user_ids["morgan"], acting.user_ids["dana"]]
    for persona, connection in (("morgan", gitlab), ("alex", github)):
        person = acting.as_(persona)
        findings = sorted(_open_findings(person, connection), key=lambda f: f["id"])
        for index, finding in enumerate(findings):
            body: dict[str, Any] = {
                "owner_user_id": owners[index % len(owners)],
                "reason": "Assigned at the weekly risk review",
            }
            if index == 0 and connection == gitlab:
                # Deadlines start today at the earliest, so this one is overdue from tomorrow.
                body["due_on"] = today.isoformat()
                body["reason"] = "Agreed with the payments team: fix by today"
            person.call("PUT", f"/findings/{finding['id']}/assignment", body, connection=connection)


def exceptions(acting: Acting, connection: int, now: datetime) -> None:
    """The public storefront and docs are public by design; the docs waiver ends soon."""
    sam = acting.as_("sam")
    requested = []
    for project, days, why in (
        (
            105,
            150,
            "The storefront is the public website; its source is published on purpose. "
            "Reviewed with the security team.",
        ),
        (
            106,
            9,
            "Public product documentation. Moving to a separate docs site this quarter, after "
            "which the project becomes private.",
        ),
    ):
        requested.append(
            sam.call(
                "POST",
                "/exceptions",
                {
                    "project_gitlab_id": project,
                    "policy_name": "tidewater-baseline",
                    "rule_id": "private-projects",
                    "justification": why,
                    "expires_at": (now + timedelta(days=days)).isoformat(),
                },
                connection=connection,
            )
        )
    alex = acting.as_("alex")
    for row in requested:
        alex.call(
            "POST",
            f"/exceptions/{row['id']}/approve",
            {"note": "Accepted risk; revisit on expiry"},
            connection=connection,
        )


def evidence(acting: Acting, today: date) -> dict[str, int]:
    """An accepted access review, also for the organization's own AC-03, and change board minutes
    waiting for review, which CM-01 reaches through its mapping to SOC 2 CC8.1."""
    dana = acting.as_("dana")
    review = dana.call(
        "POST",
        "/evidence-items",
        {
            "kind": "file",
            "title": "Quarterly access review, Q3",
            "description": "Access review of the platform and payments groups.",
            "period_start": (today - timedelta(days=95)).isoformat(),
            "period_end": (today - timedelta(days=5)).isoformat(),
            "valid_until": (today + timedelta(days=85)).isoformat(),
            "controls": [
                {"framework": "soc2", "control_id": "CC6.2"},
                {"framework": "soc2", "control_id": "CC6.3"},
            ],
            "own_controls": ["AC-03"],
        },
    )
    dana.call(
        "PUT",
        f"/evidence-items/{review['id']}/file",
        content=ACCESS_REVIEW.encode(),
        params={"filename": "access-review-q3.txt"},
    )
    dana.call("POST", f"/evidence-items/{review['id']}/submit")
    change_board = dana.call(
        "POST",
        "/evidence-items",
        {
            "kind": "reference",
            "title": "Change advisory board minutes, November",
            "description": "Weekly review of production changes to the ledger and checkout.",
            "url": "https://wiki.tidewater.invalid/cab/2026-11",
            "period_start": (today - timedelta(days=33)).isoformat(),
            "period_end": (today - timedelta(days=3)).isoformat(),
            "controls": [{"framework": "soc2", "control_id": "CC8.1"}],
        },
    )
    dana.call("POST", f"/evidence-items/{change_board['id']}/submit")
    acting.as_("avery").call(
        "POST",
        f"/evidence-items/{review['id']}/accept",
        {"note": "Complete; leavers removed within the agreed time."},
    )
    return {"access_review": review["id"], "change_board": change_board["id"]}


def assessment(acting: Acting, today: date, items: dict[str, int]) -> None:
    """An approved assessment of SOC 2 CC6.2, and one of the organization's AC-03 waiting for
    review."""
    sam = acting.as_("sam")
    drafted = sam.call(
        "POST",
        "/assessments",
        {
            "framework": "soc2",
            "control_id": "CC6.2",
            "period_start": (today - timedelta(days=95)).isoformat(),
            "period_end": (today - timedelta(days=5)).isoformat(),
            "conclusion": "partially_effective",
            "narrative": (
                "Access reviews ran every quarter and removed leavers. The payments ledger "
                "still has more maintainers than the baseline allows, and one account that "
                "is blocked keeps Maintainer access; both are open findings with owners."
            ),
        },
    )
    sam.call(
        "POST",
        f"/assessments/{drafted['id']}/citations",
        {
            "kind": "evidence_item",
            "target_id": items["access_review"],
            "rationale": "The review itself, accepted by the auditor.",
        },
    )
    sam.call(
        "POST",
        f"/assessments/{drafted['id']}/citations",
        {"kind": "control_status", "rationale": "Automated results for the period."},
    )
    sam.call("POST", f"/assessments/{drafted['id']}/submit")
    acting.as_("avery").call(
        "POST",
        f"/assessments/{drafted['id']}/approve",
        {"note": "Agree: partially effective until the ledger findings close."},
    )
    sam = acting.as_("sam")
    own = sam.call(
        "POST",
        "/assessments",
        {
            "own_control": "AC-03",
            "period_start": (today - timedelta(days=95)).isoformat(),
            "period_end": (today - timedelta(days=5)).isoformat(),
            "conclusion": "partially_effective",
            "narrative": (
                "The quarterly access review covered every repository holding source code. The "
                "visibility rule still fails where a project is more open than its team; those "
                "findings have owners and deadlines."
            ),
        },
    )
    sam.call(
        "POST",
        f"/assessments/{own['id']}/citations",
        {
            "kind": "evidence_item",
            "target_id": items["access_review"],
            "rationale": "The access review linked to AC-03, accepted by the auditor.",
        },
    )
    sam.call(
        "POST",
        f"/assessments/{own['id']}/citations",
        {"kind": "control_status", "rationale": "AC-03's status from its rules."},
    )
    sam.call("POST", f"/assessments/{own['id']}/submit")


def templates(acting: Acting, connection: int) -> None:
    alex = acting.as_("alex")
    saved = alex.call("POST", "/templates", {"source_yaml": TEMPLATE})
    alex.call(
        "POST",
        "/template-assignments",
        {
            "connection_id": connection,
            "name": "payments-repository",
            "version": saved["version"],
            "target_type": "group",
            "target_id": 12,
        },
        connection=connection,
    )
    acting.as_("sam").call(
        "POST",
        "/template-change-sets",
        {
            "title": "Bring checkout in line with the payments template",
            "rationale": (
                "Checkout's default branch is unprotected and takes one approval. The payments "
                "template asks for protection and two approvals; proposed for review."
            ),
            "selection": {"projects": ["tidewater/payments/checkout"]},
            "template": f"payments-repository@{saved['version']}",
        },
        connection=connection,
    )


def own_controls(acting: Acting, today: date) -> None:
    """Tidewater Ledger's own controls, kept by Jordan: two by rules, one met outside Baluarte."""
    jordan = acting.as_("jordan")
    jordan.call(
        "POST",
        "/own-controls",
        {
            "key": "CM-01",
            "name": "Code changes are reviewed before release",
            "owner": "Head of Engineering",
            "accountable_user_id": acting.user_ids["alex"],
            "frequency": "quarterly",
            "rule_types": ["gitlab.change.reviewed", "gitlab.branch.default_protected"],
            "framework_controls": [
                {"framework": "soc2", "control_id": "CC8.1"},
                {"framework": "iso27001", "control_id": "A.8.32"},
            ],
            "justification": "Our change policy: every change is reviewed and lands through a "
            "protected default branch.",
        },
    )
    jordan.call(
        "POST",
        "/own-controls",
        {
            "key": "AC-03",
            "name": "Source code is visible only to its team",
            "owner": "Platform lead",
            "accountable_user_id": acting.user_ids["morgan"],
            "frequency": "monthly",
            "rule_types": ["gitlab.project.visibility"],
            "framework_controls": [
                {"framework": "soc2", "control_id": "CC6.1"},
                {"framework": "iso27001", "control_id": "A.8.4"},
            ],
            "justification": "Repositories are private or internal unless the CTO approves.",
        },
    )
    jordan.call(
        "POST",
        "/own-controls",
        {
            "key": "HR-02",
            "name": "Security awareness training is completed every year",
            "owner": "People team",
            "frequency": "annual",
            "status_kind": "manual",
            "evidence_ref": "HR system: training completion report (fictional)",
            "review_by": (today + timedelta(days=180)).isoformat(),
            "justification": "Training is tracked in the HR system, outside source control.",
        },
    )
