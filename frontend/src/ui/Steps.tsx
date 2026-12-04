import { Fragment, type ReactNode } from "react";

/**
 * Where a person is in a form of several steps. Earlier steps can be gone back to; later ones
 * are reached with the step's own Continue button, once its questions are answered.
 */
export function Steps({
  steps,
  current,
  onGo,
}: {
  steps: readonly string[];
  /** The index of the step shown. */
  current: number;
  onGo: (index: number) => void;
}) {
  return (
    <nav aria-label="Steps">
      <ol className="steps steps-counter mb-3">
        {steps.map((name, index) => (
          <li
            key={name}
            className={`step-item${index === current ? " active" : ""}`}
            aria-current={index === current ? "step" : undefined}
          >
            {index < current ? (
              <button
                type="button"
                className="btn btn-link p-0"
                onClick={() => {
                  onGo(index);
                }}
              >
                {name}
              </button>
            ) : (
              name
            )}
          </li>
        ))}
      </ol>
    </nav>
  );
}

/** What earlier steps decided, so a later step never hides an answer it depends on. */
export function StepSummary({ rows }: { rows: [string, ReactNode][] }) {
  if (rows.length === 0) return null;
  return (
    <dl className="row small mb-3 border-bottom pb-2">
      {rows.map(([term, value]) => (
        <Fragment key={term}>
          <dt className="col-4 text-secondary fw-normal">{term}</dt>
          <dd className="col-8 mb-1">{value}</dd>
        </Fragment>
      ))}
    </dl>
  );
}
