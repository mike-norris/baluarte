# Changes to request

Roadmap M27.1. Decided in [ADR-0030](architecture/ADR-0030-compliance-officer-platform.md).

The compliance officer enforces the baselines by asking GitLab and GitHub administrators and code owners for changes. Findings are listed one per project and rule, but many share one cause. **Changes to request** (`/changes-to-request`, `GET /api/v1/change-requests`) groups the open findings of the connection in use by the one change that clears them, and says who makes it and where.

## Remedies

A remedy is worked out from a finding's latest evaluation on each read; nothing is stored. It has:

- **change:** what to change, in plain words;
- **who:** the person who can make it, by role, with the group, organization or project when there is one;
- **where:** each place it is made, with a link to the provider page and the findings it clears;
- **kind:** `setting` clears when the next collection shows it changed; `past_activity` clears when the failing changes leave the rule's window, on the date shown; `not_a_problem` needs nobody.

Findings whose remedies are the same change are one request: an instance setting is one place for every project, and the same approval rule on five projects is one request in five places.

| Rule type | Change | Who | Grouped by |
|---|---|---|---|
| `gitlab.group.two_factor_required` | Shorten the instance's grace period, or require 2FA (with the grace period) on the top-level group; on GitHub, require 2FA in the organization | Instance administrator, group owner or organization owner | The instance, top-level group or organization |
| `gitlab.security_policy.scan_execution` | Add a scan execution policy running the required scans on every default branch | Maintainer of the group's security policy project | Top-level group and scans |
| `gitlab.security_policy.approval` | Add an approval policy requiring the approvals on every merge request to protected branches | Maintainer of the group's security policy project | Top-level group and rule settings |
| `gitlab.project.merge_request_approvals` | Require the approvals, and the author, committer, reset and override settings the rule asks for | Project maintainer (repository admin on GitHub) | Rule settings |
| `gitlab.project.privileged_members` | Reduce Maintainer or Owner access to the limit, and remove inactive accounts | Owner of the parent group (repository admin on GitHub) | Parent group and the same people |
| `gitlab.project.access_tokens` | Replace project access tokens that break the token rules | Project maintainer | Rule settings |
| `gitlab.project.visibility` | Set visibility to a level the rule allows | Project maintainer (repository admin on GitHub) | Allowed levels; Baluarte can plan this fix |
| `gitlab.branch.default_protected` | Protect the default branch | Project maintainer (repository admin on GitHub) | Provider; Baluarte can plan this fix |
| `gitlab.change.reviewed`, `.pipeline_passed`, `.deployed_after_review` | Past activity: clears when the newest failing change leaves the window; the setting that stops new ones is named | Project maintainer (repository admin on GitHub) | Rule type, one place per project with its own date |
| Any other rule type | The evaluation's reason | Project maintainer (repository admin on GitHub) | Rule type and project |

- A failing result's clearing date is the day after the newest failing change leaves the window (`changed_at` + `window_days` + 1).
- An `unknown` result on a project that is `missing` is **not a problem**: its findings close by themselves after three project discoveries miss it ([EVALUATION.md](EVALUATION.md#removed-projects)). Other `unknown` results ask for nothing and are counted as `cannot_tell`.
- Requests are ordered: settings, then past activity, then not a problem; within each, the worst severity and the most findings first.

## Saved requests

Roadmap M27.2. A change worth following is saved as a request (`POST /api/v1/change-requests/saved` with its `key`; `remediation:plan`, held by administrators and analysts). Saving copies the change, who and where, with the findings it clears, so the request reads as it was sent (migration 0079, tables `change_request` and `change_request_finding`).

- **States.** `open` (saved), `sent`, `done` and `withdrawn`. One open or sent request per connection and change; saving the change again adds the findings that appeared since ("Add new findings").
- **Sending.**
  - *As text:* the request's message (`GET …/saved/{id}/message`) says what to change, who makes it, why (how many findings, how severe), and where, with provider links and links to the findings when Baluarte's public address is set. "Copy as text" shows it, copies it, and records it as sent (`POST …/saved/{id}/sent`, `via: text`).
  - *In an export:* `POST …/saved/export` returns the listed open and sent requests as CSV, one row per place; open ones among them are recorded as sent by export, and sent ones keep how they were sent. Cells a spreadsheet would read as formulas start with an apostrophe.
  - Sending again records the latest way.
- **Done.** After each successful evaluation, a request whose findings are all resolved is marked done. An excepted finding keeps it open: an exception is not a fix.
- **Done in the sandbox (M27.6).** **Collect again** under the saved requests (`POST /api/v1/change-requests/sandbox-collect`, `remediation:plan`, 404 outside the sandbox) queues collection from the fictional GitLab and GitHub, read as if the people asked made each change of a sent or done request. Evaluation follows and marks the sent requests done as above. A request saved but not sent changes nothing. Audited as `sandbox.collect_requested`.
- **Withdrawn.** With a note of 10 to 2,000 characters; it stays in history and its findings stay open.
- **Exceptions until past activity clears.** For a past-activity request, "Request exceptions until it clears" asks for an exception to each rule and project of its open findings, ending the day after they clear by themselves (`POST …/saved/{id}/exceptions`; `exception:request`). Each needs someone else's approval, like any exception. Projects and rules that already have one, or whose clearing date is unknown or more than 365 days ahead, are skipped and listed with the reason.
- **History.** Every step is an audit event: `change_request.saved`, `.extended`, `.sent`, `.withdrawn` and `.done` (by `system:change-requests`).
- **Lists.** `GET /api/v1/change-requests/saved?state=active|done|withdrawn` lists them, newest first, with how many of their findings are resolved. On the page, each change shows its saved request, and **Saved requests** below lists them.
- **Phones.** Requests are read on a phone and acted on from a larger screen.

## GitLab issues

- **Opening.** "Open as GitLab issue" (`POST /api/v1/change-requests/saved/{id}/issue` with a `project` path; `remediation:plan`) opens one issue in a monitored project of the connection: the title is the change and the description is the request's message. The project of all its findings, when they share one, is suggested (`suggested_project`); for an instance or group change, choose the project where the people who make it will see it.
- **Recorded.** The request becomes sent `as a GitLab issue`, with the issue's address. The write is audited as `issues.write` with the path, GitLab's answer and the issue; a refusal is audited too and the request stays as it was.
- **When it is available** (`GET /api/v1/change-requests/issues`): with `BALUARTE_ISSUE_WRITES=true` and the GitLab write token stored (the token label and issue plans use), on the primary GitLab connection, which the token belongs to. Otherwise the button is not shown and the page says why.
- **Once.** `POST /projects/:id/issues` with a title and description only; it is never retried, and nothing else about the issue is changed afterwards. The issue's own state does not close the request: its findings do.
- **Sandbox.** The fictional GitLab answers with a made-up issue link, so the step can be tried without anything leaving the sandbox.

## GitHub issues

- **Opening.** On a GitHub connection the same step reads "Open as GitHub issue" and the same route opens one issue in a monitored repository: `POST /repos/{owner}/{repo}/issues` with a `title` and `body` only. The request becomes sent `as a GitHub issue`, with the issue's address, audited as `issues.write` like GitLab.
- **The App's permission.** It is written through the connection's GitHub App, with a token narrowed to `issues: write` and `metadata: read` for that one repository, the same token label plans use. The App's repository Issues permission must be Read and write; it stays read until an administrator raises it on GitHub and an owner accepts ([GITHUB_CHANGE_SETS.md](GITHUB_CHANGE_SETS.md)). A connection with a personal access token cannot open issues.
- **Its own switch.** `BALUARTE_GITHUB_ISSUE_WRITES=true` (Helm `github.issueWrites`), separate from the GitLab `BALUARTE_ISSUE_WRITES` and from GitHub label plans. When it is off, the App lacks Issues write, or the connection does not use the App, the button is not shown and the page says why.
- **Sandbox.** The fictional GitHub answers with a made-up issue link, as the fictional GitLab does.
