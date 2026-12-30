# ADR-0035: Free-plan gaps, judged after the fact and compensated

- Status: Accepted
- Date: 2026-12-29

## Context

Many teams run GitHub and Bitbucket Cloud on their free plans. Those plans store or omit controls
that GitLab and paid plans enforce:

- **Bitbucket Free.** Merge checks that require approvals or passing builds only warn. Resetting
  approvals on new commits, deployment permissions, required two-step verification and an audit
  log need Premium. Members' two-step verification and account state are not reported, and
  Bitbucket has no releases or built-in security scanning.
- **GitHub Free.** A private repository gets no branch protection, rulesets, environment
  protection, code scanning or secret scanning. Organization rulesets need GitHub Team, and the
  organization audit log API needs Enterprise.

Today Baluarte reports each of these as `unsupported`, which an auditor reads as "not tested". No
feature of Baluarte can make a free plan enforce a control. It can judge what happened, run a
control in the plan's place and record it, and check the strongest control the plan does enforce.

## Decision

Settled with the user on 2026-12-29.

- **Detective controls from data Baluarte reads.** New judgements need no new write access:
  - **Stale approvals.** An approval given before a change's last commit does not cover what
    merged. This is a new option on `gitlab.change.reviewed`, on in the recommended baseline and
    the sandbox. Existing baselines keep their behaviour until someone turns it on.
  - **The deployer is not the author or the only approver** of a change a production deployment
    shipped.
  - **Inactive privileged accounts** from each member's last recorded activity and their identity
    links.
  - **A settings change timeline** in place of an audit log: what changed between two
    observations, narrowed by webhook deliveries. Removing protection from the default branch
    opens a finding. The person is not known on these plans, and the page says so.
- **Reviewed after merge, a separate outcome.** A change that fails `gitlab.change.reviewed` opens
  a finding that someone other than its author and committers must review within the baseline's
  deadline. The review is recorded in Baluarte. The change then reads **reviewed after merge**:
  counted as reviewed, but always shown, exported and sampled apart from reviews before the merge.
  An overdue review stays a failure. Provider APIs name committers by email, not username, so
  independence is checked against the author and the person who merged the change.
- **Compensated results.** An `unsupported` rule result can be linked to one of the organization's
  own controls ([ADR-0030](ADR-0030-compliance-officer-platform.md)) as its compensating control.
  While that control is met and its review ([ADR-0031](ADR-0031-control-reviews.md)) is not
  overdue, the result counts as covered and reads **compensated by** the control. It is never shown
  as the provider enforcing it. The link is audited.
- **The strongest enforced control.** A new rule judges that merges and pushes to the default
  branch are limited to a small named group. Bitbucket Free enforces that restriction, and GitHub
  public repositories can.
- **Settings by hand.** "Fix in Bitbucket" and "Fix in GitHub" lists give the steps for each failing
  setting and confirm them at the next collection, as "Fix in GitLab" does. Baluarte still writes
  nothing to Bitbucket ([ADR-0034](ADR-0034-bitbucket-cloud.md)).
- **New reads, probed first.** Each new read is recorded on the free test workspace or organization
  before anything relies on it, as in M22.1 and M31.1. On Bitbucket that covers Code Insights
  reports, the pipeline file, tags and access tokens. On GitHub it covers Dependabot alerts,
  collaborators for privileged members, and fine-grained tokens through the App's optional
  organization `personal_access_tokens` read. Every Bitbucket request stays a `GET`.
- **One release.** M32.1 to M32.6 ship as v0.11.0. A Forge merge-check app for Bitbucket stays a
  separate spike.

## Consequences

- An auditor can tell, for every control on a free plan, whether the provider enforced it, Baluarte
  judged it afterwards, or an owned control compensated for it.
- Two new outcomes, **reviewed after merge** and **compensated by**, appear in results, reports,
  exports and audit packages.
- Upgrading changes no existing baseline's results. Stale approvals apply only where a baseline
  turns them on.

## Revisit when

A provider starts enforcing these controls on its free plan, or a paid test organization or
workspace becomes available.
