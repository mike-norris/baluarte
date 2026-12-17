import { IconExternalLink } from "@tabler/icons-react";

import { useConnection } from "../components/WorkspaceSwitcher";
import { fixLink, openLink } from "./links";
import { Icon } from "../ui/Icon";

/**
 * Where to finish the job on GitLab or GitHub: the settings page that fixes a failing rule, or
 * the project itself. Nothing while the connection is not known.
 */
export function ProviderLink({
  path,
  ruleType,
  fix,
}: {
  path: string;
  ruleType?: string;
  /** Point at the page that fixes ``ruleType`` rather than the project. */
  fix?: boolean;
}) {
  const connection = useConnection();
  if (!connection) return null;
  const provider = connection.provider ?? "gitlab";
  const link =
    (fix && ruleType ? fixLink(ruleType, provider, connection.url, path) : null) ??
    openLink(provider, connection.url, path);
  return (
    <a href={link.href} target="_blank" rel="noopener noreferrer" className="d-inline-flex gap-1">
      <Icon icon={IconExternalLink} size="sm" className="mt-1 flex-shrink-0" />
      <span>
        {link.label}
        <span className="visually-hidden"> (opens in a new tab)</span>
      </span>
    </a>
  );
}
