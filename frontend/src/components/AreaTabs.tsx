import { Link, useLocation } from "react-router";

import { activeNavPath, areaItems, areaOf, type NavItem } from "../navigation";
import { WaitingBadge } from "../waiting/WaitingBadge";

/** The pages of the current area as tabs, so each area has one menu (docs/UX_REVIEW.md). */
export function AreaTabs({ items }: { items: readonly NavItem[] }) {
  const { pathname } = useLocation();
  const area = areaOf(pathname, items);
  if (!area) return null;
  const tabs = areaItems(area, items);
  if (tabs.length < 2) return null;
  const current = activeNavPath(pathname, items);
  return (
    <nav aria-label={`${area} pages`} className="mb-3">
      <ul className="nav nav-tabs flex-nowrap overflow-auto">
        {tabs.map((item) => {
          const active = item.path === current;
          return (
            <li key={item.path} className="nav-item">
              <Link
                to={item.path}
                className={`nav-link text-nowrap${active ? " active" : ""}`}
                aria-current={active ? "page" : undefined}
              >
                {item.label}
                <WaitingBadge path={item.path} />
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
