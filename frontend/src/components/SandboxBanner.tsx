import { IconBox } from "@tabler/icons-react";
import { useEffect, useState } from "react";

import { type Environment, loadEnvironment } from "../api/sandbox";
import { Icon } from "../ui/Icon";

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
 * Shown in the header of every sandbox page (docs/SANDBOX.md): everything in it is fictional, and
 * it is not connected to any provider, so nothing here is evidence of anything.
 */
export function SandboxRibbon() {
  const text =
    "Fictional data, not connected to any provider. Connections, provider writes and " +
    "notifications are switched off, and every export says it comes from the sandbox.";
  return (
    <span role="status" className="badge bg-orange text-orange-fg gap-1" title={text}>
      <Icon icon={IconBox} size="xs" />
      Sandbox
      <span className="visually-hidden">{`. ${text}`}</span>
    </span>
  );
}
