# GitHub integration contract

Roadmap milestone M13 ([ROADMAP.md](ROADMAP.md#m13--github)), through the common provider layer of [ADR-0014](architecture/ADR-0014-provider-integrations.md). This page started as the feasibility spike: what GitHub's official REST documentation says about each collection and rule Baluarte needs, and what is still to be confirmed against a live organization. Nothing here is assumed from GitLab. [Connections and collection](#connections-and-collection) describes what is implemented.

Each fact names its source page on docs.github.com (REST API version `2022-11-28`). **To verify** marks what the documentation did not state, or stated only in part. Each such row is confirmed by a live probe and a recorded response before a rule depends on it. As with GitLab, run-time capability detection decides in the end, not this table.

## Status

| Step | What it delivers | State |
|---|---|---|
| M13.1 Feasibility spike | This page: authentication, versions, endpoints, permissions, plans and rate limits per collection and rule, and the step plan | Done |
| M13.2 Provider layer and connection | Provider on connections and normalized records; GitHub App and fine-grained token connections for GitHub.com (Enterprise Server later); capability probes; rate limits and retries; organization, team, repository and membership discovery | Done |
| M13.3 Settings and rules | Repository settings, branch protection and rulesets, required reviews, visibility, security features; each rule type declares the providers it supports, and GitHub results carry their evidence | Done: provider-aware evaluation, branch settings, visibility, protection, reviews and two-factor (M13.3a); security features and label drift (M13.3b). Checked against a live organization's recordings in M22.1 and M22.2 |
| M13.4 Change evidence and webhooks | Pull requests, reviews, workflow runs, deployments and releases; signed webhooks processed once per delivery and de-duplicated against scheduled collection | Done, fake-tested only: change evidence by scheduled collection (M13.4a) and signed webhooks (M13.4b). Releases read since M22.4 |
| M13.5 Issue register and acceptance | GitHub issues in the register (pull requests left out); one workspace with a GitLab and a GitHub connection evaluated by one baseline | Done: issues, their evidence and the acceptance test ([ISSUE_REGISTER.md](ISSUE_REGISTER.md#github)); the acceptance was repeated against a live organization in M22.6 |
| M22.1 Test organization and recordings | A test organization with throwaway repositories, a probe that records each read's real response with secrets and people replaced, and the fakes rebuilt from the recordings | Done: 80 reads of four throwaway repositories recorded, and replayed offline by new tests; the hand-written fakes stay, and M22.2 corrects them where the recordings differ. See [As built (M22.1)](#as-built-m221) |
| M22.2 Differences fixed | Every **to verify** row settled from the recordings; collection, rules and change evidence corrected where GitHub differs from its documentation | Done: rows settled from the recordings and probes, with those that need the App or a second account kept marked; who merged a pull request is now read from the pull request. See [As built (M22.2)](#as-built-m222) |
| M22.3 Install from Baluarte | The App created through GitHub's manifest flow and installed on the organization from the Connections page; its ID, private key, webhook secret and installation ID sealed without anyone typing or handling them | Done: created and installed on the test organization from a local deployment, and collected through the App. See [As built (M22.3)](#as-built-m223) |
| M22.4 Releases | GitHub releases read into change evidence, and release practices and release checks judged on GitHub as on GitLab | Done: a tag release approved by a second account checked on the test organization. See [As built (M22.4)](#as-built-m224) |
| M22.5 Webhook relay | For deployments GitHub cannot reach: webhook deliveries are stored at a small relay outside the network and pulled by Baluarte. A ready-made Supabase relay with a click-by-click guide, and an open relay contract for other hosts | Done: built in, with the Supabase relay and the guide in [WEBHOOK_RELAY.md](WEBHOOK_RELAY.md). See [As built (M22.5)](#as-built-m225) |
| M32.1 Free-plan probes ([ADR-0035](architecture/ADR-0035-free-plan-gaps.md)) | The reads the free-plan bridges need, probed on the free test organization | Done. See [Free-plan probes (M32.1)](#free-plan-probes-m321) |
| M22.6 Acceptance | One workspace with a GitLab connection and a live GitHub connection, evaluated by one baseline, with GitHub changes arriving both by scheduled collection and through the relay; known limitations brought up to date | Done: see [As built (M22.6)](#as-built-m226) |

## Authentication

- **GitHub App installation, preferred** ([ADR-0014](architecture/ADR-0014-provider-integrations.md)). Permissions are requested per resource, each as read or write. The ones Baluarte reads with are: repository `administration`, `actions`, `contents` (commits), `deployments`, `issues`, `metadata`, `pull_requests`, `secret_scanning_alerts` and `security_events`, plus organization `members` and organization `administration` (the organization rulesets endpoints). The App Baluarte creates asks for exactly these (M22.3). Collection asks for read only. Fixes for findings (M24) use the same App with repository `administration` raised to write, each token narrowed to what its job needs ([ADR-0027](architecture/ADR-0027-github-fixes.md), [GITHUB_FIXES.md](GITHUB_FIXES.md)). *Source: Permissions required for GitHub Apps; the installation permissions schema in Organizations.*
- **Fine-grained personal access token, fallback**, with the same permissions under their display names ("Administration", "Actions", "Members", …). *Source: Permissions required for fine-grained personal access tokens.* **To verify:** availability and minimum version on GitHub Enterprise Server, which that page does not state.
- **Classic tokens** are not supported. They grant broad scopes (`repo`, `admin:org`, `security_events`), which conflicts with least privilege.

## Versions

- **GitHub.com**, with API version header `X-GitHub-Api-Version: 2022-11-28`.
- **GitHub Enterprise Server** comes later: M13 targets GitHub.com first (decided 2026-11-21). GitHub supports at least the four most recent feature releases; on 2026-11-21 these are 3.19 to 3.23, and 3.19 stops being supported on 2026-12-09. Once a test instance is available, Baluarte will support the releases GitHub supports then, and recheck the minimum at each Baluarte release. *Source: Enterprise Server releases.*

## Rate limits

*Source: Rate limits for the REST API.*

| Credential | Primary limit |
|---|---|
| Fine-grained token (authenticated user) | 5,000 requests an hour |
| GitHub App installation | 5,000 an hour at least. It grows by 50 per repository beyond 20 and per organization user beyond 20, up to 12,500. An installation on a GitHub Enterprise Cloud organization gets 15,000 |

- **Secondary limits:**
  - at most 100 concurrent requests;
  - 900 points a minute per REST endpoint (a GET costs 1, a write 5);
  - 90 seconds of CPU per minute of real time;
  - about 80 content-creating requests a minute and 500 an hour.
- **Headers:** `x-ratelimit-limit`, `-remaining`, `-used`, `-reset` (UTC epoch seconds) and `-resource`.
- **When limited:**
  - The primary limit gives 403 or 429 with `x-ratelimit-remaining: 0`. Baluarte waits until `x-ratelimit-reset`.
  - A secondary limit: Baluarte honours `retry-after`. Without it, it waits until the reset when nothing remains, and otherwise waits at least a minute and backs off exponentially.
- **Collection design:** one request at a time per connection, so Baluarte never comes near the concurrency limit.
- **Conditional requests** (probed, M22.2): a request with `If-None-Match` that is answered `304 Not Modified` does not count against the limit (`x-ratelimit-used` stayed the same). Baluarte does not send conditional requests yet.

## Webhooks

*Source: Validating webhook deliveries.*

- **Signature:** `X-Hub-Signature-256: sha256=<hex>`, the HMAC-SHA256 of the raw body under the webhook secret, compared in constant time. The legacy `X-Hub-Signature` (SHA-1) is ignored.
- **Implementation test:** the documented vector (secret `It's a Secret to Everybody`, body `Hello, World!`, signature `757107ea0eb2509fc211221cce984b8a37570b6d7586c22c46f4379c8b043e17`) becomes a test.
- **Implemented (M13.4b):** both, in `baluarte.integrations.github.webhooks` and tested with the vector. The delivery ID header (`X-GitHub-Delivery`) was confirmed with real deliveries through a test relay (M22.3). *Observed (M22.6):* a redelivery keeps the original `X-GitHub-Delivery` ID and is signed with the webhook's current secret. A delivery refused for its signature can therefore be redelivered once the secret is right, and a redelivery of an accepted delivery is refused as a duplicate.

### Setting one up

An admin opens *Connections*, and on a GitHub connection chooses **Set up webhook**. Baluarte generates a secret, seals it as `connection_webhook_secret:<id>` and shows it once with the payload URL (`<public URL>/api/v1/webhooks/github/<connection id>`) and the events to subscribe. In the organization's settings on GitHub, add a webhook with that URL and secret and content type `application/json`. **Rotate secret** replaces it at once; **Turn off** forgets it, and deliveries are then refused. Removing the connection forgets it too. Each change is audited (`connection.webhook_secret_set`, `connection.webhook_removed`), never with the secret. The same is available as `GET`, `POST` and `DELETE /api/v1/connections/{id}/webhook` (`settings:manage`). GitHub has to reach the public URL, or, on a private network, a relay Baluarte pulls from ([WEBHOOK_RELAY.md](WEBHOOK_RELAY.md)). A webhook is optional, and scheduled collection goes on either way.

### Receiving

`POST /api/v1/webhooks/github/{connection id}` takes no session or CSRF token; the signature is the authentication.

1. `X-GitHub-Event` and `X-GitHub-Delivery` are required (400). The body is read up to 5 MiB (413; nginx allows the same on this path, with its own rate limit).
2. A connection that is not GitHub, is removed or has no webhook secret answers 404. A signature that does not match answers 401. Neither is recorded, and nothing is parsed before the signature matches.
3. The delivery is recorded once per delivery ID in `webhook_delivery`: the event, its action, the repository ID and the SHA-256 of the body, never the body. A repeat answers `duplicate` (202) and does nothing.
4. An event Baluarte acts on is `queued` with a `github.webhook` job that runs 15 seconds later; anything else is `ignored`, as is every delivery while the connection is paused.

| Events | What is read |
|---|---|
| `pull_request` (`closed`), `pull_request_review`, `workflow_run` (`completed`), `deployment`, `deployment_status`, `push` | The repository's changes, as the `changes` run reads them ([CHANGE_EVIDENCE.md](CHANGE_EVIDENCE.md#github)) |
| `branch_protection_rule`, `repository_ruleset` | The repository's default-branch settings |
| `security_and_analysis` | The repository's security features |
| `label` | The repository's labels |
| `issues`, `issue_comment` | The register's read of the connection's issues, unless one is waiting; nothing without a register |
| `repository`, `organization`, `member`, `membership`, `team`, `team_add`; any event about a repository not in the inventory, archived or out of monitoring scope | A full collection of the connection, unless one is already waiting |

A read covers every delivery still queued for the same repository and kind of read that arrived before it started, so a burst of events is read once and none is lost: one that arrives during a read gets its own. Then an evaluation of the connection is queued, unless one is waiting. A read that could not be completed marks its deliveries `failed` with the reason; what was read is recorded, and the next scheduled collection reads the rest.

Webhook reads are not collection runs: their observations and changes name the job, not a run, so they never make a collection look fresh. They write exactly what scheduled collection would, through the same code: observations are only added when they differ from the latest one, and changes are upserted on their provider IDs, so webhooks and scheduled collection never duplicate a record. The 20 latest deliveries and their statuses are shown on the connection.

## Collections

| Collection | Endpoint | Permission | Plan and notes |
|---|---|---|---|
| Organization | `GET /orgs/{org}` | Organization owner for full details | `two_factor_requirement_enabled` (true, false or null). *Recorded (M22.2).* An owner sees `false` on an organization that does not require it, and so does the App installation (M22.3), which is how Baluarte reads it by default. A standard member's token sees **null** (probed, M22.3), which Baluarte reads as unknown, so a connection made with a non-owner's token cannot judge two-factor authentication. *Source: Organizations* |
| Members | `GET /orgs/{org}/members` | organization `members` read | *Probed (M22.2).* `filter=2fa_disabled` works for an owner and lists the members without two-factor authentication. Baluarte does not use it. For a standard member it answers `422 Only owners can use this filter.` (probed, M22.3) |
| Repositories, teams, collaborators | `GET /orgs/{org}/repos`, `/teams`, `/members?role=…`; `GET /repos/{owner}/{repo}/collaborators?affiliation=all` | organization `members` read; repository `metadata` read | *Recorded (M22.2).* Listings page through `Link: rel="next"`. Each repository carries `visibility` (`public` or `private` on the free plan). `security_and_analysis` lists each feature's `status` on public repositories, and is **null** on a private repository on the free plan; Baluarte reads that as unknown, never as off. Collaborators come with `permissions` (`admin`, `maintain`, `push`, `triage`, `pull`) and a `role_name` (probed) |
| Branch protection | `GET /repos/{owner}/{repo}/branches/{branch}/protection` | Repository `administration` read: an App with the permissions in [Authentication](#authentication) read it (M22.3) | Available on public repositories with GitHub Free; on private repositories it needs Pro, Team, Enterprise Cloud or Enterprise Server. *Recorded (M22.2).* An unprotected branch answers `404 Branch not protected`. A private repository on the free plan answers `403 Upgrade to GitHub Pro or make this repository public to enable this feature.`, and Baluarte records protection as unsupported there. The fields read match the page. Gives `required_pull_request_reviews` (`required_approving_review_count` 0 to 6, `dismiss_stale_reviews`, `require_code_owner_reviews`, `require_last_push_approval`), `required_status_checks` (`strict`, `checks`; `contexts` is closing down), `enforce_admins` and `restrictions`. *Source: Protected branches* |
| Rules for a branch | `GET /repos/{owner}/{repo}/rules/branches/{branch}` | Repository `metadata` read or more: an App with the permissions in [Authentication](#authentication) read it (M22.3) | Every active rule that applies to the branch, from repository or organization rulesets. Rules set to `evaluate` (Enterprise only) or `disabled` are left out. *Recorded (M22.2).* On the free plan it answers for public repositories. Each rule has `type`, `ruleset_id`, `ruleset_source` and `ruleset_source_type`. The `pull_request` rule's parameters include `required_approving_review_count`, `dismiss_stale_reviews_on_push`, `require_code_owner_review`, `require_last_push_approval` and `required_review_thread_resolution`, as Baluarte reads them. A branch with no rules gives `[]`. On a private repository on the free plan it answers `403 Upgrade to GitHub Pro …` (probed). *Source: Rules* |
| Organization rulesets | `GET /orgs/{org}/rulesets` | organization `administration` | *Probed (M22.2).* On the free plan: `403 Upgrade to GitHub Team to enable this feature.` Baluarte reads rulesets through the branch rules instead |
| Issues | `GET /repos/{owner}/{repo}/issues?state=all&since=…` | repository `issues` read | Pull requests come back too and carry a `pull_request` key; Baluarte drops them from the register. `since` filters on last update, which suits incremental reads. The page is unclear on the default `state`, so Baluarte always sends `state=all`. *Source: Issues* |
| Pull requests, reviews | `GET /repos/{owner}/{repo}/pulls?state=closed&base=…&sort=updated&direction=desc`, `GET …/pulls/{number}/reviews`, `GET …/pulls/{number}`, `GET …/commits/{sha}/pulls` | repository `pull_requests` read (and `contents` read for commits) | M13.4a. The pulls listing has no `updated_after`, so it is read newest first back to the cursor. *Recorded (M22.2).* **The listing leaves out `merged_by`**, so Baluarte reads each merged pull request in the window to learn who merged it. A squash merge's `merge_commit_sha` is the squash commit on the base branch. Commits made through the web or the API are committed by `web-flow` |
| Workflow runs | `GET /repos/{owner}/{repo}/actions/runs?head_sha=…` | repository `actions` read | M13.4a. *Recorded (M22.2).* Each run has `event` (`push` or `pull_request`), `status`, `conclusion` and the workflow `name`. A pull request's runs are found by its head SHA, and a push's runs by `branch` and `head_sha` |
| Deployments, releases | `GET /repos/{owner}/{repo}/deployments?environment=…`, `GET …/deployments/{id}/statuses` | repository `deployments` read; releases (M22.4) | M13.4a: deployments only. A deployment counts once its newest status is `success`. *Recorded (M22.2).* Deployments and their statuses read as documented. *M22.4:* every status is read (for the run and the approval time), with the run, its reviews, the tag or branch, and the tag's release; see [As built (M22.4)](#as-built-m224) |
| Secret scanning alerts | `GET /repos/{owner}/{repo}/secret-scanning/alerts` | Repository or organization administrator; App `secret_scanning_alerts` | *Probed (M22.2).* A public repository with secret scanning on gives `200` and a list, which can be empty. A repository with it off, including a private one on the free plan, gives `404 Secret scanning is disabled on this repository.` The documentation's "404 when public" did not hold. Baluarte does not read alerts. Licensing for private repositories on paid plans stays **to verify**. *Source: Secret scanning* |
| Code scanning alerts | `GET /repos/{owner}/{repo}/code-scanning/alerts` | App `security_events` | Gives 403 when GitHub Advanced Security is not enabled for the repository. *Source: Code scanning* |

A 403 or 404 caused by plan or licensing is recorded as a capability (`unsupported`), never as a pass. A refusal Baluarte cannot explain is `unknown`.

## Rule types

A rule type keeps its name on every provider. Each one declares the providers it is judged on (`baluarte.policy.evaluation.project.PROVIDER_EVALUATORS`); on any other provider its result is `unsupported`, never `pass`. GitHub equivalents get their own names only where the concepts differ. Implemented: the first four rows below (M13.3a), `github.repository.security_features` and `gitlab.labels.consistent` (M13.3b).

| GitLab rule type | GitHub equivalent | Basis |
|---|---|---|
| `gitlab.project.visibility` | Repository `visibility` | **Done (M13.3a).** Read from the repository listing (`GET /orgs/:org/repos`) |
| `gitlab.branch.default_protected` | Default branch protected by branch protection or by a ruleset rule | **Done (M13.3a).** Classic protection (404: none) or any active rule from `GET /repos/:owner/:repo/rules/branches/:branch`. `unsupported` when GitHub refuses protection for the plan (a 403 asking for an upgrade) |
| `gitlab.project.merge_request_approvals` | `required_approving_review_count` from branch protection, or the `pull_request` rule's parameters in the branch's rules | **Done (M13.3a).** The larger count of the two. `reset_approvals_on_push`: classic `dismiss_stale_reviews` or the rule's `dismiss_stale_reviews_on_push`. `forbid_author_approval` always holds (authors cannot approve their own pull requests). `forbid_committer_approval` and `forbid_override` have no equivalent: `unsupported`. Rule parameter names are as recorded (M22.2), and the shared baseline judges classic protection and a ruleset alike on the recorded organization |
| `gitlab.group.two_factor_required` | Organization `two_factor_requirement_enabled` | **Done (M13.3a).** Null (shown only to owners) gives `unknown`. GitHub removes members without two-factor authentication when it is required, so there is no grace period and `max_grace_hours` holds. An owner sees the setting (recorded, M22.2), and so does the App installation (M22.3). A standard member's token sees null (probed, M22.3), which gives `unknown` |
| `gitlab.project.privileged_members` | Collaborators with admin or maintain permission | **Done (M32.5).** `GET /repos/:owner/:repo/collaborators?affiliation=all`: people with `admin` or `maintain` directly, through a team or as organization owners. `forbid_inactive_accounts` is `unsupported`: GitHub does not report whether an account is active. A repository whose collaborators could not be listed is `unknown` |
| `gitlab.project.access_tokens` | Fine-grained tokens with access to the organization | `unsupported`. Listing them answers `404` for a user's token (probed, M22.2); it needs an App with organization `personal_access_tokens` read, which the App Baluarte creates does not ask for (least privilege). Not part of M22 |
| `gitlab.security_policy.scan_execution` | None: GitHub has no scan execution policies | `unsupported`; use `github.repository.security_features` |
| `github.repository.security_features` (GitHub only) | `security_and_analysis` statuses; a code scanning analysis of the default branch | **Done (M13.3b).** `features`: any of `secret_scanning`, `secret_scanning_push_protection`, `dependabot_security_updates`, `code_scanning`; passes when each is enabled. A status GitHub does not report (it needs admin rights on the repository) is `unknown`; code scanning without GitHub Advanced Security is `unsupported`. `unsupported` on GitLab projects. The 403 wording for a missing licence is as recorded (M22.2): `Advanced Security must be enabled for this repository to use code scanning.` A public repository with no analysis gives `404 no analysis found`, which reads as off |
| `gitlab.security_policy.approval` | None | GitLab only |
| `gitlab.change.reviewed`, `gitlab.change.pipeline_passed`, `gitlab.change.deployed_after_review`, `gitlab.change.privileged_active` (M32.2) | Pull request reviews, workflow runs, deployments | **Done (M13.4a).** Judged as on GitLab from changes recorded in the same shape ([CHANGE_EVIDENCE.md](CHANGE_EVIDENCE.md#github)). `require_tests` is `unsupported`: GitHub has no test report API |
| `gitlab.labels.consistent` | Repository labels | **Done (M13.3b).** Organizations define no labels that repositories inherit, so each repository in the taxonomy's scope must define every taxonomy label itself ([LABELS.md](LABELS.md#github)). Label plans are refused on GitHub connections for now |

## Connections and collection

Implemented in M13.2 (migration `0036`). Everything below is tested against a scripted GitHub; no live organization has been read yet (see the open questions).

- **A connection is one organization on GitHub.com**, added on the Connections page or with `POST /api/v1/connections/github`. Its URL is `https://github.com/<organization>`, which keeps connection URLs unique. A removed organization added again is restored with its data.
- **Authentication.** `auth_kind` is `token` (a fine-grained personal access token) or `app` (a GitHub App installation, with `app_id` and `installation_id`). The token, or the App's private key, is sealed as `connection_token:<id>` like any added connection's token and never returned. For an App, Baluarte signs a JWT (RS256, issued 60 seconds in the past, valid 9 minutes, `iss` the App ID) and exchanges it at `POST /app/installations/{id}/access_tokens`; the installation token is reused until 5 minutes before it expires. With the two requests of [Install from Baluarte](#as-built-m223) (the manifest code exchange and the installation lookup), these are the only requests to GitHub that are not reads of the organization.
- **Client** (`baluarte.integrations.github.client`). Every read is a GET to `https://api.github.com` with `X-GitHub-Api-Version: 2022-11-28`. Lists ask for 100 items a page and follow the `Link` header's `next` URL, refusing one that leaves the API host. Rate limits follow [Rate limits](#rate-limits); a wait longer than 5 minutes fails the job, which retries on its schedule. Server errors are retried up to three times.
- **One job, `github.collect`**, per connection: capability detection, then discovery. Its parts are recorded as collection runs of the kinds GitLab uses (`capabilities`, `groups`, `projects`), so health and freshness read the same way. It is scheduled on the connection's interval and by *Collect now*.
- **Capability probes**: `org.read`, `org.two_factor`, `repos.list`, `repos.visibility`, `repos.default_branch`, `teams.list`, `members.list`, `branch_protection.read` and `rules.read` on the first repository listed, `repos.administration_write` (whether an App installation grants Administration write, for fixes; [GITHUB_FIXES.md](GITHUB_FIXES.md)), and with a token `user.read` and `membership.read`. A 404 for branch protection means the branch is unprotected, so the read counts as supported; a 403 asking for a plan upgrade is `unsupported`. The organization, the repository listing and both repository fields are the core probes: without them the snapshot is `partial`.
- **Normalized inventory** ([ADR-0014](architecture/ADR-0014-provider-integrations.md)). The organization is a `gitlab_group` row and each repository a `gitlab_project` row, with GitHub's IDs, and observations record allowlisted fields. Repositories are reconciled like GitLab projects: one not listed again is looked up at `/repositories/{id}`, and becomes `missing` on 404 or `inaccessible` on 403. Teams are `provider_team` rows; organization members (roles `admin`, `member`) and team members (`maintainer`, `member`) are `provider_membership` rows. Teams and memberships not listed again become `missing`.
- **Default-branch settings** (M13.3a). After discovery, each active, unarchived repository with a default branch gets one observation (`GET /repos/:owner/:repo/branches/:branch (protection and rules)`): whether the branch is protected and by what, classic protection's review settings, and each active ruleset rule's type and review parameters. People, teams and bypass actors are not kept. A 403 asking for a plan upgrade is recorded as `unsupported`; any other failure leaves the settings unread and the run partial.
- **Evaluation** (M13.3a). Every collection queues an evaluation of the connection, judged as in [Rule types](#rule-types). Repository listings are recorded as `GET /orgs/:org/repos` for every organization.
- **Security features** (M13.3b). In the same run, each of those repositories gets one observation (`GET /repos/:owner/:repo (security_and_analysis, code scanning)`): the status of secret scanning, push protection and Dependabot security updates as `GET /repos/:owner/:repo` reports them (null when not reported), and code scanning from `GET /repos/:owner/:repo/code-scanning/analyses?ref=refs/heads/:branch&per_page=1` (an analysis: enabled; none or a 404: disabled; a 403 naming Advanced Security: unsupported).
- **Privileged members** (M32.5). In the same run, each repository gets one observation (`GET /repos/:owner/:repo/collaborators (privileged)`): who holds `admin` or `maintain`, and counts by permission. The run is `partial` when some repositories' collaborators could not be listed.
- **Labels** (M13.3b). Then a collection run of kind `labels` reads each in-scope repository's labels (`GET /repos/:owner/:repo/labels`) in the shape GitLab project labels are recorded in, colour as `#rrggbb`. A refusal is recorded as such and makes the run partial, never "no labels".
- **Changes** (M13.4a). Then a collection run of kind `changes` reads each repository's pull requests, workflow runs, direct pushes and production deployments ([CHANGE_EVIDENCE.md](CHANGE_EVIDENCE.md#github)).
- **Webhooks** (M13.4b). Optional: they make the reads above happen within seconds of a change on GitHub ([Webhooks](#webhooks)).
- **Issues** (M13.5). When the connection's workspace has an issue register, a collection run of kind `issues` reads each repository's issues, pull requests left out, and captures the evidence of the auditable ones ([ISSUE_REGISTER.md](ISSUE_REGISTER.md#github)). *Read issues now* and new rules queue it alone (`github.collect_issues`).
- **Not yet.** The GitLab diagnostics (*Test connection*) are not offered for them.

## Live organization (M22)

Decided 2026-12-04 ([ADR-0025](architecture/ADR-0025-github-live-organization.md)). M13 was built against GitHub's documentation; M22 checks it against a real organization and fixes what differs.

- **The test organization** is a free GitHub organization made only for Baluarte testing. Its repositories are throwaway, set up through the API to cover each rule: protected and unprotected default branches, classic protection and rulesets, required reviews, public and private visibility, security features on and off, labels, issues, pull requests, workflow runs, deployments and releases.
- **Recordings** (M22.1). A probe makes each read Baluarte makes and records the response. Tokens, signatures, people's names and e-mail addresses and numeric IDs are replaced before anything is saved. The scripted GitHub used in tests is rebuilt from these recordings, so the tests stay offline.
- **Settling to verify** (M22.2). Each row marked **to verify** on this page either cites a recording or stays marked. Where GitHub differs from its documentation, the recording wins and the difference is noted here.
- **Install from Baluarte** (M22.3): done; see [As built (M22.3)](#as-built-m223).
- **Releases** (M22.4). Each repository's releases (`GET /repos/:owner/:repo/releases`) are read with their tag, author, dates and whether they are drafts or pre-releases. They are recorded as change evidence in the shape GitLab releases use, so release practices and release checks apply to GitHub.
- **Webhook relay** (M22.5). Most deployments sit on a private network GitHub cannot reach (ADR-0025, amended). Then GitHub delivers webhooks to a **relay** on the internet, which stores each delivery exactly as received (the raw body and GitHub's signature headers) and holds it until Baluarte, from inside the network, pulls it. Nothing inbound is opened, and GitHub's signature is verified by Baluarte as for a direct delivery. Proven with a test relay on the test organization (M22.3): a label created on GitHub was read again by Baluarte within about 20 seconds, a replayed delivery was refused as a duplicate, and a delivery with one byte changed was refused for its signature.
  - **Built into Baluarte.** A GitHub connection's Webhook panel offers *Directly* (Baluarte has a public address) or *Through a relay*. For a relay, the admin pastes its address and pull token, which is sealed like a token and never shown again, and clicks *Test relay*. The worker pulls every few seconds; the panel shows when it last pulled, what is waiting and what failed. Each pulled delivery goes through the same verification, deduplication and reads as a direct one.
  - **Relay contract**, open so an IT team can host it anywhere: `POST` stores a delivery exactly as received and answers quickly; `GET` with the pull token lists stored deliveries oldest first; acknowledging a delivery deletes it. The relay never holds the webhook secret and never parses or verifies a delivery.
  - **Retention.** Baluarte acknowledges each delivery once it is recorded, and the relay then deletes it. A delivery never collected is purged after 7 days. Deliveries hold repository names, logins and change titles, so the least is kept outside the network.
  - **Ready-made relay on Supabase**: the table and the function, with a guide written for a non-technical implementer that uses only Supabase's web dashboard and GitHub's settings pages, no command line. Other hosts use the contract.
  - **The App's webhook.** The App is created without a webhook (M22.3). The guide shows how to switch it on in the App's settings with the relay's address and the secret from *Set up webhook*, and which events to tick.
  - GitHub only in M22. The contract is provider-neutral, so GitLab.com can use it later; a self-managed GitLab inside the same network needs no relay.
- **Acceptance** (M22.6). A workspace with the local GitLab connection and the test organization's GitHub connection is evaluated by one baseline, and every GitHub result cites recorded evidence. GitHub changes reach Baluarte both by scheduled collection and through the Supabase relay, each delivery processed once and acknowledged.
- **Not in M22:** writes to GitHub settings (fixes for findings are M24), GitHub Enterprise Server, and behaviour that needs a paid plan unless a paid test organization becomes available.

### As built (M22.1)

- **The test organization** is on GitHub's free plan. It has four throwaway repositories, each made through the API:

  | Repository | Visibility | What it covers |
  |---|---|---|
  | `beta-classic` | public | Classic protection on `main` with one required review, stale reviews dismissed, admins included. Secret scanning, push protection and Dependabot security updates on. Labels, issues, a merged pull request, a push straight to `main`, a workflow, a production deployment and a release |
  | `beta-ruleset` | public | A repository ruleset on the default branch: pull requests with one approval, no deletion, no force push. A merged pull request, a workflow and a release |
  | `beta-open` | public | No protection, security features off, a push straight to `main`, labels and issues |
  | `beta-private` | private | Nothing can protect it on the free plan. Issues and a push straight to `main` |

- **Recording.** `backend/tests/test_github_recorded.py::test_record_the_test_organization` runs Baluarte's own collection jobs (capabilities, discovery, settings, change evidence and the issue register) with a transport that sends each request through `gh api`. The GitHub CLI keeps its token, and the token never reaches Baluarte or a recording. It runs only when asked, with `gh` signed in to an account in the organization:

  ```sh
  BALUARTE_RECORD_GITHUB=<organization> pytest tests/test_github_recorded.py -k record
  ```

- **Redaction** (`backend/tests/github_recording.py`) happens before anything is saved:
  - the organization becomes `testorg`;
  - people's logins become `member-N`, their names `Member N`, and their e-mail addresses `member-N@example.invalid`;
  - numeric IDs are renumbered from 1001, and node IDs become `N_00001` and so on.

  Each replacement is applied wherever the value appears, in URLs and paths too, so the recordings still join up. Only `content-type`, `link`, `x-ratelimit-resource` and `x-accepted-github-permissions` are kept from the headers. The recording test fails if the organization's login or any e-mail address other than GitHub's own `noreply@github.com` survives.

- **Replay.** `RecordedGitHub` answers from `backend/tests/recordings/github/organization.json` and lists any request it has no recording for. A `since` parameter is ignored when matching, because it is worked out from the time of the read. The replay tests insist that:
  - nothing Baluarte asked for went unrecorded;
  - only GET requests were made;
  - every collection run succeeded;
  - the shared baseline judges each repository as it is really set up. Classic protection and the ruleset both protect the default branch, one required review is not two, the organization does not require two-factor authentication, and the private repository's protection is `unsupported`.

- **What GitHub answered**, quoted as GitHub wrote it, for M22.2 to settle against the rows above:
  - Classic protection of an unprotected branch: `404 Branch not protected`.
  - Classic protection of a private repository on the free plan: `403 Upgrade to GitHub Pro or make this repository public to enable this feature.`
  - Code scanning with no analysis: `404 no analysis found`. On a private repository without Advanced Security: `403 Advanced Security must be enabled for this repository to use code scanning.`
  - Commits made through the web or the API are committed by GitHub's `web-flow` account, with `noreply@github.com`.


### As built (M22.2)

- **Settled from the recordings:** repositories, teams and members, visibility and `security_and_analysis`, branch protection, branch rules and their parameter names, pull requests and reviews, workflow runs, deployments, the two-factor setting as an owner sees it, and the code scanning answers.
- **Settled by probing with the GitHub CLI** (reads Baluarte does not make, so they are not in the recordings): conditional requests, the `2fa_disabled` member filter, organization rulesets on the free plan, secret scanning alerts, collaborators and fine-grained token listing.
- **Difference fixed:** the pulls listing leaves out `merged_by`, and every GitHub merge had been recorded with no merger. Baluarte now reads each merged pull request in the window, `GET /repos/{owner}/{repo}/pulls/{number}`, for it. The scripted GitHub in the tests and the sandbox's fictional organization were changed to match: the listing leaves it out, and the pull request says.
- **Difference noted, no change needed:**
  - `security_and_analysis` is null on a private repository on the free plan. Baluarte already reads that as unknown.
  - The documentation's "404 when the repository is public" for secret scanning alerts did not hold.
  - The upgrade message in the scripted GitHub now uses GitHub's wording.
- **Still to verify, and why:**
  - **Needed the App (M22.3):** settled there. Branch protection and rules read with the App's permissions; fine-grained token listing is not asked for.
  - **Needed a second, non-owner account:** settled in M22.3 with a standard member. Their token sees the two-factor setting as null, and the member filter answers `422 Only owners can use this filter.`
  - **Settled in M22.6:** redelivery, observed through the relay.
  - **Needs paid plans or GitHub Enterprise Server,** which are out of scope.


### As built (M22.3)

An admin connects an organization with a GitHub App without typing an ID or handling a key (`baluarte.integrations.github.app_setup`, migration `0071`).

1. **Create the App on GitHub** on the Connections page (`POST /api/v1/connections/github/app`) writes the manifest and a one-time `state`. Baluarte keeps only the state's SHA-256, in `github_app_setup`. The browser posts the manifest to `https://github.com/organizations/<org>/settings/apps/new?state=…`, so the page's `form-action` policy allows `https://github.com`.
2. **The manifest:**
   - The App is private (`public: false`).
   - Its homepage is the organization.
   - It asks for read access only: repository `actions`, `administration`, `contents`, `deployments`, `issues`, `metadata`, `pull_requests`, `secret_scanning_alerts` and `security_events`, and organization `members` and `organization_administration`.
   - It has **no webhook**. Most deployments sit on a private network GitHub cannot reach, and GitHub may refuse a webhook URL it cannot reach even when the webhook is inactive. Scheduled collection reads everything; a deployment GitHub can reach adds the webhook, its secret and its events in the App's settings on GitHub (see [Webhooks](#webhooks)).
   - Both `redirect_url` and `setup_url` are `<public URL>/connections/github-app`. These are browser redirects, so they work on a private network: GitHub accepted `http://127.0.0.1:<port>`.
3. **GitHub sends the browser back with a code** (`POST /api/v1/connections/github/app/conversion`). The state must belong to the same admin and be less than an hour old, and is used once. Baluarte exchanges the code (`POST /app-manifests/{code}/conversions`, no credential) and refuses an App owned by any other account. It seals the private key as `github_app_key:<setup id>` and any webhook secret as `github_app_webhook_secret:<setup id>`, and audits `connection.github_app_created` (never the key). The client secret is not kept.
4. **Install on GitHub** opens `https://github.com/apps/<slug>/installations/new`. GitHub sends the browser back with `installation_id` (`POST /api/v1/connections/github/app/installation`). GitHub warns that this can be spoofed, so Baluarte asks GitHub, signed as each App waiting here, for `GET /app/installations/{id}`. It connects only when the installation belongs to that App and to the organization it was created for. The key then becomes the connection's credential (`connection_token:<id>`), and `connection.github_app_installed` is audited.
5. **An App created but not installed** waits on the Connections page with *Install on GitHub* and *Forget…* (`GET` and `DELETE /api/v1/connections/github/app`). Forgetting deletes the sealed key; the App stays on GitHub until someone deletes it there.

The sandbox refuses every step. The App ID, installation ID and key fields left the form; `POST /api/v1/connections/github` still takes them, and a fine-grained token remains the fallback.

**Checked against the test organization.** An owner created and installed the App from a local deployment. GitHub accepted the `127.0.0.1` redirects. A collection through the App read the same as the M22.1 recordings:
- classic protection on one repository, three ruleset rules on another, and no rules on the public one;
- the free plan's `403 Upgrade to GitHub Pro …` on the private one;
- who merged each pull request;
- the organization's two-factor setting (`false`).

GitHub refused none of the App's reads.

### As built (M22.4)

GitHub releases are judged by the release rules as on GitLab; [RELEASE_GOVERNANCE.md](RELEASE_GOVERNANCE.md#github) has the rules. Every request is a GET.

- **Change evidence.** Each production deployment recorded also gets, in the `changes` run:
  - all its statuses (`per_page=100`): the newest decides success as before; the log URL names the workflow run; the status after `waiting` dates the approval;
  - `GET …/git/ref/tags/:ref`, then `…/git/ref/heads/:ref`;
  - `GET …/actions/runs/:id` and `GET …/actions/runs/:id/approvals`;
  - `GET …/releases/tags/:tag` for a tag.
- **Release protections.** After the changes, for each repository in monitoring scope: `GET …/rulesets?targets=tag&includes_parents=true`, each tag ruleset (`GET …/rulesets/:id`), and `GET …/environments`.
- **The App needs no new permission.** `actions` covers runs and reviews, `deployments` the deployments and statuses, `administration` the rulesets and `contents` the refs and releases.

**Checked against the test organization.** A public repository, set up by a local script, has a tag ruleset protecting `*-release`, a `production` environment that requires the second test account with *Prevent self-review* on, and a workflow that deploys a pushed `*-release` tag to `production`. Pushing `v1.0.0-release` showed:

- The deployment is created when the job is queued, with status `waiting`, and its `creator` is whoever pushed the tag.
- The pusher could not approve (`current_user_can_approve: false`). The second account approved with a comment.
- The statuses were then `queued`, `in_progress` and `success`, about 26 minutes after `waiting`.
- The run's `actor` and `triggering_actor` are the pusher, and its review history has the approval, its comment and environment, but no time.
- `GET …/git/ref/heads/<tag>` answers 404 and `…/tags/<tag>` 200.
- The tag ruleset lists as `target: tag`, `enforcement: active`, with `refs/tags/*-release` included.
- The private repository's rulesets answer `403 Upgrade to GitHub Pro …`; its environments list empty.

A collection through the App then recorded all of it:
- the deployment as a tag, with its run, pusher, approver and release;
- the approval dated when the job was released;
- the ruleset's `*-release` pattern;
- the environment's one reviewer with self-review prevented;
- the private repository's tags as `unsupported`.

Judged against a tag practice, the release passed. Requiring two approvals failed it ("had 1 approval before it was deployed; 2 required"), and a default-branch practice failed it for deploying a tag. On this repository, Prevent self-review reads as on, so `gitlab.deployment.triggerer_cannot_approve` passes.

### As built (M22.5)

[WEBHOOK_RELAY.md](WEBHOOK_RELAY.md) is the guide and the contract (`baluarte-relay/v1`); `deploy/webhook-relay/supabase` holds the Supabase table (`relay.sql`) and function (`index.ts`).

- **Pulled by the worker** (`baluarte.integrations.github.relay`). Every worker loop runs `RelaySchedule`. It takes each due relay's lease (`webhook_relay`, migration `0072`), then reads up to 50 deliveries with no transaction open, every `BALUARTE_RELAY_POLL_SECONDS` (default 10). Each delivery's body is checked against its SHA-256 and handed to the same verification as a direct delivery (`webhooks.accept`, recorded with `via: relay`). Accepted or permanently refused deliveries are deleted at the relay. Refusals are counted on the relay. A connection without a webhook secret is not pulled.
- **No cursor.** The plan had the relay list after a cursor; since every delivery Baluarte has seen is deleted, the oldest-first list is enough, and a lost acknowledgement only shows a delivery again, which is a duplicate.
- **The pull token is Baluarte's.** It is generated when the relay is saved (or with *New pull token*), shown once, and sealed as `connection_relay_token:<id>`. The implementer puts it in the relay instead of inventing one.
- **Expired deliveries.** The Supabase function deletes deliveries older than 7 days each time it is listed, so it needs no scheduler.
- **The guide's dashboard steps.** The **Verify JWT** switch was confirmed by hand: *Edge Functions*, the function, *Details*, *Function configuration*.
- **New Supabase API keys.** Newer projects give functions `SUPABASE_SECRET_KEYS`, and the legacy service role key may be absent; the function uses the new secret key when there is one.

### As built (M22.6)

Checked on the local deployment, with the GitLab connection and the test organization's GitHub App connection in one workspace.

- **One baseline.** The recommended baseline, already applied to the GitLab instance, was applied to the whole GitHub organization through review. Both connections are evaluated by the same version. On GitHub every pass and fail cites the observations it was judged from. Rules with no GitHub equivalent (project access tokens, privileged members, GitLab security policies) are *unsupported* and cite nothing.
- **Through the relay.** A label created on GitHub reached the Supabase relay, was pulled, verified and processed, and the read it queued recorded the new label 17 seconds after GitHub sent it. The evaluation that followed ran 10 seconds later.
- **By scheduled collection.** The GitHub connection is collected on its schedule as well, and a delivery's read and a scheduled read of the same item do not duplicate a record.
- **Redelivery.** See [Webhooks](#webhooks): it keeps the delivery ID and is signed with the current secret.
- **Wording.** A GitHub connection is called an *organization* on the baseline pages and in policy changes, and the dashboard says the inventory covers the repositories the App installation can read; GitLab wording is unchanged. Policy changes now carry their connection's `provider`.
- **Known limitations.**
  - Baluarte reads GitHub and does not change it: change sets, label plans and remediation apply to GitLab only.
  - GitHub Enterprise Server and behaviour that needs a paid plan are not tested.
  - The scripted GitHub used in the tests is rebuilt from recordings of the free-plan test organization.

## Free-plan probes (M32.1)

Probed on the free test organization on 2026-12-29 with the GitHub CLI, for the free-plan gaps
([ADR-0035](architecture/ADR-0035-free-plan-gaps.md)). Each read is added to the recording with the
step that first uses it.

| Read | Endpoint | Answer on Free | Used by |
| --- | --- | --- | --- |
| Dependabot alerts | `GET /repos/:owner/:repo/dependabot/alerts` | `200` on public and private repositories once alerts are on; `403 Dependabot alerts are disabled for this repository` otherwise, a setting, not the plan. Turned on for the private test repository to confirm | Vulnerability evidence (M32.5): `403 disabled` is `unknown` with that reason |
| Collaborators | `GET /repos/:owner/:repo/collaborators?affiliation=all` | `role_name` and `permissions` (`admin`, `maintain`, …) on public and private repositories | Privileged members (M32.5) |
| Environments | `GET /repos/:owner/:repo/environments` | Public: `protection_rules` such as `required_reviewers`. Private on Free: none can be made | Deployer checks (M32.2) on private repositories, where nothing protects a deployment |
| Deployments | `GET /repos/:owner/:repo/deployments` | `creator` on each deployment | Deployer checks (M32.2) |
| Reviews | `GET /repos/:owner/:repo/pulls/:number/reviews` | `submitted_at` (read today) and `commit_id`, the commit each review was given on | Stale approvals (M32.2) |
| Organization audit log | `GET /orgs/:org/audit-log` | `404`; GitHub documents it for Enterprise Cloud | The settings change timeline instead (M32.2) |
| Fine-grained tokens | `GET /orgs/:org/personal-access-tokens` | `404` with a user's token; needs a GitHub App with organization `personal_access_tokens` read | Access tokens (M32.5), with that permission as optional |

## Open questions

Answered in M13.2: the App's private key is sealed as `connection_token:<id>`, like added connections' tokens. Still open:


- A live GitHub organization and test repositories, on GitHub Free and on a paid plan. Plan-dependent behaviour has to be recorded from real responses.
