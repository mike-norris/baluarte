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
| M20.1 | Sandbox mode: `BALUARTE_SANDBOX`, a database marked as sandbox or live that cannot be changed later (migration `0070`), the outbound refusals, the banner, sandbox marks on exports, and sign-in as a sandbox persona | Done |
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

## As built (M20.1)

- **Setting and mark:**
  - `BALUARTE_SANDBOX` (`true` or `false`, default `false`) is read by the API, the worker and `baluarte-sandbox`.
  - Migration `0070` adds `deployment_environment` with one `live` row. Triggers refuse deleting or truncating it, and every update except `live` to `sandbox` while `app_user`, `gitlab_instance`, `person` and `audit_event` are empty.
  - `baluarte-sandbox init` marks an empty, migrated database. It runs only with `BALUARTE_SANDBOX=true`, and running it again on a sandbox database does nothing.
- **Agreement:**
  - Until the setting and the mark agree, every route except the probes answers `503` with code `environment_mismatch` (protected routes after the session check, so an anonymous request still gets `401`). The API logs why. A database that cannot be reached is not compared; routes that need it fail on their own.
  - `GET /api/v1/ready` adds an `environment` check (`ok`, `mismatch` or `unknown`) and is not ready on a mismatch.
  - The worker exits with status 2 after migrations when they disagree.
- **Refused in the sandbox:**
  - Changes to connections and collection, and GitLab diagnostics and discovery, answer `409` with code `sandbox`. Reading them works.
  - The setup routes and incoming webhooks answer `404`.
  - Creating a GitLab or GitHub client, a GitLab writer, an OIDC client, a notification or audit shipping send, or an evidence link check raises a refusal (`409` with code `sandbox` from the API).
  - Every write switch reads as off.
  - The worker runs only evaluations and retention. Every other job fails at once, without retries, and the collection, shipping and notification schedules do not run.
  - Every HTTP request through httpx's own transports fails, as a last guard behind those refusals.
  - No setup code is issued.
- **Sign-in:**
  - The sandbox's session settings need no identity provider. `BALUARTE_PUBLIC_URL` defaults to `http://127.0.0.1:8088`.
  - `GET /api/v1/auth/sandbox` lists the personas and the banner. `POST /api/v1/auth/sandbox/sign-in` with `{"persona": ...}` and the header `X-Baluarte-Sandbox: 1` starts a session with the persona's roles in the default workspace, ends any session the browser had, and is audited as `auth.login` with `sandbox_persona`.
  - Outside sandbox mode, or on a live database, both routes answer `404`.
  - In the sandbox, `/api/v1/auth/login` and `/api/v1/auth/callback` redirect to the persona picker (`303` to `/sign-in`), and the web app sends a signed-out visitor there instead of offering identity provider sign-in.
  - The six personas are Alex Rivera (administrator), Morgan Lee (manager), Fran Okafor (finance), Avery Chen (auditor), Sam Patel (analyst) and Dana Kim (developer, analyst role). Each signs in under the issuer `https://sandbox.invalid`.
- **Labelled:**
  - `GET /api/v1/health` and `GET /api/v1/auth/me` include `environment`.
  - The web app shows an orange banner on every page, signed in or not, and prefixes the browser title with `[Sandbox]`. In the sandbox, the sign-in page lists the personas instead of the identity provider button.
  - Export manifests made in the sandbox carry `"environment": "sandbox"` (evidence and register exports, release exports, finance and report exports). Live manifests are unchanged.
  - `baluarte-verify-export` warns that such an export is fictional.
  - The auditor report PDF has a SANDBOX watermark and header on every page.
- **Compose:**
  - `deploy/compose/sandbox.yaml` runs the stack as the `baluarte-sandbox` project on `127.0.0.1:8088` (`BALUARTE_SANDBOX_PORT`), with no host port for the API.
  - A one-shot `sandbox-init` service marks the database after the migrations.
  - It sets `BALUARTE_SANDBOX=true` and turns development mode off. The sandbox has no data yet; M20.2 and M20.3 add it.
