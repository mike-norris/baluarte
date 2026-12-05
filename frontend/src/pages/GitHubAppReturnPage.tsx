import { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router";

import {
  connectionName,
  convertGitHubApp,
  installGitHubApp,
  type Connection,
  type GitHubApp,
} from "../api/connections";
import { errorReasons } from "../api/send";
import { useAuth } from "../auth/context";
import { asApiError, Problems } from "../settings/parts";
import { Loading } from "../ui/Loading";
import { Notice } from "../ui/Notice";
import { PageHeader } from "../ui/PageHeader";

type Outcome =
  | { kind: "created"; app: GitHubApp }
  | { kind: "installed"; connection: Connection }
  | { kind: "failed"; problems: string[] };

/**
 * Where GitHub sends the browser back to (roadmap M22.3): with `code` and `state` once the App is
 * created, and with `installation_id` once it is installed. Each is sent to Baluarte once; the
 * code works only once and the installation is checked with GitHub.
 */
export function GitHubAppReturnPage() {
  const [params] = useSearchParams();
  const { session } = useAuth();
  const csrf = session.status === "signed_in" ? session.user.csrf_token : "";
  const [outcome, setOutcome] = useState<Outcome | null>(null);
  const sent = useRef(false);

  const code = params.get("code");
  const state = params.get("state");
  const raw = params.get("installation_id");
  const installation = raw && /^[1-9][0-9]*$/.test(raw) ? Number(raw) : null;
  const working =
    code && state
      ? "Collecting the App from GitHub…"
      : installation
        ? "Checking the installation with GitHub…"
        : null;

  useEffect(() => {
    if (sent.current || !csrf || !working) return;
    sent.current = true;
    const fail = (error: unknown) => {
      const apiError = asApiError(error);
      setOutcome({ kind: "failed", problems: [apiError.message, ...errorReasons(apiError)] });
    };
    if (code && state) {
      convertGitHubApp(code, state, csrf).then((app) => setOutcome({ kind: "created", app }), fail);
    } else if (installation) {
      installGitHubApp(installation, csrf).then(
        (connection) => setOutcome({ kind: "installed", connection }),
        fail,
      );
    }
  }, [code, state, installation, csrf, working]);

  return (
    <div className="stack-3">
      <PageHeader
        pretitle="Connections and inventory"
        title="GitHub App"
        subtitle="Creating and installing the App Baluarte reads GitHub with."
      />
      {outcome === null && working && <Loading label={working} />}
      {outcome?.kind === "created" && (
        <div className="card card-body stack-3">
          <Notice tone="success" role="status" title="App created">
            GitHub created {outcome.app.slug} for {outcome.app.organization}. Its private key is
            sealed in Baluarte and was never shown.
          </Notice>
          <p>
            Install it on {outcome.app.organization} to connect. On GitHub, choose the repositories
            it may read; it can only read.
          </p>
          <div>
            <a className="btn btn-primary" href={outcome.app.install_url}>
              Install on GitHub
            </a>
          </div>
        </div>
      )}
      {outcome?.kind === "installed" && (
        <Notice tone="success" role="status" title="Connected">
          {connectionName(outcome.connection)} is connected through the App. Collect it now on{" "}
          <Link to="/connections">Connections</Link>, or wait for its schedule.
        </Notice>
      )}
      {outcome?.kind === "failed" && (
        <div className="stack-3">
          <Problems messages={outcome.problems} />
          <p>
            Back to <Link to="/connections">Connections</Link>.
          </p>
        </div>
      )}
      {!working && (
        <Notice tone="info">
          GitHub sends you here after creating or installing the App. Start from{" "}
          <Link to="/connections">Connections</Link>.
        </Notice>
      )}
    </div>
  );
}
