# ADR-0032: Classification from work item labels

- Status: Accepted
- Date: 2026-12-23

## Context

M17 lets finance classify time as capital (CapEx) or operating (OpEx) expense
([LABOR_COST.md](../LABOR_COST.md)). Finance proposes a classification for a project, epic, issue
or work category; another finance user approves it; the most specific approved one applies.
Time with no approved classification is pending and never counted as CapEx.

Organizations that track time in GitLab already record the treatment there, as labels on their
epics, issues, tasks and stories. Engineering applies the labels while it plans the work.
Asking finance to classify the same items again in Baluarte, one by one, duplicates that work and
falls behind it.

Three more things follow from how those organizations work:

- Treatment belongs to the work item, not the project. In the user's words: "most projects start
  as CapEx and eventually turn into OpEx after go-live releases". One project holds both kinds
  of work at once.
- Labels are not applied evenly. Some epics have none; some issues have none; sometimes an issue's
  label disagrees with its epic's.
- Baluarte cannot log time in GitLab for a developer. It has no right to act as them, and the
  deployment's token must not write time on their behalf. When their GitLab time is missing or
  wrong, only they can fix it.

Each organization names its labels differently. Baluarte must not dictate the names.

## Decision

Settled with the user on 2026-12-22.

- **Finance maps labels to a treatment.** A label map says which labels mean CapEx, which mean
  OpEx, and which mean a mixed share with its CapEx percent. Finance writes it in Baluarte; the
  names are whatever the organization uses. The map is versioned, cites the capitalization
  policy version it follows, and takes effect when a second finance user approves it (the same
  separation of duties as classifications today, and `development_review` in development mode).
  Finance approves the map, not each labelled item.
- **Labels apply at the work item.** An epic, issue, task or story is classified by its labels.
  A story, issue or task with no mapped label takes its epic's treatment. Its own mapped label,
  when present, overrides the epic's.
- **Every epic needs a classification.** An epic with no mapped label is flagged for finance, and
  so are its unlabelled items. An unlabelled item with no epic is flagged too. Flagged time is
  never defaulted to OpEx.
- **Timesheets book work items, not projects.** A new native entry in a category that needs a
  work item names an epic, story, issue or task. A project is no longer accepted for new
  entries; existing entries stay as they are. Meetings, support, training and leave need no
  item, as today.
- **A "Fix in GitLab" list, not writes.** For people whose source of record for issue time is
  GitLab, Baluarte lists what they need to change there: time missing on items they worked on,
  corrections their approver made (each as a task), and time on items with no mapped label. The
  person makes the change in GitLab and clicks *Done in GitLab*. Baluarte collects that project
  again at once and shows the item as *Checking* until the collection confirms the change; if it
  does not, the item reopens. Only confirmed data feeds timesheets, classification and cost.
  Items also appear in the person's Inbox, and their approver sees what is still open.
- **No contractor detection by email domain.** A second allowed commit email domain does not mean
  a contractor, and no logic is keyed on it. Whether a person is a contractor stays on their rate
  (M17).

Choices made while planning, which the user can overturn:

- **Most specific wins, and finance can still decide one item.** For an hour of time, the first
  of these that applies is used: a work category that is always OpEx; an approved classification
  finance made for the issue; the issue's mapped label; an approved classification for its
  epic; the epic's mapped label; the project's classification and phase (the M17 fallback, for
  work with no label anywhere). Anything else is pending, as today.
- **Conflicting labels are a conflict.** An item whose labels map to different treatments (CapEx
  and OpEx, or two different mixed shares) is not classified by them. It is flagged for finance,
  and its epic's treatment does not stand in for it.
- **Label matching is exact, ignoring case.** Scoped labels are matched by their full name.
  Labels the map does not mention are ignored.
- **Labels are read while the month is open.** Classification uses the labels as last collected.
  A closed month never changes: a label changed afterwards, or a new map version, posts as an
  adjustment in the next open month, as classification changes do today.
- **Merge requests count as work items.** Time logged on a merge request is classified by its
  labels, falling back to the issue it closes when it has none, then to its project.
- **The epic's labels come from GitLab.** Collection already reads each issue's top-level
  ancestor; it also reads that ancestor's labels. Epics in groups Baluarte cannot read stay
  unknown, and their items are flagged as having no epic classification.

## Consequences

- New tables hold label map versions and their entries, and the labels last read for epics.
  Migrations add tables and columns only; classification rows keep their meaning.
- The resolver gains two sources, `label` and `epic_label`. Costs, reconciliation, the finance
  export and the month close record which source and which map version applied, so a closed
  month can be explained later.
- Finance gets a coverage view: how much open-month time each source classifies, the flagged
  epics and items, conflicts, and the hours each represents. Coverage of a draft map can be
  previewed before it is approved.
- The time entry form and the timer offer epics, stories, issues and tasks, not projects, for
  categories that need a work item.
- People whose source of record is GitLab get a list of changes to make there. Collection runs
  for a single project on request, and its result closes or reopens each item.
- The sandbox gains a label map, labelled and unlabelled epics, a conflict, and fix-in-GitLab
  items for its developers.

## Alternatives

- **Classify by project and phase only.** Rejected by the user: a project holds CapEx and OpEx
  work at the same time, and phases change over its life.
- **Ship fixed label names.** Rejected by the user: each organization names its labels; Baluarte
  maps whatever they use.
- **Default unlabelled work to OpEx.** Rejected by the user: unlabelled work is flagged so finance
  decides it, rather than understating capital cost.
- **Write corrected time into GitLab.** Rejected: Baluarte would have to act as the developer.
  The developer makes the change and Baluarte confirms it.
