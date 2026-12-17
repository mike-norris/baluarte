import { IconBrandGithub } from "@tabler/icons-react";
import { useEffect, useId, useState, type FormEvent } from "react";
import { Navigate, useNavigate, useSearchParams } from "react-router";

import { ApiError } from "../api/client";
import { getSignInMethods, signInLocally, type SignInMethods } from "../api/localAuth";
import { getSandbox, signInAs, type SandboxInfo } from "../api/sandbox";
import { useAuth } from "../auth/context";
import { localPath, signInHref } from "../auth/session";
import { useEnvironment } from "../components/SandboxBanner";
import { chooseView, homeViews, viewsFor } from "../home/views";

/** The home these roles land on after sign-in. */
function landing(roles: readonly string[]): string {
  const view = chooseView(viewsFor(roles), null, null);
  return homeViews.find((entry) => entry.id === view)?.label ?? "Home";
}

/** Messages for the error codes the API's sign-in callback redirects with. */
export const signInErrors: Record<string, string> = {
  expired: "Your sign-in attempt expired or was started in another browser. Please try again.",
  provider_denied: "The identity provider did not complete sign-in.",
  provider_unavailable: "The identity provider could not be reached. Try again later.",
  not_authorized:
    "Your account is not in a group or team that has access to Baluarte. Ask an administrator for access.",
  sign_in_failed: "Sign-in could not be completed. Try again, or contact an administrator.",
  mfa_required:
    "Baluarte requires multi-factor authentication, and the identity provider did not confirm a second factor. Sign in again and complete the second step, or ask an administrator to require MFA in the provider.",
};

const fallbackError = signInErrors.sign_in_failed;

/** The methods this deployment offers; null while loading, and on failure single sign-on. */
function useSignInMethods(skip: boolean): SignInMethods | null {
  const [methods, setMethods] = useState<SignInMethods | null>(null);
  useEffect(() => {
    if (skip) return;
    const controller = new AbortController();
    getSignInMethods(controller.signal).then(setMethods, () => {
      if (!controller.signal.aborted) setMethods({ provider: true, local: false });
    });
    return () => controller.abort();
  }, [skip]);
  return methods;
}

export function SignInPage() {
  const { session } = useAuth();
  const [params] = useSearchParams();
  const code = params.get("error");
  const returnTo = localPath(params.get("return_to"));
  const environment = useEnvironment();
  const methods = useSignInMethods(environment !== "live");

  if (session.status === "signed_in" && !code) {
    return <Navigate to={returnTo} replace />;
  }
  if (environment === "sandbox") return <SandboxSignIn />;
  // Until the environment is known, offer no sign-in: the sandbox has no identity provider.
  if (environment === null || methods === null) {
    return (
      <p role="status" className="container container-tight py-4 text-secondary">
        Loading…
      </p>
    );
  }

  const redirects: ["provider" | "github", string][] = [];
  if (methods.provider) redirects.push(["provider", "Sign in with single sign-on"]);
  if (methods.github) redirects.push(["github", "Sign in with GitHub"]);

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
          {methods.local && <LocalSignIn returnTo={returnTo} />}
          {methods.local && redirects.length > 0 && (
            <div className="hr-text" aria-hidden="true">
              or
            </div>
          )}
          {redirects.map(([via, label], index) => (
            <a
              key={via}
              href={signInHref(returnTo, via)}
              className={`btn w-100 ${methods.local || index > 0 ? "mt-2" : "btn-primary mt-3"}`}
            >
              {via === "github" && (
                <IconBrandGithub size={18} className="me-2" aria-hidden="true" />
              )}
              {label}
            </a>
          ))}
          {!methods.local && redirects.length === 0 && (
            <p className="mt-3 text-secondary">Sign-in is not configured.</p>
          )}
        </div>
      </div>
    </section>
  );
}

/** A local account's username and password (docs/SIGN_IN.md). */
function LocalSignIn({ returnTo }: { returnTo: string }) {
  const id = useId();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [failure, setFailure] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const name = username.trim();
    if (!name || !password) {
      setFailure("Enter your username and password.");
      return;
    }
    setBusy(true);
    setFailure(null);
    try {
      // A full load, so the new session is read afresh.
      window.location.assign(await signInLocally(name, password, returnTo));
    } catch (error) {
      setFailure(error instanceof ApiError ? error.message : "Sign-in did not work. Try again.");
      setPassword("");
      setBusy(false);
    }
  }

  return (
    <form className="stack-3" onSubmit={(event) => void submit(event)} noValidate>
      {failure && (
        <p role="alert" className="alert alert-danger text-body mb-0">
          {failure}
        </p>
      )}
      <div>
        <label htmlFor={`${id}-username`} className="form-label">
          Username
        </label>
        <input
          id={`${id}-username`}
          className="form-control"
          autoComplete="username"
          autoCapitalize="none"
          spellCheck={false}
          value={username}
          onChange={(event) => setUsername(event.target.value)}
          required
        />
      </div>
      <div>
        <label htmlFor={`${id}-password`} className="form-label">
          Password
        </label>
        <input
          id={`${id}-password`}
          type="password"
          className="form-control"
          autoComplete="current-password"
          value={password}
          onChange={(event) => setPassword(event.target.value)}
          required
        />
      </div>
      <button type="submit" className="btn btn-primary w-100" disabled={busy}>
        {busy ? "Signing in…" : "Sign in"}
      </button>
    </form>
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
                  <p className="mb-2 flex-grow-1">{persona.description}</p>
                  <p className="text-secondary small mb-3">
                    {`You'll land on: ${landing(persona.roles)}`}
                  </p>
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
