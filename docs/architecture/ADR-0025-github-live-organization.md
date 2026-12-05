# ADR-0025: GitHub against a live organization

- Status: Accepted
- Date: 2026-12-04

## Context

GitHub support (M13) is tested against scripted fakes of GitHub's documented API. Several behaviours are marked **to verify** in [GITHUB_INTEGRATION.md](../GITHUB_INTEGRATION.md): ruleset parameter names, owner visibility of two-factor settings, plan refusals and licence wording. GitHub releases are not read. Adding a GitHub App connection asks the person to create the App by hand and type its App ID and installation ID.

## Decision

- **A dedicated test organization.** A free GitHub organization is created only for Baluarte testing, with throwaway repositories set up through the API. No real organization is used.
- **Recorded responses.** A probe records the real response to each read Baluarte makes, with tokens, people and IDs replaced. The fakes are rebuilt from these recordings, so tests keep running without the network and without credentials.
- **Reads only.** This milestone proves and fixes every GitHub read, rule and webhook, and adds releases. Writes to GitHub settings come in a later milestone, behind their own switch and token as on GitLab.
- **The App is created from Baluarte.** GitHub's App manifest flow creates an App with the read permissions Baluarte needs. Its ID, private key and webhook secret are returned to Baluarte and sealed straight away; the person never handles the key. Installing the App on the organization returns the installation ID the same way. Fine-grained tokens stay as the fallback.

## Consequences

- Each **to verify** row is settled by a recording or stays marked, never assumed.
- The manifest flow adds the second non-GET request to GitHub (the conversion of the manifest code), next to the installation token exchange. Both are allowlisted.
- Behaviour that depends on a paid plan can be recorded only if a paid test organization is available; until then it stays **to verify**.
- Live webhook delivery needs an address GitHub can reach. A local deployment can test signed delivery only through GitHub's redelivery of recorded payloads or a tunnel, chosen in M22.5.

## Amendment (2026-12-05, M22.3)

Most deployments run inside a private corporate network that GitHub cannot reach. So:

- The App is created **without a webhook**. Scheduled collection is the main path.
- A deployment that GitHub can reach adds the webhook in the App's settings on GitHub.
- Webhooks reach a deployment on a private network through a **relay**: a small service on the internet stores each delivery exactly as GitHub sent it, and Baluarte pulls from it. Nothing inbound is opened, and Baluarte still verifies GitHub's signature. This is the preferred setup without inbound internet access.
  - It is built into Baluarte.
  - It ships ready-made on Supabase with a guide for non-technical implementers, and as an open contract for other hosts.
  - The relay deletes each delivery once Baluarte acknowledges it, and purges any delivery left uncollected after 7 days.
  - It is added as M22.5. Acceptance moves to M22.6 and proves both scheduled collection and the relay.
- The manifest and install redirects go through the person's browser, so they work on a private network. GitHub accepted `http://127.0.0.1`.

