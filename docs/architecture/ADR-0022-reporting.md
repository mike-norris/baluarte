# ADR-0022: Reporting

- Status: Accepted
- Date: 2026-12-02

## Context

M11 to M18 hold inventory, findings and evidence, approved time, labor cost and plans, each with its own pages ([ADR-0019](ADR-0019-time-capture.md), [ADR-0020](ADR-0020-labor-cost.md), [ADR-0021](ADR-0021-portfolio-planning.md)). The requirements (FR-043) ask for engineering, security, time and finance reports with:
- drill-down, defined formulas and coverage;
- fiscal calendars;
- CSV and spreadsheet exports traceable to source records.

Reports must keep pay restricted, must never rank engineers, and must not present missing data as zero.

## Decision

- **Every figure carries its definition:** formula, window, sources, coverage and limitations. Every total drills down to the records it sums. Reports are defined in code and share one engine.
- **Fiscal year:** a configurable start month, deployment-wide, with three-month quarters. Months stay the unit for time, cost and closing; fiscal periods group whole months only.
- **Department and cost center:** effective-dated fields on people, set by administrators, so past months keep their organization.
- **Spreadsheets:** real .xlsx workbooks from a pinned writer, alongside CSV, with the same checksummed manifest as M17 exports.
- **Engineering metrics:**
  - the four DORA metrics, each only where its source data exists, otherwise marked unavailable;
  - plus review and pipeline pass rates.
  - They are grouped by project, team or initiative, never by engineer.
- **Pay rules carry over:** finance sees lines and people. Others see aggregates with the M18.5 withholding (fewer than three people) in reports, drill-downs and exports alike.

## Consequences

- Reports built from closed months are reproducible, because regrouping into fiscal periods never changes a month.
- Change failure rate and time to restore stay unavailable for projects without incident, revert or deployment data. That is by design, not a gap to fill with guesses.
- One new backend dependency (an .xlsx writer), pinned with hashes.
- People records gain organization history that administrators must maintain.

## Revisit when

Organizations need week-based fiscal calendars (4-4-5 or 52/53 weeks), organization data synced from an HR system or the identity provider, or per-engineer metrics for coaching with consent.
