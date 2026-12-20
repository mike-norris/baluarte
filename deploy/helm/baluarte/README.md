# Baluarte Helm chart

Deploys the Baluarte API, background worker and web UI to Kubernetes 1.29+. The web pod serves the UI and proxies `/api/` to the API Service, so an Ingress only needs to route to the web Service.

Every install and upgrade runs a `baluarte-migrate` Job; the API reports ready only once the schema is current.

## Install

Released charts and images are published to `ghcr.io/mike-norris` (see [releases](../../../docs/DEPLOYMENT.md#releases), including how to verify their signatures). The chart pulls the images of its own version from there; for a mirror or an air-gapped registry, set `global.imageRegistry`.

Use an external PostgreSQL in production. Create Secrets holding the owner's password and a new password for the app role (`baluarte_app`, which the migration Job creates), then:

```sh
kubectl -n baluarte create secret generic baluarte-database --from-file=password=./db-password
kubectl -n baluarte create secret generic baluarte-app-database --from-file=password=./app-db-password
helm install baluarte oci://ghcr.io/mike-norris/charts/baluarte --version 0.5.0 \
  --namespace baluarte --create-namespace \
  --set database.host=postgresql.example.internal \
  --set database.existingSecret=baluarte-database \
  --set database.app.existingSecret=baluarte-app-database \
  --set ingress.enabled=true --set ingress.host=baluarte.example.internal
helm test baluarte -n baluarte
```

Then open the web UI straight away and sign in as `admin` with the default password from [the quickstart](../../../docs/QUICKSTART.md). That password only lets you choose a new one; until you do, anyone who can reach Baluarte can. Then set up the identity provider and connections under Settings, give each administrator an account, and disable or delete `admin` ([SIGN_IN.md](../../../docs/SIGN_IN.md)). The API logs when it creates `admin`:

```sh
kubectl -n baluarte logs deploy/baluarte-api | grep "as 'admin'"
```

The API Deployment is named `<release>-baluarte-api`, or `<release>-api` when the release name already contains `baluarte` (as here). Setup completes when the first administrator signs in. Secrets entered in the UI are sealed with a key the chart generates (see `secretKey` below); back that Secret up with the database.

To configure sign-in in the chart instead, register a client with your identity provider (redirect URI `https://baluarte.example.internal/api/v1/auth/callback`), store its secret, and upgrade. Settings from the chart take precedence and are read-only in the UI:

```sh
kubectl -n baluarte create secret generic baluarte-oidc --from-file=client-secret=./oidc-client-secret
helm upgrade baluarte deploy/helm/baluarte -n baluarte --reuse-values \
  --set auth.oidc.issuer=https://idp.example.internal/realms/main \
  --set auth.oidc.clientId=baluarte \
  --set auth.oidc.existingSecret=baluarte-oidc \
  --set 'auth.oidc.adminGroups={baluarte-admins}'
```

GitHub sign-in works the same way. Create an OAuth App owned by the organization with the callback URL `https://baluarte.example.internal/api/v1/auth/github/callback` (the [help topic](../../../docs/SIGN_IN.md#setting-it-up) has every field), then:

```sh
kubectl -n baluarte create secret generic baluarte-github-signin --from-file=client-secret=./github-client-secret
helm upgrade baluarte deploy/helm/baluarte -n baluarte --reuse-values \
  --set auth.github.organization=your-org \
  --set auth.github.clientId=<client ID> \
  --set auth.github.existingSecret=baluarte-github-signin \
  --set 'auth.github.adminTeams={baluarte-admins}'
```

For evaluation only, `--set devDatabase.enabled=true` runs a single PostgreSQL pod with a generated password. It has no backups or high availability. Back up the external database with your provider's tooling; restore and verification steps are in [docs/OPERATIONS.md](../../../docs/OPERATIONS.md#kubernetes-helm).

## Key values

| Value | Default | Purpose |
|---|---|---|
| `global.imageRegistry` | `ghcr.io/mike-norris` | Registry prefix for the Baluarte images; set a mirror or air-gapped registry, or `""` for images loaded into the cluster by hand |
| `api.image.tag`, `web.image.tag` | chart `appVersion` | Image tags |
| `api.replicaCount`, `web.replicaCount`, `worker.replicaCount` | `1` | Replicas. Workers coordinate through PostgreSQL leases, so several can run safely |
| `worker.pollSeconds`, `worker.leaseSeconds` | `5`, `300` | Idle poll interval; how long a silent worker keeps a job before it is retried elsewhere |
| `worker.terminationGracePeriodSeconds` | `60` | Time to finish the current job after SIGTERM |
| `api.resources`, `web.resources` | small requests, memory limits | Resource requests and limits |
| `api.podDisruptionBudget.enabled`, `web.podDisruptionBudget.enabled`, `worker.podDisruptionBudget.enabled` | `false` | PodDisruptionBudgets (enable with 2+ replicas) |
| `database.host`, `database.port`, `database.name`, `database.user` | `""`, `5432`, `baluarte`, `baluarte` | External PostgreSQL; `host` is required unless `devDatabase.enabled` |
| `database.existingSecret`, `database.passwordKey` | `""`, `password` | Secret holding the database password |
| `database.sslMode` | `require` | libpq `sslmode`; use `verify-full` with a trusted CA where possible |
| `database.app.user`, `database.app.existingSecret`, `database.app.passwordKey` | `baluarte_app`, `""`, `password` | Role the API and worker connect as. The migration Job creates or updates it with data access only (no schema changes, no altering audit events), so the migration user needs `CREATEROLE`. `existingSecret` holds its password and is required with an external database; the dev database generates one. `user: ""` connects as the owner (not recommended) |
| `logging.level`, `logging.format` | `INFO`, `json` | Log level and format for the API, worker and migration Job; secrets are redacted |
| `migrations.waitTimeoutSeconds` | `120` | How long the migration Job waits for PostgreSQL |
| `devDatabase.enabled` | `false` | Single-pod PostgreSQL for evaluation and CI |
| `secretKey.existingSecret`, `secretKey.key` | `""`, `secret-key` | Key that seals secrets entered in the web UI (32 random bytes, base64). Empty generates `<fullname>-secret-key` on install, kept across upgrades and on uninstall |
| `auth.oidc.issuer`, `auth.oidc.clientId` | `""` | OIDC provider and client. Empty issuer leaves the identity provider to Settings; local accounts work either way |
| `auth.publicUrl` | `https://<ingress.host>` | Browser-facing https origin; register `<publicUrl>/api/v1/auth/callback` with the provider and `<publicUrl>/api/v1/auth/github/callback` with GitHub |
| `auth.oidc.existingSecret`, `auth.oidc.clientSecretKey` | `""`, `client-secret` | Secret holding the client secret; empty for a PKCE-only public client |
| `auth.oidc.adminGroups`, `analystGroups`, `auditorGroups`, `managerGroups`, `financeGroups` | `[]` | Provider groups granted each role; at least one is required |
| `auth.oidc.rolesClaim`, `auth.oidc.scopes` | `groups`, `openid profile email` | Groups claim and requested scopes |
| `auth.github.organization`, `auth.github.clientId` | `""` | GitHub sign-in: the organization whose members may sign in, and its OAuth App's client ID. Empty organization leaves GitHub sign-in to Settings |
| `auth.github.existingSecret`, `auth.github.clientSecretKey` | `""`, `client-secret` | Secret holding the OAuth App's client secret; required with an organization |
| `auth.github.adminTeams`, `analystTeams`, `auditorTeams`, `managerTeams`, `financeTeams` | `[]` | Team slugs granted each role in the default workspace; at least one is required |
| `backup.enabled`, `backup.recipient`, `backup.schedule`, `backup.keep` | `false`, `""`, `17 2 * * *`, `14` | Encrypted `pg_dump` CronJob ([OPERATIONS.md](../../../docs/OPERATIONS.md#scheduled-backups)). `recipient` is an age public key and is required when enabled |
| `backup.user`, `backup.existingSecret`, `backup.passwordKey` | `baluarte_backup`, `""`, `password` | Read-only role the migration Job creates for backups; `existingSecret` holds its password and is required with an external database |
| `backup.existingClaim` | `""` | PersistentVolumeClaim you create for the backup files; required when enabled, and not removed on uninstall |
| `auth.session.idleMinutes`, `auth.session.lifetimeMinutes` | empty | Session idle and absolute expiry in minutes. Empty leaves them to the operating profile chosen in the web UI (defaults 60 and 480); a value here overrides the profile and is reported on the Compliance page if it misses the profile's limit |
| `gitlab.url` | `""` | https URL of the GitLab instance; empty lets an administrator connect GitLab in the web UI |
| `gitlab.existingSecret`, `gitlab.tokenKey` | `""`, `token` | Secret and key holding a `read_api` token; required with `gitlab.url`. Mounted into the API and worker |
| `gitlab.timeoutSeconds` | `15` | Per-request timeout |
| `gitlab.syncIntervalMinutes` | `360` | Scheduled collection interval (15 to 10080), or `0` for on request only; data older than twice this is stale |
| `gitlab.labelWrites` | `false` | Allow approved label plans to be applied to GitLab; the write token is entered in the web UI (docs/LABELS.md) |
| `gitlab.issueWrites` | `false` | Allow approved issue plans (the "missing time" label and estimates on closed issues) to be applied with the same write token (docs/TIME_TRACKING.md) |
| `gitlab.remediationWrites` | `false` | Allow approved remediation plans to be applied to GitLab with their own write token, entered in the web UI (docs/REMEDIATION.md) |
| `backup.restoreTest.enabled` | `false` | A monthly restore test CronJob; needs `backup.restoreTest.existingSecret`, a Secret with the age private key (docs/OPERATIONS.md#restore-tests) |
| `backup.offsite.endpoint` | `""` | S3-compatible endpoint the encrypted backups are also copied to; with `backup.offsite.bucket` and `backup.offsite.existingSecret` (docs/OPERATIONS.md#off-site-copies) |
| `github.writes` | `false` | Allow approved fixes for findings to be applied to GitHub through the connection's App, once its Administration permission is Read and write (docs/GITHUB_FIXES.md) |
| `github.templateWrites` | `false` | Allow approved change sets to be applied to GitHub through the same App (docs/GITHUB_CHANGE_SETS.md) |
| `github.labelWrites` | `false` | Allow approved label plans to be applied to GitHub through the same App, which needs Issues Read and write (docs/GITHUB_CHANGE_SETS.md) |
| `github.issueWrites` | `false` | Allow change requests to be opened as GitHub issues through the same App, which needs Issues Read and write (docs/CHANGES_TO_REQUEST.md) |
| `gitlab.templateWrites` | `false` | Allow approved template change sets to be applied to GitLab with their own write token, entered in the web UI (docs/CONFIGURATION_TEMPLATES.md) |
| `timeTracking.perPerson` | `true` | Show time per person to managers and administrators; `false` shows only totals (docs/TIME_TRACKING.md) |
| `networkPolicy.enabled` | `true` | NetworkPolicies so that only the web pod accepts connections from outside the release (needs a CNI that enforces them) |
| `networkPolicy.webFrom` | `[]` | NetworkPolicy `from` peers allowed to reach the web pod; empty allows any source |
| `ingress.enabled`, `ingress.className`, `ingress.host`, `ingress.tls` | disabled | Ingress to the web Service |
| `imagePullSecrets` | `[]` | Registry credentials |

## Security defaults

Pods run as non-root numeric UIDs with the `RuntimeDefault` seccomp profile, a read-only root filesystem, no privilege escalation, all capabilities dropped and only `/tmp` writable. Service account tokens are not mounted, and the chart creates no RBAC because Baluarte does not call the Kubernetes API.

## Smoke test

`deploy/helm/smoke-test.sh` lints the chart with each `ci/*-values.yaml`, builds the images, installs into a throwaway kind cluster with the dev database, checks the migration Job, runs `helm test` and security checks, upgrades (re-running migrations and keeping the generated password), uninstalls and deletes the cluster. Requires Docker, kind, Helm and kubectl.

For production settings beyond the chart's defaults, see [docs/HARDENING.md](../../../docs/HARDENING.md).
