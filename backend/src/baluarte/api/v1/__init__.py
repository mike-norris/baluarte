"""Version 1 of the HTTP API, mounted at /api/v1.

Deny by default: routers included in ``protected`` require a signed-in session. Only probes and
the sign-in endpoints are public.
"""

from fastapi import APIRouter, Depends

from baluarte.api.v1 import (
    accounts,
    assessments,
    attention,
    audit_events,
    audit_shipping,
    auth,
    change_requests,
    change_sets,
    changes,
    check_in,
    classifications,
    compliance,
    connections,
    control_reviews,
    controls,
    costs,
    evaluations,
    evidence_calendar,
    evidence_gaps,
    evidence_items,
    exceptions,
    exports,
    finance,
    frameworks,
    github_auth,
    gitlab,
    gitlab_fixes,
    health,
    issue_plans,
    jobs,
    label_maps,
    labels,
    local_auth,
    manager,
    mfa,
    notifications,
    observations,
    organization,
    own_controls,
    people,
    periods,
    policies,
    policy_assignments,
    policy_changes,
    portfolio,
    ready,
    reconciliation,
    register,
    register_exports,
    register_mappings,
    release_exports,
    release_practices,
    remediation,
    reports,
    reviews,
    sandbox,
    scope,
    security_policies,
    system,
    tags,
    template_drift,
    templates,
    time,
    time_calendars,
    time_records,
    timesheets,
    waiting,
    webhooks,
    work_items,
    workspaces,
)
from baluarte.auth.dependencies import current_principal

public = APIRouter()
public.include_router(health.router)
public.include_router(ready.router)
# Everything but the probes waits until the deployment and its database agree on
# whether this is the sandbox (docs/SANDBOX.md).
gated = APIRouter(dependencies=[Depends(sandbox.environment_open)])
gated.include_router(auth.public_router)
gated.include_router(local_auth.public_router)
gated.include_router(github_auth.public_router)
gated.include_router(sandbox.router)
gated.include_router(webhooks.router, dependencies=[Depends(sandbox.not_in_sandbox)])
public.include_router(gated)

protected = APIRouter(
    # The session first, so an anonymous request is always told 401.
    dependencies=[Depends(current_principal), Depends(sandbox.environment_open)],
    responses={
        401: {"description": "No valid session"},
        403: {"description": "Missing permission, or CSRF check failed on a state change"},
        503: {"description": "Authentication or the database is not configured"},
    },
)
protected.include_router(auth.router)
protected.include_router(local_auth.router)
protected.include_router(accounts.router)
protected.include_router(attention.router)
protected.include_router(jobs.router)
protected.include_router(audit_events.router)
protected.include_router(system.router)
protected.include_router(check_in.router)
protected.include_router(audit_shipping.router)
protected.include_router(
    connections.router,
    dependencies=[Depends(sandbox.reading_only_in_sandbox("Connections and collection"))],
)
protected.include_router(register.router)
protected.include_router(register_mappings.router)
protected.include_router(register_exports.router)
protected.include_router(workspaces.router)
protected.include_router(notifications.router)
protected.include_router(mfa.router)
protected.include_router(
    gitlab.router,
    dependencies=[Depends(sandbox.reading_only_in_sandbox("Collection and diagnostics"))],
)
protected.include_router(scope.router)
protected.include_router(security_policies.router)
protected.include_router(observations.router)
protected.include_router(policies.router)
protected.include_router(policy_assignments.router)
protected.include_router(policy_changes.router)
protected.include_router(evaluations.router)
protected.include_router(change_requests.router)
protected.include_router(changes.router)
protected.include_router(exceptions.router)
protected.include_router(exports.router)
protected.include_router(remediation.router)
protected.include_router(compliance.router)
protected.include_router(controls.router)
protected.include_router(own_controls.router)
protected.include_router(control_reviews.router)
protected.include_router(evidence_calendar.router)
protected.include_router(frameworks.router)
protected.include_router(evidence_items.router)
protected.include_router(assessments.router)
protected.include_router(evidence_gaps.router)
protected.include_router(labels.router)
protected.include_router(manager.router)
protected.include_router(people.router)
protected.include_router(time_calendars.router)
protected.include_router(time_records.router)
protected.include_router(gitlab_fixes.router)
protected.include_router(timesheets.router)
protected.include_router(finance.router)
protected.include_router(classifications.router)
protected.include_router(label_maps.router)
protected.include_router(costs.router)
protected.include_router(periods.router)
protected.include_router(reconciliation.router)
protected.include_router(portfolio.router)
protected.include_router(tags.router)
protected.include_router(time.router)
protected.include_router(issue_plans.router)
protected.include_router(reviews.router)
protected.include_router(waiting.router)
protected.include_router(work_items.router)
protected.include_router(templates.router)
protected.include_router(release_practices.router)
protected.include_router(release_exports.router)
protected.include_router(template_drift.router)
protected.include_router(change_sets.router)
protected.include_router(organization.router)
protected.include_router(reports.router)

router = APIRouter(prefix="/api/v1")
router.include_router(public)
router.include_router(protected)
