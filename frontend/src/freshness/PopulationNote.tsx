import { IconEyeExclamation } from "@tabler/icons-react";

import type { Population } from "../api/gitlab";
import { useFreshness } from "./context";

/** What the inventory, and so every result, can cover: what the GitLab token's user can see. */
export function PopulationNote({ population }: { population?: Population | null | undefined }) {
  const freshness = useFreshness();
  const shown = population ?? freshness?.report?.population;
  if (!shown) return null;
  const limited = shown.basis !== "instance";
  return (
    <p
      aria-label="Inventory coverage"
      className="d-flex align-items-start gap-2 text-secondary small mb-3"
    >
      {limited && (
        <IconEyeExclamation
          size={16}
          className="flex-shrink-0 mt-1 text-warning"
          aria-hidden="true"
        />
      )}
      <span>{shown.statement}</span>
    </p>
  );
}
