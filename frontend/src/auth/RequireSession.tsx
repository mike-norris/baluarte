import { useEffect, useState } from "react";
import { Navigate, Outlet, useLocation } from "react-router";

import { getSetupStatus, type SetupState } from "../api/setup";
import { useEnvironment } from "../components/SandboxBanner";
import { useAuth } from "./context";
import { signInHref } from "./session";

const buttonClass = "btn btn-primary";

/**
 * Without a session, whether Baluarte still needs installing. Any failure counts as complete, so
 * the usual sign-in prompt is shown rather than the setup wizard.
 */
function useSetupState(check: boolean): SetupState | "checking" {
  const [state, setState] = useState<SetupState | null>(null);

  useEffect(() => {
    if (!check) return;
    const controller = new AbortController();
    getSetupStatus(controller.signal).then(
      (status) => {
        setState(status.state);
      },
      () => {
        if (!controller.signal.aborted) setState("complete");
      },
    );
    return () => {
      controller.abort();
    };
  }, [check]);

  return state ?? "checking";
}

/** Renders child routes only with a session; otherwise explains why and offers sign-in. */
export function RequireSession() {
  const { session, refresh } = useAuth();
  const location = useLocation();
  const setup = useSetupState(
    session.status === "signed_out" || session.status === "not_configured",
  );
  const environment = useEnvironment();

  // The sandbox has no identity provider and no setup: people choose a persona instead.
  if (
    (session.status === "signed_out" || session.status === "not_configured") &&
    environment === "sandbox"
  ) {
    return <Navigate to="/sign-in" replace />;
  }
  if (
    (session.status === "signed_out" || session.status === "not_configured") &&
    setup !== "complete"
  ) {
    if (setup !== "checking") return <Navigate to="/setup" replace />;
    return (
      <p role="status" className="text-secondary">
        Checking your session…
      </p>
    );
  }

  switch (session.status) {
    case "signed_in":
      return <Outlet />;
    case "loading":
      return (
        <p role="status" className="text-secondary">
          Checking your session…
        </p>
      );
    case "signed_out":
      return (
        <section aria-labelledby="page-title">
          <h1 id="page-title" className="page-title">
            Sign in to Baluarte
          </h1>
          <p className="mt-2 text-secondary">
            Use your organization&apos;s single sign-on account to continue.
          </p>
          <a
            href={signInHref(location.pathname + location.search)}
            className={`mt-6 ${buttonClass}`}
          >
            Sign in
          </a>
        </section>
      );
    case "not_configured":
      return (
        <section aria-labelledby="page-title">
          <h1 id="page-title" className="page-title">
            Sign-in is not configured
          </h1>
          <p className="mt-2 text-secondary">
            An administrator needs to configure the OIDC identity provider before anyone can sign
            in.
          </p>
        </section>
      );
    case "error":
      return (
        <section aria-labelledby="page-title">
          <h1 id="page-title" className="page-title">
            Baluarte is unavailable
          </h1>
          <p className="mt-2 text-secondary">The API could not be reached.</p>
          <button type="button" onClick={() => void refresh()} className={`mt-6 ${buttonClass}`}>
            Try again
          </button>
        </section>
      );
  }
}
