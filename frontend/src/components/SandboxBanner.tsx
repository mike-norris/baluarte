import { IconBox } from "@tabler/icons-react";
import { useEffect, useState } from "react";

import { type Environment, loadEnvironment } from "../api/sandbox";

const TITLE_PREFIX = "[Sandbox] ";

/** The deployment's environment, or null until the API has said. In the sandbox it also marks
 * the browser title, so a sandbox tab is never mistaken for a live one. */
export function useEnvironment(): Environment | null {
  const [environment, setEnvironment] = useState<Environment | null>(null);
  useEffect(() => {
    let live = true;
    void loadEnvironment().then((found) => {
      if (!live) return;
      setEnvironment(found);
      if (found === "sandbox" && !document.title.startsWith(TITLE_PREFIX.trim())) {
        document.title = TITLE_PREFIX + document.title;
      }
    });
    return () => {
      live = false;
    };
  }, []);
  return environment;
}

/** Whether this deployment is the sandbox; false until the API has said so. */
export function useSandbox(): boolean {
  return useEnvironment() === "sandbox";
}

/**
 * Shown on every page of the sandbox (docs/SANDBOX.md): everything in it is fictional, and it is
 * not connected to any provider, so nothing here is evidence of anything.
 */
export function SandboxBanner() {
  return (
    <div role="status" className="bg-orange text-orange-fg small py-1">
      <div className="container-fluid d-flex align-items-start gap-2">
        <IconBox size={16} className="flex-shrink-0 mt-1" aria-hidden="true" />
        <p className="mb-0">
          <strong>Sandbox.</strong> Fictional data, not connected to any provider.{" "}
          <span className="d-none d-md-inline">
            Connections, provider writes and notifications are switched off, and every export says
            it comes from the sandbox.
          </span>
        </p>
      </div>
    </div>
  );
}
