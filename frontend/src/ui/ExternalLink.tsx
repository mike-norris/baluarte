import { IconExternalLink } from "@tabler/icons-react";
import type { ReactNode } from "react";

import { Icon } from "./Icon";

/** A link to another site, opened in a new tab: marked with an arrow and announced as such. */
export function ExternalLink({ href, children }: { href: string; children: ReactNode }) {
  return (
    <a href={href} target="_blank" rel="noopener noreferrer">
      {children} <span className="visually-hidden">(opens in a new tab)</span>
      <Icon icon={IconExternalLink} size="xs" className="align-baseline" />
    </a>
  );
}
