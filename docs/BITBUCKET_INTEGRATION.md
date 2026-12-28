# Bitbucket Cloud integration

Bitbucket Cloud is Baluarte's third provider, read and judge only, with the Free plan first
([ADR-0034](architecture/ADR-0034-bitbucket-cloud.md), roadmap M31).

## Status

| Step | Status |
| --- | --- |
| M31.1 Recordings and capability matrix | Done |
| M31.2 Adapter and connection | Done. See [As built (M31.2)](#as-built-m312) |
| M31.3 Settings rules | Next |
| M31.4 Change evidence | Planned |
| M31.5 Webhooks, sandbox, release v0.10.0 | Planned |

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

## Open questions

- Which plan a workspace is on: the API does not say, and M31.3 needs it to report approval
  counts on Free as `unsupported`.
- How Bitbucket signs webhook deliveries, confirmed against a live delivery (M31.5).
- Pipelines runs, steps and deployments, recorded once Pipelines is on in the test workspace.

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
