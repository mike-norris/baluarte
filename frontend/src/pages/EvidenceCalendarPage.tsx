import { useState } from "react";
import { Link } from "react-router";

import {
  calendarKindLabels,
  exportEvidenceCalendar,
  getEvidenceCalendar,
  type CalendarEntry,
} from "../api/evidenceCalendar";
import { saveDownload } from "../api/exports";
import { useLoad } from "../api/useLoad";
import { ErrorMessage } from "../components/ErrorMessage";
import { Badge } from "../ui/Badge";
import { EmptyState } from "../ui/EmptyState";
import { Loading } from "../ui/Loading";
import { PageHeader } from "../ui/PageHeader";
import { ResponsiveTable, type Column } from "../ui/ResponsiveTable";

const WINDOWS = [30, 90, 180, 365] as const;

const columns: Column<CalendarEntry>[] = [
  {
    key: "on",
    header: "Date",
    priority: 1,
    render: (entry) => (
      <span className="d-flex flex-wrap gap-1 align-items-center">
        <span className="tabular-nums">{entry.on}</span>
        {entry.overdue && <Badge tone="danger">Overdue</Badge>}
      </span>
    ),
  },
  {
    key: "item",
    header: "Item",
    priority: 1,
    render: (entry) => (
      <span>
        <Link to={entry.path} className="fw-medium">
          {entry.title}
        </Link>
        <span className="d-block small text-secondary">{entry.detail}</span>
      </span>
    ),
  },
  { key: "kind", header: "Kind", render: (entry) => calendarKindLabels[entry.kind] },
];

/** What is due when: reviews, evidence freshness, record review dates and exceptions ending. */
export function EvidenceCalendarPage() {
  const [days, setDays] = useState<number>(90);
  const [exportError, setExportError] = useState<string | null>(null);
  const loaded = useLoad(`evidence-calendar:${String(days)}`, (signal) =>
    getEvidenceCalendar(days, signal),
  );

  async function download() {
    setExportError(null);
    try {
      const blob = await exportEvidenceCalendar(days);
      saveDownload({ blob, filename: "evidence-calendar.csv", bytes: blob.size, exportId: null });
    } catch (error) {
      setExportError(error instanceof Error ? error.message : "The export failed.");
    }
  }

  let body;
  if (loaded.error) {
    body = (
      <div className="card-body">
        <ErrorMessage error={loaded.error} retry={loaded.retry} />
      </div>
    );
  } else if (!loaded.data) {
    body = (
      <div className="card-body">
        <Loading label="Loading the evidence calendar…" />
      </div>
    );
  } else if (loaded.data.entries.length === 0) {
    body = (
      <EmptyState title="Nothing due">
        Nothing is due or overdue in the next {days} days.
      </EmptyState>
    );
  } else {
    body = (
      <ResponsiveTable
        caption="Evidence calendar"
        columns={columns}
        rows={loaded.data.entries}
        rowKey={(entry) => `${entry.kind}:${entry.path}:${entry.on}:${entry.title}`}
      />
    );
  }
  return (
    <section aria-labelledby="page-title">
      <PageHeader
        title="Evidence calendar"
        subtitle="What is due when: control reviews, evidence going stale, records to review again and exceptions ending. Overdue items come first."
      />
      <div className="d-flex flex-wrap gap-2 align-items-end mb-3">
        <div>
          <label htmlFor="calendar-days" className="form-label">
            Look ahead
          </label>
          <select
            id="calendar-days"
            className="form-select w-auto"
            value={days}
            onChange={(change) => {
              setDays(Number(change.currentTarget.value));
            }}
          >
            {WINDOWS.map((window) => (
              <option key={window} value={window}>{`${String(window)} days`}</option>
            ))}
          </select>
        </div>
        <button
          type="button"
          className="btn"
          disabled={!loaded.data || loaded.data.entries.length === 0}
          onClick={() => void download()}
        >
          Export CSV
        </button>
      </div>
      {exportError && <div className="alert alert-danger">{exportError}</div>}
      <div className="card">{body}</div>
    </section>
  );
}
