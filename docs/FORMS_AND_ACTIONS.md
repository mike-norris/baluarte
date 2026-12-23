# Forms and actions

Roadmap M21. Decided in [ADR-0024](architecture/ADR-0024-forms-and-actions.md).

A person who has never read the help should see what is asked of them, choose from what exists, and see the result before they commit. Today they often cannot:
- **They type what Baluarte already knows.** About 40 fields take group and project paths, numeric project IDs, control codes, usernames, labels, tags or template versions as free text, often separated by commas. The frontend has no picker component.
- **They read instead of seeing.** The pages carry about 80 hint paragraphs, most describing a syntax that a control or a preview would make unnecessary. Several pages show many forms at once.
- **Decisions wait unseen.** Timesheets, reviews, change sets, exceptions, evidence, assessments, classifications and period closes each keep their own list. The navigation shows no counts, and the dashboard shows posture, not decisions.

## Steps

| Step | Delivers | Status |
|---|---|---|
| M21.1 | Waiting for you: one queue of every decision waiting on the signed-in person, with counts in the navigation and the browser title, a first card on the dashboard and a banner for overdue items | Done |
| M21.2 | Pickers (M21.2a: groups and projects; M21.2b: controls, currencies, tags, templates, baselines, labels, assignees, audit actors, sign-in values): a searchable picker (one or several values), a tag picker and pattern chips, with search on people, controls, labels, templates and baselines; every field that names a group, project, person, control, label, tag, template, baseline or currency uses them | Done |
| M21.3 | Work item search: find an issue, epic or merge request by its words, replacing reference syntax (`group/project#12`, `group&5`, `!3`) in classifications, portfolio links and time entries | Done |
| M21.4 | Revealing forms: one primary action per page, forms in a side panel, steps for change sets, questions shown only when an earlier answer needs them, advanced options folded, submit buttons that name the outcome, and empty states with one action (M21.4a: Rates, Calendars and People; M21.4b: change sets in steps) | Done |
| M21.5 | Words and acceptance: one-line page subtitles, plain labels for status codes, hint paragraphs removed where a picker, preview or check now does the job, and timed persona walks in the sandbox before and after | Done |

## Waiting for you (M21.1)

- **One list across every area**, computed from the states the areas already hold. Nothing new is stored. Each row says what waits, for whom, since when and until when, and offers the one action that settles it.
- **What counts:**

| Waits for | Item | Action |
|---|---|---|
| Approver or backup | Submitted timesheet | Approve or reject |
| Engineer | Own rejected timesheet; own missing or short week | Fix and resubmit |
| Reviewer | Baseline, mapping or taxonomy change | Approve or request changes |
| Approver | Change set or label plan | Approve |
| Approver | Exception request | Approve or deny |
| Reviewer | Evidence item; control assessment | Accept or return |
| Finance | Proposed classification; month ready to close | Approve; close |
| Owner | Own finding due within 7 days or overdue | Fix, request an exception, or reassign |

- **Only what the person may decide.** Rows follow the same permission and separation-of-duties checks as the action itself: a proposer never sees their own change as waiting for them.
- **Counts follow the person:** a badge on the navigation entry and on each area, and the count in the browser title. Overdue items sort first, show in red, and raise a message in the attention strip until there are none ([UX_REVIEW.md](UX_REVIEW.md)).
- **Acting in place:** a row expands where it is and the action runs there; the person does not leave the list.
- **API:** `GET /api/v1/waiting` (the list) and `GET /api/v1/waiting/counts` (for badges), scoped to the caller's workspace.

### As built (M21.1)

- **Where:** the review queue's page (`/reviews`) became Waiting for you, with *Waiting for you* and *Proposed by you* tabs. The menu entry, the `g` `r` shortcut and the help say Waiting for you.
- **Decisions:** the review queue (`GET /api/v1/reviews`) gained six kinds: template change sets, template exceptions, evidence items, control assessments, cost classifications and timesheets. Its rules hold for them: an item is listed for whoever may read its page, and `can_decide` applies the decide permission, the rule against deciding one's own proposal, and, for a sensitive change set, the rule that its two approvals come from two people. Classifications are listed only in the default workspace, like their page. The "waiting for review" notification still counts only the original ten kinds.
- **Tasks:** a timesheet rejected or not submitted in the last 35 days (overdue once the reminder's grace days have passed), the month after the last close once it has ended (finance), open findings the person owns that are due within 7 days or overdue, and own controls they are accountable for with a review due or missed: one task each, due by the end of its oldest open period ([CONTROL_REVIEWS.md](CONTROL_REVIEWS.md#reminders), M28.3), and each item on the person's "Fix in GitLab" list not being checked, with no deadline (`gitlab_fix`, with a `key`; [TIME_CAPTURE.md](TIME_CAPTURE.md#fix-in-gitlab-m294), M29.4).
- **API:** `GET /api/v1/waiting` returns the decisions the caller may make, their tasks, and the counts; `GET /api/v1/waiting/counts` returns the counts alone. Both are computed on each request; nothing is stored.
- **Counts:** read on every navigation and every minute. A blue badge beside the menu entry (red while anything is overdue), the count in front of the browser title (after the sandbox's mark), a first card on the dashboard, and a message in the attention strip on every other page while anything is overdue.
- **Acting:** each row has one button named for the action, which opens the item where it is decided. Deciding in place, on the row itself, comes with the side panels of M21.4.

## Pickers (M21.2)

- **Picker:** type to search, choose by name, several values shown as chips. It accepts only values that exist; a name the person created elsewhere (a tag value, a label in a taxonomy draft) is offered as "Add …" only where creating one is allowed.
- **Tag picker:** a key, then a value, each with suggestions.
- **Pattern chips:** for fields that really take patterns (release environments, taxonomy group patterns), each chip shows how many things it matches now.
- **Search:** group and project search already exist on the inventory API. People, controls, labels, templates and baselines get a `q` filter. Every search is scoped to the caller's workspace and permissions.
- **Fields converted:** listed in the review that preceded this plan. They include evidence scope (numeric project IDs today), control codes in evidence, assessments and packages, change set targeting, settings and template versions, assignees, audit log actors, labels, tags, currencies and the sign-in `amr` and `acr` values.
- **The API does not change.** Pickers send the values the fields sent before, so scripts and saved links keep working.

### As built (M21.2a)

- **The picker** (`frontend/src/ui/Picker.tsx`): a combobox in the WAI-ARIA pattern. Typing searches after a short pause, options show a name and a second line (a state, archived), arrows and Enter choose, Escape closes, and Backspace in an empty field removes the last chip. One value or several; a chosen value is not offered again. It writes the chosen values into a hidden field in the format the text box used, so the forms and the API are unchanged.
- **Group and project fields** (`frontend/src/inventory/fields.tsx`) search the monitored inventory through `GET /api/v1/gitlab/groups` and `/projects` (`search`, 20 at a time). Project fields that send GitLab IDs show paths; IDs carried in from a link are looked up and shown by path, or as "Project 105" when the lookup fails.
- **Fields converted:**
  - evidence exports: the group, and the projects (numeric IDs before);
  - the auditor report and audit package: groups (comma-separated before);
  - label plans: top-level groups, and issue plans: groups;
  - change sets: groups and projects;
  - new remediation plans: the project filter;
  - the time report: the group filter;
  - the project filter on findings, exceptions and code changes (numeric ID before).
- **Left for M21.2b:**
  - workspace groups, which can belong to any connection while the inventory search reads the primary one;
  - finding IDs on new remediation plans;
  - every field naming a person, control, label, tag, template, baseline or currency.
- The target picker, the inheritance tree and the template assignment search already list matches to choose from, and stay as they are.

### As built (M21.2b)

- **Controls:** `GET /api/v1/framework-controls` searches the current version of a framework by control ID or title. The control field waits for a framework and empties when the framework changes. Used by evidence exports, audit packages, evidence items (choosing a control adds it) and assessments.
- **Currencies:** the browser's ISO 4217 list, found by code or name ("euro" offers EUR). Used three times on Rates; the picker's `required` blocks the form while nothing is chosen.
- **Lists loaded once** (`ui/listSearch.ts`, half a minute): tags (`key=value`) and tag keys, templates, template versions (`name@version`), baselines and the taxonomy's labels. Used by change sets (tags, template in force, baseline, template version, tag keys for topics), the inventory and Tags page tag filter, and the label drift filter.
- **Names in use:** `GET /api/v1/register/labels`, `GET /api/v1/register/assignees` and `GET /api/v1/time/labels` list the distinct labels and assignees Baluarte has read on issues, in the workspace or on the connection. `GET /api/v1/audit-events/actors` lists actors, found by identifier or by user name or email.
- **"Add …"** is offered only where a value may name something not listed: register rule labels, the time report's and label drift's label filter, and the sign-in amr and acr values (amr from RFC 8176, acr from the presets). Everywhere else only listed values can be chosen.
- **`PickerField`** is a picker that behaves as a plain form field, including clearing when its form is reset.
- **Left as they are:**
  - finding IDs on new remediation plans, which arrive from links on Findings;
  - workspace groups, which can belong to any connection while inventory search reads the current one.
- **People** were already chosen from lists (rates, capacity, finding owners), so they needed no picker.

## Work item search (M21.3)

- `GET /api/v1/work-items?q=` searches collected issues, epics and merge requests (or their GitHub equivalents) by title and reference, within the caller's workspace.
- A picker shows each result's title, project, kind and state. Typing a reference still works for those who know it.

### As built (M21.3)

- **`GET /api/v1/work-items?q=&kind=&limit=`** (`inventory:read`) searches only what Baluarte has read, never the provider. Projects come from the inventory, by path or name. Issues come from logged time, the register and closed issues, by title or reference, with their state. Epics come from issues' parents and top-level ancestors, by title, as `group&5`. Merge requests come from code changes, by reference only, because their titles are not stored. An exact reference comes first, then references and titles that start with what was typed. Every source is filtered to the workspace. Each result has a `type`: `Epic` for an epic and, for an issue whose context was read with logged time, GitLab's work item type (Issue, Task, Story, Incident and so on), else null (M29.3). Time entries search issues, epics and merge requests only, since time is not booked to a project alone.
- **`WorkItemField`** shows each result's title, then kind, reference and state, and sends the reference. A reference typed in full can be used as typed ("Add …"), for work not read yet. The server resolves it as before.
- **Used by:**
  - classification targets and "What applies" (projects, epics, issues);
  - portfolio links (all four kinds);
  - time records and timers (all four kinds).
- **Not found by search:** an issue nobody logged time on that is not in the register and not closed, and an epic no issue with time belongs to. They are still named by typing the reference. GitHub repositories, issues and pull requests are found the same way, because they live in the same inventory and evidence tables.

## Revealing forms (M21.4)

- One primary action per page, in the same place on every page. Other actions are secondary or sit in a row's menu.
- Forms open in a side panel or dialog rather than stacking on the page.
- A change set becomes four steps: what to change, where, review the projects it touches, and submit for approval.
- A question that depends on an earlier answer appears only once that answer needs it. Advanced options sit under "More options", with a count of those set.
- Submit buttons name the outcome ("Submit for approval", "Close September") and stay disabled with the reason shown until the form is complete.
- An empty list says what goes there and offers the action that adds the first one.

### As built (M21.4a)

- **Shared parts** (`frontend/src/ui`):
  - `SubmitButton`: named for its outcome, and disabled with the first missing answer shown beside it as its description;
  - `MoreOptions`: closed by default, with "(n set)" on the toggle;
  - `CardHeading`: a card's title with its filter and one action on the right;
  - `Offcanvas`, now with a `wide` size for panels holding several short forms.
- **In side panels:** fields take one line each. A panel that stays open after a change (Manage a person) shows the change's message at its top, kept in view while it scrolls; the page's own status line is behind the panel.
- **Rates:**
  - primary action: "Add a rate";
  - secondary buttons: change the currency, change the fiscal year, add an exchange rate;
  - currency, loaded factor and note are folded under More options.
- **Calendars:**
  - primary action: "Add a schedule";
  - secondary buttons: change the period, add a calendar, add a leave type, add a category;
  - holidays are still added under a calendar's Manage.
- **People:**
  - primary action: "Add a person";
  - Manage opens a wide panel with everything about the person, which stays open while the list reloads;
  - adding a department or cost center has its own panel.
- **Empty lists** (exchange rates, schedules, holiday calendars, people) say what goes there and offer to add the first.

### As built (M21.4b)

- **Starting:** "New change set" is the change sets view's one primary action. It opens a wide side panel, and an empty list offers "Start the first change set". Plain `Steps` and `StepSummary` parts (`frontend/src/ui/Steps.tsx`) show where the person is and what earlier steps decided. An earlier step can be gone back to by its name.
- **The four steps**, each its own form, so Enter moves to the next step and never submits early:
  1. **What to change:** a template version, settings, each project's own templates (fix drift), or tags to topics. Its button reads "Continue to where" and says what is missing.
  2. **Where:** groups, projects and tags. Template in force, baseline, drift and findings are folded under More options. "Preview the projects" reads the selection.
  3. **Review the projects:** the projects the set will touch, and how many. Saving the criteria for later is folded here. A selection matching no project cannot go on.
  4. **Submit:** title and rationale, with the approval window folded. The button reads "Submit for approval".
- **When it is submitted,** the panel closes and the page names the set and how many changes it holds.
- **Replaced in M26 (UX.5, [UX_REVIEW.md](UX_REVIEW.md)):** the four steps became one page with What to change, Where and Why. The projects the set touches are previewed by themselves a moment after the criteria change ("3 projects · Template version service@1"), so the review still comes before submitting, without the Continue and Preview clicks. One "Submit for approval" button says what is still missing, and Enter never submits while anything is.

## Words and acceptance (M21.5)

- Each page's subtitle is one line, with a link to its help topic.
- Status codes get plain labels (for example `drift`, `unknown` and `aligned` become "Differs", "Not checked yet" and "Matches").
- A hint paragraph stays only when it states a consequence the person cannot see.

Acceptance: in the sandbox, each persona finds every decision waiting for them from one page, without the help. No field asks for an ID, a path, a code or a comma-separated list that Baluarte could offer instead. The common tasks (Dana submits a week, Morgan approves it, Fran closes a month, a change set is proposed for a group) take fewer steps than before, timed before M21.1 and after M21.5.

### As built (M21.5)

- **Subtitles:** each page's subtitle is one line, at most 89 characters, ending with "More in help", which links to the page's help topic (`PageHeader`).
- **Status codes as words:** drift reads Matches, Differs, Cannot tell, Exception approved or Not on this provider. Lifecycle codes read as words through `ui/stateLabel.ts` ("Waiting for approval", "Rolling back").
- **Hints:** a hint stays only when it states a consequence the person cannot see. Sentences that described what is on screen were removed.
- **Pickers instead of typed values:** a baseline rule's groups, a taxonomy's groups (patterns with `*` can still be typed), a project's capitalization phase, and a remediation plan's findings (no comma-separated IDs).
- **Time entries** need a unit: 45m, 1.5h, 1h 30m, 1d (8h) or 1w (5d), or a clock time such as 1:30. A bare number is refused with the reason, and one entry holds at most 24h.

### Acceptance walks (M21.5)

Walked in two sandboxes seeded the same way, one built from v0.2.0 (before M21.1) and one from this step. The counts are clicks and entries from each persona's landing page.

| Task | v0.2.0 | After M21.5 |
|---|---|---|
| Morgan approves a timesheet | 3: Timesheets in the sidebar, Review, Approve. Nothing on the landing page says a timesheet is waiting. | 2: the timesheet's button on the dashboard opens it for review, then Approve. |
| Fran closes a month | 2: Closing in the sidebar, Close month, for someone who already knows where Closing is. | 2: "Close the month" on the dashboard, then "Close November 2026". |
| A change set is proposed for a group | About 6: title, reason, the group's path and the exact `template@version` typed into one long form, then Build. | About 12: four steps with pickers, Continue and Preview buttons, title, reason, Submit. |
| Dana submits a week | Not walked: a week can be submitted only after it ends, and the sandbox's current week was still open. | Not walked. |

**The change set trade-off:** the four steps take more clicks than the old single form. This is deliberate. Nothing has to be remembered or typed from another page: no group path, no template name or version. The projects a set will touch are always reviewed before it is submitted, and each step says what it still needs.

**Changes the walks prompted:**
- A timesheet waiting for a decision now opens straight to its review (`/timesheets?open=<id>`).
- The dashboard lists up to three waiting things, each with its own button.
- The close button and its message name the month.
- A time entry must carry its unit (45m, 1.5h, 1h 30m, 1d), because a bare "8" was recorded as 8 minutes.
