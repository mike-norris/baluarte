import { IconX } from "@tabler/icons-react";
import { Link } from "react-router";

import { Badge, badgeClass } from "./Badge";
import { Icon } from "./Icon";

/** A saved view of a list: a name, the query it stands for, and how many rows it holds. */
export interface ListView {
  label: string;
  /** The URL query of the view, without ``?``; empty for everything. */
  query: string;
  /** Rows in the view, when known: a number, or text such as "50+". */
  count?: string | undefined;
}

/**
 * Saved views as tabs above a list, so a team's regular review is one click. A view is current
 * when the page's query is exactly the view's query.
 */
export function SavedViews({
  path,
  label,
  views,
  current,
}: {
  path: string;
  label: string;
  views: readonly ListView[];
  current: string;
}) {
  return (
    <nav aria-label={label} className="mb-3">
      <ul className="nav nav-pills gap-1">
        {views.map((view) => {
          const active = view.query === current;
          return (
            <li key={view.label} className="nav-item">
              <Link
                to={view.query ? `${path}?${view.query}` : path}
                className={`nav-link${active ? " active" : ""}`}
                aria-current={active ? "page" : undefined}
              >
                {view.label}
                {view.count !== undefined && (
                  <span className="ms-2 tabular-nums">
                    <span className="visually-hidden">: </span>
                    <Badge tone="secondary">{view.count}</Badge>
                  </span>
                )}
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}

/** An active filter: what it says, and the address of the list without it. */
export interface FilterChip {
  label: string;
  without: string;
}

/** Active filters as chips; each one's × opens the list without that filter. */
export function FilterChips({ chips }: { chips: readonly FilterChip[] }) {
  if (chips.length === 0) return null;
  return (
    <ul aria-label="Active filters" className="list-inline mb-0">
      {chips.map((chip) => (
        <li key={chip.label} className="list-inline-item mb-1">
          <span className={`${badgeClass("info")} d-inline-flex align-items-center gap-1`}>
            {chip.label}
            <Link
              to={chip.without}
              className="hit-target text-reset d-inline-flex"
              aria-label={`Remove filter ${chip.label}`}
            >
              <Icon icon={IconX} size="xs" />
            </Link>
          </span>
        </li>
      ))}
    </ul>
  );
}

/** "N", or "N+" when a list was cut off at its page size. */
export function countText(shown: number, more: boolean): string {
  return `${String(shown)}${more ? "+" : ""}`;
}
