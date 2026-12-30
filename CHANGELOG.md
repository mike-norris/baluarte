# Changelog

All notable changes to Baluarte are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/). Before 1.0, a minor version may change behaviour,
the API or the database schema; the release notes say how to upgrade.

## [Unreleased]

### Added

- **Compensated results (M32.3, #394).** One of the organization's own controls can be the compensating control for a baseline rule the provider can't report.
  - **Linking:** a rule with unsupported results offers **Add compensating control** on its control's page, with a justification. Linking and ending need `policy:write`, are audited, and links are never changed or deleted.
  - **Counting:** while the control is met (or met elsewhere), isn't retired and has no overdue review, the rule's unsupported results count as **compensated** toward met, always counted apart. Otherwise they stay unknown and the rule says why.
  - **In audits:** the auditor report adds a Compensated column, and audit packages add `compensating_controls.csv` with each link's coverage at the period's end.
  - **Unchanged without links:** with no links, every result reads as before.

- **Review after merge (M32.3, #393).** A compensating control where the plan can't require approval before a merge (Bitbucket Free, GitHub Free private repositories).
  - **The option:** the change review rule takes `post_merge_review_days` (1-90, off by default).
  - **Recording:** someone with the new `changes:review` permission (admins, analysts and managers, never auditors) records a review of a failed change on its page. They can't be its author or merger, judged by the provider usernames linked to their person.
  - **Outcome:** a review within the deadline makes the change **reviewed after merge**, counted apart from changes reviewed before merge. Until then the change fails with its deadline. A late review stays a failure.
  - **Evidence:** reviews are append-only, digested and audited, and a tampered review never counts.
  - **Audit packages** (format `baluarte.evidence-package/v4`) list every post-merge review in `post_merge_reviews.csv`, and `baluarte-verify-export` recomputes each digest.

- Stale approvals (M32.2, ADR-0035): `gitlab.change.reviewed` gains `forbid_stale_approval`. When
  it is on, an approval given before the change's last push does not count, as GitHub and
  Bitbucket record it: on GitHub, a review given on an earlier commit; on Bitbucket, an approval
  before the last activity update that moved the source branch. It is off by default, so existing
  baselines judge as before, and on in the recommended baseline. Changes collected before the
  upgrade carry no record of stale approvals and are judged as before.
- Privileged members on GitHub (M32.5, ADR-0035): `gitlab.project.privileged_members` is judged on
  GitHub repositories from their collaborators, counting people with `admin` or `maintain`
  directly, through a team or as organization owners. Each collection lists every repository's
  collaborators (one more `GET` per repository). `forbid_inactive_accounts` stays `unsupported`:
  GitHub does not report it.
- Deployer checks (M32.2, ADR-0035): `gitlab.change.deployed_after_review` gains
  `forbid_author_deploy`. When it is on, a production deployment started by the shipped change's
  author, or by its only approver, fails. On GitHub the workflow run's trigger names who started
  it; a deployment that only a bot started is judged on the review alone. Off by default, on in the
  recommended baseline.
- Settings timeline (M32.2, ADR-0035): a project's page lists **Settings changes**: each change
  Baluarte observed to a setting, what changed, the interval between the last collection that
  read the old value and the one that saw the new one, and the webhook deliveries received in
  between. Also `GET /api/v1/gitlab/projects/{gitlab_id}/settings-timeline`. Who made a change is
  not known on GitHub or Bitbucket free plans, and the page says so.
- Inactive privileged accounts (M32.2, ADR-0035): a new change rule,
  `gitlab.change.privileged_active`, fails for each Maintainer or Owner (admin or maintain on
  GitHub, admin on Bitbucket) who did not author, merge, approve or deploy a recorded change in
  the window, with the date of their last activity. It works on every plan of every provider,
  where account state is not reported. On in the recommended baseline. Control mapping
  `2026.12.1` maps it to SOC 2 CC6.2, ISO/IEC 27001 A.5.18 and NIST AC-2.

### Fixed

- Evidence snapshots of Bitbucket repositories include their branch restrictions, permissions
  and repository settings, and GitHub snapshots include a repository looked up on its own.

## [0.10.0]

M31, Bitbucket Cloud
([ADR-0034](docs/architecture/ADR-0034-bitbucket-cloud.md),
[roadmap](docs/ROADMAP.md#m31--bitbucket-cloud)): Bitbucket Cloud workspaces join GitLab and
GitHub as a third provider, read and judged only, with the Free plan first. Their repositories,
branch restrictions, permissions and changes are judged by the same baselines, and webhooks
arrive through the relay. Bitbucket is never written to.

Upgrade with `helm upgrade … --version 0.10.0`, or with `BALUARTE_VERSION=0.10.0` for Compose.

### Upgrading

- **Back up the database first.** Migrations `0093`, `0094` and `0095` run in the migration Job
  (Helm) or the `migrate` service (Compose), as usual. `0093` clears each project's commit
  cursor, so the next collection lists default-branch commits again (see Fixed); `0094` allows
  the `bitbucket` provider; `0095` adds the paid-plan acknowledgement. Nothing else is rewritten.
- **A relay already running needs no change.** To send Bitbucket deliveries through the same
  Supabase project, deploy the updated function a second time with its own name
  ([WEBHOOK_RELAY.md](docs/WEBHOOK_RELAY.md#a-second-relay-in-the-same-supabase-project)).
- No environment variables, Helm values, roles or permissions change. Bitbucket needs no write
  switch: Baluarte only sends it `GET` requests.

### Added

- Bitbucket Cloud connections (M31.2, ADR-0034): a workspace added on the Connections page or with
  `POST /api/v1/connections/bitbucket`, read with an Atlassian API token and its account's e-mail
  address, both sealed. Collection detects capabilities and discovers the workspace, its projects,
  repositories and members, with GET requests only. Bitbucket connections are read only: change
  sets, label plans, fixes and issues refuse them. Migration `0094` allows the `bitbucket`
  provider.
- Rules judged on Bitbucket repositories (M31.3): visibility, default branch protection (branch
  restrictions on the main branch), merge request approvals and privileged members (the
  repository `admin` permission). Bitbucket does not report a workspace's plan, so Free is assumed
  and approval counts are `unsupported` until an administrator acknowledges a paid plan on the
  Connections page; on a paid plan they count only when merge checks block a merge. Two-factor
  stays `unsupported`. Migration `0095` adds the acknowledgement.
- Change evidence from Bitbucket (M31.4): merged pull requests with their approvals, direct
  pushes (a repository's first commit excluded), Bitbucket Pipelines runs and production
  deployments, read with GET requests only. `gitlab.change.reviewed`,
  `gitlab.change.pipeline_passed` and `gitlab.change.deployed_after_review` are judged on
  Bitbucket repositories; Bitbucket lets authors approve their own pull requests, and such a change
  fails review where the policy forbids it.
- Bitbucket webhooks (M31.5): a Bitbucket connection's Webhook panel sets up a secret, and
  `POST /api/v1/webhooks/bitbucket/<id>` accepts deliveries signed with it (`X-Hub-Signature`),
  each recorded once per `X-Request-UUID`. Pushes, merged and approved pull requests and build
  statuses read the repository's changes again; repository events queue a collection. The relay
  pulls Bitbucket deliveries too: its function keeps Bitbucket's headers, and a second relay in the
  same Supabase project sets `RELAY_NAME` for its own table and pull token.
- The sandbox has a fictional Bitbucket Cloud workspace on the Free plan (M31.5): three
  repositories judged by their own baseline, with an unrestricted main branch, too many admins, a
  self-approved pull request, a direct push, a repository without Pipelines and a public one.
  Required approvals show as `unsupported` with the Free-plan reason. Help, Connections, covers
  Bitbucket.
- Pages name the provider of the connection in use instead of always saying GitLab: the header's
  freshness badge ("GitHub data", "Bitbucket data"), a repository's ID, and "This organization" or
  "This workspace" where a baseline applies to the whole connection. The GitLab security policies
  card shows only for GitLab projects and groups.

### Fixed

- A repository's first commit no longer fails `gitlab.change.reviewed` and
  `gitlab.change.pipeline_passed` as an unreviewed direct push: no merge request or pipeline can
  come before it. A pipeline that did run on it is still judged. Migration `0093` clears each
  project's commit cursor, so the next collection lists default-branch commits again from the
  start of its history and records first commits already seen as `initial`.

## [0.9.0]

M30, the instance check-in
([ADR-0033](docs/architecture/ADR-0033-instance-check-in.md),
[roadmap](docs/ROADMAP.md#m30--instance-check-in)): once a day each deployment tells the
project's instance registry that it is running, so the project knows which deployments exist.
Settings → Check-in shows exactly what is sent. Builds on 0.8.1, which fixed Settings for
administrators.

Upgrade with `helm upgrade … --version 0.9.0`, or with `BALUARTE_VERSION=0.9.0` for Compose.

### Upgrading

- **The deployment now checks in once a day.** After the upgrade the worker sends one HTTPS
  `POST` a day to
  `https://aeaokkdqiexayzlivfbd.supabase.co/functions/v1/baluarte-registry`, at the Limited
  level: the token the registry issues, the level, the Baluarte version and the host name of
  `BALUARTE_PUBLIC_URL`. The registry also sees the IP address the request comes from. Nothing
  else leaves: no names of repositories, projects, groups or people, findings, evidence, costs,
  settings or secrets. See [SECURITY.md](docs/SECURITY.md#instance-check-in).
- **An administrator can choose Extended** under Settings → Check-in, which adds the number of
  active repositories, the connected git systems and the chosen frameworks. The community
  edition has no Off. The sandbox and development mode never check in.
- **Where egress is closed, nothing changes.** A check-in that cannot reach the registry is
  recorded as failed, tried again the next day and raises no alert. To let it through, allow
  HTTPS to `aeaokkdqiexayzlivfbd.supabase.co` ([HARDENING.md](docs/HARDENING.md)).
- **Back up the database first.** Migration `0092` runs in the migration Job (Helm) or the
  `migrate` service (Compose), as usual. It adds the single-row `instance_check_in` table and
  rewrites nothing.
- No environment variables, Helm values, roles or permissions change.

### Added

- The instance check-in (M30, [ADR-0033](docs/architecture/ADR-0033-instance-check-in.md)):
  once a day the worker tells the project's instance registry that the deployment is running.
  Limited, the default, sends the registry's token, the level, the version and the host name of
  `BALUARTE_PUBLIC_URL`; Extended adds the repository count, the git systems connected and the
  frameworks chosen. Settings → Check-in shows the exact body. The token identifies the
  deployment only; if the registry cannot be reached, nothing changes. The community edition has
  no Off; the sandbox and development mode never check in. Migration `0092`.
- The registry itself, under `deploy/registry/`, for whoever runs it.

## [0.8.1]

A fix for Settings, which failed to load for administrators in 0.7.0 and 0.8.0.

Upgrade with `helm upgrade … --version 0.8.1`, or with `BALUARTE_VERSION=0.8.1` for Compose. No
migrations, settings or permissions change.

### Fixed

- Settings failed to load ("Something went wrong") for administrators since 0.7.0: the
  notification settings the API returned left out the control reviews event, which the page
  expects.

## [0.8.0]

M29, classification from labels
([ADR-0032](docs/architecture/ADR-0032-classification-from-labels.md),
[roadmap](docs/ROADMAP.md#m29--classification-from-labels)): finance maps the labels engineering
already puts on GitLab epics, issues and merge requests to CapEx, OpEx or a mixed share, once.
- a label map, versioned and citing the capitalization policy, approved by a second finance user,
  with a preview of what it classifies and flags before approval;
- classification at the work item: its own mapped label, else its epic's; finance's decisions on
  an item or epic still win; unlabelled and conflicting work is flagged, never defaulted to OpEx;
- time booked to work items, not projects;
- a "Fix in GitLab" list for people whose time lives in GitLab, with *Done in GitLab* and a
  collection that confirms it.

Upgrade with `helm upgrade … --version 0.8.0`, or with `BALUARTE_VERSION=0.8.0` for Compose.

### Upgrading

- **Back up the database first.** Migrations `0088` to `0091` run in the migration Job (Helm) or
  the `migrate` service (Compose), as usual. They add tables and columns only: labels on issue
  and epic context and the label map (`0088`), merge request context and the map version on
  closed cost lines (`0089`), the "Fix in GitLab"
  corrections and checks and the `time_check` run kind (`0090`), and merge requests' own labels
  (`0091`). Nothing existing is rewritten.
- **Nothing is classified from labels until a label map is approved.** Until then classification
  is exactly as before. Approving one needs two finance users: one proposes, another approves.
- **Closed months do not change.** A label map takes effect from an open month; a later label
  change in a closed month posts as an adjustment at the next close.
- **New entries and timers name a work item.** A project alone is refused (`project_not_item`) for
  new time; entries already on a project keep it.
- **The first collections read more.** Each issue's labels come with its context, and the epics
  above issues with time and the merge requests with time are read once a day. The GitLab token
  needs no new scope: every read is a `GET` with `read_api`.

### Added

- The label map (Team → Label map): finance says which of the organization's labels mean CapEx, OpEx or a mixed share, from a date and citing a capitalization policy version; another finance user approves or rejects it. Coverage shows what a map classifies of approved time in the open months, by an item's own label or its epic's, and flags unlabelled epics and their items, items with no label and no epic, conflicting labels and labels not read yet; a draft can be previewed before it is proposed (migration `0088`).
- Time collection reads each issue's own labels with its context, and the labels of the epics above those issues and of epics time was recorded on, as group work items or, on older GitLab, legacy epics.
- Classification from labels: with an approved label map in force, time is classified by its item's own mapped label, else its epic's. Finance's classification of the issue still comes first, and of the epic before the epic's label; with no mapped label anywhere, classification is as before. Conflicting labels leave time pending until finance classifies the item. Time on a merge request with no mapped label of its own follows the issue it closes, read from GitLab with time collection. Costs, the close, the reconciliation and the finance export record the source, the labels and the map version (migration `0089`); a label changed after a close posts as an adjustment. Labor cost lines and *What applies* show which labels classified the time, or why it is pending.

- The "Fix in GitLab" list, for people whose issue time comes from GitLab: time missing from a period not yet submitted, corrections their approver asks for, and items whose time no mapped finance label classifies. *Done in GitLab* collects the projects concerned again at once (a `time_check` run); the item shows *Checking* until that collection confirms the change or reopens it, and every time collection settles what it read. Approvers ask for and withdraw corrections and see what their people still have open (migration `0090`). The list is on My time and in the Inbox; approvers see it on the person's time, with *Ask for a correction in GitLab*, and on Timesheets.
- A merge request's own labels are read with the issues it closes (`GET /projects/:id/merge_requests/:iid`, migration `0091`), so time recorded in Baluarte on a merge request that closes no issue is classified by its labels instead of staying flagged as not read.
- Sandbox: two personas, Riley Brooks (financial controller, finance) and Omar Haddad (site reliability engineer whose time lives in GitLab). The fictional GitLab has epics, finance labels and merge requests that close issues. Fran proposes a label map and Riley approves it, with items flagged for finance. Morgan asks Omar for a correction, and *Done in GitLab* is confirmed by the next sandbox collection ([SANDBOX.md](docs/SANDBOX.md#label-map-and-fix-in-gitlab-walk-through-m295)).

### Changed

- Time is booked to work items, not projects: a new entry or timer names an epic, story, issue, task or merge request, and a project alone is refused (`project_not_item`). Entries already on a project stay as they are and can still be changed. The work item search returns each item's GitLab type, so the entry form shows stories and tasks as such.

## [0.7.0]

M28, control reviews
([ADR-0031](docs/architecture/ADR-0031-control-reviews.md),
[roadmap](docs/ROADMAP.md#m28--control-reviews)): each of the organization's own controls names
an accountable person, who confirms on a fixed schedule that it works.
- an accountable person on each own control, in the form, the lists and the spreadsheet import;
- a review schedule from each control's frequency and the fiscal calendar (continuous controls
  quarterly); a missed review stays due, and doing it late never moves later due dates;
- reminders in the Inbox, on the Compliance home and, when turned on, by email and chat;
- an evidence calendar of what is due in the next 90 days, with CSV;
- reviews in evidence gaps, evidence packages, register exports and the auditor report.

Upgrade with `helm upgrade … --version 0.7.0`, or with `BALUARTE_VERSION=0.7.0` for Compose.

### Upgrading

- **Back up the database first.** Migrations `0085` to `0087` run in the migration Job (Helm) or
  the `migrate` service (Compose), as usual. They add a column and tables only: the accountable
  person on own control versions (`0085`), reviews and the evidence they cite (`0086`, append-only),
  and the `control_reviews` notification event (`0087`).
- **Nothing is due until someone is accountable.** Existing controls have no accountable person,
  so they show "no one to ask" on Control reviews and nobody gets a task. A control's schedule
  starts when it first has both a person and a frequency.
- **The Control reviews notification is off by default.** Turn it on in Settings → Notifications;
  emails to each accountable person also need the email channel.
- **Evidence packages may hold one more file,** `control_reviews.csv`, and `evidence_gaps.csv`
  two more columns (`reviews_due`, `reviews_missed`). The package format stays v3, and older
  packages still verify.

### Added

- An accountable person on each of the organization's own controls: someone with a Baluarte account, who will be asked to review it. It is chosen in the control's form, shown on Our controls and the control's page, and read from an "Accountable person" column when importing a spreadsheet. The owner stays as a title or team. Migration 0085 (M28.1).
- Control reviews: each own control is reviewed by its accountable person on a fixed schedule from its frequency (continuous controls quarterly), following the fiscal calendar. They confirm it works or say it does not, with a note and evidence; a missed period stays overdue until reviewed, and a late review never moves later due dates. An approved assessment also counts. The control's page shows its periods and reviews, and Audit → Control reviews shows the compliance officer what is missed, due, reported not working, or has no one to ask ([CONTROL_REVIEWS.md](docs/CONTROL_REVIEWS.md)). Migration 0086 (M28.2).
- Control review reminders: the accountable person gets an Inbox task for each control with a review due or missed; the compliance officer's home shows a Control reviews card (owner reports a problem, missed, no one to ask, due); and a new daily Control reviews notification counts missed reviews and controls with no one to ask, and emails each accountable person once when a review becomes due and once when it becomes overdue. Off by default. Migration 0087 (M28.3).
- Evidence calendar (Audit): control reviews due and missed, evidence going stale, controls met outside Baluarte or out of scope reaching their review date, and exceptions ending, for the next 90 days and anything overdue, with CSV export (M28.4).
- The sandbox's CM-01 and AC-03 have nine months of review history: CM-01 missed its last quarter (an earlier one was reviewed late) and AC-03's latest review says it does not work. A walk-through in SANDBOX.md follows the acceptance steps (M28.5).
- Control reviews in audits: a missed review counts as missing evidence in evidence gaps (with `reviews_due` and `reviews_missed`); evidence packages and register exports carry `control_reviews.csv` with the evidence each review cites; the auditor report's Our controls table shows how many scheduled reviews were done and missed in its period (M28.4).

## [0.6.0]

M27, the compliance officer's platform
([ADR-0030](docs/architecture/ADR-0030-compliance-officer-platform.md),
[roadmap](docs/ROADMAP.md#m27--the-compliance-officers-platform)): Baluarte built for a Risk
and Compliance Officer who is its administrator and need not read a rule ID or YAML.
- the organization's own controls, mapped to framework controls and baseline rules, imported
  from a spreadsheet and used in assessments, gaps, reports and exports;
- baselines written through a form that says each rule in plain words, with a preview;
- open findings turned into changes to request, saying who makes each and where, sent as text,
  an export or a GitLab or GitHub issue, and marked done when the findings pass;
- evidence snapshots of provider settings and page capture of a browser tab;
- a Compliance home for administrators, and time entered and submitted for others.

Upgrade with `helm upgrade … --version 0.6.0`, or with `BALUARTE_VERSION=0.6.0` for Compose.

### Upgrading

- **Back up the database first.** Migrations `0078` to `0084` run in the migration Job (Helm) or
  the `migrate` service (Compose), as usual. They add tables and columns only: change requests
  (`0079`), the organization's own controls and their evidence and assessments (`0080` to
  `0082`), time changed by others (`0083`) and evidence captures (`0084`); `0078` adds the
  "project removed" resolution. Existing evidence is not re-keyed.
- **New switches, off by default:** `BALUARTE_ISSUE_WRITES` (Helm `gitlab.issueWrites`) lets
  change requests open GitLab issues with the GitLab write token, and
  `BALUARTE_GITHUB_ISSUE_WRITES` (Helm `github.issueWrites`) lets them open GitHub issues through
  the App once its Issues permission is Read and write. Leaving both off changes nothing.
- **Administrators open on the new Compliance home.** The other homes are one click away, and
  the last one chosen is remembered.
- **Page capture** needs the browser's screen sharing: the web image's `Permissions-Policy` now
  allows `display-capture` for Baluarte itself. A proxy in front that sets its own
  `Permissions-Policy` must allow it too.

### Added

- **Collect again in the sandbox** (M27.6): under the saved requests on **Changes to request**,
  the sandbox can collect again from its fictional GitLab and GitHub, read as if the people asked
  made each sent change, so sent requests turn done as they would in a live deployment. Nothing
  leaves the sandbox. [SANDBOX.md](docs/SANDBOX.md) and in-app help walk the compliance manager
  through the whole M27 story.
- **The compliance officer's Home** (M27.6): administrators now open on **Compliance**: how many
  of the organization's own controls are met, those that are not, the changes still to ask for,
  most severe first, and the requests already sent or done. The sandbox adds Jordan Ellis, a
  compliance manager who holds the administrator role.
- **Rules by what they check** (M27.6): Findings, Posture, a finding's page and the Fix queue
  name each rule by what it checks, such as "Default branch protected", with its rule ID
  underneath; "Policy" reads "Baseline" there, as in Governance. Evidence pages say what they
  hold in plain words.
- **Evidence snapshots** (M27.5): in **Evidence items**, save a snapshot of a project's settings
  as evidence: a PDF of every setting exactly as the provider's API last reported it, with when
  each was read and its SHA-256 digest, traced to the stored observations and reviewed like any
  other item ([evidence snapshots](docs/EVIDENCE_MANAGEMENT.md#evidence-snapshots-m275)). For
  what no API shows, capture one picture of a browser tab with the browser's own screen sharing,
  with the page's address as you confirm it
  ([page capture](docs/EVIDENCE_MANAGEMENT.md#page-capture-m275)).
- **Baselines in plain language** (M27.4): the baseline form says each rule as a sentence, under
  **In plain words**, as you change it, and now covers every rule type, including label
  consistency and GitHub security features, so no baseline needs YAML. **Preview on current
  data** shows which projects a draft would fail, and which rules, before it is saved; nothing
  is stored ([POLICY_ENGINE.md](docs/POLICY_ENGINE.md)).
- **Time for others:** a person's approver or an administrator reviews, changes and submits the
  person's time for them, from **Timesheets**. Each entry shows who changed it, and an approval by
  someone who also changed entries says so. Approvers, managers and administrators may approve
  their own timesheet, recorded as their own and never included in *Approve all on time*
  ([time for others](docs/TIME_CAPTURE.md#time-for-others)).
- **Our controls** (M27.3): the organization's own control catalogue, by its own IDs and names,
  with an owner and how often each is checked. A control is met when every result of the
  baseline rules chosen for it passes; the SOC 2, ISO 27001 and NIST 800-53 controls it maps to
  are a crosswalk that never changes its status. Every change adds a version; changing what
  counts as met needs a justification and, where review is required, someone else's approval
  ([OWN_CONTROLS.md](docs/OWN_CONTROLS.md)). Controls can be imported from a CSV or Excel
  spreadsheet, starting from a template, with a preview of what each row does; all rows or none
  ([importing](docs/OWN_CONTROLS.md#importing-a-spreadsheet)). Evidence items can support your
  own controls directly, kept with the control's version at the time; a control's page lists its
  evidence, including items for the framework controls it maps to
  ([evidence](docs/OWN_CONTROLS.md#evidence)). Assessments can be of your own controls, under the
  control's version at the time, and cite its status from its rules
  ([assessments](docs/OWN_CONTROLS.md#assessments)). Evidence gaps can be read by your own
  controls, evidence packages carry their assessments and gap rows, and the auditor report lists
  your controls mapped to its framework
  ([gaps, exports and the report](docs/OWN_CONTROLS.md#evidence-gaps-exports-and-the-auditor-report)).
- **Change requests as GitHub issues** (M27.2): on a GitHub connection, "Open as GitHub issue"
  opens one issue in a repository you choose through the connection's App, with a token narrowed
  to Issues write on that repository. Behind its own switch, `BALUARTE_GITHUB_ISSUE_WRITES` (Helm
  `github.issueWrites`), once the App's Issues permission is Read and write; sent once and audited
  as `issues.write` ([CHANGES_TO_REQUEST.md](docs/CHANGES_TO_REQUEST.md#github-issues)).
- **Change requests as GitLab issues** (M27.2): "Open as GitLab issue" opens one issue, the
  change as its title and the request's message as its description, in a project you choose (the
  findings' own project is suggested), and records the request as sent with the issue's address.
  Behind `BALUARTE_ISSUE_WRITES` with the GitLab write token; sent once and audited as
  `issues.write`. In the sandbox the fictional GitLab answers it, so nothing leaves the sandbox
  ([CHANGES_TO_REQUEST.md](docs/CHANGES_TO_REQUEST.md#gitlab-issues)).
- **Saved change requests** (M27.2): a change on Changes to request can be saved and followed
  as a request. "Copy as text" shows a message for an email or chat, saying what, who, why and
  where, and records it as sent; "Export as CSV" sends several. A request is marked done by the
  evaluation after all its findings are resolved, and can be withdrawn with a note. For past
  activity, "Request exceptions until it clears" asks for exceptions ending the day after the
  findings clear by themselves. Migration 0079; every step audited
  ([CHANGES_TO_REQUEST.md](docs/CHANGES_TO_REQUEST.md#saved-requests)).
- **Changes to request** (M27.1, [ADR-0030](docs/architecture/ADR-0030-compliance-officer-platform.md)):
  a new page in Fix groups the open findings by the one change that clears them, and says who
  makes it (an instance administrator, a group owner, a security policy project maintainer, a
  project maintainer) and where, with a link to the provider page. Past activity such as
  unreviewed merges shows the date its findings clear by themselves. Through
  `GET /api/v1/change-requests` ([CHANGES_TO_REQUEST.md](docs/CHANGES_TO_REQUEST.md)).
- **Removed projects close their findings** (M27.1): a project GitLab or GitHub no longer returns,
  missing from three project discoveries in a row, has its open findings resolved as "project
  removed", kept in history. If it comes back, it is judged again.

## [0.5.0]

The rest of M26's UI work ([roadmap](docs/ROADMAP.md#where-baluarte-stands)):
- one icon standard, with Baluarte's own icons where Tabler has no familiar picture, and
  home-screen icons;
- every page checked on a phone, with 44 px touch targets;
- the weekly digest's changes, "Show me" in help, and approve and next;
- a lost connection to GitLab or GitHub no longer raises warnings: results keep the last values
  read.

Upgrade with `helm upgrade … --version 0.5.0`, or with `BALUARTE_VERSION=0.5.0` for Compose.

### Upgrading

- **No migrations and no new settings.** Back up the database as usual before upgrading.
- **Collection alerts:** failed or stale collection no longer makes results unknown, notifies, or
  fails the "collection health" check. The only alert left is the worker stopping, shown to
  administrators. The freshness API's `alert.reason` is now always `overdue`.
- **Addresses:** renamed pages move to `/inbox`, `/fixes`, `/merged-changes`, `/capex-opex`,
  `/metrics` and `/own-security`. The old addresses redirect.

### Added

- **Baluarte's own icons**: baselines, applying a baseline, drift, change sets, label plans,
  release practices, CapEx/OpEx and evidence gaps now have icons drawn for them on Tabler's grid,
  in place of the borrowed ones. Template drift badges show a shape for every status.
- **Home-screen icons**: adding Baluarte to a phone's home screen shows the Baluarte mark, and
  browsers without SVG tab icons get a PNG one.
- **Weekly digest: this week** (M26, UX.8): the Monday digest opens with what changed: new
  findings, findings fixed, and the share of rules passing against a week ago.
- **"Show me" in help** (M26, UX.8): a help topic can point at the control it describes; the link
  opens the page and outlines the control for a moment.
- **Approve and next** (M26, UX.8): on a task's page, `a` moves to its Approve button (Enter still
  approves) and `n` opens the next task from the Inbox.

### Changed

- **A lost connection changes nothing**: Baluarte is not a monitoring system. When GitLab or
  GitHub cannot be reached, results keep being judged on the last values read (no more
  `collection_failed`, `collection_stale` or `target_collection_error` unknowns), and there is no
  warning, attention-strip message, notification or failing "collection health" check. Pages
  show "Showing last values" in a neutral colour. The only alert left is Baluarte's own worker
  stopping (no attempt in twice the interval), shown to administrators only.
- **Icons** ([standard](docs/ICONS.md)): one `Icon` component with a phone-first size scale and
  the same 1.5 px line at every size. Common actions (Approve, Reject, Save, Export, Delete, Edit,
  Add and others) carry their icon. Each page and status has its own icon, and the controls
  without a familiar picture are listed for a designer. Touch screens get 44 px targets, and the
  mouse gets 24 px. GitLab and GitHub links show their mark, and every link that opens a new tab
  ends with an arrow and says so to screen readers.
- **Phones** (checked on every page at 390 px with touch input): dropdowns, text boxes,
  disclosure toggles, checkbox rows and row links are 44 px tall on touch screens. The bottom
  bar's count sits on the icon, the open area tab scrolls into view, and code in compliance
  checks wraps instead of running off the screen.
- **Addresses** (M26, UX.8): renamed pages live at their new addresses: `/inbox`, `/fixes`,
  `/merged-changes`, `/capex-opex`, `/metrics` and `/own-security`. The old addresses, including
  `/remediation/<id>` and `/changes/<id>`, redirect, so bookmarks and links in earlier
  notifications keep working. Notification links use the new addresses.
- The Change area's tabs sit under headings: Baselines, Templates, Labels and Releases.

## [0.4.0]

Milestones M25 and M26 ([roadmap](docs/ROADMAP.md#where-baluarte-stands)):
- change sets and label plans on GitHub, each behind its own switch;
- role homes and a simpler UI: a home for each role, seven areas with tabs, one rotating attention
  strip, no dead ends, trends and weekly routines, one-page forms where people spend the most
  time, and page-by-page changes across the app.

Upgrade with `helm upgrade … --version 0.4.0`, or with `BALUARTE_VERSION=0.4.0` for Compose.

### Upgrading

- **Back up the database first.** Migrations `0076` and `0077` run in the migration Job (Helm) or
  the `migrate` service (Compose), as usual. `0076` keeps label taxonomy versions per connection;
  `0077` stores attention strip acknowledgements.
- **New switches, off by default:** `BALUARTE_GITHUB_TEMPLATE_WRITES` (Helm `github.templateWrites`)
  lets approved change sets write to GitHub, and `BALUARTE_GITHUB_LABEL_WRITES` (Helm
  `github.labelWrites`) lets approved label plans write. Label plans also need the GitHub App's
  Issues permission at Read and write. Leaving both off changes nothing.
- **Addresses:** signing in now opens Home at `/`; the posture dashboard moved to `/posture`.
  Renamed pages keep their old addresses, which redirect, so bookmarks keep working.

### Added

- **Page by page** (M26, UX.7):
  - Posture shows rule results as one bar with a key; each outcome's meaning is folded beneath.
  - An exception ending soon has **Reassess**, which opens its reassessment directly.
  - A finding's history folds runs of identical evaluations into one row.
  - `j` and `k` move through the rows of a list; `Enter` opens the focused row.
  - Connections lead with one health sentence; the technical rows are under **Details**.
  - Metrics bands the four delivery measures against DORA's elite, high, medium and low.
  - Reports start from templates ("Hours by initiative this quarter") that fill in the form.
  - Settings is grouped by task (sign-in, connections, governance, people, alerts, system).
  - Each control says what is holding it back and links to the next step.
  - Findings can be listed **By rule**, each rule with one fix plan for all its projects.
  - A baseline's rules are grouped by what they protect ("Who can merge", "Who can see").
  - Inventory shows collection as a badge, excludes or includes a project from its own row, and
    keeps monitoring scope on its own **Scope** tab.
  - Portfolio adds items from a button that opens a side panel.
  - Closing has a checklist for the month: ended, every hour priced, every cost classified.
  - The issue register leads with issues; each selection rule reads as one sentence.
  - Labels and label plans are tabs of one section; drift shows the label as it is and as it
    should be.
  - Timesheets shows your team by period: missing, short, submitted and approved at a glance.
  - Evidence starts from "What do you need to show?" (failing now, last quarter for SOC 2,
    exceptions in force, everything as CSV).
  - Manager opens with the recent trend of open findings, rules passing and changes reviewed.
  - A running timer stays in the header on every page.
  - The header's help opens the page's topic in a side panel.
- **Readiness meters** (M26, UX.6): Controls shows, per framework, how many of the controls rules
  can check are met. Not a certification: your auditor decides.
- **Signature views** (M26, UX.5):
  - Capacity opens with a heat map of people across the next six months, planned hours as a
    share of capacity, over-allocation in red.
  - Portfolio leads with a timeline: dated items as bars coloured by state; a bar opens its item.
  - My time has a grid: choose the work once, type a time under each working day, record them
    together.
  - A change set is built on one page. The projects it touches are previewed as the criteria
    change ("3 projects · Template version service@1"), and one button says what is missing.
  - Timesheets can approve all routine timesheets at once (first submissions sent within two days
    of the period's end), after one confirmation.
- **Quicker views** (M26, UX.5):
  - Sandbox persona cards say which home each person lands on.
  - The Inbox groups your tasks into Overdue, This week, Later and No deadline.
  - Exceptions opens with the approved exceptions ending in the next 30 days, soonest first.
- **Trends and habits** (M26, UX.4):
  - Posture's pass rate has a sparkline of recent evaluations and the change against a week ago
    ("▲ 2.5 points vs a week ago").
  - When one rule fails in three or more projects, Posture offers one fix plan for all of them.
  - Home says what changed since your last visit (new findings, findings fixed), remembered in
    this browser.
  - Each home shows the week's routine, ticked off when done: submit your week by Friday,
    approve last week's timesheets by Monday, give every open finding an owner, close last month.
  - Metrics has one-click periods (4 weeks, 12 weeks, 26 weeks, 1 year).
- **No dead ends** (M26, UX.3): an open finding links straight to the GitLab or GitHub page
  where it is fixed (**Fix in GitLab ↗**), such as merge request approval settings, protected
  branches or rulesets, code security, members, or a group's or organization's security settings.
  It also says that the result here updates with the next collection. Baluarte's own fix plans
  stay beside it. Inventory projects and groups link to their provider page. Each evidence gap
  offers **Add evidence** and **Start assessment**, which open those forms already set to the
  control and, for an assessment, the period.
- **Actions from the jump box** (M26, UX.2): besides pages, records and projects, the box at the
  top starts common actions: log time, start a timer, submit my week, approve timesheets, request
  an exception, plan a fix, new change set, new baseline, new label taxonomy, export evidence,
  close the month and collect now. Each matches other words too ("waive", "hours", "bulk"), and
  is offered only to people who can open its page. **⌘K** or **Ctrl+K** focuses the box from
  anywhere, as `/` does outside fields. `/governance/change-sets?new=1` opens the new change set
  panel.
- **A home for each role** (M26, UX.2): signing in opens **Home**, built around the question
  each job asks first. *My week* (everyone) shows time logged against the schedule and any running
  timer, next to what is waiting; *Team pulse* (managers) shows timesheets to approve and who has
  not submitted; *Fix queue* (analysts) ranks open findings, overdue first, then by severity and
  deadline; *Audit readiness* (auditors) shows, per framework in the compliance profile, the share
  of controls with no evidence gaps last quarter; *Month close* (finance) shows the next month to
  close and changes since the last close; *System health* (administrators) shows a setup
  checklist until it is done, each connection's health with a link to the provider, and the last
  good backup. People with several roles switch between their homes; Home remembers the last one.
  Posture moves to `/posture` (`g d`); `g h` opens Home.
- **Attention strip** (M26, UX.1): one strip under the header replaces the stacked banners for
  overdue items, failing collection, Baluarte's own compliance, the built-in admin account and
  development mode. It shows one message at a time, most urgent first, and moves on every 10
  seconds in a loop, holding still while the pointer or focus is on it or when reduced motion is
  asked for. Previous and next buttons step through the messages, and *Hide for 2 days* puts one
  aside for that person on every device (migration `0077`,
  `GET`/`PUT`/`DELETE /api/v1/attention/acknowledgements`); it comes back sooner if it gets
  worse. The sandbox banner becomes a **Sandbox** mark in the header.

- **Change sets on GitHub: write access** (M25.1): `BALUARTE_GITHUB_TEMPLATE_WRITES` (Helm
  `github.templateWrites`), off by default, will allow approved change sets to be applied to
  GitHub through the connection's App, separately from fixes. The Connections page shows a
  *Change sets* panel beside *Fixes for findings*. GitHub collection now stores repository topics
  and lists each repository's rulesets as evidence
  ([GITHUB_CHANGE_SETS.md](docs/GITHUB_CHANGE_SETS.md)).
- **Change sets built for GitHub** (M25.2): on a GitHub connection, protection and approval
  changes are left to people (a new `manual` skip, *Left to people*) when classic protection or
  another ruleset covers the default branch; enabling code scanning is `manual`; tags are
  synchronized as `key-value` topics.
- **Label plans on GitHub** (M25.4): with `BALUARTE_GITHUB_LABEL_WRITES` on (Helm
  `github.labelWrites`) and the App's Issues permission at *Read and write*, label plans create,
  rename and recolour labels on each GitHub repository, as on GitLab; nothing is deleted. The
  Connections page shows a *Label plans* panel.
- **Change sets applied on GitHub** (M25.3): with `BALUARTE_GITHUB_TEMPLATE_WRITES` on and the
  App's Administration permission at *Read and write*, approved GitHub sets are applied and rolled
  back like GitLab ones: visibility, topics, Baluarte's own ruleset for protection and approvals,
  secret scanning, push protection and Dependabot security updates (turning on Dependabot alerts
  first when needed). Making a public repository private must be acknowledged before applying.

### Changed

- **Findings open on the list** (M26, UX.3): saved views across the top (Open, Mine, Overdue,
  Excepted, All) show today's counts and make a regular review one click; each active filter is
  a chip whose × removes just that filter; the full filter form sits behind *More filters*.
- **Findings tell their story first** (M26, UX.3): a finding opens with one sentence saying
  what is wrong, why it matters (severity, deadline and the controls it affects as chips) and
  what to do (*Plan a fix*, *Fix in GitLab ↗*), before the detail and history.
- **Seven areas instead of 46 menu items** (M26, UX.2): the sidebar lists Home, Fix, Change,
  Audit, Plan, Team and Admin, plus Help. Each area opens at its first page, and its pages are
  tabs at the top of every page in it; you see only the areas and tabs your role can use. The
  Governance views (baselines, where they apply, GitLab security policies, templates, change
  sets, release practices, releases and baseline changes) are tabs of **Change**, each with its
  own heading, instead of a second tab row under one "Governance" heading. The caption above
  each page's title names its area.
- **Clearer names** (M26, UX.1): Dashboard is now **Posture**, Waiting for you **Inbox**,
  Remediation plans **Fixes**, Code changes **Merged changes**, Classifications **CapEx/OpEx**,
  Dashboards **Metrics**, and Baluarte compliance **Baluarte's own security**, in the menu, page
  headings, shortcuts and help. Addresses spelled like the names (`/posture`, `/inbox`,
  `/templates`, `/change-sets`, `/baselines`, `/fixes`, `/merged-changes`, `/capex-opex`,
  `/metrics`, `/label-plans`, `/own-security`, and `/waiting`) open the page, keeping any query.
- **Quieter freshness** (M26, UX.1): collection and evaluation status on Posture, Inventory,
  Findings and each finding is one line with a coloured dot and how long ago the data was
  collected or evaluated ("evaluated 13 days ago"), with the explanation behind *Details*; it
  opens by itself only when collection or evaluation failed. The inventory coverage caveat is a
  quiet line instead of a warning box.

### Fixed

- Reports and Metrics filters sit in a row across their card instead of against its right edge.
- **Settings** no longer says "GitLab is not connected" while connections exist; when the old
  single GitLab setting is empty, it points to the Connections page.
- **Reports and Metrics:** the filters sat in a column at the right edge of an empty card; they
  now run along the top.
- **Escape in a picker** inside a drawer, such as *New change set*, closes only the list of
  suggestions, not the whole drawer and what was typed.
- **Account menu:** after signing out, it no longer stays open for the next person to sign in.
- **Issue register:** a GitHub issue's link said "Open in GitLab"; it now names its provider.
- **Change sets in development mode:** the requester can approve their own set from the page, as
  the API already allowed in development mode.
- **Change sets on GitHub:** turning on security features was reported as failed although GitHub
  had applied it, because GitHub briefly reports the old settings after accepting the change. An
  accepted write that does not read back yet is now read again for up to 14 seconds.
- **Label taxonomies:** a workspace with both a GitLab and a GitHub connection could not define
  a taxonomy for the second one (500), because versions were unique per workspace. Migration
  `0076` makes them unique per connection, as they are numbered.
- **Label drift on GitHub:** a taxonomy whose scope named single repositories, rather than the
  organization, found no drift and could not plan. Each repository now counts when its own path is
  in scope.
- **Accounts:** ticking *Administrator* now shows Analyst, Auditor and Manager as included and
  locks them, since an administrator already holds everything they allow. Finance stays separate.
  Saved roles drop the included ones, whichever client sends them.
- A change set whose settings the database returned in a different order could be refused as
  stale at approval.

## [0.3.0]

Milestones M21 to M24 ([roadmap](docs/ROADMAP.md#where-baluarte-stands)):
- forms and actions: one page of everything waiting for you, pickers instead of typed IDs and
  paths, and forms in side panels and steps;
- GitHub against a live organization: the GitHub App created from Baluarte, GitHub releases, and
  webhooks through a relay for deployments GitHub cannot reach;
- local accounts with a built-in administrator, and GitHub sign-in;
- fixes for findings on GitHub, behind their own switch.

Upgrade with `helm upgrade … --version 0.3.0`, or with `BALUARTE_VERSION=0.3.0` for Compose.

### Upgrading

- **Back up the database first.** Migrations `0071` to `0075` run in the migration Job (Helm) or
  the `migrate` service (Compose), as usual.
- **The setup code and setup wizard are gone.** A deployment that already has users is unchanged
  and gets no `admin` account. A new installation starts with the local account `admin`, whose
  password must be changed at the first sign-in. Without an identity provider, `/api/v1/auth/me`
  and the protected endpoints answer 401 instead of 503.
- **Require MFA moved** to the compliance profile and now covers every sign-in. Migration `0074`
  carries a saved setting over; `BALUARTE_OIDC_REQUIRE_MFA=true` still turns it on.
- **New settings, all off or empty by default:**
  - GitHub fixes: `BALUARTE_GITHUB_WRITES` (Helm `github.writes`). It also needs the GitHub App's
    Administration permission raised to Read and write and accepted on GitHub.
  - GitHub sign-in: `BALUARTE_GITHUB_SIGNIN_*` (Helm `auth.github`), usually set up in Settings
    instead. The chart now passes `auth.publicUrl` and the session lifetimes without
    `auth.oidc` too.
  - Webhook relay: `BALUARTE_RELAY_POLL_SECONDS` (default 10), used only when a relay is set up.
- **Content security policy:** `form-action` now allows `https://github.com`, so the GitHub App
  can be created from the Connections page. A proxy that sets its own policy must allow it too.
- **Time entries need a unit** (45m, 1.5h, 1d); a bare number is refused.

### Added

- **Write access for fixes on GitHub** (M24.1): a GitHub connection's App can be allowed to apply
  approved fixes by raising its Administration permission to Read and write on GitHub and setting
  `BALUARTE_GITHUB_WRITES=true` (Helm `github.writes`), separately from the GitLab write
  switches. Installation tokens are now narrowed to their purpose: collection asks GitHub for
  read-only permissions, and a fix asks for Administration write on one repository. The
  Connections page shows whether fixes are allowed and how to allow them.
- **Fixes for findings on GitHub** (M24.2): remediation plans for a GitHub connection make a
  public repository private, or add an active ruleset named `Baluarte: protect <branch>` that
  stops deletion and force pushes of the default branch and takes changes by pull request, with
  no bypass. Once approved by someone else, the worker applies each step once with a token for
  that repository alone and reads it back; an existing protection or ruleset is never changed.
  Applying is refused with `github_writes_disabled`, `github_app_required` or
  `github_write_permission_missing` when the switch, the App or its permission is missing
  ([GITHUB_FIXES.md](docs/GITHUB_FIXES.md)). A plan that fixes both protects the branch before
  making the repository private, because GitHub Free has no branch rules for private
  repositories, and a step GitHub refuses for the organization's plan is left out of date
  without stopping the others (M24.3).

- **GitHub sign-in** (M23.3): members of one GitHub organization can sign in with their GitHub
  account, with roles from the organization's teams, mapped in **Settings → GitHub sign-in** for
  the default workspace and under Workspaces for the others. Baluarte uses an OAuth App owned by
  the organization, asks only for `read:org`, identifies people by their GitHub user ID and
  revokes the token after sign-in. With Require MFA on, GitHub sign-ins continue to the built-in
  authenticator. Migration `0075`; endpoints `/api/v1/auth/github/login`,
  `/api/v1/auth/github/callback` and `/api/v1/settings/github-signin`; environment variables
  `BALUARTE_GITHUB_SIGNIN_*`; a new help topic, *Setting up GitHub sign-in*.
- **Logo, footer and About page**: the Baluarte logo appears in the sidebar, the header, the
  browser tab and the README. Every page has a copyright footer linking to a new About page
  (`/about`, also before sign-in) with details of Open Range Labs, LLC.
- **Local accounts and the built-in administrator** (M23.1): people can sign in with a username
  and password kept by Baluarte, as well as, or instead of, an identity provider. A new
  installation has one local account, `admin`, with the password `adminO123`, which only lets it
  choose a new password at its first sign-in. While `admin` can sign in, administrators see a
  banner and the compliance control *The built-in administrator is disabled or deleted* is not
  met. Passwords are hashed with scrypt; 5 wrong passwords in a row lock an account for 15
  minutes; with Require MFA on, local accounts also give a code from the built-in authenticator.
  Signed-in local accounts change their own password from the account menu. Migration `0073`.
  New endpoints `GET /api/v1/auth/methods`, `POST /api/v1/auth/local/login`,
  `GET`/`POST /api/v1/auth/local/password` and `POST /api/v1/auth/password` (docs/SIGN_IN.md).
- **Managing local accounts** (M23.2): Administration → Accounts lists local accounts and lets
  administrators of the default workspace create them with a temporary password, give them roles
  in each workspace, reset a password, disable, enable and delete them. Disabling, deleting, a
  reset and a role change sign the person out. Nobody disables, deletes or resets their own
  account, and the last enabled local administrator stays while no identity provider group is
  mapped to administrators. Deleting keeps the person's name on their audit events and records.
  New permission `users:manage` and endpoints under `/api/v1/accounts`; audit events
  `accounts.*`. The built-in admin banner links to the page.

- **GitHub accepted against a live organization** (M22.6): one baseline evaluates a GitLab
  instance and a GitHub organization in the same workspace, with GitHub changes arriving through
  scheduled collection and through the relay. On a GitHub connection the baseline pages and
  policy changes say *organization* rather than *instance*, and the dashboard's coverage note says
  which repositories the App installation can read. Policy changes in the API now carry their
  connection's `provider`, and the workspace list carries each connection's `provider`. The
  Webhook panel says how to check the whole path from GitHub.

- **Webhooks through a relay** (M22.5): a deployment GitHub cannot reach can still get webhooks
  in seconds. GitHub sends each delivery to a small relay on the internet, and the worker pulls
  it from inside the network every few seconds, checks GitHub's signature and processes it as a
  direct delivery; nothing inbound is opened. The Webhook panel on a GitHub connection offers
  *Directly* or *Through a relay*, with *Test relay*, the relay's health and a pull token shown
  once. A ready-made relay for a free Supabase project (`deploy/webhook-relay/supabase`) and a
  guide for implementers who do not use a command line (`docs/WEBHOOK_RELAY.md`), with the open
  relay contract for other hosts. Migration `0072`. New endpoints under
  `/api/v1/connections/{id}/webhook/relay`; `BALUARTE_RELAY_POLL_SECONDS` (default 10).
- **GitHub releases** (M22.4): release practices and the release rules now judge GitHub
  repositories. Each production deployment made by an Actions workflow is recorded with whether
  it deployed a tag, who pushed it, who approved the environment and when the job was released,
  who deployed it and the GitHub release. Each repository's tag rulesets and environments
  (required reviewers, *Prevent self-review*) are read with change evidence. On GitHub,
  `gitlab.deployment.triggerer_cannot_approve` judges *Prevent self-review* on production
  environments. Read-only; no migration and no new App permission.
- **GitHub App from Baluarte** (M22.3): *Create the App on GitHub* on the Connections page opens
  GitHub with a private, read-only App already filled in. An owner of the organization creates it
  there, then installs it. GitHub hands the App's private key straight to Baluarte, which seals
  it, so nobody copies an App ID, an installation ID or a key. The installation GitHub reports is
  checked with GitHub before it is trusted. An App created but not installed waits on the
  Connections page to be installed or forgotten. The App has no webhook, because most
  deployments sit on a private network GitHub cannot reach. Migration `0071`. The page's
  `form-action` policy now allows `https://github.com`. New endpoints under
  `/api/v1/connections/github/app`.
- **Waiting for you** (M21.1): one page, `/reviews`, lists every decision and task waiting for
  the signed-in person, with the action that settles each. The review queue now also holds
  template change sets and exceptions, evidence items, control assessments, cost classifications
  and timesheets; tasks are a rejected or missing timesheet, the next month to close and
  findings the person owns that are due within a week. A count shows beside the menu entry and
  in the browser title, the dashboard opens with it, and a banner shows on every page while
  anything is overdue. New endpoints: `GET /api/v1/waiting` and `GET /api/v1/waiting/counts`.
- **Pickers for groups and projects** (M21.2a): fields that asked for group paths, project paths
  or numeric GitLab project IDs as text now search the monitored inventory and offer what exists,
  by path. This covers evidence exports, the auditor report, audit packages, label and issue
  plans, change sets, new remediation plans, the time report and the findings, exceptions and code
  changes filters. Forms send the same values as before.
- **Pickers for everything else that named something** (M21.2b): controls (by ID or title),
  currencies (by code or name), tags, template versions, baselines, labels, assignees, audit log
  actors and the sign-in amr and acr values are chosen from what exists. Labels a rule may name
  before any issue carries them can still be added. New read endpoints:
  `GET /api/v1/framework-controls`, `GET /api/v1/register/labels`,
  `GET /api/v1/register/assignees`, `GET /api/v1/time/labels` and
  `GET /api/v1/audit-events/actors`.
- **Work item search** (M21.3): classifications, portfolio links and time records find a project,
  epic, issue or merge request by its title, showing its kind, reference and state, instead of
  asking for `group/project#12`-style references. A full reference can still be typed. New
  endpoint: `GET /api/v1/work-items`.
- **Forms in side panels** (M21.4a): Rates, Calendars and People show their lists with one primary
  action ("Add a rate", "Add a schedule", "Add a person"); every form opens in a side panel instead
  of sitting on the page. Submit buttons say what they do and, while disabled, why. Rarely used
  fields are folded under "More options", with a count of those set. Empty lists offer to add the
  first item. Managing a person opens one wide panel that stays open as changes are made.
- **Change sets in four steps** (M21.4b): "New change set" opens a side panel that asks what to
  change, where, shows the projects it would touch, then asks for the title and rationale before
  "Submit for approval". Each step says what it still needs; rarely used criteria are folded.
- **Plainer words** (M21.5): one-line page subtitles with a link to help; drift and lifecycle
  states in words ("Differs", "Waiting for approval") instead of codes; pickers instead of typed
  group paths and finding IDs. The dashboard lists up to three things waiting for you, each with
  its button, and a waiting timesheet opens straight to its review. Closing names the month.

### Changed

- **Helm and Compose know GitHub sign-in** (M23.4): the chart's `auth.github` values and the
  Compose API service's `BALUARTE_GITHUB_SIGNIN_*` variables. The chart now passes
  `auth.publicUrl` and the session lifetimes even without `auth.oidc`, so a deployment that
  signs in only with GitHub or local accounts gets the right callback URL.
- Time entries need a unit (45m, 1.5h, 1h 30m, 1d): a bare number such as "8" is refused, because
  it was recorded as minutes when hours were meant.
- **Require MFA applies to every sign-in** (M23.2): it moved from Settings > Identity provider to
  the compliance profile (Settings > Compliance, `require_mfa`), and covers identity provider and
  local account sign-ins alike. Migration `0074` carries a saved setting over.
  `BALUARTE_OIDC_REQUIRE_MFA=true` still turns it on, now for every sign-in. The identity
  provider settings keep the preset, `amr`, `acr_values` and the authenticator-app fallback;
  `require_mfa` is no longer part of `/api/v1/settings/oidc`.

### Fixed

- **Last sign-in of a new local account:** it was recorded when the temporary password was
  accepted, before the person had chosen their own; it is now recorded once they have.
- **GitHub change links:** a GitHub change's detail page labelled its link "In GitLab"; it now
  says "On GitHub".
- **GitHub mergers:** who merged a pull request was never recorded, because GitHub's pull request
  listing leaves it out. Baluarte now reads it from each merged pull request. Found by recording a
  real test organization (M22.1, M22.2).
- **Light theme:** the sidebar (and its top bar on tablets) was white under white text, hiding the
  logo, the title and the navigation. It is dark in both themes now. The account avatar in the
  header has a tint, so its initials no longer fade into the header.

### Removed

- **The setup code and setup wizard.** A new installation is set up by signing in as `admin`
  and using Settings. `baluarte-setup-code`, the `/setup` page and `/api/v1/setup/*` are gone,
  and migration `0073` drops `setup_session` and the code columns of `setup_state`. An upgraded
  deployment that already has users gets no `admin` account. Without an identity provider,
  `/api/v1/auth/me` and the protected endpoints now answer 401 instead of 503.

## [0.2.0]

Milestones M11 to M20 ([roadmap](docs/ROADMAP.md#where-baluarte-stands)):
- workspaces and several connections, the auditable issue register, GitHub.com, configuration
  templates and change sets, and release governance;
- assessments and evidence management, time capture and approval, CapEx/OpEx and labor cost, and
  portfolio planning;
- reporting, the hardening steps (TLS, off-site and provable backups, MFA), and a sandbox with
  fictional data.

Upgrade with `helm upgrade … --version 0.2.0`, or with `BALUARTE_VERSION=0.2.0` for Compose.

### Upgrading

- **Back up the database first.** Migrations `0028` to `0070` run in the migration Job (Helm) or the
  `migrate` service (Compose), as usual. Existing data moves into a `default` workspace and its
  GitLab connection; nothing is re-keyed, and every recorded digest still verifies.
- **New role: `finance`.** Rates, classifications, costs, closing and finance reports belong to it;
  administrators do not see rates. Map identity provider groups to it with
  `BALUARTE_OIDC_FINANCE_GROUPS` (Helm `auth.oidc.financeGroups`).
- **New settings, all off or empty by default:**
  - Writes: `BALUARTE_REMEDIATION_WRITES` and `BALUARTE_TEMPLATE_WRITES` (Helm
    `gitlab.remediationWrites` and `gitlab.templateWrites`) each need their own write token.
  - MFA: `BALUARTE_OIDC_PRESET`, `BALUARTE_OIDC_REQUIRE_MFA`, `BALUARTE_OIDC_MFA_AMR`,
    `BALUARTE_OIDC_ACR_VALUES` and `BALUARTE_OIDC_MFA_TOTP` (Helm `auth.oidc.mfa`).
  - Evidence: `BALUARTE_EVIDENCE_CHECK_HOSTS` and `BALUARTE_ISSUE_ATTACHMENT_MAX_BYTES` (Helm
    `evidence.checkHosts` and `issueRegister.attachmentMaxBytes`).
  - Backups: off-site backup and restore test settings (`BALUARTE_BACKUP_S3_*` and
    `BALUARTE_RESTORE_*`; Helm `backup.offsite` and `backup.restoreTest`).
  - Sandbox: `BALUARTE_SANDBOX`, which is only for the sandbox overlay. A database is marked `live`
    or `sandbox` by migration `0070`, and the API and worker refuse to start when the setting and
    the mark disagree.
- **Helm resources:** the API and the worker now request 256 MiB of memory with a 512 MiB limit
  (were 128 and 256 MiB). Raise any namespace quota to match.
- **GitHub webhooks** arrive at `/api/v1/webhooks/github/<connection id>` on the public URL,
  authenticated by their signature rather than a session. They are optional. If a proxy in front of
  Baluarte allows only some paths, allow this one to use them.
- **Deployment settings** (identity provider, primary GitLab, write tokens, notifications, audit
  shipping, compliance) can be changed only while acting in the default workspace.

### Added

- The sandbox in one command (step M20.4, [SANDBOX.md](docs/SANDBOX.md#as-built-m204)): the
  quickstart and README start with the sandbox. A smoke test in CI starts it, signs in as every
  persona, checks findings, a closed month's costs and a sandbox-marked export manifest, and checks
  that adding a connection is refused. An in-app help topic says what to try as each persona.
- Sandbox data for people and money (step M20.3,
  [SANDBOX.md](docs/SANDBOX.md#as-built-m203)): the seed adds departments, cost centers, a work
  schedule, holidays and eleven people. It records three months of time, both native and logged in
  the fictional GitLab, and submits weekly timesheets, which the manager approves, rejects once and
  leaves one waiting, with one week missing. Finance adds rates in two currencies, a
  capitalization policy, phases and approved classifications (one left pending), and closes two
  months with a correction posted as an adjustment. The manager plans a portfolio with links,
  teams, allocations, risks, assumptions and a budget.
- Sandbox data for governance (step M20.2, [SANDBOX.md](docs/SANDBOX.md#as-built-m202)):
  `baluarte-sandbox seed` fills a new sandbox with Tidewater Ledger, a fictional company with a
  GitLab instance and a GitHub organization that answer in-process. The real collection jobs and
  rule engine record its inventory, change evidence, register issues and findings, and the
  personas, acting through the API, add exceptions, finding owners and deadlines, evidence, an
  assessment, a template and a proposed change set. The Compose overlay's `sandbox-seed` service
  runs it.
- Sandbox mode (step M20.1, [SANDBOX.md](docs/SANDBOX.md#as-built-m201)): `BALUARTE_SANDBOX`
  and a `live`/`sandbox` mark in the database (migration `0070`) that must agree before the API
  serves or the worker runs. In the sandbox, connections, collection, provider writes,
  notifications, audit shipping, webhooks, evidence link checks and identity provider sign-in
  are refused, and people sign in as one of six fictional personas. A banner and `[Sandbox]`
  title mark every page; manifests, the verifier and the auditor PDF mark sandbox output.
  `baluarte-sandbox init` and `deploy/compose/sandbox.yaml` start it. `/health`, `/ready` and
  `/auth/me` report the environment.
- Plan for M20, the sandbox and v0.2.0 ([SANDBOX.md](docs/SANDBOX.md),
  [ADR-0023](docs/architecture/ADR-0023-sandbox.md)): a separate, clearly labelled deployment of
  fictional data that needs no provider or credentials, then the v0.2.0 release.
- Reporting acceptance (step M19.6): an automated test of the reporting workflow, from
  departments, cost centers and a February fiscal year through every dimension, drill-downs
  recalculated from rates, exchange rates and classifications, the capitalization schedule and
  budgets against the reconciliation and a closed month, verified CSV and .xlsx exports and DORA
  metrics, to a manager's withheld aggregates. M19 is done.
- Navigation by product area (step M19.5): the sidebar and the help guide group pages into
  overview, connections and inventory, templates and bulk changes, policies and findings,
  compliance and evidence, portfolios, time and approvals, finance and closing, reports and
  administration, with Templates and Change sets in the sidebar; paths and permissions are
  unchanged. Each report and dashboard has a help topic showing its definitions as the API states
  them (new `GET /api/v1/reports/dashboards`).
- Engineering and security dashboards (step M19.4): deployment frequency, lead time, change
  failure rate (rollbacks and reverts) and time to restore, each only where its source data
  exists and otherwise unavailable with the reason, beside review coverage and pipeline pass
  rate; findings, exceptions and rule results by week, with rule coverage and evidence gaps; by
  project, team or initiative, never by person, and every figure lists what it counts
  (`/api/v1/reports/dashboards`). New `incident_labels` change evidence setting. No migration.
- Finance reports and exports (step M19.3): a capitalization schedule with adjustments to closed
  months counted where posted; labor cost and fiscal reconciliation presets; department and cost
  center budgets set by finance (migration `0069`) and budget versus actual for them and
  initiatives; every report exports as CSV or an .xlsx workbook in a zip with its definition, a
  manifest and SHA-256 digests (XlsxWriter added). The hours report now respects
  `BALUARTE_TIME_PER_PERSON`.
- Report engine (step M19.2): hours and labor cost reports by up to two of person, team,
  department, cost center, project, epic, category, initiative, program, portfolio, month and
  fiscal period (and classification or worker kind for cost). Each result carries its formulas,
  sources, limitations and per-month coverage, and every figure drills down to the lines it sums
  (`/api/v1/reports`, Reports page). People and pay follow the reader's access, with small
  groups' money withheld below finance.
- Organization and fiscal dimensions (step M19.1): departments and cost centers kept by
  administrators and set on people from dates, so past months keep the organization people had
  then; a fiscal year start month set by finance, with three-month quarters grouping whole months
  (migration `0068`, `/api/v1/organization`). Both are refused inside closed months.
- Portfolio planning acceptance (step M18.6): an automated test of the portfolio workflow, from
  an initiative linked to GitLab and GitHub work, with a dependency, risk, assumption and two
  allocated teams, through approved time and a finance budget, to a manager's aggregate view
  with a one-person total withheld and figures that agree with the M17 reconciliation. M18 is
  done.
- Time, budgets and cost per initiative (step M18.5, migration `0067`): approved time placed on
  initiatives by their links, its cost read as the reconciliation reads it and rolled up to
  programs and portfolios; estimates from allocations kept apart; versioned budgets set by
  finance with budget versus actual. Managers see aggregates (`portfolio:costs`): money from
  fewer than three people is withheld, as is any total it could be worked out from. A Portfolio
  costs page under Planning.
- Teams, capacity and allocations (step M18.4, migration `0066`): teams with dated membership
  and a lead; monthly capacity from work schedules less holidays and approved leave; allocations
  of people and teams to initiatives by month, with over-allocation shown, not refused; planned
  hours labeled as estimates beside approved time. A Capacity page under Planning for
  administrators and managers.
- Dependencies, risks, assumptions and delivery status (step M18.3, migration `0065`):
  `blocks` and `relates` dependencies between initiatives and milestones with cycles refused and
  late prerequisites flagged; risks with likelihood, impact, owner and review date (accepting
  needs a reason); assumptions checked by a date and marked held or broken; and managers' status
  reports shown beside provider delivery and milestone dates, never combined into a score.
- Links to provider work (step M18.2, migration `0064`): initiatives and milestones link
  GitLab and GitHub projects, epics, issues and merge or pull requests, read-only and
  effective-dated. A work item belongs to one initiative at a time; the most specific link wins
  (issue, then epic, then project). Delivery shows open and closed issues and merged merge
  requests as last read, with unknown work and partial coverage stated, on the Portfolio page.
- Portfolio planning structure (step M18.1, migration `0063`): portfolios, programs,
  initiatives and milestones at fixed levels, with owners, states, priorities, dates and
  product labels on initiatives. Every change is kept field by field with who, when and why;
  items are never deleted. `portfolio:read` (every role but auditor) and `portfolio:manage`
  (administrators and managers). A Portfolio page under a new Planning group.
- Labor cost acceptance (step M17.6): an automated test of the time and finance workflow, from
  approved time and finance-approved classifications to costs for an employee and a contractor
  in another currency, a reconciled month, a close, a later correction posted as an adjustment,
  and the closed month reproduced unchanged from its export. M17 is done.
- Reconciliation and finance exports (step M17.5): a month's labor cost by person and by
  project and epic over the same lines, which agree to the same total, with provisional and
  unpriced amounts, periods not approved, missing time and timesheets waiting for approval.
  A closed month shows its frozen lines and the adjustments posted to it. Finance can download
  the month (`costs:export`, audited) as CSV and JSON Lines with the timesheet decisions behind
  the lines, a manifest and SHA-256 digests. A Reconciliation page shows both views side by side.
- Period closing (step M17.4, migration `0062`): finance closes calendar months in order
  (`periods:close`), freezing their cost lines with the rates, exchange rates and
  classifications used, and listing time not yet approved. Nothing new takes effect inside a
  closed month; later changes (late approvals, corrections, ended rates, classifications
  approved after the close) are posted as adjustments to the month when the next month closes.
  Only the latest closed month reopens, with a reason. A Closing page shows closes and changes
  waiting to be posted.
- Labor cost (step M17.3): approved timesheet lines priced at each person's rate in force,
  converted with the exchange rate of the work date and split into CapEx and OpEx by the
  classification that applies, in decimal arithmetic rounded half-even once per line. Lines are
  actual, provisional (classification pending) or unpriced (no rate or exchange rate, with the
  reason); leave is never priced. `GET /api/v1/finance/costs` and a Labor cost page give a
  month's totals, totals by person and the lines, for finance only (`costs:read`).
- CapEx/OpEx classification (step M17.2): administrators, managers and finance propose how time
  on a project, epic, issue or work category is treated from a date (CapEx, OpEx, or mixed with
  a percentage), and finance approves or rejects citing a capitalization policy version, never
  their own. Finance keeps policies with dated versions and each project's phase. The most
  specific approved classification applies (issue, epic, project, category); a category marked
  always OpEx and a preliminary or post-implementation phase make time OpEx; unclassified time
  is pending, never CapEx. A Classifications page shows unclassified approved time, waiting
  proposals and approvals under a replaced policy version (migration `0061`).
- Rates for labor cost (step M17.1): a `finance` role from its own identity provider groups
  (`BALUARTE_OIDC_FINANCE_GROUPS`, Helm `auth.oidc.financeGroups`), with `rates:read` and
  `rates:manage`, which administrators no longer hold by being administrators. Finance sets one
  reporting currency, adds dated exchange rates, and keeps each person's hourly rate from a date
  (employee or contractor, any currency, a loaded-cost factor); rates are never edited, only
  superseded or ended with a reason. A new Rates page flags people without a rate and rates
  without an exchange rate. Audit entries for rates never carry the amounts (migration `0060`).
- Time capture acceptance and exports (step M16.6): an end-to-end test of one developer's week
  (GitLab logs, native entries, a timer across midnight, submit, approve, correct, approve
  again). Earlier timesheet versions stay readable (`version` on
  `GET /api/v1/time-capture/timesheets`), and an approved correction lists what it changed.
  The evidence export with `include_people` adds `timesheets` and `timesheet_lines` (export
  format v6, manifest v8): everyone's for administrators, the people they approve for a manager;
  `baluarte-verify-export` recomputes the line and timesheet digests.
- Missing and unallocated time (step M16.5): the Timesheets page lists, for the people you
  approve (everyone, for an administrator), ended periods not submitted after a grace period,
  time short of the schedule net of holidays and leave, entries without the work item their
  category needs, and GitLab time logged under usernames no person is linked to
  (`GET /api/v1/time-capture/timesheets/missing`). A new daily notification,
  `timesheets_missing`, counts missing timesheets by period for the channels and can email each
  person and their approvers once per timesheet (migration `0059`).
- Timesheets (step M16.4): from a period's last day, a person submits their timesheet, which
  fixes their entries and, on days their issue time comes from GitLab, their GitLab time logs,
  with the deployment's rounding (off by default) and a digest. The period is then locked. Their
  approver or backup approves it, or rejects it with a reason so a new version can be submitted;
  an administrator may step in, recorded as such, and nobody decides their own. A correction of
  an approved timesheet is a new version with a reason, and the old one is kept, superseded.
  Changes in GitLab after approval are listed, never applied. A new Timesheets page lists those
  waiting for you. Migration `0058`.

- Native time (step M16.3): a new My time page lets each person record their work and leave,
  by entry or with a timer, against their expected hours for the period. Entries are kept to the
  minute in a work category, for a GitLab project, issue, merge request or epic written as a
  reference (`group/project#12`), or nothing. Issue time is refused on days it comes from time
  logged in GitLab, so it is never counted twice. One timer runs at a time; a timer past
  midnight records one entry per day, and one left running more than a day is stopped at the end
  of its first day and flagged. Administrators keep work categories on the Calendars page.
  Migration `0057`.
- Calendars for time capture (step M16.2): a new Calendars page under Admin sets the timesheet
  period for every workspace, weekly from a chosen weekday or monthly, from the first day of a
  later period, with its history kept. It also holds work schedules (expected hours per
  weekday), holiday calendars and leave types (seeded with vacation, sick and unpaid). On the
  People page, each person follows a schedule and a holiday calendar from a date, and the API
  gives each person's expected time per day. Migration `0056`.
- People for time capture (step M16.1): administrators keep the people whose time is recorded on
  a new People page. Each person is linked to a Baluarte user (or none) and has a time zone,
  provider usernames confirmed as theirs, a source of record for issue time from a date (time
  logged in GitLab, or entries in Baluarte, never both), and a time approver with an optional
  backup. Baluarte suggests links for people who signed in through the same GitLab and lists
  usernames with time no one is linked to, but never links anyone by itself. Imported time
  still counts exactly as before until timesheets arrive in M16.4. Migration `0055`.
- Assessments and evidence in exports (step M15.6, completing M15): the audit-period evidence
  package (format `baluarte.evidence-package/v3`) and the issue register export (format
  `baluarte.register-export/v2`) add framework versions, approved control assessments for the
  period with every citation and its digest, accepted evidence items, and each item's file as
  `evidence/files/<sha256>`. Restricted items are included only for requesters who may read
  them; the rest are listed by ID. A package naming a framework adds `evidence_gaps.csv`.
  `baluarte-verify-export` checks each evidence file against its name, each citation against
  what it cites, and that no assessment was reviewed by its assessor outside development mode.
  No migration.
- Exceptions reassessed before they expire (step M15.5b): an approved policy or template
  exception can be reassessed, as a new request citing it with its own justification and
  expiry, approved by someone other than its requester. Approving it ends the old one as
  `replaced` and moves its findings across in the same transaction, so nothing lapses or is
  extended silently. A new daily notification, Exceptions ending soon, lists approved
  exceptions ending within the chosen days (default 14) once each, to the chosen channels and
  by email to each exception's requester and approver. Migration `0054`.
- Finding owners and deadlines (step M15.5a): each finding has an owner and a deadline, by
  default the day it opened plus the days for its severity (critical 7, high 30, medium 90,
  low 180; Settings, Finding deadlines). The owner, administrators and managers of the
  project's groups change them with a reason, kept as history and audited (`finding.assigned`).
  Overdue findings are marked and filtered in the findings list and counted on the Dashboard
  and in the manager space, and a new daily notification lists them, once per deadline, to the
  chosen channels and by email to each owner. New permission `findings:manage` (administrators,
  managers). Migration `0053`.
- Evidence gaps (step M15.4): for a framework and a period, each control with missing, stale,
  inaccessible or incomplete evidence and why, on the new page Evidence, Evidence gaps and at
  `GET /api/v1/evidence-gaps`. Worked out from evidence items, collected results and
  assessments as they stand; nothing is stored and there is no migration.
- Control assessments (step M15.3): an assessor's conclusion about a control for a period
  (effective, partially effective, not effective or not tested) with a narrative, citing
  accepted evidence items, observations, changes, template change sets or the control's
  automated status, each with a rationale and the digest of what was cited. Someone other than
  the assessor approves or rejects it (`assessments:review`); approved assessments never change,
  and a later one supersedes. The control page shows the latest approved assessment beside the
  automated status, and says when they disagree. Retention keeps what an assessment cites. New
  page Evidence, Assessments; new permissions `assessments:write` and `assessments:review`.
  Migration `0052`.
- Evidence items (step M15.2): files (PDF, images, text, CSV, JSON and Office documents, up to
  25 MiB, judged by their content and stored once by SHA-256 in the database) and links, each
  linked to controls in a framework version, with an owner, period, freshness date and an
  optional restriction to reviewers. A draft is submitted and then accepted or rejected by
  someone else (`evidence:review`); decided items never change, and corrections supersede
  them. Links are checked only against hosts listed in `BALUARTE_EVIDENCE_CHECK_HOSTS`
  (`evidence.checkHosts` in the chart). Retention removes old items' files but keeps the record.
  New page Evidence, Evidence items; new permissions `evidence:manage` and `evidence:review`.
  Migration `0051`.
- Framework versions as data (step M15.1): each framework edition and its controls are stored,
  one version per framework is current, and control mapping changes and issue mappings record
  the version they were made against (shown in the API and the register export). A later
  edition is added beside the current one. An organization can describe a control in its own
  words on the control page (In our words), kept per workspace and audited; titles stay
  Baluarte's paraphrases. New endpoints under `/api/v1/frameworks`. Migration `0050`.
- Change set records (step M14.6, finishing configuration templates): a change set now needs a
  rationale (20 to 2,000 characters, never changed), and records each apply, continue and
  rollback with who started it. Whoever approved a set can no longer apply, continue or roll it
  back; the database enforces this, and development mode lets an approver do it while recording
  that. The change set page shows the record: why, who requested, approved and ran it, the
  template versions and the controls its settings support. Audit-period evidence packages
  (format `baluarte.evidence-package/v2`) add `change_sets.csv` and `change_set_items.csv` for the
  sets active in the period, with each change's result and each skip (such as an approved
  exception), and `baluarte-verify-export` checks that no approver ran a set. Migration `0049`.
- Pipeline starter approval (release governance step RG.5): the baseline rule
  `gitlab.deployment.triggerer_cannot_approve` fails when GitLab lets whoever started a pipeline,
  such as a release tag's creator, approve its deployments, and is unsupported without deployment
  approvals (Premium or Ultimate). The template setting
  `deployments.forbid_pipeline_triggerer_approval` holds it: drift is judged by the rule, and
  change sets turn the project setting off (or back), read again before writing and rolled back
  on request, under the template write switch. It maps to SOC 2 CC8.1, ISO/IEC 27001 A.8.32 and
  NIST AC-5 (control mapping version `2026.11.3`), and the baseline editor offers it, off by
  default. The release governance guide shows a template that closes the merge-request gap of
  tag releases.
- Audit release export (release governance step RG.4): **Governance, Releases** lists recorded
  production releases with who started, approved and deployed each, and builds an audit release
  for one: a ZIP with the release, its notes, the practice and judgment, the release protections
  in force, the merge requests since the previous production release with approvals, pipelines
  and tests, every observation it rests on, and the release pipeline's reports (test report,
  SBOM, security scans) read from GitLab read-only, at most 10 MB each and 50 MB per release, the
  rest listed with why. Never source code. `baluarte-verify-export` checks it offline; it is
  audited as `release.export_created` and `release.export_completed`. Needs `evidence:package`.
- Release checks (release governance step RG.3): the baseline rule
  `gitlab.release.follows_practice` judges each production release against the project's
  release practice: the ref it expects, a protected tag for a tag practice, the required
  deployment approvals given before it finished, no approval by whoever started the release or
  by the deployer unless the practice allows it, and a reviewed change when required. Failing
  releases name who started, approved and deployed them; what cannot be read is unknown, and a
  project with no practice is unknown. The result rests on the deployment and change
  observations and the release protections observation, each checked before it is stored. It
  maps to SOC 2 CC8.1, ISO/IEC 27001 A.8.32 and NIST CM-3 and AC-5 (control mapping version
  `2026.11.2`), and the baseline editor offers it, off by default.
- Release practices (release governance step RG.2): **Governance, Release practices** defines
  how projects are meant to reach production, from three presets (merge request to the default
  branch; protected release tag with deployment approval; release branch) or a custom practice,
  with ref patterns, environments, required approvals and who may approve. A practice is assigned
  to the connection, a group or a project, nearest first, and each project's production
  deployments of the last 90 days are compared with it: follows, differs (with the refs it did
  not expect), not known or no releases. Changes are audited (migration `0048`).
- Release evidence (release governance step RG.1, read-only): each production deployment now
  records who GitLab says deployed it, whether it deployed a tag, its deployment approvals
  (GitLab Premium or Ultimate), who started its pipeline (for a tag, the tag's creator) and the
  tag's GitLab release. Deployments recorded earlier are read again once. The change-evidence job
  also records each project's protected tags, protected environments (the project's and its
  groups') and whether the pipeline triggerer may approve deployments.

- Tags to GitLab topics, only when asked: a change set can synchronize chosen tag keys to
  project topics as `key:value`, adding what tags call for and removing stale topics of those
  keys while keeping every other topic. It is reviewed, applied with the template write token,
  verified and rolled back like other change sets. Project discovery now collects topics
  (migration `0047`).
- Automatic drift proposals: a template assignment can be set to **propose fixes for drift
  automatically**. After each evaluation Baluarte builds a change set for the drifting settings
  that assignment decides, marked as proposed by Baluarte, for people to approve and apply as
  usual; nothing is approved or applied automatically. An open or identical rejected proposal
  is not repeated (migration `0046`).
- Fixing template drift: a change set can take each project's own effective settings (its
  templates and overrides) instead of one template or set of values, and each change names the
  template and assignment that decided it. **Propose a fix** on a project's drift, or for all
  drifting projects, builds one for review. Applied changes are checked again against the
  evidence discovery collects after the run: verified, changed again, awaiting collection or
  cannot tell.
- Built-in TOTP when MFA is required and the identity provider does not prove it: an
  authenticator app (such as Authy) is set up at the first sign-in, with 10 one-time recovery
  codes. Codes are never accepted twice, and 5 wrong codes end the sign-in. Administrators
  reset a lost authenticator in Settings. Secrets are sealed with the secret key and re-sealed
  by `baluarte-reencrypt-secrets` (migration `0045`).
- MFA at sign-in: provider presets (`generic`, `okta`, `auth0`) ask for MFA with `acr_values`
  and read it from the ID token's `amr` claim. **Require MFA** refuses a sign-in without that
  proof. Each session records how MFA was proven (migration `0044`), and each sign-in audit
  event records whether it was proven and the `amr` values sent. `identity-mfa` is now a check,
  still attestable when MFA is not required in Baluarte.
- Provable backups: `baluarte-backup restore-test` restores a backup into a temporary
  PostgreSQL inside the backup container, preferring the off-site copy. It checks the file's
  SHA-256, the schema revision, the tables, the audit triggers and every audit digest, and
  records a `restore_run` (migration `0043`), shown on the Compliance page.
  `baluarte-backup list` compares the recorded backups with the stored files, and
  `baluarte-backup restore` recovers into an empty database without needing the live one.
  `backup-offsite` and `restore-test` are now checks, with attestation still accepted when no
  off-site target or restore test is recorded. Helm `backup.restoreTest` adds an optional
  monthly restore test.
- Off-site backup copies: the backup service copies each encrypted backup to an
  S3-compatible bucket with rclone when `BALUARTE_BACKUP_S3_ENDPOINT` is set (Helm:
  `backup.offsite`), reads it back to check its size and SHA-256, keeps the newest copies, and
  records `copied` or `failed` per run, shown on the Compliance page. A Compose overlay
  (`deploy/compose/offsite.yaml`) adds a SeaweedFS container as a local S3 target, whose storage
  must be a mount that is not the host's own disk; `deploy/compose/offsite-test.sh` checks it in
  CI. Migration `0042`.
- TLS for the Compose stack: `deploy/compose/tls.yaml` serves the site over HTTPS only (TLS 1.2
  and 1.3, HSTS) and makes PostgreSQL accept only TLS connections with a client certificate
  naming the role plus its password; every client connects with `sslmode=verify-full`.
  `deploy/compose/make-tls-certs.sh` creates a local CA and the certificates for testing, and
  `deploy/compose/tls-smoke-test.sh` checks it in CI. The web image's nginx configuration is
  split so the plain and TLS servers share their locations.
- Applying template change sets (roadmap M14.4): an approved set is applied in stages by a
  background job, each setting read again first (already as wanted is skipped, a concurrent
  change is flagged and left), written once with a separate template write token and verified
  by reading back, with retries on rate limits and server errors. Sets can be continued,
  cancelled, resumed after a restart and rolled back in reverse order; changes that cannot be
  fully undone are disclosed and must be acknowledged. Off unless
  `BALUARTE_TEMPLATE_WRITES=true` (Helm: `gitlab.templateWrites`) and a template write token is
  stored on the Settings page. Change sets now have their own permissions: `changes:plan`
  (analysts) builds and withdraws, `changes:approve` (admins) decides and applies; they no
  longer use the remediation permissions. Migration `0041`.
- Template change sets (roadmap M14.3): choose projects by group, path, tag (owner, business
  unit), template, drift and findings, preview and save the selection, and build a change set
  from a template version or settings. Each project's current value comes from stored
  evidence, with the wanted value, warnings for changes that weaken protection, remove access
  or disrupt work, and skips for unknown values, unsupported settings, approved exceptions and
  baseline conflicts. Someone other than the creator approves the set's digest; a sensitive set
  needs two such approvers, and approval is refused once the evidence has moved. Nothing is
  applied yet. A Change sets tab under Governance. Migration `0040`.
- Template drift (roadmap M14.2): each project's effective template settings are compared
  with collected evidence by the evaluators that judge baselines, so a setting is `aligned`,
  `drift`, `excepted`, `unknown` or `unsupported`, never aligned without evidence. Exact values
  are checked from both sides (a project needing more approvals than the template drifts).
  Template exceptions waive one setting for one project until they end, with the policy
  exception lifecycle and separate approval; approved ones ending within 14 days are flagged.
  The Templates tab shows alignment across the connection by template and group, the projects
  needing attention, each project's drift, and the exceptions. `labels_consistent` in a
  template now accepts only `true`. Migration `0039`.
- Configuration templates (roadmap M14.1, ADR-0016): versioned YAML documents
  (`kind: ConfigurationTemplate`) that name exact values for settings Baluarte reads
  (visibility, default branch protection, merge request approvals, GitHub security features and
  label consistency). A template can extend one exact version of another; versions are
  immutable. A version is assigned to a connection, group or project, with optional overrides
  that need a reason; for each setting the nearest assignment decides, and each project's
  effective settings say which template, version and assignment decided every value and what it
  replaced. Settings a provider has no equivalent for, or that depend on its plan, are shown as
  such. Saving and assigning need `policy:write` and are audited; nothing is changed on GitLab or
  GitHub. New Governance tab *Templates* and migration `0038`.
- GitHub issues in the auditable issue register (roadmap M13.5): when a workspace has a
  register, each GitHub collection also reads its repositories' issues, pull requests left out,
  as an `issues` run, and captures the evidence of auditable ones: the description, comments,
  timeline history, mentioning issues, and mentioning pull requests with their reviews and
  workflow runs. Rules, decisions, mappings and exports work across GitLab and GitHub issues
  alike, and the issue page and mappings use GitHub's words. *Read issues now*, new rules and
  the `issues` and `issue_comment` webhook events queue the read. Files attached on GitHub are
  listed as gaps, not downloaded. An acceptance test evaluates one workspace with a GitLab and a
  GitHub connection against one baseline.
- Signed GitHub webhooks (roadmap M13.4b): an admin can set up a webhook on a GitHub connection
  (the secret is generated, sealed and shown once) and GitHub's deliveries to
  `/api/v1/webhooks/github/{id}` are verified by their HMAC-SHA256 signature before anything is
  read. Each delivery is recorded once per delivery ID, without its body, and reads the
  repository's changes, branch settings, security features or labels again within seconds; a
  burst of events is read once. Webhook reads record exactly what scheduled collection would and
  never make a collection look fresh. The connection shows its latest deliveries. Migration 0037.
- GitHub change evidence (roadmap M13.4a): each GitHub collection also reads, as a `changes`
  run, every repository's merged pull requests with their reviews, the Actions workflow runs of
  each change, direct pushes to the default branch and successful production deployments, in
  the shape GitLab changes are recorded in. `gitlab.change.reviewed`,
  `gitlab.change.pipeline_passed` and `gitlab.change.deployed_after_review` are judged on GitHub;
  `require_tests` is `unsupported` there. Pull requests are named `#12` in reasons and on the
  Code changes page.
- GitHub security features and label drift (roadmap M13.3b): a GitHub-only rule type,
  `github.repository.security_features`, requires secret scanning, push protection, Dependabot
  security updates or code scanning, read for each repository after discovery; a setting GitHub
  does not report is `unknown`, and code scanning without Advanced Security is `unsupported`.
  Repository labels are collected as a `labels` run and `gitlab.labels.consistent` is judged on
  GitHub, each repository defining the taxonomy's labels itself. Default control mappings for the
  new rule type. Label plans are refused on GitHub connections.
- GitHub repositories are evaluated (roadmap M13.3a): each rule type declares the providers it is
  judged on, and on any other its result is `unsupported`, never `pass`. On GitHub, visibility,
  default-branch protection (classic protection or ruleset rules), required reviews and the
  organization's two-factor requirement are judged from new evidence: each repository's
  default-branch settings, read after discovery. A plan without branch protection gives
  `unsupported`. Capability messages name the provider.
- GitHub.com organizations as connections (roadmap M13.2): added on the Connections page with a
  fine-grained token or a GitHub App installation, and collected by one `github.collect` job:
  capability probes, then the organization, repositories, teams and memberships, normalized into
  the inventory GitLab uses. Honours GitHub's rate limits and pagination; reads only. Not
  evaluated or in the register yet. Migration `0036`.
- GitHub feasibility spike (roadmap M13.1): docs/GITHUB_INTEGRATION.md records what GitHub's
  documentation says about authentication, versions, rate limits, webhooks, each collection and
  each rule type, what is still to be verified, and the M13 step plan. GitHub.com comes first.
- Issue register exports (roadmap M12.4): a ZIP for one issue, a selection, or every issue
  mapped to chosen controls, optionally against an audit period, with a readable summary, the
  issue-to-control index with framework editions, cited evidence and rationales, decisions,
  each capture and attachment stored once, gaps, redactions and a manifest. Checked offline by
  `baluarte-verify-export`, which now also checks register exports. Audited as
  `register.export_created` and `register.export_completed`.
- Issue-to-control mappings (roadmap M12.3): map an auditable issue to a framework control,
  citing items of its captured evidence each with a rationale; reviewed like control mapping
  changes and shown in the review queue; pinned to the capture they cite. Audit periods keep
  evidence inside the period apart from later remediation, and gaps are listed per mapping and
  counted per control on the register's new Controls tab. Migration `0035`.
- Issue evidence (roadmap M12.2): for auditable issues, the description, comments, status
  history, linked issues, merge requests with approvals and pipelines, releases and attachments
  are captured as one observation, with every unread source listed as a gap. Attachments are
  stored once by SHA-256 and served only as downloads, up to `BALUARTE_ISSUE_ATTACHMENT_MAX_BYTES`
  (Helm `issueRegister.attachmentMaxBytes`). An issue page shows the capture. Migration `0034`.
- Auditable issue register (roadmap M12.1): selection rules by label, project and issue type,
  including or excluding one issue with a reason (excluded issues stay listed), categories, and
  a register page with filters and why each issue is listed (`/register`, `/api/v1/register`).
  Issues are read only for workspaces with a register. New permission `register:write`.
  Database migration `0033`.
- Several workspaces (roadmap M11.4): a Workspaces page and `/api/v1/workspaces`; roles per
  workspace from identity provider groups; a workspace and connection switcher, with every page
  working on the chosen connection; every query and export scoped to the request's workspace
  (`X-Baluarte-Workspace`, `X-Baluarte-Connection`); audit events record their workspace.
  Database migration `0032`.
- Connections (roadmap M11.3): a Connections page and `/api/v1/connections` to add, test,
  collect, pause and remove GitLab connections, each with its own sealed token, timeout,
  schedule and health. Hosts must resolve to public addresses unless a connection allows a
  private network; loopback, link-local and metadata addresses are always refused, before every
  job too. Collection jobs name their connection. Database migration `0031`.
- Approved remediation plans can be applied from Baluarte ([ADR-0012](docs/architecture/ADR-0012-remediation-writes.md),
  [REMEDIATION.md](docs/REMEDIATION.md#applying-a-plan)). This is off by default. It needs
  `BALUARTE_REMEDIATION_WRITES=true` (Helm: `gitlab.remediationWrites`) and a remediation write
  token, separate from the read and label write tokens, entered under Settings.
  - Each step is checked with a fresh read, skipped when already as intended, and left alone when
    the project changed since the plan.
  - Otherwise the step is sent once and verified by reading back with the read-only token. A plan
    stops at the first failed step.
  - Every request and outcome is audited.
- `POST /api/v1/remediation/plans/{id}/apply` and `/api/v1/settings/remediation-write-token`.
  Plans now report `can_apply`, `progress`, and where a failed plan stopped.
- In-app help under **Help** in the sidebar, with a help button in the header that opens the
  topic for the current page. It walks through each part of Baluarte step by step, and a
  **Gaps in GitLab that Baluarte covers** topic sets out what GitLab leaves to each tier and how
  Baluarte covers it.

### Changed

- Backend dependencies are pinned with hashes in `backend/requirements.txt` and
  `backend/requirements-dev.txt`; the image and CI install only those versions, and the build
  backend is pinned. Previously each build took the newest release in range.
- Deployment settings (identity provider, primary GitLab, write tokens, notifications, audit
  shipping, compliance) are managed only while acting in the default workspace.
- The product scope now covers GitLab and GitHub, bulk configuration, the auditable issue register,
  portfolio planning, time approval and CapEx/OpEx reporting. The [roadmap](docs/ROADMAP.md) sets
  out where Baluarte stands, the constraints and assumptions, and milestones M11 to M19 with
  acceptance criteria. The product requirements, architecture notes and README follow it.
  [ADR-0013](docs/architecture/ADR-0013-workspaces-and-connections.md) (workspaces and several
  connections) supersedes ADR-0004, and
  [ADR-0014](docs/architecture/ADR-0014-provider-integrations.md) sets the common provider layer.
- Database migration `0030` (roadmap M11.2): governance records belong to a workspace. Baseline
  names and versions, taxonomy versions and tag keys and values are unique per workspace instead
  of across the deployment or per connection. Existing rows take their connection's workspace,
  or the default one.
- Database migration `0029` (roadmap M11.1, [WORKSPACES.md](docs/WORKSPACES.md)): a `workspace`
  table with a `default` workspace, and GitLab instances become connections in it (`workspace_id`,
  `provider`, `name`, `paused`). Existing data joins the default workspace unchanged; nothing
  else changes for an install with one GitLab.
- Database migration `0028`: remediation plans gain the `applying`, `applied` and `failed`
  states and their progress. Upgrading runs it in the migration Job, as usual.

### Fixed

- Approving an exception or changing a policy assignment or monitoring scope no longer queues an
  evaluation of the primary connection when there is none; that job always failed with "GitLab
  is not configured".
- Helm: the API's memory is now 256 MiB requested and 512 MiB limit (was 128 and 256 MiB). An
  administrative command run in the API container, such as `baluarte-setup-code`, could be
  killed for running out of memory.
- Helm: the worker's memory is now 256 MiB requested and 512 MiB limit too (was 128 and 256 MiB).
  `baluarte-worker healthcheck` run in its container could be killed for running out of memory.
- An evidence export with time per person failed once it held more than 500 GitLab time logs:
  paging read the wrong column after the first page.
- Saving the time tracking settings no longer resets the closed-issue rules (missing-time
  label, estimate rounding and issue types) to their defaults; fields a request leaves out keep
  their stored values.
- A production deployment of a release tag whose commit is not among the recorded changes of the
  default branch is now `unknown`, for the release checks to judge, instead of failing because
  its ref is not the default branch. A deployment of another branch still fails.
- The Remediation page description and the policy engine docs still said plans never change
  GitLab.

## [0.1.1]

A security release. Upgrade with `helm upgrade … --version 0.1.1`, or with
`BALUARTE_VERSION=0.1.1` for Compose. There is no database migration.

### Upgrading

- The Helm chart now creates NetworkPolicies by default. Where the CNI enforces them, only the web
  pod accepts connections from outside the release. If anything outside the release calls the API
  Service directly, such as a monitoring probe or an Ingress routed to the API, allow it or set
  `networkPolicy.enabled=false`.
- `global.imageRegistry` is unchanged (`ghcr.io/mike-norris`).

### Security

- Behind a TLS-terminating Ingress or proxy, the web server now passes on the proxy's
  `X-Forwarded-Proto` instead of replacing it with `http`, so the setup session cookie is marked
  `Secure`.
- Strict-Transport-Security on responses served over HTTPS; Permissions-Policy,
  Cross-Origin-Opener-Policy, Cross-Origin-Resource-Policy and `object-src 'none'` on all.
- Sign-in and setup requests are rate limited per client address; request bodies are limited to
  2 MB.
- The Helm chart adds NetworkPolicies (on by default, `networkPolicy.enabled`): only the web pod
  accepts connections from outside the release.

### Documentation

- docs/HARDENING.md: what the defaults enforce and a production checklist.
- docs/QUICKSTART.md: from the released images to findings and a verified evidence export.

## [0.1.0]

The first release: governance and audit evidence for one self-managed GitLab instance, read-only
by default.

### Collect and evaluate

- Read-only GitLab client with connection diagnostics, version, edition and capability detection.
- Discovery of groups, subgroups and projects, with collection health, run history and per-resource
  errors; archived projects are inventoried but not evaluated.
- Versioned baselines in YAML (`GitLabBaseline` schema), applied to the instance, groups or
  projects with inheritance, and changed only through review.
- Eleven rule types: project visibility, protected default branch, merge request approvals,
  privileged members, group two-factor authentication, project access tokens, changes reviewed,
  pipelines passed, deployed after review, and (GitLab Ultimate) scan execution and approval
  policies; plus label consistency against a label taxonomy.
- A recommended baseline that switches on every rule the instance supports, a rule coverage card,
  and "Add recommended rules" for existing baselines.
- Findings followed from first failure to resolution. An unknown or unsupported result is never
  counted as compliant.

### Govern

- Two-person review of baseline versions, assignments, control mapping changes, exclusions from
  monitoring, label taxonomies and plans, with a review queue. Development mode lets one person
  decide their own changes, recorded as such.
- Policy exceptions with expiry, and compliance exceptions for the operating profile.
- Control mapping to SOC 2, ISO/IEC 27001 and NIST SP 800-53 (moderate), adjustable with
  justification, with control pages showing the evidence behind each status.
- Monitoring scope: exclude projects or groups from monitoring with a justification.
- Dry-run remediation plans with separate approval; approved plans are applied by hand.
- Optional, off by default: approved label plans and issue time plans applied with a separate
  write token (`BALUARTE_LABEL_WRITES`, `BALUARTE_ISSUE_WRITES`).

### Evidence

- Every observation stored with its source and a SHA-256 digest; evaluations reference the
  observation they judged.
- Scoped evidence export as JSON or a ZIP of CSV files, each with an integrity manifest and an
  offline verifier (`baluarte-verify-export`).
- Audit-period evidence packages: results as of the period's end, the changes in the period and a
  reproducible sample of them with their evidence.
- An auditor report as PDF for one framework and period, optionally included in the package.
- Change evidence for merge requests and direct pushes, and a past-date view.
- An append-only audit log, optionally shipped to syslog over TLS or Elasticsearch/OpenSearch, and
  encrypted scheduled backups.

### People and operations

- OIDC sign-in with server-side sessions and roles (admin, analyst, auditor, manager).
- A first-run setup wizard; settings and sealed secrets stored in the database.
- Manager space: tags, time tracking per project and (optionally) per person, trends and timecards.
- Email (SMTP over TLS) and chat webhook notifications: new findings, collection health, review
  reminders and a weekly digest. Off until configured.
- Web UI on Tabler with dark and light themes, jump search and keyboard shortcuts; phones can
  approve and read.

### Deployment

- Images for linux/amd64 and linux/arm64 at `ghcr.io/mike-norris/baluarte-app`, `baluarte-web` and
  `baluarte-backup`, signed with cosign, with an SBOM and build provenance.
- A Helm chart at `oci://ghcr.io/mike-norris/charts/baluarte`, and a Docker Compose file for
  evaluation and development.

### Known limitations

- One GitLab instance per deployment.
- Baluarte does not change GitLab configuration: remediation plans are applied by hand.
- The Docker Compose stack binds to 127.0.0.1 and is not a production configuration; use the Helm
  chart, or put Compose behind a TLS reverse proxy as described in docs/DEPLOYMENT.md.
- The control mapping is guidance for an organization and its auditor, not a certification.

[Unreleased]: https://github.com/mike-norris/baluarte/compare/v0.9.0...HEAD
[0.9.0]: https://github.com/mike-norris/baluarte/compare/v0.8.1...v0.9.0
[0.8.1]: https://github.com/mike-norris/baluarte/compare/v0.8.0...v0.8.1
[0.8.0]: https://github.com/mike-norris/baluarte/compare/v0.7.0...v0.8.0
[0.7.0]: https://github.com/mike-norris/baluarte/compare/v0.6.0...v0.7.0
[0.6.0]: https://github.com/mike-norris/baluarte/compare/v0.5.0...v0.6.0
[0.5.0]: https://github.com/mike-norris/baluarte/compare/v0.4.0...v0.5.0
[0.2.0]: https://github.com/mike-norris/baluarte/compare/v0.1.1...v0.2.0
[0.1.1]: https://github.com/mike-norris/baluarte/compare/v0.1.0...v0.1.1
[0.1.0]: https://github.com/mike-norris/baluarte/releases/tag/v0.1.0
