# ADR-0023: Sandbox

- Status: Accepted
- Date: 2026-12-03

## Context

The requirements ask that Baluarte can be tried without provider credentials, in a clearly labelled environment kept apart from live data. Today every area needs a GitLab or GitHub connection, an identity provider, and real people's time and pay before it shows anything.

Workspaces (ADR-0013) separate connections and evidence, but people, time, rates, costs and plans are deployment-wide. Fictional data in a workspace of a live deployment would therefore mix into live finance reports.

## Decision

- **A separate deployment, called the sandbox:** its own Compose project and database. It is always named the sandbox, never a demo.
- **Both sides guarded:**
  - `BALUARTE_SANDBOX=true` turns sandbox mode on.
  - The database holds a mark, `live` or `sandbox`, that cannot be changed once set. A database becomes `sandbox` only while it is still empty.
  - The API and worker refuse to start when the setting and the mark disagree.
- **Closed:** the sandbox makes no outbound calls. Connections, collection, provider writes, notifications, audit shipping, webhooks and link checks are refused.
- **Labelled output:** a banner on every page, and an environment field in every export manifest, evidence package and report PDF.
- **Persona sign-in:** the sign-in page offers fictional people, one per role, without passwords. This exists only in sandbox mode on a sandbox database.
- **Generated through the domain code:** the seed writes observations, time and rates as their real sources would. Findings, costs and reports are then computed by the same code a live deployment uses.
- **Compose only:** the Helm chart offers no sandbox mode.

## Consequences

- The sandbox shows real behaviour, so it also serves as an end-to-end check of every area.
- Its data must change with the domain: a new required field or workflow needs the seed updated, which the sandbox smoke test in CI enforces.
- Passwordless sign-in is acceptable only because the mark keeps sandbox mode off live databases. Both checks (setting and mark) must stay.
- Sandbox exports verify like any others but say where they came from, so they cannot be presented as audit evidence.
