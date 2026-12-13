# Fixes for findings on GitHub

Roadmap M24. Decided in [ADR-0027](architecture/ADR-0027-github-fixes.md).

[Remediation plans](REMEDIATION.md) fix open findings on GitLab. M24 lets the same plans fix GitHub repositories. The plans have the same lifecycle, the same separate approval and the same checks before and after each write. Everything else Baluarte does with GitHub stays read only.

## Steps

| Step | Delivers | Status |
|---|---|---|
| M24.1 | Write access: installation tokens narrowed to what each job needs, the granted permissions read from the installation, `BALUARTE_GITHUB_WRITES`, a GitHub writer, and the connection page showing whether fixes are possible and how to allow them | Built |
| M24.2 | GitHub fixes: plans for GitHub repositories with the two actions, applied and verified by the worker, tested against the scripted GitHub | Built |
| M24.3 | Acceptance against the test organization; docs, help, Helm and Compose brought up to date | Built |

M24 is done and released as v0.3.0.

## Write access (M24.1)

- **Narrowed tokens.** GitHub lets an App ask for an installation token with fewer permissions than the installation has, and for named repositories only (`POST /app/installations/:id/access_tokens` with `permissions` and `repositories`). Collection asks for the read permissions listed in [Authentication](GITHUB_INTEGRATION.md#authentication). A fix asks for `administration: write` and `metadata: read` for its one repository. Tokens are cached per purpose, never shared between them.
- **Granted permissions.** The installation (`GET /app/installations/:id`, as the App) lists what the organization granted. A new capability, `repos.administration_write`, is supported when `administration` is `write`. It is read with every collection, so a permission accepted on GitHub shows up at the next run.
- **Allowing fixes.** The App is still created read only. The connection page shows *Fixes: not allowed* and the two steps:
  1. In the App's settings on GitHub, set the repository permission Administration to *Read and write* and save.
  2. An organization owner accepts the new permission on the installation's page.
  Until both are done, plans for the connection can be created and approved but not applied.
- **The switch.** `BALUARTE_GITHUB_WRITES=true` allows GitHub fixes for the whole deployment, separately from `BALUARTE_REMEDIATION_WRITES` for GitLab. It is off in the sandbox whatever it says. The connection's *Fixes for findings* panel shows it. Helm: `github.writes`. Compose: in the API and worker environment.
- **The writer.** A small client that sends only the two requests below, refuses anything else, and never retries. It has no read methods. Reads go through the collection client.
- **Token connections.** A GitHub connection that uses a token instead of the App is never written to. Its plans give the reason `github_app_required`.
- **Sandbox.** The sandbox refuses to create the writer, as it refuses the GitLab writers.

### As built (M24.1)

- `AppAuth` reads the installation (`GET /app/installations/:id`) before minting each token and keeps what it grants. A collection token asks for each permission in `READ_PERMISSIONS` the installation grants, at `read`, and is refused when it grants none. `AppAuth.for_repository(id)` gives a fix's credential: its token asks for `FIX_PERMISSIONS` and `repository_ids: [id]`, and is refused without a request to GitHub when Administration is not `write`. The App manifest's permissions come from the same list.
- The capability probe `repos.administration_write` is `supported` when the installation grants Administration write, `forbidden` when it grants less, and `skipped` for a token connection. It is not a core probe, so a read-only App still collects as `ok`.
- `baluarte.integrations.github.writer.GitHubWriter` takes only a repository-scoped `AppAuth`. It sends `PATCH /repos/:owner/:repo` with `private` or `internal` only, and `POST /repos/:owner/:repo/rulesets` with the ruleset described below. Each request is sent once, with no retry and no redirect, and a failed token mint becomes a failed write that sends nothing. The sandbox refuses to create it.
- `connections.github_fix_auth` builds a fix's credential from a connection, and refuses a token connection.
- `GET /api/v1/connections` returns `fixes` for GitHub connections: `writes_enabled`, `app`, `permission` (`write`, `read` or `unknown`, from the latest capability snapshot) and `allowed`. The Connections page shows them in a *Fixes for findings* panel, with the steps to allow fixes when the permission is missing.

## GitHub fixes (M24.2)

The rules are the ones GitHub repositories are already judged by, so planning needs no new rule.

| Action | Rule | Request | Chosen value | Needs |
|---|---|---|---|---|
| `restrict_project_visibility` | `gitlab.project.visibility` | `PATCH /repos/:owner/:repo` with `{"visibility": ...}` | The least exposed level the rule allows: `private`, or `internal` only on Enterprise Cloud. A change that would make the repository more visible is skipped | `administration` write |
| `protect_default_branch` | `gitlab.branch.default_protected` | `POST /repos/:owner/:repo/rulesets` creating an active branch ruleset named `Baluarte: protect <branch>` that targets exactly `refs/heads/<branch>`, with the rules `deletion`, `non_fast_forward` and `pull_request` (no required approvals; review counts belong to the approvals rule) and no bypass actors | Nobody can delete or force-push the default branch, and changes arrive by pull request | `administration` write |

- **Planning** is unchanged, except that a plan that fixes both protects the branch first. Plans come from stored evidence only, `unknown` and `unsupported` results are never planned, and the skip reasons are the same. A private repository on the free plan, where GitHub refuses protection, is `unsupported` and so is never planned. A step records the repository's owner and name, its GitHub ID and the evidence it came from.
- **Preconditions read before writing.** For visibility: the repository is still at the planned visibility and not archived. For protection: the default branch is still the planned one, classic protection still answers `404 Branch not protected`, and `GET /repos/:owner/:repo/rules/branches/:branch` still shows no active rule. A ruleset named `Baluarte: protect <branch>` that is already there counts as already done.
- **Verify by reading back** with a collection token. Visibility: the repository shows the intended visibility. Protection: the branch's rules include the three rules from a ruleset with that name.
- **Effects recorded in each step.** Making a repository private hides it from everyone outside the organization at once. GitHub's documentation also lists effects that cannot be undone, such as stars and watchers being removed and public forks being separated. The effects are confirmed against the test organization in M24.3. Protecting the branch stops direct pushes, including from administrators, because there are no bypass actors.
- **Excluded,** and listed in every plan under `excluded_actions`:
  - Changing or deleting an existing protection or ruleset, since classic protection is replaced whole by `PUT`.
  - Required review counts.
  - Security features.
  - Organization settings such as two-factor authentication.
- **Refusals** (`can_apply` and 409 `reasons`): `github_writes_disabled`, `github_write_permission_missing`, `github_app_required`, and the existing `not_approved`, `expired`, `stale`, `projects_not_current` and `already_applying`.
- **Audit events** are the remediation events, with the provider in their details.
- **Tests** use the scripted GitHub, which answers as the test organization did in M24.3, including the `403` GitHub Free gives for rules on a private repository.

### As built (M24.2)

- `baluarte.remediation.plans` builds GitHub steps when the plan's connection is GitHub's. The plan carries `"provider": "github"`, the GitHub `excluded_actions` and its own `execution` note. Each step's `target` is the repository's GitHub ID and `owner/name`, and `requires` is `{"permission": "administration: write", "plan": "all"}`. The protection step's `request.body` is exactly what the writer sends (`writer.ruleset_body`). GitLab plans are unchanged.
- `can_apply` and the 409 from `POST /remediation/plans/:id/apply` give `github_writes_disabled`, `github_app_required` (a token connection) and `github_write_permission_missing` (the last collection's `repos.administration_write` probe is not `supported`) in place of the GitLab switch and token reasons.
- The worker's applier (`baluarte.remediation.execute`) reads with the connection's collection token and writes each step with `GitHubWriter` and a token for that repository alone (`baluarte.remediation.github_steps`). A protection step lists the repository's rulesets (`GET /repos/:owner/:repo/rulesets`) and the branch's rules: when the branch's rules include `deletion`, `non_fast_forward` and `pull_request` from a ruleset named `Baluarte: protect <branch>` the step is `skipped`; such a ruleset that does not apply them, any other active rule, or classic protection leaves the step `out_of_date` without writing. If the App lost Administration write after approval, minting the token fails, nothing is sent and the step fails.
- After the plan finishes, the connection is collected again (`github.collect`), so findings resolve through new evidence.
- The plan page names GitHub (*Apply to GitHub*, *GitHub requires*) for GitHub plans, and the Remediation help topic explains GitHub fixes.

### As built (M24.3)

- **Protection before visibility.** GitHub Free offers no branch rules on private repositories: once a repository is private, both creating and listing rulesets answer `403` with an invitation to upgrade. A plan that fixes both findings for a repository therefore orders the protection step first, so the branch is protected while the repository is still public, and then makes it private.
- **Refused by the plan.** A step that GitHub refuses because the organization's plan lacks the feature (`403` asking to upgrade) is `out_of_date` with nothing written, and the plan's other steps still run. Before M24.3 such a step failed and stopped the plan.

## Acceptance (M24.3)

On the test organization, with the App's Administration permission raised and accepted, and `BALUARTE_GITHUB_WRITES=true` on the local stack only:

- A plan for a throwaway public repository with an unprotected default branch is created, approved by someone else and applied. The branch gets the ruleset, the next collection shows the finding resolved, and the plan, the request and the read-back are in the audit log.
- Applying the same change again writes nothing.
- A repository made private by a plan shows the effects the step listed.
- Without the switch, without the permission, or for a token connection, the plan is refused with the matching reason, and nothing is sent to GitHub.
- `BALUARTE_REMEDIATION_WRITES` stays off throughout, and nothing is written to GitLab.

### Results (M24.3)

Run on 2026-12-13 against the test organization on GitHub Free, with `BALUARTE_GITHUB_WRITES=true` on the local stack only:

- A plan for a throwaway public repository with an unprotected default branch protected the branch first (`POST .../rulesets`, `201`, read back with `deletion`, `non_fast_forward` and `pull_request`), then made it private (`PATCH`, `200`, read back as `private`). Each step wrote once. The audit log holds the submission, approval, each write with its method, path and status, each step's read-back, and the result.
- The collection that followed resolved the visibility finding. Protection was then reported `unsupported`, because GitHub Free hides rules on private repositories, so neither finding could be planned again and applying the same change again could not write anything. A step whose fix is already in place is `skipped` without writing, which the tests cover.
- An earlier plan, which made a repository private before protecting its branch, showed why the order matters: GitHub refused the ruleset on the now private repository. That refusal is now `out_of_date`, as above.
- The approval was given in development mode by the same person, recorded as a development decision. In production, someone else must approve.
- The refusals for a disabled switch, a missing permission and a token connection are covered by the tests against the scripted GitHub.
- `BALUARTE_REMEDIATION_WRITES` stayed off, and nothing was written to GitLab.

## Not in M24

- GitHub change sets and label plans.
- GitHub Enterprise Server, deferred until an Enterprise account is available.
- Undoing a fix. Each step records the previous value, as GitLab steps do.
