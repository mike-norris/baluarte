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

## Next

M27.2 sends requests (copied as text, exported, or opened as a GitLab issue through the issue write switch), records their status, and marks them done when their findings pass.
