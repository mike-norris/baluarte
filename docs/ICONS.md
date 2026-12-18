# Icons

How Baluarte uses icons. One family, one component, one meaning per icon, designed for phones
first and scaled up. Code lives in `frontend/src/ui/Icon.tsx`, `frontend/src/ui/icons.ts` and
`frontend/src/ui/customIcons.ts`.

## Rules

1. **Label icons.** An icon sits next to visible text. The only icons that stand alone are
   universal ones: search, close (×), home, help, menu, more (⋯), the theme switch, previous and
   next. A standalone icon is a button with an `aria-label`.
2. **Recognition, not decoration.** An icon goes where it speeds up scanning: navigation,
   statuses, and the common actions listed below. A button whose verb has no familiar picture
   gets no icon. Cancel never has one.
3. **Familiar pictures.** Use established metaphors (floppy disk for save, trash for delete). When
   none fits, leave the icon out or add it to the designer list below rather than invent one.
4. **One family.** Only [Tabler Icons](https://tabler.io/icons) (`@tabler/icons-react`), outline
   style, including the GitLab, GitHub and LinkedIn brand marks, plus Baluarte's own icons drawn
   to Tabler's grid (below). No other icon library and no text glyphs such as ↗ in place of an
   icon.
5. **Draw every icon with `<Icon>`.** ESLint refuses a Tabler icon rendered directly.

## Sizes

Phone first: sizes are chosen for a phone, and the same sizes hold on larger screens.

| Size | px | Use |
| --- | --- | --- |
| `xs` | 14 | Inside badges and chips, the new-tab arrow |
| `sm` | 16 | Beside body text (the default), menu items, small buttons (`btn-sm`) |
| `md` | 20 | Buttons, the sidebar, alerts, header icon buttons |
| `lg` | 24 | The phone bottom bar, summary cards |
| `xl` | 48 | Empty states |

Inside a `.btn`, pass `inButton` so the icon takes Tabler's button spacing: `md` in a normal
button and `sm` in a small one.

## Strokes

Every icon draws a **1.5 px line on screen**, whatever its size. Tabler draws on a 24-unit grid,
so `Icon` sets the stroke to `1.5 × 24 ÷ size`: 1.5 at 24 px, 1.8 at 20 px and 0.75 at 48 px.
Below 20 px the stroke stops at 2.25, so 14 and 16 px icons draw slightly heavier lines that stay
legible beside 14 px body text. The stroke is set inline, because Tabler's `.icon` class otherwise
forces 1.5 at every size.

## Touch targets

Phone first: every control can be tapped with a finger.

- **Touch screens** (`pointer: coarse`) give these a target of at least **44 × 44 px**:
  - buttons, navigation links, menu items, close buttons, dropdowns and text boxes
  - disclosure toggles such as "More filters"
  - checkbox and radio rows (the label is the target)
  - links that are the target of a table row or list item, heading links, footer links and
    links shown as badges

  Links inside running sentences keep their size, as WCAG allows. The phone bottom bar is 56 px
  tall, and its counts sit on the icon so every item keeps the same height.
- **Mouse:** close buttons are at least **24 × 24 px**. Tabler's icon buttons are already 40 px.
- A small control whose box must stay small, such as a picker's remove (×) or the data-status
  pill in the header, takes `.hit-target`. Its invisible tap area grows to 24 px, or 44 px on
  touch screens, without moving the layout. A small link that is not covered above takes `.tap`.
- On phones the area tabs scroll sideways. The open tab scrolls into view, and the section headings
  are hidden from the scrolling row.

**Checked on a phone viewport:** every page, as the administrator, the developer and finance, at
390 × 844 px with touch input and 3× pixels. No control is under 44 px, and no page scrolls
sideways.

## Screen readers

- `Icon` is `aria-hidden` by default, because the text beside it already says what it means.
- `label` makes a standalone icon announced (`role="img"`). For example, a home routine's ticks
  are announced as "Done" or "To do".
- An icon-only button keeps its name on the button (`aria-label="Close"`), not on the icon.
- A link that opens a new tab uses `ExternalLink` or `ProviderLink`. Both end with the new-tab
  arrow and the hidden text "(opens in a new tab)".

## Colour and contrast

- Icons are drawn in `currentColor`, so they follow the text colour of their button, link or badge,
  including hover and disabled states.
- Interactive icons use the same colours as text that passes contrast in both themes
  (`docs/UX_REVIEW.md`). That is at least the 3:1 non-text contrast that WCAG 2.1 AA requires.
- A status never depends on colour alone. Each status has its own shape:

| Status | Icon | Used for |
| --- | --- | --- |
| success | `circle-check` | Pass, met, done |
| fail | `circle-x` | Fail, not met |
| danger | `alert-circle` | Errors |
| warning | `alert-triangle` | Warnings, high severity |
| info | `info-circle` | Information, low severity |
| unknown | `help-circle` | Unknown, no results |
| unsupported | `ban` | Unsupported, not applicable |
| excepted | `shield-half` | Covered by an exception |
| pending | `circle-dashed` | Not covered yet, to do |
| overdue | `clock-exclamation` | Review overdue |
| attest | `signature` | Needs a person to attest (manual controls) |

Critical severity uses `alert-octagon`.

A template drift badge uses the same shapes: matches is `circle-check`, differs is Baluarte's
drift icon, exception approved is `shield-half`, cannot tell is `help-circle` and not on this
provider is `ban`.

## Actions

A button whose label starts with one of these verbs shows its icon before the label.

| Verb | Icon |
| --- | --- |
| Approve | `check` |
| Reject, Remove | `x` |
| Save | `device-floppy` |
| Export, Download | `download` |
| Delete | `trash` |
| Edit | `pencil` |
| Add, New, Create | `plus` |
| Copy | `copy` |
| Submit, Send | `send` |
| Withdraw | `arrow-back-up` |
| Upload | `upload` |
| Filter, Apply filters | `filter` |

Cancel gets no icon. "Apply" on a baseline ("Apply…", "Apply here") uses Baluarte's
apply-baseline icon, and "Apply" on a plan uses `player-play`.

## Navigation

Each area and page has its own icon. A page may share its icon with its own area (for example
Home, Fixes, Settings and Change sets), because the sidebar shows areas and the phone bar and More list show
pages, so the two never appear together. No two pages share an icon.

| Area | Icon |
| --- | --- |
| Home | `home` |
| Fix | `tool` |
| Change | change set (Baluarte) |
| Audit | `clipboard-check` |
| Plan | `hierarchy-2` |
| Team | `users-group` |
| Admin | `settings` |
| Help | `help` |

| Page | Address | Icon |
| --- | --- | --- |
| Home | `/` | `home` |
| Posture | `/posture` | `layout-dashboard` |
| Inbox | `/inbox` | `inbox` |
| Manager | `/manager` | `chart-histogram` |
| Findings | `/findings` | `alert-triangle` |
| Exceptions | `/exceptions` | `shield-half` |
| Changes to request | `/changes-to-request` | `mail-forward` |
| Fixes | `/fixes` | `tool` |
| Merged changes | `/merged-changes` | `git-merge` |
| Baselines | `/governance` | baseline (Baluarte) |
| Where baselines apply | `/governance/where-baselines-apply` | `sitemap` |
| GitLab security policies | `/governance/gitlab-security-policies` | `shield-lock` |
| Templates | `/governance/templates` | `template` |
| Change sets | `/governance/change-sets` | change set (Baluarte) |
| Label taxonomy | `/labels` | `tags` |
| Label plans | `/labels/plans` | label plan (Baluarte) |
| Release practices | `/governance/release-practices` | release practice (Baluarte) |
| Releases | `/governance/releases` | `rocket` |
| Baseline changes | `/governance/changes` | `git-pull-request` |
| Controls | `/controls` | `checklist` |
| Issue register | `/register` | `list-details` |
| Evidence items | `/evidence-items` | `paperclip` |
| Assessments | `/assessments` | `clipboard-check` |
| Evidence gaps | `/evidence-gaps` | evidence gap (Baluarte) |
| Evidence exports | `/evidence` | `file-export` |
| Audit log | `/audit-log` | `history-toggle` |
| Portfolio | `/portfolio` | `hierarchy-2` |
| Portfolio costs | `/portfolio-costs` | `coins` |
| Reports | `/reports` | `chart-bar` |
| Metrics | `/metrics` | `gauge` |
| My time | `/my-time` | `clock` |
| Timesheets | `/timesheets` | `file-time` |
| Issue time plans | `/time/issue-plans` | `clock-check` |
| Capacity | `/capacity` | `users-group` |
| CapEx/OpEx | `/capex-opex` | CapEx/OpEx (Baluarte) |
| Labor cost | `/costs` | `cash` |
| Rates | `/rates` | `clock-dollar` |
| Reconciliation | `/reconciliation` | `report-money` |
| Closing | `/closing` | `calendar-check` |
| Connections | `/connections` | `plug-connected` |
| Inventory | `/inventory` | `folders` |
| Workspaces | `/workspaces` | `building-community` |
| Accounts | `/accounts` | `user-shield` |
| People | `/people` | `users` |
| Calendars | `/calendars` | `calendar` |
| Settings | `/settings` | `settings` |
| Baluarte's own security | `/own-security` | `certificate` |
| Help | `/help` | `help` |

## Baluarte's own icons

Tabler has no familiar picture for some of Baluarte's own ideas, so Baluarte draws its own. Each
is drawn to Tabler's grid: 24 × 24, a 2-unit stroke, round caps and joins, outline only and no
fill. The files in `frontend/src/ui/custom-icons/` are the only source: `customIcons.ts` reads
their paths and makes Tabler components, so `<Icon>` sizes, strokes and hides them exactly like
Tabler's.

| Icon | File | Where | Meaning |
| --- | --- | --- | --- |
| Baseline | `baseline.svg` | Baselines page | A required set of settings, the level projects are held to |
| Apply baseline | `apply-baseline.svg` | "Apply…" and "Apply here" on Baselines | This standard now covers these groups or projects |
| Drift | `drift.svg` | Template drift badges ("Differs") | A setting that has moved off its template |
| Change set | `change-set.svg` | Change area, Change sets page | A reviewed bundle of setting changes |
| Label plan | `label-plan.svg` | Label plans page | Creating, renaming and recolouring labels in one approved plan |
| Release practice | `release-practice.svg` | Release practices page | The checks a release must pass before it ships |
| CapEx/OpEx | `capex-opex.svg` | CapEx/OpEx page | Work split between capitalised and expensed |
| Evidence gap | `evidence-gap.svg` | Evidence gaps page | A control missing the proof an auditor needs |

To add one, draw it to the same grid using only `<path d="…">` elements, save it in
`custom-icons/`, and export it from `customIcons.ts`. A test checks that every file has an export
and draws its paths.

## Home-screen and app icons

Made from the Baluarte mark (`frontend/public/baluarte-mark.svg`) and served from
`frontend/public/`:

| File | Size | Use |
| --- | --- | --- |
| `baluarte-mark.svg` | any | Browser tab icon |
| `favicon-32.png` | 32 × 32 | Tab icon for browsers without SVG icons |
| `apple-touch-icon.png` | 180 × 180 | iPhone and iPad home screen, on the dark background |
| `icon-192.png`, `icon-512.png` | 192, 512 | Android and desktop home screen, transparent |
| `icon-maskable-512.png` | 512 × 512 | Android adaptive icon: the mark sits inside the safe zone on the dark background |

`manifest.webmanifest` lists the home-screen icons. It keeps `"display": "browser"`, so a
home-screen shortcut opens Baluarte in the browser as before. Safari's pinned tabs now use the
tab icon, so there is no separate monochrome mark. If the mark changes, render these again from
it at 512 px and scale down.

## Adding an icon

1. Look in `ui/icons.ts` first: a status or action that already exists keeps its icon.
2. Otherwise pick an outline Tabler icon whose meaning is familiar, and check that no other page or
   status uses it for something else. If none fits, draw one of Baluarte's own (above).
3. Draw it with `<Icon icon={...} size="...">`, and pass `inButton` inside a `.btn`.
4. Pair it with visible text, unless it is one of the universal icons in rule 1.
5. Update the tables above.
