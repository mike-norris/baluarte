# Sandbox

Roadmap M20. Decided in [ADR-0023](architecture/ADR-0023-sandbox.md).

The sandbox is a separate Baluarte environment filled with fictional data, for trying every area without a GitLab or GitHub account, an identity provider or real people's time and pay. It is always called the sandbox: in settings, commands, the interface and the docs.

The rules for the sandbox:
- **Separate:** it runs as its own deployment with its own database. Sandbox data never sits in a live database, and a live database never runs in sandbox mode.
- **Labelled:** every page, export, manifest and report says it comes from the sandbox.
- **Closed:** it makes no outbound calls. Provider connections, collection, provider writes, notifications, audit shipping, incoming webhooks and evidence link checks are refused.
- **Real behaviour:** the data is fictional, but findings, costs and reports come from the same code that produces them in a live deployment, not from stored results.

After the sandbox, M20 releases v0.2.0.

## Steps

| Step | Delivers | Status |
|---|---|---|
| M20.1 | Sandbox mode: `BALUARTE_SANDBOX`, a database marked as sandbox or live that cannot be changed later (migration `0070`), the outbound refusals, the banner, sandbox marks on exports, and sign-in as a sandbox persona | Planned |
| M20.2 | Sandbox data for governance: two fictional connections (GitLab and GitHub) with inventory, observations evaluated by the rule engine into findings, change evidence, register issues, evidence items, assessments, exceptions, templates and change sets | Planned |
| M20.3 | Sandbox data for people and money: people, teams, calendars, three months of time with approvals and corrections, rates, classifications, a closed month with an adjustment, plans, budgets and capacity, so every report and dashboard has figures | Planned |
| M20.4 | One command: a Compose overlay that starts and seeds the sandbox, a reset, a CI smoke test, in-app help, and the quickstart pointing to the sandbox first | Planned |
| M20.5 | Release v0.2.0: the roadmap's status table brought up to date, upgrade notes from v0.1.1, then an rc, verification and the final release | Planned |

## Sandbox mode (M20.1)

- **The switch:** `BALUARTE_SANDBOX=true` on the API, worker and migration job. Compose only; the Helm chart does not offer it, so a cluster deployment is always live.
- **The database mark:**
  - Migration `0070` adds a one-row `deployment_environment` table holding `live` or `sandbox`. Existing and new databases start as `live`.
  - The sandbox seed turns a database into `sandbox` only while it holds no users, connections, people or audit events other than the seed's own. A database trigger then refuses any change to the row.
  - The API and worker refuse to start when the switch and the mark disagree: sandbox mode on a live database, or live mode on a sandbox database.
- **Refused in the sandbox:**
  - adding, changing or testing a connection, and every collection job that would call a provider;
  - provider writes of every kind (labels, issues, remediation, templates), whatever the write switches say;
  - notifications (recorded as not sent, with the reason), audit shipping, incoming webhooks (`404`) and evidence link checks;
  - OIDC sign-in and the setup code.
- **Labelled:**
  - a banner on every page ("Sandbox: fictional data, not connected to any provider") and `[Sandbox]` in the browser title;
  - `"environment": "sandbox"` in every export manifest and evidence package, and a SANDBOX watermark on every page of the auditor report PDF, so sandbox output can never pass as audit evidence. Offline verification reports the environment.
  - `GET /api/v1/health` and `/api/v1/me` report the environment.
- **Personas:**
  - The sign-in page lists fictional people, one per role: administrator, manager, finance, auditor, analyst, and a developer with an engineering approver.
  - Choosing one signs in as them, without a password. This works only in sandbox mode on a sandbox database; the endpoint does not exist otherwise.
  - Each sign-in is audited with the persona, like any other sign-in.

## Sandbox data (M20.2, M20.3)

- **Fictional:**
  - Organizations, people and projects are invented.
  - Connection URLs use the reserved `.invalid` domain, so nothing could ever resolve them.
- **Deterministic:** the seed takes the day it runs and a fixed random seed. Dates are relative to that day, so dashboards show recent activity, and the same day always gives the same data.
- **Through the domain code:**
  - Inventory and observations are written as a collection would write them.
  - The rule engine evaluates them, so findings, history and evidence are real results.
  - Time goes through submission and approval, costs through calculation and closing, and reports read them as they would in a live deployment.
- **Covering every area:**
  - **Governance:** groups and repositories on both providers; a baseline with passing and failing rules; findings with owners, deadlines and an overdue one; exceptions, one near expiry; change evidence with merge requests, deployments, a rollback and an incident; register issues mapped to controls; evidence items under review; assessments; templates with drift and a proposed change set (never applied).
  - **People and money:** about a dozen people in two departments and three teams; three months of timesheets, one correction; rates in two currencies with exchange rates; CapEx and OpEx classifications; the oldest month closed with an adjustment after closing; a portfolio with initiatives, links, risks, budgets and capacity.

## One command (M20.4)

- `deploy/compose/sandbox.yaml` runs with `compose.yaml` under its own project name, so it never shares containers or volumes with a live stack. A one-shot `sandbox-seed` service migrates, marks and seeds the database before the API starts.
- It listens on 127.0.0.1 only, and works with the released images.
- Resetting deletes the sandbox project's volume and starts again.
- CI runs a sandbox smoke test:
  - it starts the stack, signs in as each persona, and checks the banner, a finding, a report total and an export manifest marked `sandbox`;
  - it checks that adding a connection is refused.

## Release v0.2.0 (M20.5)

- The roadmap's "Where Baluarte stands" table is rewritten for M11 to M20.
- The CHANGELOG's Unreleased section becomes `0.2.0`, with upgrade notes from v0.1.1: migrations, new settings and roles, and Helm value changes.
- The four version fields are bumped and deployed locally before merging. Then `v0.2.0-rc.1` is tagged, its images, chart and signatures are verified as an anonymous user, and the same commit is tagged `v0.2.0`.
