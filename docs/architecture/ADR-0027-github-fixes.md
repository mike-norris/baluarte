# ADR-0027: Fixes for findings on GitHub

- Status: Accepted
- Date: 2026-12-08

## Context

Remediation plans fix open findings on GitLab with two allowlisted actions, behind `BALUARTE_REMEDIATION_WRITES` and a write token separate from the read token ([ADR-0012](ADR-0012-remediation-writes.md)). GitHub connections are judged by the same rules, but Baluarte only reads them: the GitHub App it creates asks for read permissions only ([ADR-0025](ADR-0025-github-live-organization.md)). A failing GitHub repository can only be fixed by hand.

ADR-0007 and the GitHub integration contract expected writes to use a credential separate from collection. For GitHub that would mean a second App per organization, created, installed and kept apart from the first.

## Decision

- **Fixes only.** Remediation plans cover GitHub repositories with the same two actions as GitLab: restrict visibility, and protect the default branch. Change sets and label plans stay GitLab only.
- **One App, narrowed tokens.** The App Baluarte already uses gains repository `administration` write. It is not a second App. Each installation token asks GitHub for only what it is for. Collection asks for the read permissions it uses today, so it never holds a token that can write. A fix asks for repository `administration` write only, for the one repository it changes. Reading back after a write uses a collection token.
- **Opt-in permission.** New Apps are still created read only. An administrator who wants fixes changes the App's Administration permission to *Read and write* on GitHub, and an organization owner accepts it. Baluarte reads the installation's granted permissions and shows whether fixes are possible.
- **Its own switch.** `BALUARTE_GITHUB_WRITES=true` allows fixes on GitHub. GitLab fixes still need `BALUARTE_REMEDIATION_WRITES` and their write token, so either provider can be written to while the other stays read only.
- **A ruleset, not classic protection.** The default branch is protected by creating a new repository ruleset. Creating one never removes or replaces another protection, while classic protection is written with a `PUT` that replaces whatever is there.
- **Token-authenticated GitHub connections are never written to.** Only App connections can be.

## Consequences

- Anyone who can read the App's private key can write to repository administration on the installed repositories once the permission is granted. The key is already sealed, never shown and used only by the API and worker. The narrowed tokens limit what each running job can do, not what the key can.
- Raising the App's permission makes GitHub ask the organization owner to accept it, and until then the installation keeps its old permissions. Baluarte shows that state rather than failing a plan.
- Plans, approval, idempotency, verification by reading back and the audit events are those of GitLab fixes. A GitHub step is never retried and never undone by deleting anything.
- Making a public repository private on GitHub has effects that cannot be undone, recorded in each step's effects. The planner never makes a repository more visible.

## Revisit when

GitHub change sets or label plans are wanted, GitHub Enterprise Server is supported, or an organization requires writes from a credential separate from collection.
