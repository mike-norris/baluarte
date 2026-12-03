import { useEffect, useState } from "react";
import { Navigate, useNavigate, useSearchParams } from "react-router";

import { getSandbox, signInAs, type SandboxInfo } from "../api/sandbox";
import { useAuth } from "../auth/context";
import { signInHref } from "../auth/session";
import { useEnvironment } from "../components/SandboxBanner";

/** Messages for the error codes the API's sign-in callback redirects with. */
export const signInErrors: Record<string, string> = {
  expired: "Your sign-in attempt expired or was started in another browser. Please try again.",
  provider_denied: "The identity provider did not complete sign-in.",
  provider_unavailable: "The identity provider could not be reached. Try again later.",
  not_authorized:
    "Your account is not in a group that has access to Baluarte. Ask an administrator for access.",
  sign_in_failed: "Sign-in could not be completed. Try again, or contact an administrator.",
  mfa_required:
    "Baluarte requires multi-factor authentication, and the identity provider did not confirm a second factor. Sign in again and complete the second step, or ask an administrator to require MFA in the provider.",
};

const fallbackError = signInErrors.sign_in_failed;

export function SignInPage() {
  const { session } = useAuth();
  const [params] = useSearchParams();
  const code = params.get("error");
  const environment = useEnvironment();

  if (session.status === "signed_in" && !code) {
    return <Navigate to="/" replace />;
  }
  if (environment === "sandbox") return <SandboxSignIn />;
  // Until the environment is known, offer no sign-in: the sandbox has no identity provider.
  if (environment === null) {
    return (
      <p role="status" className="container container-tight py-4 text-secondary">
        Loading…
      </p>
    );
  }

  return (
    <section aria-labelledby="page-title" className="container container-tight py-4">
      <div className="card card-md">
        <div className="card-body">
          <h1 id="page-title" className="h2 text-center mb-3">
            Sign in to Baluarte
          </h1>
          {code && (
            <p role="alert" className="alert alert-danger text-body mt-3">
              {signInErrors[code] ?? fallbackError}
            </p>
          )}
          {session.status === "not_configured" ? (
            <p className="mt-3 text-secondary">Sign-in is not configured.</p>
          ) : (
            <a href={signInHref("/")} className="btn btn-primary w-100 mt-3">
              Sign in
            </a>
          )}
        </div>
      </div>
    </section>
  );
}

/** The sandbox's sign-in (docs/SANDBOX.md): choose a fictional person, one per role. */
function SandboxSignIn() {
  const { refresh } = useAuth();
  const navigate = useNavigate();
  const [info, setInfo] = useState<SandboxInfo | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    getSandbox().then(
      (found) => {
        if (live) setInfo(found);
      },
      () => {
        if (live) setError("The sandbox's people could not be loaded.");
      },
    );
    return () => {
      live = false;
    };
  }, []);

  async function choose(key: string) {
    setBusy(key);
    setError(null);
    try {
      await signInAs(key);
      await refresh();
      void navigate("/", { replace: true });
    } catch {
      setError("Sign-in did not work. Try again.");
      setBusy(null);
    }
  }

  return (
    <section aria-labelledby="page-title" className="container container-narrow py-4">
      <h1 id="page-title" className="h2 mb-1">
        Sign in to the sandbox
      </h1>
      <p className="text-secondary">
        Everyone here is fictional. Choose a person to see Baluarte as their role does; you can sign
        out and choose someone else at any time.
      </p>
      {error && (
        <p role="alert" className="alert alert-danger text-body">
          {error}
        </p>
      )}
      {info === null && !error && <p className="text-secondary">Loading…</p>}
      {info && (
        <ul className="list-unstyled row row-cards" aria-label="Sandbox people">
          {info.personas.map((persona) => (
            <li key={persona.key} className="col-12 col-md-6">
              <div className="card h-100">
                <div className="card-body d-flex flex-column">
                  <h2 className="card-title h3 mb-1">{persona.name}</h2>
                  <p className="text-secondary mb-2">{persona.title}</p>
                  <p className="mb-3 flex-grow-1">{persona.description}</p>
                  <button
                    type="button"
                    className="btn btn-primary"
                    disabled={busy !== null}
                    onClick={() => void choose(persona.key)}
                  >
                    {busy === persona.key ? "Signing in…" : `Sign in as ${persona.name}`}
                  </button>
                </div>
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
