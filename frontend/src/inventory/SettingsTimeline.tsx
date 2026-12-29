import { getSettingsTimeline, type SettingChange, type SettingDelivery } from "../api/timeline";
import { useLoad } from "../api/useLoad";
import type { Provider } from "../api/workspace";
import { ErrorMessage } from "../components/ErrorMessage";
import { cardClass } from "../settings/parts";
import { formatTime } from "../time";

const WHO: Record<Provider, string> = {
  gitlab:
    "Who made a change isn't recorded here; GitLab's audit events show it on Premium and Ultimate.",
  github:
    "Who made a change isn't known: GitHub's organization audit log needs Enterprise, so Baluarte can't read it.",
  bitbucket: "Who made a change isn't known: Bitbucket's free plan has no audit log.",
};

function deliveryText(delivery: SettingDelivery): string {
  const action = delivery.action ? ` (${delivery.action})` : "";
  return `${delivery.event}${action} at ${formatTime(delivery.received_at)}`;
}

function Value({ value }: { value: string | null }) {
  return value ?? <span className="text-secondary">not there</span>;
}

function Change({ change }: { change: SettingChange }) {
  return (
    <li className="list-group-item">
      <p className="mb-1">
        <code>{change.source}</code>
      </p>
      <p className="text-secondary mb-2">
        {`Changed after ${formatTime(change.last_seen_at)} and by ${formatTime(change.seen_at)}.`}
        {change.deliveries.length > 0 &&
          ` Webhook deliveries in between: ${change.deliveries.map(deliveryText).join("; ")}.`}
      </p>
      <div className="table-responsive">
        <table className="table table-sm mb-1">
          <thead>
            <tr>
              <th scope="col">Setting</th>
              <th scope="col">Before</th>
              <th scope="col">After</th>
            </tr>
          </thead>
          <tbody>
            {change.differences.map((d) => (
              <tr key={d.path}>
                <td>
                  <code>{d.path}</code>
                </td>
                <td>
                  <Value value={d.before} />
                </td>
                <td>
                  <Value value={d.after} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {change.more > 0 && (
        <p className="text-secondary mb-1">{`And ${String(change.more)} more.`}</p>
      )}
      <p className="small text-secondary mb-0">
        {`Observations ${String(change.before_id)} and ${String(change.after_id)}.`}
      </p>
    </li>
  );
}

/** What changed in a project's settings between collections, and when. */
export function SettingsTimeline({ gitlabId, provider }: { gitlabId: number; provider: Provider }) {
  const loaded = useLoad(`settings-timeline:${String(gitlabId)}`, (signal) =>
    getSettingsTimeline(gitlabId, signal),
  );
  let body;
  if (loaded.error) body = <ErrorMessage error={loaded.error} retry={loaded.retry} />;
  else if (!loaded.data) body = <p className="text-secondary">Loading changes…</p>;
  else if (loaded.data.items.length === 0)
    body = <p className="text-secondary">No setting has changed since Baluarte first read it.</p>;
  else
    body = (
      <ul className="list-group list-group-flush">
        {loaded.data.items.map((change) => (
          <Change key={change.after_id} change={change} />
        ))}
      </ul>
    );
  return (
    <section aria-labelledby="settings-timeline" className={cardClass}>
      <h2 id="settings-timeline" className="card-title">
        Settings changes
      </h2>
      <p className="text-secondary">{WHO[provider]}</p>
      {body}
    </section>
  );
}
