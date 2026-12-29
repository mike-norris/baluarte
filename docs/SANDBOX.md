# Sandbox

Roadmap M20. Decided in [ADR-0023](architecture/ADR-0023-sandbox.md).

The sandbox is a separate Baluarte environment filled with fictional data, for trying every area without a GitLab, GitHub or Bitbucket account, an identity provider or real people's time and pay. It is always called the sandbox: in settings, commands, the interface and the docs.

The rules for the sandbox:
- **Separate:** it runs as its own deployment with its own database. Sandbox data never sits in a live database, and a live database never runs in sandbox mode.
- **Labelled:** every page, export, manifest and report says it comes from the sandbox.
- **Closed:** it makes no outbound calls. Provider connections, provider writes, notifications, audit shipping, incoming webhooks, evidence link checks and the daily instance check-in are refused. Collection reads only the in-process fictional providers.
- **Real behaviour:** the data is fictional, but findings, costs and reports come from the same code that produces them in a live deployment, not from stored results.

After the sandbox, M20 releases v0.2.0.

## Steps

| Step | Delivers | Status |
|---|---|---|
| M20.1 | Sandbox mode: `BALUARTE_SANDBOX`, a database marked as sandbox or live that cannot be changed later (migration `0070`), the outbound refusals, the banner, sandbox marks on exports, and sign-in as a sandbox persona | Done |
| M20.2 | Sandbox data for governance: two fictional connections (GitLab and GitHub) with inventory, observations evaluated by the rule engine into findings, change evidence, register issues, evidence items, assessments, exceptions, templates and change sets | Done |
| M20.3 | Sandbox data for people and money: people, teams, calendars, three months of time with approvals and corrections, rates, classifications, a closed month with an adjustment, plans, budgets and capacity, so every report and dashboard has figures | Done |
| M20.4 | One command: a Compose overlay that starts and seeds the sandbox, a reset, a CI smoke test, in-app help, and the quickstart pointing to the sandbox first | Done |
| M20.5 | Release v0.2.0: the roadmap's status table brought up to date, upgrade notes from v0.1.1, then an rc, verification and the final release | Done |

## Sandbox mode (M20.1)

- **The switch:** `BALUARTE_SANDBOX=true` on the API, worker and migration job. Compose only; the Helm chart does not offer it, so a cluster deployment is always live.
- **The database mark:**
  - Migration `0070` adds a one-row `deployment_environment` table holding `live` or `sandbox`. Existing and new databases start as `live`.
  - The sandbox seed turns a database into `sandbox` only while it holds no users, connections, people or audit events other than the seed's own. A database trigger then refuses any change to the row.
  - The API and worker refuse to start when the switch and the mark disagree: sandbox mode on a live database, or live mode on a sandbox database.
- **Refused in the sandbox:**
  - adding, changing or testing a connection, and every collection job that would call a provider. Collection jobs run against the in-process fictional GitLab, GitHub and Bitbucket instead, started by **Collect again** on Changes to request (M27.6);
  - provider writes of every kind (labels, issues, remediation, templates), whatever the write switches say, with one exception: a change request opened as a GitLab or GitHub issue is answered by the in-process fictional provider, with a made-up issue link, so nothing leaves the sandbox ([CHANGES_TO_REQUEST.md](CHANGES_TO_REQUEST.md#gitlab-issues));
  - notifications (recorded as not sent, with the reason), audit shipping, incoming webhooks (`404`), evidence link checks and the instance check-in (never queued; Settings → Check-in says so);
  - OIDC and local-account sign-in.
- **Labelled:**
  - a **Sandbox** mark in the header of every page ("fictional data, not connected to any provider") and `[Sandbox]` in the browser title;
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
  - **Governance:** groups and repositories on both providers; a baseline with passing and failing rules; findings with owners, deadlines and an overdue one; exceptions, one near expiry; change evidence with merge requests, deployments, a rollback and an incident; register issues mapped to controls; evidence items under review; assessments; control reviews with past quarters and months, one missed quarter and one owner reporting a problem (M28.5); templates with drift and a proposed change set (never applied).
  - **People and money:** about a dozen people in two departments and three teams; three months of timesheets, one correction; rates in two currencies with exchange rates; CapEx and OpEx classifications; a label map with epics and labels in the fictional GitLab, items it flags, and GitLab fixes for Omar (M29.5); the oldest month closed with an adjustment after closing; a portfolio with initiatives, links, risks, budgets and capacity.

## Compliance manager walk-through (M27.6)

Sign in as **Jordan Ellis**, the compliance manager, who holds the administrator role. Home opens on **Compliance**: our controls met and not met, the changes to ask for and the requests sent. Nothing below needs a rule ID or YAML.

1. **Our controls → Add a control:** give it an ID and a name, choose the rules that decide it (for example "Default branch protected") and the framework controls it maps to (for example SOC 2 CC8.1). It is met when every result of its rules passes.
2. **Governance → the baseline → Edit:** add a rule with the form (for example **Add rule: access token lifetime**), read it under **In plain words**, check **Preview on current data**, and save the draft.
3. **Fix → Changes to request:** **Save as request** on each change. Each says what to change, who makes it and where.
4. Send one with **Open as GitLab issue** (the fictional GitLab answers with a made-up link) and another with **Copy as text → Copy and mark sent**.
5. **Collect again** at the bottom of the page: the fictional providers act as if the people asked made each sent change. Within a minute the sent requests read as done, and Home lists them.
6. **Audit → Evidence items:** add **A snapshot of a project's settings** and **A picture of a browser tab** for the control. The tab picker is the browser's own; nothing is uploaded until you confirm the page's address.

**Collect again** only reads the fictional providers in the API's own process; nothing leaves the sandbox. Only sent changes are made: a request saved but not sent, or a change nobody was asked for, stays as it is.

## Control reviews walk-through (M28.5)

The seed writes CM-01 and AC-03 as approved about nine months ago, with their past reviews, so the schedule has a history ([CONTROL_REVIEWS.md](CONTROL_REVIEWS.md)). Alex Rivera reviews CM-01 every quarter; they reviewed each past quarter (the first a week late) except the last, which is missed. Morgan Lee reviews AC-03 every month; their latest review says it does not work. HR-02 has no one to ask.

1. As **Jordan Ellis**, Home → **Compliance**: the **Control reviews** card lists AC-03 (owner reports a problem), CM-01 (1 review missed) and HR-02 (no one to ask). **Audit → Control reviews** shows the same, with each control's accountable person and latest review.
2. **Our controls → HR-02 → Change:** choose an **Accountable person**. HR-02 now shows when its review is due.
3. As **Alex Rivera**, **Inbox**: "Review CM-01" is overdue. Open it, **Review this control**, choose the missed quarter, **Yes, it works**, tick an evidence item if one is listed, and **Record review**. The quarter reads reviewed, late, and the current quarter's due date has not moved; the Inbox task now points at the current quarter.
4. As **Jordan Ellis**, **Audit → Evidence calendar**: the next 90 days of reviews, evidence going stale and exceptions ending. **Export CSV** downloads it.
5. **Audit → Evidence gaps → Our controls**: a missed review shows as missing evidence for its period.

With notifications on (Settings → Notifications, **Control reviews**, and an email server), the accountable person is emailed once when a review is due and once when it is overdue. The sandbox sends nothing unless you configure a server.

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
  - Creating a GitLab, GitHub or Bitbucket client, a GitLab writer that would reach the network, an OIDC client, a notification or audit shipping send, or an evidence link check raises a refusal (`409` with code `sandbox` from the API).
  - Every write switch reads as off.
  - The worker runs only evaluations and retention. Every other job fails at once, without retries, and the collection, shipping and notification schedules do not run.
  - Every HTTP request through httpx's own transports fails, as a last guard behind those refusals.
  - No built-in administrator is created.
- **Sign-in:**
  - The sandbox's session settings need no identity provider. `BALUARTE_PUBLIC_URL` defaults to `http://127.0.0.1:8088`.
  - `GET /api/v1/auth/sandbox` lists the personas and the banner. `POST /api/v1/auth/sandbox/sign-in` with `{"persona": ...}` and the header `X-Baluarte-Sandbox: 1` starts a session with the persona's roles in the default workspace, ends any session the browser had, and is audited as `auth.login` with `sandbox_persona`.
  - Outside sandbox mode, or on a live database, both routes answer `404`.
  - In the sandbox, `/api/v1/auth/login` and `/api/v1/auth/callback` redirect to the persona picker (`303` to `/sign-in`), and the web app sends a signed-out visitor there instead of offering identity provider sign-in.
  - The nine personas are Jordan Ellis (compliance manager, administrator role), Alex Rivera (administrator), Morgan Lee (manager), Fran Okafor (finance), Riley Brooks (financial controller, finance role; added in M29.5), Avery Chen (auditor), Sam Patel (analyst), Dana Kim (developer, analyst role) and Omar Haddad (site reliability engineer whose time lives in GitLab, analyst role; added in M29.5). Each signs in under the issuer `https://sandbox.invalid`.
- **Labelled:**
  - `GET /api/v1/health` and `GET /api/v1/auth/me` include `environment`.
  - The web app shows an orange **Sandbox** mark in the header of every page, signed in or not, and prefixes the browser title with `[Sandbox]`. In the sandbox, the sign-in page lists the personas instead of the identity provider button.
  - Export manifests made in the sandbox carry `"environment": "sandbox"` (evidence and register exports, release exports, finance and report exports). Live manifests are unchanged.
  - `baluarte-verify-export` warns that such an export is fictional.
  - The auditor report PDF has a SANDBOX watermark and header on every page.
- **Compose:**
  - `deploy/compose/sandbox.yaml` runs the stack as the `baluarte-sandbox` project on `127.0.0.1:8088` (`BALUARTE_SANDBOX_PORT`), with no host port for the API.
  - A one-shot service marks the database after the migrations (`sandbox-seed` since M20.2, which also seeds it).
  - It sets `BALUARTE_SANDBOX=true` and turns development mode off.

## As built (M20.2)

- **Command:** `baluarte-sandbox seed` marks the database as `init` does, then seeds it, dated from the start of the current day (UTC). A database that already holds a connection is left as it is. The Compose overlay's one-shot `sandbox-seed` service runs it before the API and worker start.
- **Fictional providers** (`baluarte.sandbox.providers`):
  - Tidewater Ledger, a fictional payments company. It has a GitLab instance at `https://gitlab.tidewater.invalid` with four groups and eight projects (one archived, one empty), a GitHub organization with three repositories, and a Bitbucket Cloud workspace on the Free plan with three repositories (M31.5).
  - They answer every read the collectors send, in-process through `httpx.MockTransport`. The GitLab, GitHub and Bitbucket clients accept only such an in-process transport in the sandbox, and the outbound guard still refuses any real request. In the sandbox, a connection host under `.invalid` is not resolved.
  - A GitHub connection's URL must be `https://github.com/<organization>`, so the GitHub connection names the organization `tidewater-ledger-sandbox` on github.com. Nothing calls github.com. The Bitbucket connection names the workspace `tidewater-ledger-sandbox` on bitbucket.org, read with a fictional e-mail address and token; nothing calls bitbucket.org.
  - Settings are deliberately mixed, so evaluation has something to show:
    - public and internal projects and an unprotected default branch;
    - author approval allowed, too many maintainers including a blocked account, and an access token that lives too long;
    - merge requests approved by their author, a direct push, a failed pipeline with failed tests, and a rollback deployment;
    - GitHub repositories missing push protection, code scanning or Dependabot;
    - Bitbucket repositories with no branch restrictions, too many admins, a pull request approved by its author, a direct push and no Pipelines runs, and a public one. Its plan is not acknowledged as paid, so required approvals show as `unsupported` with the Free-plan reason.
- **Collected and evaluated:**
  - The seed adds the three connections with `connections.add`, `add_github` and `add_bitbucket`, applies a baseline to each, and queues the scheduled collections.
  - The real job handlers run against the fictional providers until the queue is empty: capabilities, groups, projects, security policies, changes, labels, time and issues. The evaluations they queue run too.
  - Findings, results, change records and register issues are what collection and the rule engine recorded.
- **Decided by the personas** (`baluarte.sandbox.governance`): each signs in and calls the API in-process (`baluarte.sandbox.acting`), so the usual permissions, two-person rules, validation and audit trail apply.
  - Sam defines three register rules (incidents, compliance activities, change requests) before the issues are read.
  - Sam requests exceptions for the public storefront (150 days) and docs (9 days, so it is close to expiry), and Alex approves them.
  - Alex gives Morgan a manager space over the `tidewater` group. Morgan gives every open GitLab finding an owner, and one is due on the day of the seed; Alex does the same for GitHub and Bitbucket.
  - Dana adds an access review file (SOC 2 CC6.2 and CC6.3), which Avery accepts, and change board minutes (CC8.1) that wait for review.
  - Sam assesses CC6.2 as partially effective, citing the accepted review and the control's status, and Avery approves it.
  - Alex writes the `payments-repository` template and assigns it to `tidewater/payments`. Sam proposes a change set for checkout, which is never approved or applied.
- **Deadlines:** a deadline cannot be in the past, so none is overdue on the day of the seed; the one due that day is overdue from the next.

## Label map and Fix in GitLab walk-through (M29.5)

The fictional GitLab has epics with finance labels: *Real-time ledger* (`feature`), *Keep the platform running* (`maintenance`) and *Observability* (none). Its issues sit under them, some with their own labels, and its merge requests close issues. Fran proposed the label map (`feature` → CapEx; `maintenance` and `bug` → OpEx; `migration` → 60% CapEx) from the first open month, and Riley approved it ([LABOR_COST.md](LABOR_COST.md#label-map-m29)).

1. As **Fran Okafor**, **Team → Label map**: the map in force, approved by Riley, and its coverage. Ledger issues without a finance label take *Real-time ledger*'s CapEx; the ledger incident labelled `bug` keeps OpEx. Flagged, with their hours: api#205 (`feature` and `maintenance` disagree), the *Observability* epic (no finance label) and ledger#303 (no epic, no label). Below, `migration` is listed as carried by no work item with time.
2. **Propose a new version:** change an entry and **Preview coverage**. The coverage shows what it would classify before anyone approves it. Fran cannot approve their own; sign in as **Riley Brooks** to approve or reject it.
3. As **Dana Kim**, **My time → Add time**: a project alone is refused; pick an issue, epic or merge request.
4. As **Omar Haddad**, **My time**: **Fix in GitLab** lists Morgan's correction ("Make your time on …"), the week they did not log, and infra#61, which has no finance label or epic. The Inbox lists the same.
5. Choose **Done in GitLab** on each. Each shows **Checking** while Baluarte reads the project again. The fictional GitLab acts as if Omar made the change: the hour is logged, the week filled in, infra#61 labelled `maintenance`. Within a minute each is confirmed and leaves the list.
6. As **Morgan Lee**, **Timesheets → Still to fix in GitLab** lists the people with items open; **Omar Haddad** opens their list, where Morgan can ask for another correction or withdraw one, but cannot mark it done.

As with **Collect again**, nothing leaves the sandbox: the fictional GitLab changes only for items marked *Done in GitLab*.

## As built (M20.3)

- **Time window:** three whole months before the current month, plus the current month up to yesterday, all relative to the day of the seed.
- **Organization and people** (`baluarte.sandbox.workforce`): Alex sets these up through the API.
  - Two departments (Engineering, Finance and operations) and two cost centers (Platform, Payments).
  - A standard 8-hour, five-day week and a United States holiday calendar.
  - Twelve people. The seven personas among them who sign in (Riley and Omar from M29.5) are linked to their accounts, and each person has a department, a cost center where one applies, and a GitLab identity.
  - Timesheets stay weekly from Monday, which is the default; a change to the period is never retroactive.
- **Time from both sources:**
  - Dana and Sam record their own time in Baluarte (source `baluarte`) through the API: development and review against merge requests and issues (time is booked to work items, not projects), plus meetings, support and training. Dana takes two days of vacation.
  - The six engineers log time in GitLab (source `provider`). The fictional GitLab serves their time logs, skipping weekends and holidays, through the same GraphQL query the time collection uses, and the real `gitlab.collect_time` job reads them.
  - Omar logs nothing in the week two weeks before the seed, so that week shows as missing.
- **Timesheets:**
  - Every finished week is submitted. Dana and Sam submit through the API. Of the engineers, only Omar is offered on the sign-in page, so the seed gives the others an account and submits through the timesheet service under each one's account (Omar's is the persona's).
  - Morgan, their approver, decides through the API. Morgan rejects one of Dana's weeks for a missing Thursday; Dana adds the day and resubmits, and Morgan approves it. Sam's last week is left waiting.
- **Money** (`baluarte.sandbox.money`):
  - Fran reports in US dollars, adds a euro exchange rate for the contractor, and sets loaded hourly rates for everyone who records time.
  - Fran writes the capitalization policy and the projects' phases.
  - Morgan proposes classifications: the ledger is mixed (70% CapEx), the API and infrastructure are OpEx, and meetings are always OpEx. Fran approves them. Checkout's CapEx proposal stays pending, so its costs are provisional.
- **Label map** (M29.5): Fran previews and proposes the label map from the first open month, citing the policy; Riley approves it. Morgan asks Omar to log an hour more on their latest issue in GitLab.
- **Closing with an adjustment:** Fran closes the oldest month. Dana then corrects a week in it by adding two hours, and Morgan approves the correction. Closing the next month posts the difference as an adjustment to the closed month.
- **Portfolio:** Morgan plans the portfolio through the API.
  - One portfolio holds two programs, three initiatives and a milestone, with product labels and links to the GitLab projects.
  - The plan also has a dependency, a risk, an assumption and status reports (the ledger is at risk).
  - Three teams, with leads and members, are allocated over three months.
  - Fran gives the ledger initiative a budget.

## As built (M20.4)

- **One command:** `docker compose -f compose.yaml -f deploy/compose/sandbox.yaml up -d --wait`, after creating the secret files as for any Compose deployment. With `BALUARTE_IMAGE_PREFIX` and `BALUARTE_VERSION` it uses the released images. The overlay names its own Compose project (`baluarte-sandbox`) and listens on 127.0.0.1 only, on port 8088 (`BALUARTE_SANDBOX_PORT`).
- **Reset:** `down --volumes` with the same files removes the sandbox's project and volume; the next `up` seeds it again, dated from that day.
- **Smoke test:** `deploy/compose/sandbox-smoke-test.sh` runs in CI's Compose job, under its own project on port 8089. It starts the sandbox and checks:
  - the environment reported by `/health`, and the banner;
  - that every offered persona signs in;
  - open findings;
  - a closed month with actual costs, and the cost export's manifest marked `sandbox`;
  - that adding a connection is refused (409).

  It then removes the stack and its volume. `BALUARTE_SANDBOX_SMOKE_KEEP=1` keeps the stack running.
- **In-app help:** a **The sandbox** topic under "Start here". It covers what to try as each persona, what the data holds and what is switched off.
- **Quickstart:** [QUICKSTART.md](QUICKSTART.md#try-the-sandbox-first) starts with the sandbox, and the README points to it first.
- **No test client in the seed:** the personas call the application through httpx's in-process ASGI transport on a private event loop, rather than Starlette's test client, which now warns when used with `httpx`.

