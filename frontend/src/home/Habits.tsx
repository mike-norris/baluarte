import { IconCircleCheck, IconCircleDashed } from "@tabler/icons-react";
import { useEffect, useState } from "react";
import { Link } from "react-router";

import { listFindings } from "../api/evaluations";
import { useLoad } from "../api/useLoad";
import { plural } from "../plural";
import { formatAge } from "../time";
import { Icon } from "../ui/Icon";

export const LAST_VISIT_KEY = "baluarte.last-visit";

function read(key: string): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

function write(key: string, value: string): void {
  try {
    localStorage.setItem(key, value);
  } catch {
    // Private browsing: nothing to compare with next time.
  }
}

function doneLabel(done: boolean | undefined): string {
  if (done === undefined) return "Not known yet";
  return done ? "Done" : "To do";
}

/** This week's routine for a home, ticked off once done (docs/UX_REVIEW.md). */
export function Rhythm({ done, children }: { done: boolean | undefined; children: string }) {
  return (
    <p className="d-flex align-items-center gap-2 mb-3" aria-label="This week">
      <Icon
        icon={done ? IconCircleCheck : IconCircleDashed}
        className={done ? "text-green" : "text-secondary"}
        label={doneLabel(done)}
      />
      <span className={done ? "text-secondary text-decoration-line-through" : undefined}>
        {children}
      </span>
    </p>
  );
}

/**
 * What changed since the person last opened Home: findings that appeared and findings that were
 * fixed. The visit is remembered in this browser only.
 */
export function SinceLastVisit() {
  // Within the hour it would only repeat what the person just saw.
  const [since] = useState(() => {
    const last = read(LAST_VISIT_KEY);
    return last && Date.now() - Date.parse(last) >= 60 * 60 * 1000 ? last : null;
  });
  useEffect(() => {
    write(LAST_VISIT_KEY, new Date().toISOString());
  }, []);
  const open = useLoad(`since:open:${since ?? ""}`, (signal) =>
    since ? listFindings({ state: "open" }, null, signal) : Promise.resolve(null),
  );
  const resolved = useLoad(`since:resolved:${since ?? ""}`, (signal) =>
    since ? listFindings({ state: "resolved" }, null, signal) : Promise.resolve(null),
  );
  if (!since || !open.data || !resolved.data) return null;
  const appeared = open.data.items.filter((f) => f.first_seen_at > since).length;
  const fixed = resolved.data.items.filter((f) => (f.resolved_at ?? "") > since).length;
  return (
    <section aria-label="Since your last visit" className="card card-body mb-3 py-2">
      <p className="mb-0">
        <span className="text-secondary">{`Since your last visit ${formatAge(since)}: `}</span>
        {appeared === 0 && fixed === 0 ? (
          "nothing new."
        ) : (
          <>
            <Link to="/findings?state=open">{plural(appeared, "new finding")}</Link>
            {", "}
            <Link to="/findings?state=resolved">{`${String(fixed)} fixed`}</Link>.
          </>
        )}
      </p>
    </section>
  );
}
