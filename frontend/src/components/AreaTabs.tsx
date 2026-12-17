import { Fragment, useEffect, useRef } from "react";
import { Link, useLocation } from "react-router";

import { activeNavPath, areaClusters, areaItems, areaOf, type NavItem } from "../navigation";
import { WaitingBadge } from "../waiting/WaitingBadge";

/** The pages of the current area as tabs, so each area has one menu (docs/UX_REVIEW.md). */
export function AreaTabs({ items }: { items: readonly NavItem[] }) {
  const { pathname } = useLocation();
  const list = useRef<HTMLUListElement>(null);
  // On a phone the row scrolls sideways: bring the open tab into view, centred.
  useEffect(() => {
    const row = list.current;
    const tab = row?.querySelector<HTMLElement>('[aria-current="page"]');
    if (row && tab) row.scrollLeft = tab.offsetLeft - (row.clientWidth - tab.offsetWidth) / 2;
  }, [pathname]);
  const area = areaOf(pathname, items);
  if (!area) return null;
  const tabs = areaItems(area, items);
  if (tabs.length < 2) return null;
  const current = activeNavPath(pathname, items);
  return (
    <nav aria-label={`${area} pages`} className="mb-3">
      <ul ref={list} className="nav nav-tabs flex-nowrap overflow-auto">
        {areaClusters(tabs).map((cluster) => (
          <Fragment key={cluster.heading ?? ""}>
            {cluster.heading && (
              <li className="nav-item d-none d-md-flex align-items-end" role="presentation">
                <span className="text-secondary small text-uppercase fw-medium px-2 pb-2 ms-2 border-start">
                  {cluster.heading}
                </span>
              </li>
            )}
            {cluster.tabs.map((item) => {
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
          </Fragment>
        ))}
      </ul>
    </nav>
  );
}
