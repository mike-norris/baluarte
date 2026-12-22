import { useId, useState, type FormEvent } from "react";

import { frameworkIds, listControls, type FrameworkId } from "../api/controls";
import { getOwnerCandidates } from "../api/findingOwners";
import {
  addOwnControl,
  changesMet,
  frequencies,
  frequencyLabels,
  reviseOwnControl,
  type Frequency,
  type OwnControlFields,
  type OwnControlVersion,
  type StatusKind,
} from "../api/ownControls";
import { useLoad } from "../api/useLoad";
import { useAuth } from "../auth/context";
import { Dialog } from "../ui/Dialog";
import { SubmitButton, firstReason } from "../ui/FormParts";
import { listSearch } from "../ui/listSearch";
import { Picker, type PickerOption } from "../ui/Picker";
import {
  frameworkControlLabel,
  latestReviewBy,
  MAX_EVIDENCE_REF,
  MAX_JUSTIFICATION,
  MIN_JUSTIFICATION,
  ruleTypeLabel,
  ruleTypes,
} from "./format";

/** Framework controls of every shipped framework, as ``framework:id``. */
const searchFrameworkControls = listSearch(async (signal) =>
  (await Promise.all(frameworkIds.map((id) => listControls(id, signal)))).flatMap((list) =>
    list.controls.map((control) => ({
      value: `${control.framework}:${control.id}`,
      label: frameworkControlLabel(control.framework, control.id),
      detail: control.title,
    })),
  ),
);

type Met = "rules" | StatusKind;

const metLabels: Record<Met, string> = {
  rules: "By baseline rules",
  manual: "Met outside Baluarte",
  not_applicable: "Not applicable",
};

const metHelp: Record<Met, string> = {
  rules: "Met when every result of the chosen rules passes in the latest evaluation.",
  manual: "Shown as met outside Baluarte until the review date. Say where the evidence is kept.",
  not_applicable: "Shown as out of scope until the review date.",
};

const EMPTY: OwnControlFields = {
  name: "",
  description: null,
  owner: null,
  accountable_user_id: null,
  frequency: null,
  rule_types: [],
  framework_controls: [],
  status_kind: null,
  evidence_ref: null,
  review_by: null,
  retired: false,
  justification: null,
};

/**
 * Add an own control, or change one by adding a version. Changing which rules decide it, how it
 * is met, or retiring it needs a justification and, while review is required, someone else's
 * approval; its wording takes effect at once.
 */
export function OwnControlForm({
  controlId,
  current,
  accountableName,
  onDone,
  onClose,
}: {
  /** The control being changed; absent to add one. */
  controlId?: number;
  current?: OwnControlFields;
  /** The current accountable person's name, in case they are not in the list. */
  accountableName?: string | null | undefined;
  onDone: (version: OwnControlVersion) => void;
  onClose: () => void;
}) {
  const { session } = useAuth();
  const csrf = session.status === "signed_in" ? session.user.csrf_token : "";
  const id = useId();
  const start = current ?? EMPTY;
  const [key, setKey] = useState("");
  const [fields, setFields] = useState<OwnControlFields>(start);
  const [met, setMet] = useState<Met>(start.status_kind ?? "rules");
  const [frameworks, setFrameworks] = useState<PickerOption[]>(
    start.framework_controls.map((ref) => ({
      value: `${ref.framework}:${ref.control_id}`,
      label: frameworkControlLabel(ref.framework, ref.control_id),
    })),
  );
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const people = useLoad("finding-owners", getOwnerCandidates);

  function set<K extends keyof OwnControlFields>(name: K, value: OwnControlFields[K]) {
    setFields((before) => ({ ...before, [name]: value }));
  }

  const status = met === "rules" ? null : met;
  const request: OwnControlFields = {
    ...fields,
    description: fields.description?.trim() || null,
    owner: fields.owner?.trim() || null,
    framework_controls: frameworks.map((option) => {
      const [framework = "", control_id = ""] = option.value.split(":");
      return { framework: framework as FrameworkId, control_id };
    }),
    status_kind: status,
    evidence_ref: status === "manual" ? fields.evidence_ref?.trim() || null : null,
    review_by: status ? fields.review_by : null,
    justification: fields.justification?.trim() || null,
  };
  const needsWhy = changesMet(request, current ?? null);
  const why = request.justification ?? "";
  const reason = firstReason([
    [controlId === undefined && !key.trim(), "Enter the control's ID."],
    [!request.name.trim(), "Enter a name."],
    [status === "manual" && !request.evidence_ref, "Say where the evidence is kept."],
    [status !== null && !request.review_by, "Choose a review date."],
    [
      needsWhy && why.length < MIN_JUSTIFICATION,
      `Say why, in at least ${String(MIN_JUSTIFICATION)} characters.`,
    ],
  ]);

  async function send(event: FormEvent) {
    event.preventDefault();
    if (reason) return;
    setBusy(true);
    setError(null);
    const body = needsWhy ? request : { ...request, justification: null };
    try {
      onDone(
        controlId === undefined
          ? await addOwnControl(key.trim(), body, csrf)
          : await reviseOwnControl(controlId, body, csrf),
      );
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Something went wrong.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog
      open
      title={controlId === undefined ? "Add a control" : "Change control"}
      onClose={onClose}
    >
      <form onSubmit={(event) => void send(event)} noValidate>
        {controlId === undefined && (
          <div className="mb-3">
            <label htmlFor={`${id}-key`} className="form-label">
              Control ID
            </label>
            <input
              id={`${id}-key`}
              className="form-control"
              value={key}
              maxLength={64}
              placeholder="AC-01"
              aria-describedby={`${id}-key-help`}
              onChange={(event) => {
                setKey(event.target.value);
              }}
            />
            <p id={`${id}-key-help`} className="form-text">
              Your organization&apos;s own ID. It cannot be changed later.
            </p>
          </div>
        )}
        <div className="mb-3">
          <label htmlFor={`${id}-name`} className="form-label">
            Name
          </label>
          <input
            id={`${id}-name`}
            className="form-control"
            value={fields.name}
            maxLength={200}
            onChange={(event) => {
              set("name", event.target.value);
            }}
          />
        </div>
        <div className="mb-3">
          <label htmlFor={`${id}-description`} className="form-label">
            Description (optional)
          </label>
          <textarea
            id={`${id}-description`}
            className="form-control"
            rows={3}
            maxLength={4000}
            value={fields.description ?? ""}
            onChange={(event) => {
              set("description", event.target.value);
            }}
          />
        </div>
        <div className="row g-3 mb-3">
          <div className="col-sm-6">
            <label htmlFor={`${id}-owner`} className="form-label">
              Owner's title or team (optional)
            </label>
            <input
              id={`${id}-owner`}
              className="form-control"
              maxLength={200}
              placeholder="Head of Engineering"
              value={fields.owner ?? ""}
              onChange={(event) => {
                set("owner", event.target.value);
              }}
            />
          </div>
          <div className="col-sm-6">
            <label htmlFor={`${id}-accountable`} className="form-label">
              Accountable person
            </label>
            <select
              id={`${id}-accountable`}
              className="form-select"
              aria-describedby={`${id}-accountable-hint`}
              value={fields.accountable_user_id === null ? "" : String(fields.accountable_user_id)}
              onChange={(event) => {
                set("accountable_user_id", event.target.value ? Number(event.target.value) : null);
              }}
            >
              <option value="">No one yet</option>
              {fields.accountable_user_id !== null &&
                !people.data?.some((person) => person.id === fields.accountable_user_id) && (
                  <option value={String(fields.accountable_user_id)}>
                    {accountableName ?? `user ${String(fields.accountable_user_id)}`}
                  </option>
                )}
              {(people.data ?? []).map((person) => (
                <option key={person.id} value={String(person.id)}>
                  {person.name}
                </option>
              ))}
            </select>
            <p id={`${id}-accountable-hint`} className="form-text">
              Asked to review this control.
            </p>
          </div>
          <div className="col-sm-6">
            <label htmlFor={`${id}-frequency`} className="form-label">
              Checked
            </label>
            <select
              id={`${id}-frequency`}
              className="form-select"
              value={fields.frequency ?? ""}
              onChange={(event) => {
                set("frequency", (event.target.value || null) as Frequency | null);
              }}
            >
              <option value="">Not set</option>
              {frequencies.map((frequency) => (
                <option key={frequency} value={frequency}>
                  {frequencyLabels[frequency]}
                </option>
              ))}
            </select>
          </div>
        </div>
        <div className="mb-3">
          <Picker
            label="Framework controls it maps to (optional)"
            hint="For reports and exports. They do not decide whether this control is met."
            search={searchFrameworkControls}
            selected={frameworks}
            onChange={setFrameworks}
            multiple
          />
        </div>
        <fieldset className="mb-3">
          <legend className="form-label fs-5">How it is met</legend>
          {(Object.keys(metLabels) as Met[]).map((choice) => (
            <label key={choice} className="form-check">
              <input
                type="radio"
                className="form-check-input"
                name={`${id}-met`}
                checked={met === choice}
                onChange={() => {
                  setMet(choice);
                }}
              />
              <span className="form-check-label">{metLabels[choice]}</span>
            </label>
          ))}
          <p className="form-text">{metHelp[met]}</p>
          {met === "rules" && (
            <div role="group" aria-label="Rules that decide it">
              {ruleTypes.map((type) => (
                <label key={type} className="form-check">
                  <input
                    type="checkbox"
                    className="form-check-input"
                    checked={fields.rule_types.includes(type)}
                    onChange={(event) => {
                      set(
                        "rule_types",
                        event.target.checked
                          ? [...fields.rule_types, type]
                          : fields.rule_types.filter((t) => t !== type),
                      );
                    }}
                  />
                  <span className="form-check-label">{ruleTypeLabel(type)}</span>
                </label>
              ))}
            </div>
          )}
          {met === "manual" && (
            <div className="mb-2">
              <label htmlFor={`${id}-evidence`} className="form-label">
                Where the evidence is
              </label>
              <input
                id={`${id}-evidence`}
                className="form-control"
                maxLength={MAX_EVIDENCE_REF}
                placeholder="Policy document, ticket or system of record"
                value={fields.evidence_ref ?? ""}
                onChange={(event) => {
                  set("evidence_ref", event.target.value);
                }}
              />
            </div>
          )}
          {met !== "rules" && (
            <div>
              <label htmlFor={`${id}-review`} className="form-label">
                Review by
              </label>
              <input
                id={`${id}-review`}
                type="date"
                className="form-control"
                max={latestReviewBy(new Date())}
                value={fields.review_by ?? ""}
                onChange={(event) => {
                  set("review_by", event.target.value || null);
                }}
              />
            </div>
          )}
        </fieldset>
        {controlId !== undefined && (
          <label className="form-check mb-3">
            <input
              type="checkbox"
              className="form-check-input"
              checked={fields.retired}
              onChange={(event) => {
                set("retired", event.target.checked);
              }}
            />
            <span className="form-check-label">Retire this control</span>
          </label>
        )}
        {needsWhy && (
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
              value={fields.justification ?? ""}
              onChange={(event) => {
                set("justification", event.target.value);
              }}
            />
            <p id={`${id}-why-help`} className="form-text">
              This changes what counts as met, so reviewers and auditors see why. Where review is
              required, someone else approves it before it counts.
            </p>
          </div>
        )}
        <SubmitButton busy={busy} reason={reason}>
          {controlId === undefined ? "Add control" : "Save"}
        </SubmitButton>
        {error && (
          <p role="alert" className="text-danger mt-3 mb-0">
            {error}
          </p>
        )}
      </form>
    </Dialog>
  );
}
