import { listDashboardDefinitions, type DashboardName } from "../api/dashboards";
import { listReports } from "../api/reporting";
import { useEffect, useState } from "react";

/** Loads once, without the session context, so a topic renders wherever help is shown. */
function useOnce<T>(load: (signal: AbortSignal) => Promise<T>): { data?: T; error?: unknown } {
  const [state, setState] = useState<{ data?: T; error?: unknown }>({});
  useEffect(() => {
    const controller = new AbortController();
    load(controller.signal).then(
      (data) => {
        setState({ data });
      },
      (error: unknown) => {
        if (!controller.signal.aborted) setState({ error });
      },
    );
    return () => {
      controller.abort();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- loads once per mount
  }, []);
  return state;
}

function Unavailable() {
  return (
    <p className="text-secondary">
      The definitions load from Baluarte itself; they are shown to those who may use this view.
    </p>
  );
}

/** A report's definition as the API states it: measures with formulas, the dimensions it groups
 * by, its sources, known limitations and presets. */
export function ReportDefinition({ reportKey }: { reportKey: string }) {
  const found = useOnce(listReports);
  const definition = found.data?.find((d) => d.key === reportKey);
  if (found.error || (found.data && !definition)) return <Unavailable />;
  if (!definition) return <p className="text-secondary">Loading the definition…</p>;
  return (
    <div className="stack-2">
      <h3 className="h4">Measures</h3>
      <dl>
        {definition.measures.map((m) => (
          <div key={m.key}>
            <dt>{m.label}</dt>
            <dd>{m.formula}</dd>
          </div>
        ))}
      </dl>
      <h3 className="h4">Groups by</h3>
      <dl>
        {definition.dimensions.map((d) => (
          <div key={d.key}>
            <dt>{d.label}</dt>
            <dd>{d.description}</dd>
          </div>
        ))}
      </dl>
      <h3 className="h4">Sources</h3>
      <ul>
        {definition.sources.map((s) => (
          <li key={s}>{s}</li>
        ))}
      </ul>
      <h3 className="h4">Known limitations</h3>
      <ul>
        {definition.limitations.map((s) => (
          <li key={s}>{s}</li>
        ))}
      </ul>
      {definition.presets.length > 0 && (
        <>
          <h3 className="h4">Presets</h3>
          <ul>
            {definition.presets.map((p) => (
              <li key={p.key}>{p.title}</li>
            ))}
          </ul>
        </>
      )}
    </div>
  );
}

/** A dashboard's figures and how each is calculated, as the API states them. */
export function DashboardDefinition({ name }: { name: DashboardName }) {
  const found = useOnce(listDashboardDefinitions);
  const definition = found.data?.find((d) => d.name === name);
  if (found.error || (found.data && !definition)) return <Unavailable />;
  if (!definition) return <p className="text-secondary">Loading the definitions…</p>;
  return (
    <dl>
      {definition.metrics.map((m) => (
        <div key={m.key}>
          <dt>{m.label}</dt>
          <dd>{m.formula}</dd>
        </div>
      ))}
    </dl>
  );
}
