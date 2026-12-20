# ADR-0030: The compliance officer's platform

- Status: Accepted
- Date: 2026-12-18

## Context

Baluarte is built for a Risk and Compliance Officer or Manager. That person is its administrator.
They set the organization's controls, decide the software development policies, enforce them by
asking GitLab and GitHub administrators and code owners for changes, and gather the evidence an
auditor asks for. They are usually not technical.

Working through 125 open findings on a live GitLab instance showed the gap. Turning them into
requests for administrators needed someone who could read rule IDs, evaluation reasons and
Baluarte's code:

- Findings are listed one per project and rule, but people act on causes. One instance setting
  explained 20 findings; one missing approval policy explained another 20.
- Nothing says who makes a change or where. An instance setting, a security policy project, a
  project's approval rules and a group's members are changed by different people in different
  places.
- Fix plans cover only what Baluarte can write. Everything else, such as security policies,
  instance settings and membership, ends at "No remediation action exists for …".
- Rules about past activity (changes reviewed, deployments reviewed, pipelines passed) cannot be
  fixed by a setting. They clear only when the failing changes leave the 90-day window, and
  nothing says so or when.
- Findings on projects that no longer exist stay open as "cannot tell".
- The control catalogue is fixed to SOC 2, ISO 27001 and NIST 800-53 ([CONTROL_MAPPING.md](../CONTROL_MAPPING.md)).
  An organization cannot use its own control IDs and names.
- Baselines are edited as rule types and YAML.
- Evidence an API cannot show, such as a provider settings page, must be screenshotted outside
  Baluarte and uploaded by hand. GitLab and GitHub refuse to be shown in an iframe.

## Decision

- **The compliance officer is the administrator.** The administrator's Home, navigation and
  words are built for them. Rule IDs, rule types and YAML stay available but are never the first
  thing shown. Connections, tokens and deployment settings stay in Admin.
- **The organization's own controls.** An organization keeps its own control catalogue: control
  ID, name, description, owner and how often it is checked. Each control maps to framework
  controls (any of the shipped frameworks, in any version) and to baseline rules. Posture,
  assessments, evidence gaps, reports and exports can be read by the organization's control IDs.
  Controls and mappings are versioned like the rest of the evidence: a change adds a version and
  never rewrites one, and records keep the version they were made under. Controls can be
  imported from a spreadsheet.
- **Policies in plain language.** Baselines are created and edited through a form that says
  each rule as a sentence ("Every merge request needs 1 approval from someone other than its
  author"). The form writes the same baseline YAML, which stays as an advanced view. New kinds of
  rule still need an evaluator in code.
- **Changes to request.** Each rule type gets a remedy: for a failing result, the one change that
  clears it, who makes it (instance administrator, group or organization owner, project
  maintainer, maintainer of a security policy project), where (a deep link), and its kind:
  - **a setting**, which clears when the next collection shows it changed;
  - **past activity**, which clears when the failing changes leave the window, with the date
    that happens, and which can be covered by an exception until then;
  - **not a problem**, such as a project that no longer exists.

  Findings with the same change are grouped into one request. A request can be copied as text,
  exported, or opened as a GitLab issue for the person who makes the change (through the existing
  issue write switch). Baluarte tracks each request as not requested, requested or done, and marks
  it done when the findings it covers pass. Where Baluarte can make the change itself, the request
  offers a fix plan instead.
- **Evidence capture.** Two ways, both stored as evidence items with review and freshness:
  - **Evidence snapshots:** a printable page, also saved as PDF, showing settings exactly as the
    provider's API reported them, with when and where they were read and their digests. This is
    the preferred evidence for anything Baluarte collects.
  - **Page capture:** on an evidence item, the officer picks a browser tab they already have open
    (the browser's own screen sharing), and Baluarte stores one frame with who captured it, when,
    the page address they confirm and the image's SHA-256. This is for what the API cannot show.

  Baluarte never signs in to GitLab or GitHub web pages itself, and there is no browser extension.

Settled 2026-12-18:

- **One administrator.** The administrator manages connections and tokens as well as controls,
  baselines and exceptions; a separate IT role is not part of this decision.
- **Own mapping adds to the shipped one.** An organization's mapping builds on Baluarte's; a
  shipped mapping it disagrees with can be hidden, with a recorded reason.
- **Second approval for what counts as met.** Mapping changes that alter whether a control is met
  need a second person's approval; names and descriptions do not.
- **GitLab issues first, then GitHub issues.** Requests open GitLab issues first, and GitHub issues
  for GitHub findings in the same milestone when the GitHub App may write issues.
- **Removed projects close their findings.** After a project is missing from 3 discoveries, its
  open findings close with the reason "project removed", kept in history.
- **A page capture can stand alone.** It can support a control on its own, marked as a capture
  whose address a person confirmed.

## Consequences

- The administrator's Home, Posture, Findings and Evidence pages are reworded and regrouped; help
  topics and the sandbox walk-through change with them. A sandbox persona is added for the
  compliance officer, who holds the administrator role.
- New tables hold the organization's controls and their versions, the mapping from them to
  framework controls and rules, and change requests with their status. Migrations add tables only;
  existing evidence is not re-keyed.
- The control mapping shipped with Baluarte becomes the default that an organization's own
  mapping builds on; exports state which mapping a result was reported under.
- Every rule type needs a remedy definition and tests that group real evaluation reasons
  correctly. Remedies for past activity need the window and the date each failing change ages out.
- Opening GitLab issues reuses the issue write path, its switch and its token; with the switch
  off, requests are copied or exported instead. GitHub issues use the connection's App with a
  token narrowed to Issues write on one repository, behind their own switch
  (`BALUARTE_GITHUB_ISSUE_WRITES`): the App writes issues only once its Issues permission is Read
  and write, the same permission label plans need, and never through a personal access token.
- Page capture needs the `display-capture` permission for Baluarte's own pages in the
  `Permissions-Policy` header. Captured images are uploads, so the evidence size limit (25 MB),
  retention and access rules apply. A page capture is weaker evidence than a snapshot: it shows one
  moment and its address is confirmed by a person, and the evidence item says so.
- The released API and export formats change only by addition.

## Revisit when

Organizations need captures with addresses Baluarte can prove (a browser extension), more than one
compliance team with separate controls in one workspace, or requests sent to ticketing systems
other than GitLab issues.
