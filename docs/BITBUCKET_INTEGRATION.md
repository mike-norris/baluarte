# Bitbucket Cloud integration

Bitbucket Cloud is Baluarte's third provider, read and judge only, with the Free plan first
([ADR-0034](architecture/ADR-0034-bitbucket-cloud.md), roadmap M31).

## Status

| Step | Status |
| --- | --- |
| M31.1 Recordings and capability matrix | Done |
| M31.2 Adapter and connection | Done. See [As built (M31.2)](#as-built-m312) |
| M31.3 Settings rules | Done. See [As built (M31.3)](#as-built-m313) |
| M31.4 Change evidence | Done. See [As built (M31.4)](#as-built-m314) |
| M31.5 Webhooks, sandbox, release v0.10.0 | Done. See [Webhooks](#webhooks) and [SANDBOX.md](SANDBOX.md) |
| M32.1 Free-plan probes ([ADR-0035](architecture/ADR-0035-free-plan-gaps.md)) | Done. See [Free-plan probes (M32.1)](#free-plan-probes-m321) |

## Authentication

Bitbucket Cloud retired app passwords. Baluarte uses an Atlassian API token created with
Bitbucket scopes ("Create API token with scopes" at id.atlassian.com, app **Bitbucket**), sent
with the account's e-mail address over HTTP Basic authentication. A token expires within a year.

- A token created without Bitbucket scopes is refused on every request with
  `401 API Token provided has no Bitbucket scopes.`
- Baluarte only reads. The token needs `read:user:bitbucket`, `read:workspace:bitbucket`,
  `read:project:bitbucket`, `read:repository:bitbucket`, `read:pullrequest:bitbucket` and
  `read:pipeline:bitbucket`, and should have nothing else. Baluarte sends only `GET` requests
  whatever the token allows; the recorded tests check that.

## As built (M31.1)

- **The test workspace** is on the Free plan, with two members. It has four throwaway
  repositories (named `bb-…` in the recordings):

  | Repository | Visibility | What it covers |
  | --- | --- | --- |
  | `bb-release` | public | No branch restrictions; two commits pushed straight to `main`, the first with no parent |
  | `bb-protected` | private | `main` restricted: no pushes, no force pushes, no deletion, one approval and one passing build required to merge. A pull request approved by the second member and merged; it merged although no build had run |
  | `bb-self` | private | One pull request merged with no approval; one approved only by its author, then squash-merged |
  | `bb-deploy` | private | A pipeline with a production deployment step; Pipelines not turned on |

- **Recording.** `backend/tests/test_bitbucket_recorded.py::test_record_the_test_workspace` makes
  every read listed below and saves the answers. It runs only when asked, with the e-mail address
  and the token in files outside the repository (only the token file's first line is read):

  ```sh
  BALUARTE_RECORD_BITBUCKET=<workspace>:<repository prefix> \
  BALUARTE_BITBUCKET_EMAIL_FILE=<file> BALUARTE_BITBUCKET_TOKEN_FILE=<file> \
  pytest tests/test_bitbucket_recorded.py -k record
  ```

- **Redaction** (`backend/tests/bitbucket_recording.py`) happens before anything is saved:
  - the workspace becomes `testworkspace`, and the repositories' shared prefix `bb-`;
  - display names become `Member N`, nicknames `member-N`, account IDs `account-N`, and e-mail
    addresses `member-N@example.invalid`;
  - every UUID is renumbered, URL-encoded ones in links included; avatar links point nowhere.

  Only `content-type` is kept from the headers. The recording test fails if the workspace, the
  prefix, the e-mail address or the token survives.

- **Replay.** `RecordedBitbucket` answers from `backend/tests/recordings/bitbucket/workspace.json`
  and lists any request it has no recording for. The replay tests check that the recording names
  no one, that every read was answered, and that the workspace is set up as described above.

## As built (M31.2)

- **A connection is one workspace**, added on the Connections page or with
  `POST /api/v1/connections/bitbucket` (`workspace`, `email`, `token`, optional `name`,
  `timeout_seconds` and `sync_interval_minutes`). Its URL is `https://bitbucket.org/<workspace>`,
  which keeps connection URLs unique; a removed workspace added again is restored with its data.
  The e-mail address and token are sealed together as the connection's credential and never
  returned or audited. `PATCH /api/v1/connections/:id` with a new `token` keeps the stored e-mail
  address unless `email` is given with it.
- **The client** (`baluarte.integrations.bitbucket.client`) sends only GET requests, with HTTP
  Basic authentication, whatever the token's scopes allow. It follows each page's `next` link
  (refusing one that leaves `api.bitbucket.org`), asks for 100 items a page (50 for pull
  requests), waits out a `429` once when the wait is short, retries server errors, and does not
  follow redirects. Errors use the shared classes, with Bitbucket's own message.
- **IDs.** Bitbucket identifies everything by UUID, and Baluarte keys provider rows on a number:
  each UUID becomes the first 53 bits of its SHA-256 (`provider_id`), small enough for a browser
  to read exactly. The workspace's and projects'
  evidence keeps the UUID. A repository no longer listed is looked up again by its stored path,
  since there is no lookup by that number.
- **The `bitbucket.collect` job** records the same collection runs as GitLab and GitHub:
  - `capabilities`: `GET /user`, `GET /workspaces/:ws`, the first page of repositories, members and
    repository permissions, and one repository's branch restrictions. `members.two_factor` is
    always `unsupported`. The token's account is recorded, never as an administrator.
  - `groups`: the workspace as the top group and each Bitbucket project as a group under it.
  - `projects`: repositories through the shared discovery engine (`is_private` gives `private` or
    `public`; `mainbranch` the default branch), and the workspace's members.
  - An evaluation is queued after each collection.
- **Rules** give `unsupported` on Bitbucket repositories, with a reason naming Bitbucket, until
  M31.3 judges them there. The inventory statement says the token sees what its account can read.
- **Read only.** Change sets, label plans, Baluarte's fixes, change requests opened as issues and
  the issue register refuse Bitbucket connections, or skip them.
- **Tests.** `tests/test_bitbucket.py` runs the client and capability detection against the
  recording, and collects the recorded workspace into a database. Every request must be a GET the
  recording holds.

## As built (M31.3)

- **Settings collection.** The `projects` run also reads, for each active repository:
  - the branch restrictions that apply to its main branch, by glob pattern or, through the
    effective branching model, by branch type. Users and groups exempted from a restriction are
    left out of the evidence (source `GET /repositories/:ws/:repo/branch-restrictions`);
  - who holds `admin`, `write` or `read` on it, from one workspace-wide listing (source
    `GET /workspaces/:ws/permissions/repositories`).
  A repository whose settings could not be read is never judged protected or unprotected; the run
  is `partial` and says how many were not read.
- **Plan.** Bitbucket does not report a workspace's plan, so Baluarte assumes Free. An
  administrator acknowledges a paid plan on the Connections page, or with
  `PATCH /api/v1/connections/:id` and `{"paid_plan": true}`. The change is audited and queues an
  evaluation of the connection (migration `0095`).
- **Rules.**

  | Rule type | On Bitbucket |
  | --- | --- |
  | `gitlab.project.visibility` | The repository's `is_private`, as `private` or `public` |
  | `gitlab.branch.default_protected` | Protected when a push, merge, force-push or deletion restriction applies to the main branch. Enforced on every plan |
  | `gitlab.project.merge_request_approvals` | `unsupported` on Free: merge checks only warn. On an acknowledged paid plan, the required approvals count only when *Prevent a merge with unresolved merge checks* is on; `reset_approvals_on_push` needs *Reset approvals when the source branch is modified*. `forbid_author_approval`, `forbid_committer_approval` and `forbid_override` have no equivalent, so they are `unsupported` |
  | `gitlab.project.privileged_members` | Members with the repository `admin` permission. `forbid_inactive_accounts` is `unsupported`: account state is not reported |
  | `gitlab.group.two_factor_required` | `unsupported`: two-step verification is not reported, and only enterprise plans can require it |
  | Every other rule type | `unsupported` with a reason naming Bitbucket; the change rules are judged from M31.4 |

  Every pass and fail cites the observation it was judged from.

## As built (M31.4)

- **Change evidence.** A `changes` run after the `projects` run reads merged pull requests (newest
  first, with each one's detail, activity and commits), the main branch's commits, Pipelines runs
  and deployments, and records them as [CHANGE_EVIDENCE.md](CHANGE_EVIDENCE.md#bitbucket-cloud)
  describes. Every request is a GET.
- **Rules.** `gitlab.change.reviewed`, `gitlab.change.pipeline_passed` (`require_tests` is
  `unsupported`), `gitlab.change.deployed_after_review` and `gitlab.change.privileged_active`
  (M32.2) are judged on Bitbucket repositories.
  The release rules stay `unsupported`: Bitbucket has no releases, tag deployments or deployment
  approvals to read.
- **Recording.** Re-recorded with the reader's listing of merged pull requests and each pull
  request's commits (74 exchanges). On the Free test workspace the merge with no approval and the
  one approved only by its author fail review, the change approved by the second member passes,
  and every change's pipeline fails: Pipelines is off.
- **Pages.** Bitbucket changes are named "Pull request #12", "On Bitbucket".

## Webhooks

A Bitbucket connection's **Webhook** panel sets up a secret, shown once, and the address and
events to give Bitbucket: on the Free plan in each repository's settings (Webhooks), since the
workspace's settings offer none there. Bitbucket can deliver directly, or
through the relay ([WEBHOOK_RELAY.md](WEBHOOK_RELAY.md#bitbucket-cloud)), which keeps Bitbucket's
headers. Deliveries go to `POST /api/v1/webhooks/bitbucket/<connection id>`:

- **Signature.** `X-Hub-Signature` is `sha256=` and the HMAC-SHA256 of the raw body under the
  secret, checked in constant time before anything is parsed. A webhook without a secret sends no
  signature, so its deliveries are refused.
- **Once.** Each `X-Request-UUID` is recorded once; a retry or a repeat answers `duplicate`.
- **Reads.** `repo:push`, `pullrequest:fulfilled`, `pullrequest:approved`,
  `pullrequest:unapproved` and `repo:commit_status_created`/`_updated` read that repository's
  changes again, with GET requests only. A repository created, changed, moved or deleted, or one
  not yet in the inventory, queues a full collection. Other events are recorded as ignored.
  Branch restrictions and permissions have no events: scheduled collection reads them.

Confirmed on the Free test workspace (2026-12-29): a repository webhook delivered a push, an
approval, a merge and two more pushes through the relay; each was verified, recorded once and
processed, and the next scheduled collection found the merged pull request exactly as the webhook
had read it.

## Free-plan probes (M32.1)

Probed on the Free test workspace on 2026-12-29, every request a `GET`, for the free-plan gaps
([ADR-0035](architecture/ADR-0035-free-plan-gaps.md)). Each read is added to the recording with the
step that first uses it.

| Read | Endpoint | Answer on Free | Used by |
| --- | --- | --- | --- |
| Approval and update times | `GET …/pullrequests/:id/activity` | Each `approval` and `update` has a `date`; each update carries the `source` commit at that moment | Stale approvals (M32.2) |
| Pull request commits | `GET …/pullrequests/:id/commits` | Each commit's `date`. The list includes the merge commit, so a commit dated after an approval is not by itself a later push; the activity's updates say when the source commit moved | Stale approvals (M32.2) |
| Code Insights reports | `GET …/commit/:commit/reports` | `200` with a page of reports; empty until a tool posts one | Security scan evidence (M32.4) |
| The pipeline file | `GET …/src/:commit/bitbucket-pipelines.yml` | The file's text, or `404 No such file or directory` | Pipeline scan step (M32.4) |
| Tags | `GET …/refs/tags` | Each tag with its `target` commit, the commit's `parents` and `date`. A lightweight tag has no `message`, `tagger` or `date` of its own | Tags as releases (M32.4) |
| Branch restrictions | `GET …/branch-restrictions` | `users` and `groups` on each restriction; a `push` restriction with neither lets nobody push | Merge restriction rule (M32.3) |
| Workspace members | `GET /workspaces/:ws/members` | No last activity or account state | Inactive accounts come from activity Baluarte records (M32.2) |
| Access tokens | `GET …/access-tokens`, `GET /workspaces/:ws/access-tokens` | `404 There is no API hosted at this URL` | No listing: `gitlab.project.access_tokens` stays `unsupported`, with a compensating own control offered (M32.4) |
| Audit log | `GET /workspaces/:ws/audit-log` | `404 There is no API hosted at this URL` | The settings change timeline instead (M32.2) |

Still open: Pipelines runs, deployments and who started each run. They need Pipelines turned on in
the test workspace, which needs two-step verification on the account that turns it on (M32.4).

## Open questions

- Pipelines runs and deployments, recorded once Pipelines is on in the test workspace: they are
  read with the shapes Bitbucket documents, not yet confirmed against a live run.

## Capability matrix

As recorded on the Free plan, 2026-12-28.

| Read | Endpoint | Answer on Free |
| --- | --- | --- |
| The token's account | `GET /user` | `has_2fa_enabled` is `null`: members' two-step verification is not reported |
| Workspace | `GET /workspaces/:ws` | `is_private`, `forking_mode`, `enforced_signed_commits` |
| Projects | `GET /workspaces/:ws/projects` | Listed |
| Members | `GET /workspaces/:ws/members` | Listed |
| Repository permissions | `GET /workspaces/:ws/permissions/repositories` | Each member's effective `admin`, `write` or `read` on each repository. `GET /repositories/:ws/:repo/permissions-config/users` lists only explicit grants, so it is not used |
| Repositories | `GET /repositories/:ws`, `GET /repositories/:ws/:repo` | `is_private` (Bitbucket has no `internal`), `mainbranch`, `fork_policy` |
| Branch restrictions | `GET /repositories/:ws/:repo/branch-restrictions` | `kind` with `pattern` and `value`: `push`, `force`, `delete` (enforced), `require_approvals_to_merge`, `require_passing_builds_to_merge` (merge checks: saved, but only warn on Free) |
| Branching model | `GET /repositories/:ws/:repo/effective-branching-model` | Answered |
| Commits | `GET /repositories/:ws/:repo/commits/:branch` | `parents`: a repository's first commit has none |
| Pull requests | `GET /repositories/:ws/:repo/pullrequests?state=…` | At most `pagelen=50` (`400 Invalid pagelen` above it) |
| Pull request | `GET /repositories/:ws/:repo/pullrequests/:id` | `participants` with `approved`, `author`, `merge_commit`, `closed_by` |
| Pull request activity | `GET /repositories/:ws/:repo/pullrequests/:id/activity` | Approvals and updates in order; at most `pagelen=50` |
| Build statuses | `GET /repositories/:ws/:repo/pullrequests/:id/statuses` | Empty with no builds |
| Pipelines settings | `GET /repositories/:ws/:repo/pipelines_config` | `404 Not found` until Pipelines is first turned on |
| Pipelines runs | `GET /repositories/:ws/:repo/pipelines` | Empty with Pipelines off |
| Environments, deployments | `GET /repositories/:ws/:repo/environments`, `…/deployments` | Empty with Pipelines off |
| Webhooks | `GET /workspaces/:ws/hooks`, `GET /repositories/:ws/:repo/hooks` | Listed |

Settled on the live workspace, outside the recording:

- A merge with one required approval and one required passing build went through with neither:
  merge checks only warn on Free.
- Turning on "reset approvals when the source branch changes" is refused: premium merge checks
  need a premium plan.
- An author can approve their own pull request.
- Turning on Pipelines requires two-step verification on the account that does it.
