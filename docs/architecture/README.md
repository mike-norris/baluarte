# Architecture decision records

Record a decision here when it changes or establishes a foundational choice: runtime topology, data stores, external integrations, security boundaries, or deployment contracts. One decision per file, named `ADR-XXXX-short-title.md`, numbered sequentially. Do not rewrite an accepted ADR; supersede it with a new one and update the status of the old one.

| ADR | Decision | Status |
|---|---|---|
| [ADR-0001](ADR-0001-modular-monolith.md) | Modular monolith with shared API/worker image | Accepted |
| [ADR-0002](ADR-0002-postgresql-job-queue.md) | PostgreSQL as the background job queue | Accepted |
| [ADR-0003](ADR-0003-read-only-v0-1.md) | Read-only GitLab access for v0.1 | Accepted |
| [ADR-0004](ADR-0004-single-gitlab-instance.md) | One GitLab instance per deployment for v0.1 | Superseded by ADR-0013 |
| [ADR-0005](ADR-0005-no-cloud-dependency.md) | No cloud or internet dependency at runtime | Superseded in part by ADR-0033 |
| [ADR-0006](ADR-0006-server-side-oidc-sessions.md) | API is the OIDC client; sessions in PostgreSQL | Accepted |
| [ADR-0007](ADR-0007-remediation-constraints.md) | Constraints for GitLab remediation (M6) | Accepted (plans in BAL-031, applying in BAL-032 under ADR-0012) |
| [ADR-0008](ADR-0008-settings-in-the-database.md) | Settings and sealed secrets entered in the web UI; one-time setup code | Accepted; setup code replaced by ADR-0026 |
| [ADR-0009](ADR-0009-label-writes.md) | Write access to GitLab for approved label plans only | Accepted |
| [ADR-0010](ADR-0010-time-tracking-personal-data.md) | Time tracking, including time per person | Accepted |
| [ADR-0011](ADR-0011-issue-time-writes.md) | Approved issue plans for time rules on closed issues | Accepted |
| [ADR-0012](ADR-0012-remediation-writes.md) | Applying approved remediation plans with a separate write token | Accepted |
| [ADR-0013](ADR-0013-workspaces-and-connections.md) | Workspaces and several provider connections per deployment | Accepted |
| [ADR-0014](ADR-0014-provider-integrations.md) | A common provider layer for GitLab and GitHub | Accepted |
| [ADR-0015](ADR-0015-auditable-issue-register.md) | The auditable issue register: selection, visible exclusion, append-only decisions | Accepted |
| [ADR-0016](ADR-0016-configuration-templates.md) | Configuration templates: exact values for settings Baluarte reads, pinned inheritance, nearest-wins precedence, change sets | Accepted |
| [ADR-0017](ADR-0017-release-governance.md) | Release governance: declared release practices, separation of duties as GitLab records it, audit release exports | Accepted |
| [ADR-0018](ADR-0018-assessments-and-evidence.md) | Assessments and evidence management: framework versions as data, evidence items stored in the database, assessor and reviewer, finding deadlines | Accepted |
| [ADR-0019](ADR-0019-time-capture.md) | Time capture and engineering approval: people linked by administrators, one source of record per person, assigned approvers, deployment-wide periods, corrections as versions | Accepted |
| [ADR-0020](ADR-0020-labor-cost.md) | CapEx/OpEx and labor cost: a finance role, one reporting currency, engineering proposes and finance approves, most specific classification wins, monthly closing with adjustments | Accepted |
| [ADR-0021](ADR-0021-portfolio-planning.md) | Portfolio planning: plans in Baluarte with read-only provider links, fixed levels, one initiative per work item, estimates kept apart, initiative budgets set by finance, cost aggregates for managers | Accepted |
| [ADR-0022](ADR-0022-reporting.md) | Reporting: every figure with its definition and drill-down, fiscal year by start month, dated department and cost center on people, .xlsx with CSV, DORA metrics only where data exists and never per engineer, pay withheld below three people | Accepted |
| [ADR-0023](ADR-0023-sandbox.md) | Sandbox: a separate deployment of fictional data, guarded by a setting and an unchangeable database mark, closed to outbound calls, labelled in every page and export, with persona sign-in and Compose only | Accepted |
| [ADR-0024](ADR-0024-forms-and-actions.md) | Forms and actions: one computed queue of decisions waiting for you, pickers instead of typed IDs, forms that show each question only when needed | Accepted |
| [ADR-0025](ADR-0025-github-live-organization.md) | GitHub against a live test organization: recordings, the App installed from Baluarte, a webhook relay for private networks | Accepted |
| [ADR-0026](ADR-0026-local-and-github-sign-in.md) | Local accounts and GitHub sign-in alongside OpenID Connect; a built-in administrator replaces the setup code | Accepted |
| [ADR-0027](ADR-0027-github-fixes.md) | Fixes for findings on GitHub: the existing App gains repository administration write, tokens narrowed per job, its own switch, a ruleset for protection | Accepted |
| [ADR-0028](ADR-0028-github-change-sets.md) | Change sets and label plans on GitHub: every setting GitHub supports, only Baluarte's own ruleset, their own switches, the same App | Accepted |
| [ADR-0029](ADR-0029-role-homes-and-areas.md) | Role homes, seven areas (Home, Fix, Change, Audit, Plan, Team, Admin), a rotating attention strip and no dead ends | Accepted |
| [ADR-0030](ADR-0030-compliance-officer-platform.md) | The compliance officer's platform: the administrator's work in plain language, the organization's own controls, changes to request grouped by cause, evidence snapshots and page capture | Accepted |
| [ADR-0031](ADR-0031-control-reviews.md) | Control reviews: an accountable person per control, attestations on a fixed schedule from its frequency, reminders and an evidence calendar | Accepted |
| [ADR-0032](ADR-0032-classification-from-labels.md) | Classification from work item labels: a label map finance approves, epics inherited by their items, timesheets on work items, a "Fix in GitLab" list | Accepted |
| [ADR-0033](ADR-0033-instance-check-in.md) | Instance check-in: a daily call to a central registry, Limited by default or Extended, a token that identifies the instance only, no Off in the community edition | Accepted |
| [ADR-0034](ADR-0034-bitbucket-cloud.md) | Bitbucket Cloud, read and judge: one workspace per connection, an API token, GET only, controls the plan cannot enforce are `unsupported`, webhooks through the relay | Accepted |
| [ADR-0035](ADR-0035-free-plan-gaps.md) | Free-plan gaps: detective controls from collected data, "reviewed after merge" and "compensated by" outcomes, the strongest enforced control, new reads probed first | Accepted |

## Template

```markdown
# ADR-XXXX: Title

- Status: Proposed | Accepted | Superseded by ADR-YYYY
- Date: YYYY-MM-DD

## Context

## Decision

## Consequences

## Revisit when
```
