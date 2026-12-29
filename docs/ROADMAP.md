# Roadmap

Baluarte extends GitLab and GitHub with security governance and bulk configuration management, compliance assessments and auditable evidence, engineering portfolio planning, developer time tracking, and CapEx/OpEx labor cost reporting. GitLab and GitHub stay the systems of record for code, issues, merge or pull requests and CI/CD; Baluarte connects those records to engineering, security, audit and finance work. The product requirements are in [PRODUCT_REQUIREMENTS.md](PRODUCT_REQUIREMENTS.md).

This page records where Baluarte stands against that goal, the constraints that shape the work, the assumptions made, and the order in which the rest is built. Each milestone is a complete, usable workflow with acceptance criteria; a milestone is done only when its criteria are met and tested. No delivery dates are promised. Milestone work is tracked in GitHub issues.

## Where Baluarte stands

Released as v0.10.0, which delivers milestones M11 to M31: M27 built Baluarte for the compliance officer, with the organization's own controls, baselines in plain language, changes to request, evidence snapshots and page capture; M28 asks each control's accountable person to review it on a fixed schedule; M29 classifies time from the labels engineering already puts on GitLab work; M30 has each deployment check in once a day with the project's instance registry; M31 reads and judges Bitbucket Cloud workspaces. Everything below works today in one deployment, with **several workspaces**, each with **several GitLab, GitHub.com and Bitbucket Cloud connections**. A sandbox shows all of it on fictional data ([SANDBOX.md](SANDBOX.md)).

| Area | Works today | Partial | Missing |
|---|---|---|---|
| A. Provider integrations and inventory | Workspaces with several connections; self-managed GitLab and GitHub.com connections with capability detection, discovery, reconciliation and freshness; checks against server-side request forgery on every connection URL; GitHub webhooks verified by signature and processed once per delivery; issues and epics collected for the register | GitHub is tested against a live free-plan organization, not paid plans; GitLab is read by scheduled collection only; GitHub releases are read only from deployments made by Actions workflows (M22.4) | GitHub Enterprise Server |
| B. Security governance | Versioned baselines with inheritance; rules for GitLab and GitHub, with `unsupported` where a provider or plan lacks a setting; findings with owners and deadlines; exceptions with approval, expiry and reassessment; release practices and release checks, including separation of duties; two-person review | Remediation applies two allowlisted fixes, on GitLab with its own token and on GitHub through the App, each behind its own switch | |
| C. Bulk administration | Configuration templates with inheritance, overrides, drift and template exceptions; change sets with target selection, checks, warnings, approval, staged execution, verification, cancellation, resumption and rollback, behind a switch and their own token; automatic proposals that people approve; tags synchronized to GitLab topics when asked; label taxonomy and label plans | On GitHub, change sets write only Baluarte's own ruleset per default branch, and code scanning is left to people | |
| D. Compliance and evidence | Framework versions as data; control catalogue and reviewed mapping for SOC 2, ISO 27001 and NIST 800-53; evidence uploads and references with review and freshness; human control assessments separate from rule results; evidence gaps; retention; Baluarte's own operating profile | | |
| E. Auditable issue register | Selection rules and inclusion; issue-to-control mappings with rationale; change evidence per merge request, push, pull request and deployment; exports per issue, selection, control or period; audit packages with samples; audit release exports; auditor report PDF; offline verification | | |
| F. Portfolio management | Portfolios, programs, initiatives, milestones and products linked to provider work; dependencies, risks, assumptions and status; teams, capacity and allocations; budgets against approved cost; manager space | Links read provider work; nothing is written back | |
| G. Time tracking | GitLab time logs and native entries in one ledger; timers and work outside issues; schedules, leave, holidays and timesheet periods; submission, approval, rejection and correction with history; missing and short time; source of record per person | GitHub has no time logs to import | |
| H. CapEx/OpEx and labor cost | Finance role; versioned capitalization policies; classifications proposed by engineering and approved by finance; effective-dated rates and exchange rates; costs from approved time only; monthly closing with reopening and adjustments; reconciliation and exports | | |
| I. Reporting | Engineering, security, delivery and finance reports with drill-down to source records; fiscal calendars; capitalization schedules; budget versus actual; CSV, JSON and spreadsheet exports; auditor PDF | Delivery metrics only where the source data exists | |
| J. Architecture and security | Modular monolith, PostgreSQL job queue, OIDC, GitHub and local sign-in with MFA (provider-verified or built-in TOTP), server-side RBAC per workspace, sealed secrets, append-only audit log with shipping, TLS, encrypted off-site backups with restore tests, pinned dependencies, signed images and chart, a sandbox kept apart from live data | | Multi-tenant hosting beyond workspaces in one deployment |
| K. User experience | Navigation by product area, role-aware pages, phone rules, loading, empty, stale and permission states, in-app help for every area, sandbox personas | | |

## Constraints

- **One instance in the data model.** Every GitLab table is keyed by `instance_id` and GitLab IDs, and ADR-0004 assumes one instance per deployment. Workspaces and several connections touch every table, job, query and export. They come first, so GitHub and the new areas are built on them once.
- **GitLab-shaped domain.** Rules, observations, changes and labels name GitLab concepts. A provider layer has to normalize shared concepts (organization or group, repository, branch protection, review, pipeline) without losing provider-specific fields, and keep the current GitLab behaviour and evidence intact.
- **Evidence is immutable.** Existing observations, evaluations and audit events cannot be rewritten. Migrations add columns and back-fill references; they never re-key evidence or change digests.
- **Writes stay narrow.** Every write path so far has its own token, deployment switch, allowlist, send-once request and read-back. Bulk changes and templates must keep those guarantees at a larger scale.
- **Personal and financial data.** Time per person is personal data (ADR-0010). Rates and compensation are more sensitive still and need their own permissions, separate from time.
- **Released contract.** The `/api/v1` API, the export manifest formats and the Helm values are published. Changes are additive, or versioned.

## Assumptions

Made to keep the work moving; each is revisited in the milestone that depends on it.

- A **workspace** is the isolation boundary: an organization's connections, inventory, baselines, evidence, time and finance. One deployment can host several; existing data moves into a default workspace.
- A **connection** is one GitLab or GitHub deployment (hosted or self-managed) with its own credentials. A workspace can have several.
- GitHub is connected through a **GitHub App** by preference, with a fine-grained personal access token as the fallback. Exact permissions, endpoints and plan requirements are verified against GitHub's official documentation in M13 before any rule depends on them; nothing is assumed missing on either provider.
- Imported provider time and native time entries are one ledger. Imported entries keep the provider's ID, so a re-import never double counts.
- Hours are never inferred from commits, merge requests or other activity.
- Money is stored as decimals with a currency per amount and a workspace reporting currency. Rounding rules are documented and tested.
- A new **finance** role holds classification, rates, exports, reconciliation and period closing; rate visibility is a separate permission.
- Planning records link to provider issues and epics rather than copying them; field ownership and write-back are explicit per field.
- Core workflows never need an external AI service.

## Done

| Milestone | Delivered |
|---|---|
| M0 Foundation | Docs, standards, scaffolding, CI, Docker and Helm smoke tests |
| M1 App shell | FastAPI, React, PostgreSQL migrations, OIDC, RBAC, jobs |
| M2 GitLab inventory | Connection, capability detection, paginated discovery, reconciliation, UI |
| M3 Policy evaluation | Schema, inheritance, rules, findings |
| M4 Dashboard | Posture, drill-down, filters, freshness, failure states |
| M5 Evidence | Observation history, digests, export manifests, CSV and JSON |
| M6 Remediation | Dry-run plans with separate approval, exceptions, and approved plans applied with a separate write token ([ADR-0012](architecture/ADR-0012-remediation-writes.md)) |
| M7 Evidence trail | Change evidence, past-date view, audit packages with sampling, auditor report PDF |
| M8 Consistency | Label taxonomy, drift, applied label plans ([ADR-0009](architecture/ADR-0009-label-writes.md)) |
| M9 Manager space | Manager role, results by group or tag, trends, time tracking, tags ([ADR-0010](architecture/ADR-0010-time-tracking-personal-data.md)) |
| M10 Notifications | Email and chat webhook, once each, off by default ([NOTIFICATIONS.md](NOTIFICATIONS.md)) |
| Releases | v0.1.0 and v0.1.1; v0.2.0 (M11 to M20); v0.3.0 (M21 to M24); v0.4.0 (M25 and M26); v0.5.0 (M26 page by page, icons and phones); v0.6.0 (M27, the compliance officer's platform); v0.7.0 (M28, control reviews); v0.8.0 (M29, classification from labels); v0.8.1 (Settings fix); v0.9.0 (M30, instance check-in); v0.10.0 (M31, Bitbucket Cloud) |

## Next

### Hardening

Decided 2026-11-24, one change each, in this order:

1. **TLS** (done): HTTPS from nginx and PostgreSQL TLS with client certificates and `sslmode=verify-full`, through a Compose overlay and a script that creates a local CA and certificates for testing ([DEPLOYMENT.md](DEPLOYMENT.md#tls)).
2. **Off-site backups** (done): an S3-compatible target (SeaweedFS for local testing) receiving the encrypted backups; its storage must be a mount, NAS or block storage, not the host's own disk.
3. **Provable backups** (done): list backups, restore one, and record restore runs, so `backup-offsite` and `restore-test` become checks.
4. **MFA** (done): Okta and Auth0 presets with MFA verified from the token's `amr` claim, and built-in TOTP as the fallback.

### Product milestones

In this order. The first usable vertical slice (connect, synchronize, evaluate, find, map, register, export) already exists for GitLab except the auditable issue register, so M11 and M12 complete it on the new foundation before GitHub repeats it.

### M11 — Workspaces and connections

Several provider connections per workspace, and several workspaces per deployment ([ADR-0013](architecture/ADR-0013-workspaces-and-connections.md)). Delivered in four steps (M11.1 to M11.4), all done; see [WORKSPACES.md](WORKSPACES.md).

- A `workspace` and a `connection` model. Existing data moves into a default workspace and its GitLab connection; nothing is re-keyed and every digest still verifies.
- Every API query, job, export and file is scoped to the caller's workspace. Roles are granted per workspace.
- Connections page: add, test, pause and remove a connection, with health, coverage, errors and last successful collection per connection.
- Connection URLs are checked against server-side request forgery (scheme, resolution to private or link-local addresses, redirects), with an explicit allowance for self-managed hosts on private networks.

Acceptance:
- An existing install upgrades with no change to results, findings, evidence or exports.
- Two workspaces, each with its own GitLab connection, never see each other's data through any API, job or export (isolation tests on every router).
- A second GitLab connection in one workspace is discovered and evaluated, and its results carry the connection.

### M12 — Auditable issue register

Auditors list auditable issues and export their evidence against controls. Delivered in four steps (M12.1 to M12.4), all done; see [ISSUE_REGISTER.md](ISSUE_REGISTER.md).

- Issues and epics (or their equivalents) are collected with descriptions, comments, attachments, status history and links to merge requests, reviews, pipelines and releases, each with source IDs, URLs, original and collection timestamps, and checksums for captured files.
- Selection rules (labels, projects, types) and explicit inclusion decide what is auditable; each issue says why it is.
- Many-to-many issue-to-control mappings with a rationale per evidence item, reviewed like control mapping changes.
- Engineering issues, security findings, exceptions and remediation tasks are distinguished.
- Evidence within the audit period is kept apart from later remediation. Gaps are listed, and closing an issue is never treated as proof that a control works.
- Exports for one issue, a selection, all issues mapped to a control, or a period across selected controls: a readable summary, a machine-readable manifest, an issue-to-control index with framework versions, captured evidence shared rather than duplicated, provenance and checksums, assessments, approvals, exceptions and remediation status, gaps and limitations, and disclosed redactions.

Acceptance: the audit workflow in [PRODUCT_REQUIREMENTS.md](PRODUCT_REQUIREMENTS.md#acceptance-workflows), on GitLab, verified offline with `baluarte-verify-export`.

### M13 — GitHub

GitHub at parity with GitLab, through the common provider layer ([ADR-0014](architecture/ADR-0014-provider-integrations.md)). Steps, findings and status: [GITHUB_INTEGRATION.md](GITHUB_INTEGRATION.md). GitHub.com first; GitHub Enterprise Server later.

- A feasibility spike against GitHub's official documentation first: authentication (GitHub App, fine-grained tokens), GitHub.com and GitHub Enterprise Server versions, endpoints, permissions, plan requirements and rate limits for each collection and rule. Results go in a capability matrix like the GitLab one.
- Discovery of organizations, teams, repositories and memberships; settings including branch protection and rulesets, required reviews, visibility and security features; pull requests, reviews, workflow runs, deployments and releases; issues for the register.
- Rate limits, retries and incremental synchronization; webhooks validated by signature and processed idempotently, de-duplicated against scheduled collection.
- Each rule type says which providers it supports; a provider without the setting gives `unsupported`, never `pass`.

Acceptance: the first vertical slice on GitHub, and a workspace with one GitLab and one GitHub connection evaluated by one baseline, with provider-specific evidence kept.

### M14 — Configuration templates and bulk changes

Builds on remediation plans and label plans. Decided in [ADR-0016](architecture/ADR-0016-configuration-templates.md); delivered in six steps (M14.1 to M14.6), with steps and status in [CONFIGURATION_TEMPLATES.md](CONFIGURATION_TEMPLATES.md). M14.1 (templates with inheritance, precedence and overrides), M14.2 (drift, template exceptions and alignment) M14.3 (change sets with target selection, checks, warnings and approval), M14.4 (staged execution with verification, cancellation, resumption and rollback, behind its own switch and write token) and M14.5 (fixing drift as a change set, checking applied changes against collected evidence, automatic proposals that people approve, and tags synchronized to GitLab topics when asked) and M14.6 (records of requester, approvers, executors, rationale, template versions, scope, timestamps, values and results, linked to controls and in evidence packages; approvers never apply; the workflow end to end as an acceptance test) are done: M14 is done.

- Versioned templates for branch protection, required reviews, merge strategies, access, security features, labels, repository metadata and CI/CD settings, with inheritance, precedence, overrides and approved exceptions. Settings a provider or plan cannot hold are shown as unsupported.
- Target selection by hierarchy, owner, provider, tags, business unit, policy and compliance status, and saved collections. Baluarte tags sync to provider topics or labels only when asked, and the UI shows which are internal.
- Preview of the exact targets and before and after values; checks for permissions, capabilities, conflicting policies and exceptions; warnings for changes that weaken protection, remove access or disrupt work.
- Approval of the specific change set, with extra approvals for sensitive operations; staged rollout to a small set first; background execution with per-target progress, rate-limit handling, retries, cancellation and safe resumption.
- Settings are read again before each change, concurrent changes are flagged, previous values are kept, and rollback is offered where the provider allows it, with irreversible steps disclosed. Destructive actions need their own authorization.
- Drift against assigned templates, with manual remediation and automatic remediation that is off by default and switched on per policy.
- Requester, approver, executor, rationale, template version, scope, timestamps, before and after values and per-target results are recorded, linked to controls and exported.

Acceptance: the bulk governance workflow in the requirements, including a partial failure and an exception that stay visible.

M14.6 also requires that whoever applies a change set is not one of its approvers (decided 2026-11-25).

### Release governance

Decided 2026-11-25, after M14.5 and before M14.6 ([ADR-0017](architecture/ADR-0017-release-governance.md)); steps and status in [RELEASE_GOVERNANCE.md](RELEASE_GOVERNANCE.md).

- Release practices, presets and custom (merge request to the default branch; protected release tag with deployment approval; release branch), assigned to the connection, a group or a project, with the groups and projects that follow each and what their releases actually show.
- Release evidence, read-only: protected tags, protected environments of projects and their groups, the self-approval setting, and for each production deployment its tag, approvals, deployer, tag creator and GitLab release.
- Each production release judged against its practice, including separation of duties as GitLab records it: the tag creator does not approve, and the deployer is not an approver.
- An audit release export per production release, never source code, with small pipeline reports (tests, SBOM, security scans) and checksums.

Acceptance: a tag-gated release with a group-level deployment approval passes; one approved by its tag creator fails with the people named; its audit release verifies offline.

### M15 — Assessments and evidence management

Decided 2026-11-27 ([ADR-0018](architecture/ADR-0018-assessments-and-evidence.md)); delivered in six steps (M15.1 to M15.6), with steps and status in [EVIDENCE_MANAGEMENT.md](EVIDENCE_MANAGEMENT.md). All are done: M15 is done, its acceptance an automated test that exports an assessed control and verifies it offline.

- Framework versions as data, with licensing respected for catalogue text.
- Human assessments of controls, separate from automated rule results, with assessor, period, conclusion and evidence.
- Evidence uploads and external references, validated and stored with access controls, retention and checksums; review status and freshness per evidence item; reports of missing, stale, inaccessible and incomplete evidence.
- Finding owners and deadlines; exceptions reassessed before they expire.

Acceptance: a control assessed by a person, with uploaded and collected evidence, exported and verified.

### M16 — Time capture and engineering approval

Decided 2026-11-30 ([ADR-0019](architecture/ADR-0019-time-capture.md)); delivered in six steps (M16.1 to M16.6), with steps and status in [TIME_CAPTURE.md](TIME_CAPTURE.md). All are done: M16 is done, its acceptance an automated test of one developer's week from entry to a verified export.

- Manual entries and timers, for issues and for work outside them (meetings, support, training, administration), alongside imported GitLab and GitHub time, without double counting.
- Work date, duration, description, source and approval state; submission, review, approval, rejection and correction, with approved history kept.
- Work schedules, leave and reporting calendars; missing submissions and unallocated time shown; documented rules for overlapping timers, rounding, time zones and entries that span periods.

Acceptance: a developer's week of mixed imported and native time submitted, approved, corrected and still traceable.

### M17 — CapEx/OpEx and labor cost

Decided 2026-12-01 ([ADR-0020](architecture/ADR-0020-labor-cost.md)); delivered in six steps (M17.1 to M17.6), with steps and status in [LABOR_COST.md](LABOR_COST.md). All are done: M17 is done, its acceptance an automated test from approved time to a closed month reproduced from its export.

- Capitalization policies kept by finance users, with versions and effective dates; classification as proposed CapEx, OpEx, mixed or pending, by project, epic, issue, work category and phase, with percentages, rationale and finance approval kept apart from engineering proposals.
- Effective-dated employee and contractor rates, currencies and loaded costs; costs from approved time only; actual, provisional, estimated and unpriced amounts; missing rates and conversion assumptions flagged; rate visibility restricted separately from time.
- Period closing that locks a period, with authorized reopening or traceable adjustments; every change to entries, rates, allocations, approvals, classifications and period state audited; roll-ups that never double count.

Acceptance: the time and finance workflow in the requirements, reconciled by developer and project and reproducible after the period closes.

### M18 — Portfolio planning

Decided 2026-12-02 ([ADR-0021](architecture/ADR-0021-portfolio-planning.md)); delivered in six steps (M18.1 to M18.6), with steps and status in [PORTFOLIO.md](PORTFOLIO.md). All are done: M18 is done, its acceptance an automated test of the portfolio workflow from linked GitLab and GitHub work to budget versus actual that agrees with the M17 reconciliation.

- Portfolios, products, programs, initiatives, milestones and teams, linked to provider issues, epics and merge or pull requests across repositories and providers.
- Priorities, owners, target dates, risks, dependencies, delivery status, capacity, allocations and assumptions; manual estimates kept apart from observed data; synchronization direction and field ownership explicit.
- Initiatives linked to approved time, budgets and labor costs.

Acceptance: the portfolio workflow in the requirements.

### M19 — Reporting and navigation

Decided 2026-12-02 ([ADR-0022](architecture/ADR-0022-reporting.md)); delivered in six steps (M19.1 to M19.6), with steps and status in [REPORTING.md](REPORTING.md).

- Engineering and security dashboards with drill-down, defined formulas, source coverage, windows and limitations; delivery metrics only where the source data exists; no ranking of engineers by activity.
- Hours and costs by period, person, team, department, cost center, project, epic, portfolio, classification, employee or contractor, and approval state; monthly capitalization schedules, labor cost summaries, budget versus actual, reconciliation, fiscal calendars, and CSV and spreadsheet exports traceable to entries, rates and approvals.
- Navigation regrouped around the product areas: overview, connections and inventory, templates and bulk changes, policies and findings, compliance and evidence, portfolios, time and approvals, finance and period closing, reports, administration.

Acceptance: every report total drills down to its source records and calculation.

M19 is done ([REPORTING.md](REPORTING.md#as-built-m196)).

### M20 — Sandbox and v0.2.0

Decided 2026-12-03 ([ADR-0023](architecture/ADR-0023-sandbox.md)); delivered in five steps (M20.1 to M20.5), with steps and status in [SANDBOX.md](SANDBOX.md).

- A sandbox: a separate deployment filled with fictional data, started with one command, needing no provider, identity provider or credentials. A setting and an unchangeable database mark keep it apart from live data. It makes no outbound calls, is labelled on every page and export, and offers sign-in as a persona per role.
- Its data is generated through the domain code, so findings, costs, reports and dashboards show real behaviour in every area.
- Release v0.2.0, with the roadmap's status brought up to date and upgrade notes from v0.1.1.

Acceptance: a fresh checkout starts the sandbox with one command, and each persona can walk the audit, bulk governance, time and finance, and portfolio workflows on fictional data, while connections and outbound calls are refused and every export says it comes from the sandbox.

M20 is done and released as v0.2.0 ([SANDBOX.md](SANDBOX.md#release-v020-m205)).

### M21 — Forms and actions

Decided 2026-12-04 ([ADR-0024](architecture/ADR-0024-forms-and-actions.md)); five steps (M21.1 to M21.5), with steps and status in [FORMS_AND_ACTIONS.md](FORMS_AND_ACTIONS.md).

- One queue of every decision waiting on the signed-in person, across all areas, with counts in the navigation and a banner for overdue items.
- Pickers instead of free text wherever a field names something Baluarte holds: groups, projects, people, controls, labels, tags, templates, baselines and currencies. Work items are found by their words, not by reference syntax.
- Forms that reveal themselves: one primary action per page, side panels, steps for long forms, and submit buttons that name the outcome.

Acceptance: in the sandbox, each persona finds every decision waiting for them from one page without the help, no field asks for an ID, path, code or comma-separated list that Baluarte could offer, and the common tasks take fewer steps than before.

Done (M21.5); see [Acceptance walks (M21.5)](FORMS_AND_ACTIONS.md#acceptance-walks-m215).

### M22 — GitHub against a live organization

Decided 2026-12-04 ([ADR-0025](architecture/ADR-0025-github-live-organization.md)); six steps (M22.1 to M22.6), with steps and status in [GITHUB_INTEGRATION.md](GITHUB_INTEGRATION.md#live-organization-m22).

- A test organization made only for Baluarte, and recordings of GitHub's real responses that the offline tests are rebuilt from.
- Every **to verify** item settled, and collection, rules and change evidence fixed where GitHub differs from its documentation.
- The GitHub App created and installed from Baluarte, with no IDs typed and no private key handled by a person.
- GitHub releases read, so release practices and release checks apply to GitHub.
- For deployments GitHub cannot reach (most sit on a private network): webhooks through a relay outside the network that Baluarte pulls from, with a ready-made Supabase relay and a guide for non-technical implementers.

Acceptance: one workspace with a GitLab connection and a live GitHub connection is evaluated by one baseline, every GitHub result cites recorded evidence, and GitHub changes arrive both by scheduled collection and through the relay, each signed delivery processed once. GitHub writes and Enterprise Server stay for later milestones.

Done (M22.6); see [As built (M22.6)](GITHUB_INTEGRATION.md#as-built-m226).

### M23 — Local accounts and GitHub sign-in

Decided 2026-12-06 ([ADR-0026](architecture/ADR-0026-local-and-github-sign-in.md)); four steps (M23.1 to M23.4), with steps and status in [SIGN_IN.md](SIGN_IN.md). Done (M23.4); see [As built (M23.4)](SIGN_IN.md#as-built-m234).

- Local accounts with passwords, lockout, roles assigned per workspace and the built-in authenticator when Require MFA is on, managed by administrators.
- A built-in administrator (`admin`) on a fresh install, whose password must be changed at the first sign-in, flagged until it is disabled or deleted. It replaces the setup code.
- GitHub sign-in, admitting members of one organization with roles from its teams.

Acceptance: one deployment offers GitLab, GitHub and local sign-in; each ends in the same kind of session with the right roles in each workspace; the built-in administrator cannot be used without changing its password, and a deployment always keeps a way in.

### M24 — Fixes for findings on GitHub

Decided 2026-12-08 ([ADR-0027](architecture/ADR-0027-github-fixes.md)); three steps (M24.1 to M24.3), with steps and status in [GITHUB_FIXES.md](GITHUB_FIXES.md). Done (M24.3) and released as v0.3.0; see [Results (M24.3)](GITHUB_FIXES.md#results-m243).

- Remediation plans fix GitHub repositories with the two GitLab actions: restrict visibility, and protect the default branch (with a new ruleset).
- The existing GitHub App gains repository administration write when an administrator allows it; each installation token asks only for what its job needs, so collection never holds a token that can write.
- `BALUARTE_GITHUB_WRITES`, separate from the GitLab write switches.

Acceptance: on the test organization, an approved plan protects a default branch and the next collection resolves the finding; a repeat writes nothing; without the switch, the permission or an App connection, nothing is sent to GitHub; nothing is written to GitLab.

Not in M24: GitHub change sets and label plans. GitHub Enterprise Server is deferred until an Enterprise account is available.

### M25 — Change sets and label plans on GitHub

Decided 2026-12-13 ([ADR-0028](architecture/ADR-0028-github-change-sets.md)); five steps (M25.1 to M25.5), with steps and status in [GITHUB_CHANGE_SETS.md](GITHUB_CHANGE_SETS.md). Done (M25.5) and released as v0.4.0; see [Results (M25.5)](GITHUB_CHANGE_SETS.md#results-m255).

- Change sets apply every template setting GitHub supports: visibility, default branch protection, required approvals and resetting them on push, security features, and tags as topics.
- Protection and approvals are written only to Baluarte's own ruleset per default branch; branches covered by classic protection or other rulesets are `manual`.
- Label plans write the label taxonomy to each repository.
- `BALUARTE_GITHUB_TEMPLATE_WRITES` and `BALUARTE_GITHUB_LABEL_WRITES`, separate from fixes and from GitLab; the same App, with Issues write opted into for labels.

Acceptance: on the test organization, a sensitive change set approved by two people and applied by a third puts settings in force across repositories with one `manual` change, the next collection verifies them, a rollback restores them and deletes only Baluarte's ruleset, a label plan removes label drift, and without a switch, a permission or an App connection nothing is sent to GitHub; nothing is written to GitLab.

### M26 — Role homes and a simpler UI

Decided 2026-12-16 ([ADR-0029](architecture/ADR-0029-role-homes-and-areas.md)); six steps (UX.1 to UX.6), with the walk-through, decisions and steps in [UX_REVIEW.md](UX_REVIEW.md). Done (UX.6) and released as v0.4.0; see [Acceptance (UX.6)](UX_REVIEW.md#acceptance-ux6).

- A home for each role; today's dashboard becomes Posture.
- Seven areas: Home, Fix, Change, Audit, Plan, Team and Admin, with tabs inside each.
- One attention strip that rotates every 10 seconds, with previous, next and acknowledge for 2 days.
- No dead ends: every failing or missing state links to Baluarte's own action or to the provider page where the change is made.
- Trends on every summary number, what changed since the last visit, and weekly routines per role.

Acceptance: each sandbox persona's top tasks take fewer clicks and less time than in v0.3.0, measured the same way before and after, and no page shows a failing, missing or stale state without a next step.

### M27 — The compliance officer's platform

Decided 2026-12-18 ([ADR-0030](architecture/ADR-0030-compliance-officer-platform.md)). Baluarte is built for a Risk and Compliance Officer or Manager, who is its administrator and usually not technical. This milestone makes their work possible without reading rule IDs or YAML. Done, released as v0.6.0.

- The administrator's Home, navigation and words built for the compliance officer; a sandbox persona for them.
- The organization's own controls: their IDs and names, mapped to framework controls and baseline rules, versioned, imported from a spreadsheet, and used in posture, assessments, gaps, reports and exports.
- Baselines created and edited through a form that says each rule as a sentence; YAML stays as an advanced view.
- Changes to request: findings grouped by the one change that clears them, with who makes it and where, whether it is a setting, past activity (with the date it clears) or not a problem; sent as text, an export or a GitLab issue, and marked done when the findings pass.
- Evidence snapshots (provider settings as read, printable and saved as PDF, with digests) and page capture (one frame of a browser tab, with who, when, the confirmed address and a SHA-256).

| Step | Delivers |
|---|---|
| M27.1 | Remedies for every rule type: the change, who, where, kind and clearing date; findings grouped by change on a Changes to request page; findings on projects that no longer exist shown as not a problem |
| M27.2 | Change requests: copy, export and GitLab issues through the issue write switch; status tracked and set to done by the next evaluation; exceptions until past activity clears |
| M27.3 | The organization's own controls: catalogue, versions, mapping to framework controls and rules, spreadsheet import; posture, assessments, gaps, reports and exports by the organization's IDs |
| M27.4 | Baselines in plain language: a form per rule type writing the same YAML, with a preview of which projects would fail |
| M27.5 | Evidence snapshots and page capture attached to evidence items and controls |
| M27.6 | The compliance officer's Home and wording across Home, Posture, Findings and Evidence; sandbox persona, help and walk-through; acceptance |

Acceptance: in the sandbox, the compliance officer persona, without reading a rule ID or YAML, adds their own control mapped to a framework control and a rule, adds a rule to a baseline through the form, turns every open finding into change requests addressed to the right people, sends one as a GitLab issue (switch on) and one as text, sees requests marked done after the next collection, and attaches a snapshot and a page capture to the control as evidence. Met 2026-12-22 in a throwaway sandbox as the compliance manager persona (PR #344).

Decisions (settled 2026-12-18; see the ADR): the administrator holds connections and compliance alike; the organization's mapping adds to the shipped one, which can be hidden with a reason; mapping changes that alter what counts as met need a second approval; requests go to GitLab issues first, then GitHub issues; findings on a project missing from 3 discoveries close as "project removed"; a page capture can support a control on its own.

### M28 — Control reviews

Decided 2026-12-22 ([ADR-0031](architecture/ADR-0031-control-reviews.md)). The organization's own controls name an owner and how often they are checked, but nothing asks anyone. This milestone asks the accountable person to review each control on a fixed schedule, shows the compliance officer what is due, done and missed. Done, released as v0.7.0.

- An accountable person on each control, with a Baluarte account; the free-text owner stays as a title.
- Reviews: the accountable person attests that the control works or does not, with a note and evidence; an approved assessment also counts.
- A fixed schedule from each control's frequency, continuous controls quarterly; a missed review stays due and never moves later dates.
- Reminders in the Inbox and on the Compliance home, and by email or chat when notifications are on.
- An evidence calendar of what is due when.

| Step | Delivers |
|---|---|
| M28.1 | The accountable person on own controls: versioned with the control, in the form, the list, the control's page and the spreadsheet import; sandbox people linked |
| M28.2 | The review schedule and reviews: periods from frequency and fiscal start, attestations with note and evidence, assessments counted, the control's review history; Reviews page for the officer |
| M28.3 | Due and overdue: Inbox tasks for the accountable person, Compliance home tiles and lists (due, overdue, no one to ask, owner reports a problem), notifications when due and overdue |
| M28.4 | The evidence calendar (reviews, evidence freshness, met-outside and out-of-scope review dates, exceptions ending), with CSV; reviews in evidence packages, gaps and the auditor report |
| M28.5 | Sandbox data, help and walk-through; acceptance; release v0.7.0 |

Acceptance: in the sandbox, the compliance officer links an accountable person to a control; that person finds the due review in their Inbox and attests with a note and an evidence item; a missed quarter shows as overdue on the Compliance home and, once done late, the next due date has not moved; a review saying the control does not work shows the problem on the Compliance home; the evidence calendar lists the next 90 days of due reviews and expiring evidence, and exports it; with notifications on, the person is emailed once when the review is due and once when it is overdue.

### M29 — Classification from labels

Decided 2026-12-22 ([ADR-0032](architecture/ADR-0032-classification-from-labels.md)). Engineering already records whether work is capital or operating expense, as labels on its epics, issues, tasks and stories in GitLab. This milestone lets finance map those labels once, instead of classifying each item again, and books time to work items rather than projects. Done, released as v0.8.0.

- A label map: finance says which of the organization's labels mean CapEx, OpEx or a mixed share; versioned, citing the capitalization policy, approved by a second finance user.
- Classification at the work item: an item's mapped label, else its epic's; every epic needs one; unlabelled and conflicting work is flagged for finance, never defaulted to OpEx.
- Timesheets on work items: new entries that need an item name an epic, story, issue or task, not a project.
- A "Fix in GitLab" list for people whose time lives in GitLab: what to change there, *Done in GitLab*, and a fresh collection that confirms it.

| Step | Delivers |
|---|---|
| M29.1 | Epic labels read with issue context; the label map (draft, approve, versions, policy version) with a coverage preview of open-month time |
| M29.2 | Classification from labels: item label, epic inheritance, conflicts; finance overrides; the source and map version on costs, reconciliation, exports and the close; the coverage view of flagged epics and items |
| M29.3 | Timesheets on work items: the entry form and timer offer epics, stories, issues and tasks for categories that need an item; projects refused for new entries |
| M29.4 | The "Fix in GitLab" list: missing time, approver corrections and unmapped items; *Done in GitLab*, collection of one project on request, *Checking*, confirmed or reopened; Inbox tasks and the approver's view |
| M29.5 | Sandbox data, help and walk-through; acceptance; a documentation review (the docs say what the platform does and every setting, variable, Helm value and permission that changes it), then release v0.8.0 |

Acceptance: in the sandbox, finance drafts a label map and sees its coverage before approving it, and a second finance user approves it; an issue with no label takes its epic's treatment, and an issue with its own label keeps it; an unlabelled epic, an unlabelled issue with no epic and a conflicting issue are flagged with their hours; a closed month does not change when a label changes, and the change posts as an adjustment; a developer cannot book new time to a project, only to a work item; a developer whose time lives in GitLab sees a correction their approver made, marks it *Done in GitLab*, and it shows *Checking* until the next collection confirms it.

### M30 — Instance check-in

Decided 2026-12-23 ([ADR-0033](architecture/ADR-0033-instance-check-in.md)). Each community deployment checks in once a day with a central registry, so the project knows which instances exist and are still running. Done, released as v0.9.0.

- A registry of its own: a Supabase project with one table, an Edge Function for registration and check-in, and a daily job that archives instances silent for 90 days.
- Two levels: *Limited* (the default) sends the public URL's host name; *Extended* adds the repository count, the git systems connected and the compliance frameworks in use. Every check-in also carries the token, the level and the version.
- A system license token: a UUID the registry issues on the first check-in. It identifies the instance and limits nothing.
- No Off in the community edition. A failed check-in does nothing, and the sandbox, tests and development mode never check in.

| Step | Delivers |
|---|---|
| M30.1 | The registry under `deploy/registry/`: table, Edge Function (register, check in, reactivate), the archive job, row-level security that keeps the table private, tests, and a README; deployed to the registry project |
| M30.2 | The instance side: the level, token and last attempt stored; the worker's daily check-in with random delay; the body built per level; no call from the sandbox, tests or development mode |
| M30.3 | Settings → Check-in: the level, the exact next body, an example of each level, the token and the last attempt; `checkin.level_changed` audited; in-app help |
| M30.4 | Documentation (ADR-0005 superseded in part; SECURITY, NOTIFICATIONS, HARDENING, DEPLOYMENT, QUICKSTART and the help say what leaves and when); a documentation review; acceptance; release v0.9.0 with the check-in disclosed in its upgrade notes |

Acceptance: a new deployment registers on its first check-in and shows its token under Settings → Check-in; the registry holds its host name, version and level, and the IP address it called from; switching to Extended sends the repository count, git systems and frameworks at the next check-in, and the page showed that body beforehand; with the registry unreachable, the deployment works as before and the page shows the failed attempt; an instance silent for 90 days is archived and becomes active again when it checks in; the sandbox sends nothing.

### M31 — Bitbucket Cloud

Done; released as v0.10.0. Decided 2026-12-28 ([ADR-0034](architecture/ADR-0034-bitbucket-cloud.md)). Bitbucket Cloud joins GitLab and GitHub.com as a third provider, read and judge only, with the Free plan first. Release as v0.10.0.

- A Bitbucket connection per workspace, with an Atlassian API token and the account's email; only `GET` requests, whatever the token allows.
- Projects, repositories and repository permissions; branch restrictions and merge checks; pull requests, approvals, direct pushes, Pipelines runs and deployments.
- The existing rules judged on Bitbucket. A control the plan cannot enforce is `unsupported`: approval counts on Free only warn, so `gitlab.project.merge_request_approvals` is `unsupported` there, while `gitlab.change.reviewed` still fails an unreviewed merge.
- Webhooks through the relay, with scheduled collection still the source of completeness; a fictional Bitbucket workspace in the sandbox.

| Step | Delivers |
| --- | --- |
| M31.1 | A test workspace on the Free plan with a second member; a probe that records every read Baluarte makes, with tokens, people and IDs replaced; the capability matrix in `docs/BITBUCKET_INTEGRATION.md` (endpoints, scopes, plan limits as observed) |
| M31.2 | The adapter and connection: workspace slug, email and API token sealed; GET-only client with pagination, rate limits and retries; discovery of projects, repositories and members; capability detection; the connection form, icons and links to Bitbucket |
| M31.3 | Settings rules on Bitbucket: visibility, default branch protection, merge request approvals (`unsupported` on Free), privileged members (repository `admin`), two-factor (`unsupported`) |
| M31.4 | Change evidence: pull requests with approvals and merge commits, direct pushes (first commits excluded), Pipelines runs and deployments; the change rules judged as on GitLab and GitHub |
| M31.5 | Webhooks through the relay, signature checked as recorded, each delivery processed once; the sandbox Bitbucket workspace; help, documentation review, acceptance and release v0.10.0 |

Acceptance: one workspace with GitLab, GitHub and Bitbucket connections is evaluated by one baseline; every Bitbucket result cites recorded evidence; on the Free test workspace, the unprotected public repository fails visibility and protection, the merge with no approval and the one approved only by its author fail review, the change approved by the second member passes, approval counts show `unsupported` with the Free-plan reason, and every request Baluarte sent to Bitbucket was a `GET`; a webhook delivery through the relay is processed once and matches the next scheduled collection.

### M32 — Free-plan gaps

Decided 2026-12-29 ([ADR-0035](architecture/ADR-0035-free-plan-gaps.md)). GitHub Free (on private repositories) and Bitbucket Free cannot enforce or report several controls that GitLab and paid plans can. Baluarte bridges each gap by judging what happened, by running a compensating control it records, or by checking the strongest control the plan enforces. Release as v0.11.0. Tracked in [issue 410](https://github.com/mike-norris/baluarte/issues/410).

- Detective controls from data already collected: stale approvals, the deployer is not the author or only approver, inactive privileged accounts, a settings change timeline.
- Compensating controls: an independent review after the merge (**reviewed after merge**), `unsupported` results **compensated by** an owned control, Bitbucket two-step verification attested, "Fix in Bitbucket" and "Fix in GitHub" lists, merges limited to a small group.
- New reads, each probed on the free test workspace or organization first: Code Insights reports, the pipeline file, tags and access tokens on Bitbucket; privileged members, access tokens and Dependabot alerts on GitHub.

| Step | Delivers |
| --- | --- |
| M32.1 | Probes on GitHub Free and Bitbucket Free: each new read recorded with its answer on the plan, and the capability matrices updated (#387, #388) |
| M32.2 | Stale approvals (a `gitlab.change.reviewed` option), deployer checks, inactive privileged accounts, the settings change timeline (#389–#392) |
| M32.3 | Reviewed after merge, compensated results, Bitbucket two-step attestation, "Fix in Bitbucket" and "Fix in GitHub", the merge restriction rule (#393–#397) |
| M32.4 | Bitbucket: Code Insights reports, the pipeline scan step, tags as releases, access tokens, Pipelines confirmed on a live run (#398–#402) |
| M32.5 | GitHub: privileged members, access tokens, Dependabot alerts, private repositories on Free naming what covers them (#403–#406) |
| M32.6 | Sandbox data for every bridge, help, documentation review, acceptance and release v0.11.0 (#407, #408) |

Acceptance: on the free test workspace and organization, a change approved before its last commit fails review where the option is on; an unreviewed merge opens a review that only someone other than the author can record, after which it reads reviewed after merge and is sampled separately; an `unsupported` result linked to a met own control reads compensated and becomes uncovered when the control's review is overdue; removing a branch restriction shows on the timeline and opens a finding; each new read is backed by a recording; no existing baseline's results change on upgrade.

## Each milestone also

- Tests the behaviour that matters for its area, including isolation, authorization, partial failures and provider capability gaps.
- Updates setup instructions, architecture notes, provider permissions, environment examples, known limitations and in-app help.
- Keeps existing workflows working, and marks a feature complete only when implementation and tests support it.
- Keeps the sandbox ([SANDBOX.md](SANDBOX.md)) working: it runs without provider credentials and shows the milestone's area on fictional data.
