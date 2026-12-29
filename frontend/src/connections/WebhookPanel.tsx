import { useState, type ReactNode } from "react";

import {
  readWebhook,
  removeRelay,
  removeWebhook,
  setRelay,
  setWebhook,
  testRelay,
  type WebhookDelivery,
  type WebhookRelay,
  type WebhookRelaySet,
  type WebhookRelayTest,
  type WebhookSecret,
} from "../api/connections";
import { errorReasons } from "../api/send";
import { useLoad } from "../api/useLoad";
import { ErrorMessage } from "../components/ErrorMessage";
import { asApiError, Problems } from "../settings/parts";
import { formatTime } from "../time";
import { Badge, type Tone } from "../ui/Badge";
import { Notice } from "../ui/Notice";
import { stateLabel } from "../ui/stateLabel";
import { ACTION_ICONS } from "../ui/icons";
import { Icon } from "../ui/Icon";

const statusTones: Record<WebhookDelivery["status"], Tone> = {
  queued: "info",
  processed: "success",
  ignored: "secondary",
  failed: "danger",
};

type Route = "direct" | "relay";
type Provider = "github" | "bitbucket";

type Words = { name: string; events: string; turnOn: string; check: ReactNode };

const WORDS: Record<Provider, Words> = {
  github: {
    name: "GitHub",
    events: "pull requests, reviews, workflow runs, deployments and setting changes",
    turnOn: "the GitHub App's settings, or the organization's",
    check: (
      <>
        add a label to any repository on GitHub (<em>Issues</em>, then <em>Labels</em>, then{" "}
        <em>New label</em>)
      </>
    ),
  },
  bitbucket: {
    name: "Bitbucket",
    events: "pushes, merged and approved pull requests, build statuses and repository changes",
    turnOn:
      "each repository's settings, then Webhooks, then Add webhook; on the Free plan a webhook belongs to one repository",
    check: <>push a commit to a repository that has the webhook</>,
  },
};

/**
 * A GitHub or Bitbucket connection's signed webhook (roadmap M13.4b, M31.5): set up or rotate the
 * secret, shown once, and the latest deliveries. The provider reaches Baluarte directly, or, on a
 * private network, through a relay Baluarte pulls from (M22.5). Scheduled collection goes on
 * either way.
 */
export function WebhookPanel({
  connectionId,
  csrf,
  provider = "github",
}: {
  connectionId: number;
  csrf: string;
  provider?: Provider;
}) {
  const words = WORDS[provider];
  const loaded = useLoad(`webhook:${String(connectionId)}`, (signal) =>
    readWebhook(connectionId, signal),
  );
  const [shown, setShown] = useState<WebhookSecret | null>(null);
  const [token, setToken] = useState<WebhookRelaySet | null>(null);
  const [tested, setTested] = useState<WebhookRelayTest | null>(null);
  const [chosen, setChosen] = useState<Route | null>(null);
  const [problems, setProblems] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);

  async function act(run: () => Promise<void>) {
    setBusy(true);
    setProblems([]);
    try {
      await run();
      loaded.retry();
    } catch (error) {
      const apiError = asApiError(error);
      setProblems([apiError.message, ...errorReasons(apiError)]);
    } finally {
      setBusy(false);
    }
  }

  const webhook = loaded.data;
  const relay = webhook?.relay ?? null;
  const route: Route = chosen ?? (relay ? "relay" : "direct");
  // Where the provider sends deliveries: the relay's address, or Baluarte's own.
  const payloadUrl = route === "relay" && relay ? relay.url : webhook?.url;
  return (
    <section aria-label="Webhook" className="border rounded p-3 stack-2">
      <div className="d-flex flex-wrap align-items-center gap-2">
        <h3 className="fw-semibold mb-0">Webhook</h3>
        {webhook && (
          <Badge tone={webhook.configured ? "success" : "secondary"}>
            {webhook.configured ? "Set up" : "Not set up"}
          </Badge>
        )}
      </div>
      <p className="small text-secondary mb-0">
        With a webhook, {words.name} tells Baluarte about {words.events} as they happen, so evidence
        arrives in minutes instead of at the next scheduled collection.
      </p>
      {loaded.error && <ErrorMessage error={loaded.error} retry={loaded.retry} />}
      <Problems messages={problems} />
      {webhook && (
        <fieldset className="stack-1">
          <legend className="fw-medium fs-6 mb-1">How {words.name} reaches Baluarte</legend>
          <div className="form-check">
            <input
              className="form-check-input"
              type="radio"
              name={`route-${String(connectionId)}`}
              id={`route-direct-${String(connectionId)}`}
              checked={route === "direct"}
              disabled={busy || relay !== null}
              onChange={() => setChosen("direct")}
            />
            <label className="form-check-label" htmlFor={`route-direct-${String(connectionId)}`}>
              Directly: Baluarte has an address {words.name} can reach from the internet
            </label>
          </div>
          <div className="form-check">
            <input
              className="form-check-input"
              type="radio"
              name={`route-${String(connectionId)}`}
              id={`route-relay-${String(connectionId)}`}
              checked={route === "relay"}
              disabled={busy}
              onChange={() => setChosen("relay")}
            />
            <label className="form-check-label" htmlFor={`route-relay-${String(connectionId)}`}>
              Through a relay: Baluarte is on a private network (recommended there)
            </label>
          </div>
        </fieldset>
      )}
      {webhook && route === "relay" && (
        <RelaySection
          words={words}
          relay={relay}
          busy={busy}
          token={token}
          tested={tested}
          onSave={(url, newToken) =>
            void act(async () => {
              setTested(null);
              const saved = await setRelay(connectionId, url, newToken, csrf);
              setToken(saved.pull_token ? saved : null);
            })
          }
          onTest={() =>
            void act(async () => {
              setTested(await testRelay(connectionId, csrf));
            })
          }
          onRemove={() =>
            void act(async () => {
              await removeRelay(connectionId, csrf);
              setToken(null);
              setTested(null);
              setChosen("direct");
            })
          }
        />
      )}
      {shown && (
        <Notice tone="warning" role="status" title="Copy the secret now">
          <p>
            On {words.name}, turn on the webhook ({words.turnOn}) with this URL and secret
            {provider === "github" && (
              <>
                , content type <code>application/json</code>,
              </>
            )}{" "}
            and these events. The secret is not shown again.
          </p>
          <dl className="mb-0">
            <dt>Payload URL</dt>
            <dd>
              <code className="text-break">
                {route === "relay" && relay ? relay.url : shown.url}
              </code>
            </dd>
            <dt>Secret</dt>
            <dd>
              <code className="text-break">{shown.secret}</code>
            </dd>
            <dt>Events</dt>
            <dd>{shown.events.join(", ")}</dd>
          </dl>
        </Notice>
      )}
      {webhook && !shown && webhook.configured && payloadUrl && (
        <p className="small mb-0">
          Payload URL on {words.name}: <code className="text-break">{payloadUrl}</code>
        </p>
      )}
      <div className="d-flex flex-wrap gap-2">
        <button
          type="button"
          className="btn"
          disabled={busy || !webhook}
          onClick={() =>
            void act(async () => {
              setShown(await setWebhook(connectionId, csrf));
            })
          }
        >
          {webhook?.configured ? "Rotate secret" : "Set up webhook"}
        </button>
        {webhook?.configured && (
          <button
            type="button"
            className="btn"
            disabled={busy}
            onClick={() =>
              void act(async () => {
                await removeWebhook(connectionId, csrf);
                setShown(null);
              })
            }
          >
            Turn off
          </button>
        )}
      </div>
      {webhook && webhook.deliveries.length > 0 && (
        <div className="table-responsive">
          <table className="table table-sm mb-0">
            <caption className="small">Latest deliveries</caption>
            <thead>
              <tr>
                <th scope="col">Received</th>
                <th scope="col">Event</th>
                <th scope="col">Via</th>
                <th scope="col">Status</th>
              </tr>
            </thead>
            <tbody>
              {webhook.deliveries.map((delivery) => (
                <tr key={delivery.delivery_id}>
                  <td>{formatTime(delivery.received_at)}</td>
                  <td>
                    {delivery.event}
                    {delivery.action ? ` (${delivery.action})` : ""}
                  </td>
                  <td>{delivery.via === "relay" ? "Relay" : "Direct"}</td>
                  <td>
                    <Badge tone={statusTones[delivery.status]}>{stateLabel(delivery.status)}</Badge>
                    {delivery.error && (
                      <div className="small text-secondary text-break">{delivery.error}</div>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

function RelaySection({
  words,
  relay,
  busy,
  token,
  tested,
  onSave,
  onTest,
  onRemove,
}: {
  words: Words;
  relay: WebhookRelay | null;
  busy: boolean;
  token: WebhookRelaySet | null;
  tested: WebhookRelayTest | null;
  onSave: (url: string, newToken: boolean) => void;
  onTest: () => void;
  onRemove: () => void;
}) {
  const [url, setUrl] = useState(relay?.url ?? "");
  return (
    <div className="stack-2">
      <p className="small text-secondary mb-0">
        {words.name} sends each delivery to a small relay on the internet, which keeps it until
        Baluarte collects it from inside your network every few seconds. Nothing inbound is opened,
        and Baluarte still checks {words.name}&apos;s signature on every delivery. Help,
        Connections, has the step-by-step guide for a relay on Supabase.
      </p>
      <form
        className="d-flex flex-wrap align-items-end gap-2"
        onSubmit={(event) => {
          event.preventDefault();
          onSave(url, false);
        }}
      >
        <label className="fw-medium flex-grow-1">
          Relay address
          <input
            name="relay_url"
            type="url"
            required
            value={url}
            onChange={(event) => setUrl(event.target.value)}
            placeholder="https://<project>.supabase.co/functions/v1/baluarte-relay"
            className="form-control mt-1"
          />
        </label>
        <button type="submit" className="btn" disabled={busy || url.trim() === ""}>
          {relay ? "Save address" : "Use this relay"}
        </button>
      </form>
      {token?.pull_token && (
        <Notice tone="warning" role="status" title="Copy the pull token now">
          <p>
            Give the relay this pull token (on Supabase, the Edge Function secret{" "}
            <code>PULL_TOKEN</code>, or <code>PULL_TOKEN_&lt;NAME&gt;</code> for a second relay in
            the same project). It is not shown again.
          </p>
          <code className="text-break">{token.pull_token}</code>
        </Notice>
      )}
      {tested && (
        <Notice tone={tested.ok ? "success" : "danger"} role="status">
          {tested.ok
            ? `The relay answered${tested.waiting !== null ? ` with ${String(tested.waiting)} waiting` : ""}.`
            : `The relay could not be pulled: ${tested.error ?? "unknown reason"}.`}
        </Notice>
      )}
      {relay && (
        <>
          <dl className="row small mb-0">
            <dt className="col-sm-4">Last pulled</dt>
            <dd className="col-sm-8">
              {relay.last_pulled_at ? formatTime(relay.last_pulled_at) : "Not yet"}
            </dd>
            <dt className="col-sm-4">Last success</dt>
            <dd className="col-sm-8">
              {relay.last_success_at ? formatTime(relay.last_success_at) : "Not yet"}
            </dd>
            <dt className="col-sm-4">Waiting at the relay</dt>
            <dd className="col-sm-8">{relay.waiting ?? "Not known"}</dd>
            <dt className="col-sm-4">Collected</dt>
            <dd className="col-sm-8">
              {relay.pulled} accepted, {relay.refused} refused
            </dd>
            {relay.last_refusal && (
              <>
                <dt className="col-sm-4">Latest refused</dt>
                <dd className="col-sm-8">
                  {relay.last_refused_at && `${formatTime(relay.last_refused_at)}: `}
                  {relay.last_refusal}
                </dd>
              </>
            )}
          </dl>
          {relay.last_error && (
            <Notice tone="danger" role="status" title="The last pull failed">
              {relay.last_error}
            </Notice>
          )}
          <p className="text-secondary">
            <strong>Test relay</strong> checks that Baluarte can reach the relay. To check the whole
            path from {words.name}, {words.check}. It appears under <em>Latest deliveries</em>{" "}
            within a few seconds.
          </p>
          <div className="d-flex flex-wrap gap-2">
            <button type="button" className="btn" disabled={busy} onClick={onTest}>
              Test relay
            </button>
            <button
              type="button"
              className="btn"
              disabled={busy}
              onClick={() => onSave(relay.url, true)}
            >
              <Icon icon={ACTION_ICONS.new} size="md" inButton />
              New pull token
            </button>
            <button type="button" className="btn" disabled={busy} onClick={onRemove}>
              Stop using the relay
            </button>
          </div>
        </>
      )}
    </div>
  );
}
