import { Navigate, Outlet, useLocation } from "react-router";

import { useAuth } from "./context";
import { signInPage } from "./session";

/** Renders child routes only with a session; otherwise sends the person to sign in. */
export function RequireSession() {
  const { session, refresh } = useAuth();
  const location = useLocation();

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
      return <Navigate to={signInPage(location.pathname + location.search)} replace />;
    case "not_configured":
      return (
        <section aria-labelledby="page-title">
          <h1 id="page-title" className="page-title">
            Baluarte is not configured
          </h1>
          <p className="mt-2 text-secondary">
            The API has no database to work with. An administrator needs to check the deployment.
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
          <button type="button" onClick={() => void refresh()} className="mt-6 btn btn-primary">
            Try again
          </button>
        </section>
      );
  }
}
