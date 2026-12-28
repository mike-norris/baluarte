# ADR-0034: Bitbucket Cloud, read and judge

- Status: Accepted
- Date: 2026-12-28

## Context

Baluarte governs GitLab and GitHub.com through the common provider layer
([ADR-0014](ADR-0014-provider-integrations.md)). Teams also keep code on Bitbucket Cloud, often on
its Free plan, and want the same baseline, evidence and reports there.

The Free plan stores some controls that it does not enforce. A branch restriction that blocks
pushes, force pushes or deletion is enforced on every plan. A merge check that requires approvals
or passing builds is saved and readable on Free, but only warns: anyone with write access can merge
anyway. Resetting approvals when a pull request changes, and requiring two-step verification for a
workspace, are Premium only. An author may approve their own pull request.

Bitbucket retired app passwords. Its REST API now takes an Atlassian API token with Bitbucket
scopes, sent with the account's email address over HTTP Basic authentication. A token must expire
within a year.

## Decision

Settled with the user on 2026-12-28.

- **Read and judge.** A Bitbucket connection discovers a workspace's projects and repositories,
  collects their settings and changes, and judges the rules that already exist. Baluarte writes
  nothing to Bitbucket: the adapter sends only `GET` requests, whatever the token's scopes allow,
  and the tests check every request it makes.
- **A connection is one workspace.** It holds the workspace slug, the account's email address and
  the API token, sealed like other connection secrets. Workspace access tokens, which need a paid
  plan, may be added later.
- **Free first, plans detected.** Each rule says what it reads on Bitbucket. A control the plan
  cannot enforce gives `unsupported`, never `pass` or `fail`: approval counts on Free are
  `unsupported` with the reason "Bitbucket Free cannot enforce approvals". The change rules still
  judge what actually happened, so an unreviewed merge fails `gitlab.change.reviewed` on any plan.
- **Rules on Bitbucket.**
  - `gitlab.project.visibility`: `private` or `public` (Bitbucket has no `internal`).
  - `gitlab.branch.default_protected`: a branch restriction on the main branch that blocks
    pushes, force pushes or deletion.
  - `gitlab.project.merge_request_approvals`: judged from the approval and build merge checks on
    paid plans; `unsupported` on Free. `forbid_author_approval` and `reset_approvals_on_push` are
    `unsupported` where Bitbucket has no setting for them.
  - `gitlab.project.privileged_members`: members with `admin` permission on the repository.
  - `gitlab.group.two_factor_required`: `unsupported` on Free; Bitbucket does not report
    members' two-step verification.
  - `gitlab.change.reviewed`, `gitlab.change.pipeline_passed` and
    `gitlab.change.deployed_after_review`: pull requests and their approvals, direct pushes with
    their parents (a repository's first commit is not a direct push), Pipelines runs and
    deployments.
  - Security policies, security features, access tokens and labels have no Bitbucket equivalent
    and give `unsupported`.
- **Webhooks through the relay.** Bitbucket can call a webhook on every plan. As with GitHub
  ([ADR-0025](ADR-0025-github-live-organization.md)), most deployments sit on a private network,
  so deliveries go through the relay and scheduled collection stays the source of completeness.
  How Bitbucket signs a delivery is confirmed against a live workspace before it is relied on.
- **Built from recordings.** A throwaway test workspace on the Free plan, with a second member,
  provides the real responses. A probe records each read with tokens, people and numeric IDs
  replaced, and the offline fakes are built from those recordings, as for GitHub (M22.1).
- **In the sandbox.** A fictional Bitbucket workspace joins the sandbox's GitLab and GitHub data.

## Consequences

- One baseline governs GitLab, GitHub and Bitbucket. A Free workspace shows `unsupported` for
  controls it cannot enforce, so a passing result never rests on a warning.
- The capability matrix in `docs/BITBUCKET_INTEGRATION.md` records each endpoint, scope and plan
  requirement as observed.
- Bitbucket Data Center, Bitbucket writes and fixes, and Bitbucket issues stay out of scope.

## Revisit when

Bitbucket enforces merge checks on Free, changes its authentication again, or users ask for
Bitbucket Data Center or for fixes written to Bitbucket.
