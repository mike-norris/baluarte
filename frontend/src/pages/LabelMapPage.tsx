import { useState } from "react";

import { hoursOf } from "../api/calendars";
import { listPolicies, treatmentLabel, type Policy, type Treatment } from "../api/classifications";
import {
  CLASSIFIED,
  SOURCES,
  approveLabelMap,
  labelMapCoverage,
  listLabelMaps,
  previewLabelMap,
  proposeLabelMap,
  rejectLabelMap,
  withdrawLabelMap,
  type Coverage,
  type Flagged,
  type LabelEntry,
  type LabelMapVersion,
  type Source,
} from "../api/labelMaps";
import { personName } from "../api/manager";
import { errorReasons } from "../api/send";
import { useLoad } from "../api/useLoad";
import { useAuth } from "../auth/context";
import { leavesOwnToOthers, type CurrentUser } from "../auth/session";
import { ErrorMessage } from "../components/ErrorMessage";
import { asApiError, cardClass, Problems } from "../settings/parts";
import { Badge } from "../ui/Badge";
import { LARGER_SCREEN } from "../ui/CapabilityGate";
import { useDeviceClass } from "../ui/device";
import { Icon } from "../ui/Icon";
import { ACTION_ICONS } from "../ui/icons";
import { Loading } from "../ui/Loading";
import { PageHeader } from "../ui/PageHeader";
import { stateLabel } from "../ui/stateLabel";

interface Section {
  csrf: string;
  user: CurrentUser | null;
  canApprove: boolean;
  canKeep: boolean;
  onChanged: (message: string) => void;
}

function useChange() {
  const [problems, setProblems] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  async function run(change: () => Promise<unknown>): Promise<boolean> {
    setBusy(true);
    setProblems([]);
    try {
      await change();
      return true;
    } catch (error) {
      const apiError = asApiError(error);
      setProblems([apiError.message, ...errorReasons(apiError)]);
      return false;
    } finally {
      setBusy(false);
    }
  }
  return { problems, busy, run };
}

function policyLabel(policies: Policy[], versionId: number): string {
  for (const policy of policies) {
    const version = policy.versions.find((v) => v.id === versionId);
    if (version) return `${policy.name} v${String(version.version)}`;
  }
  return `policy version ${String(versionId)}`;
}

function percentOf(part: number, whole: number): string {
  return whole > 0 ? `${String(Math.round((part / whole) * 100))}%` : "0%";
}

function Entries({ version }: { version: LabelMapVersion }) {
  return (
    <div className="table-responsive">
      <table className="table table-sm">
        <thead>
          <tr>
            <th scope="col">Label</th>
            <th scope="col">Treatment</th>
          </tr>
        </thead>
        <tbody>
          {version.entries.map((entry) => (
            <tr key={entry.label}>
              <td>
                <code>{entry.label}</code>
              </td>
              <td>{treatmentLabel(entry.treatment, entry.capex_percent)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function FlaggedTable({ rows, caption }: { rows: Flagged[]; caption: string }) {
  if (rows.length === 0) return null;
  return (
    <div className="table-responsive">
      <table className="table table-sm">
        <caption className="caption-top">{caption}</caption>
        <thead>
          <tr>
            <th scope="col">Work item</th>
            <th scope="col">Why</th>
            <th scope="col" className="text-end">
              Time
            </th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.reference}>
              <td>
                <code>{row.reference}</code>
                {row.title ? <div className="text-secondary small">{row.title}</div> : null}
              </td>
              <td>
                {SOURCES[row.source]}
                {row.labels.length > 0 ? `: ${row.labels.join(", ")}` : ""}
              </td>
              <td className="text-end">{hoursOf(row.minutes)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** What a map classifies of approved time, and what it leaves for finance. */
export function CoverageView({ coverage }: { coverage: Coverage }) {
  const classified = CLASSIFIED.reduce((sum, source) => sum + coverage.minutes[source], 0);
  const flagged = (Object.keys(SOURCES) as Source[]).filter(
    (source) => !CLASSIFIED.includes(source) && coverage.minutes[source] > 0,
  );
  return (
    <div className="stack-2">
      <p className="mb-0">
        Approved time from {coverage.since} to {coverage.until}:{" "}
        <strong>{hoursOf(coverage.item_minutes)}</strong> on epics, issues and merge requests, of
        which labels classify <strong>{hoursOf(classified)}</strong> (
        {percentOf(classified, coverage.item_minutes)}). Another {hoursOf(coverage.other_minutes)}{" "}
        is on a project or a work category alone, which labels do not classify.
      </p>
      <ul className="list-unstyled stack-1 mb-0">
        {CLASSIFIED.map((source) => (
          <li key={source}>
            {SOURCES[source]}: {hoursOf(coverage.minutes[source])}
          </li>
        ))}
        {flagged.map((source) => (
          <li key={source}>
            <Badge tone="warning">Flagged</Badge> {SOURCES[source]}:{" "}
            {hoursOf(coverage.minutes[source])}
          </li>
        ))}
      </ul>
      <FlaggedTable rows={coverage.epics} caption="Epics to classify, most time first" />
      <FlaggedTable rows={coverage.items} caption="Work items left for finance, most time first" />
      {coverage.unused.length > 0 && (
        <p className="text-secondary mb-0">
          No work item with time carries: {coverage.unused.join(", ")}.
        </p>
      )}
    </div>
  );
}

function VersionCoverage({ versionId }: { versionId: number | null }) {
  const found = useLoad(`label-map-coverage#${String(versionId)}`, (signal) =>
    labelMapCoverage(versionId, signal),
  );
  if (found.error) return <ErrorMessage error={found.error} retry={found.retry} />;
  if (!found.data) return <Loading label="Working out coverage…" rows={2} />;
  return <CoverageView coverage={found.data} />;
}

function Waiting({
  version,
  policies,
  section,
}: {
  version: LabelMapVersion;
  policies: Policy[];
  section: Section;
}) {
  const { problems, busy, run } = useChange();
  const [note, setNote] = useState("");
  const own = version.proposed_by.user_id === section.user?.user_id;
  const mayDecide =
    section.canApprove && !leavesOwnToOthers(section.user, version.proposed_by.user_id);
  const name = `Label map v${String(version.version)}`;
  function act(change: () => Promise<unknown>, done: string) {
    void run(change).then((ok) => {
      if (ok) section.onChanged(`${name} was ${done}.`);
    });
  }
  return (
    <section aria-labelledby="waiting-title" className={cardClass}>
      <h2 id="waiting-title" className="card-title">
        Waiting for a decision
      </h2>
      <p>
        {name}, from {version.effective_from}, under{" "}
        {policyLabel(policies, version.policy_version_id)}, proposed by{" "}
        {personName(version.proposed_by)}.
      </p>
      <p className="text-secondary">{version.rationale}</p>
      <Entries version={version} />
      <h3>What it would classify</h3>
      <VersionCoverage versionId={version.id} />
      <Problems messages={problems} />
      <div className="d-flex flex-wrap align-items-end gap-2 mt-2">
        {mayDecide && (
          <>
            <label className="fw-medium">
              Note
              <input
                value={note}
                maxLength={4000}
                onChange={(event) => {
                  setNote(event.currentTarget.value);
                }}
                className="form-control mt-1"
              />
            </label>
            <button
              type="button"
              className="btn btn-primary"
              disabled={busy}
              onClick={() => {
                act(
                  () => approveLabelMap(version.id, note.trim() || null, section.csrf),
                  "approved",
                );
              }}
            >
              <Icon icon={ACTION_ICONS.approve} size="md" inButton />
              Approve
            </button>
            <button
              type="button"
              className="btn"
              disabled={busy || !note.trim()}
              title="Give a note to reject"
              onClick={() => {
                act(() => rejectLabelMap(version.id, note.trim(), section.csrf), "rejected");
              }}
            >
              Reject
            </button>
          </>
        )}
        {own && (
          <button
            type="button"
            className="btn"
            disabled={busy}
            onClick={() => {
              act(() => withdrawLabelMap(version.id, section.csrf), "withdrawn");
            }}
          >
            Withdraw
          </button>
        )}
        {!mayDecide && !own && (
          <p className="text-secondary mb-0">Another finance user decides it.</p>
        )}
      </div>
    </section>
  );
}

interface Row {
  key: number;
  label: string;
  treatment: Treatment;
  percent: string;
}

function blankRow(key: number): Row {
  return { key, label: "", treatment: "capex", percent: "50" };
}

function rowsOf(version: LabelMapVersion | undefined): Row[] {
  const rows = (version?.entries ?? []).map((entry, index) => ({
    key: index,
    label: entry.label,
    treatment: entry.treatment,
    percent: entry.treatment === "mixed" ? String(entry.capex_percent) : "50",
  }));
  return rows.length > 0 ? rows : [blankRow(0)];
}

function entriesOf(rows: Row[]): LabelEntry[] {
  return rows
    .filter((row) => row.label.trim())
    .map((row) => ({
      label: row.label.trim(),
      treatment: row.treatment,
      capex_percent: row.treatment === "mixed" ? Number(row.percent) : null,
    }));
}

function Propose({
  current,
  policies,
  section,
}: {
  current: LabelMapVersion | undefined;
  policies: Policy[];
  section: Section;
}) {
  const device = useDeviceClass();
  const { problems, busy, run } = useChange();
  const [rows, setRows] = useState<Row[]>(() => rowsOf(current));
  const [from, setFrom] = useState("");
  const choices = policies.flatMap((policy) =>
    policy.versions.map((v) => ({
      id: v.id,
      label: `${policy.name} v${String(v.version)} (from ${v.effective_from})`,
    })),
  );
  const [policyId, setPolicyId] = useState(choices[0] ? String(choices[0].id) : "");
  const [rationale, setRationale] = useState("");
  const [preview, setPreview] = useState<Coverage | null>(null);
  if (device === "phone") {
    return <p className="text-secondary">{`Proposing a label map: ${LARGER_SCREEN}`}</p>;
  }
  if (choices.length === 0) {
    return (
      <p className="text-secondary">
        Add a capitalization policy on CapEx/OpEx before proposing a label map.
      </p>
    );
  }
  function update(key: number, change: Partial<Row>) {
    setRows((all) => all.map((row) => (row.key === key ? { ...row, ...change } : row)));
    setPreview(null);
  }
  const entries = entriesOf(rows);
  return (
    <form
      className="stack-2"
      onSubmit={(event) => {
        event.preventDefault();
        void run(() =>
          proposeLabelMap(
            {
              entries,
              effective_from: from,
              policy_version_id: Number(policyId),
              rationale: rationale.trim(),
            },
            section.csrf,
          ),
        ).then((ok) => {
          if (ok) section.onChanged("The label map was proposed. Another finance user decides it.");
        });
      }}
    >
      <Problems messages={problems} />
      {rows.map((row, index) => (
        <div key={row.key} className="d-flex flex-wrap align-items-end gap-2">
          <label className="fw-medium">
            Label
            <input
              value={row.label}
              maxLength={255}
              aria-label={`Label ${String(index + 1)}`}
              onChange={(event) => {
                update(row.key, { label: event.currentTarget.value });
              }}
              className="form-control mt-1"
            />
          </label>
          <label className="fw-medium">
            Treatment
            <select
              value={row.treatment}
              aria-label={`Treatment ${String(index + 1)}`}
              onChange={(event) => {
                update(row.key, { treatment: event.currentTarget.value as Treatment });
              }}
              className="form-select mt-1"
            >
              <option value="capex">CapEx</option>
              <option value="opex">OpEx</option>
              <option value="mixed">Mixed</option>
            </select>
          </label>
          {row.treatment === "mixed" && (
            <label className="fw-medium">
              CapEx %
              <input
                type="number"
                required
                min={1}
                max={99}
                value={row.percent}
                onChange={(event) => {
                  update(row.key, { percent: event.currentTarget.value });
                }}
                className="form-control mt-1"
              />
            </label>
          )}
          <button
            type="button"
            className="btn"
            disabled={rows.length === 1}
            aria-label={`Remove label ${String(index + 1)}`}
            onClick={() => {
              setRows((all) => all.filter((other) => other.key !== row.key));
              setPreview(null);
            }}
          >
            Remove
          </button>
        </div>
      ))}
      <div>
        <button
          type="button"
          className="btn"
          onClick={() => {
            setRows((all) => [...all, blankRow(Math.max(...all.map((row) => row.key)) + 1)]);
          }}
        >
          <Icon icon={ACTION_ICONS.add} size="md" inButton />
          Add a label
        </button>
      </div>
      <div className="d-flex flex-wrap align-items-end gap-2">
        <label className="fw-medium">
          From
          <input
            type="date"
            required
            value={from}
            onChange={(event) => {
              setFrom(event.currentTarget.value);
            }}
            className="form-control mt-1"
          />
        </label>
        <label className="fw-medium">
          Under policy
          <select
            value={policyId}
            onChange={(event) => {
              setPolicyId(event.currentTarget.value);
            }}
            className="form-select mt-1"
          >
            {choices.map((choice) => (
              <option key={choice.id} value={String(choice.id)}>
                {choice.label}
              </option>
            ))}
          </select>
        </label>
      </div>
      <label className="fw-medium">
        Why
        <textarea
          required
          value={rationale}
          maxLength={4000}
          rows={2}
          onChange={(event) => {
            setRationale(event.currentTarget.value);
          }}
          className="form-control mt-1"
        />
      </label>
      <div className="d-flex flex-wrap gap-2">
        <button
          type="button"
          className="btn"
          disabled={busy || entries.length === 0}
          onClick={() => {
            void run(async () => {
              setPreview(await previewLabelMap(entries, section.csrf));
            });
          }}
        >
          Preview coverage
        </button>
        <button
          type="submit"
          className="btn btn-primary"
          disabled={busy || entries.length === 0 || !from || !rationale.trim()}
        >
          Propose
        </button>
      </div>
      {preview && <CoverageView coverage={preview} />}
    </form>
  );
}

function MapSections(section: Section & { version: number }) {
  const found = useLoad(`label-maps#${String(section.version)}`, (signal) =>
    Promise.all([listLabelMaps(signal), listPolicies(signal)]),
  );
  if (found.error) return <ErrorMessage error={found.error} retry={found.retry} />;
  if (!found.data) return <Loading label="Loading the label map…" rows={3} />;
  const [versions, policies] = found.data;
  const today = new Date().toISOString().slice(0, 10);
  // The approved version with the latest start on or before today, as the server applies it.
  const current = versions
    .filter((v) => v.state === "approved" && v.effective_from <= today)
    .sort((a, b) => b.effective_from.localeCompare(a.effective_from))[0];
  const waiting = versions.find((v) => v.state === "proposed");
  return (
    <>
      {waiting && <Waiting version={waiting} policies={policies} section={section} />}
      <section aria-labelledby="current-title" className={cardClass}>
        <h2 id="current-title" className="card-title">
          In force
        </h2>
        {current ? (
          <>
            <p>
              Label map v{current.version}, from {current.effective_from}, under{" "}
              {policyLabel(policies, current.policy_version_id)}. Proposed by{" "}
              {personName(current.proposed_by)}
              {current.decided_by ? `, approved by ${personName(current.decided_by)}` : ""}.
            </p>
            <Entries version={current} />
          </>
        ) : (
          <p>No label map is approved yet: every work item is flagged for finance.</p>
        )}
        <h3>Coverage</h3>
        <VersionCoverage versionId={current?.id ?? null} />
      </section>
      {section.canKeep && !waiting && (
        <section aria-labelledby="propose-title" className={cardClass}>
          <h2 id="propose-title" className="card-title">
            Propose a new version
          </h2>
          <p className="text-secondary">
            Name the labels your teams use and what each means. An item's own label wins over its
            epic's; labels that disagree are flagged. Another finance user approves the map.
          </p>
          <Propose current={current} policies={policies} section={section} />
        </section>
      )}
      {versions.length > 0 && (
        <section aria-labelledby="history-title" className={cardClass}>
          <h2 id="history-title" className="card-title">
            Versions
          </h2>
          <ul className="list-unstyled stack-1 mb-0">
            {versions.map((v) => (
              <li key={v.id}>
                v{v.version} from {v.effective_from}: {stateLabel(v.state)}
                {v.decided_by ? ` by ${personName(v.decided_by)}` : ""}
                {v.decision_note ? `: ${v.decision_note}` : ""}
                {v.development_review ? (
                  <>
                    {" "}
                    <Badge tone="warning">Decided by its proposer</Badge>
                  </>
                ) : null}
              </li>
            ))}
          </ul>
        </section>
      )}
    </>
  );
}

/** The label map: which labels mean CapEx, OpEx or a mixed share. */
export function LabelMapPage() {
  const { session } = useAuth();
  const user = session.status === "signed_in" ? session.user : null;
  const permissions = user?.permissions ?? [];
  const [version, setVersion] = useState(0);
  const [message, setMessage] = useState<string | null>(null);
  return (
    <div className="stack-3">
      <PageHeader
        title="Label map"
        subtitle="Which of your labels mean CapEx, OpEx or a mixed share. Finance proposes, another finance user approves."
      />
      <p role="status" className="text-success-emphasis">
        {message ?? ""}
      </p>
      <MapSections
        csrf={user?.csrf_token ?? ""}
        user={user}
        canApprove={permissions.includes("classifications:approve")}
        canKeep={permissions.includes("capitalization:manage")}
        version={version}
        onChanged={(text) => {
          setMessage(text);
          setVersion((value) => value + 1);
        }}
      />
    </div>
  );
}
