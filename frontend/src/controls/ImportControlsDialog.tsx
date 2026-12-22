import { useId, useState } from "react";

import { saveDownload } from "../api/exports";
import { getOwnerCandidates } from "../api/findingOwners";
import {
  importOwnControls,
  readControlTable,
  type ImportedRow,
  type ImportResult,
  type OwnControl,
} from "../api/ownControls";
import { useAuth } from "../auth/context";
import { Dialog } from "../ui/Dialog";
import { SubmitButton, firstReason } from "../ui/FormParts";
import { Notice } from "../ui/Notice";
import { MAX_JUSTIFICATION, MIN_JUSTIFICATION } from "./format";
import { columnHeadings, parseTable, templateCsv, type ParsedTable } from "./importTable";

interface Preview {
  table: ParsedTable;
  /** What the server says would happen, by the row's position among rows without problems. */
  results: ImportedRow[];
}

/** Server reasons to show on a row; the Why box covers a missing justification. */
function reasonsOf(row: ImportedRow | undefined): string[] {
  return (row?.reasons ?? [])
    .filter((reason) => reason.code !== "justification_required")
    .map((reason) => reason.message);
}

function outcome(row: ImportedRow): string {
  if (row.action === "unchanged") return "No change";
  const what = row.action === "add" ? "Add" : "Change";
  if (!row.changes_met) return what;
  if (row.state === "proposed") return `${what}; what counts as met waits for review`;
  return `${what}; changes what counts as met`;
}

function failureMessage(failure: unknown): string {
  return failure instanceof Error ? failure.message : "Something went wrong.";
}

function downloadTemplate(): void {
  const blob = new Blob([templateCsv()], { type: "text/csv" });
  saveDownload({ blob, filename: "controls.csv", bytes: blob.size, exportId: null });
}

export function importSummary(result: ImportResult): string {
  const count = (action: ImportedRow["action"]) =>
    result.rows.filter((row) => row.action === action).length;
  const waiting = result.rows.filter((row) => row.state === "proposed").length;
  const parts = [`${String(count("add"))} added`, `${String(count("change"))} changed`];
  if (count("unchanged")) parts.push(`${String(count("unchanged"))} unchanged`);
  const summary = `Imported: ${parts.join(", ")}.`;
  return waiting ? `${summary} ${String(waiting)} wait for review.` : summary;
}

export function ImportControlsDialog({
  current,
  onClose,
  onDone,
}: {
  current: OwnControl[];
  onClose: () => void;
  onDone: (result: ImportResult) => void;
}) {
  const id = useId();
  const { session } = useAuth();
  const csrf = session.status === "signed_in" ? session.user.csrf_token : "";
  const [preview, setPreview] = useState<Preview | null>(null);
  const [why, setWhy] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function choose(file: File | undefined) {
    if (!file) return;
    setBusy(true);
    setError(null);
    setPreview(null);
    try {
      const [rows, people] = await Promise.all([
        readControlTable(file, csrf),
        getOwnerCandidates(new AbortController().signal),
      ]);
      const table = parseTable(rows, current, people);
      const valid = table.rows.filter((row) => row.problems.length === 0).map((row) => row.control);
      const results = valid.length ? (await importOwnControls(valid, null, true, csrf)).rows : [];
      setPreview({ table, results });
    } catch (failure) {
      setError(failureMessage(failure));
    } finally {
      setBusy(false);
    }
  }

  const rows = preview?.table.rows ?? [];
  let next = 0;
  const shown = rows.map((row) => {
    const result = row.problems.length === 0 ? preview?.results[next++] : undefined;
    return { row, result, problems: [...row.problems, ...reasonsOf(result)] };
  });
  const troubled = shown.filter((item) => item.problems.length > 0).length;
  const changing = shown.filter((item) => item.result && item.result.action !== "unchanged");
  const needsWhy = changing.some((item) => item.result?.changes_met);
  const reason = firstReason([
    [preview === null, "Choose a spreadsheet."],
    [preview?.table.problem != null, preview?.table.problem ?? ""],
    [troubled > 0, "Fix the rows with problems in the spreadsheet, then choose it again."],
    [changing.length === 0, "Nothing in the spreadsheet changes a control."],
    [
      needsWhy && why.trim().length < MIN_JUSTIFICATION,
      `Say why, in at least ${String(MIN_JUSTIFICATION)} characters.`,
    ],
  ]);

  async function send() {
    if (reason) return;
    setBusy(true);
    setError(null);
    try {
      onDone(
        await importOwnControls(
          rows.map((row) => row.control),
          needsWhy ? why.trim() : null,
          false,
          csrf,
        ),
      );
    } catch (failure) {
      setError(failureMessage(failure));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog open title="Import controls" onClose={onClose} wide>
      <p>
        One control per row, with headings in the first row. A row with a new ID adds a control; a
        row with an existing ID changes it, where an empty cell keeps what the control says now and
        None clears it. Controls not in the spreadsheet are left alone.
      </p>
      <p>
        <button type="button" className="btn btn-link p-0" onClick={downloadTemplate}>
          Download a template (CSV)
        </button>{" "}
        with the columns {Object.values(columnHeadings).join(", ")}.
      </p>
      <div className="mb-3">
        <label htmlFor={`${id}-file`} className="form-label">
          Spreadsheet (CSV or Excel .xlsx, at most 2 MiB)
        </label>
        <input
          id={`${id}-file`}
          type="file"
          className="form-control"
          accept=".csv,.xlsx,text/csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
          disabled={busy}
          onChange={(event) => void choose(event.target.files?.[0])}
        />
      </div>
      {preview?.table.problem && (
        <Notice tone="danger" role="alert">
          {preview.table.problem}
        </Notice>
      )}
      {preview && !preview.table.problem && (
        <>
          <p className="text-secondary small">
            Read the columns{" "}
            {preview.table.columns.map((column) => columnHeadings[column]).join(", ")}.
            {preview.table.ignored.length > 0 && ` Not used: ${preview.table.ignored.join(", ")}.`}
          </p>
          <div className="table-responsive mb-3">
            <table className="table table-sm">
              <caption>What importing does</caption>
              <thead>
                <tr>
                  <th scope="col">Row</th>
                  <th scope="col">ID</th>
                  <th scope="col">Name</th>
                  <th scope="col">What happens</th>
                </tr>
              </thead>
              <tbody>
                {shown.map(({ row, result, problems }) => (
                  <tr key={row.line}>
                    <td>{row.line}</td>
                    <td>{row.control.key}</td>
                    <td>{row.control.name}</td>
                    <td>
                      {problems.length > 0 ? (
                        <ul className="list-unstyled text-danger mb-0">
                          {problems.map((problem) => (
                            <li key={problem}>{problem}</li>
                          ))}
                        </ul>
                      ) : (
                        result && outcome(result)
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
      {needsWhy && troubled === 0 && (
        <div className="mb-3">
          <label htmlFor={`${id}-why`} className="form-label">
            Why
          </label>
          <textarea
            id={`${id}-why`}
            className="form-control"
            rows={3}
            maxLength={MAX_JUSTIFICATION}
            aria-describedby={`${id}-why-help`}
            value={why}
            onChange={(event) => {
              setWhy(event.target.value);
            }}
          />
          <p id={`${id}-why-help`} className="form-text">
            Some rows change what counts as met, so reviewers and auditors see why. It goes on each
            of those changes. Where review is required, someone else approves each before it counts.
          </p>
        </div>
      )}
      <form
        onSubmit={(event) => {
          event.preventDefault();
          void send();
        }}
        noValidate
      >
        <SubmitButton busy={busy} reason={reason}>
          Import
        </SubmitButton>
      </form>
      {error && (
        <p role="alert" className="text-danger mt-3 mb-0">
          {error}
        </p>
      )}
    </Dialog>
  );
}
