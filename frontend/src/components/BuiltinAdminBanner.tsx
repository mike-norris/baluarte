import { IconAlertTriangle } from "@tabler/icons-react";
import { Link } from "react-router";

/**
 * Shown to administrators while the built-in admin account can sign in (docs/SIGN_IN.md): a
 * shared account with a well-known username, which the compliance profile also flags.
 */
export function BuiltinAdminBanner() {
  return (
    <div role="status" className="bg-yellow text-yellow-fg small py-1">
      <div className="container-fluid d-flex align-items-start gap-2">
        <IconAlertTriangle size={16} className="flex-shrink-0 mt-1" aria-hidden="true" />
        <p className="mb-0">
          <strong>The built-in admin account is enabled.</strong>{" "}
          <span className="d-none d-md-inline">
            Give each administrator their own account, then disable or delete admin.{" "}
          </span>
          <Link to="/accounts" className="text-reset text-decoration-underline">
            Manage accounts
          </Link>
        </p>
      </div>
    </div>
  );
}
