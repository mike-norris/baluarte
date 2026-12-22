import { Link, useSearchParams } from "react-router";

import { useAuth } from "../auth/context";
import { SinceLastVisit } from "../home/Habits";
import {
  AuditReadiness,
  Compliance,
  FixQueue,
  MonthClose,
  MyWeek,
  SystemHealth,
  TeamPulse,
} from "../home/Homes";
import { HOME_VIEW_KEY, chooseView, viewsFor, type HomeView } from "../home/views";
import { PageHeader } from "../ui/PageHeader";

const bodies: Record<HomeView, () => React.JSX.Element> = {
  week: MyWeek,
  compliance: Compliance,
  team: TeamPulse,
  fix: FixQueue,
  audit: AuditReadiness,
  close: MonthClose,
  health: SystemHealth,
};

function remembered(): string | null {
  try {
    return localStorage.getItem(HOME_VIEW_KEY);
  } catch {
    return null;
  }
}

function remember(view: HomeView): void {
  try {
    localStorage.setItem(HOME_VIEW_KEY, view);
  } catch {
    // Private browsing: the choice lasts for this visit only.
  }
}

/** Each role's home: the one question its job asks first (docs/UX_REVIEW.md). */
export function HomePage() {
  const { session } = useAuth();
  const user = session.status === "signed_in" ? session.user : null;
  const [params] = useSearchParams();
  const views = viewsFor(user?.roles ?? []);
  const current = chooseView(views, params.get("view"), remembered());
  const Body = bodies[current];

  return (
    <section aria-labelledby="page-title">
      <PageHeader title="Home" subtitle={views.find((view) => view.id === current)?.question} />
      {views.length > 1 && (
        <nav aria-label="Your homes" className="mb-3">
          <ul className="nav nav-pills gap-1">
            {views.map((view) => (
              <li key={view.id} className="nav-item">
                <Link
                  to={`/?view=${view.id}`}
                  className={`nav-link${view.id === current ? " active" : ""}`}
                  aria-current={view.id === current ? "page" : undefined}
                  onClick={() => {
                    remember(view.id);
                  }}
                >
                  {view.label}
                </Link>
              </li>
            ))}
          </ul>
        </nav>
      )}
      {user?.permissions.includes("findings:read") && <SinceLastVisit />}
      <Body />
    </section>
  );
}
