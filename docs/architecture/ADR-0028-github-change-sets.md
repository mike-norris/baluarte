# ADR-0028: Change sets and label plans on GitHub

- Status: Accepted
- Date: 2026-12-13

## Context

Change sets and label plans write to GitLab only. On a GitHub connection, templates are assigned and drift is judged, but every change in a set is skipped as `unsupported` and label plans are refused ([CONFIGURATION_TEMPLATES.md](../CONFIGURATION_TEMPLATES.md), [LABELS.md](../LABELS.md)). M24 gave the GitHub App repository administration write for two fixes, with tokens narrowed to one repository and their own switch ([ADR-0027](ADR-0027-github-fixes.md)). ADR-0027 left change sets and label plans for later.

GitHub differs from GitLab in ways that shape the writes. Classic branch protection is written whole with a `PUT`, so changing it can drop settings Baluarte never read. Several rulesets and classic protection can cover one branch, and GitHub enforces the strictest of them. Topics allow fewer characters than GitLab topics. Labels belong to each repository, not to a group.

## Decision

- **Every setting GitHub supports.** Change sets write visibility, default branch protection, required approvals and resetting approvals on push, the security features a repository can turn on (secret scanning, push protection, Dependabot security updates), and Baluarte tags as topics. Enabling code scanning stays manual; deployment approvals, committer approval and approval override stay `unsupported`.
- **Only Baluarte's own ruleset.** Protection and approvals are written only to the one ruleset per default branch that Baluarte owns, `Baluarte: protect <branch>`, which fixes also create. A change set may create it, change it, or delete it. A branch that classic protection or another ruleset covers is `manual` for those settings. Classic protection, other rulesets and organization rulesets are never written.
- **Its own switch, the same App.** `BALUARTE_GITHUB_TEMPLATE_WRITES` allows GitHub change sets, separately from `BALUARTE_GITHUB_WRITES` for fixes and from the GitLab switches. The writes use the existing App's Administration write, with a token per repository.
- **Label plans too, last.** GitHub label plans write per repository, behind `BALUARTE_GITHUB_LABEL_WRITES`, and need the App's Issues permission raised to write, which an administrator opts into as for Administration.
- **Same lifecycle and guarantees.** Approval, two approvals for sensitive sets, the executor never being an approver, staged rollout, reading before each write, one write per attempt, reading back, rollback and the evidence check work as they do on GitLab.

## Consequences

- With both GitHub permissions granted, the App's key can change repository settings and labels on every installed repository. Tokens are still narrowed per job and per repository, and each kind of write has its own switch.
- Teams that protect branches with classic protection or their own rulesets get `manual` changes. Baluarte reports them but does not take them over.
- Topics written to GitHub use `key-value` instead of GitLab's `key:value`, so a tag whose key or value cannot be expressed in GitHub's topic format is not synchronized.
- Rolling back a ruleset Baluarte created deletes it. Rolling back visibility can make a repository public again, which is disclosed before the set is applied.

## Revisit when

An organization wants Baluarte to manage classic protection or existing rulesets, code scanning setup is wanted, or GitHub Enterprise Server is supported.
