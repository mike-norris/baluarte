import { useState } from "react";
import { Link } from "react-router";

import {
  accountableName,
  frequencyLabels,
  listOwnControls,
  ownControlPath,
  type OwnControl,
} from "../api/ownControls";
import { useKeptLoad } from "../api/useLoad";
import { ErrorMessage } from "../components/ErrorMessage";
import { decidedBy, frameworkText } from "../controls/format";
import { ImportControlsDialog, importSummary } from "../controls/ImportControlsDialog";
import { OwnControlForm } from "../controls/OwnControlForm";
import { StatusBadge } from "../controls/StatusBadge";
import { Badge } from "../ui/Badge";
import { CapabilityGate } from "../ui/CapabilityGate";
import { EmptyState } from "../ui/EmptyState";
import { Icon } from "../ui/Icon";
import { ACTION_ICONS } from "../ui/icons";
import { Loading } from "../ui/Loading";
import { Notice } from "../ui/Notice";
import { PageHeader } from "../ui/PageHeader";
import { ResponsiveTable, type Column } from "../ui/ResponsiveTable";

const columns: Column<OwnControl>[] = [
  {
    key: "control",
    header: "Control",
    priority: 1,
    render: (control) => (
      <span>
        <Link to={ownControlPath(control.id)} className="fw-medium">
          {control.key}
        </Link>{" "}
        {control.version.name}
        {control.pending && (
          <span className="ms-1">
            <Badge tone="info">Change waiting for review</Badge>
          </span>
        )}
        {(control.version.accountable ?? control.version.owner ?? control.version.frequency) && (
          <span className="d-block small text-secondary">
            {[
              control.version.accountable && accountableName(control.version.accountable),
              control.version.owner,
              control.version.frequency && frequencyLabels[control.version.frequency],
            ]
              .filter(Boolean)
              .join(" · ")}
          </span>
        )}
      </span>
    ),
  },
  {
    key: "decided",
    header: "Decided by",
    priority: 2,
    render: (control) => decidedBy(control.version),
  },
  {
    key: "frameworks",
    header: "Framework controls",
    priority: 3,
    render: (control) =>
      frameworkText(control.version) || <span className="text-secondary">None</span>,
  },
  {
    key: "status",
    header: "Status",
    priority: 1,
    render: (control) => <StatusBadge status={control.status} />,
  },
];

export function OwnControlsPage() {
  const [version, setVersion] = useState(0);
  const [adding, setAdding] = useState(false);
  const [importing, setImporting] = useState(false);
  const [imported, setImported] = useState<string | null>(null);
  const loaded = useKeptLoad("own-controls", version, (signal) => listOwnControls(signal));

  let body;
  if (loaded.error) body = <ErrorMessage error={loaded.error} retry={loaded.retry} />;
  else if (!loaded.data) body = <Loading label="Loading controls…" />;
  else if (loaded.data.controls.length === 0) {
    body = (
      <EmptyState title="No controls of your own yet.">
        Add your organization&apos;s controls with your own IDs and names, choose the baseline rules
        that decide whether each is met, and map them to SOC 2, ISO 27001 or NIST 800-53.
      </EmptyState>
    );
  } else {
    body = (
      <ResponsiveTable
        caption="Your controls"
        columns={columns}
        rows={loaded.data.controls}
        rowKey={(control) => control.id}
      />
    );
  }

  return (
    <section aria-labelledby="page-title">
      <PageHeader
        title="Our controls"
        subtitle="Your organization's own controls. Each is met when every result of its rules passes."
        actions={
          <CapabilityGate capability="write" permission="policy:write" fallback={<></>}>
            <button
              type="button"
              className="btn"
              disabled={!loaded.data}
              onClick={() => {
                setImported(null);
                setImporting(true);
              }}
            >
              <Icon icon={ACTION_ICONS.upload} size="md" inButton />
              Import a spreadsheet
            </button>
            <button
              type="button"
              className="btn btn-primary"
              onClick={() => {
                setAdding(true);
              }}
            >
              <Icon icon={ACTION_ICONS.add} size="md" inButton />
              Add a control
            </button>
          </CapabilityGate>
        }
      />
      {imported && (
        <Notice tone="success" role="status">
          {imported}
        </Notice>
      )}
      <div className="card">{body}</div>
      {importing && loaded.data && (
        <ImportControlsDialog
          current={loaded.data.controls}
          onClose={() => {
            setImporting(false);
          }}
          onDone={(result) => {
            setImporting(false);
            setImported(importSummary(result));
            setVersion((n) => n + 1);
          }}
        />
      )}
      {adding && (
        <OwnControlForm
          onClose={() => {
            setAdding(false);
          }}
          onDone={() => {
            setAdding(false);
            setVersion((n) => n + 1);
          }}
        />
      )}
    </section>
  );
}
