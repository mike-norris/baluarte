# Change sets and label plans on GitHub

Roadmap M25. Decided in [ADR-0028](architecture/ADR-0028-github-change-sets.md).

[Change sets](CONFIGURATION_TEMPLATES.md#change-sets) put template settings in force on GitLab projects, and [label plans](LABELS.md#plans) apply the label taxonomy to GitLab groups. On a GitHub connection both are built and judged today, but every GitHub change is skipped as `unsupported` and label plans are refused. M25 applies them to GitHub repositories. The sets and plans keep their lifecycle, approvals, separation of duties, staged rollout, checks before and after each write, rollback and records. Only the requests sent differ.

## Steps

| Step | Delivers | Status |
|---|---|---|
| M25.1 | Write access and collection: `BALUARTE_GITHUB_TEMPLATE_WRITES`, a change set token purpose, repository topics and Baluarte's own ruleset collected as evidence, the connection page showing whether change sets are allowed, and each request below checked against the test organization | Built |
| M25.2 | Change sets built for GitHub: every setting GitHub supports becomes a change instead of an `unsupported` skip, with GitHub's skips, warnings and irreversible effects | Built |
| M25.3 | Change sets applied on GitHub: the worker writes, reads back, rolls back and verifies through collection, tested against the scripted GitHub | Done |
| M25.4 | Label plans on GitHub: plans per repository, `BALUARTE_GITHUB_LABEL_WRITES`, and the App's Issues permission raised to write when an administrator allows it | Done |
| M25.5 | Acceptance against the test organization; docs, help, Helm and Compose brought up to date | Done |

## Write access (M25.1)

- **The same App.** Change sets use the App Baluarte already uses, with repository `administration` write as for fixes ([GITHUB_FIXES.md](GITHUB_FIXES.md#write-access-m241)). A change set's token asks for `administration: write` and `metadata: read` for the one repository being changed. Collection tokens stay read only.
- **Its own switch.** `BALUARTE_GITHUB_TEMPLATE_WRITES=true` allows GitHub change sets for the whole deployment (Helm `github.templateWrites`), separately from `BALUARTE_GITHUB_WRITES` (fixes) and from the GitLab switches. It is off by default and always off in the sandbox. The connection's panel shows *Change sets: allowed* or what is missing.
- **Token connections** are never written to, as for fixes: their sets are refused with `github_app_required`.
- **New evidence.** Discovery stores each repository's `topics`, which GitHub already returns with the repository. Collection lists the rulesets of each repository (`GET /repos/:owner/:repo/rulesets`) with the branch rules it already reads, so a set can tell Baluarte's ruleset from the others and knows what it holds before changing it.
- **To verify** against the test organization before M25.2 relies on them, recorded as for M22: the permission each request below needs, the answers on GitHub Free for public and private repositories, and how `PUT .../rulesets/:id` and `DELETE` answer for a ruleset that someone else changed.

### As built (M25.1)

- `BALUARTE_GITHUB_TEMPLATE_WRITES` (`writer.template_writes_enabled`, Helm `github.templateWrites`, Compose in the API and worker environment), off by default and in the sandbox.
- A change set's token is the fix token (`AppAuth.for_repository`): `administration: write` and `metadata: read` for one repository. Label plans add their own purpose in M25.4.
- GitHub discovery stores each repository's `topics` in `gitlab_project.topics` and in the repository's evidence, as GitLab discovery does. No migration.
- The default-branch observation gains `rulesets`: each ruleset of the repository with its `id`, `name`, `source_type` and `enforcement`, or `null` when GitHub would not list them. With `ruleset_rules`, which carry their `ruleset_id`, this shows what Baluarte's ruleset holds and whether another rule covers the branch.
- `GET /api/v1/connections` returns `change_sets` beside `fixes` for GitHub connections, with the same fields and `writes_enabled` from the new switch. The Connections page shows a *Change sets* panel beside *Fixes for findings*.
- The test organization was recorded again with the ruleset listing (`tests/recordings/github/organization.json`). The writes below are checked against throwaway repositories in M25.3, before any test relies on their answers.

## Settings on GitHub (M25.2)

| Setting | Request | Notes |
|---|---|---|
| `visibility` | `PATCH /repos/:owner/:repo` with `visibility` | `internal` only on Enterprise Cloud. Making a repository private has effects that cannot be undone, as for fixes; making it public is disclosed the same way and is a **weakens protection** change, so the set is sensitive |
| `default_branch_protected` | `true`: create or update Baluarte's ruleset for the branch. `false`: remove that ruleset | Protection that comes from classic protection or another ruleset is `manual` |
| `merge_requests.min_approvals` | The `pull_request` rule's `required_approving_review_count` in Baluarte's ruleset | GitHub enforces the strictest of all rules that apply, so lowering it while another rule requires more is `manual` |
| `merge_requests.reset_approvals_on_push` | The `pull_request` rule's `dismiss_stale_reviews_on_push` | As above |
| `merge_requests.forbid_author_approval` | None | Always holds on GitHub, so always `unchanged` |
| `merge_requests.forbid_committer_approval`, `forbid_override` | None | Still `unsupported`: GitHub has no equivalent |
| `deployments.forbid_pipeline_triggerer_approval` | None | Still `unsupported` |
| `security_features` | `secret_scanning` and `secret_scanning_push_protection`: `PATCH /repos/:owner/:repo` with `security_and_analysis`. `dependabot_security_updates`: `PUT /repos/:owner/:repo/automated-security-fixes`. `code_scanning`: `manual`, since enabling it means choosing a setup and languages | A template lists the features that must be on; a set only turns listed features on and never turns others off. On private repositories, secret scanning and push protection need GitHub Advanced Security, which makes them `unsupported` there |
| Topics (`source: topics`) | `PUT /repos/:owner/:repo/topics` with the full list | GitHub topics allow only lowercase letters, digits and hyphens, at most 50 characters, so a tag is written `key-value` (`team-payments`). A tag that cannot be written that way is skipped as `unsupported` with the reason. Topics of the chosen keys that no longer match a tag are removed; every other topic is kept |
| `labels_consistent` | None | Label plans change labels (M25.4) |

- **Baluarte's ruleset.** Each default branch has at most one ruleset Baluarte owns, named `Baluarte: protect <branch>`, the same ruleset fixes create ([GITHUB_FIXES.md](GITHUB_FIXES.md#github-fixes-m242)). A change set may create it, change its rules and their parameters, or delete it on rollback or when a template says `default_branch_protected: false`. It never edits classic protection, another ruleset or an organization ruleset. A branch that classic protection or another active ruleset already covers makes the protection and approval changes for that repository `manual`, with the reason.
- **Skips** are GitLab's (`unsupported`, `unknown`, `excepted`, `conflicts_with_baseline`, `label_plans`) plus `manual` with a reason. Whether a plan offers a setting comes from evidence, so a private repository on GitHub Free gets `unsupported` for protection and approvals.
- **Warnings** are GitLab's: wider visibility and removed protection or approvals weaken protection, narrower visibility removes access, new protection, more approvals and push protection disrupt work.

### As built (M25.2)

- Building a GitHub set already listed changes for every setting with evidence; until M25.3 they cannot be applied. M25.2 adds what differs on GitHub, in `baluarte.templates.github`.
- **`manual`** is a new skip code, shown as *Left to people*. Protection, required approvals and resetting approvals on push are `manual` when the default branch's evidence shows classic protection or a rule from any ruleset other than `Baluarte: protect <branch>`, naming it. When the branch has rules but its rulesets could not be listed they are `unknown`. A setting already as wanted stays `unchanged` whatever covers the branch.
- **Code scanning** in `security_features` is `manual`; the other listed features still change, so the change's `after` leaves code scanning out.
- **Topics** are `key-value`. A tag whose key or value holds `.` or `_`, or whose topic would pass 50 characters, makes the repository's topics `unsupported`, naming the tags. Topics beginning `key-` for a chosen key are managed, so a key that is the start of another key's name (`team`, `team-lead`) manages both.
- The change sets page and help say *Tags to topics* instead of *Tags to GitLab topics*.

## Applying on GitHub (M25.3)

Applying an approved GitHub set is refused unless all of these hold, with every reason given:

- `BALUARTE_GITHUB_TEMPLATE_WRITES=true` (`github_template_writes_disabled`);
- the connection uses the App (`github_app_required`) and the last collection shows Administration write (`github_write_permission_missing`);
- the set's existing conditions: approved, unexpired, not stale, no other set of the connection running, irreversible changes acknowledged, and the person applying is not one of its approvers.

Each change is then applied as on GitLab ([Execution](CONFIGURATION_TEMPLATES.md#execution)):

- read again with a collection token first: `skipped` when it already has the wanted value, `out_of_date` when it shows neither the value the set was built from nor the wanted one, and for protection, `manual` when another rule now covers the branch;
- one write with a token for that repository alone, then read back: `applied` only when it shows the wanted value;
- on a rate limit (honouring `Retry-After` and GitHub's secondary limits), a server error or no answer, read again and write again only while the old value remains, at most three attempts;
- the plan-refused `403` asking to upgrade is `out_of_date` with nothing written, and the other changes still run.

**Rolling back** writes each recorded previous value back while GitHub still shows the value written, in reverse order: the previous visibility, the previous topics, the previous ruleset (or deleting it when the set created it), and a security feature turned off again. A private repository made public by a rollback has the effects already disclosed. After every run `github.collect` is queued, so drift and the evidence check follow from new evidence. Writes, outcomes and runs are audited with the change set events, with the provider in their details.

### As built (M25.3)

- `baluarte.templates.github_execute` reads, writes and undoes each setting on GitHub; `baluarte.templates.execute` runs GitLab and GitHub sets through the same loop, so staging, pausing, cancelling, resuming a stopped write and the separation of duties are unchanged. `GitHubTemplateWriter` sends only the requests below, each to one repository, with a token minted for that repository with Administration write; reads use the collection token.
- Checked against throwaway public repositories before relying on the answers:
  - **Visibility** is `PATCH /repos/{owner}/{repo}`. The new value reads back at once, but a second change within about ten seconds is refused with `422` *A previous visibility change is still in progress*; that answer is retried like a server error. Making a public repository private removes its stars and watchers and detaches its forks, so it is disclosed and acknowledged before applying, as removing a protection is on GitLab.
  - **Topics** are `PUT …/topics` with the whole list.
  - **Protection and approvals** create, change or delete Baluarte's own ruleset, `Baluarte: protect <branch>`, found by name. A change replaces only the ruleset's `rules` (name, target and bypass stay) and keeps rules it does not manage. Classic protection or another ruleset covering the branch when the change is applied makes it `manual`. Rules that GitHub Free refuses on the repository make the change `out_of_date`.
  - **Security features**: secret scanning and push protection through `security_and_analysis`; Dependabot security updates through `…/automated-security-fixes`, which GitHub refuses until Dependabot alerts are on, so alerts are turned on first when they are off. Rolling back turns off only what the set turned on, alerts included. GitHub can keep reporting the old security settings for a few seconds after accepting a change, so an accepted write that does not read back yet is read again after 2, 4 and 8 seconds, without writing again, before it counts as failed.
- On GitHub, visibility is applied after the other settings of a repository, since a private repository on GitHub Free takes no branch rules.
- Rebuilding a set to check it is not stale no longer depends on the order of its stored settings; before, a set with settings in a different order than the database returns them could read as stale at approval.
- `apply_started` and `rollback_started` audit events carry the provider. Each run queues `github.collect` for the connection.
- Tested against the scripted GitHub (`tests/test_github_change_set_apply.py`); the live run is M25.5.

## Label plans on GitHub (M25.4)

GitHub labels belong to each repository, so a GitHub label plan's owners are the repositories in the taxonomy's scope, each read and written on its own.

| Step | Request |
|---|---|
| `create` | `POST /repos/:owner/:repo/labels` with `name`, `color`, `description` |
| `rename` | `PATCH /repos/:owner/:repo/labels/:name` with `new_name`, `color`, `description` |
| `update` | `PATCH /repos/:owner/:repo/labels/:name` with `color`, `description` |

- **Nothing is deleted**, as on GitLab. Duplicates, labels outside the taxonomy and renames whose name already exists are `manual`.
- **Permission.** Labels need the App's repository `issues` permission at write. It stays read until an administrator raises it on GitHub and an owner accepts, shown on the connection page like Administration. A label token asks for `issues: write` and `metadata: read` for one repository. Change requests opened as GitHub issues use the same permission and token, behind their own switch ([CHANGES_TO_REQUEST.md](CHANGES_TO_REQUEST.md#github-issues)).
- **Its own switch.** `BALUARTE_GITHUB_LABEL_WRITES=true` (Helm `github.labelWrites`), separate from the GitLab `BALUARTE_LABEL_WRITES`. Refusals: `github_label_writes_disabled`, `github_app_required`, `github_issues_permission_missing`.
- **Applying** follows GitLab label plans: each label read first, one write, read back, and the plan stops at the first failure with the remaining steps `not_run`. A label collection is queued afterwards.
- At most 500 repositories per plan, as for groups and projects.

### As built (M25.4)

- Creating a plan on a GitHub connection reads the labels of each repository in scope with the collection token and records them (`baluarte.integrations.github.repositories.record_labels`); the `409 provider_not_supported` refusal is gone. Steps name the GitHub requests: `POST /repos/{owner}/{repo}/labels`, and `PATCH …/labels/{name}` with the label's current name.
- Applying reads and writes through the same step logic as GitLab (`Site` in `baluarte.labels.plans`). `GitHubLabelWriter` sends colours as six hex digits without `#` and always sends a description, so an empty one clears it. Each repository is written with a token narrowed to `issues: write` and `metadata: read` for that repository (`AppAuth.for_repository(…, writes="issues")`), refused before asking GitHub when the installation does not grant Issues write.
- Collection records a second write probe, `repos.issues_write`, beside `repos.administration_write`. The Connections page shows a third panel, *Label plans*, with the App's Issues permission, the switch and how to raise the permission.
- The plan's `provider` is returned, so a GitHub plan says *Apply in GitHub* and *GitHub answered*.
- After a run, `github.collect` is queued for the connection instead of the GitLab label collection.
- Tested against the scripted GitHub (`tests/test_github_label_plans.py`); the live run is M25.5.

## Acceptance (M25.5)

On the test organization, with the App's Administration and Issues permissions raised and accepted, and the two switches on the local stack only:

- A template assigned to throwaway public repositories drifts. One change set, approved by two people because it is sensitive and applied by a third, puts visibility, protection, approvals, a security feature and topics in force. One repository whose branch has another ruleset gets `manual` for protection, and the others are applied. The next collection shows them `verified`.
- Rolling the set back restores the previous values, deletes the ruleset it created and leaves the other ruleset untouched.
- Applying a set built from stale evidence is `out_of_date` without writing.
- A label plan creates a missing label, renames one and updates a colour in several repositories, and the next collection shows no label drift.
- Without either switch, without the permission, or for a token connection, nothing is sent to GitHub.
- `BALUARTE_TEMPLATE_WRITES`, `BALUARTE_LABEL_WRITES` and `BALUARTE_REMEDIATION_WRITES` stay off throughout, and nothing is written to GitLab.

### Results (M25.5)

Checked on the test organization with three throwaway public repositories, the Administration and Issues permissions raised and accepted, and the three GitHub switches on the local stack only:

- **Label plan.** A taxonomy scoped to the three repositories by name planned nine steps: create a missing label, rename one through an alias and recolour one in each repository. Applied with an Issues token per repository; GitHub showed each label as planned, and the collection queued afterwards found no drift.
- **Change set.** A set from one template version protected the default branch, required one approval, reset approvals on push and turned on secret scanning and Dependabot security updates. On the repository whose branch another ruleset covers, approvals were left to people and protection was already in force. Applied by someone other than its approver, every change read back as wanted and the next collection showed the new values.
- **Rollback** put every value back, deleted Baluarte's two rulesets and left the other ruleset untouched.
- **Tags to topics** wrote `team-payments` for the tag `team=payments` and removed it on rollback.
- **Stale evidence.** A topic changed on GitHub after approval made the change `out_of_date`, with nothing written.
- **Switches.** With `BALUARTE_GITHUB_LABEL_WRITES` off, the connection's *Label plans* panel showed *Not allowed*. The GitLab write switches stayed off, and every write in the audit log went to GitHub.

Found and fixed during acceptance:

- A workspace with a GitLab and a GitHub connection could not define a taxonomy for the second (taxonomy versions were unique per workspace; migration `0076`).
- A taxonomy naming single repositories found no drift on GitHub.
- GitHub reports a repository's old security settings for a few seconds after accepting a change, so turning features on read back as failed. An accepted write that does not read back yet is now read again after 2, 4 and 8 seconds.
- In development mode the change sets page hid *Approve* from the requester, although the API allows it there.

Not shown live: a **sensitive** GitHub set. Making a repository public, removing protection and lowering approvals all weaken protection, and the baseline in force on the test organization requires private repositories, protected default branches and approvals, so each of those changes is skipped as `conflicts_with_baseline` and no sensitive set can be built while it applies. Two approvers and a third person applying are covered by the scripted tests (`tests/test_github_change_set_apply.py`).

## Not in M25

- Classic branch protection, rulesets Baluarte did not create, and organization rulesets.
- Enabling code scanning.
- Deleting labels.
- GitHub Enterprise Server.
