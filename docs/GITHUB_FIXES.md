# Fixes for findings on GitHub

Roadmap M24. Decided in [ADR-0027](architecture/ADR-0027-github-fixes.md).

[Remediation plans](REMEDIATION.md) fix open findings on GitLab. M24 lets the same plans fix GitHub repositories. The plans have the same lifecycle, the same separate approval and the same checks before and after each write. Everything else Baluarte does with GitHub stays read only.

## Steps

| Step | Delivers | Status |
|---|---|---|
| M24.1 | Write access: installation tokens narrowed to what each job needs, the granted permissions read from the installation, `BALUARTE_GITHUB_WRITES`, a GitHub writer, and the connection page showing whether fixes are possible and how to allow them | Planned |
| M24.2 | GitHub fixes: plans for GitHub repositories with the two actions, applied and verified by the worker, tested against the scripted GitHub | Planned |
| M24.3 | Acceptance against the test organization; docs, help, Helm and Compose brought up to date | Planned |

Release v0.3.0 follows M24.

## Write access (M24.1)

- **Narrowed tokens.** GitHub lets an App ask for an installation token with fewer permissions than the installation has, and for named repositories only (`POST /app/installations/:id/access_tokens` with `permissions` and `repositories`). Collection asks for the read permissions listed in [Authentication](GITHUB_INTEGRATION.md#authentication). A fix asks for `administration: write` and `metadata: read` for its one repository. Tokens are cached per purpose, never shared between them.
- **Granted permissions.** The installation (`GET /app/installations/:id`, as the App) lists what the organization granted. A new capability, `repos.administration_write`, is supported when `administration` is `write`. It is read with every collection, so a permission accepted on GitHub shows up at the next run.
- **Allowing fixes.** The App is still created read only. The connection page shows *Fixes: not allowed* and the two steps:
  1. In the App's settings on GitHub, set the repository permission Administration to *Read and write* and save.
  2. An organization owner accepts the new permission on the installation's page.
  Until both are done, plans for the connection can be created and approved but not applied.
- **The switch.** `BALUARTE_GITHUB_WRITES=true` allows GitHub fixes for the whole deployment, separately from `BALUARTE_REMEDIATION_WRITES` for GitLab. It is shown read only in Settings like the other write switches. Helm: `writes.github`. Compose: in the API and worker environment.
- **The writer.** A small client that sends only the two requests below, refuses anything else, and never retries. It has no read methods. Reads go through the collection client.
- **Token connections.** A GitHub connection that uses a token instead of the App is never written to. Its plans give the reason `github_app_required`.
- **Sandbox.** The sandbox refuses to create the writer, as it refuses the GitLab writers.

## GitHub fixes (M24.2)

The rules are the ones GitHub repositories are already judged by, so planning needs no new rule.

| Action | Rule | Request | Chosen value | Needs |
|---|---|---|---|---|
| `restrict_project_visibility` | `gitlab.project.visibility` | `PATCH /repos/:owner/:repo` with `{"visibility": ...}` | The least exposed level the rule allows: `private`, or `internal` only on Enterprise Cloud. A change that would make the repository more visible is skipped | `administration` write |
| `protect_default_branch` | `gitlab.branch.default_protected` | `POST /repos/:owner/:repo/rulesets` creating an active branch ruleset named `Baluarte: protect <branch>` that targets exactly `refs/heads/<branch>`, with the rules `deletion`, `non_fast_forward` and `pull_request` (no required approvals; review counts belong to the approvals rule) and no bypass actors | Nobody can delete or force-push the default branch, and changes arrive by pull request | `administration` write |

- **Planning** is unchanged. Plans come from stored evidence only, `unknown` and `unsupported` results are never planned, and the skip reasons are the same. A private repository on the free plan, where GitHub refuses protection, is `unsupported` and so is never planned. A step records the repository's owner and name, its GitHub ID and the evidence it came from.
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
- **Tests** use the scripted GitHub, rebuilt from recordings of the requests' real answers made against throwaway repositories in M24.3.

## Acceptance (M24.3)

On the test organization, with the App's Administration permission raised and accepted, and `BALUARTE_GITHUB_WRITES=true` on the local stack only:

- A plan for a throwaway public repository with an unprotected default branch is created, approved by someone else and applied. The branch gets the ruleset, the next collection shows the finding resolved, and the plan, the request and the read-back are in the audit log.
- Applying the same change again writes nothing.
- A repository made private by a plan shows the effects the step listed.
- Without the switch, without the permission, or for a token connection, the plan is refused with the matching reason, and nothing is sent to GitHub.
- `BALUARTE_REMEDIATION_WRITES` stays off throughout, and nothing is written to GitLab.

## Not in M24

- GitHub change sets and label plans.
- GitHub Enterprise Server, deferred until an Enterprise account is available.
- Undoing a fix. Each step records the previous value, as GitLab steps do.
