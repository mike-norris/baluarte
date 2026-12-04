import { useId, useState, type ReactNode } from "react";

/**
 * A form's submit button, named for what it does ("Add the rate", "Submit for approval"). While
 * ``reason`` says what is missing, the button is disabled and the reason is shown beside it, so a
 * greyed button never leaves a person guessing.
 */
export function SubmitButton({
  children,
  reason,
  busy = false,
  primary = true,
}: {
  children: ReactNode;
  /** What must happen before the form can be sent, or null when it is complete. */
  reason: string | null;
  busy?: boolean;
  primary?: boolean;
}) {
  const id = useId();
  return (
    <div className="d-flex flex-wrap align-items-center gap-2">
      <button
        type="submit"
        className={primary ? "btn btn-primary" : "btn"}
        disabled={busy || reason !== null}
        aria-describedby={reason ? id : undefined}
      >
        {children}
      </button>
      {reason && (
        <span id={id} className="small text-secondary">
          {reason}
        </span>
      )}
    </div>
  );
}

/** The first reason in the list whose condition holds, or null when none does. */
export function firstReason(checks: [boolean, string][]): string | null {
  return checks.find(([missing]) => missing)?.[1] ?? null;
}

/**
 * Options most people leave alone, folded under "More options" and closed by default. The count
 * of those already set shows on the toggle, so nothing set is ever hidden without a sign.
 */
export function MoreOptions({
  set,
  children,
  label = "More options",
}: {
  set: number;
  children: ReactNode;
  /** What the toggle offers, when the folded part is one thing rather than several options. */
  label?: string;
}) {
  const [open, setOpen] = useState(false);
  const id = useId();
  return (
    <div>
      <button
        type="button"
        className="btn btn-link px-0"
        aria-expanded={open}
        aria-controls={id}
        onClick={() => {
          setOpen((value) => !value);
        }}
      >
        {open && label === "More options" ? "Fewer options" : label}
        {set > 0 && ` (${String(set)} set)`}
      </button>
      <div id={id} hidden={!open} className="stack-3 mt-2">
        {children}
      </div>
    </div>
  );
}
